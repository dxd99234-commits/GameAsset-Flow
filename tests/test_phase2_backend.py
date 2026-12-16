import asyncio
import base64
import json
from io import BytesIO
from types import SimpleNamespace

import aiohttp
import pytest

from orchestrator.backends.base import Request
from orchestrator.backends.cloud_backend import CloudBackend
from orchestrator.backends.comfyui_backend import ComfyUIBackend
from orchestrator.cli import DEFAULT_GRAPH
from orchestrator.workflow import bind, validate_workflow
from test_phase2_core import cfg, grade, icon


def request(reference=None, loras=None):
    graph = json.loads(DEFAULT_GRAPH.read_text(encoding="utf8"))
    if reference:
        graph["10"] = {"class_type": "LoadImage", "inputs": {"image": "{{reference}}"}}
    return Request(graph, "blue bell", 52, 512, 768, cfg()["comfyui"]["models"], loras or [], reference)


def png():
    buf = BytesIO()
    icon().save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.parametrize("bad", [{}, {"nodes": []}, {"x": {"class_type": "LoadImage"}},
                                  {"1": {"class_type": "SaveImage", "inputs": {"images": ["2", 0]}}}])
def test_schema_rejects_bad_api_graph(bad):
    with pytest.raises(ValueError):
        validate_workflow(bad)


def test_template_bindings():
    req = request(png(), [{"name": "a", "weight": 0.5}, {"name": "b", "weight": 0.8}])
    graph = bind(req, "ref.png")
    assert graph["7"]["inputs"]["seed"] == 52 and graph["4"]["inputs"]["text"] == "blue bell"
    assert graph["6"]["inputs"] == {"width": 512, "height": 768, "batch_size": 1}
    assert graph["7"]["inputs"]["model"] == ["ga_lora_1", 0]
    assert graph["ga_lora_1"]["inputs"]["model"] == ["ga_lora_0", 0]
    assert graph["ga_lora_0"]["inputs"]["strength_model"] == .5
    assert graph["10"]["inputs"]["image"] == "ref.png"
    assert req.workflow["7"]["inputs"]["seed"] == "{{seed}}"
    with pytest.raises(ValueError):
        bind(req)
    for field, value in [("seed", -1), ("seed", "{{bad}}"), ("model", ["missing", 0]),
                         ("model", ["8", 0])]:
        bad = request()
        bad.workflow["7"]["inputs"][field] = value
        with pytest.raises(ValueError):
            bind(bad)


class Response:
    def __init__(self, body=None, status=200):
        self.body, self.status = body, status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def json(self):
        return self.body

    async def read(self):
        return self.body


class Transport(Response):
    closed = False

    def __init__(self, mode):
        self.calls, self.mode, self.packets = [], mode, []

    def ws_connect(self, url, params):
        assert url.endswith("/ws") and params["clientId"]
        self.client = params["clientId"]
        self.calls.append("ws")
        return self

    async def receive(self, timeout):
        if self.mode == "cancel":
            raise asyncio.CancelledError()
        if self.mode == "hang":
            await asyncio.sleep(10)
        if self.mode == "disconnect":
            self.closed = True
            return SimpleNamespace(type=aiohttp.WSMsgType.CLOSED)
        event, pid = self.packets.pop(0)
        return SimpleNamespace(type=aiohttp.WSMsgType.TEXT, data=json.dumps(
            {"type": event, "data": {"prompt_id": pid, "node": "3", "value": 1}}))

    def request(self, method, url, **kwargs):
        path = url.split("8188/")[1]
        self.calls.append(path.split("/")[0])
        if path == "upload/image":
            assert isinstance(kwargs["data"], aiohttp.FormData)
            return Response({"name": "check.png", "subfolder": "tmp"})
        if path == "prompt":
            payload = kwargs["json"]
            assert self.client == payload["client_id"]
            self.pid, self.graph = payload["prompt_id"], payload["prompt"]
            self.packets = [("execution_error", "foreign"), ("progress", self.pid),
                            ("execution_success", self.pid)]
            return Response({"prompt_id": self.pid}, 400 if self.mode == "reject" else 200)
        if path == "history/" + self.pid:
            outputs = {"9": {"images": [{"filename": "icon.png", "type": "output", "subfolder": ""}]},
                       "4": {"text": [json.dumps(grade())]}}
            return Response({self.pid: {"status": {"completed": True}, "outputs": outputs}})
        if path == "view":
            assert kwargs["params"]["filename"] == "icon.png"
            return Response(png())
        if path == "queue":
            assert kwargs["json"] == {"delete": [self.pid]}
        else:
            assert path == "interrupt" and kwargs["json"] == {"prompt_id": self.pid}
        return Response()


def local(mode="ok"):
    events = []
    backend = ComfyUIBackend("http://127.0.0.1:8188", progress=lambda event, d: events.append(event))
    backend.http = Transport(mode)
    return backend, events


@pytest.mark.parametrize("mode", ["ok", "disconnect"])
def test_http_ws_history_view(mode):
    backend, events = local(mode)
    image = asyncio.run(backend.generate(request(png())))
    assert image.tobytes() == icon().tobytes()
    assert backend.http.graph["10"]["inputs"]["image"] == "tmp/check.png"
    assert backend.http.calls == ["upload", "ws", "prompt", "history", "view"]
    if mode == "ok":
        assert events == ["submitted", "progress", "execution_success"]


def test_image_scoring_uses_autogrow_socket():
    backend, _ = local()
    backend.encoder = "local"
    assert json.loads(asyncio.run(backend.score(icon(), "test")))["score"] == 95
    assert backend.http.graph["3"]["inputs"]["images.image1"] == ["2", 0]


@pytest.mark.parametrize("mode,exc", [("cancel", asyncio.CancelledError), ("hang", TimeoutError)])
def test_scoped_interrupt(mode, exc):
    backend, events = local(mode)
    backend.timeout = .05
    with pytest.raises(exc):
        asyncio.run(backend.generate(request()))
    assert backend.http.calls[-2:] == ["queue", "interrupt"]
    assert events[-1] == "cancel_requested"


def test_reject_before_submission_and_never_retry_http_error():
    backend, _ = local("reject")
    req = request(png())
    del req.workflow["7"]["inputs"]["seed"]
    with pytest.raises(ValueError):
        asyncio.run(backend.generate(req))
    assert not backend.http.calls
    with pytest.raises(RuntimeError, match="400"):
        asyncio.run(backend.generate(request()))
    assert backend.http.calls == ["ws", "prompt"]
    with pytest.raises(ValueError):
        ComfyUIBackend("https://example.invalid")


def test_opt_in_compatible_interfaces(monkeypatch):
    for name in ("GAMEASSET_CLOUD", "GAMEASSET_VISION"):
        monkeypatch.delenv(name + "_BASE_URL", raising=False)
    with pytest.raises(ValueError):
        CloudBackend()
    for name in ("GAMEASSET_CLOUD", "GAMEASSET_VISION"):
        monkeypatch.setenv(name + "_BASE_URL", "http://localhost:9000/v1")
        monkeypatch.setenv(name + "_MODEL", "sample")
    async def post(self, route, body):
        if route == "/images/generations":
            return {"data": [{"b64_json": base64.b64encode(png()).decode()}]}
        assert route == "/chat/completions" and body["messages"][0]["content"][1]["type"] == "image_url"
        return {"choices": [{"message": {"content": "test"}}]}
    monkeypatch.setattr(CloudBackend, "_post", post)
    assert asyncio.run(CloudBackend().generate(request())).size == (256, 256)
    assert asyncio.run(CloudBackend(vision=True).score(icon(), "test")) == "test"
