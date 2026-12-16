import csv
import json
import os
from pathlib import Path

import pytest

from core.style_guard import DEFAULT_PROFILE, PROFILE_DIR, build_prompt, load_profiles


def write_profile(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def test_find_by_identity_across_files_and_folders(tmp_path):
    profile = load_profiles()[DEFAULT_PROFILE]
    write_profile(tmp_path / "风格" / "not_the_id.json", profile)
    write_profile(tmp_path / "other.json", dict(profile, version="v2", style_prompt="Ink washes"))
    (tmp_path / "broken.txt").write_text("ignored", encoding="utf-8")
    text, warnings = build_prompt("brass rim", category="bell", rarity="rare",
                                  style_profile="fantasy_handpainted@v2", profiles_dir=tmp_path)
    parts = [profile["categories"]["bell"], "Ink washes", profile["composition"]["prop"],
             "brass rim", profile["rarity"]["rare"]]
    positions = [text.index(part) for part in parts]
    assert positions == sorted(positions) and not warnings
    write_profile(tmp_path / "duplicate.json", profile)
    with pytest.raises(ValueError, match="duplicate"):
        load_profiles(tmp_path)


@pytest.mark.parametrize("patch", [
    {"version": "a@b"}, {"style_prompt": ""}, {"composition": None}, {"rarity": {}},
])
def test_bad_profile(tmp_path, patch):
    write_profile(tmp_path / "bad.json", {**load_profiles()[DEFAULT_PROFILE], **patch})
    with pytest.raises(ValueError, match="bad.json"):
        load_profiles(tmp_path)


def test_empty_missing_and_malformed_profiles(tmp_path):
    with pytest.raises(ValueError, match="no style"):
        load_profiles(tmp_path)
    write_profile(tmp_path / "missing.json", {})
    with pytest.raises(ValueError, match="missing.json"):
        load_profiles(tmp_path)
    write_profile(tmp_path / "missing.json", None)
    with pytest.raises(ValueError, match="missing.json"):
        load_profiles(tmp_path)


@pytest.mark.parametrize("options", [
    dict(style_profile="other@v1"), dict(asset_type="npc"),
    dict(category="paper"), dict(category="bell", rarity="legendary"),
])
def test_invalid_references(options):
    with pytest.raises(ValueError):
        build_prompt("", **options)


def test_own_aliases_and_ascii_boundaries():
    text, warnings = build_prompt(
        "陶铃 bell 退潮铃, monkey, compass, 佩戴胸针, 钥匙, photorealistic, "
        "3Ｄ 渲染, HUMAN HAND, 人物手部, 文字边框, 写实", category="bell",
    )
    assert "陶铃 bell 退潮铃" in text and "monkey" in text
    for word in ("compass", "胸针", "钥匙", "photorealistic", "3D 渲染", "HUMAN HAND",
                 "人物手部", "文字边框", "写实"):
        assert word not in text
        assert any(word in warning for warning in warnings)
    assert len(warnings) == 9


@pytest.mark.parametrize("asset_type", ["character", "scene"])
def test_non_props_keep_accessories_and_hand_descriptions(asset_type):
    text, warnings = build_prompt("手持罗盘 佩戴胸针 brooch compass, 3D render",
                                  asset_type=asset_type, category="bell")
    assert "手持罗盘 佩戴胸针 brooch compass" in text
    assert "3D render" not in text and len(warnings) == 1


def test_alias_shared_with_another_category_is_exempt(tmp_path):
    profile = load_profiles()[DEFAULT_PROFILE]
    profile["conflict_terms"]["category_aliases"]["key"].append("BELL")
    write_profile(tmp_path / "one.json", profile)
    text, warnings = build_prompt("bell", category="bell", profiles_dir=tmp_path)
    assert "bell" in text and not warnings
    write_profile(tmp_path / "one.json", dict(profile, conflict_terms={}))
    assert not build_prompt("x", category="bell", profiles_dir=tmp_path)[1]


def test_all_prop_examples_and_attached_epic_details():
    with (Path(__file__).parents[1] / "examples/props.csv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            text, warnings = build_prompt(row["description"], category=row["category"],
                                          rarity=row["rarity"], style_profile=row["style_profile"])
            assert not warnings, row
            assert "floating accents" not in text
            if row["rarity"] == "epic":
                assert "attached ornaments" in text
    assert (PROFILE_DIR / "fantasy_handpainted.json").exists()
