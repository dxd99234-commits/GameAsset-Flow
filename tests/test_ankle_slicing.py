"""Model-free checks of the independent boot surfaces and ankle joints."""

import math

import numpy as np
import pytest
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

from core import character_rig as rig, joint_caps
from core.rig_formats import layered_psd, read_psd_layers, spine_json
from test_core_character_rig import figure
from test_core_character_walk import sprite


ORDER = ("upper_arm_l", "lower_arm_l", "foot_l", "calf_l", "thigh_l", "foot_r",
         "calf_r", "thigh_r", "torso", "head", "upper_arm_r", "lower_arm_r")


@pytest.fixture(scope="module")
def rigged():
    return rig.slice_character_parts(*sprite(), rig_view=rig.THREE_QUARTER, joint_caps=True)


def _restore(parts, size):
    result = Image.new("RGBA", size)
    for part in parts.values():
        result.alpha_composite(part.image, (part.x, part.y))
    return result


def test_twelve_planes_have_identical_png_psd_and_spine_order(rigged):
    original, _ = sprite()
    assert tuple(rigged.parts) == joint_caps.ORDER_12 == ORDER
    assert len(rigged.joint_caps) == len(list(joint_caps._joints(rigged.axes))) == 11
    assert _restore(rigged.parts, original.size).tobytes() == original.tobytes()
    layers = read_psd_layers(layered_psd(original.size, rigged.parts))
    spine = spine_json(original.size, rigged.axes, rigged.parts)
    assert [slot["name"] for slot in spine["slots"]] == list(ORDER)
    for part, (name, x, y, image) in zip(rigged.parts.values(), layers, strict=True):
        assert (name, x, y, image.size) == (part.name, part.x, part.y, part.image.size)
        assert image.tobytes() == part.image.tobytes()


@pytest.mark.parametrize("side", ("left", "right"))
def test_measured_foot_axis_uses_ankle_and_visible_toe(rigged, side):
    original, points = sprite()
    ankle = points[side+"_ankle"][:2]
    name, calf = "foot_"+side[0], "calf_"+side[0]
    start, toe = rigged.axes[name]
    assert start == rigged.parts[name].pivot == ankle == rigged.axes[calf][1]
    assert ankle[0]+31 <= toe[0] <= ankle[0]+34
    assert ankle[1]+4 <= toe[1] <= ankle[1]+13
    assert (calf, name, points[side+"_knee"][:2]) in joint_caps._joints(rigged.axes)
    bones = spine_json(original.size, rigged.axes, rigged.parts)["bones"]
    bone = next(b for b in bones if b["name"] == name)
    assert bone["parent"] == calf
    assert bone["length"] == pytest.approx(math.dist(start, toe))
    assert bone["x"] == pytest.approx(math.dist(*rigged.axes[calf]))
    assert bone["y"] == pytest.approx(0, abs=1e-5)


def test_long_upturned_toe_does_not_enlarge_shaft_or_jump_to_opposite_leg(rigged):
    image, points = sprite()
    # The red toe projects beyond the ankle midpoint and above the cut.
    ImageDraw.Draw(image).rectangle((134, 463, 180, 487), fill="#ff0403")
    updated = rig.slice_character_parts(image, points, rig_view=rig.THREE_QUARTER, joint_caps=True)
    for name, part in updated.parts.items():
        rgba = np.asarray(part.image)
        count = np.all(rgba == (255, 4, 3, 255), axis=-1).sum()
        assert count == (47*25 if name == "foot_r" else 0)
    assert updated.axes["foot_r"][1][0] >= 178
    assert updated.axes["foot_l"] == rigged.axes["foot_l"]
    old = rigged.joint_caps["foot_r"]["radius_px"]
    assert abs(updated.joint_caps["foot_r"]["radius_px"]-old) <= 1
    assert _restore(updated.parts, image.size).tobytes() == image.tobytes()


@pytest.mark.parametrize("side", ("l", "r"))
def test_rounded_boot_overlap_through_full_ankle_sweep(rigged, side):
    boot, shaft = (rigged.parts[k+"_"+side] for k in ("foot", "calf"))
    info = rigged.joint_caps[boot.name]
    radius = info["radius_px"]
    assert info["underpaint_layer"] == boot.name and info["underpaint_px"] > radius**2
    a = np.asarray(boot.image.getchannel("A")) >= 128
    x, y = map(round, boot.pivot)
    assert a[round(y-boot.y-radius*.8)].sum() < a[y-boot.y].sum()
    assert a[round(y-boot.y-radius*.8), x-boot.x]
    # The toe and heel belong to the moving part, including the top of the toe.
    for dx, dy in ((-12, 15), (32, -6), (33, 15)):
        assert a[y+dy-boot.y, x+dx-boot.x]
    size, center = (128, 128), (64, 64)
    shoe = Image.new("RGBA", size)
    shoe.paste(boot.image, (boot.x-x+64, boot.y-y+64))
    yy, xx = np.ogrid[-64:64, -64:64]
    # The blocky heel in the source drawing lies closer to the pivot
    # than the shin edge. Measure the truly opaque inscribed socket.
    original = np.asarray(sprite()[0].getchannel("A"))
    inset = ndi.distance_transform_edt(original >= 224)[y, x] - 2
    assert inset >= .5*radius
    socket = np.hypot(xx, yy) < inset
    for angle in range(-35, 31):
        rotated = shoe.rotate(angle, center=center, resample=Image.Resampling.BICUBIC)
        rotated.alpha_composite(shaft.image, (shaft.x-x+64, shaft.y-y+64))
        alpha = np.asarray(rotated.getchannel("A"))
        assert alpha[socket].min() >= 224, angle
        assert ndi.label(alpha >= 32, structure=np.ones((3, 3)))[1] == 1, angle


def test_partial_alpha_and_saturated_colours_preserve_original_setup():
    image, points = sprite()
    pixels = np.array(image)
    rng = np.random.default_rng(8662)
    for x in (102, 218):
        section = pixels[456:470, x-10:x+10]
        section[..., :3] = rng.integers(0, 256, section[..., :3].shape, dtype=np.uint8)
        section[..., 3] = rng.integers(40, 256, section[..., 3].shape, dtype=np.uint8)
    updated = rig.slice_character_parts(Image.fromarray(pixels), points,
                                        rig_view=rig.THREE_QUARTER, joint_caps=True)
    assert _restore(updated.parts, image.size).tobytes() == pixels.tobytes()


def test_front_and_legacy_walking_modes_still_have_ten_parts():
    front = rig.slice_character_parts(*figure(), joint_caps=True)
    old_walk = rig.slice_character_parts(*sprite(), rig_view=rig.THREE_QUARTER, joint_caps=False)
    capped = rig.slice_character_parts(*sprite(), rig_view=rig.THREE_QUARTER,
                                       joint_caps=True, articulated_feet=False)
    assert tuple(front.parts) == rig.PARTS
    assert tuple(old_walk.parts) == rig.WALK_PARTS
    assert tuple(capped.parts) == joint_caps.ORDER and len(capped.joint_caps) == 9
    for legacy in (front, old_walk, capped):
        assert len(legacy.parts) == 10
        assert "foot_l" not in legacy.axes and "foot_r" not in legacy.axes