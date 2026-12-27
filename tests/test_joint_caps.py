"""Offline checks of the refined 3/4 rig, including occluded cloth on moving joints."""

import hashlib
import json

import numpy as np
import pytest
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

from core import character_rig as rig
from core import joint_caps
from core.hand_review import hand_panel
from core.rig_formats import read_psd_layers
from test_core_character_walk import spec, sprite

ORDER = ("upper_arm_l", "lower_arm_l", "calf_l", "thigh_l", "calf_r", "thigh_r",
         "torso", "head", "upper_arm_r", "lower_arm_r")
GOLD = (253, 239, 84, 255)


def clasp_sprite():
    image, points = sprite()
    # A bright clasp crossing the projection of the far shoulder.
    ImageDraw.Draw(image).rectangle((192, 120, 211, 141), fill=GOLD)
    return image, points


def full(part, size):
    result = Image.new("RGBA", size)
    result.paste(part.image, (part.x, part.y))
    return np.asarray(result)


@pytest.fixture(scope="module")
def sliced():
    return rig.slice_character_parts(*clasp_sprite(), rig_view=rig.THREE_QUARTER, joint_caps=True,
                                     articulated_feet=False)


def test_clasp_belongs_to_torso_even_across_far_pivot(sliced):
    image, _ = clasp_sprite()
    for key, layer in sliced.parts.items():
        pixels = full(layer, image.size)
        if key == "torso":
            assert np.all(pixels[120:142, 192:212] == GOLD)
        else:
            assert not np.any(np.all(pixels[..., :3] == GOLD[:3], axis=-1))
    # No clasp-shaped hole in the concealed sleeve.
    arm = full(sliced.parts["upper_arm_l"], image.size)
    assert arm[123, 200, 3] > 220
    assert not np.array_equal(arm[123, 200, :3], GOLD[:3])


@pytest.mark.parametrize("joint", sorted(set(ORDER)-{"torso"}))
def test_all_nine_caps_have_a_connected_underpainting(sliced, joint):
    info = sliced.joint_caps[joint]
    assert info["radius_px"] > 2 and info["underpaint_px"] > 20
    layer = sliced.parts[info["underpaint_layer"]]
    x, y = sliced.parts[joint].pivot
    alpha = np.asarray(layer.image)[..., 3]
    assert alpha[round(y)-layer.y, round(x)-layer.x] > 160
    assert ndi.label(alpha > 64, structure=np.ones((3, 3)))[1] == 1


@pytest.mark.parametrize("side", ["l", "r"])
def test_thigh_root_is_round_and_contains_trousers_behind_jacket(sliced, side):
    image, points = clasp_sprite()
    root = sliced.parts["thigh_"+side]
    leg = full(root, image.size)
    x, y = map(round, root.pivot)
    r = sliced.joint_caps[root.name]["radius_px"]
    counts = [int((leg[round(y-r*t), :, 3] > 100).sum()) for t in (1.3, 1.0, .65, .25)]
    assert counts[0] == 0 < counts[1] < counts[2] <= counts[3]
    # Trousers have an RGB signature distinct from the garment at the pivot.
    assert tuple(leg[y-10, x, :3]) == (56, 91, 104)
    assert tuple(leg[y-10, x, :3]) != image.getpixel((x, y-10))[:3]
    assert full(sliced.parts["torso"], image.size)[y-10, x, 3] == 255


def test_measured_radius_and_fabric_respond_to_image():
    image, points = sprite()
    pixels = np.array(image)
    y, x = np.indices(pixels.shape[:2])
    # Give trouser material a striped weave, keeping its alpha untouched.
    sel = (y > 265) & (y < 339) & (pixels[..., 3] > 0)
    pixels[..., 0][sel] = 12+((x[sel]//5) % 2)*60
    altered = rig.slice_character_parts(Image.fromarray(pixels), points, rig_view=rig.THREE_QUARTER,
                                         joint_caps=True)
    panel = full(altered.parts["thigh_r"], image.size)[238:247, 129:144]
    assert np.ptp(panel[..., 0]) > 15
    assert altered.joint_caps["thigh_r"]["radius_px"] > altered.joint_caps["lower_arm_r"]["radius_px"]
    assert np.all(panel[..., 3] >= 200)


def test_old_order_and_coverage_preserved_without_caps(sliced):
    legacy = rig.slice_character_parts(*clasp_sprite(), rig_view=rig.THREE_QUARTER, joint_caps=False)
    assert tuple(legacy.parts) == rig.WALK_PARTS and legacy.joint_caps is None
    assert tuple(sliced.parts) == ORDER == joint_caps.ORDER
    assert ORDER.index("thigh_l") < ORDER.index("thigh_r") < ORDER.index("torso")
    assert ORDER.index("upper_arm_l") < ORDER.index("torso") < ORDER.index("upper_arm_r")
    image, _ = clasp_sprite()
    restored = Image.new("RGBA", image.size)
    for p in sliced.parts.values():
        restored.alpha_composite(p.image, (p.x, p.y))
    assert restored.tobytes() == image.tobytes()


def test_psd_spine_and_hand_evidence_round_trip(tmp_path):
    row = spec()
    image, points = clasp_sprite()
    review = {"passed": True, "raw": "offline test fixture"}
    item, sl = rig.export_2d_rig_bundle(tmp_path, row, image, points, joint_caps=True,
                                        hand_review=review, articulated_feet=False)
    path = tmp_path/row.run_id/item["export_dir"]

    def data(name):
        return json.loads((path/name).read_text("utf8"))

    assert data("parts.json")["joint_caps"] == sl.joint_caps
    assert item["provenance"]["joint_caps"] is True
    assert data("hand_review.json") == data("rig_report.json")["hand_review"] == review
    assert item["rig_gate"]["hand_review"] == review
    with Image.open(path/"hand_detail.png") as panel:
        assert panel.tobytes() == hand_panel(image, points).tobytes()
    for name, sha in item["files"].items():
        assert hashlib.sha256((path/name).read_bytes()).hexdigest() == sha
    skeleton = data("spine_skeleton.json")
    assert skeleton["skeleton"]["spine"].startswith("4.2.")
    assert tuple(slot["name"] for slot in skeleton["slots"]) == ORDER
    layers = read_psd_layers((path/"character_rig.psd").read_bytes())
    assert tuple(k for k, *_ in layers) == ORDER
    restored = Image.new("RGBA", image.size)
    for k, x, y, layer in layers:
        with Image.open(path/"parts"/(k+".png")) as png:
            assert png.size == layer.size and png.tobytes() == layer.tobytes()
        restored.alpha_composite(layer, (x, y))
    assert restored.tobytes() == image.tobytes()
    assert rig.render_walk_cycle(path).gif == (path/"walk_cycle.gif").read_bytes()


@pytest.mark.parametrize("review", [{"passed": False}, {"passed": 1}, {}, "yes"])
def test_rejected_review_has_no_side_effects(tmp_path, review):
    with pytest.raises(ValueError, match="hand_review"):
        rig.export_2d_rig_bundle(tmp_path, spec(), *clasp_sprite(), joint_caps=True, hand_review=review)
    assert not list(tmp_path.iterdir())


def test_faint_matte_bridge_does_not_pull_sleeve_pixels_onto_torso(monkeypatch):
    names = list(rig.PARTS)
    block = np.repeat(np.arange(len(names), dtype=np.int8), 6)
    ids = np.tile(block, (10, 1))
    torso = names.index("torso")
    neighbour = names.index("upper_arm_l")
    ids[:, 0:6] = torso
    ids[:, 6:12] = neighbour
    # Restore all other regions irrespective of the canonical sort order.
    ids[:, 12:] = np.repeat([i for i in range(len(names)) if i not in (torso, neighbour)], 6)
    ids[4, 6:9] = torso
    alpha = np.full(ids.shape, 255, np.uint8)
    alpha[4, 6:8] = 4
    alpha[4, 8] = 29
    monkeypatch.setattr(rig, "_walk_owners", lambda x, y, *_: ids[y, x])
    monkeypatch.setattr(joint_caps, "chest_zone", lambda shape, _: np.zeros(shape, dtype=bool))
    result = rig._connected_owners(alpha, {}, {}, True, protect_chest=True)
    assert result[4, 8] == neighbour
    assert np.all(result >= 0)