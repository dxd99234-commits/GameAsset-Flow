"""Offline CPU tests for universal multi-style presets, LoRA bundles, manual inputs, and output viewer."""

import json
from pathlib import Path

import numpy as np
import pytest

from core import character_rig, lora_skills, manifest_store, prompt_expander, prop_batch, scene_layers, style_config, style_guard
from core.image_spec import to_pixels
from icon_fixture import tide_bell
from test_nodes_v3 import Tensor, plugin  # noqa: F401


def test_four_universal_profiles_load():
    profiles = style_guard.load_profiles()
    for expected in (
        "fantasy_handpainted@v1",
        "generic_universal@v1",
        "casual_cartoon@v1",
        "ink_wuxia@v1",
    ):
        assert expected in profiles
    assert "anime_cel@v1" not in profiles


def test_prompt_expander_request_and_sanitizer():
    profiles = style_guard.load_profiles()
    # Data-driven llm_style_guide from JSON is injected when no LoRA is active.
    req = prompt_expander.build_expansion_request(
        "高级中式剑，蓝色剑身，剑刃修长，中式造型",
        name="冰魄剑",
        style_profile="ink_wuxia@v1",
        style_prompt=profiles["ink_wuxia@v1"]["style_prompt"],
        llm_style_guide=profiles["ink_wuxia@v1"].get("llm_style_guide"),
        lora_active=False,
        asset_type="prop",
        category="weapon",
        rarity="epic",
    )
    assert "冰魄剑" in req and "蓝色剑身" in req and "gongbi" in req and "Key Style Anchors" in req

    # When a Krea 2 LoRA is active on generic_universal, style guide yields cleanly to the LoRA.
    req_lora = prompt_expander.build_expansion_request(
        "中世纪骑士胸甲",
        name="银纹板甲胸铠",
        style_profile="generic_universal@v1",
        style_prompt=profiles["generic_universal@v1"]["style_prompt"],
        llm_style_guide=profiles["generic_universal@v1"].get("llm_style_guide"),
        lora_active=True,
        asset_type="prop",
        category="armor",
        rarity="rare",
    )
    assert "LoRA Priority Mode" in req_lora and "25-45" in req_lora and "Supercell" not in req_lora

    cleaned, warns = prompt_expander.sanitize_expanded_prompt(
        '<think>internal</think>\nPrompt: "A slender ice-blue Chinese jian sword head高昂 rendered in Krea 2\'s stylized icon style, with ink-wash brushwork, no additional elements."',
        trigger_words=["darkbrush"],
        fallback_prompt="fallback",
    )
    assert cleaned.startswith("darkbrush, A slender ice-blue Chinese jian sword")
    assert "Krea 2" not in cleaned
    assert "<think>" not in cleaned and "高昂" not in cleaned and "no additional" not in cleaned and not warns
    fb, fb_warns = prompt_expander.sanitize_expanded_prompt("short", fallback_prompt="fallback prompt")
    assert fb == "fallback prompt" and fb_warns


def test_prop_style_switch_auto_isolates_run_id(tmp_path):
    # Pre-seed an existing manifest under pro_demo with ink_wuxia@v1
    run_dir = tmp_path / "pro_demo"
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text(
        json.dumps({"schema_version": "1.0", "run_id": "pro_demo", "style_profile": "ink_wuxia@v1", "items": []}),
        encoding="utf-8",
    )
    bundle = style_config.build_style_bundle("casual_cartoon@v1")
    specs = prop_batch.load_props(
        output_root=tmp_path, run_id="pro_demo", skip_completed=True,
        style_bundle=bundle, single_name="冰魄剑", single_category="weapon",
        single_rarity="epic", single_target_size=512, single_description="蓝色剑身，中式剑",
    )
    assert len(specs) == 1
    assert specs[0].run_id == "pro_demo__casual_cartoon"
    assert specs[0].style_profile == "casual_cartoon@v1"


def test_custom_category_and_trigger_words():
    with pytest.raises(ValueError, match="unknown prop category"):
        style_guard.build_prompt("冰霜短剑", category="sword")
    prompt, warnings = style_guard.build_prompt(
        "冰霜短剑，带一点水印",
        style_profile="ink_wuxia@v1",
        category="sword",
        rarity="rare",
        allow_custom_category=True,
        trigger_words=["krea_ink", "krea_ink", "brush_v1"],
        style_override={"style_prompt": "Custom dark brush ink wash"},
    )
    assert prompt.startswith("krea_ink, brush_v1.")
    assert "stylized sword game item" in prompt
    assert "Custom dark brush ink wash" in prompt
    assert "水印" not in prompt and len(warnings) == 1


def test_lora_name_validation_and_bundle_signature():
    assert style_config.normalize_lora_name("none") == ""
    assert style_config.normalize_lora_name("") == ""
    assert style_config.normalize_lora_name(r"styles\krea2_darkbrush.safetensors") == "styles/krea2_darkbrush.safetensors"
    for bad in ("../evil.safetensors", r"C:\evil.safetensors", "bad.exe", "foo:bar.safetensors"):
        with pytest.raises(ValueError):
            style_config.normalize_lora_name(bad)

    b_off = style_config.build_style_bundle(
        "generic_universal@v1", enable_lora=False,
        manual_loras=[{"file": "krea2_darkbrush.safetensors", "strength_model": 0.8}],
    )
    b_on = style_config.build_style_bundle(
        "generic_universal@v1", enable_lora=True,
        manual_loras=[{"file": "krea2_darkbrush.safetensors", "strength_model": 0.8, "trigger_words": "darkbrush"}],
    )
    assert b_off["loras"] == [] and b_off["trigger_words"] == []
    assert len(b_on["loras"]) == 1 and b_on["trigger_words"] == ["darkbrush"]
    assert b_off["signature"] != b_on["signature"]


def test_prop_single_manual_and_style_override(tmp_path):
    bundle = style_config.build_style_bundle(
        "casual_cartoon@v1",
        custom_style_prompt="Chunky isometric mobile game icon",
        manual_loras=[{"file": "krea2_darkbrush.safetensors", "strength_model": 0.75, "trigger_words": "darkbrush"}],
    )
    specs = prop_batch.load_props(
        output_root=tmp_path, run_id="single_test", skip_completed=False,
        style_bundle=bundle, single_name="冰霜长剑", single_category="sword",
        single_rarity="epic", single_target_size=512, single_description="寒冰雕花短剑",
    )
    assert len(specs) == 1
    spec = specs[0]
    assert spec.category == "sword" and spec.allow_custom_category is True
    assert spec.style_profile == "casual_cartoon@v1"
    assert spec.trigger_words == ("darkbrush",)
    assert spec.lora_signature == bundle["signature"]


def test_character_single_manual_and_style_override(tmp_path):
    bundle = style_config.build_style_bundle(
        "casual_cartoon@v1",
        custom_style_prompt="Vibrant stylized RPG shading",
        manual_loras=[{"file": "krea2_darkbrush.safetensors", "strength_model": 0.8, "trigger_words": "hero_style"}],
    )
    specs = character_rig.load_characters(
        rig_view=character_rig.THREE_QUARTER, style_bundle=bundle,
        single_name="赤羽剑客", single_description="black haired ranger with scarf",
        single_outfit="short crimson jacket and dark boots",
    )
    assert len(specs) == 1
    assert specs[0].style_profile == "casual_cartoon@v1"
    assert specs[0].apose_prompt.startswith("hero_style.")
    assert "Vibrant stylized RPG shading" in specs[0].apose_prompt
    # Universal character prompt must NOT leak legacy Mistbell Isles shawl/brooch hardcoding.
    assert "snug short shawl" not in specs[0].apose_prompt
    assert "The brooch stays" not in specs[0].apose_prompt

    # Character Qwen3-VL expansion request + rig pose assembler
    profiles = style_guard.load_profiles()
    req = prompt_expander.build_character_expansion_request(
        "青衣年轻仙侠剑客，束发高马尾",
        name="青岚剑客",
        outfit="青白交领短打武袍，束腰长裤配黑色布靴",
        rig_view="three_quarter_right",
        style_profile="ink_wuxia@v1",
        llm_style_guide=profiles["ink_wuxia@v1"].get("llm_style_guide"),
        lora_active=False,
    )
    assert "青岚剑客" in req and "gongbi" in req and "floor-length skirts" in req
    combined, warns = prompt_expander.assemble_character_rig_prompt(
        "2D traditional Chinese xianxia swordsman in cyan-white fitted martial tunic and dark boots.",
        rig_view="three_quarter_right",
        trigger_words=["ink_hero"],
    )
    assert combined.startswith("ink_hero,") and "right-facing three-quarter" in combined.lower() and not warns

    # Switching style on existing character run_id auto-isolates without manifest mismatch.
    run_dir = tmp_path / "pro_char_demo"
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text(
        json.dumps({"schema_version": "1.0", "run_id": "pro_char_demo", "style_profile": "ink_wuxia@v1", "items": []}),
        encoding="utf-8",
    )
    b2 = style_config.build_style_bundle("casual_cartoon@v1")
    s2 = character_rig.load_characters(
        run_id="pro_char_demo", rig_view=character_rig.THREE_QUARTER, style_bundle=b2,
        single_name="铁甲骑士", single_description="young knight", single_outfit="silver armor tunic and boots",
        output_root=tmp_path,
    )
    assert s2[0].run_id == "pro_char_demo__casual_cartoon_3q"


def test_scene_manual_inline_csv_and_style_override():
    bundle = style_config.build_style_bundle(
        "ink_wuxia@v1",
        custom_style_prompt="Chinese ink wash wuxia courtyard",
        custom_negative="modern cars",
        manual_loras=[{"file": "krea2_darkbrush.safetensors", "strength_model": 0.7, "trigger_words": "ink_stage"}],
    )
    spec = scene_layers.load_scene(
        style_bundle=bundle, single_name="竹林古道",
        far_bg_desc="misty bamboo peaks and pale moon",
        midground_desc="wooden tea pavilion and stone arch",
        ground_desc="wet gray flagstones in horizontal rows",
        fg_props_desc="stone lantern|bamboo fence post|clay wine jar",
        lighting_mood="cool dawn mist", seed=1234,
    )
    assert spec["parallax_preset"] == "generic_4"
    assert spec["style_profile"] == "ink_wuxia@v1"
    assert spec["prompts"]["far"].startswith("ink_stage.")
    assert "Chinese ink wash wuxia courtyard" in spec["prompts"]["mid"]
    assert "modern cars" in spec["prompts"]["negative"]


def test_safe_output_dir_resolution(tmp_path):
    ns = tmp_path / "GameAsset-Flow" / "run_a"
    ns.mkdir(parents=True)
    assert style_config.resolve_safe_output_dir(tmp_path, "GameAsset-Flow/run_a") == ns.resolve()
    assert style_config.resolve_safe_output_dir(tmp_path, "run_a") == ns.resolve()
    assert style_config.resolve_safe_output_dir(tmp_path, "") == (tmp_path / "GameAsset-Flow").resolve()
    with pytest.raises(ValueError):
        style_config.resolve_safe_output_dir(tmp_path, "../outside")


def test_new_v3_nodes_offline_bypass_and_viewer(plugin, tmp_path):  # noqa: F811
    bundle_json, summary = plugin.GameStyleConfig.execute(
        "casual_cartoon@v1", custom_style_prompt="Bold cel shading", enable_lora=False,
        lora_1="krea2_darkbrush.safetensors", lora_1_strength=0.8,
    ).result
    assert "LoRA 直通 (OFF)" in summary
    sentinel_model, sentinel_clip = object(), object()
    m_out, c_out, applied = plugin.GameLoraStackApply.execute(
        sentinel_model, bundle_json, sentinel_clip
    ).result
    assert m_out is sentinel_model and c_out is sentinel_clip and applied == "[]"

    # Output viewer resolves JSON report directory and returns preview images + output_dir UI payload.
    img = Tensor(to_pixels(tide_bell()))
    out = plugin.GameAssetOutputViewer.execute(
        img, output_dir='{"directory": "GameAsset-Flow/side_stages/demo"}', summary="ok",
        secondary_image=img,
    )
    assert out.result[0] == "GameAsset-Flow/side_stages/demo"
    assert len(out.ui["images"]) == 2
    assert out.ui["output_dir"] == ["GameAsset-Flow/side_stages/demo"]

    # Manifest exporter converts GameLoraStackApply applied_loras_json -> manifest {name, weight} schema,
    # and OutputViewer resolves selected_file back to GameAsset-Flow/<run_id>/props/<rarity>.
    icon, _, _ = plugin.GameAssetSpecNormalizer.execute(img, "256", 8, 0.78, "rgba", None).result
    checked, ok, _ = plugin.GameAssetQualityGate.execute(icon, "256", 8).result
    assert ok
    applied_json = json.dumps([{"file": "krea2_darkbrush.safetensors", "strength_model": 0.85, "strength_clip": 0.0}])
    sel_file, item_json = plugin.GameAssetManifestExporter.execute(
        checked, "pro_lora_run", "PROP_SWORD_01", "青莲古剑", "prop", "rare", "ink_wuxia@v1",
        "ink wash sword", applied_loras_json=applied_json,
    ).result
    item = json.loads(item_json)
    assert item["provenance"]["loras"] == [{"name": "krea2_darkbrush.safetensors", "weight": 0.85}]
    viewer_out = plugin.GameAssetOutputViewer.execute(icon, output_dir=sel_file, summary="ok")
    assert viewer_out.result[0] == "GameAsset-Flow/pro_lora_run/props/rare"

    # Pro 02 blocked character rig (final_prompt wired -> pro_mode=True) must NOT emit ExecutionBlocker,
    # and GameAssetOutputViewer must cleanly accept its blocked report JSON without path errors.
    char_spec = character_rig.load_characters(
        rig_view=character_rig.THREE_QUARTER,
        style_bundle=style_config.build_style_bundle("ink_wuxia@v1"),
        single_name="赤霞仙子", single_description="red hanfu fairy", single_outfit="short red tunic and trousers",
    )[0]
    blank = Tensor(np.zeros((1, 64, 64, 4), dtype=np.float32))
    rig_out = plugin.GameCharacterRigBuilder.execute(
        blank, char_spec, rig_view=character_rig.THREE_QUARTER,
        follow_spec_view=False, final_prompt="expanded prompt text",
    )
    assert isinstance(rig_out.result[1], Tensor)
    blocked_viewer = plugin.GameAssetOutputViewer.execute(
        rig_out.result[1], output_dir=rig_out.result[3], summary=rig_out.result[2],
    )
    assert blocked_viewer.result[0] == "GameAsset-Flow"
    assert len(blocked_viewer.ui["images"]) == 1


@pytest.mark.parametrize("filename", [
    "pro_01_props_universal.json",
    "pro_02_character_universal.json",
    "pro_02b_turnaround_universal.json",
    "pro_03_scene_2d_universal.json",
])
def test_pro_subgraph_canvases_structure_and_sanitization(filename):
    root = Path(__file__).resolve().parents[1]
    path = root / "workflows" / "canvas" / filename
    raw = path.read_text(encoding="utf-8")
    assert ":\\\\" not in raw and ":/Users" not in raw and "/home/" not in raw
    data = json.loads(raw)
    assert "definitions" in data and len(data["definitions"]["subgraphs"]) == 1
    sg = data["definitions"]["subgraphs"][0]
    outer_types = {n["type"] for n in data["nodes"]}
    assert "GameStyleConfig" in outer_types
    assert "GameAssetOutputViewer" in outer_types
    assert sg["id"] in outer_types
    sg_types = {n["type"] for n in sg["nodes"]}
    assert "GameLoraStackApply" in sg_types

    # Validate outer link integrity
    outer_nodes = {n["id"]: n for n in data["nodes"]}
    for lid, s_id, s_slot, t_id, t_slot, _ in data["links"]:
        assert lid in outer_nodes[s_id]["outputs"][s_slot]["links"]
        assert outer_nodes[t_id]["inputs"][t_slot]["link"] == lid

    # Validate subgraph link integrity
    sg_nodes = {n["id"]: n for n in sg["nodes"]}
    for lk in sg["links"]:
        lid = lk["id"]
        if lk["origin_id"] == -10:
            assert lid in sg["inputs"][lk["origin_slot"]]["linkIds"]
        else:
            assert lid in sg_nodes[lk["origin_id"]]["outputs"][lk["origin_slot"]]["links"]
        if lk["target_id"] == -20:
            assert lid in sg["outputs"][lk["target_slot"]]["linkIds"]
        else:
            assert sg_nodes[lk["target_id"]]["inputs"][lk["target_slot"]]["link"] == lid


def test_lora_skill_matching_auto_trigger_and_strict_template():
    skills = lora_skills.load_lora_skills()
    assert "krea2_dxd_oka" in skills

    # Auto-match krea2_dxd_oka_v1.safetensors and auto-fill default trigger "DXD" even when blank.
    bundle = style_config.build_style_bundle(
        "generic_universal@v1",
        enable_lora=True,
        manual_loras=[{"file": "krea2_dxd_oka_v1.safetensors", "strength_model": 0.9, "trigger_words": ""}],
    )
    assert bundle.get("lora_skill_id") == "krea2_dxd_oka"
    assert bundle["trigger_words"] == ["DXD"]

    # Unmatched LoRA falls back cleanly with no skill attached.
    other = style_config.build_style_bundle(
        "generic_universal@v1",
        enable_lora=True,
        manual_loras=[{"file": "unknown_custom_lora.safetensors", "strength_model": 0.8}],
    )
    assert "lora_skill_id" not in other

    # Skill-locked prompt request carries mandatory template, glossary, and few-shot examples.
    skill = lora_skills.match_lora_skill(bundle["loras"])
    assert skill is not None
    req = prompt_expander.build_expansion_request(
        "盾形中世纪骑士团胸针徽章，深蓝珐琅底面浮雕昂首金狮纹章",
        name="金狮荣誉徽章",
        style_profile="generic_universal@v1",
        lora_active=True,
        lora_skill=skill,
        asset_type="prop",
        category="brooch",
        rarity="rare",
    )
    assert "LoRA Prompt Skill" in req
    assert "Mandatory Template:" in req
    assert "spiked morningstar mace" in req
    assert "shield medallion relic" in req

    # Sanitizer strips forbidden realistic/flat terms when skill is active and prepends DXD,
    cleaned, warns = prompt_expander.sanitize_expanded_prompt(
        "isolated chunky polished brushed medieval shield medallion with intricate filigree and scratches, centered on a solid neutral light gray background.",
        trigger_words=bundle["trigger_words"],
        fallback_prompt="fallback",
        lora_skill=skill,
        skill_section="prop_skill",
    )
    assert cleaned.startswith("DXD, isolated chunky")
    for bad in ("polished", "brushed", "intricate", "filigree", "scratches"):
        assert bad not in cleaned.casefold()
    assert any("LoRA Skill" in w for w in warns)


def test_prop_retry_auto_offsets_seed_and_preserves_signature(tmp_path):
    csv_text = (
        "asset_id,name,category,rarity,description,target_size,style_profile\n"
        "ITEM_OK,铁盾,armor,common,厚重木盾,512,generic_universal@v1\n"
        "ITEM_RETRY,骑士骑枪,weapon,rare,长柄骑枪,512,generic_universal@v1\n"
    )
    bundle = style_config.build_style_bundle(
        "generic_universal@v1", enable_vlm_qc=True, vlm_threshold=85,
    )
    first_specs = prop_batch.load_props(
        output_root=tmp_path, run_id="retry_demo", skip_completed=True,
        base_seed=100, csv_text=csv_text, style_bundle=bundle,
    )
    assert len(first_specs) == 2
    s_ok, s_retry = first_specs
    assert s_retry.attempt == 1 and s_retry.retry_offset == 0

    # Export ITEM_OK as completed (passes both gates) and ITEM_RETRY as needs_review (fails VLM QC)
    img = tide_bell().resize((512, 512))
    ok_checked = prop_batch.manifest_store.CheckedAsset(img, {
        "passed": True, "width": 512, "height": 512, "alpha_coverage": 0.35,
        "edge_halo_ratio": 0.01, "border_clipped": False, "issues": [],
    })
    manifest_store.export_asset(
        tmp_path, ok_checked, run_id=s_ok.run_id, asset_id=s_ok.asset_id, name=s_ok.name,
        rarity=s_ok.rarity, style_profile=s_ok.style_profile, plan_signature=s_ok.plan_signature,
        provenance={"seed": s_ok.seed}, attempts=1,
    )
    bad_vlm = {
        "enabled": True, "passed": False, "score": 60,
        "dimensions": {k: 60 for k in ("subject_accuracy", "style_consistency", "composition_readability", "completeness", "artifact_cleanliness")},
        "hard_failures": ["wrong_object"], "issues": ["mismatched weapon"],
    }
    manifest_store.export_asset(
        tmp_path, ok_checked, run_id=s_retry.run_id, asset_id=s_retry.asset_id, name=s_retry.name,
        rarity=s_retry.rarity, style_profile=s_retry.style_profile, plan_signature=s_retry.plan_signature,
        provenance={"seed": s_retry.seed}, attempts=1, vlm_qc=bad_vlm, threshold=85,
    )

    # Round 2: ITEM_OK is SKIPPED; ITEM_RETRY gets a fresh seed (+1), attempt=2, and SAME plan_signature!
    second_specs = prop_batch.load_props(
        output_root=tmp_path, run_id="retry_demo", skip_completed=True,
        base_seed=100, csv_text=csv_text, style_bundle=bundle,
    )
    assert [s.asset_id for s in second_specs] == ["ITEM_RETRY"]
    r2 = second_specs[0]
    assert r2.attempt == 2
    assert r2.seed == s_retry.seed + 1
    assert r2.plan_signature == s_retry.plan_signature

    # Once Round 2 passes dual-gate QC, Round 3 skips everything!
    good_vlm = {
        "enabled": True, "passed": True, "score": 95,
        "dimensions": {k: 95 for k in ("subject_accuracy", "style_consistency", "composition_readability", "completeness", "artifact_cleanliness")},
        "hard_failures": [], "issues": [],
    }
    item2 = manifest_store.export_asset(
        tmp_path, ok_checked, run_id=r2.run_id, asset_id=r2.asset_id, name=r2.name,
        rarity=r2.rarity, style_profile=r2.style_profile, plan_signature=r2.plan_signature,
        provenance={"seed": r2.seed}, attempts=r2.attempt, vlm_qc=good_vlm, threshold=85,
    )
    assert item2["status"] == "completed" and item2["attempts"] == 2
    third_specs = prop_batch.load_props(
        output_root=tmp_path, run_id="retry_demo", skip_completed=True,
        base_seed=100, csv_text=csv_text, style_bundle=bundle,
    )
    assert third_specs == []


def test_lora_qc_skill_rubric_anchor_and_style_veto():
    from core import vlm_qc

    skill = lora_skills.match_lora_skill([{"file": "krea2_dxd_oka_v1.safetensors", "strength_model": 0.9}])
    assert skill is not None and isinstance(skill.get("qc_skill"), dict)
    qc_skill = skill["qc_skill"]
    anchor = lora_skills.resolve_skill_asset(skill, qc_skill.get("reference_image"))
    assert anchor is not None and anchor.is_file()
    # Path traversal is always rejected.
    assert lora_skills.resolve_skill_asset(skill, "../../README.md") is None

    prompt = vlm_qc.review_prompt("精钢骑士长剑", "prop", qc_skill=qc_skill, has_reference=True)
    assert "Image 2 is the target LoRA style reference anchor sheet" in prompt
    assert "LORA STYLE AUDIT TARGET" in prompt
    assert "style_drift:" in prompt

    # High overall score (90) must STILL fail if style_consistency < min_style_score (85).
    drifted = {
        "enabled": True, "passed": True, "score": 90,
        "dimensions": {
            "subject_accuracy": 95, "style_consistency": 72,
            "composition_readability": 94, "completeness": 95, "artifact_cleanliness": 94,
        },
        "hard_failures": [], "issues": [], "min_style_score": 85,
    }
    assert vlm_qc.passes(drifted, threshold=85) is False

    # Same score passes once style_consistency meets min_style_score.
    aligned = {**drifted, "dimensions": {**drifted["dimensions"], "style_consistency": 90}}
    assert vlm_qc.passes(aligned, threshold=85) is True


def test_prop_studio_single_node_canvas_and_schema(plugin):
    schema = plugin.GameAssetPropStudio.define_schema()
    assert schema.node_id == "GameAssetPropStudio"
    assert schema.is_output_node is True
    assert [o.id for o in schema.outputs] == ["images", "output_dir", "report_json"]

    root = Path(__file__).resolve().parents[1]
    raw = (root / "workflows" / "canvas" / "pro_01_props_studio.json").read_text(encoding="utf-8")
    assert ":\\\\" not in raw and ":/Users" not in raw and "/home/" not in raw
    data = json.loads(raw)
    assert len(data["nodes"]) == 1
    assert data["links"] == []
    node = data["nodes"][0]
    assert node["type"] == "GameAssetPropStudio"
    assert len(node["widgets_values"]) == len(schema.inputs)


def test_character_studio_schema_canvas_and_turnaround_mask_alignment(plugin):
    import numpy as np
    from PIL import Image
    from core import turnaround

    schema = plugin.GameAssetCharacterStudio.define_schema()
    assert schema.node_id == "GameAssetCharacterStudio"
    assert schema.is_output_node is True
    assert [o.id for o in schema.outputs] == ["main_image", "sheet_image", "output_dir", "report_json"]

    root = Path(__file__).resolve().parents[1]
    raw = (root / "workflows" / "canvas" / "pro_02_character_studio.json").read_text(encoding="utf-8")
    assert ":\\\\" not in raw and ":/Users" not in raw and "/home/" not in raw
    data = json.loads(raw)
    assert len(data["nodes"]) == 1 and data["links"] == []
    assert len(data["nodes"][0]["widgets_values"]) == len(schema.inputs)

    # Test mask-assisted 3-view alignment on light silver armor (where dark-ink threshold <180 fails!)
    sheet = Image.new("RGB", (900, 300), (235, 235, 235))
    mask = np.zeros((300, 900), dtype=np.float32)
    # 3 light-silver silhouettes with slightly different heights & baselines
    boxes = [(100, 30, 200, 270), (400, 36, 500, 276), (700, 28, 800, 266)]
    arr = np.array(sheet)
    for x0, y0, x1, y1 in boxes:
        arr[y0:y1, x0:x1] = (210, 215, 220)  # bright silver (>180!)
        mask[y0:y1, x0:x1] = 1.0
    light_sheet = Image.fromarray(arr, mode="RGB")
    aligned, report = turnaround.align_three_views(light_sheet, foreground_mask=mask)
    assert report["aligned"] is True and report["mask_assisted"] is True
    guides = turnaround.draw_alignment_guides(aligned, report)
    assert guides.size == (900, 300)
    views = turnaround.split_three_views(aligned)
    assert set(views) == {"front", "side", "back"} and all(v.size == (300, 300) for v in views.values())

    # Test dynamic turnaround prompt assembly (zero Mira hardcoding)
    req = prompt_expander.build_turnaround_caption_request("背面带金色披风", lora_active=True)
    assert "reference image" in req and "背面带金色披风" in req
    t_prompt, _ = prompt_expander.assemble_turnaround_prompt(
        "stocky chunky medieval paladin in silver armor and royal blue tunic",
        trigger_words=["DXD"],
        lora_active=True,
    )
    assert t_prompt.startswith("DXD, Orthographic three-view") and "Mira" not in t_prompt


def test_front_apose_symmetric_joint_caps_underpainting():
    from core import character_rig
    from test_core_character_rig import figure

    image, points = figure()
    capped = character_rig.slice_character_parts(
        image, points, rig_view=character_rig.FRONT, front_joint_caps=True,
    )
    assert capped.joint_caps is not None
    assert len(capped.parts) == 10
    for joint in ("head", "upper_arm_l", "upper_arm_r", "lower_arm_l", "lower_arm_r",
                  "thigh_l", "thigh_r", "calf_l", "calf_r"):
        assert joint in capped.joint_caps
        assert capped.joint_caps[joint]["underpaint_px"] > 0


def test_three_quarter_idle_and_walk_dual_animation_export(tmp_path):
    from core import character_rig, walk_cycle
    from test_ankle_slicing import sprite

    image, points = sprite()
    spec = character_rig.CharacterSpec(
        run_id="idle_demo", asset_id="CHAR_CHIBI_001", name="铁壁小圣骑",
        tier="SSR", steps=("full_body",), description="三头半身欧卡圣骑士",
        outfit_variants=("短板甲",), style_profile="generic_universal@v1",
        seed=42, apose_prompt="DXD test", rig_view=character_rig.THREE_QUARTER,
    )
    item, slices = character_rig.export_2d_rig_bundle(
        tmp_path, spec, image, points,
        joint_caps=True, stylized_chibi=True, include_idle=True,
    )
    assert len(slices.parts) == 12
    export_dir = tmp_path / "idle_demo" / item["export_dir"]
    sk = json.loads((export_dir / "spine_skeleton.json").read_text(encoding="utf-8"))
    assert "walk" in sk["animations"] and "idle" in sk["animations"]
    assert (export_dir / "idle_cycle.gif").is_file()
    assert (export_dir / "idle_cycle_sheet.png").is_file()
    assert (export_dir / "walk_cycle.gif").is_file()
    html = (export_dir / "character_anim_preview.html").read_text(encoding="utf-8")
    assert "待机呼吸 Idle" in html and "走路循环 Walk" in html


def test_chibi_three_quarter_slicing_preserves_far_arm_and_raised_pauldron():
    from PIL import Image, ImageDraw
    from core import character_rig

    # Build a synthetic chunky 3.5-head right-facing chibi sprite with a raised near shoulder
    # pauldron above neck height and a nearly horizontal far arm extending right.
    img = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # Head (above neck y=132)
    d.ellipse((215, 35, 315, 140), fill=(240, 200, 175, 255))
    # Torso chest/waist (x=198..314, y=132..325)
    d.rounded_rectangle((198, 132, 314, 325), radius=24, fill=(170, 180, 195, 255))
    # Raised near shoulder pauldron (reaches up to y=108, higher than neck y=132!) + near arm
    d.ellipse((125, 108, 225, 200), fill=(245, 195, 50, 255))
    d.line((195, 160, 140, 210, 102, 252), fill=(40, 110, 210, 255), width=42)
    d.ellipse((78, 232, 126, 278), fill=(240, 195, 170, 255))
    # Horizontal far arm (right side, y=165..225, reaching x=430)
    d.ellipse((295, 150, 338, 196), fill=(245, 195, 50, 255))
    d.line((315, 172, 356, 216, 412, 220), fill=(40, 110, 210, 255), width=40)
    d.ellipse((392, 196, 442, 244), fill=(240, 195, 170, 255))
    # Chunky inverted-V legs + boots
    d.line((220, 310, 178, 388, 146, 454), fill=(30, 80, 160, 255), width=46)
    d.rounded_rectangle((118, 438, 188, 474), radius=10, fill=(120, 65, 35, 255))
    d.line((296, 315, 324, 382, 324, 450), fill=(30, 80, 160, 255), width=46)
    d.rounded_rectangle((302, 436, 376, 474), radius=10, fill=(120, 65, 35, 255))

    kp = {
        "nose": [304.0, 102.0, 0.9],
        "left_eye": [308.0, 87.0, 0.9],
        "right_eye": [285.0, 86.0, 0.9],
        "left_ear": [310.0, 100.0, 0.9],
        "right_ear": [235.0, 98.0, 0.9],
        "left_shoulder": [315.0, 172.0, 0.9],
        "right_shoulder": [201.0, 157.0, 0.9],
        "left_elbow": [356.0, 216.0, 0.9],
        "right_elbow": [140.0, 210.0, 0.9],
        "left_wrist": [406.0, 220.0, 0.9],
        "right_wrist": [102.0, 252.0, 0.9],
        "left_hip": [296.0, 316.0, 0.9],
        "right_hip": [220.0, 310.0, 0.9],
        "left_knee": [324.0, 382.0, 0.9],
        "right_knee": [178.0, 388.0, 0.9],
        "left_ankle": [324.0, 450.0, 0.9],
        "right_ankle": [146.0, 454.0, 0.9],
    }
    slices = character_rig.slice_character_parts(
        img, kp, rig_view=character_rig.THREE_QUARTER, joint_caps=True, stylized_chibi=True,
    )
    assert len(slices.parts) == 12
    # Torso must NOT swallow the horizontally extended far arm past left_shoulder + small margin
    torso = slices.parts["torso"]
    assert torso.x + torso.image.width < 340
    # Head must NOT chop off the raised near shoulder pauldron (x < 195)
    head = slices.parts["head"]
    assert head.x >= 195
    # Near shoulder pauldron top must remain intact on upper_arm_r
    upper_r = slices.parts["upper_arm_r"]
    assert upper_r.y <= 120
    # Far upper arm must hold substantial pixels (not starved to a tiny sliver)
    upper_l = slices.parts["upper_arm_l"]
    assert upper_l.image.width >= 50 and upper_l.image.height >= 50


def test_2d_flexible_mesh_skinning_spine_and_dragonbones_export(tmp_path):
    from core import character_rig, mesh_skinning
    from test_ankle_slicing import sprite

    image, points = sprite()
    spec = character_rig.CharacterSpec(
        run_id="mesh_demo", asset_id="CHAR_MESH_001", name="柔性绑定游侠",
        tier="SSR", steps=("full_body",), description="七头身欧美轻甲游侠",
        outfit_variants=("短皮甲",), style_profile="generic_universal@v1",
        seed=42, apose_prompt="test mesh", rig_view=character_rig.THREE_QUARTER,
    )
    item, bundle = mesh_skinning.export_2d_mesh_rig_bundle(
        tmp_path, spec, image, points, stylized_chibi=False,
    )
    # Must export exactly 6 whole-limb parts (elbows, knees, ankles uncut!)
    assert list(bundle.parts.keys()) == list(mesh_skinning.MESH_ORDER)
    for pname, part in bundle.parts.items():
        assert len(part.vertices_canvas) >= 9
        assert len(part.triangles) >= 8
        assert np.allclose(part.weights.sum(axis=1), 1.0, atol=1e-5)

    export_dir = tmp_path / "mesh_demo" / item["export_dir"]
    # Verify Spine 4.2 weighted mesh JSON schema
    sk = json.loads((export_dir / "spine_skeleton.json").read_text(encoding="utf-8"))
    assert "idle" in sk["animations"] and "walk" in sk["animations"]
    atts = sk["skins"][0]["attachments"]
    for pname in mesh_skinning.MESH_ORDER:
        att = atts[pname][pname]
        assert att["type"] == "mesh"
        assert len(att["uvs"]) == 2 * len(bundle.parts[pname].vertices_canvas)
        assert len(att["triangles"]) == 3 * len(bundle.parts[pname].triangles)
        assert len(att["vertices"]) > len(bundle.parts[pname].vertices_canvas)

    # Verify DragonBones 5.5 weighted mesh JSON schema
    db_ske = json.loads((export_dir / "dragonbones_ske.json").read_text(encoding="utf-8"))
    db_tex = json.loads((export_dir / "dragonbones_tex.json").read_text(encoding="utf-8"))
    assert db_ske["version"] == "5.5"
    arm = db_ske["armature"][0]
    assert {a["name"] for a in arm["animation"]} == {"idle", "walk"}
    assert len(arm["skin"][0]["slot"]) == 6
    for slot in arm["skin"][0]["slot"]:
        disp = slot["display"][0]
        assert disp["type"] == "mesh"
        assert len(disp["weights"]) > 0 and len(disp["bonePose"]) > 0
    assert len(db_tex["SubTexture"]) == 6

    # Verify visual assets & interactive HTML
    for fname in (
        "mesh_weights_preview.png", "parts_sheet.png", "character_rig.psd",
        "walk_cycle.gif", "walk_cycle_sheet.png",
        "idle_cycle.gif", "idle_cycle_sheet.png", "character_anim_preview.html",
    ):
        assert (export_dir / fname).is_file(), f"missing {fname}"


def test_qwen3vl_grounding_and_sam2_mask_fusion_with_cross_joint_weights(tmp_path):
    from core import character_rig, mesh_skinning, semantic_rig
    from test_ankle_slicing import sprite

    image, points = sprite()
    # 1. Parse Qwen3-VL 0..1000 normalized JSON grounding + boot orientation
    raw_qwen = (
        '{"boot_orientation":{"screen_left_boot":"right","screen_right_boot":"right","both_facing_right":true},'
        '"costume_notes":"fitted jacket with distinct boots",'
        '"parts":{"head":[420,40,620,250],"torso":[360,220,630,620],'
        '"arm_r":[120,220,420,580],"arm_l":[560,220,860,580],'
        '"leg_r":[260,540,510,960],"leg_l":[500,540,780,960]}}'
    )
    parsed = semantic_rig.parse_qwen_grounding_json(raw_qwen, image.width, image.height)
    assert parsed["parsed"] is True
    assert parsed["boot_orientation"]["both_facing_right"] is True
    assert set(parsed["parts"].keys()) == set(semantic_rig.WHOLE_PARTS)

    # 2. Build SAM 2 prompts combining Qwen boxes + skeleton pos/neg points
    prompts = semantic_rig.build_sam2_part_prompts(points, parsed, image.size)
    assert set(prompts.keys()) == set(semantic_rig.WHOLE_PARTS)
    for pname, pspec in prompts.items():
        assert len(pspec["box"]) == 4
        assert len(pspec["pos_points"]) >= 3 and len(pspec["neg_points"]) >= 4

    # 3. Synthesize mock SAM 2 soft probability masks and verify clean fusion + cross-joint root weights
    axes = character_rig._segments(points)
    alpha = np.asarray(image)[..., 3]
    owners12 = character_rig._connected_owners(alpha, axes, points, True, protect_chest=True)
    character_rig._split_feet(owners12, alpha, axes, points)
    fine_to_whole = {
        "upper_arm_l": "arm_l", "lower_arm_l": "arm_l",
        "upper_arm_r": "arm_r", "lower_arm_r": "arm_r",
        "thigh_l": "leg_l", "calf_l": "leg_l", "foot_l": "leg_l",
        "thigh_r": "leg_r", "calf_r": "leg_r", "foot_r": "leg_r",
        "torso": "torso", "head": "head",
    }
    mock_sam2 = {}
    for pname in mesh_skinning.MESH_ORDER:
        m = np.zeros(alpha.shape, dtype=np.float32)
        for fi, fn in enumerate(character_rig.PARTS_12):
            if fine_to_whole[fn] == pname:
                m[owners12 == fi] = 0.92
        mock_sam2[pname] = m

    parts, _, _, cap_metrics = mesh_skinning.slice_character_mesh_parts(
        image, points, rig_view=character_rig.THREE_QUARTER, sam2_probs=mock_sam2,
    )
    assert cap_metrics["_sam2_fusion"]["sam2_valid_parts"] == 6
    # Cross-joint smooth weights: arm_r must bind torso + upper_arm_r + lower_arm_r with non-zero torso blend!
    assert parts["arm_r"].bones == ("torso", "upper_arm_r", "lower_arm_r")
    assert parts["arm_r"].weights[:, 0].max() > 0.15
    # leg_r must bind hip + thigh_r + calf_r + foot_r with non-zero hip blend!
    assert parts["leg_r"].bones == ("hip", "thigh_r", "calf_r", "foot_r")
    assert parts["leg_r"].weights[:, 0].max() > 0.10
    # head must bind torso + head
    assert parts["head"].bones == ("torso", "head")


def test_pose_template_resolution_and_seamless_boot_alignment():
    from PIL import Image, ImageDraw
    from core import character_rig, pose_template

    # 1. Verify all built-in 3D clay pose templates exist and load cleanly
    img_n3q, p_n3q = pose_template.load_pose_template_rgb("three_quarter_right", stylized_chibi=False)
    img_c3q, p_c3q = pose_template.load_pose_template_rgb("three_quarter_right", stylized_chibi=True)
    img_nf, p_nf = pose_template.load_pose_template_rgb("front_apose", stylized_chibi=False)
    assert p_n3q is not None and img_n3q is not None and img_n3q.size == (896, 1344)
    assert p_c3q is not None and img_c3q is not None and img_c3q.size == (1024, 1024)
    assert p_nf is not None and img_nf is not None and img_nf.size == (896, 1344)

    # 2. Synthesize a 3/4 character whose screen-left rear boot points slightly left/forward
    #    while screen-right front boot points strictly RIGHT, then verify seamless boot alignment!
    w, h = 896, 1344
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    pts = {
        "nose": (496.0, 178.0, 0.95),
        "left_eye": (502.0, 154.0, 0.95),
        "right_eye": (468.0, 154.0, 0.95),
        "left_ear": (488.0, 168.0, 0.85),
        "right_ear": (404.0, 166.0, 0.92),
        "left_shoulder": (526.0, 318.0, 0.95),
        "right_shoulder": (352.0, 315.0, 0.95),
        "left_elbow": (612.0, 476.0, 0.95),
        "right_elbow": (254.0, 470.0, 0.95),
        "left_wrist": (698.0, 620.0, 0.95),
        "right_wrist": (164.0, 622.0, 0.95),
        "left_hip": (504.0, 652.0, 0.95),
        "right_hip": (392.0, 650.0, 0.95),
        "left_knee": (558.0, 920.0, 0.95),
        "right_knee": (336.0, 920.0, 0.95),
        "left_ankle": (596.0, 1180.0, 0.95),
        "right_ankle": (284.0, 1180.0, 0.95),
    }
    # Head, torso, arms, legs (with rounded joint caps so every keypoint is solidly on foreground)
    draw.ellipse((392, 84, 520, 232), fill=(210, 165, 130, 255))
    draw.rectangle((422, 220, 480, 316), fill=(210, 165, 130, 255))
    draw.rounded_rectangle((344, 294, 536, 672), radius=36, fill=(45, 110, 120, 255))
    draw.line([pts["right_shoulder"][:2], pts["right_elbow"][:2], pts["right_wrist"][:2]], fill=(45, 110, 120, 255), width=56)
    draw.line([pts["left_shoulder"][:2], pts["left_elbow"][:2], pts["left_wrist"][:2]], fill=(38, 92, 102, 255), width=52)
    for k in ("right_shoulder", "right_elbow", "right_wrist", "left_shoulder", "left_elbow", "left_wrist"):
        jx, jy = pts[k][:2]
        draw.ellipse((jx - 28, jy - 28, jx + 28, jy + 28), fill=(45, 110, 120, 255))
    draw.line([pts["right_hip"][:2], pts["right_knee"][:2], pts["right_ankle"][:2]], fill=(135, 105, 72, 255), width=74)
    draw.line([pts["left_hip"][:2], pts["left_knee"][:2], pts["left_ankle"][:2]], fill=(120, 92, 64, 255), width=70)
    for k in ("right_hip", "right_knee", "left_hip", "left_knee"):
        jx, jy = pts[k][:2]
        draw.ellipse((jx - 36, jy - 36, jx + 36, jy + 36), fill=(135, 105, 72, 255))
    # Front (screen-right) boot pointing cleanly RIGHT
    draw.polygon([(566, 1120), (626, 1120), (634, 1200), (724, 1236), (724, 1258), (566, 1258)], fill=(110, 62, 42, 255))
    # Rear (screen-left) boot pointing slightly LEFT/front (should fail toe_not_right:right)
    draw.polygon([(252, 1120), (316, 1120), (318, 1258), (222, 1258), (236, 1212)], fill=(110, 62, 42, 255))

    g_before = character_rig.validate_three_quarter_rig(canvas, pts, stylized_chibi=False)
    assert g_before["passed"] is False
    assert "toe_not_right:right" in g_before["issues"]

    aligned, meta = pose_template.align_rear_boot_parallel_right(canvas, pts)
    assert meta["applied"] is True
    g_after = character_rig.validate_three_quarter_rig(aligned, pts, stylized_chibi=False)
    assert g_after["passed"] is True, f"Expected aligned boot to pass gate, got {g_after['issues']}"
    assert g_after["pose_metrics"]["right_toe_offset_px"] > 25.0


def test_single_mesh_zero_cut_harmonic_dqs_and_exports(tmp_path):
    from PIL import Image, ImageDraw
    from core import character_rig, single_mesh_skinning

    w, h = 896, 1344
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    pts = {
        "nose": (496.0, 178.0, 0.95),
        "left_eye": (502.0, 154.0, 0.95),
        "right_eye": (468.0, 154.0, 0.95),
        "left_ear": (488.0, 168.0, 0.85),
        "right_ear": (404.0, 166.0, 0.92),
        "left_shoulder": (526.0, 318.0, 0.95),
        "right_shoulder": (352.0, 315.0, 0.95),
        "left_elbow": (612.0, 476.0, 0.95),
        "right_elbow": (254.0, 470.0, 0.95),
        "left_wrist": (698.0, 620.0, 0.95),
        "right_wrist": (164.0, 622.0, 0.95),
        "left_hip": (504.0, 652.0, 0.95),
        "right_hip": (392.0, 650.0, 0.95),
        "left_knee": (558.0, 920.0, 0.95),
        "right_knee": (336.0, 920.0, 0.95),
        "left_ankle": (596.0, 1180.0, 0.95),
        "right_ankle": (284.0, 1180.0, 0.95),
    }
    draw.ellipse((392, 84, 520, 232), fill=(210, 165, 130, 255))
    draw.rectangle((422, 220, 480, 316), fill=(210, 165, 130, 255))
    draw.rounded_rectangle((344, 294, 536, 672), radius=36, fill=(45, 110, 120, 255))
    draw.line([pts["right_shoulder"][:2], pts["right_elbow"][:2], pts["right_wrist"][:2]], fill=(45, 110, 120, 255), width=56)
    draw.line([pts["left_shoulder"][:2], pts["left_elbow"][:2], pts["left_wrist"][:2]], fill=(38, 92, 102, 255), width=52)
    for k in ("right_shoulder", "right_elbow", "right_wrist", "left_shoulder", "left_elbow", "left_wrist"):
        jx, jy = pts[k][:2]
        draw.ellipse((jx - 28, jy - 28, jx + 28, jy + 28), fill=(45, 110, 120, 255))
    draw.line([pts["right_hip"][:2], pts["right_knee"][:2], pts["right_ankle"][:2]], fill=(135, 105, 72, 255), width=74)
    draw.line([pts["left_hip"][:2], pts["left_knee"][:2], pts["left_ankle"][:2]], fill=(120, 92, 64, 255), width=70)
    for k in ("right_hip", "right_knee", "left_hip", "left_knee"):
        jx, jy = pts[k][:2]
        draw.ellipse((jx - 36, jy - 36, jx + 36, jy + 36), fill=(135, 105, 72, 255))
    draw.polygon([(566, 1120), (626, 1120), (634, 1200), (724, 1236), (724, 1258), (566, 1258)], fill=(110, 62, 42, 255))
    draw.polygon([(254, 1120), (314, 1120), (322, 1200), (412, 1236), (412, 1258), (254, 1258)], fill=(110, 62, 42, 255))

    spec = character_rig.CharacterSpec(
        asset_id="TEST_0CUT_001",
        name="ZeroCutHero",
        tier="SSR",
        run_id="test_0cut",
        seed=42,
        steps=8,
        description="test ranger",
        outfit_variants=(),
        rig_view=character_rig.THREE_QUARTER,
        apose_prompt="test",
        style_profile="casual_cartoon@v1",
    )
    item, bundle = single_mesh_skinning.export_single_mesh_rig_bundle(
        tmp_path, spec, canvas, pts, stylized_chibi=False,
    )
    assert item["rig_mode"] == "single_mesh_dqs"
    assert len(bundle.vertices_canvas) > 200
    assert len(bundle.triangles) > 300
    assert bundle.skeleton["skins"][0]["attachments"]["body"]["body"]["type"] == "mesh"
    assert bundle.dragonbones_ske["armature"][0]["skin"][0]["slot"][0]["display"][0]["type"] == "mesh"
    assert "walk" in bundle.skeleton["animations"] and "idle" in bundle.skeleton["animations"]
    out_dir = tmp_path / "test_0cut" / item["export_dir"]
    for fname in ("spine_skeleton.json", "dragonbones_ske.json", "dragonbones_tex.json", "walk_cycle.gif", "idle_cycle.gif", "character_rig.psd"):
        assert (out_dir / fname).is_file()

    # Waist & belt vertices must never absorb lower-arm weights across the torso-forearm gap.
    bnames = list(bundle.bone_names)
    la_cols = [bnames.index(b) for b in ("lower_arm_l", "lower_arm_r") if b in bnames]
    v = bundle.vertices_canvas
    waist_core = (v[:, 0] >= 370) & (v[:, 0] <= 530) & (v[:, 1] >= 480) & (v[:, 1] <= 630)
    assert waist_core.any()
    assert float(bundle.weights[waist_core][:, la_cols].sum(axis=1).max()) < 1e-4

    # Both normal-proportion showcase CSVs must parse cleanly for 3/4 rigging.
    for rel_csv in ("examples/demo_normal_characters.csv", "examples/demo_oka_normal_characters.csv"):
        loaded = character_rig.load_characters(rel_csv, rig_view=character_rig.THREE_QUARTER)
        assert len(loaded) >= 5













