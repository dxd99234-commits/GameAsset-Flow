"""Offline adapter checks with small interface doubles. See comfy_smoke.py for real V3."""

import ast
import asyncio
import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from core.image_spec import to_pixels
from icon_fixture import tide_bell

ROOT = Path(__file__).resolve().parents[1]
NAME = "custom_nodes.comfyui_game_asset_nodes"
PROFILE = "fantasy_handpainted@v1"


class Tensor:
    def __init__(self, values):
        self.values = values

    def detach(self):
        return self

    def float(self):
        return self

    def cpu(self):
        return self

    def numpy(self):
        return self.values


def port(kind):
    def make(name, **kwargs):
        return SimpleNamespace(kind=kind, id=name, **kwargs)

    return SimpleNamespace(Input=make, Output=make)


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    io = SimpleNamespace(
        ComfyNode=object, Custom=port, Schema=SimpleNamespace,
        NodeOutput=lambda *args, **kw: SimpleNamespace(result=args, **kw),
        **{kind: port(kind) for kind in ("Image", "Mask", "Combo", "Int", "String", "Float", "Boolean")},
    )
    monkeypatch.setitem(sys.modules, "comfy_api.latest", SimpleNamespace(io=io, ComfyExtension=object))
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(from_numpy=Tensor))
    monkeypatch.setitem(sys.modules, "folder_paths", SimpleNamespace(get_output_directory=lambda: str(tmp_path)))
    try:
        yield importlib.import_module(NAME)
    finally:
        for key in tuple(sys.modules):
            if key == NAME or key.startswith(NAME + "."):
                del sys.modules[key]


def test_framework_free_core():
    banned = {"comfy", "comfy_api", "torch", "folder_paths", "custom_nodes", "orchestrator"}
    for source in (ROOT / "core").glob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(alias.name.split(".")[0] not in banned for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] not in banned


def test_v3_only_and_ports(plugin):
    extension = asyncio.run(plugin.comfy_entrypoint())
    classes = asyncio.run(extension.get_node_list())
    assert not hasattr(plugin, "NODE_CLASS_MAPPINGS")
    assert [node.__name__ for node in classes] == [
        "GamePromptStyleGuard", "GameAssetSpecNormalizer", "GameAssetQualityGate",
        "GameAssetManifestExporter",
    ]
    schemas = [node.define_schema() for node in classes]
    assert all(s.node_id == cls.__name__ for s, cls in zip(schemas, classes, strict=True))
    assert all(s.category == "GameAsset-Flow" for s in schemas)
    guard, normalizer, gate, exporter = schemas
    assert guard.outputs[0].kind == "String"
    assert normalizer.outputs[0].kind == gate.inputs[0].kind == "Image"
    assert gate.outputs[0].kind == exporter.inputs[0].kind == "GAME_ASSET_CHECKED"
    assert exporter.is_output_node
    assert PROFILE in next(i for i in guard.inputs if i.id == "style_profile").options


def test_character_does_not_trigger_prop_aliases(plugin):
    node = plugin.GamePromptStyleGuard
    prompt, warning = node.execute("佩戴胸针与罗盘", "bell", "character", "common", PROFILE).result
    assert "胸针与罗盘" in prompt and not warning


@pytest.mark.parametrize("mode", ["transparency", "foreground", "rgba"])
def test_all_adapters_offline(plugin, tmp_path, mode):
    image = to_pixels(tide_bell())
    mask = None if mode == "rgba" else Tensor(
        image[..., 3] if mode == "foreground" else 1.0 - image[..., 3]
    )
    incoming = Tensor(image if mask is None else image[..., :3])
    prompt, warnings = plugin.GamePromptStyleGuard.execute(
        "退潮铃，胸针", "bell", "prop", "common", PROFILE
    ).result
    assert "胸针" in warnings and "胸针" not in prompt
    icon, small, large = plugin.GameAssetSpecNormalizer.execute(
        incoming, "256", 8, 0.78, mode, mask
    ).result
    for tensor, size in ((icon, 256), (small, 64), (large, 128)):
        assert tensor.values.shape == (1, size, size, 4)
        assert tensor.values.dtype == np.float32
    checked, ok, report = plugin.GameAssetQualityGate.execute(icon, "256", 8).result
    assert ok and json.loads(report) == checked.report
    exporter = plugin.GameAssetManifestExporter
    assert np.isnan(exporter.fingerprint_inputs())
    out = exporter.execute(checked, "smoke", "TEST", "退潮铃", "prop", "common", PROFILE, prompt)
    path, text = out.result
    item = json.loads(text)
    assert item["rule_gate"] == checked.report and item["provenance"]["final_prompt"] == prompt
    assert (tmp_path / "GameAsset-Flow" / "smoke" / path).is_file()
    assert out.ui["status"] == ["completed"]


def test_bad_gate_never_reports_completed(plugin, tmp_path):
    rgb = Tensor(np.ones((1, 256, 256, 3), dtype=np.float32))
    checked, ok, report = plugin.GameAssetQualityGate.execute(rgb, "256", 8).result
    assert not ok and "missing_alpha" in json.loads(report)["issues"]
    result = plugin.GameAssetManifestExporter.execute(
        checked, "gate", "BAD", "缺少透明度", "prop", "common", PROFILE
    )
    assert result.ui["status"] == ["needs_review"]
