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
    monkeypatch.setitem(sys.modules, "comfy_execution.graph_utils", SimpleNamespace(
        ExecutionBlocker=lambda message: SimpleNamespace(message=message),
    ))
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(from_numpy=Tensor))
    monkeypatch.setitem(sys.modules, "folder_paths", SimpleNamespace(get_output_directory=lambda: str(tmp_path)))
    try:
        yield importlib.import_module(NAME)
    finally:
        for key in tuple(sys.modules):
            if key == NAME or key.startswith(NAME + "."):
                del sys.modules[key]


def test_framework_free_core():
    banned = {"comfy", "comfy_api", "comfy_execution", "torch", "folder_paths", "custom_nodes", "orchestrator"}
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
        "GameAssetManifestExporter", "GameAssetCsvBatchLoader",
        "GameCharacterCsvLoader", "GameCharacterRigBuilder", "GameCharacterViewAligner",
        "GameSceneCsvLoader", "GameSceneLayerPacker",
        "GameStyleConfig", "GameLoraStackApply", "GameAssetOutputViewer", "GameAssetPropStudio",
        "GameAssetCharacterStudio", "GameAssetProp3DStudio",
    ]
    schemas = [node.define_schema() for node in classes]
    assert all(s.node_id == cls.__name__ for s, cls in zip(schemas, classes, strict=True))
    assert all(s.category == "GameAsset-Flow" for s in schemas)
    (guard, normalizer, gate, exporter, loader, characters, builder, aligner,
     scene, packer, style_cfg, lora_apply, viewer, prop_studio, char_studio, prop3d_studio) = schemas
    assert prop_studio.is_output_node is True
    assert [o.id for o in prop_studio.outputs] == ["images", "output_dir", "report_json"]
    assert char_studio.is_output_node is True
    assert [o.id for o in char_studio.outputs] == ["main_image", "sheet_image", "output_dir", "report_json"]
    assert prop3d_studio.is_output_node is True
    assert prop3d_studio.inputs[0].id == "source_image" and prop3d_studio.inputs[0].optional is True
    assert [o.id for o in prop3d_studio.outputs] == [
        "hero_render", "turnaround_sheet", "lod_sheet", "glb_path", "output_dir", "report_json"
    ]
    assert plugin.WEB_DIRECTORY == "./web"
    assert [o.id for o in style_cfg.outputs] == ["style_bundle", "style_summary"]
    assert [o.id for o in lora_apply.outputs] == ["model", "clip", "applied_loras_json"]
    assert viewer.is_output_node and [o.id for o in viewer.outputs] == ["resolved_dir", "summary_out"]
    assert scene.outputs[0].id == "scene_spec" and len(scene.outputs) == 16
    assert [o.id for o in packer.outputs] == ["composite", "exploded", "report"]
    assert packer.is_output_node and packer.inputs[4].force_input
    assert [o.id for o in aligner.outputs] == ["sheet", "alignment_report"]
    assert [o.id for o in characters.outputs] == ["character_spec", "apose_prompt", "seed", "summary"]
    assert all(o.is_output_list for o in characters.outputs)
    assert characters.outputs[0].kind == builder.inputs[1].kind == "GAME_CHARACTER_SPEC"
    assert builder.is_output_node
    assert [o.id for o in builder.outputs] == ["rig_preview", "parts_sheet", "rig_report", "export_dir"]
    for schema in schemas[:4]:
        spec, = (i for i in schema.inputs if i.id == "asset_spec")
        assert spec.kind == "GAME_ASSET_SPEC" and spec.optional
    assert loader.display_name == "GameAssetCsvBatchLoader · 道具导表批量加载"
    assert [(o.id, o.kind) for o in loader.outputs] == [
        ("asset_spec", "GAME_ASSET_SPEC"), ("seed", "Int"), ("summary", "String"),
    ]
    assert all(o.is_output_list for o in loader.outputs)
    assert [(i.id, i.default) for i in loader.inputs[:8]] == [
        ("csv_path", "examples/props.csv"), ("run_id", "canvas_props_batch"), ("start_row", 1),
        ("limit", 0), ("base_seed", 42), ("use_art_notes", True), ("skip_completed", True),
        ("csv_text", ""),
    ]
    assert loader.inputs[2].min == 1 and loader.inputs[3].min == 0
    assert loader.inputs[7].multiline and loader.inputs[7].optional
    assert loader.inputs[-1].id == "style_bundle" and loader.inputs[-1].force_input and loader.inputs[-1].optional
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


def test_v3_batch_expansion_and_empty_queue(plugin, tmp_path):
    loader = plugin.GameAssetCsvBatchLoader
    assert np.isnan(loader.fingerprint_inputs(limit=3))
    lines = (ROOT / "examples/props.csv").read_text(encoding="utf-8-sig").splitlines()
    text = "\n".join([lines[0], lines[1], lines[3], lines[8]])
    args = ("unused.csv", "sheet", 1, 0, 42, False, True, text)
    specs, seeds, labels = loader.execute(*args).result
    assert [s.target_size for s in specs] == [256, 512, 1024]
    assert [s.seed for s in specs] == seeds and len(set(seeds)) == 3
    assert len(labels) == 3
    pixels = to_pixels(tide_bell())
    # Map one frame at a time, as the V3 host does with aligned output lists.
    root = tmp_path / "GameAsset-Flow" / "sheet"
    for spec, label in zip(specs, labels, strict=True):
        assert spec.asset_id in label and str(spec.seed) in label
        prompt, warnings = plugin.GamePromptStyleGuard.execute(
            "ignored", "ignored", "scene", "common", "bad@v1", asset_spec=spec
        ).result
        manual = plugin.GamePromptStyleGuard.execute(
            spec.description, spec.category, "prop", spec.rarity, spec.style_profile
        ).result
        assert (prompt, warnings) == manual
        rgba, small, large = plugin.GameAssetSpecNormalizer.execute(
            Tensor(pixels[..., :3]), "bad", 8, 0.78, "foreground", Tensor(pixels[..., 3]),
            asset_spec=spec,
        ).result
        for frame, size in ((rgba, spec.target_size), (small, 64), (large, 128)):
            assert frame.values.shape == (1, size, size, 4)
        checked, passed, _ = plugin.GameAssetQualityGate.execute(rgba, "bad", 8, asset_spec=spec).result
        assert passed
        out = plugin.GameAssetManifestExporter.execute(
            checked, "wrong_run", "WRONG", "ignored", "scene", "common", "bad@v1",
            final_prompt=prompt, asset_spec=spec,
        )
        path, raw = out.result
        item = json.loads(raw)
        assert (root / path).is_file() and out.ui["status"] == ["completed"]
        for field in ("name", "asset_id", "asset_type", "rarity", "plan_signature"):
            assert item[field] == getattr(spec, field)
        assert item["provenance"]["seed"] == spec.seed
        assert item["provenance"]["final_prompt"] == prompt
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["style_profile"] == PROFILE and len(manifest["items"]) == 3
    blank, no_seeds, summary = loader.execute(*args).result
    assert len(blank) == len(no_seeds) == len(summary) == 1
    assert blank[0].message is no_seeds[0].message is None and "待生成 0 件" in summary[0]
    (root / item["thumbnail_file"]).unlink()
    assert loader.execute(*args).result[:2] == ([spec], [spec.seed])


def test_v3_explicit_seed_preserved(plugin):
    specs, _, _ = plugin.GameAssetCsvBatchLoader.execute(
        "examples/props.csv", "seed_check", 1, 1, 123, False, True
    ).result
    spec, = specs
    rgba, _, _ = plugin.GameAssetSpecNormalizer.execute(
        Tensor(to_pixels(tide_bell())), "512", 8, 0.78, "transparency", asset_spec=spec
    ).result
    checked, _, _ = plugin.GameAssetQualityGate.execute(rgba, "512", 8, asset_spec=spec).result
    exporter = plugin.GameAssetManifestExporter
    args = checked, "unused", "X", "ignored", "prop", "epic", PROFILE
    result = exporter.execute(*args, provenance_json='{"seed": 0}', asset_spec=spec)
    assert json.loads(result.result[1])["provenance"]["seed"] == 0
    with pytest.raises(ValueError, match="object"):
        exporter.execute(*args, provenance_json="[]", asset_spec=spec)


def test_character_loader_single_group_and_window(plugin):
    node = plugin.GameCharacterCsvLoader
    assert np.isnan(node.fingerprint_inputs())
    rows, prompts, seeds, summaries = node.execute(
        "examples/characters.csv", "rig", "", 1, 0, 42, False
    ).result
    assert len(prompts) == len(seeds) == len(summaries) == len(rows) == 4
    assert seeds == [r.seed for r in rows] and all("A-pose" in p for p in prompts)
    assert all(r.name in text for r, text in zip(rows, summaries, strict=True))
    group, prompts, seeds, summary = node.execute(
        "examples/characters.csv", "rig", "CHAR_PORTERS_001", 1, 1, 42, True
    ).result
    assert group[0].message is prompts[0].message is seeds[0].message is None
    assert "没有" in summary[0]


def test_character_node_blocks_invalid_pose(plugin, tmp_path):
    rows, *_ = plugin.GameCharacterCsvLoader.execute(
        "examples/characters.csv", "rig", "CHAR_MIRA_001", 1, 1, 42, True
    ).result
    result = plugin.GameCharacterRigBuilder.execute(Tensor(np.zeros((1, 144, 100, 4))), rows[0])
    assert not json.loads(result.result[2])["passed"]
    assert result.ui["status"] == ["blocked"] and not (tmp_path / "GameAsset-Flow").exists()


def test_view_aligner_flags_blank_frame(plugin):
    source = np.ones((1, 160, 288, 3), dtype=np.float32)
    result, report = plugin.GameCharacterViewAligner.execute(Tensor(source)).result
    assert not json.loads(report)["aligned"]
    assert np.array_equal(result.numpy(), source)


def test_scene_csv_ports_transport_batch_and_static_pack(plugin, tmp_path):
    loader, packer = plugin.GameSceneCsvLoader, plugin.GameSceneLayerPacker
    assert np.isnan(loader.fingerprint_inputs()) and np.isnan(packer.fingerprint_inputs())
    result = loader.execute("examples/scenes_2d_side.csv", "STAGE_FOG_QUAY_01").result
    spec = json.loads(result[0])
    assert list(result[1:9]) == list(spec["prompts"].values())
    assert list(result[9:]) == list(range(spec["seed"], spec["seed"]+7))
    background = np.ones((1, 128, 256, 3), np.float32)
    wall = background.copy()
    wall[:, 25:85] = .4
    sprites = np.zeros((3, 100, 48, 4), np.float32)
    sprites[:, 10:90, 8:15] = [.6, .2, .1, 1]
    composite, board, report = packer.execute(
        Tensor(background), Tensor(wall), Tensor(background*.5), Tensor(sprites),
        result[0], "stages",
    ).result
    assert composite.numpy().shape == background.shape
    assert board.numpy().shape[3] == 3
    info = json.loads(report)
    assert info["passed"] and "playtest" not in info
    directory = tmp_path / info["directory"]
    assert (directory/"scene_layers.psd").is_file()
    assert json.loads((directory/"playability.json").read_text("utf8")) == info
