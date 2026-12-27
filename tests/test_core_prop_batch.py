"""CPU-only prop sheet contracts and reconciliation against real exported RGBA files."""

import json
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
from PIL import Image, PngImagePlugin

from core import manifest_store, prop_batch, quality_gate
from core.plan_signature import digest
from icon_fixture import tide_bell

HEADER = "asset_id,name,category,rarity,description,target_size,style_profile"
PROFILE = "fantasy_handpainted@v1"
BELL = f'A,小铃,bell,common,"陶铃, 蓝绳",256,{PROFILE}'
FLASK = f"B,瓶子,flask,rare,绿色玻璃,512,{PROFILE}"
SHEET = "\n".join((HEADER, BELL, FLASK))


def read(root, text=SHEET, **options):
    return prop_batch.load_props(output_root=root / "out", project_root=root, csv_text=text, **options)


def test_default_window_is_frozen_and_matches_cli(tmp_path):
    rows = prop_batch.load_props(output_root=tmp_path, use_art_notes=False)
    assert len(rows) == 10
    assert [r.asset_id for r in rows[:4]] == [
        "PROP_BELL_001", "PROP_FLASK_001", "PROP_COMPASS_001", "PROP_LANTERN_001",
    ]
    assert [r.target_size for r in rows[:4]] == [256, 256, 512, 512]
    assert len({r.seed for r in rows}) == len(rows)
    for r in rows:
        assert r.run_id == "canvas_props_batch" and r.asset_type == "prop"
        assert r.seed == (42 + int(digest(r.asset_id)[:8], 16)) % (2**53)
    assert not list(tmp_path.iterdir())
    with pytest.raises(FrozenInstanceError):
        rows[0].name = "changed"


def test_csv_path_paste_precedence_and_quoted_multiline(tmp_path, monkeypatch):
    sheet = tmp_path / "examples" / "props.csv"
    sheet.parent.mkdir()
    sheet.write_text(SHEET.replace(", 蓝绳", ",\n蓝绳"), encoding="utf-8-sig")
    monkeypatch.chdir(tmp_path.parent)
    assert read(tmp_path, None) == read(tmp_path, "  ")
    assert read(tmp_path, "  ")[0].description == "陶铃,\n蓝绳"
    assert read(tmp_path, "", csv_path=r"examples\props.csv")[1].name == "瓶子"
    rows = read(tmp_path, "\ufeff" + SHEET, csv_path="../ignored.csv")
    assert rows[0].description == "陶铃, 蓝绳"
    assert rows[0].seed == read(tmp_path, "\n".join([HEADER, FLASK, BELL]), start_row=2)[0].seed
    assert read(tmp_path, start_row=2, limit=7) == rows[1:]
    assert read(tmp_path, start_row=3) == read(tmp_path, HEADER) == []
    assert read(tmp_path, limit=1) == rows[:1]


@pytest.mark.parametrize("name", ["../props.csv", r"sub\..\props.csv", "/props.csv",
                                  r"\\server\share\file.csv", "config.yaml", "missing.csv"])
def test_project_relative_csv_only(tmp_path, name):
    with pytest.raises(ValueError):
        read(tmp_path, "", csv_path=name)


def test_resolved_link_outside_project_is_rejected(tmp_path, monkeypatch):
    # Simulate a link target even on Windows accounts without symlink privileges.
    resolve = Path.resolve
    outside = tmp_path.parent / "external.csv"
    monkeypatch.setattr(Path, "resolve", lambda p: outside if p.name == "linked.csv" else resolve(p))
    with pytest.raises(ValueError, match="escapes"):
        read(tmp_path, "", csv_path="linked.csv")


@pytest.mark.parametrize("bad", [dict(start_row=0), dict(limit=-1), dict(limit=1.2),
                                 dict(base_seed=True), dict(run_id="../run")])
def test_invalid_selection(tmp_path, bad):
    with pytest.raises(ValueError):
        read(tmp_path, **bad)


@pytest.mark.parametrize("text", [
    "", HEADER + ",asset_id", HEADER + "\n" + BELL + ",extra", HEADER + '\nA,"broken',
    SHEET.replace("A,小铃", "A,"), SHEET.replace("B,瓶子", "a,瓶子"),
    SHEET.replace("256", "384"), SHEET.replace("common", "mythic"),
    SHEET.replace("bell,", "unknown,"), SHEET.replace(PROFILE, "bad@v0"),
    SHEET.replace("512," + PROFILE, "512,other@v1"), SHEET.replace("A,小铃", "../A,小铃"),
])
def test_malformed_inputs_fail_before_writes(tmp_path, text):
    with pytest.raises(ValueError):
        read(tmp_path, text)
    assert not (tmp_path / "out").exists()


def test_project_notes_override_fallback_and_can_be_disabled(tmp_path):
    (tmp_path / "config.example.yaml").write_text("art_notes:\n  A: clay bell\n", encoding="utf-8")
    assert read(tmp_path)[0].description == "clay bell. 陶铃, 蓝绳"
    local = tmp_path / "config.yaml"
    local.write_text("art_notes:\n  A: chipped rim\n", encoding="utf-8")
    a, b = read(tmp_path)
    assert a.description == "chipped rim. 陶铃, 蓝绳" and b.description == "绿色玻璃"
    local.write_text("art_notes: [", encoding="utf-8")
    with pytest.raises(ValueError, match="YAML"):
        read(tmp_path)
    assert read(tmp_path, use_art_notes=False)[0].description == "陶铃, 蓝绳"


@pytest.fixture
def saved(tmp_path):
    a = read(tmp_path, limit=1)[0]
    root = tmp_path / "out"
    checked = quality_gate.check_candidate(tide_bell(), "prop", a.target_size, "final")
    item = manifest_store.export_asset(
        root, checked, run_id=a.run_id, asset_id=a.asset_id, name=a.name, rarity=a.rarity,
        style_profile=a.style_profile, plan_signature=a.plan_signature, provenance={"seed": a.seed},
    )
    assert item["status"] == "completed"
    folder = root / a.run_id
    return folder, item


def test_slice_then_skip_and_replan_only_changed_row(tmp_path, saved):
    assert read(tmp_path, limit=1) == []
    assert [s.asset_id for s in read(tmp_path, limit=2)] == ["B"]
    assert [s.asset_id for s in read(tmp_path, skip_completed=False)] == ["A", "B"]
    assert len(read(tmp_path, base_seed=43)) == len(read(tmp_path, run_id="other")) == 2
    for before, after in (("小铃", "新铃"), ("bell,", "flask,"), ("common", "rare"),
                          ("256", "1024"), ("蓝绳", "红绳")):
        assert read(tmp_path, SHEET.replace(before, after), limit=1)[0].asset_id == "A"
    (tmp_path / "config.yaml").write_text("art_notes:\n  A: new note\n", encoding="utf-8")
    assert read(tmp_path, limit=1)[0].description.startswith("new note")
    assert not read(tmp_path, limit=1, use_art_notes=False)


@pytest.mark.parametrize("file", ["main", "small", "large"])
@pytest.mark.parametrize("damage", ["missing", "corrupt", "wrong_size"])
def test_damaged_export_is_requeued(tmp_path, saved, file, damage):
    folder, item = saved
    paths = dict(main=item["selected_file"], small=item["thumbnail_file"],
                 large=item["thumbnail_file"].replace("64", "128"))
    path = folder / paths[file]
    if damage == "missing":
        path.unlink()
    elif damage == "corrupt":
        path.write_bytes(b"broken")
    else:
        metadata = PngImagePlugin.PngInfo()
        for key in ("asset_id", "plan_signature"):
            metadata.add_text(key, item[key])
        Image.new("RGBA", (32, 32), (0, 0, 0, 128)).save(path, pnginfo=metadata)
    assert read(tmp_path, limit=1)[0].asset_id == "A"


def test_incomplete_gate_or_bad_manifest_never_silently_skipped(tmp_path, saved):
    path = saved[0] / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    item = data["items"][0]
    for status, gate in (("needs_review", True), ("completed", False)):
        item.update(status=status, rule_gate={"passed": gate})
        path.write_text(json.dumps(data), encoding="utf-8")
        assert read(tmp_path, limit=1)[0].asset_id == "A"
    item["rule_gate"] = None
    path.write_text(json.dumps(data), encoding="utf-8")
    assert read(tmp_path, limit=1)[0].asset_id == "A"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError):
        read(tmp_path)
    assert path.read_text(encoding="utf-8") == "{"
