"""Offline tests for the API graphs, framing and per-asset plan identity."""

import json
from pathlib import Path

import pytest
from PIL import Image

from core import style_guard, vlm_qc
from core.image_spec import previews
from core.quality_gate import check_candidate
from orchestrator.backends.base import Request
from orchestrator.cli import DEFAULT_GRAPH, main
from orchestrator.layout import lora_stack
from orchestrator.runner import Options, make_plan
from orchestrator.workflow import accepts_reference, bind, validate_workflow
from test_phase2_core import cfg

BASE = Path("workflows/00_full_frame_base_api.json")
CHAR = Path("workflows/02_character_consistency_api.json")
SCENE = Path("workflows/03_scene_multiview_api.json")


def graph_of(path):
    return json.loads(path.read_text(encoding="utf8"))


def plan_for(path, options=None, config=None):
    if path == CHAR:
        return make_plan(Path("examples/characters.csv"), BASE, config or cfg(), options or Options(),
                         limit=1, ref_workflow=path)
    return make_plan(Path("examples/scenes.csv"), BASE, config or cfg(), options or Options(),
                     location_group="FOG_QUAY", ref_workflow=path)


@pytest.mark.parametrize("path", [BASE, DEFAULT_GRAPH, CHAR, SCENE])
def test_pure_api_graph(path):
    assert main(["validate", "--workflow", str(path)]) == 0
    graph = graph_of(path)
    assert all(set(node) == {"class_type", "inputs"} for node in graph.values())
    assert accepts_reference(graph) == (path in (CHAR, SCENE))
    if path in (CHAR, SCENE):
        def upstream(node, field):
            return graph[node["inputs"][field][0]]
        condition = upstream(graph["7"], "positive")
        assert condition["class_type"] == "ReferenceLatent"
        encoder = upstream(condition, "latent")
        assert encoder["class_type"] == "VAEEncode"
        assert upstream(encoder, "pixels")["inputs"]["image"] == "{{reference}}"


def test_matte_foreground_polarity_and_model_binding():
    graph = graph_of(DEFAULT_GRAPH)
    models = cfg()["comfyui"]["models"]
    request = Request(graph, "bell", 1, 768, 768, models, [], None)
    nodes = bind(request)
    assert nodes["20"]["inputs"]["bg_removal_name"] == "BiRefNet-general.safetensors"
    assert nodes["21"]["inputs"] == {"bg_removal_model": ["20", 0], "image": ["8", 0]}
    assert nodes["22"] == {"class_type": "InvertMask", "inputs": {"mask": ["21", 0]}}
    assert nodes["23"]["inputs"] == {"alpha": ["22", 0], "image": ["8", 0]}
    assert nodes["9"]["inputs"]["images"] == ["23", 0]
    models["background_removal"] = None
    with pytest.raises(ValueError, match="background_removal"):
        bind(request)


@pytest.mark.parametrize("path,idx,field", [
    (DEFAULT_GRAPH, "20", "bg_removal_name"), (DEFAULT_GRAPH, "21", "bg_removal_model"),
    (DEFAULT_GRAPH, "22", "mask"), (CHAR, "11", "pixels"), (SCENE, "12", "latent"),
])
def test_graph_rejects_missing_inputs(path, idx, field):
    graph = graph_of(path)
    del graph[idx]["inputs"][field]
    with pytest.raises(ValueError, match="missing"):
        validate_workflow(graph)


@pytest.mark.parametrize("kind,wh", [("character", (192, 320)), ("scene", (320, 192))])
def test_full_frame_resolution_is_ordered_and_alpha_optional(kind, wh):
    im = Image.new("RGB", wh, "red")
    asset = check_candidate(im, kind, wh, "final")
    assert asset.report["passed"] and asset.image.size == wh
    assert check_candidate(im, kind, wh[::-1], "final").report["issues"] == ["resolution_mismatch"]
    assert check_candidate(Image.new("RGBA", wh), kind, wh, "final").report["issues"] == ["empty_alpha"]
    assert check_candidate(im, kind, wh, "generate").report["issues"] == ["generation_only"]
    thumb = previews(im).thumb128
    x0, y0, x1, y1 = thumb.getchannel("A").getbbox()
    assert (x1 - x0) / (y1 - y0) == pytest.approx(wh[0] / wh[1], abs=0.02)
    assert x0 + x1 == pytest.approx(128, abs=1) and y0 + y1 == pytest.approx(128, abs=1)


@pytest.mark.parametrize("path", [CHAR, SCENE])
def test_square_and_rectangle_overrides(path):
    for opts, expected in [(Options(size=704), (704, 704)),
                           (Options(width=1024, height=768), (1024, 768))]:
        plan = plan_for(path, opts)
        assert all((j.width, j.height) == j.target_size == expected for j in plan.jobs)
        assert plan.jobs[0].signature != plan_for(path).jobs[0].signature


@pytest.mark.parametrize("kwargs", [
    {"width": 640}, {"height": 640}, {"size": 640, "width": 640, "height": 640},
    {"width": 0, "height": 640}, {"size": 513}, {"size": 512.0}, {"size": 8200},
])
def test_bad_dimensions(kwargs):
    with pytest.raises(ValueError):
        Options(**kwargs)


def test_defaults_and_scoping():
    char = plan_for(CHAR).jobs
    assert len(char) == 6 and char[0].width < char[0].height and char[2].width > char[2].height
    assert not char[0].reference_id and all(j.reference_id == char[0].asset_id for j in char[1:])
    scenes = plan_for(SCENE).jobs
    assert len(scenes) == 4 and all(j.target_size == (1280, 720) and j.group == "FOG_QUAY" for j in scenes)
    assert not scenes[0].reference_id and all(j.reference_id == scenes[0].asset_id for j in scenes[1:])
    with pytest.raises(ValueError, match="location_group"):
        make_plan(Path("examples/scenes.csv"), BASE, cfg(), Options(), location_group="missing")
    with pytest.raises(ValueError, match="reference workflow"):
        make_plan(Path("examples/scenes.csv"), BASE, cfg(), Options(), ref_workflow=BASE)
    with pytest.raises(ValueError, match="approved"):
        plan_for(CHAR, Options(stage="generate"))


def test_asset_stack_merges_in_order_and_affects_only_used_jobs():
    config = cfg()
    models = config["comfyui"]["models"]
    models["loras"] = [{"name": "world", "weight": .65}]
    before = plan_for(SCENE, config=config)
    stack = [{"name": "world", "weight": .55}, {"name": "moon", "weight": .8}]
    models["asset_loras"] = {"SCENE_QUAY_004": stack, "SCENE_QUAY_003": []}
    plan = plan_for(SCENE, config=config)
    assert plan.jobs[0].loras == models["loras"] and plan.jobs[2].loras == []
    assert plan.jobs[3].loras == stack and "asset_loras" not in plan.models
    assert [a.signature != b.signature for a, b in zip(before.jobs, plan.jobs)] == [False, False, True, True]
    graph = bind(Request(plan.ref_graph, "harbour", 1, 1280, 720, plan.models, stack, b"x"), "ref.png")
    assert graph["7"]["inputs"]["model"] == ["ga_lora_1", 0]
    assert graph["ga_lora_1"]["inputs"]["model"] == ["ga_lora_0", 0]
    assert graph["ga_lora_0"]["inputs"]["strength_model"] == .55


@pytest.mark.parametrize("bad", ["wrong", [{}], [{"name": "", "weight": .7}],
                                 [{"name": "x", "weight": float("inf")}], [{"name": "x", "weight": True}]])
def test_malformed_lora(bad):
    with pytest.raises(ValueError):
        lora_stack([], {"a": bad}, "a")


def test_guide_and_review_are_specific_to_the_asset():
    assert "silhouette" not in plan_for(CHAR).jobs[0].prompt.lower()
    assert "blank face" in vlm_qc.review_prompt("Mira", "character")
    assert "landmark" in vlm_qc.review_prompt("Quay", "scene")
    assert vlm_qc.review_prompt("bell") == vlm_qc.review_prompt("bell", "prop")
    with pytest.raises(ValueError):
        style_guard.build_prompt("test", category="bell", style_override={"bad": "override"})
