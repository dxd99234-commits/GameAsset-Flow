"""ComfyUI transport. One scoped job per socket, with history as the final authority."""

import asyncio
import json
import time
import uuid
from contextlib import suppress
from io import BytesIO
from urllib.parse import urlsplit

import aiohttp
from PIL import Image

from ..workflow import bind, validate_workflow
from .base import ExecutionBackend, Request


def vision_graph(encoder: str, filename: str, prompt: str) -> dict:
    return {
        "1": {"class_type": "CLIPLoader", "inputs": {
            "clip_name": encoder, "type": "krea2", "device": "default"}},
        "2": {"class_type": "LoadImage", "inputs": {"image": filename}},
        "3": {"class_type": "TextGenerateV2", "inputs": {
            "clip": ["1", 0], "images.image1": ["2", 0], "prompt": prompt,
            "max_length": 512, "sampling_mode": "off", "thinking": False,
            "use_default_template": True}},
        "4": {"class_type": "PreviewAny", "inputs": {"source": ["3", 0]}},
    }


class ComfyUIBackend(ExecutionBackend):
    def __init__(self, base_url: str, *, encoder="", timeout=300, progress=None):
        url = urlsplit(base_url)
        if (url.scheme not in ("http", "https") or url.username or url.password
                or url.hostname not in ("127.0.0.1", "localhost", "::1") or url.query or url.fragment):
            raise ValueError("local backend requires a loopback URL")
        self.base = base_url.rstrip("/")
        self.encoder = encoder
        self.timeout = timeout
        self.progress = progress or (lambda event, data: None)

    async def __aenter__(self):
        self.http = aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(total=self.timeout))
        return self

    async def __aexit__(self, *exc):
        await self.http.close()

    async def _request(self, method, path, **kw):
        async with self.http.request(method, self.base + path, allow_redirects=False, **kw) as r:
            if r.status != 200:
                raise RuntimeError(f"ComfyUI {path} HTTP {r.status}")
            if path == "/view":
                return await r.read()
            if path in ("/interrupt", "/queue"):
                return None
            return await r.json()

    async def _upload(self, image: bytes) -> str:
        form = aiohttp.FormData()
        form.add_field("image", image, filename=f"ga_{uuid.uuid4().hex}.png", content_type="image/png")
        result = await self._request("POST", "/upload/image", data=form)
        return "/".join(filter(None, [result.get("subfolder"), result["name"]]))

    async def _cancel(self, pid):
        # Remove pending work, then interrupt only a matching active prompt.
        for endpoint, payload in (("/queue", {"delete": [pid]}), ("/interrupt", {"prompt_id": pid})):
            with suppress(aiohttp.ClientError, TimeoutError, RuntimeError):
                async with asyncio.timeout(5):
                    await self._request("POST", endpoint, json=payload)
        self.progress("cancel_requested", {"prompt_id": pid})

    async def _wait(self, ws, pid):
        poll = time.monotonic() + 1
        while True:
            if not ws.closed and time.monotonic() < poll:
                try:
                    msg = await ws.receive(timeout=max(0.01, poll - time.monotonic()))
                except (TimeoutError, aiohttp.ClientError):
                    msg = None
                if msg is not None and msg.type == aiohttp.WSMsgType.TEXT:
                    packet = json.loads(msg.data)
                    event, data = packet.get("type"), packet.get("data", {})
                    if data.get("prompt_id") != pid:
                        continue
                    self.progress(event, data)
                    if event in ("execution_error", "execution_interrupted"):
                        raise RuntimeError(f"ComfyUI {event} at node {data.get('node_id')}")
                    if not (event == "execution_success" or
                            (event == "executing" and data.get("node") is None)):
                        continue
                elif msg is not None and not ws.closed:
                    continue
            history = await self._request("GET", f"/history/{pid}")
            record = history.get(pid)
            if record:
                if not record["status"]["completed"]:
                    raise RuntimeError(f"ComfyUI job {pid} failed")
                return record["outputs"]
            if ws.closed:
                await asyncio.sleep(0.25)
            poll = time.monotonic() + 0.5

    async def submit(self, graph: dict):
        validate_workflow(graph, bound=True)
        client, pid = uuid.uuid4().hex, str(uuid.uuid4())
        async with self.http.ws_connect(self.base + "/ws", params={"clientId": client}) as ws:
            try:
                async with asyncio.timeout(self.timeout):
                    answer = await self._request("POST", "/prompt", json={
                        "prompt": graph, "client_id": client, "prompt_id": pid,
                    })
                    pid = answer["prompt_id"]
                    self.progress("submitted", {"prompt_id": pid})
                    return await self._wait(ws, pid)
            except (asyncio.CancelledError, TimeoutError):
                await asyncio.shield(self._cancel(pid))
                raise

    async def generate(self, request: Request) -> Image.Image:
        graph = bind(request, "pending.png" if request.reference else None)
        if request.reference:
            graph = bind(request, await self._upload(request.reference))
        outputs = await self.submit(graph)
        for key, node in reversed(list(graph.items())):
            if node["class_type"] not in ("PreviewImage", "SaveImage"):
                continue
            results = outputs.get(key, {}).get("images", [])
            if results:
                params = {k: results[0][k] for k in ("filename", "subfolder", "type")}
                blob = await self._request("GET", "/view", params=params)
                with Image.open(BytesIO(blob)) as im:
                    return im.copy()
        raise RuntimeError("no image returned by ComfyUI")

    async def score(self, image: Image.Image, prompt: str) -> str:
        if not self.encoder:
            raise ValueError("local VLM needs a configured text encoder")
        data = BytesIO()
        image.save(data, format="PNG")
        name = await self._upload(data.getvalue())
        result = await self.submit(vision_graph(self.encoder, name, prompt))
        return result["4"]["text"][0]
