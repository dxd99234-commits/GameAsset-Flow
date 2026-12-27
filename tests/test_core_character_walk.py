"""Model-free checks of the right-facing walk rig, its drawing order and exported loop."""

import hashlib
import json
import math
from dataclasses import replace

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageSequence

from test_nodes_v3 import Tensor, plugin

from core import character_rig as rig
from core import walk_cycle
from core.rig_formats import read_psd_layers

ORDER = ("upper_arm_l", "lower_arm_l", "calf_l", "thigh_l", "torso", "head",
         "calf_r", "thigh_r", "upper_arm_r", "lower_arm_r")


def sprite():
    im = Image.new("RGBA", (324, 530))
    draw = ImageDraw.Draw(im)
    p = {"nose": (181, 70, .97)}
    draw.ellipse((134, 28, 200, 100), fill="#ffd5b6")
    draw.rectangle((144, 86, 173, 126), fill="tan")
    draw.polygon([(116, 107), (199, 107), (199, 261), (119, 261)], fill="#375183")
    for side, sign in (("left", 1), ("right", -1)):
        def point(name, x, y):
            p[side+"_"+name] = (x, y, .97)
            return x, y

        point("eye", 173+sign*12, 54)
        point("ear", 166+sign*26, 66)
        arm = [point("shoulder", 160+sign*40, 123), point("elbow", 160+sign*82, 175),
               point("wrist", 160+sign*129, 231)]
        leg = [point("hip", 160+sign*24, 253), point("knee", 160+sign*43, 362),
               point("ankle", 160+sign*58, 470)]
        draw.line(arm, fill="#d79756fe", width=23, joint="curve")
        draw.line(leg, fill="#385b68fe", width=38, joint="curve")
        x, y = leg[-1]
        draw.rectangle((x-13, y-7, x+34, y+17), fill="brown")
    return im, p


def spec():
    return rig.load_characters(limit=1, rig_view=rig.THREE_QUARTER)[0]


def test_view_selection_and_old_contract():
    front = rig.load_characters(limit=1)[0]
    walk = spec()
    assert front.rig_view == "front_apose" and walk.rig_view == "three_quarter_right"
    assert front.seed == walk.seed and front.run_id != walk.run_id
    assert "A-pose" in front.apose_prompt and "35-55" in walk.apose_prompt
    assert "right" in walk.apose_prompt.lower() and "boot" in walk.apose_prompt.lower()
    assert walk.apose_prompt != front.apose_prompt and walk.description in walk.apose_prompt
    with pytest.raises(ValueError, match="rig_view"):
        rig.load_characters(rig_view="left")


def test_walk_coco_and_gaps():
    im, pts = sprite()
    a = rig.validate_three_quarter_rig(im, pts)
    assert a["passed"] and a["issues"] == []
    assert a == rig.validate_three_quarter_rig(im, [pts[n] for n in rig.COCO])
    assert a["pose_metrics"]["knee_gap_px"] > 12 and a["pose_metrics"]["right_toe_offset_px"] > 0
    assert not rig.validate_three_quarter_rig(im, dict(pts, left_hip=(1, 1, .9)))["passed"]


@pytest.mark.parametrize("key", rig.REQUIRED)
def test_mandatory_walk_keypoints(key):
    im, pts = sprite()
    x, y, _ = pts.pop(key)
    for bad in (pts, {**pts, key: (x, y, .349)}, {**pts, key: (x, y, float("nan"))}):
        gate = rig.validate_three_quarter_rig(im, bad)
        assert "missing_or_weak:"+key in gate["issues"]
        json.dumps(gate, allow_nan=False)


@pytest.mark.parametrize("bad, reason", [
    ("front", "not_facing_right"), ("left", "not_facing_right"),
    ("profile", "profile_or_hidden_far_side"), ("eyes", "profile_or_hidden_far_side"),
    ("ankle", "legs_crossed_or_together:ankle"), ("knees", "legs_crossed_or_together:knee"),
    ("touching", "legs_touch"), ("feet", "toe_not_right:right"),
    ("far", "arm_touches_body:left"), ("near", "arm_touches_body:right"),
    ("edge", "border_clipped"), ("rgb", "missing_alpha"), ("opaque", "opaque_background"),
    ("hole", "off_foreground:nose"),
])
def test_walk_rejections(bad, reason, tmp_path):
    im, p = sprite()
    draw = ImageDraw.Draw(im)
    if bad in ("front", "left"):
        p["nose"] = (173 if bad == "front" else 165, 70, .99)
    if bad == "profile":
        p["left_shoulder"], p["right_shoulder"] = (169, 123, .98), (158, 122, .98)
    if bad == "eyes":
        p["left_eye"] = (163, 54, .97)
    if bad == "ankle":
        p["left_ankle"], p["right_ankle"] = p["right_ankle"], p["left_ankle"]
    if bad == "knees":
        draw.rectangle((107, 350, 207, 373), fill="blue")
    if bad == "touching":
        draw.rectangle((102, 480, 218, 485), fill="blue")
    if bad == "feet":
        draw.rectangle((68, 460, 140, 490), fill=0)
        draw.rectangle((68, 460, 115, 487), fill="brown")
    if bad in ("far", "near"):
        draw.rectangle((160 if bad == "far" else 30, 220, 290 if bad == "far" else 161, 240),
                       fill="navy")
    if bad == "edge":
        draw.point((0, 3), fill="black")
    if bad == "rgb":
        im = im.convert("RGB")
    if bad == "opaque":
        im.putalpha(255)
    if bad == "hole":
        draw.point((181, 70), fill=0)
    gate = rig.validate_three_quarter_rig(im, p)
    assert not gate["passed"] and reason in gate["issues"]
    with pytest.raises(ValueError, match="rig gate"):
        rig.export_2d_rig_bundle(tmp_path, spec(), im, p)
    assert not list(tmp_path.iterdir())


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def saved(tmp_path_factory):
    root = tmp_path_factory.mktemp("walk")
    im, points = sprite()
    row = spec()
    item, slices = rig.export_2d_rig_bundle(root, row, im, points, input_root=root/"input",
                                              joint_caps=False)
    return root, row, item, slices, root/row.run_id/item["export_dir"]


def test_layer_order_and_pixel_exact_reassembly(saved):
    root, row, item, slices, directory = saved
    assert not (root/"input").exists()
    manifest = _read(root/row.run_id/"manifest.json")
    assert manifest["items"] == [json.loads(json.dumps(item))]
    assert item["rig_view"] == rig.THREE_QUARTER
    for rel, value in item["files"].items():
        assert hashlib.sha256((directory/rel).read_bytes()).hexdigest() == value
    assert tuple(slices.parts) == ORDER == rig.WALK_PARTS
    psd = read_psd_layers((directory/"character_rig.psd").read_bytes())
    assert tuple(key for key, *_ in psd) == ORDER
    restored = Image.new("RGBA", sprite()[0].size)
    for key, x, y, layer in psd:
        png = Image.open(directory/"parts"/(key+".png"))
        assert png.tobytes() == layer.tobytes()
        restored.alpha_composite(layer, (x, y))
    assert restored.tobytes() == sprite()[0].tobytes()
    assert rig.sheet_preview(slices).height > slices.parts_sheet.height


def test_walk_timeline_and_projected_stride(saved):
    skeleton = _read(saved[-1]/"spine_skeleton.json")
    assert tuple(slot["name"] for slot in skeleton["slots"]) == ORDER
    parents = {bone["name"]: bone.get("parent") for bone in skeleton["bones"]}
    assert parents["hip"] == "root" and parents["head"] == "torso"
    for suffix in ("_r", "_l"):
        assert parents["calf"+suffix] == "thigh"+suffix
        assert parents["upper_arm"+suffix] == "shoulder"+suffix
    tracks = skeleton["animations"]["walk"]["bones"]
    assert len({k["y"] for k in tracks["hip"]["translate"]}) > 1
    for name, track in tracks.items():
        expected = {"translate"} if name == "hip" else {"rotate"}
        if name.startswith("thigh"):
            expected.add("translate")
        assert set(track) == expected
        for typ, keys in track.items():
            assert [k["time"] for k in keys] == [i/10 for i in range(9)]
            field = "value" if typ == "rotate" else "y"
            assert keys[0][field] == keys[-1][field]
            assert all(np.isfinite(k[field]) for k in keys)
    positions = [walk_cycle._world(skeleton, i) for i in range(9)]
    assert positions[0] == positions[8]
    assert all(np.sign(positions[i]["calf_r"][0]-positions[i]["calf_l"][0]) == sign
               for i, sign in ((0, 1), (4, -1)))
    for i, sign in ((0, -1), (4, 1)):
        # Check an elbow with respect to its own shoulder, not the canvas centre.
        angle = positions[i]["upper_arm_r"][2]
        assert math.cos(angle)*sign > 0
    for name in ("thigh", "calf", "upper_arm", "lower_arm"):
        r = np.array([p[name+"_r"][2] for p in positions[:-1]])
        l = np.array([p[name+"_l"][2] for p in positions[:-1]])
        assert np.allclose(np.roll(r-r.mean(), 4), l-l.mean())


def test_exported_frames_match_replay(saved):
    directory = saved[-1]
    gif = Image.open(directory/"walk_cycle.gif")
    assert gif.n_frames == 8 and gif.info["loop"] == 0
    frames = []
    for frame in ImageSequence.Iterator(gif):
        assert frame.info["duration"] == 100
        frames.append(hashlib.sha256(frame.convert("RGB").tobytes()).hexdigest())
    assert len(set(frames)) == 8
    replay = rig.render_walk_cycle(directory)
    assert replay.gif == (directory/"walk_cycle.gif").read_bytes()
    assert replay.sheet.width > 3*replay.sheet.height
    assert replay.sheet.tobytes() == Image.open(directory/"walk_cycle_sheet.png").tobytes()
    assert replay.detail.tobytes() == Image.open(directory/"walk_joints.png").tobytes()


def test_no_overwrite_of_other_view(saved):
    root, row, item, _, directory = saved
    from test_core_character_rig import figure
    front = replace(row, rig_view=rig.FRONT)
    before = (root/row.run_id/"manifest.json").read_bytes()
    with pytest.raises(ValueError, match="separate rig"):
        rig.export_2d_rig_bundle(root, front, *figure())
    assert before == (root/row.run_id/"manifest.json").read_bytes()
    assert (directory/"walk_cycle.gif").exists()


def test_incompatible_parts_cannot_drive_walk(saved):
    directory = saved[-1]
    skeleton = _read(directory/"spine_skeleton.json")
    layout = _read(directory/"parts.json")
    frames = {p["path"]: (directory/p["path"]).read_bytes() for p in layout["layers"]}
    layout["layers"][0]["pivot"][0] += 1
    with pytest.raises(ValueError, match="pivot"):
        walk_cycle.render(skeleton, layout, frames)
    skeleton["slots"].reverse()
    with pytest.raises(ValueError, match="draw order"):
        walk_cycle.render(skeleton, layout, frames)


def test_two_canvas_dropdowns_and_mismatch(plugin, tmp_path):
    nodes = plugin.nodes
    for node in (nodes.GameCharacterCsvLoader, nodes.GameCharacterRigBuilder):
        field = next(i for i in node.define_schema().inputs if i.id == "rig_view")
        assert field.id == "rig_view" and field.optional
        assert field.default == "three_quarter_right"
        assert field.options == ["three_quarter_right", "front_apose"]
    batch = nodes.GameCharacterCsvLoader.execute(
        "examples/characters.csv", "canvas_character_rig", "CHAR_MIRA_001",
        1, 1, 42, True, rig_view=rig.THREE_QUARTER)
    row, = batch.result[0]
    assert row.run_id == "canvas_character_walk"
    assert row.rig_view == rig.THREE_QUARTER
    assert "three_quarter_right" in batch.result[3][0]
    with pytest.raises(ValueError, match="rig_view"):
        nodes.GameCharacterRigBuilder.execute(None, row, rig_view=rig.FRONT)
    assert not (tmp_path/"GameAsset-Flow").exists()


def test_walk_builder_returns_combined_preview(plugin, monkeypatch, tmp_path):
    nodes = plugin.nodes
    im, points = sprite()
    monkeypatch.setattr(nodes.folder_paths, "get_full_path", lambda *_: "local.onnx", raising=False)
    monkeypatch.setattr(nodes.folder_paths, "get_input_directory", lambda: str(tmp_path/"input"), raising=False)
    monkeypatch.setattr(nodes.pose_detector, "detect_pose", lambda *_: points)
    batch = Tensor(nodes.image_spec.to_pixels(im))
    result = nodes.GameCharacterRigBuilder.execute(batch, spec(), rig_view=rig.THREE_QUARTER)
    overlay, panel, text, relative = result.result
    assert result.ui["status"] == ["completed"] and json.loads(text)["passed"]
    assert overlay.values.shape[1:3] == (im.height, im.width)
    with Image.open(tmp_path/relative/"parts_sheet.png") as sheet:
        assert panel.values.shape[1] > sheet.height and panel.values.shape[2] == sheet.width
    assert (tmp_path/relative/"walk_cycle.gif").is_file()
    assert not (tmp_path/"input").exists()


def test_diagonal_sleeve_and_blocked_armpit():
    im, points = sprite()
    # An upper sleeve is level with the middle of the forearm. Air is
    # visible toward the hip, but not along a horizontal scan at that row.
    draw = ImageDraw.Draw(im)
    draw.polygon([(190, 152), (267, 193), (276, 208), (191, 208)], fill="navy")
    gate = rig.validate_three_quarter_rig(im, points)
    assert gate["passed"] and gate["pose_metrics"]["left_forearm_gap_px"] > 10
    draw.polygon([(190, 208), (267, 208), (209, 247), (190, 248)], fill="navy")
    assert rig.validate_three_quarter_rig(im, points)["pose_metrics"]["left_wrist_gap_px"] > 10
    blocked = rig.validate_three_quarter_rig(im, points)
    assert "arm_touches_body:left" in blocked["issues"]


def test_garment_colours_do_not_transfer():
    prompt = rig._walk_prompt({"style_prompt": "painterly"}, "Scout in a red jacket", "uniform")
    assert "red jacket" in prompt and "indigo" not in prompt
    prompt = rig._walk_prompt({"style_prompt": "painterly"}, "Scout", "uniform")
    assert "fitted jacket" in prompt and "indigo" not in prompt


def test_foot_contact_and_airborne_phases(saved):
    directory = saved[-1]
    sk = _read(directory/"spine_skeleton.json")
    layout = _read(directory/"parts.json")
    setup = walk_cycle._world(sk)
    floor = {}
    for part in layout["layers"]:
        name = part["name"]
        if name not in ("calf_r", "calf_l"):
            continue
        with Image.open(directory/part["path"]) as im:
            y, x = np.nonzero(np.asarray(im.getchannel("A")) >= 32)
        x = x+part["x"]+.5-part["pivot"][0]
        y = part["pivot"][1]-part["y"]-y-.5
        floor[name] = []
        for i in range(8):
            _, cy, angle = walk_cycle._world(sk, i)[name]
            a = angle-setup[name][2]
            floor[name].append(cy+np.min(x*math.sin(a)+y*math.cos(a)))
    a, b = floor["calf_r"], floor["calf_l"]
    assert np.ptp(np.minimum(a, b)) < .001
    assert a[2] < b[2] and a[6] > b[6]
    for i in (0, 4):
        assert abs(a[i]-b[i]) < .001