"""Exercise the shipped Spine tracks and stage replay without any model runtime."""

import json
import math

import numpy as np
import pytest
from PIL import Image

from core import character_rig, scene_layers, scene_playtest, walk_cycle
from test_core_character_walk import spec, sprite
from test_scene_layers import SPEC, plates


def export(root, articulated):
    row = spec()
    item, data = character_rig.export_2d_rig_bundle(
        root, row, *sprite(), joint_caps=True, articulated_feet=articulated)
    path = root / row.run_id / item["export_dir"]
    return path, json.loads((path/"spine_skeleton.json").read_text("utf8")), data


@pytest.fixture(scope="module")
def rig12(tmp_path_factory):
    return export(tmp_path_factory.mktemp("gait"), True)


@pytest.mark.parametrize("name,delay", [("foot_r", 0), ("foot_l", 4)])
def test_spine_world_sole_pitch_and_contact_height(rig12, name, delay):
    _, sk, slices = rig12
    tracks = sk["animations"]["walk"]["bones"]
    keys = tracks[name]["rotate"]
    assert [key["time"] for key in keys] == [i/10 for i in range(9)]
    assert keys[0]["value"] == keys[-1]["value"]
    assert all(-35 <= key["value"] <= 30 for key in keys)
    rest = walk_cycle._world(sk)
    part = slices.parts[name]
    # The synthetic boot has a perfectly level outsole in the setup pose.
    y, x = np.nonzero(np.array(part.image.getchannel("A")) >= 32)
    dx, dy = x+part.x+.5-part.pivot[0], part.pivot[1]-part.y-y-.5
    floor = min(sk["skeleton"]["height"]-p.y-.5-
                np.where(np.asarray(p.image.getchannel("A")) >= 32)[0].max()
                for n, p in slices.parts.items() if n.startswith("foot_"))
    angles, clearances = [], []
    for phase in range(8):
        _, h, radians = walk_cycle._world(sk, (phase+delay) % 8)[name]
        delta = radians-rest[name][2]
        angles.append(math.degrees(math.atan2(math.sin(delta), math.cos(delta))))
        clearances.append(h+(dx*math.sin(delta)+dy*math.cos(delta)).min()-floor)
    assert angles[:5] == pytest.approx([12, 0, 0, -12, -22], abs=1e-4)
    assert clearances[:5] == pytest.approx([0]*5, abs=1e-3)
    assert 0 < clearances[5] < clearances[6] and 0 < clearances[7] < clearances[6]
    assert angles[5] < angles[6] < angles[7] < angles[0]


def test_sole_uses_alpha_contour_and_ignores_subthreshold_noise():
    image = Image.new("RGBA", (91, 105), (100, 100, 100, 31))
    for x in range(5, 85):
        image.putpixel((x, 99-x), (55, 50, 42, 32))
    assert walk_cycle.sole_angle(image, 10) == pytest.approx(45)
    with pytest.raises(ValueError, match="boot sole"):
        walk_cycle.sole_angle(image, 103)


def test_legacy_and_articulated_packages_play_side_by_side(tmp_path):
    legacy, sk, _ = export(tmp_path, False)
    new, _, _ = export(tmp_path, True)
    assert legacy != new and len(sk["slots"]) == 10
    assert not any(n.startswith("foot_") for n in sk["animations"]["walk"]["bones"])
    for folder in (legacy, new):
        frames = scene_playtest._sprites(folder)
        assert len({f.tobytes() for f in frames}) == 8


def test_finished_stage_replay_is_pixel_exact(tmp_path, plates):
    spec_data = dict(SPEC, parallax_preset="harbor_4")
    _, _, result = scene_layers.export_stage(tmp_path, "replay", spec_data, *plates[:3],
                                             plates[3:], packed_layers=True)
    folder = tmp_path/result["directory"]
    for source, name in zip(plates, scene_playtest.LAYERS, strict=True):
        with Image.open(next(folder.glob("??_"+name+".png"))) as saved:
            assert saved.convert("RGBA").tobytes() == source.tobytes()
    with pytest.raises(ValueError, match="one assembled"):
        scene_layers.export_stage(tmp_path, "replay", spec_data, *plates[:3],
                                  plates[3:]*2, packed_layers=True)


def test_walk_defaults_to_independent_feet_without_a_hand_model(tmp_path):
    row = spec()
    item, pieces = character_rig.export_2d_rig_bundle(tmp_path, row, *sprite())
    assert len(pieces.parts) == 12 and len(pieces.joint_caps) == 11
    assert item["provenance"]["articulated_feet"] is True
    assert "hand_review" not in item["rig_gate"]
    assert len(scene_playtest._sprites(tmp_path / row.run_id / item["export_dir"])) == 8
