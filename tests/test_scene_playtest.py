"""Check world-space movement, camera bounds and foreground coverage without model weights."""

import json

import numpy as np
import pytest
from PIL import Image, ImageDraw

from core import character_rig, scene_pack, scene_playtest as play, walk_cycle
from test_core_character_walk import spec, sprite


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    root = tmp_path_factory.mktemp("side_walk")
    row = spec()
    item, _ = character_rig.export_2d_rig_bundle(root, row, *sprite(), joint_caps=True)
    return root/row.run_id/item["export_dir"]


@pytest.fixture
def stage(tmp_path):
    spec = dict(scene_id="TEST", camera_mode="belt_scroller",
                walkable_top_ratio=.62, walkable_bottom_ratio=.90)
    size = (480, 256)
    planes = [Image.new("RGBA", size, color) for color in ("#d8dbc3", 0, 0, 0)]
    ImageDraw.Draw(planes[1]).rectangle((0, 82, 479, 170), "#cea685")
    ImageDraw.Draw(planes[2]).rectangle((0, 159, 479, 255), "#987452")
    ImageDraw.Draw(planes[3]).rectangle((214, 128, 226, 255), "#270c37")
    scene_pack.pack_scene(tmp_path, spec, planes)
    return tmp_path


def test_rgba_walk_uses_exported_textures_and_shared_hip_axis(bundle):
    skeleton = json.loads((bundle/"spine_skeleton.json").read_text("utf8"))
    parts = json.loads((bundle/"parts.json").read_text("utf8"))
    png = {p["path"]: (bundle/p["path"]).read_bytes() for p in parts["layers"]}
    frames = walk_cycle.rgba_frames(skeleton, parts, png)
    assert len(frames) == len({im.tobytes() for im in frames}) == 8
    assert len({im.size for im in frames}) == 1
    for im in frames:
        assert im.mode == "RGBA" and im.getchannel("A").getextrema() == (0, 255)
        assert im.getbbox()[3] >= im.height-2
    parts["layers"][0]["pivot"][0] += 10
    with pytest.raises(ValueError, match="pivot"):
        walk_cycle.rgba_frames(skeleton, parts, png)


@pytest.mark.parametrize("width", [480, 1600, 1601])
def test_camera_entire_travel_is_inside_every_png(width):
    layout = scene_pack.make_layout(dict(scene_id="TEST", camera_mode="belt_scroller",
                                         walkable_top_ratio=.62, walkable_bottom_ratio=.90),
                                    (width, 256))
    limit = play.camera_limit(layout)
    assert limit == layout["camera_dx_limit"]
    vw = layout["viewport"]["width"]
    for dx in range(-limit, limit+1):
        offsets = play.camera_offsets(layout, dx)
        for name, speed in scene_pack.PLANES:
            assert abs(offsets[name]-(width-vw)/2-dx*speed) <= .50001
            assert 0 <= offsets[name] and offsets[name]+vw <= width
    for dx in (-limit-1, limit+1):
        with pytest.raises(ValueError, match="parallax"):
            play.camera_offsets(layout, dx)


def test_replay_crosses_foreground_and_moves_in_depth(stage, bundle):
    data = play.render_playtest(stage, bundle)
    assert data == json.loads((stage/"preview_playtest.json").read_text("utf8"))
    assert data["uncovered_px"] == 0 and 0 < data["occluded_frames"] < 32
    assert (stage/"preview_playtest_sheet.png").is_file()
    samples = data["samples"]
    assert [s["pose"] for s in samples] == list(range(1, 9))*4
    assert all(a["world"][0] < b["world"][0] for a, b in zip(samples, samples[1:]))
    assert all(159 <= s["world"][1] < 230 for s in samples)
    assert np.ptp([s["world"][1] for s in samples]) > 24
    assert all(.34 <= s["height_ratio"] <= .40 for s in samples)
    assert samples[0]["occluded_px"] == samples[-1]["occluded_px"] == 0
    with Image.open(stage/"preview_playtest.gif") as gif:
        assert gif.n_frames == 32 and gif.info["loop"] == 0
        for i, sample in enumerate(samples):
            gif.seek(i)
            assert gif.info["duration"] == 100
            assert gif.size == (346, 256)
            if sample["occluded_px"]:
                # The chromatic post stays in front of the character at every crossing.
                pixel = gif.convert("RGB").getpixel((220-sample["crop_x"]["fg_props"], 186))
                assert np.allclose(pixel, [39, 12, 55], atol=10)


def test_full_scale_and_contact_shadow(stage, bundle):
    im, info = play.preview_standing(stage, bundle)
    assert im.size == (480, 256) and info["occluded_px"] == 0
    assert .34 <= info["height_ratio"] <= .40
    x, y = info["foot"]
    assert abs(info["bbox"][3]-y) <= 1
    assert im.getpixel((x, y+1))[0] < im.getpixel((0, y+1))[0]


def test_reject_invalid_track_and_partial_cycle(stage, tmp_path, bundle):
    with pytest.raises(ValueError, match="cycles"):
        play.render_playtest(stage, bundle, frames=7)
    (tmp_path/"spine_skeleton.json").write_text("{}", encoding="utf8")
    (tmp_path/"parts.json").write_text("{}", encoding="utf8")
    with pytest.raises(ValueError, match="walk track"):
        play.render_playtest(stage, tmp_path)


def test_no_external_png_paths(stage, bundle):
    path = stage/"level_layout.json"
    layout = json.loads(path.read_text("utf8"))
    layout["layers"][0]["path"] = "../outside.png"
    path.write_text(json.dumps(layout), "utf8")
    with pytest.raises(ValueError, match="escapes"):
        play.render_playtest(stage, bundle)
