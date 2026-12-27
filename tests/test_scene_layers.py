"""Synthetic RGBA plates exercise the engine contract without model weights."""

import json

import pytest
from PIL import Image

from core import scene_pack, scene_layers as sl
from core.rig_formats import read_psd_layers


SPEC = dict(scene_id="STAGE_TEST_01", camera_mode="belt_scroller",
            walkable_top_ratio=.62, walkable_bottom_ratio=.90)


@pytest.fixture
def plates():
    size = (200, 100)
    sky = Image.new("RGBA", size, "#dce9f0")
    wall = Image.new("RGBA", size, (75, 36, 30, 0))
    wall.paste("#8d5530", (0, 27, 200, 63))
    wall.putpixel((100, 26), (64, 130, 32, 80))
    floor = Image.new("RGBA", size)
    floor.paste("#b0a288", (0, 62, 200, 100))
    pole = Image.new("RGBA", size)
    pole.paste("#422500", (141, 37, 145, 100))
    return [sky, wall, floor, pole]


@pytest.mark.parametrize("size", [(1600, 832), (1536, 864), (201, 101)])
def test_layout_is_pixel_addressable_and_scroll_safe(size):
    layout = scene_pack.make_layout(SPEC, size)
    w, h = size
    assert layout["scene_id"] == "STAGE_TEST_01"
    assert layout["camera_mode"] == "belt_scroller"
    assert layout["canvas"] == dict(width=w, height=h)
    view = layout["viewport"]
    assert view == dict(width=round(w*.72), height=h)
    band = layout["walkable_band"]
    top, bottom = band["top_y"], band["bottom_y"]
    assert layout["walkable_polygon"] == [[0, top], [w, top], [w, bottom], [0, bottom]]
    assert top <= layout["spawn"]["y"] < bottom
    assert 0 < layout["spawn"]["x"] < w and .34 <= layout["character_height_ratio"] <= .4
    layers = layout["layers"]
    assert [layer["name"] for layer in layers] == ["bg_far", "midground", "walkable_ground", "fg_props"]
    assert [layer["z_order"] for layer in layers] == list(range(4))
    assert [layer["parallax_x"] for layer in layers] == [.15, .55, 1., 1.30]
    for i, layer in enumerate(layers):
        assert layer["path"] == f"{i:02d}_{layer['name']}.png"
        assert layer["parallax_y"] == 0
        limit = layout["camera_dx_limit"]
        for delta in range(-limit, limit+1):
            x = round((w-view["width"])/2 + delta*layer["parallax_x"])
            assert 0 <= x <= w-view["width"]


@pytest.mark.parametrize("bottom", [.84, .98])
def test_band_endpoints_survive_pixel_rounding(bottom):
    layout = scene_pack.make_layout(dict(SPEC, walkable_bottom_ratio=bottom), (1600, 832))
    band = layout["walkable_band"]
    assert .22 <= (band["bottom_y"] - band["top_y"])/832 <= .36


@pytest.mark.parametrize(("fault", "issue"), [
    ("count", "layer_count"), ("wrong_size", "layer_size"), ("rgb", "missing_rgba"),
    ("small_band", "band_height"), ("large_band", "band_height"),
    ("sky_hole", "backdrop_hole"), ("sky_full", "sky_residue"), ("no_mid", "midground_coverage"),
    ("floor_above", "ground_above_band"), ("hole", "ground_gap"), ("bottom", "ground_gap"),
    ("stripe", "ground_obstacle_risk"), ("noise", "ground_obstacle_risk"),
    ("gray", "foreground_matte"), ("haze", "foreground_matte"),
    ("blocked", "foreground_blocks_lane"), ("empty", "foreground_coverage"),
])
def test_pixel_faults(plates, fault, issue):
    sky, wall, floor, pole = plates
    layout = scene_pack.make_layout(SPEC, sky.size)
    if fault == "count":
        plates.pop()
    if fault == "wrong_size":
        plates[1] = wall.resize((190, 100))
    if fault == "rgb":
        plates[1] = wall.convert("RGB")
    if fault in ("small_band", "large_band"):
        layout["walkable_band"]["top_y"] = 72 if fault == "small_band" else 50
    if fault == "sky_hole":
        sky.putpixel((4, 5), (12, 100, 110, 254))
    if fault == "sky_full":
        wall.paste("#f7df8d", (0, 0, 170, 7))
    if fault == "no_mid":
        wall.putalpha(0)
    if fault == "floor_above":
        floor.paste("#f7df8d", (0, 15, 200, 62))
    if fault in ("hole", "bottom"):
        floor.putpixel((5, 77 if fault == "hole" else 99), (255, 255, 255, 0))
    if fault == "stripe":
        floor.paste("#060606", (39, 62, 51, 90))
    if fault == "noise":
        for x in range(45, 56, 2):
            floor.paste("#060606", (x, 70, x+1, 80))
    if fault == "gray":
        pole.paste("#aaaaaa", (95, 50, 115, 100))
    if fault == "haze":
        pole.paste((163, 101, 36, 80), (95, 50, 115, 100))
    if fault == "blocked":
        pole.paste("#33440b", (0, 60, 37, 100))
    if fault == "empty":
        pole.putalpha(0)
    report = scene_pack.playability_gate(plates, layout)
    assert not report["passed"] and issue in report["issues"]


def test_band_occlusion_exact_limit(plates):
    pole = plates[3]
    pole.putalpha(0)
    pole.paste("#352311", (0, 62, 36, 90))
    layout = scene_pack.make_layout(SPEC, pole.size)
    report = scene_pack.playability_gate(plates, layout)
    assert report["passed"] and report["metrics"]["foreground_occlusion"] == .18
    pole.putpixel((36, 70), (70, 47, 41, 255))
    assert not scene_pack.playability_gate(plates, layout)["passed"]


def test_psd_png_composite_round_trip(plates, tmp_path):
    out = tmp_path/"level"
    report = scene_pack.pack_scene(out, SPEC, plates)
    assert report["passed"] and report["metrics"]["foreground_occlusion"] == .02
    assert report == json.loads((out/"playability.json").read_text(encoding="utf-8"))
    assert all((out/filename).is_file() for filename in report["files"])
    layout = json.loads((out/"level_layout.json").read_text(encoding="utf-8"))
    psd = read_psd_layers((out/"scene_layers.psd").read_bytes())
    expected = Image.new("RGBA", plates[0].size)
    for raw, layer, (name, x, y, image) in zip(plates, layout["layers"], psd, strict=True):
        assert (name, x, y) == (layer["name"], 0, 0)
        with Image.open(out/layer["path"]) as png:
            assert png.mode == "RGBA" and raw.size == image.size == png.size
            # Even RGB behind transparent pixels must round-trip without alteration.
            assert raw.tobytes() == png.tobytes() == image.tobytes()
        expected.alpha_composite(raw)
    with Image.open(out/"composite.png") as merged:
        assert merged.tobytes() == expected.tobytes()
    with Image.open(out/"preview_exploded.png") as proof:
        proof.verify()


def test_psd_mismatch_never_published(plates, tmp_path, monkeypatch):
    def corrupted(data):
        result = read_psd_layers(data)
        result[-1][3].putpixel((3, 0), (5, 23, 111, 9))
        return result

    monkeypatch.setattr(scene_pack, "read_psd_layers", corrupted)
    with pytest.raises(ValueError, match="lossless"):
        scene_pack.pack_scene(tmp_path, SPEC, plates)
    assert not list(tmp_path.iterdir())


def test_failed_pixel_gate_is_exposed_in_report(plates, tmp_path):
    plates[-1].putalpha(0)
    report = scene_pack.pack_scene(tmp_path, SPEC, plates)
    assert not report["passed"]
    assert report["issues"] == ["foreground_coverage"]
    assert json.loads((tmp_path/"playability.json").read_text(encoding="utf-8")) == report


def test_csv_scene_prompts_and_style_lock():
    first = sl.load_scene()
    second = sl.load_scene("STAGE_REED_KILN_01")
    assert first["location_group"] != second["location_group"]
    for spec in (first, second):
        assert spec["camera_mode"] == "belt_scroller"
        assert spec["style_profile"] == "fantasy_handpainted@v1"
        assert set(spec["prompts"]) == set(sl.CHANNELS) | {"negative"}
        for k in sl.CHANNELS:
            assert "Hand-painted Western fantasy" in spec["prompts"][k]
            assert spec["lighting_mood"] in spec["prompts"][k]
        assert "No people" in spec["prompts"]["concept"]
        assert "aerial" in spec["prompts"]["negative"]
    assert "bell tower" in first["prompts"]["far"]
    assert "bell tower" not in second["prompts"]["far"]
    assert sl.load_scene() == first


@pytest.mark.parametrize("change", ["columns", "duplicate", "missing", "id", "camera", "band",
                                     "bad_seed", "props", "preset", "extra"])
def test_reject_bad_csv(tmp_path, change):
    source = (sl.prop_batch.PROJECT_ROOT/sl.DEFAULT_CSV).read_text("utf8").splitlines()
    header, row = source[:2]
    changes = {"columns": (header, "id"), "duplicate": (row, row+"\n"+row),
               "missing": ("FOG_QUAY,", ","), "id": ("STAGE_FOG_QUAY_01", "../x"),
               "camera": ("belt_scroller", "aerial"), "band": ("0.62", "0.34"),
               "bad_seed": ("38120", "-1"), "props": ("|", "/"),
               "preset": ("harbor_4", "bad"), "extra": (row, row+",extra")}
    text = (header+"\n"+row).replace(*changes[change])
    (tmp_path/"side.csv").write_text(text, "utf8")
    with pytest.raises(ValueError):
        sl.load_scene(csv_path="side.csv", project_root=tmp_path)


def test_scene_conflict_filter_and_unknown_id(tmp_path):
    text = (sl.prop_batch.PROJECT_ROOT/sl.DEFAULT_CSV).read_text("utf8")
    (tmp_path/"a.csv").write_text(text.replace("misty sea", "photorealistic misty sea"), "utf8")
    spec = sl.load_scene(csv_path="a.csv", project_root=tmp_path)
    assert spec["warnings"] and "photorealistic" not in spec["prompts"]["far"]
    with pytest.raises(ValueError, match="unknown"):
        sl.load_scene("STAGE_NONE")
    with pytest.raises(ValueError):
        sl.load_scene(csv_path="../outside.csv", project_root=tmp_path)


def _inputs():
    sky = Image.new("RGB", (480, 256), "#accada")
    wall = Image.new("RGB", (320, 168), "white")
    wall.paste("#964225", (0, 35, 320, 130))
    wall.paste("white", (35, 60, 102, 101))
    ground = Image.new("RGB", (300, 80), "#8a7362")
    pole = Image.new("RGBA", (60, 118))
    pole.paste("#3c2628", (28, 5, 34, 116))
    return sky, wall, ground, [pole, pole, pole]


def test_normalize_without_source_mutation():
    inputs = _inputs()
    originals = [im.tobytes() for im in (*inputs[:3], *inputs[3])]
    spec = sl.load_scene()
    plates = sl.normalize_layers(spec, *inputs)
    raw = sl.normalize_layers(spec, *inputs, atmosphere=0)
    assert [im.tobytes() for im in (*inputs[:3], *inputs[3])] == originals
    assert all(a.size == (480, 256) and a.mode == "RGBA" for a in plates)
    assert all(a.tobytes() != b.tobytes() for a, b in zip(raw, plates))
    assert plates[1].getpixel((81, 90))[3] == 0
    assert plates[1].getpixel((201, 90))[3] == 255
    assert plates[2].getpixel((90, 250))[3] == 255
    assert sl.playability_gate(plates, sl.make_layout(spec, plates[0].size))["passed"]


def test_static_pack_and_visual_review(tmp_path):
    image, exploded, report = sl.export_stage(tmp_path, "stages", sl.load_scene(), *_inputs())
    folder = tmp_path/report["directory"]
    assert image.size == (480, 256) and exploded.width > image.width
    assert report["passed"] and report["status"] == "completed" and "playtest" not in report
    assert sorted(f.name for f in folder.iterdir()) == report["files"]
    _, _, bad = sl.export_stage(tmp_path, "stages", sl.load_scene(), *_inputs(),
                                 reviewer=lambda image: "uncertain")
    assert bad["directory"] != report["directory"] and (folder/"scene_layers.psd").is_file()
    assert not bad["passed"] and bad["status"] == "needs_review"
    assert bad["visual_review"]["raw"] == "uncertain"


@pytest.mark.parametrize("where", ["../out", "bad/name/../outside", "/absolute", "a:b"])
def test_stage_output_containment(tmp_path, where):
    with pytest.raises(ValueError):
        sl.export_stage(tmp_path, where, sl.load_scene(), *_inputs())
    with pytest.raises(ValueError):
        sl.export_stage(tmp_path, "here", sl.load_scene(), *_inputs(), character_rig_dir=where)


def test_invalid_props_and_failed_export_not_published(tmp_path):
    spec = sl.load_scene()
    far, wall, ground, props = _inputs()
    with pytest.raises(ValueError, match="transparent"):
        sl.normalize_layers(spec, far, wall, ground, [ground, *props[:1]])
    with pytest.raises(ValueError, match="empty"):
        sl.normalize_layers(spec, far, Image.new("RGB", wall.size, "white"), ground, props)
    with pytest.raises(FileNotFoundError):
        sl.export_stage(tmp_path, "here", spec, *_inputs(), character_rig_dir="absent")
    assert not list((tmp_path/"here"/spec["scene_id"]).iterdir())
