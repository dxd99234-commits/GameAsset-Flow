"""Offline visual-gate tests. No model, GPU or installation required."""

import hashlib
import json
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from core import hand_review as review
from test_core_character_walk import sprite, spec
from test_nodes_v3 import plugin, Tensor


def result():
    return {side: dict(readable=True, palm_to_camera=False, reversed_thumb=False,
                       malformed_fingers=False, observation="curled fingers")
            for side in ("near", "far")}


@pytest.mark.parametrize("side", ["near", "far"])
@pytest.mark.parametrize("key", ["readable", "palm_to_camera", "reversed_thumb", "malformed_fingers"])
def test_each_side_must_clear_all_hand_checks(side, key):
    record = result()
    record[side][key] = not record[side][key]
    panel = review.hand_panel(*sprite())
    raw = json.dumps(record)
    r = review.assess(raw, panel)
    assert r["raw"] == raw and not r["passed"]
    assert r["issues"] == [("unreadable" if key == "readable" else key)+":"+side]


@pytest.mark.parametrize("bad", ["null", "[]", "{}", "OK", '{"near":{}, "near":{}}',
                                 json.dumps(result()).replace("false", "0"),
                                 json.dumps(result()).replace("true", '"yes"'),
                                 json.dumps(result()).replace("curled fingers", " ")])
def test_non_boolean_or_missing_hand_output_fails_closed(bad):
    res = review.assess(bad, review.hand_panel(*sprite()))
    assert not res["passed"] and res["raw"] == bad
    assert "invalid_hand_review" in res["issues"]


def test_review_panel_is_not_mirrored():
    im, points = sprite()
    im.putpixel(tuple(points["right_wrist"][:2]), (255, 0, 0, 255))
    p = review.hand_panel(im, points)
    raw = "```json\n"+json.dumps(result())+"\n```"
    parsed = review.assess(raw, p)
    assert parsed["passed"]
    assert parsed["panel_sha256"] == hashlib.sha256(p.tobytes()).hexdigest()
    rgb = np.asarray(p)[44:]
    marker = (rgb[..., 0] > 245) & (rgb[..., 1] < 20)
    assert marker[:, :512].any() and not marker[:, 512:].any()


def test_pose_then_hand_check_then_publish_in_comfy(plugin, tmp_path, monkeypatch):
    nodes = plugin.nodes
    calls, answer = [], result()
    monkeypatch.setattr(nodes.folder_paths, "get_full_path", lambda *_: "test.onnx", raising=False)
    monkeypatch.setattr(nodes.folder_paths, "get_input_directory", lambda: str(tmp_path/"unused"), raising=False)
    image, points = sprite()
    monkeypatch.setattr(nodes.pose_detector, "detect_pose", lambda *_: points)
    clip = object()

    def generate(**kwargs):
        assert kwargs["clip"] is clip and kwargs["prompt"] == review.PROMPT
        assert kwargs["images"]["image1"].values.shape == (1, 552, 1024, 3)
        assert kwargs["sampling_mode"] == {"sampling_mode": "off"}
        calls.append(kwargs["max_length"])
        return SimpleNamespace(args=(json.dumps(answer), ""))

    monkeypatch.setitem(sys.modules, "comfy_extras", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "comfy_extras.nodes_textgen",
                        SimpleNamespace(TextGenerateV2=SimpleNamespace(execute=generate)))
    node = nodes.GameCharacterRigBuilder
    assert any(p.id == "hand_clip" and p.optional for p in node.define_schema().inputs)
    tensor = Tensor(nodes.image_spec.to_pixels(image))
    nose = points.pop("nose")
    assert node.execute(tensor, spec(), hand_clip=clip).ui["status"] == ["blocked"]
    assert calls == []
    points["nose"] = nose
    answer["near"]["palm_to_camera"] = True
    blocked = node.execute(tensor, spec(), hand_clip=clip)
    assert blocked.ui["status"] == ["blocked"]
    assert json.loads(blocked.result[2])["hand_review"]["raw"] == json.dumps(answer)
    assert not list(tmp_path.glob("**/manifest.json"))
    answer["near"]["palm_to_camera"] = False
    ok = node.execute(tensor, spec(), hand_clip=clip)
    assert ok.ui["status"] == ["completed"] and calls == [512, 512]
    d = tmp_path/ok.result[3]
    assert json.loads((d/"hand_review.json").read_text("utf8"))["passed"]
    caps = json.loads((d/"parts.json").read_text("utf8"))["joint_caps"]
    assert len(caps) == 11 and len(set(caps) - {"foot_l", "foot_r"}) == 9
    assert all(caps[foot]["underpaint_px"] > 0 for foot in ("foot_l", "foot_r"))
    assert not (tmp_path/"unused").exists()


def test_no_open_hand_instruction_in_walk_prompt():
    prompt = spec().apose_prompt.lower()
    assert "empty and open" not in prompt and "palms open" not in prompt
    assert "curled" in prompt and "thumbs forward" in prompt
    assert "clavicle" in prompt and "brooch" in prompt