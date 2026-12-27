"""Synthetic, deterministic CPU checks. No model or ComfyUI installation is used."""

import hashlib
import json
import math
from dataclasses import FrozenInstanceError, replace
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from core import character_rig as rig
from core import pose_detector, prop_batch, turnaround
from core.rig_formats import layered_psd, read_psd_layers


def figure():
    image = Image.new("RGBA", (320, 530))
    draw = ImageDraw.Draw(image)
    points = {"nose": (160, 64, .98)}
    draw.ellipse((128, 23, 192, 102), fill="#ffd9ae")
    draw.rectangle((145, 86, 175, 120), fill="tan")
    draw.polygon([(113, 110), (207, 110), (196, 265), (124, 265)], fill="#327193")
    for side, sign in (("left", 1), ("right", -1)):
        def point(name, delta, y):
            points[f"{side}_{name}"] = 160+sign*delta, y, .94
            return points[f"{side}_{name}"][:2]

        point("eye", 12, 52)
        point("ear", 28, 62)
        arm = [point("shoulder", 46, 120), point("elbow", 87, 175), point("wrist", 130, 230)]
        leg = [point("hip", 30, 258), point("knee", 39, 365), point("ankle", 43, 478)]
        draw.line(arm, fill="gold", width=23, joint="curve")
        draw.line(leg, fill="#88663d", width=34, joint="curve")
        x, y = leg[-1]
        draw.rectangle((x-20, y-8, x+20, y+19), fill="brown")
    return image, points


def character():
    return rig.load_characters(limit=1, use_art_notes=False)[0]


def test_sheet_tiers_identity_and_composition(tmp_path):
    rows = rig.load_characters(use_art_notes=False)
    assert [r.tier for r in rows] == ["SSR", "SR", "R", "R", "group"]
    assert rows[2].steps == ("front",) and rows[-1].apose_prompt == ""
    assert rows[0].seed == prop_batch.derive_seed(42, rows[0].asset_id)
    assert len({r.seed for r in rows}) == len(rows)
    assert rig.load_characters(start_row=2, limit=2, use_art_notes=False) == rows[1:3]
    assert rig.load_characters(asset_id=rows[1].asset_id, limit=1, use_art_notes=False) == rows[1:2]
    assert rig.load_characters(start_row=99) == []
    assert rows[0].outfit_variants == ("日常巡钟服", "满月祭礼袍")
    with pytest.raises(FrozenInstanceError):
        rows[0].tier = "R"
    (tmp_path / "config.example.yaml").write_text("art_notes:\n  NEW: painter\n", encoding="utf8")
    sheet = ",".join(rig.COLUMNS) + '\nNEW,Ａ,SR,false,R,"short hair, boots",travel,fantasy_handpainted@v1'
    row, = rig.load_characters("../bad.csv", project_root=tmp_path, csv_text="\ufeff"+sheet)
    assert row.description.startswith("painter. ") and row.tier == "R"
    assert "short hair, boots" in row.apose_prompt and "Mira" not in row.apose_prompt
    for term in ("A-pose", "front", "eye height", "30-45", "uncrossed", "boot soles", "no cast shadows"):
        assert term in row.apose_prompt


@pytest.mark.parametrize("options", [
    dict(csv_path="../characters.csv"), dict(asset_id="missing"), dict(limit=-1),
    dict(start_row=0), dict(run_id="../bad"), dict(csv_text="bad,header"), dict(base_seed=-1),
])
def test_invalid_sheet(options):
    with pytest.raises(ValueError):
        rig.load_characters(**options)


def test_duplicate_and_malformed_sheet():
    lines = (Path(__file__).parents[1] / rig.DEFAULT_CSV).read_text(encoding="utf8").splitlines()
    with pytest.raises(ValueError, match="duplicate"):
        rig.load_characters(csv_text="\n".join([lines[0], lines[1], lines[1].replace("CHAR", "char")]))
    with pytest.raises(ValueError):
        rig.load_characters(csv_text="\n".join([lines[0], lines[1]+",extra"]))


def test_gate_coco_dict_and_ordered_list():
    image, p = figure()
    report = rig.validate_apose_rig(image, p)
    assert report["passed"] and report["issues"] == []
    assert report == rig.validate_apose_rig(image, [p[k] for k in rig.COCO])
    assert 36 < report["arm_spread_deg"]["left"] < 38
    assert report["pose_metrics"]["right_wrist_gap_px"] > 40


@pytest.mark.parametrize("key", rig.REQUIRED)
def test_missing_and_low_confidence(key):
    image, p = figure()
    for score in (.1, float("nan")):
        p[key] = (0, 0, score)
        report = rig.validate_apose_rig(image, p)
        assert "missing_or_weak:"+key in report["issues"]
        json.dumps(report, allow_nan=False)
    del p[key]
    assert not rig.validate_apose_rig(image, p)["passed"]


@pytest.mark.parametrize("what,issue", [
    ("close", "arm_spread:left"), ("cover", "arm_touches_body:left"),
    ("edge", "border_clipped"), ("side", "not_frontal"), ("hips", "tilted_hip"),
    ("shoulders", "tilted_shoulder"), ("cross", "legs_crossed_or_together"),
    ("rgb", "missing_alpha"), ("opaque", "opaque_background"), ("empty", "empty_alpha"),
])
def test_rig_rejects_unusable_sources(what, issue, tmp_path):
    image, p = figure()
    if what == "close":
        p["left_wrist"] = (209, 233, .99)
    elif what == "cover":
        ImageDraw.Draw(image).rectangle((158, 210, 290, 240), fill="blue")
    elif what == "edge":
        image.putpixel((160, 0), (255, 255, 255, 255))
    elif what == "side":
        p["left_shoulder"] = (130, 120, .97)
    elif what == "hips":
        p["left_hip"] = (188, 302, .94)
    elif what == "shoulders":
        p["left_shoulder"] = (206, 155, .93)
    elif what == "cross":
        p["left_ankle"], p["right_ankle"] = p["right_ankle"], p["left_ankle"]
    elif what == "rgb":
        image = image.convert("RGB")
    else:
        image.putalpha(255 if what == "opaque" else 0)
    report = rig.validate_apose_rig(image, p)
    assert not report["passed"] and issue in report["issues"]
    with pytest.raises(ValueError, match="rig gate"):
        rig.export_2d_rig_bundle(tmp_path, character(), image, p)
    assert not list(tmp_path.iterdir())


def test_parts_recompose_and_overlap():
    image, points = figure()
    image.putpixel((155, 56), (100, 50, 75, 90))
    slices = rig.slice_character_parts(image, points)
    assert tuple(slices.parts) == rig.PARTS and len(slices.parts) == 10
    assert slices.rig_preview.size == image.size and slices.parts_sheet.width > image.width
    reassembled = Image.new("RGBA", image.size)
    count = np.zeros((image.height, image.width), np.int16)
    for part in slices.parts.values():
        assert part.image.mode == "RGBA" and part.image.getbbox() == (0, 0, *part.image.size)
        reassembled.alpha_composite(part.image, dest=(part.x, part.y))
        count[part.y:part.y+part.image.height, part.x:part.x+part.image.width] += (
            np.asarray(part.image)[..., 3] > 0
        )
    assert reassembled.tobytes() == image.tobytes()
    assert count[175, 247] >= 2 and count[365, 121] >= 2
    assert not count[0].any()
    with pytest.raises(ValueError):
        rig.slice_character_parts(image, points, overlap_px=-1)


def test_spine_setup_pose_matches_pixel_centres(tmp_path):
    image, points = figure()
    spec = character()
    item, slices = rig.export_2d_rig_bundle(tmp_path, spec, image, points)
    root = tmp_path / spec.run_id / item["export_dir"]
    data = json.loads((root/"spine_skeleton.json").read_text())
    assert data["skeleton"]["spine"].startswith("4.") and data["skins"][0]["name"] == "default"
    assert [v["name"] for v in data["slots"]] == list(rig.PARTS)
    bones, world = {}, {}

    def forward(parent, obj):
        x, y, a = world[parent]
        v = complex(obj["x"], obj["y"])*complex(math.cos(a), math.sin(a))
        return x+v.real, y+v.imag, a+math.radians(obj["rotation"])

    for bone in data["bones"]:
        key = bone["name"]
        bones[key] = bone
        if key == "root":
            world[key] = (0., 0., 0.)
            continue
        assert bone["parent"] in world and (bone["length"] > 0 or key == "hip")
        world[key] = forward(bone["parent"], bone)
    assert bones["shoulder_l"]["parent"] == bones["head"]["parent"] == "torso"
    assert bones["lower_arm_l"]["parent"] == "upper_arm_l"
    assert bones["upper_arm_l"]["parent"] == "shoulder_l"
    assert bones["torso"]["parent"] == "hip" and bones["hip"]["parent"] == "root"
    for slot in data["slots"]:
        name = slot["name"]
        part = slices.parts[name]
        ax, ay = part.pivot
        assert world[slot["bone"]][:2] == pytest.approx((ax-image.width/2, image.height-ay), abs=1e-4)
        a = data["skins"][0]["attachments"][name][slot["attachment"]]
        x, y, angle = forward(slot["bone"], a)
        assert math.cos(angle) == pytest.approx(1.)
        assert x+image.width/2-a["width"]/2 == pytest.approx(part.x, abs=1e-4)
        assert image.height-y-a["height"]/2 == pytest.approx(part.y, abs=1e-4)
        assert (root/data["skeleton"]["images"]/(a["path"]+".png")).is_file()


def test_psd_round_trip_and_extension_layers(tmp_path):
    image, points = figure()
    extra = Image.new("RGBA", image.size)
    ImageDraw.Draw(extra).rectangle((109, 108, 210, 145), fill="#4187ad80")
    changed = Image.new("RGBA", image.size)
    ImageDraw.Draw(changed).ellipse((127, 25, 192, 99), fill="gold")
    spec = character()
    item, slices = rig.export_2d_rig_bundle(tmp_path, spec, image, points,
                                           extra_layers={"head": changed, "shawl": ("torso", extra)})
    base = tmp_path/spec.run_id/item["export_dir"]
    psd = (base/"character_rig.psd").read_bytes()
    assert Image.open(BytesIO(psd)).size == image.size
    layers = read_psd_layers(psd)
    assert [l[0] for l in layers] == list(rig.PARTS)+["shawl"]
    assert slices.parts["shawl"].bone == "torso" and slices.parts["head"].y == 25
    for name, x, y, im in layers:
        part = slices.parts[name]
        assert (x, y, im.size) == (part.x, part.y, part.image.size)
        with Image.open(base/"parts"/(name+".png")) as png:
            assert im.tobytes() == png.tobytes() == part.image.tobytes()
    with pytest.raises(ValueError):
        read_psd_layers(psd[:-3])
    with pytest.raises(ValueError):
        rig.slice_character_parts(image, points, extra_layers={"../unsafe": extra})


def test_atomic_manifest_and_reference(tmp_path, monkeypatch):
    spec = character()
    image, points = figure()
    run = tmp_path/spec.run_id
    ref = tmp_path/"input"
    item, _ = rig.export_2d_rig_bundle(tmp_path, spec, image, points, input_root=ref)
    root = run/item["export_dir"]
    assert len(list((root/"parts").glob("*.png"))) == 10
    for name, sha in item["files"].items():
        assert hashlib.sha256((root/name).read_bytes()).hexdigest() == sha
    assert (root/"apose.png").read_bytes() == (ref/rig.reference_name(spec)).read_bytes()
    rig.export_2d_rig_bundle(tmp_path, spec, image, points)
    other = replace(spec, asset_id="SECOND")
    rig.export_2d_rig_bundle(tmp_path, other, image, points)
    path = run/"manifest.json"
    old = path.read_bytes()
    assert len(json.loads(old)["items"]) == 2
    original = rig.store._atomic_write

    def interrupt(path, data):
        if path.name == "character_rig.psd":
            raise OSError("simulated interruption")
        original(path, data)

    monkeypatch.setattr(rig.store, "_atomic_write", interrupt)
    with pytest.raises(OSError):
        rig.export_2d_rig_bundle(tmp_path, replace(spec, seed=100), image, points)
    assert old == path.read_bytes() and not list(run.rglob("*.tmp"))


def test_pose_affine_and_simcc():
    image, _ = figure()
    batch, (ox, oy, scale) = pose_detector._prepare(image)
    assert batch.shape == (1, 3, 256, 192) and batch.dtype == np.float32
    x, y = np.zeros((1, 17, 384)), np.zeros((1, 17, 512))
    x[:, :, 150], y[:, :, 260] = .86, .77
    out = pose_detector._decode(x, y, (ox, oy, scale))
    assert out["nose"] == pytest.approx((ox+75*scale, oy+130*scale, .77), abs=.001)
    with pytest.raises(ValueError):
        pose_detector._decode(y, x, (0, 0, 1))


def test_soft_matte_padding_preserves_alpha_and_keeps_coat_off_forearms():
    image, points = figure()
    ImageDraw.Draw(image).polygon([(128, 190), (192, 190), (221, 262), (99, 262)], fill="teal")
    alpha = np.asarray(image.getchannel("A")).copy()
    alpha[alpha > 0] = 254
    image.putalpha(Image.fromarray(alpha))
    layers = rig.slice_character_parts(image, points)
    restored = Image.new("RGBA", image.size)
    for name, part in layers.parts.items():
        if name.startswith("lower_arm"):
            assert part.y+part.image.height < 250
        restored.alpha_composite(part.image, dest=(part.x, part.y))
    assert restored.tobytes() == image.tobytes()
    for k in ("thigh_l", "calf_l"):
        p = layers.parts[k]
        assert 224 < p.image.getpixel((199-p.x, 365-p.y))[3] < 254


def test_three_equal_views_without_stretching():
    src = Image.new("RGB", (360, 210), "#f3ead9")
    for i, (y, h) in enumerate([(15, 180), (12, 186), (19, 177)]):
        x = 120*i+25
        ImageDraw.Draw(src).rectangle((x, y, x+64, y+h-1), fill="#182131")
    before = src.tobytes()
    sheet, report = turnaround.align_three_views(src)
    assert report == dict(aligned=True, heights_px=[180, 186, 177], soles_y=[194, 197, 195],
                          height_px=180, top_y=16, sole_y=195)
    assert sheet.size == src.size and src.tobytes() == before
    for i, panel in enumerate(np.array_split(np.asarray(sheet), 3, axis=1)):
        y, x = np.where(panel.max(axis=2) < 180)
        assert (y.min(), y.max()) == (16, 195)
        assert abs(np.ptp(x)+1-65*180/report["heights_px"][i]) < 2
    assert turnaround.align_three_views(sheet)[0].tobytes() == sheet.tobytes()


@pytest.mark.parametrize("mode", ["missing", "two", "edge", "short", "unequal_columns"])
def test_view_aligner_never_forces_bad_sheets(mode):
    src = Image.new("RGB", (360 if mode != "unequal_columns" else 359, 210), "white")
    draw = ImageDraw.Draw(src)
    draw.rectangle((25, 15, 89, 194), fill="navy")
    draw.rectangle((145, 15, 209, 194), fill="navy")
    if mode != "missing":
        draw.rectangle((265, 0 if mode == "edge" else 15, 305, 151 if mode == "short" else 194),
                       fill="navy")
    if mode == "two":
        draw.rectangle((311, 15, 345, 180), fill="navy")
    result, report = turnaround.align_three_views(src)
    assert result is src and report["reason"] and not report["aligned"]


def test_psd_composite_uses_white_matte_but_editable_layers_are_straight():
    layer = Image.new("RGBA", (1, 1), (0, 64, 128, 128))
    part = rig.RigPart("head", "head", layer, 1, 0, (1, 0))
    content = layered_psd((2, 1), {"head": part})
    assert content[-8:] == bytes([255, 127, 255, 159, 255, 191, 0, 128])
    assert read_psd_layers(content)[0][3].getpixel((0, 0)) == (0, 64, 128, 128)
