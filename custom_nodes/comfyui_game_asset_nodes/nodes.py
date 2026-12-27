"""V3 schemas and tensor transport. Asset operations live in the shared core."""

import json
import uuid
from dataclasses import replace
from pathlib import Path

import folder_paths
import torch
from comfy_api.latest import io
from comfy_execution.graph_utils import ExecutionBlocker

from .core import (character_rig, hand_review, image_spec, lora_skills, manifest_store, pose_detector, prompt_expander,
                   prop_batch, quality_gate, scene_layers, style_config, style_guard, turnaround, vlm_qc)

CATEGORY = "GameAsset-Flow"
Checked = io.Custom("GAME_ASSET_CHECKED")
AssetSpec = io.Custom("GAME_ASSET_SPEC")
CharacterSpecPort = io.Custom("GAME_CHARACTER_SPEC")
_LORA_CACHE: dict[tuple[str, int, int], dict] = {}


def _lora_options():
    getter = getattr(folder_paths, "get_filename_list", None)
    names = list(getter("loras")) if callable(getter) else []
    return [style_config.NONE_LORA, *names]


def _extract_output_dir(value: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if isinstance(data, dict):
            for key in ("directory", "export_dir", "output_dir"):
                if isinstance(data.get(key), str) and data[key].strip():
                    return data[key].strip()
            return ""
    if raw.startswith("未归档"):
        return ""
    return raw


def _save_preview(tensor, prefix="ga_preview"):
    temp_dir = Path(getattr(folder_paths, "get_temp_directory", lambda: folder_paths.get_output_directory())())
    temp_dir.mkdir(parents=True, exist_ok=True)
    image = image_spec.from_pixels(_array(tensor))
    name = f"{prefix}_{uuid.uuid4().hex[:10]}.png"
    image.save(temp_dir / name, format="PNG")
    return {"filename": name, "subfolder": "", "type": "temp"}


def _metadata():
    return [
        io.Combo.Input("asset_type", options=list(style_guard.ASSET_TYPES)),
        io.Combo.Input("rarity", options=list(manifest_store.RARITIES)),
        io.Combo.Input("style_profile", options=list(style_guard.load_profiles()),
                       default=style_guard.DEFAULT_PROFILE),
    ]


def _spec():
    return [
        io.Combo.Input("target_size", options=[str(v) for v in image_spec.TARGET_SIZES], default="512"),
        io.Int.Input("alpha_threshold", default=image_spec.ALPHA_THRESHOLD, min=1, max=255),
    ]


def _array(tensor):
    return tensor.detach().float().cpu().numpy()


class GameAssetCsvBatchLoader(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GameAssetCsvBatchLoader · 道具导表批量加载",
            category=CATEGORY,
            inputs=[
                io.String.Input("csv_path", default=prop_batch.DEFAULT_CSV,
                                tooltip="相对项目根目录。粘贴 CSV 时忽略该路径。"),
                io.String.Input("run_id", default=prop_batch.DEFAULT_RUN),
                io.Int.Input("start_row", default=1, min=1, tooltip="数据行从 1 开始，不含表头。"),
                io.Int.Input("limit", default=0, min=0, tooltip="0 读取到表尾。先选行，再跳过已完成项。"),
                io.Int.Input("base_seed", default=42, min=0, max=2**53 - 1),
                io.Boolean.Input("use_art_notes", default=True),
                io.Boolean.Input("skip_completed", default=True),
                io.String.Input("csv_text", multiline=True, optional=True, default="",
                                tooltip="可粘贴或直接拖入含表头的道具 CSV，留空则读取文件或单件手填。"),
                io.String.Input("single_name", optional=True, default="",
                                tooltip="单件手填模式：道具名称（填写下方单件描述时生效）。"),
                io.String.Input("single_category", optional=True, default="generic",
                                tooltip="单件手填模式：支持任意自定义品类，如 sword / potion / bell。"),
                io.Combo.Input("single_rarity", options=list(manifest_store.RARITIES), optional=True, default="common"),
                io.Combo.Input("single_target_size", options=[str(v) for v in image_spec.TARGET_SIZES], optional=True, default="512"),
                io.String.Input("single_description", multiline=True, optional=True, default="",
                                tooltip="单件手填模式：留空则走 CSV 批量；填写描述则直接生成单件道具。"),
                io.Int.Input("auto_retry_limit", optional=True, default=2, min=0, max=4,
                             tooltip="质检未通过时，工坊自动换新种子重生成的最大轮次（0 关闭自动重跑）。"),
                io.String.Input("style_bundle", optional=True, force_input=True,
                                tooltip="可选连接 GameStyleConfig，统一覆盖画风与 LoRA 触发词。"),
            ],
            outputs=[
                AssetSpec.Output("asset_spec", is_output_list=True),
                io.Int.Output("seed", is_output_list=True),
                io.String.Output("summary", is_output_list=True),
            ],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        return float("nan")

    @classmethod
    def execute(cls, csv_path, run_id, start_row, limit, base_seed, use_art_notes,
                skip_completed, csv_text="", single_name="", single_category="generic",
                single_rarity="common", single_target_size="512", single_description="",
                style_bundle=None, auto_retry_limit=2):
        specs = prop_batch.load_props(
            csv_path, output_root=Path(folder_paths.get_output_directory()) / CATEGORY,
            run_id=run_id, start_row=start_row, limit=limit, base_seed=base_seed,
            use_art_notes=use_art_notes, skip_completed=skip_completed, csv_text=csv_text,
            style_bundle=style_bundle, single_description=single_description,
            single_name=single_name, single_category=single_category,
            single_rarity=single_rarity, single_target_size=int(single_target_size),
        )
        if not specs:
            # The executor repeats the last element of shorter lists alongside widgets.
            # A silent blocker avoids indexing an empty list and leaves the summary visible.
            stop = ExecutionBlocker(None)
            return io.NodeOutput([stop], [stop], [f"{run_id} · 待生成 0 件，无需执行"])
        summaries = [
            f"{s.name} · {s.asset_id} · {s.target_size}px · {s.rarity} · {s.style_profile} · seed {s.seed}"
            + (f" · 第 {s.attempt} 次重试" if s.attempt > 1 else "")
            for s in specs
        ]
        return io.NodeOutput(specs, [s.seed for s in specs], summaries)


class GamePromptStyleGuard(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GamePromptStyleGuard · 风格护栏",
            category=CATEGORY,
            inputs=[
                io.String.Input("description", multiline=True, default=""),
                io.String.Input("category", default="bell", tooltip="仅道具使用，支持风格表品类或自定义品类"),
                *_metadata(), AssetSpec.Input("asset_spec", optional=True),
                io.String.Input("style_bundle", optional=True, force_input=True),
                io.Custom("CLIP").Input("expand_clip", optional=True,
                                        tooltip="可选连接本地 Qwen3-VL CLIP，开启智能扩写时自动按画风扩写为英文提示词。"),
                CharacterSpecPort.Input("character_spec", optional=True,
                                        tooltip="可选连接角色规格，用于 2D 骨骼角色起稿的画风约束与智能扩写。"),
            ],
            outputs=[io.String.Output("final_prompt"), io.String.Output("warnings")],
        )

    @classmethod
    def execute(cls, description, category, asset_type, rarity, style_profile, asset_spec=None,
                style_bundle=None, expand_clip=None, character_spec=None):
        bundle = style_config.parse_style_bundle(style_bundle)
        override = None
        triggers = ()
        allow_custom = False
        item_name = ""
        enable_expand = True
        lora_active = bool(bundle and bundle.get("enable_lora") and bundle.get("loras"))
        active_skill = lora_skills.match_lora_skill(bundle.get("loras")) if (bundle and lora_active) else None

        # Character 2D rigging path (Pro 02): expand appearance & rig-friendly outfit while keeping pose geometry safe.
        if character_spec is not None:
            style_profile = character_spec.style_profile
            if getattr(character_spec, "custom_style_prompt", ""):
                override = {"style_prompt": character_spec.custom_style_prompt}
            triggers = getattr(character_spec, "trigger_words", ())
            if bundle is not None:
                if bundle["style_profile"]:
                    style_profile = bundle["style_profile"]
                if bundle["custom_style_prompt"]:
                    override = {"style_prompt": bundle["custom_style_prompt"]}
                if bundle["trigger_words"]:
                    triggers = tuple(bundle["trigger_words"])
                enable_expand = bool(bundle.get("enable_llm_expand", True))
            fallback_text = character_spec.apose_prompt
            warnings: list[str] = []
            if expand_clip is not None and enable_expand and str(character_spec.description or "").strip():
                profiles = style_guard.load_profiles()
                prof = profiles.get(style_profile, {})
                outfit = character_spec.outfit_variants[0] if character_spec.outfit_variants else ""
                req = prompt_expander.build_character_expansion_request(
                    character_spec.description,
                    name=character_spec.name,
                    outfit=outfit,
                    rig_view=character_spec.rig_view,
                    style_profile=style_profile,
                    style_prompt=prof.get("style_prompt", ""),
                    custom_style_prompt=(override or {}).get("style_prompt", ""),
                    llm_style_guide=prof.get("llm_style_guide"),
                    lora_active=lora_active,
                    lora_skill=active_skill,
                )
                try:
                    from comfy_extras.nodes_textgen import TextGenerateV2

                    gen = TextGenerateV2.execute(
                        clip=expand_clip, prompt=req, max_length=240,
                        sampling_mode={"sampling_mode": "off"}, thinking=False,
                        use_default_template=True,
                    )
                    expanded, exp_warnings = prompt_expander.assemble_character_rig_prompt(
                        gen.args[0],
                        rig_view=character_spec.rig_view,
                        trigger_words=triggers,
                        fallback_prompt=fallback_text,
                        conflict_terms=prof.get("conflict_terms"),
                        lora_skill=active_skill,
                    )
                    tag = (
                        f"✨ 本地 Qwen3-VL 已按 LoRA Skill「{active_skill.get('name', active_skill.get('id'))}」套版扩写角色"
                        if active_skill
                        else f"✨ 本地 Qwen3-VL 已按「{style_profile}」智能扩写角色设定"
                    )
                    all_warnings = [tag, *exp_warnings]
                    return io.NodeOutput(expanded, "\n".join(w for w in all_warnings if w))
                except Exception as exc:
                    warnings.append(f"角色扩写降级为标准模板：{exc}")
            return io.NodeOutput(fallback_text, "\n".join(warnings))

        if asset_spec is not None:
            description, category = asset_spec.description, asset_spec.category
            asset_type, rarity = asset_spec.asset_type, asset_spec.rarity
            style_profile = asset_spec.style_profile
            item_name = getattr(asset_spec, "name", "")
            if getattr(asset_spec, "custom_style_prompt", ""):
                override = {"style_prompt": asset_spec.custom_style_prompt}
            triggers = getattr(asset_spec, "trigger_words", ())
            allow_custom = bool(getattr(asset_spec, "allow_custom_category", False))
        if bundle is not None:
            if bundle["style_profile"]:
                style_profile = bundle["style_profile"]
            if bundle["custom_style_prompt"]:
                override = {"style_prompt": bundle["custom_style_prompt"]}
            if bundle["trigger_words"]:
                triggers = tuple(bundle["trigger_words"])
            enable_expand = bool(bundle.get("enable_llm_expand", True))
            allow_custom = True
        fallback_text, warnings = style_guard.build_prompt(
            description, category=category, asset_type=asset_type, rarity=rarity,
            style_profile=style_profile, style_override=override,
            allow_custom_category=allow_custom, trigger_words=triggers,
        )
        if expand_clip is not None and enable_expand and str(description or "").strip():
            profiles = style_guard.load_profiles()
            prof = profiles.get(style_profile, {})
            req = prompt_expander.build_expansion_request(
                description,
                name=item_name,
                style_profile=style_profile,
                style_prompt=prof.get("style_prompt", ""),
                custom_style_prompt=(override or {}).get("style_prompt", ""),
                llm_style_guide=prof.get("llm_style_guide"),
                lora_active=lora_active,
                lora_skill=active_skill,
                asset_type=asset_type,
                category=category,
                rarity=rarity,
            )
            try:
                from comfy_extras.nodes_textgen import TextGenerateV2

                gen = TextGenerateV2.execute(
                    clip=expand_clip, prompt=req, max_length=260,
                    sampling_mode={"sampling_mode": "off"}, thinking=False,
                    use_default_template=True,
                )
                expanded, exp_warnings = prompt_expander.sanitize_expanded_prompt(
                    gen.args[0],
                    trigger_words=triggers,
                    fallback_prompt=fallback_text,
                    conflict_terms=prof.get("conflict_terms"),
                    category=category if (asset_type == "prop" and category in prof.get("categories", {})) else None,
                    lora_skill=active_skill,
                    skill_section="prop_skill",
                )
                tag = (
                    f"✨ 本地 Qwen3-VL 已按 LoRA Skill「{active_skill.get('name', active_skill.get('id'))}」套版扩写"
                    if active_skill
                    else f"✨ 本地 Qwen3-VL 已按「{style_profile}」智能扩写"
                )
                all_warnings = [tag, *warnings, *exp_warnings]
                return io.NodeOutput(expanded, "\n".join(w for w in all_warnings if w))
            except Exception as exc:
                warnings = [*warnings, f"本地扩写降级为标准模板：{exc}"]
        return io.NodeOutput(fallback_text, "\n".join(warnings))


class GameAssetSpecNormalizer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GameAssetSpecNormalizer · 图标规格化",
            category=CATEGORY,
            inputs=[
                io.Image.Input("image"), *_spec(),
                io.Float.Input("subject_ratio", default=0.78, min=0.01, max=1.0, step=0.01),
                io.Combo.Input("mask_mode", options=list(image_spec.MASK_MODES),
                               tooltip="LoadImage 用 transparency，前景抠图遮罩用 foreground"),
                io.Mask.Input("mask", optional=True), AssetSpec.Input("asset_spec", optional=True),
            ],
            outputs=[io.Image.Output("rgba"), io.Image.Output("thumb64"), io.Image.Output("thumb128")],
        )

    @classmethod
    def execute(cls, image, target_size, alpha_threshold, subject_ratio, mask_mode, mask=None,
                asset_spec=None):
        if asset_spec is not None:
            target_size = asset_spec.target_size
        source = image_spec.from_pixels(
            _array(image), None if mask is None else _array(mask), mask_mode
        )
        # Match the CLI's smooth enlargement for CSV rows only.
        icons = image_spec.normalize_image(
            source, int(target_size), subject_ratio, alpha_threshold,
            smooth_upscale=asset_spec is not None,
        )
        return io.NodeOutput(*(
            torch.from_numpy(image_spec.to_pixels(icon))
            for icon in (icons.image, icons.thumb64, icons.thumb128)
        ))


class GameAssetQualityGate(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GameAssetQualityGate · 双门禁质检",
            category=CATEGORY,
            inputs=[
                io.Image.Input("image"), *_spec(), AssetSpec.Input("asset_spec", optional=True),
                io.Custom("CLIP").Input("review_clip", optional=True,
                                        tooltip="可选连接本地 Qwen3-VL CLIP，开启双门禁时对成品进行 5 维视觉审片。"),
                io.String.Input("style_bundle", optional=True, force_input=True,
                                tooltip="可选连接 GameStyleConfig，读取是否开启本地 Qwen3-VL 视觉审片及阈值。"),
                io.String.Input("final_prompt", optional=True, force_input=True,
                                tooltip="可选连接最终提示词，供本地 Qwen3-VL 核对画面与目标描述是否一致。"),
            ],
            outputs=[Checked.Output("checked"), io.Boolean.Output("passed"),
                     io.String.Output("rule_gate")],
        )

    @classmethod
    def execute(cls, image, target_size, alpha_threshold, asset_spec=None,
                review_clip=None, style_bundle=None, final_prompt=""):
        if asset_spec is not None:
            target_size = asset_spec.target_size
        icon = image_spec.from_pixels(_array(image))
        report = quality_gate.check_image(icon, int(target_size), alpha_threshold)
        bundle = style_config.parse_style_bundle(style_bundle)
        vlm_review = None
        vlm_threshold = float((bundle or {}).get("vlm_threshold", 85.0))
        vlm_ok = True
        if review_clip is not None and bundle and bundle.get("enable_vlm_qc"):
            from PIL import Image as PILImage
            from comfy_extras.nodes_textgen import TextGenerateV2

            rgba = icon.convert("RGBA")
            neutral = PILImage.new("RGBA", rgba.size, (215, 215, 215, 255))
            neutral.alpha_composite(rgba)
            rgb_tensor = torch.from_numpy(image_spec.to_pixels(neutral.convert("RGB")))
            item_name = getattr(asset_spec, "name", "") if asset_spec is not None else ""
            item_type = getattr(asset_spec, "asset_type", "prop") if asset_spec is not None else "prop"
            brief_parts = [p for p in (item_name, str(final_prompt or "").strip()) if p]
            brief = ". ".join(brief_parts) if brief_parts else "isolated game item"
            matched_skill = lora_skills.match_lora_skill(bundle.get("loras"))
            qc_skill = (
                matched_skill.get("qc_skill")
                if isinstance(matched_skill, dict) and isinstance(matched_skill.get("qc_skill"), dict)
                else None
            )
            images_payload = {"image1": rgb_tensor}
            ref_used = False
            if qc_skill:
                ref_path = lora_skills.resolve_skill_asset(matched_skill, qc_skill.get("reference_image"))
                if ref_path is not None:
                    with PILImage.open(ref_path) as ref_im:
                        ref_tensor = torch.from_numpy(image_spec.to_pixels(ref_im.convert("RGB")))
                    images_payload["image2"] = ref_tensor
                    ref_used = True
            q = vlm_qc.review_prompt(brief, item_type, qc_skill=qc_skill, has_reference=ref_used)
            try:
                raw_text = TextGenerateV2.execute(
                    clip=review_clip, prompt=q, max_length=512,
                    images=images_payload,
                    sampling_mode={"sampling_mode": "off"}, thinking=False,
                    use_default_template=True,
                ).args[0]
                vlm_review = vlm_qc.parse_review(raw_text)
            except Exception as exc:
                vlm_review = {
                    "enabled": True, "passed": False, "score": None, "dimensions": {},
                    "hard_failures": ["vlm_error"], "issues": [f"本地视觉审片异常：{exc}"],
                }
            if qc_skill:
                min_style = float(qc_skill.get("min_style_score", vlm_threshold))
                vlm_review["qc_skill"] = str(matched_skill.get("id") or "")
                vlm_review["style_name"] = str(qc_skill.get("style_name") or matched_skill.get("name") or "")
                vlm_review["reference_used"] = ref_used
                vlm_review["min_style_score"] = min_style
                style_val = (vlm_review.get("dimensions") or {}).get("style_consistency")
                if isinstance(style_val, (int, float)) and not isinstance(style_val, bool) and style_val < min_style:
                    vlm_review.setdefault("issues", [])
                    msg = f"style_consistency_below_min ({int(style_val)} < {int(min_style)})"
                    if msg not in vlm_review["issues"]:
                        vlm_review["issues"] = [*vlm_review["issues"], msg]
            vlm_ok = vlm_qc.passes(vlm_review, threshold=vlm_threshold)
        combined_passed = bool(report["passed"] and vlm_ok)
        payload = {**report, "vlm_qc": vlm_review, "dual_gate_passed": combined_passed} if vlm_review is not None else report
        return io.NodeOutput(
            quality_gate.CheckedAsset(icon, report, vlm_qc=vlm_review, vlm_threshold=vlm_threshold),
            combined_passed,
            json.dumps(payload, ensure_ascii=False),
        )


class GameAssetManifestExporter(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GameAssetManifestExporter · 资产归档",
            category=CATEGORY, is_output_node=True,
            inputs=[
                Checked.Input("checked"),
                io.String.Input("run_id", default="sample_run"),
                io.String.Input("asset_id", default="PROP_BELL_001"),
                io.String.Input("name", default="退潮铃"),
                *_metadata(),
                io.String.Input("final_prompt", default="", multiline=True, optional=True),
                io.String.Input("provenance_json", default="{}", multiline=True, optional=True),
                io.String.Input("plan_signature", default="", optional=True),
                io.Combo.Input("tier", options=["R", "SR", "SSR", "group"], optional=True),
                io.String.Input("location_group", default="", optional=True),
                AssetSpec.Input("asset_spec", optional=True),
                io.String.Input("applied_loras_json", optional=True, force_input=True),
            ],
            outputs=[io.String.Output("selected_file"), io.String.Output("item_json")],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        # Re-check files even when a host cache still holds the upstream tensors.
        return float("nan")

    @classmethod
    def execute(cls, checked, run_id, asset_id, name, asset_type, rarity, style_profile,
                final_prompt="", provenance_json="{}", plan_signature="", tier="R", location_group="",
                asset_spec=None, applied_loras_json=None):
        source = json.loads(provenance_json)
        if asset_spec is not None:
            run_id, asset_id, name = asset_spec.run_id, asset_spec.asset_id, asset_spec.name
            asset_type, rarity = asset_spec.asset_type, asset_spec.rarity
            style_profile, plan_signature = asset_spec.style_profile, asset_spec.plan_signature
            if not isinstance(source, dict):
                raise ValueError("provenance_json must contain an object")
            source.setdefault("seed", asset_spec.seed)
        if applied_loras_json:
            loras = json.loads(applied_loras_json)
            if isinstance(source, dict) and isinstance(loras, list):
                source["loras"] = [
                    {"name": str(x.get("name") or x.get("file") or ""),
                     "weight": float(x.get("weight", x.get("strength_model", 0.0)))}
                    for x in loras if isinstance(x, dict) and (x.get("name") or x.get("file"))
                ]
        attempts = int(getattr(asset_spec, "attempt", 1)) if asset_spec is not None else 1
        item = manifest_store.export_asset(
            Path(folder_paths.get_output_directory()) / CATEGORY, checked,
            run_id=run_id, asset_id=asset_id, name=name, asset_type=asset_type, rarity=rarity,
            style_profile=style_profile, final_prompt=final_prompt,
            provenance=source, plan_signature=plan_signature or None,
            tier=tier if asset_type == "character" else None,
            location_group=location_group if asset_type == "scene" else None,
            attempts=attempts,
            vlm_qc=getattr(checked, "vlm_qc", None),
            threshold=float(getattr(checked, "vlm_threshold", 85.0)),
        )
        out_dir = f"{CATEGORY}/{run_id}"
        return io.NodeOutput(item["selected_file"], json.dumps(item, ensure_ascii=False),
                             ui={"asset": [item["selected_file"]], "output_dir": [out_dir],
                                 "status": [item["status"]]})


def _rig_view():
    return io.Combo.Input("rig_view", options=list(character_rig.VIEWS), optional=True,
                          default=character_rig.THREE_QUARTER,
                          tooltip="两个节点选择相同视角。正面用于建模，右向三分之四用于试走。")


class GameCharacterCsvLoader(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GameCharacterCsvLoader · 角色导表加载",
            category=CATEGORY,
            inputs=[
                io.String.Input("csv_path", default=character_rig.DEFAULT_CSV),
                io.String.Input("run_id", default=character_rig.DEFAULT_RUN),
                io.String.Input("asset_id", default="CHAR_MIRA_001",
                                tooltip="按 ID 筛选后再选行。留空按表格顺序读取。"),
                io.Int.Input("start_row", default=1, min=1),
                io.Int.Input("limit", default=1, min=0, tooltip="0 读取到表尾。仅支持单人条目。"),
                io.Int.Input("base_seed", default=42, min=0, max=2**53-1),
                io.Boolean.Input("use_art_notes", default=True),
                io.String.Input("csv_text", default="", multiline=True, optional=True),
                _rig_view(),
                io.String.Input("single_name", default="", optional=True,
                                tooltip="单人手填模式：角色名称（填写下方描述时生效）。"),
                io.String.Input("single_description", default="", multiline=True, optional=True,
                                tooltip="单人手填模式：留空则读 CSV；填写外貌描述则直接生成单角色。"),
                io.String.Input("single_outfit", default="", optional=True,
                                tooltip="单人手填模式：日常服装描述（建议短上衣与清晰裤靴便于拆件）。"),
                io.String.Input("style_bundle", optional=True, force_input=True,
                                tooltip="可选连接 GameStyleConfig，统一覆盖画风与 LoRA 触发词。"),
            ],
            outputs=[
                CharacterSpecPort.Output("character_spec", is_output_list=True),
                io.String.Output("apose_prompt", is_output_list=True),
                io.Int.Output("seed", is_output_list=True),
                io.String.Output("summary", is_output_list=True),
            ],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        return float("nan")

    @classmethod
    def execute(cls, csv_path, run_id, asset_id, start_row, limit, base_seed, use_art_notes,
                csv_text="", rig_view=character_rig.FRONT, single_name="", single_description="",
                single_outfit="", style_bundle=None):
        rows = character_rig.load_characters(
            csv_path, run_id=run_id, asset_id=asset_id, start_row=start_row, limit=limit,
            base_seed=base_seed, use_art_notes=use_art_notes, csv_text=csv_text, rig_view=rig_view,
            style_bundle=style_bundle, single_name=single_name,
            single_description=single_description, single_outfit=single_outfit,
            output_root=Path(folder_paths.get_output_directory()) / CATEGORY,
        )
        specs = [s for s in rows if s.tier != "group"]
        if not specs:
            stop = ExecutionBlocker(None)
            return io.NodeOutput([stop], [stop], [stop], ["没有可绑定的单人角色。请核对选取范围。"])
        if len({s.style_profile for s in specs}) != 1:
            raise ValueError("use a single style_profile per run")
        skipped = len(rows)-len(specs)
        note = f" · 已跳过 {skipped} 组群演" if skipped else ""
        return io.NodeOutput(specs, [s.apose_prompt for s in specs], [s.seed for s in specs],
                             [f"{s.name} · {s.asset_id} · {s.tier} · {s.rig_view} · seed {s.seed}{note}" for s in specs])


class GameCharacterRigBuilder(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GameCharacterRigBuilder · 2D 骨骼检测与拆件归档",
            category=CATEGORY, is_output_node=True,
            inputs=[
                io.Image.Input("apose", tooltip="单人透明 RGBA。右向三分之四试走，或正面 A-Pose。"),
                CharacterSpecPort.Input("character_spec"),
                io.Custom("CLIP").Input("hand_clip", optional=True,
                                        tooltip="连接 Qwen3-VL 后，右向姿态通过才检查双手并启用关节补面。"),
                _rig_view(),
                io.Boolean.Input("follow_spec_view", default=False, optional=True,
                                 tooltip="封装工作流使用：自动跟随上游角色导表的 rig_view 切换，避免手工重复切换。"),
                io.String.Input("final_prompt", optional=True, force_input=True,
                                tooltip="可选接收扩写后的最终提示词，一并写入导出报告与清单。"),
            ],
            outputs=[
                io.Image.Output("rig_preview"), io.Image.Output("parts_sheet"),
                io.String.Output("rig_report"), io.String.Output("export_dir"),
            ],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        return float("nan")

    @classmethod
    def execute(cls, apose, character_spec, rig_view=None, hand_clip=None,
                follow_spec_view=False, final_prompt=None):
        pro_mode = bool(follow_spec_view or (final_prompt is not None and str(final_prompt).strip()))
        if not pro_mode and rig_view is not None and rig_view != character_spec.rig_view:
            raise ValueError("角色导表与骨骼节点的 rig_view 不一致，请选择相同的视角。")
        spec = replace(character_spec, apose_prompt=final_prompt) if (final_prompt and str(final_prompt).strip()) else character_spec
        image = image_spec.from_pixels(_array(apose))
        points = {}
        if image.mode == "RGBA" and image.getchannel("A").getextrema()[1] >= 8:
            path = folder_paths.get_full_path("detection", pose_detector.MODEL)
            if not path:
                raise ValueError(f"models/detection/{pose_detector.MODEL} is required")
            points = pose_detector.detect_pose(image, Path(path))
        gate = character_rig.validate_rig_view(image, points, spec.rig_view)
        gate["style_profile"] = spec.style_profile
        gate["final_prompt"] = spec.apose_prompt
        review = None
        if gate["passed"] and spec.rig_view == character_rig.THREE_QUARTER and hand_clip is not None:
            # Keep the existing no-CLIP contract for legacy graphs. This call
            # runs on the active ComfyUI job after pose screening, never via HTTP.
            from comfy_extras.nodes_textgen import TextGenerateV2

            panel = hand_review.hand_panel(image, gate["keypoints"])
            result = TextGenerateV2.execute(
                clip=hand_clip, prompt=hand_review.PROMPT, max_length=512,
                images={"image1": torch.from_numpy(image_spec.to_pixels(panel))},
                sampling_mode={"sampling_mode": "off"}, thinking=False, use_default_template=True,
            )
            review = hand_review.assess(result.args[0], panel)
            gate["hand_review"] = review
            gate["issues"].extend(review["issues"])
            gate["passed"] = review["passed"]
        text = json.dumps(gate, ensure_ascii=False, indent=2)
        if not gate["passed"]:
            view = character_rig.rig_preview(image, points)
            preview_tensor = torch.from_numpy(image_spec.to_pixels(view))
            # In encapsulated Pro workflows (pro_mode=True), pass the skeleton preview
            # instead of ExecutionBlocker so GameAssetOutputViewer still renders the generated
            # character, exact failure reasons, and prompt instead of staying blank.
            second_out = preview_tensor if pro_mode else ExecutionBlocker(None)
            return io.NodeOutput(preview_tensor, second_out,
                                 text, "未归档 · " + ", ".join(gate["issues"]),
                                 ui={"status": ["blocked"]})
        item, slices = character_rig.export_2d_rig_bundle(
            Path(folder_paths.get_output_directory()) / CATEGORY, spec, image, points,
            input_root=Path(folder_paths.get_input_directory()), detector=pose_detector.MODEL,
            hand_review=review, front_joint_caps=pro_mode,
        )
        relative = f"{CATEGORY}/{spec.run_id}/{item['export_dir']}"
        return io.NodeOutput(torch.from_numpy(image_spec.to_pixels(slices.rig_preview)),
                             torch.from_numpy(image_spec.to_pixels(character_rig.sheet_preview(slices))), text,
                             relative, ui={"asset": [relative], "output_dir": [relative], "status": ["completed"]})


class GameCharacterViewAligner(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GameCharacterViewAligner · 三视图等高对齐",
            category=CATEGORY, inputs=[io.Image.Input("views")],
            outputs=[io.Image.Output("sheet"), io.String.Output("alignment_report")],
        )

    @classmethod
    def execute(cls, views):
        image = image_spec.from_pixels(_array(views))
        sheet, report = turnaround.align_three_views(image)
        return io.NodeOutput(torch.from_numpy(image_spec.to_pixels(sheet)),
                             json.dumps(report, ensure_ascii=False, indent=2))


class GameSceneCsvLoader(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GameSceneCsvLoader · 横版场景导表",
            category=CATEGORY, inputs=[
                io.String.Input("csv_path", default=scene_layers.DEFAULT_CSV),
                io.String.Input("scene_id", default=scene_layers.DEFAULT_ID,
                                tooltip="留空默认读取表格首行，填写 ID 则精确选中对应关卡。"),
                io.String.Input("csv_text", default="", multiline=True, optional=True,
                                tooltip="可粘贴或直接拖入场景 CSV，留空则读取文件或下方手填描述。"),
                io.String.Input("single_name", default="", optional=True),
                io.String.Input("far_bg_desc", default="", multiline=True, optional=True,
                                tooltip="手填模式：远景天空与地标描述（四项同时填写生效）。"),
                io.String.Input("midground_desc", default="", multiline=True, optional=True,
                                tooltip="手填模式：中景建筑立面与装饰描述。"),
                io.String.Input("ground_desc", default="", multiline=True, optional=True,
                                tooltip="手填模式：可行走横向地面材质描述。"),
                io.String.Input("fg_props_desc", default="", optional=True,
                                tooltip="手填模式：用 | 分隔三件独立前景摆件描述。"),
                io.String.Input("lighting_mood", default="", optional=True,
                                tooltip="手填模式：整体光影与氛围描述。"),
                io.Int.Input("base_seed", default=38120, min=0, max=2**53-8, optional=True),
                io.String.Input("style_bundle", optional=True, force_input=True,
                                tooltip="可选连接 GameStyleConfig，统一覆盖画风与 LoRA 触发词。"),
            ],
            outputs=[
                io.String.Output("scene_spec"),
                *(io.String.Output(k) for k in scene_layers.CHANNELS),
                io.String.Output("negative"),
                *(io.Int.Output("seed_"+k) for k in scene_layers.CHANNELS),
            ],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        return float("nan")

    @classmethod
    def execute(cls, csv_path, scene_id, csv_text="", single_name="", far_bg_desc="",
                midground_desc="", ground_desc="", fg_props_desc="", lighting_mood="",
                base_seed=38120, style_bundle=None):
        spec = scene_layers.load_scene(
            scene_id, csv_path, csv_text=csv_text, style_bundle=style_bundle,
            single_name=single_name, far_bg_desc=far_bg_desc, midground_desc=midground_desc,
            ground_desc=ground_desc, fg_props_desc=fg_props_desc,
            lighting_mood=lighting_mood, seed=base_seed,
        )
        return io.NodeOutput(
            json.dumps(spec, ensure_ascii=False),
            *(spec["prompts"][k] for k in scene_layers.CHANNELS),
            spec["prompts"]["negative"],
            *(spec["seed"]+i for i in range(len(scene_layers.CHANNELS))),
        )


class GameSceneLayerPacker(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GameSceneLayerPacker · 横版分层与试走",
            category=CATEGORY, is_output_node=True,
            inputs=[
                io.Image.Input("bg_far"), io.Image.Input("midground"),
                io.Image.Input("walkable_ground"),
                io.Image.Input("fg_props", tooltip="独立透明摆件批次，顺序为灯柱、系缆桩、木桶。"),
                io.String.Input("scene_spec", force_input=True),
                io.String.Input("output_dir", default="GameAsset-Flow/side_stages"),
                io.String.Input("character_rig_dir", default="", optional=True,
                                tooltip="相对 ComfyUI 输出目录的骨骼包路径，留空仅打包静态场景。"),
                io.Custom("CLIP").Input("review_clip", optional=True),
                io.Float.Input("atmosphere", default=1., min=0., max=1., step=.05, optional=True),
                io.Boolean.Input("packed_layers", default=False, optional=True,
                                 tooltip="复用已打包的四张 RGBA 原层，跳过调色和重新定位。"),
            ],
            outputs=[io.Image.Output("composite"), io.Image.Output("exploded"),
                     io.String.Output("report")],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        return float("nan")

    @classmethod
    def execute(cls, bg_far, midground, walkable_ground, fg_props, scene_spec, output_dir,
                character_rig_dir="", review_clip=None, atmosphere=1., packed_layers=False):
        def review(composite):
            from comfy_extras.nodes_textgen import TextGenerateV2

            return TextGenerateV2.execute(
                clip=review_clip, prompt=scene_layers.REVIEW_PROMPT, max_length=512,
                images={"image1": torch.from_numpy(image_spec.to_pixels(composite.convert("RGB")))},
                sampling_mode={"sampling_mode": "off"}, thinking=False, use_default_template=True,
            ).args[0]

        plates = [image_spec.from_pixels(_array(t)) for t in (bg_far, midground, walkable_ground)]
        props = [image_spec.from_pixels(frame[None]) for frame in _array(fg_props)]
        composite, exploded, report = scene_layers.export_stage(
            Path(folder_paths.get_output_directory()), output_dir, json.loads(scene_spec),
            *plates, props, character_rig_dir=character_rig_dir, atmosphere=atmosphere,
            reviewer=review if review_clip is not None else None, packed_layers=packed_layers,
        )
        return io.NodeOutput(
            torch.from_numpy(image_spec.to_pixels(composite.convert("RGB"))),
            torch.from_numpy(image_spec.to_pixels(exploded.convert("RGB"))),
            json.dumps(report, ensure_ascii=False, indent=2),
            ui={"asset": [report["directory"]], "output_dir": [report["directory"]],
                "status": [report["status"]]},
        )


class GameStyleConfig(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        loras = _lora_options()
        return io.Schema(
            node_id=cls.__name__, display_name="GameStyleConfig · 通用风格与 LoRA 面板",
            category=CATEGORY,
            inputs=[
                io.Combo.Input("style_profile", options=list(style_guard.load_profiles()),
                               default="generic_universal@v1",
                               tooltip="内置风格预设；选择 generic_universal@v1 可配任意自训 LoRA 或自由画风。"),
                io.String.Input("custom_style_prompt", default="", multiline=True, optional=True,
                                tooltip="留空沿用上方预设；填写任意英文/中文画风描述即覆盖预设。"),
                io.String.Input("custom_negative", default="", multiline=True, optional=True,
                                tooltip="可选附加负向排除词。"),
                io.Boolean.Input("enable_lora", default=True,
                                 tooltip="一键总开关：关闭后所有 LoRA 槽位零开销直通，便于对比原底座。"),
                io.Combo.Input("lora_1", options=loras, default=style_config.NONE_LORA,
                               tooltip="槽位 1：自动读取 ComfyUI/models/loras/，支持 Krea 2 LoRA。"),
                io.Float.Input("lora_1_strength", default=0.80, min=-2.0, max=2.0, step=0.05),
                io.String.Input("lora_1_trigger", default="", optional=True,
                                tooltip="槽位 1 触发词（逗号分隔，自动注入提示词前段）。"),
                io.Combo.Input("lora_2", options=loras, default=style_config.NONE_LORA,
                               tooltip="槽位 2：可叠第二个 LoRA（如材质/光影辅助），不需要选 none。"),
                io.Float.Input("lora_2_strength", default=0.60, min=-2.0, max=2.0, step=0.05),
                io.String.Input("lora_2_trigger", default="", optional=True),
                io.Boolean.Input("enable_llm_expand", default=True, optional=True,
                                 tooltip="复用本地 Qwen3-VL 将中文简短描述按所选画风扩写为高质量英文提示词；关闭则用快速模板。"),
                io.Boolean.Input("enable_vlm_qc", default=False, optional=True,
                                 tooltip="开启后用本地 Qwen3-VL-4B 对成品进行 5 维视觉审片（约 +1.3s/件），不通过标为待返修。"),
                io.Int.Input("vlm_threshold", default=85, min=50, max=100, optional=True,
                             tooltip="本地 Qwen3-VL 视觉审片过关分数阈值（默认 85）。"),
            ],
            outputs=[
                io.String.Output("style_bundle"),
                io.String.Output("style_summary"),
            ],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        return float("nan")

    @classmethod
    def execute(cls, style_profile, custom_style_prompt="", custom_negative="", enable_lora=True,
                lora_1=style_config.NONE_LORA, lora_1_strength=0.80, lora_1_trigger="",
                lora_2=style_config.NONE_LORA, lora_2_strength=0.60, lora_2_trigger="",
                enable_llm_expand=True, enable_vlm_qc=False, vlm_threshold=85):
        profiles = style_guard.load_profiles()
        preset_loras = profiles.get(style_profile, {}).get("lora_stack", [])
        manual_loras = [
            {"file": lora_1, "strength_model": lora_1_strength, "strength_clip": 0.0,
             "trigger_words": lora_1_trigger},
            {"file": lora_2, "strength_model": lora_2_strength, "strength_clip": 0.0,
             "trigger_words": lora_2_trigger},
        ]
        bundle = style_config.build_style_bundle(
            style_profile, custom_style_prompt=custom_style_prompt,
            custom_negative=custom_negative, enable_lora=enable_lora,
            preset_loras=preset_loras, manual_loras=manual_loras,
            enable_llm_expand=enable_llm_expand,
            enable_vlm_qc=enable_vlm_qc,
            vlm_threshold=float(vlm_threshold),
        )
        mode = "自定义画风" if bundle["custom_style_prompt"] else style_profile
        if bundle["loras"]:
            lora_text = " + ".join(f"{x['file']}({x['strength_model']:.2f})" for x in bundle["loras"])
        else:
            lora_text = "LoRA 直通 (OFF)"
        expand_tag = "Qwen 扩写: 开" if enable_llm_expand else "模板直出"
        matched_skill = lora_skills.match_lora_skill(bundle.get("loras"))
        has_qc_skill = isinstance((matched_skill or {}).get("qc_skill"), dict)
        qc_tag = (
            f"  |  双图画风审片: >={int(vlm_threshold)}"
            if (enable_vlm_qc and has_qc_skill)
            else (f"  |  视觉审片: >={int(vlm_threshold)}" if enable_vlm_qc else "")
        )
        skill_tag = f"  |  Skill: {bundle['lora_skill_name']}" if bundle.get("lora_skill_name") else ""
        summary = f"{mode}  |  {lora_text}{skill_tag}  |  {expand_tag}{qc_tag}"
        return io.NodeOutput(json.dumps(bundle, ensure_ascii=False), summary)


class GameLoraStackApply(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GameLoraStackApply · Krea 2 多 LoRA 路由",
            category=CATEGORY,
            inputs=[
                io.Custom("MODEL").Input("model"),
                io.String.Input("style_bundle", force_input=True),
                io.Custom("CLIP").Input("clip", optional=True),
            ],
            outputs=[
                io.Custom("MODEL").Output("model"),
                io.Custom("CLIP").Output("clip"),
                io.String.Output("applied_loras_json"),
            ],
        )

    @classmethod
    def execute(cls, model, style_bundle, clip=None):
        bundle = style_config.parse_style_bundle(style_bundle)
        if not bundle or not bundle["enable_lora"] or not bundle["loras"]:
            return io.NodeOutput(model, clip, "[]")
        import comfy.sd
        import comfy.utils

        patched_model, patched_clip = model, clip
        applied = []
        for entry in bundle["loras"]:
            rel = entry["file"]
            full = folder_paths.get_full_path("loras", rel)
            if not full:
                raise FileNotFoundError(f"LoRA file not found in models/loras/: {rel}")
            path = Path(full).resolve()
            stat = path.stat()
            cache_key = (str(path), stat.st_mtime_ns, stat.st_size)
            lora_weights = _LORA_CACHE.get(cache_key)
            if lora_weights is None:
                lora_weights = comfy.utils.load_torch_file(str(path), safe_load=True)
                _LORA_CACHE.clear()
                _LORA_CACHE[cache_key] = lora_weights
            # Krea 2 uses Qwen3-VL as text encoder: default to diffusion-only patching when strength_clip == 0.
            clip_target = patched_clip if (patched_clip is not None and entry["strength_clip"] != 0.0) else None
            patched_model, new_clip = comfy.sd.load_lora_for_models(
                patched_model, clip_target, lora_weights, entry["strength_model"], entry["strength_clip"]
            )
            if clip_target is not None:
                patched_clip = new_clip
            applied.append({"file": rel, "strength_model": entry["strength_model"],
                            "strength_clip": entry["strength_clip"]})
        return io.NodeOutput(patched_model, patched_clip, json.dumps(applied, ensure_ascii=False))


class GameAssetOutputViewer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GameAssetOutputViewer · 成品输出与目录",
            category=CATEGORY, is_output_node=True,
            inputs=[
                io.Image.Input("image", tooltip="成品主预览图"),
                io.String.Input("output_dir", default="", optional=True,
                                tooltip="上游导出的成品目录或报告 JSON（供一键打开目录按钮使用）。"),
                io.String.Input("summary", default="", optional=True,
                                tooltip="可选质检或导出摘要文本。"),
                io.Image.Input("secondary_image", optional=True,
                               tooltip="可选第二张成品图（如 12 部件图板或场景 4 层爆炸图）。"),
            ],
            outputs=[
                io.String.Output("resolved_dir"),
                io.String.Output("summary_out"),
            ],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        return float("nan")

    @classmethod
    def execute(cls, image, output_dir="", summary="", secondary_image=None):
        previews = [_save_preview(image, "ga_main")]
        if secondary_image is not None:
            previews.append(_save_preview(secondary_image, "ga_sub"))
        raw_dir = _extract_output_dir(output_dir) or _extract_output_dir(summary)
        out_root = Path(folder_paths.get_output_directory())
        resolved = style_config.resolve_safe_output_dir(out_root, raw_dir, namespace=CATEGORY)
        if raw_dir and not resolved.exists():
            # Manifest exporter emits paths relative to GameAsset-Flow/<run_id>/ (e.g. props/common/ITEM_v01.png).
            norm = raw_dir.replace("\\", "/").lstrip("/")
            ns_root = (out_root / CATEGORY).resolve()
            matches = [
                p for p in ns_root.glob(f"*/{norm}")
                if p.resolve().is_relative_to(ns_root)
            ]
            if matches:
                newest = max(matches, key=lambda p: p.stat().st_mtime)
                resolved = newest.parent.resolve() if newest.is_file() else newest.resolve()
        rel = resolved.relative_to(out_root.resolve()).as_posix()
        text = summary.strip() if summary and summary.strip() else f"成品目录：{rel}"
        item_status = ""
        if text.startswith("{"):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    item_status = str(parsed.get("status") or "")
            except ValueError:
                item_status = ""
        return io.NodeOutput(
            rel, text,
            ui={"images": previews, "output_dir": [rel], "summary": [text], "status": [item_status]},
        )