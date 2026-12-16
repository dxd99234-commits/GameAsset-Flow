"""Check the Phase 0 example data offline, without importing any pipeline code."""

import csv
import json
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
STYLE = ROOT / "custom_nodes/comfyui_game_asset_nodes/style_profiles/fantasy_handpainted.json"


def _sheet(name, header, optional=()):
    path = ROOT / "examples" / f"{name}.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == header.split(","), path
        rows = list(reader)
    for line, row in enumerate(rows, start=2):
        assert None not in row, (path, line)
        assert all(value is not None for value in row.values()), (path, line)
        assert all(value.strip() for key, value in row.items() if key not in optional), (path, line)
    return rows


def test_phase0_examples_and_style():
    profile = json.loads(STYLE.read_text(encoding="utf-8"))
    config = yaml.safe_load((ROOT / "config.example.yaml").read_text(encoding="utf-8"))
    ref = f"{profile['id']}@{profile['version']}"
    assert ref == config["style_profile"] == "fantasy_handpainted@v1"
    assert profile["name"] == "欧美手绘奇幻风"

    props = _sheet("props", "asset_id,name,category,rarity,description,target_size,style_profile")
    people = _sheet(
        "characters",
        "asset_id,name,tier,group_flag,max_spec_override,description,outfit_variants,style_profile",
        optional=("max_spec_override",),
    )
    scenes = _sheet(
        "scenes",
        "asset_id,location_group,name,view_type,description,layout_ref_id",
        optional=("layout_ref_id",),
    )

    ids = [r["asset_id"] for r in props + people + scenes]
    assert len(ids) == len(set(ids))
    assert all(r["style_profile"] == ref for r in props + people)
    assert 8 <= len(props) <= 12
    assert {r["rarity"] for r in props} == {"common", "uncommon", "rare", "epic"}
    assert all(r["rarity"] in profile["rarity"] for r in props)
    assert all(r["category"] in profile["categories"] for r in props)
    assert all(r["target_size"] in {"256", "512", "1024"} for r in props)

    assert 4 <= len(people) <= 6
    tiers = ("SSR", "SR", "R")
    assert {r["group_flag"] for r in people} == {"true", "false"}
    assert {r["tier"] for r in people if r["group_flag"] == "false"} == set(tiers)
    for person in people:
        assert person["tier"] in tiers
        ceiling = person["max_spec_override"]
        if ceiling:
            assert ceiling in tiers and tiers.index(ceiling) >= tiers.index(person["tier"])

    groups = {r["location_group"] for r in scenes}
    assert len(groups) == 2
    for group in groups:
        views = [r for r in scenes if r["location_group"] == group]
        assert Counter(r["view_type"] for r in views) == Counter(
            ["establishing", "shot", "reverse_shot", "night_variant"]
        )
        base = next(r for r in views if r["view_type"] == "establishing")
        assert base["layout_ref_id"] == ""
        assert all(r["layout_ref_id"] == base["asset_id"] for r in views if r is not base)
