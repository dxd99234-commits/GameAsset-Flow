"""Unit tests for GameAssetProp3DStudio V3 node, sandboxed file routes, Three.js vendor & canvases."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
MOD_NAME = "custom_nodes.comfyui_game_asset_nodes.prop3d_studio"


def _port(kind: str):
    def make(name: str, **kwargs):
        return SimpleNamespace(kind=kind, id=name, **kwargs)

    return SimpleNamespace(Input=make, Output=make)


@pytest.fixture
def mod(tmp_path: Path, monkeypatch):
    out_dir = tmp_path / "output"
    in_dir = tmp_path / "input"
    out_dir.mkdir()
    in_dir.mkdir()
    io = SimpleNamespace(
        ComfyNode=object,
        Custom=_port,
        Schema=SimpleNamespace,
        NodeOutput=lambda *args, **kw: SimpleNamespace(result=args, **kw),
        **{k: _port(k) for k in ("Image", "Mask", "Combo", "Int", "String", "Float", "Boolean")},
    )
    monkeypatch.setitem(sys.modules, "comfy_api.latest", SimpleNamespace(io=io, ComfyExtension=object))
    monkeypatch.setitem(sys.modules, "comfy_execution.graph_utils", SimpleNamespace(ExecutionBlocker=lambda m: m))
    monkeypatch.setitem(
        sys.modules,
        "torch",
        SimpleNamespace(
            from_numpy=lambda x: x,
            cuda=SimpleNamespace(is_available=lambda: False, empty_cache=lambda: None),
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "folder_paths",
        SimpleNamespace(
            get_output_directory=lambda: str(out_dir),
            get_input_directory=lambda: str(in_dir),
        ),
    )
    try:
        yield importlib.import_module(MOD_NAME), out_dir, in_dir
    finally:
        for key in tuple(sys.modules):
            if key == "custom_nodes.comfyui_game_asset_nodes" or key.startswith("custom_nodes.comfyui_game_asset_nodes."):
                del sys.modules[key]


def test_prop3d_sandbox_file_resolution(mod):
    m, out_dir, _ = mod
    good = out_dir / "GameAsset-Flow" / "demo" / "prop_final.glb"
    good.parent.mkdir(parents=True)
    good.write_bytes(b"glTF")

    resolved = m.resolve_scoped_file("comfy_output", "GameAsset-Flow/demo/prop_final.glb")
    assert resolved == good.resolve()

    with pytest.raises(ValueError):
        m.resolve_scoped_file("comfy_output", "../secret.txt")

    bad_ext = out_dir / "GameAsset-Flow" / "demo" / "evil.exe"
    bad_ext.write_bytes(b"MZ")
    with pytest.raises(ValueError):
        m.resolve_scoped_file("comfy_output", "GameAsset-Flow/demo/evil.exe")

    with pytest.raises(ValueError):
        m.resolve_scoped_file("unknown_scope", "GameAsset-Flow/demo/prop_final.glb")


def test_prop3d_library_listing(mod):
    m, out_dir, _ = mod
    pdir = out_dir / "GameAsset-Flow" / "prop3d_studio_demo" / "DXD_HELM_001"
    lods_dir = pdir / "lods"
    lods_dir.mkdir(parents=True)
    (pdir / "prop_final.glb").write_bytes(b"glTF" * 20)
    (lods_dir / "DXD_HELM_001_LOD0_16000tris.glb").write_bytes(b"glTF" * 20)
    (pdir / "blender_stats.json").write_text(
        json.dumps({
            "raw_tris": 40000,
            "final_tris": 16000,
            "topology_audit": {"all_lods_gate_pass": True, "all_lods_watertight": True},
            "lods": [{
                "tier": "LOD0",
                "actual_tris": 16000,
                "actual_verts": 8000,
                "glb_path": str(lods_dir / "DXD_HELM_001_LOD0_16000tris.glb"),
                "glb_bytes": 80,
                "topology": {"open_boundary_edges": 0, "watertight": True},
            }],
        }),
        encoding="utf-8",
    )

    payload = m.list_library_payload()
    assert payload["ok"] is True
    ids = [a["id"] for a in payload["assets_3d"]]
    assert "DXD_HELM_001" in ids
    helm = next(a for a in payload["assets_3d"] if a["id"] == "DXD_HELM_001")
    assert helm["topology_audit"]["all_lods_gate_pass"] is True
    assert helm["lods"][0]["glb_url"].startswith("/gameasset/prop3d/file?")


def test_offline_threejs_vendor_and_canvases():
    vendor = ROOT / "custom_nodes" / "comfyui_game_asset_nodes" / "web" / "vendor"
    for fn in ("three.module.min.js", "OrbitControls.js", "GLTFLoader.js", "RoomEnvironment.js", "BufferGeometryUtils.js"):
        fp = vendor / fn
        assert fp.is_file() and fp.stat().st_size > 1000
        if fn != "three.module.min.js":
            txt = fp.read_text(encoding="utf-8")
            assert "from 'three';" not in txt
            assert "from './three.module.min.js';" in txt

    c_single = json.loads((ROOT / "workflows" / "canvas" / "pro_03_prop3d_studio.json").read_text(encoding="utf-8"))
    assert c_single["nodes"][0]["type"] == "GameAssetProp3DStudio"

    c_onestop = json.loads((ROOT / "workflows" / "canvas" / "pro_04_prop_2d_to_3d_onestop.json").read_text(encoding="utf-8"))
    types = [n["type"] for n in c_onestop["nodes"]]
    assert types == ["GameAssetPropStudio", "GameAssetProp3DStudio"]
    assert c_onestop["links"] == [[1, 1, 0, 2, 0, "IMAGE"]]
