import json
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from PIL import Image, ImageDraw

from core import gap_scanner, manifest_store, vlm_qc
from core.plan_signature import plan_signature
from core.quality_gate import CheckedAsset, check_image
from core.tiering import character_plan
from orchestrator.cli import DEFAULT_GRAPH, main
from orchestrator.runner import Options, make_plan


def grade(score=95, **changes):
    return dict({"passed": True, "score": score, "dimensions": dict.fromkeys(vlm_qc.DIMENSIONS, 80),
                 "hard_failures": [], "issues": []}, **changes)


def icon():
    im = Image.new("RGBA", (256, 256))
    ImageDraw.Draw(im).ellipse((31, 33, 224, 222), fill="#ffad15")
    return im


def cfg():
    return yaml.safe_load(Path("config.example.yaml").read_text(encoding="utf8"))


@pytest.mark.parametrize("tier,group,cap,actual,count", [
    ("SSR", False, "", "SSR", 6), ("SR", "false", "", "SR", 2),
    ("SSR", False, "SR", "SR", 2), ("SR", False, "R", "R", 1),
    ("R", False, "SSR", "R", 1), ("SSR", "TRUE", "R", "group", 1),
    ("group", False, "", "group", 1),
])
def test_tiering(tier, group, cap, actual, count):
    rank, steps = character_plan(tier, group, cap)
    assert (rank, len(steps)) == (actual, count)


@pytest.mark.parametrize("values", [("S",), ("R", "0"), ("SR", False, "SS")])
def test_reject_bad_tier(values):
    with pytest.raises(ValueError):
        character_plan(*values)


def test_real_tables():
    def jobs(table):
        return make_plan(Path("examples", table + ".csv"), DEFAULT_GRAPH, cfg(), Options()).jobs
    people = jobs("characters")
    assert len(people) == len({j.asset_id for j in people}) == 11
    assert [j.group for j in people[-3:]] == ["R", "R", "group"]
    scenes = jobs("scenes")
    assert len(scenes) == 8 and len({j.group for j in scenes}) == 2
    assert sum(bool(j.reference_id) for j in scenes) == 6


def test_signatures_are_stable_and_sensitive():
    fields = dict(asset={"name": "陶铃", "description": "釉面"}, style={"version": "v1"},
                  workflow={"3": {"seed": 1}}, models={"vae": "a"}, loras=[{"weight": .5}],
                  settings={"threshold": 85}, references=["sha"])
    sig = plan_signature(**fields)
    assert len(sig) == 16
    assert sig == plan_signature(**dict(fields, asset=dict(reversed(list(fields["asset"].items())))))
    for field in fields:
        assert plan_signature(**dict(fields, **{field: {}})) != sig
    plan = make_plan(Path("examples/props.csv"), DEFAULT_GRAPH, cfg(), Options(), 1)
    for changes in ({"seed": 19}, {"threshold": 86}, {"qc": "local_vlm"}, {"size": 512}):
        other = make_plan(Path("examples/props.csv"), DEFAULT_GRAPH, cfg(),
                          replace(Options(), **changes), 1)
        assert other.jobs[0].signature != plan.jobs[0].signature


@pytest.mark.parametrize("changes,expected", [
    ({"score": 85}, True), ({"score": 84}, False), ({"score": 101}, False),
    ({"passed": False}, False), ({"passed": 1}, False), ({"score": True}, False),
    ({"passed": "true"}, False), ({"hard_failures": ["wrong subject"]}, False),
    ({"hard_failures": None}, False), ({"dimensions": {}}, False),
    ({"dimensions": dict.fromkeys(vlm_qc.DIMENSIONS, -1)}, False),
])
def test_strict_json_and_three_gates(changes, expected):
    raw = json.dumps(grade(**changes))
    result = vlm_qc.parse_review("response\n" + chr(96)*3 + "json\n" + raw + "\n" + chr(96)*3)
    assert vlm_qc.passes(result) is expected


def test_tolerant_but_fail_closed():
    raw = json.dumps(grade(85, issues=["example,}"]))
    result = vlm_qc.parse_review(raw[:-1] + ",}")
    assert result["issues"] == ["example,}"] and vlm_qc.passes(result)
    for body in ("broken", "", "{", "{}", raw[:-3], raw + raw, raw.replace('"score"', '"score": 1, "score"')):
        parsed = vlm_qc.parse_review(body)
        assert parsed["score"] is None and not vlm_qc.passes(parsed)
    assert not vlm_qc.passes(grade(91), 92)
    for limit in (0, 6, True):
        with pytest.raises(ValueError):
            vlm_qc.limit_attempts(limit)


@pytest.mark.parametrize("kind,opts,start", [
    ("prop", {}, "props/common/"), ("character", {"tier": "SSR"}, "characters/SSR/"),
    ("character", {"tier": "group"}, "characters/group/"),
    ("scene", {"location_group": "FOG_QUAY"}, "scenes/FOG_QUAY/"),
])
def test_archive_and_gap_scanner(tmp_path, kind, opts, start):
    image = icon()
    save = dict(run_id="test", asset_id="ONE", name="example", asset_type=kind,
                plan_signature="1234abcd", attempts=3, **opts)
    scan = lambda: gap_scanner.scan(tmp_path, "test", "fantasy_handpainted@v1",
                                    {"ONE": "1234abcd"})
    assert scan() == {"ONE": "missing_entry"} and not (tmp_path / "test").exists()
    good = CheckedAsset(image, check_image(image, 256))
    failed = CheckedAsset(image, check_image(image, 512))
    for checked, review in [(good, grade(84)), (failed, grade()), (good, grade(passed=False)),
                            (good, grade(hard_failures=["bad"]))]:
        row = manifest_store.export_asset(tmp_path, checked, **save, vlm_qc=review)
        assert row["status"] == "needs_review" and scan() == {"ONE": "unfinished"}
    row = manifest_store.export_asset(tmp_path, good, **save, vlm_qc=grade())
    assert row["vlm_qc"]["score"] == 95 and row["attempts"] == 3
    assert row["selected_file"].startswith(start) and scan() == {}
    assert gap_scanner.scan(tmp_path, "test", "fantasy_handpainted@v1",
                            {"ONE": "aaaaaaaa"}) == {"ONE": "plan_changed"}
    thumb = tmp_path / "test" / row["thumbnail_file"]
    thumb.unlink()
    assert scan()
    manifest_store.export_asset(tmp_path, good, **save, vlm_qc=grade())
    assert not scan()
    (tmp_path / "test" / row["selected_file"]).write_bytes(b"truncated")
    assert scan()


def test_path_constraints(tmp_path):
    for options in ({"asset_type": "scene", "location_group": "../oops"},
                    {"asset_type": "character", "tier": "invalid"}, {"attempts": 7}):
        with pytest.raises(ValueError):
            manifest_store.export_asset(tmp_path, CheckedAsset(icon(), {}), run_id="ok",
                                        asset_id="TEST", name="x", **options)


def test_validate_scan_and_report_cli(tmp_path, capsys):
    assert main(["validate", "--workflow", str(DEFAULT_GRAPH)]) == 0
    capsys.readouterr()
    assert main(["scan", "--csv", "examples/props.csv", "--out", str(tmp_path)]) == 0
    assert len(json.loads(capsys.readouterr().out)["pending"]) == 10
    file = tmp_path / "run/manifest.json"
    manifest_store.export_asset(tmp_path, CheckedAsset(icon(), check_image(icon(), 256)),
                                run_id="run", asset_id="ONE", name="x", attempts=3,
                                provenance={"duration_sec": 1.5})
    out = tmp_path / "report.md"
    assert main(["report", "--manifest", str(file), "--out", str(out)]) == 0
    result = out.read_text("utf8")
    assert "100.0%" in result and "重试 2 次" in result and "1.50 秒" in result
    assert main(["report", "--manifest", str(file), "--out", str(file)]) == 1
