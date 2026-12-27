"""All-in-One 2D Flexible Mesh Character Rigging Pro ComfyUI V3 node:
Unifies 2D Character Generation (Qwen3-VL + Krea 2 + LoRA Skill), YOLO11-Pose & VLM QC
auto-retry, 6 Whole-Limb Segmentation (never slicing elbows/knees/ankles), automatic 2D
Triangular Mesh & Smooth Bone Weights (2D LBS), live Idle/Walk flexible animation, and
dual Spine 4.2 + DragonBones 5.5 weighted-mesh + PSD export into ONE Glacier Platinum node.
"""

from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlencode

import numpy as np
import torch
from PIL import Image
import folder_paths
from comfy_api.latest import io

from .core import (
    character_rig,
    hand_review,
    image_spec,
    lora_skills,
    mesh_skinning,
    pose_detector,
    pose_template,
    prompt_expander,
    prop_batch,
    single_mesh_skinning,
    style_config,
    style_guard,
    turnaround,
    vlm_qc,
)
from . import semantic_segmenter
from .prop_studio import (
    CATEGORY,
    DEFAULT_UNET,
    _apply_lora_stack,
    _default_lora,
    _get_cached_models,
    _lora_options,
)

EVENT_CHAR_PROGRESS = "gameasset.character_studio.progress"
STUDIO_MODES = ("single_mesh",)

ISSUE_CN = {
    "missing_alpha": "缺少有效透明前景",
    "pose_not_detected": "未检测到人物骨骼姿态",
    "border_clipped": "人物头顶或脚底贴边裁切",
    "low_confidence": "部分关键点遮挡置信度低",
    "arms_not_separated": "双臂贴身未展开",
    "legs_not_separated": "双腿并拢或被长裙遮挡",
    "wrong_facing": "朝向未对准右向三分之四",
    "hands_failed": "手部结构未通过审片",
    "ambiguous_or_clipped_silhouette": "三视图人物粘连或裁切",
    "large_scale_or_baseline_difference": "三视图身高或脚底差距过大",
    "insufficient_margin": "三视图上下留白不足",
}


def _emit(node_id: str | None, payload: dict) -> None:
    try:
        from server import PromptServer

        server = getattr(PromptServer, "instance", None)
        if server is None:
            return
        data = dict(payload)
        if node_id is not None:
            data["node_id"] = str(node_id)
        server.send_sync(EVENT_CHAR_PROGRESS, data, server.client_id)
    except Exception:
        pass


def _explain_issues(issues: list[str] | None) -> str:
    if not issues:
        return "未通过质检"
    mapped = []
    for raw in issues[:3]:
        s = str(raw)
        hit = next((v for k, v in ISSUE_CN.items() if k in s), s)
        if hit not in mapped:
            mapped.append(hit)
    return " · ".join(mapped)


def _output_view_url(out_root: Path, file_path: Path) -> str:
    rel = file_path.resolve().relative_to(out_root.resolve())
    return "/view?" + urlencode({
        "filename": rel.name,
        "subfolder": rel.parent.as_posix(),
        "type": "output",
        "t": str(int(time.time() * 1000)),
    })


def _resolve_reference_image(ref_image: str, out_root: Path) -> Path:
    raw = str(ref_image or "").strip().replace("\\", "/")
    if not raw:
        raise ValueError("三视图模式请先拖入或选择一张角色参考图，或切换到「全套一键出」模式。")
    in_root = Path(folder_paths.get_input_directory()).resolve()
    cand_in = (in_root / raw.lstrip("/")).resolve()
    if cand_in.is_relative_to(in_root) and cand_in.is_file():
        return cand_in
    cand_out = (out_root.resolve() / raw.lstrip("/")).resolve()
    if cand_out.is_relative_to(out_root.resolve()) and cand_out.is_file():
        return cand_out
    raise FileNotFoundError(f"未找到参考图文件：{raw}")


def _expand_character_prompt(
    clip: object,
    spec: character_rig.CharacterSpec,
    bundle: dict,
    profiles: dict,
    matched_skill: dict | None,
    *,
    stylized_chibi: bool = False,
) -> tuple[str, list[str]]:
    if not bundle.get("enable_llm_expand", True):
        return spec.apose_prompt, []
    from comfy_extras.nodes_textgen import TextGenerateV2

    prof = profiles.get(spec.style_profile, {})
    outfit = spec.outfit_variants[0] if spec.outfit_variants else ""
    req = prompt_expander.build_character_expansion_request(
        spec.description,
        name=spec.name,
        outfit=outfit,
        rig_view=spec.rig_view,
        style_profile=spec.style_profile,
        style_prompt=prof.get("style_prompt", ""),
        custom_style_prompt=bundle.get("custom_style_prompt", ""),
        llm_style_guide=prof.get("llm_style_guide"),
        lora_active=bool(bundle.get("enable_lora") and bundle.get("loras")),
        lora_skill=matched_skill,
    )
    try:
        gen_text = TextGenerateV2.execute(
            clip=clip,
            prompt=req,
            max_length=240,
            sampling_mode={"sampling_mode": "off"},
            thinking=False,
            use_default_template=True,
        ).args[0]
        triggers = tuple(bundle.get("trigger_words") or spec.trigger_words)
        return prompt_expander.assemble_character_rig_prompt(
            gen_text,
            rig_view=spec.rig_view,
            trigger_words=triggers,
            fallback_prompt=spec.apose_prompt,
            conflict_terms=prof.get("conflict_terms"),
            lora_skill=matched_skill,
            stylized_chibi=stylized_chibi,
        )
    except Exception as exc:
        return spec.apose_prompt, [f"角色扩写降级为标准模板：{exc}"]


def _render_character_rgba(
    unet: object,
    clip: object,
    vae: object,
    birefnet: object,
    prompt: str,
    seed: int,
    *,
    width: int = 1024,
    height: int = 1024,
    pose_template_rgb: Image.Image | None = None,
    pose_denoise: float = 0.70,
) -> Image.Image:
    from nodes import CLIPTextEncode, ConditioningZeroOut, EmptyLatentImage, KSampler, VAEDecode, VAEEncode

    positive = CLIPTextEncode().encode(clip, prompt)[0]
    negative = ConditioningZeroOut().zero_out(positive)[0]
    use_guide = pose_template_rgb is not None and 0.40 <= float(pose_denoise) < 0.99
    if use_guide:
        tpl_arr = np.asarray(pose_template_rgb.convert("RGB"), dtype=np.float32) / 255.0
        tpl_tensor = torch.from_numpy(tpl_arr)[None, ...]
        latent = VAEEncode().encode(vae, tpl_tensor)[0]
        denoise = float(pose_denoise)
    else:
        latent = EmptyLatentImage().generate(int(width), int(height), 1)[0]
        denoise = 1.0
    sampled = KSampler().sample(
        unet, int(seed), 8, 1.0, "euler", "simple", positive, negative, latent, denoise=denoise
    )[0]
    decoded = VAEDecode().decode(vae, sampled)[0]
    mask = birefnet.encode_image(decoded)
    return image_spec.from_pixels(
        decoded.detach().cpu().numpy(),
        mask.detach().cpu().numpy(),
        "foreground",
    ).convert("RGBA")


def _caption_reference_for_turnaround(
    clip: object,
    ref_rgb: Image.Image,
    extra_notes: str,
    bundle: dict,
    profiles: dict,
    matched_skill: dict | None,
    *,
    stylized_chibi: bool = False,
) -> tuple[str, list[str]]:
    from comfy_extras.nodes_textgen import TextGenerateV2

    style_profile = bundle.get("style_profile") or "generic_universal@v1"
    prof = profiles.get(style_profile, {})
    lora_active = bool(bundle.get("enable_lora") and bundle.get("loras"))
    triggers = tuple(bundle.get("trigger_words") or ())

    ref_tensor = torch.from_numpy(image_spec.to_pixels(ref_rgb.resize((512, 512), Image.Resampling.LANCZOS)))
    caption_req = prompt_expander.build_turnaround_caption_request(extra_notes, lora_active=lora_active)
    try:
        raw_caption = TextGenerateV2.execute(
            clip=clip,
            prompt=caption_req,
            max_length=200,
            images={"image1": ref_tensor},
            sampling_mode={"sampling_mode": "off"},
            thinking=False,
            use_default_template=True,
        ).args[0]
    except Exception as exc:
        raw_caption = extra_notes or "stylized game character in fitted armor tunic, waist belt, trousers and sturdy boots"
        prompt, warns = prompt_expander.assemble_turnaround_prompt(
            raw_caption,
            style_profile=style_profile,
            style_prompt=prof.get("style_prompt", ""),
            custom_style_prompt=bundle.get("custom_style_prompt", ""),
            trigger_words=triggers,
            lora_active=lora_active,
            lora_skill=matched_skill,
            stylized_chibi=stylized_chibi,
        )
        return prompt, [*warns, f"参考图识图降级：{exc}"]

    return prompt_expander.assemble_turnaround_prompt(
        raw_caption,
        style_profile=style_profile,
        style_prompt=prof.get("style_prompt", ""),
        custom_style_prompt=bundle.get("custom_style_prompt", ""),
        trigger_words=triggers,
        lora_active=lora_active,
        lora_skill=matched_skill,
        stylized_chibi=stylized_chibi,
    )


def _render_turnaround_sheet(
    unet: object,
    clip: object,
    vae: object,
    birefnet: object,
    ref_rgb: Image.Image,
    turnaround_prompt: str,
    seed: int,
) -> tuple[Image.Image, Image.Image, dict]:
    from nodes import (
        CLIPTextEncode,
        ConditioningCombine,
        ConditioningSetAreaStrength,
        ConditioningSetTimestepRange,
        ConditioningZeroOut,
        EmptyLatentImage,
        KSampler,
        VAEDecode,
        VAEEncode,
    )
    from comfy_extras.nodes_edit_model import ReferenceLatent
    from comfy_extras.nodes_flux import FluxKontextMultiReferenceLatentMethod

    ref_tensor = torch.from_numpy(image_spec.to_pixels(ref_rgb))
    base_cond = CLIPTextEncode().encode(clip, turnaround_prompt)[0]
    ref_latent = VAEEncode().encode(vae, ref_tensor)[0]
    ref_cond = ReferenceLatent.execute(base_cond, ref_latent).args[0]
    ref_cond = FluxKontextMultiReferenceLatentMethod.execute(ref_cond, "index_timestep_zero").args[0]
    ref_cond = ConditioningSetTimestepRange().set_range(ref_cond, 0.0, 0.32)[0]
    ref_cond = ConditioningSetAreaStrength().append(ref_cond, 1.0)[0]
    positive = ConditioningCombine().combine(base_cond, ref_cond)[0]
    negative = ConditioningZeroOut().zero_out(base_cond)[0]
    latent = EmptyLatentImage().generate(1536, 960, 1)[0]
    sampled = KSampler().sample(
        unet, int(seed), 8, 1.0, "euler", "simple", positive, negative, latent, denoise=1.0
    )[0]
    decoded = VAEDecode().decode(vae, sampled)[0]
    fg_mask = birefnet.encode_image(decoded).detach().cpu().numpy()
    raw_rgb = image_spec.from_pixels(decoded.detach().cpu().numpy()).convert("RGB")

    # First try BiRefNet mask-assisted alignment (handles light/silver armor cleanly);
    # fall back to dark-silhouette alignment if needed.
    aligned, report = turnaround.align_three_views(
        raw_rgb, foreground_mask=fg_mask, max_scale_diff=1.14, max_sole_ratio=0.10
    )
    if not report.get("aligned"):
        aligned_fb, report_fb = turnaround.align_three_views(raw_rgb, max_scale_diff=1.12, max_sole_ratio=0.08)
        if report_fb.get("aligned"):
            aligned, report = aligned_fb, report_fb
    return raw_rgb, aligned, report


def _run_character_vlm_qc(
    clip: object,
    image_rgb: Image.Image,
    brief: str,
    vlm_threshold: float,
    matched_skill: dict | None,
) -> tuple[dict, bool]:
    from comfy_extras.nodes_textgen import TextGenerateV2

    qc_skill = (
        matched_skill.get("qc_skill")
        if isinstance(matched_skill, dict) and isinstance(matched_skill.get("qc_skill"), dict)
        else None
    )
    resized = image_rgb.convert("RGB")
    if max(resized.size) > 768:
        resized.thumbnail((768, 768), Image.Resampling.LANCZOS)
    rgb_tensor = torch.from_numpy(image_spec.to_pixels(resized))
    q = vlm_qc.review_prompt(brief, "character", qc_skill=qc_skill, has_reference=False)
    try:
        raw_text = TextGenerateV2.execute(
            clip=clip,
            prompt=q,
            max_length=512,
            images={"image1": rgb_tensor},
            sampling_mode={"sampling_mode": "off"},
            thinking=False,
            use_default_template=True,
        ).args[0]
        review = vlm_qc.parse_review(raw_text)
    except Exception as exc:
        review = {
            "enabled": True,
            "passed": False,
            "score": None,
            "dimensions": {},
            "hard_failures": ["vlm_error"],
            "issues": [f"角色视觉审片异常：{exc}"],
        }
    if qc_skill:
        min_style = float(qc_skill.get("min_style_score", vlm_threshold))
        review["qc_skill"] = str(matched_skill.get("id") or "")
        review["style_name"] = str(qc_skill.get("style_name") or matched_skill.get("name") or "")
        review["min_style_score"] = min_style
    return review, vlm_qc.passes(review, threshold=vlm_threshold)


class GameAssetCharacterStudio(io.ComfyNode):
    """All-in-One Character Studio Pro: 2D 12-Part Rigging (PSD + Spine 4.2) + 3-View Turnaround."""

    @classmethod
    def define_schema(cls):
        loras = _lora_options()
        default_lora = _default_lora()
        hidden_kwargs = {"hidden": [io.Hidden.unique_id]} if hasattr(io, "Hidden") else {}
        return io.Schema(
            node_id=cls.__name__,
            display_name="角色 2D 柔性绑定 Pro · GameAssetCharacterStudio",
            category=CATEGORY,
            description="一站式 2D 角色 0-Cut 柔性蒙皮绑定工坊：集成角色生成、Qwen3-VL 语义定位、SAM 2.1 六部件拆解、连续单网格谐波权重 2D DQS 蒙皮、实时待机/走路预览与 Spine 4.2 / 龙骨 5.5 / PSD 直出。",
            is_output_node=True,
            **hidden_kwargs,
            inputs=[
                io.Combo.Input("studio_mode", options=list(STUDIO_MODES), default="single_mesh"),
                io.String.Input("csv_path", default="examples/demo_normal_characters.csv"),
                io.String.Input("csv_text", default="", multiline=True),
                io.String.Input("asset_id", default=""),
                io.String.Input("single_name", default=""),
                io.String.Input("single_description", default="", multiline=True),
                io.String.Input("single_outfit", default=""),
                io.Combo.Input("rig_view", options=list(character_rig.VIEWS), default=character_rig.THREE_QUARTER),
                io.Boolean.Input("stylized_chibi", default=False),
                io.String.Input("ref_image", default=""),
                io.Combo.Input("style_profile", options=list(style_guard.load_profiles()), default="casual_cartoon@v1"),
                io.Boolean.Input("enable_lora", default=False),
                io.Combo.Input("lora_1", options=loras, default=default_lora),
                io.Float.Input("lora_1_strength", default=0.85, min=-2.0, max=2.0, step=0.05),
                io.String.Input("lora_1_trigger", default=""),
                io.Combo.Input("lora_2", options=loras, default=style_config.NONE_LORA),
                io.Float.Input("lora_2_strength", default=0.60, min=-2.0, max=2.0, step=0.05),
                io.String.Input("lora_2_trigger", default=""),
                io.String.Input("custom_style_prompt", default="", multiline=True),
                io.String.Input("run_id", default="char_studio_demo"),
                io.Int.Input("base_seed", default=42, min=0, max=2**53 - 1),
                io.Boolean.Input("enable_llm_expand", default=True),
                io.Boolean.Input("enable_hand_review", default=False),
                io.Boolean.Input("enable_vlm_qc", default=True),
                io.Int.Input("vlm_threshold", default=82, min=50, max=100),
                io.Int.Input("auto_retry_limit", default=3, min=0, max=4),
                io.Boolean.Input("enable_pose_guide", default=True),
                io.Float.Input("pose_guide_denoise", default=0.70, min=0.50, max=0.95, step=0.02),
            ],
            outputs=[
                io.Image.Output("main_image"),
                io.Image.Output("sheet_image"),
                io.String.Output("output_dir"),
                io.String.Output("report_json"),
            ],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        return float("nan")

    @classmethod
    def execute(
        cls,
        studio_mode="single_mesh",
        csv_path="examples/demo_normal_characters.csv",
        csv_text="",
        asset_id="",
        single_name="",
        single_description="",
        single_outfit="",
        rig_view=character_rig.THREE_QUARTER,
        stylized_chibi=False,
        ref_image="",
        style_profile="casual_cartoon@v1",
        enable_lora=False,
        lora_1=style_config.NONE_LORA,
        lora_1_strength=0.85,
        lora_1_trigger="",
        lora_2=style_config.NONE_LORA,
        lora_2_strength=0.60,
        lora_2_trigger="",
        custom_style_prompt="",
        run_id="char_studio_demo",
        base_seed=42,
        enable_llm_expand=True,
        enable_hand_review=False,
        enable_vlm_qc=True,
        vlm_threshold=82,
        auto_retry_limit=3,
        enable_pose_guide=True,
        pose_guide_denoise=0.70,
    ):
        import comfy.model_management

        node_id = getattr(cls.hidden, "unique_id", None) if hasattr(cls, "hidden") else None
        run_t0 = time.monotonic()

        # Single streamlined pipeline: always run 0-cut full-flexible normal-proportion 3/4 rigging
        studio_mode = "single_mesh"
        rig_view = character_rig.THREE_QUARTER
        stylized_chibi = False

        profiles = style_guard.load_profiles()
        preset_loras = profiles.get(style_profile, {}).get("lora_stack", [])
        manual_loras = [
            {"file": lora_1, "strength_model": lora_1_strength, "strength_clip": 0.0, "trigger_words": lora_1_trigger},
            {"file": lora_2, "strength_model": lora_2_strength, "strength_clip": 0.0, "trigger_words": lora_2_trigger},
        ]
        bundle = style_config.build_style_bundle(
            style_profile,
            custom_style_prompt=custom_style_prompt,
            enable_lora=enable_lora,
            preset_loras=preset_loras,
            manual_loras=manual_loras,
            enable_llm_expand=enable_llm_expand,
            enable_vlm_qc=enable_vlm_qc,
            vlm_threshold=float(vlm_threshold),
        )
        matched_skill = lora_skills.match_lora_skill(bundle.get("loras"))
        skill_name = str((matched_skill or {}).get("name") or "")

        out_base = Path(folder_paths.get_output_directory())
        ns_root = out_base / CATEGORY
        max_extra = max(0, min(4, int(auto_retry_limit)))

        def _blank_cards(label: str = "") -> list[dict]:
            suffix = f" · {label}" if label else ""
            return [
                {"slot": 0, "title": f"01 主立绘{suffix or ' · 透明底'}", "status": "pending", "url": "", "badge": "待生成", "meta": "896×1344 RGBA"},
                {"slot": 1, "title": "02 实时柔性动画 · 待机 / 走路", "status": "pending", "url": "", "badge": "0 切割 2D DQS", "meta": "16帧丝滑走路 / 待机"},
                {"slot": 2, "title": "03 0 切割谐波权重与网格", "status": "pending", "url": "", "badge": "轮廓内谐波扩散", "meta": "0切缝 · 保体积双四元数"},
                {"slot": 3, "title": "04 单体全柔性总览与工程包", "status": "pending", "url": "", "badge": "PSD · Spine 4.2 · 龙骨 5.5", "meta": "深度排序单体 Mesh"},
            ]

        # Support empty asset_id (full CSV batch), single asset_id, or comma-separated IDs.
        raw_ids = [tok.strip() for tok in str(asset_id or "").replace("，", ",").split(",") if tok.strip()]
        query_id = raw_ids[0] if len(raw_ids) == 1 else ""
        specs = character_rig.load_characters(
            csv_path,
            csv_text=csv_text,
            start_row=1,
            limit=0,
            asset_id=query_id,
            run_id=run_id,
            base_seed=int(base_seed),
            use_art_notes=True,
            rig_view=rig_view,
            style_bundle=bundle,
            single_name=single_name,
            single_description=single_description,
            single_outfit=single_outfit,
            output_root=ns_root,
        )
        if len(raw_ids) > 1:
            wanted = {x.casefold() for x in raw_ids}
            specs = [s for s in specs if s.asset_id.casefold() in wanted]
        valid_specs = [s for s in specs if s.tier != "group"]
        if not valid_specs:
            raise ValueError("未找到可用的单人角色条目，请检查表格或单人描述。")

        total_chars = len(valid_specs)
        batch_roster = [
            {
                "idx": idx,
                "asset_id": s.asset_id,
                "name": s.name,
                "status": "pending",
                "export_dir": "",
                "rig_2d": None,
                "cards": _blank_cards(s.name),
            }
            for idx, s in enumerate(valid_specs)
        ]
        cards = _blank_cards(valid_specs[0].name)

        _emit(node_id, {
            "event": "run_start",
            "studio_mode": studio_mode,
            "run_id": run_id,
            "skill_name": skill_name,
            "rig_view": rig_view,
            "auto_retry_limit": max_extra,
            "total_chars": total_chars,
            "active_idx": 0,
            "batch_items": batch_roster,
            "cards": cards,
        })

        batch_tag = f"批量 {total_chars} 位角色 · " if total_chars > 1 else ""
        _emit(node_id, {
            "event": "stage",
            "stage_idx": 1,
            "detail": f"{batch_tag}加载模型与设定 · 0 切割单体全柔性蒙皮 (Harmonic + 2D DQS)" + (f" · 命中 Skill「{skill_name}」" if skill_name else ""),
            "progress": 0.04,
        })

        clip, unet, vae, birefnet = _get_cached_models()
        patched_unet, patched_clip, applied_loras = _apply_lora_stack(unet, clip, bundle)

        pose_model_path = folder_paths.get_full_path("detection", pose_detector.MODEL)
        if not pose_model_path:
            raise ValueError(f"缺少骨骼检测模型：models/detection/{pose_detector.MODEL}")
        pose_path = Path(pose_model_path)

        gen_w, gen_h = 896, 1344
        base_denoise = float(np.clip(float(pose_guide_denoise), 0.50, 0.95))
        tpl_rgb, tpl_path = (
            pose_template.load_pose_template_rgb(
                rig_view,
                stylized_chibi=False,
                target_size=(gen_w, gen_h),
            )
            if bool(enable_pose_guide)
            else (None, None)
        )
        denoise_offsets = (0.0, 0.02, -0.02, 0.04, -0.04)

        main_images: list[Image.Image] = []
        last_sheet_img: Image.Image | None = None
        last_export_dir: Path | None = None
        effective_run_id = valid_specs[0].run_id
        passed_count = 0

        for idx, spec in enumerate(valid_specs):
            comfy.model_management.throw_exception_if_processing_interrupted()
            effective_run_id = spec.run_id
            base_p = idx / max(1, total_chars)
            span_p = 1.0 / max(1, total_chars)
            prefix = f"[{idx + 1}/{total_chars}] " if total_chars > 1 else ""

            cards = _blank_cards(spec.name)
            batch_roster[idx]["status"] = "running"
            batch_roster[idx]["cards"] = cards
            _emit(node_id, {
                "event": "batch_item_start",
                "active_idx": idx,
                "total_chars": total_chars,
                "batch_items": batch_roster,
                "cards": cards,
            })

            _emit(node_id, {
                "event": "stage",
                "stage_idx": 2,
                "detail": f"{prefix}角色「{spec.name}」· " + (f"按「{skill_name}」Skill 扩写英文提示词…" if skill_name else "本地 Qwen3-VL 扩写角色设定…"),
                "progress": base_p + span_p * 0.14,
            })
            rig_prompt, rig_prompt_warnings = _expand_character_prompt(
                patched_clip, spec, bundle, profiles, matched_skill,
                stylized_chibi=False,
            )
            spec = replace(spec, apose_prompt=rig_prompt)

            cur_seed = int(spec.seed)
            max_attempts = 1 + max_extra
            rig_passed = False
            best_img: Image.Image | None = None
            best_points: dict = {}
            best_gate: dict = {}
            best_hand: dict | None = None
            best_vlm: dict | None = None
            used_attempt = 1

            diag_dir = ns_root / effective_run_id / "_studio_preview"
            diag_dir.mkdir(parents=True, exist_ok=True)

            for attempt in range(1, max_attempts + 1):
                comfy.model_management.throw_exception_if_processing_interrupted()
                used_attempt = attempt
                cur_denoise = float(np.clip(base_denoise + denoise_offsets[min(attempt - 1, len(denoise_offsets) - 1)], 0.52, 0.92))
                guide_tag = f" · 3D素体控姿({cur_denoise:.2f})" if tpl_rgb is not None else ""
                _emit(node_id, {
                    "event": "stage",
                    "stage_idx": 3,
                    "detail": f"{prefix}角色「{spec.name}」· 第 {attempt}/{max_attempts} 轮绘制 ({gen_w}×{gen_h}{guide_tag}, seed={cur_seed})…",
                    "progress": base_p + span_p * (0.28 + (attempt - 1) * 0.05),
                })
                rgba = _render_character_rgba(
                    patched_unet, patched_clip, vae, birefnet, rig_prompt, cur_seed,
                    width=gen_w, height=gen_h,
                    pose_template_rgb=tpl_rgb,
                    pose_denoise=cur_denoise,
                )

                portrait_file = diag_dir / f"{spec.asset_id}_portrait_r{attempt}.png"
                rgba.save(portrait_file, format="PNG")
                cards[0] = {
                    "slot": 0,
                    "title": f"01 主立绘 · {spec.name}",
                    "status": "active",
                    "url": _output_view_url(out_base, portrait_file),
                    "badge": f"第 {attempt} 轮 · seed={cur_seed}{guide_tag}",
                    "meta": f"{gen_w}×{gen_h} 透明底",
                    "prompt": rig_prompt,
                }
                _emit(node_id, {"event": "card_update", "card": cards[0], "active_idx": idx})

                _emit(node_id, {
                    "event": "stage",
                    "stage_idx": 4,
                    "detail": f"{prefix}第 {attempt} 轮 · YOLO 17 点姿态检测 + 画风审片中…",
                    "progress": base_p + span_p * 0.50,
                })
                points = pose_detector.detect_pose(rgba, pose_path)
                gate = character_rig.validate_rig_view(
                    rgba, points, spec.rig_view, stylized_chibi=False
                )
                boot_align_meta: dict | None = None
                if (
                    spec.rig_view == character_rig.THREE_QUARTER
                    and not gate["passed"]
                    and "toe_not_right:right" in gate.get("issues", [])
                    and "legs_touch" not in gate.get("issues", [])
                    and (gate.get("pose_metrics", {}).get("left_toe_offset_px") or 0.0) >= 12.0
                ):
                    aligned_rgba, align_meta = pose_template.align_rear_boot_parallel_right(rgba, points)
                    if align_meta.get("applied"):
                        aligned_pts = pose_detector.detect_pose(aligned_rgba, pose_path)
                        aligned_gate = character_rig.validate_rig_view(
                            aligned_rgba, aligned_pts, spec.rig_view, stylized_chibi=False
                        )
                        if aligned_gate["passed"] or "toe_not_right:right" not in aligned_gate.get("issues", []):
                            rgba = aligned_rgba
                            points = aligned_pts
                            gate = aligned_gate
                            boot_align_meta = align_meta
                            rgba.save(portrait_file, format="PNG")
                            cards[0]["url"] = _output_view_url(out_base, portrait_file)
                            cards[0]["meta"] = f"{gen_w}×{gen_h} · 已自动对齐双靴朝右"
                            _emit(node_id, {"event": "card_update", "card": cards[0], "active_idx": idx})
                gate["style_profile"] = spec.style_profile
                gate["final_prompt"] = rig_prompt
                gate["pose_guide"] = {
                    "enabled": bool(tpl_rgb is not None),
                    "template": tpl_path.name if tpl_path is not None else "",
                    "denoise": round(cur_denoise, 3) if tpl_rgb is not None else 1.0,
                }
                if boot_align_meta is not None:
                    gate["boot_aligned"] = boot_align_meta

                skel_img = character_rig.rig_preview(rgba, points)
                skel_file = diag_dir / f"{spec.asset_id}_skeleton_r{attempt}.png"
                skel_img.save(skel_file, format="PNG")

                hand_res = None
                if gate["passed"] and spec.rig_view == character_rig.THREE_QUARTER and enable_hand_review:
                    from comfy_extras.nodes_textgen import TextGenerateV2

                    panel = hand_review.hand_panel(rgba, gate["keypoints"])
                    res = TextGenerateV2.execute(
                        clip=patched_clip,
                        prompt=hand_review.PROMPT,
                        max_length=512,
                        images={"image1": torch.from_numpy(image_spec.to_pixels(panel))},
                        sampling_mode={"sampling_mode": "off"},
                        thinking=False,
                        use_default_template=True,
                    )
                    hand_res = hand_review.assess(res.args[0], panel)
                    gate["hand_review"] = hand_res
                    gate["issues"].extend(hand_res["issues"])
                    gate["passed"] = bool(hand_res["passed"])

                vlm_res = None
                vlm_ok = True
                if gate["passed"] and enable_vlm_qc:
                    neutral = Image.new("RGBA", rgba.size, (225, 225, 225, 255))
                    neutral.alpha_composite(rgba)
                    vlm_res, vlm_ok = _run_character_vlm_qc(
                        patched_clip, neutral.convert("RGB"), f"{spec.name}. {rig_prompt}",
                        float(vlm_threshold), matched_skill,
                    )
                    if not vlm_ok:
                        gate["issues"].append(f"vlm_qc_failed ({vlm_res.get('score')})")
                        gate["passed"] = False

                best_img, best_points, best_gate, best_hand, best_vlm = rgba, points, gate, hand_res, vlm_res

                if gate["passed"]:
                    rig_passed = True
                    vlm_tag = f" · Qwen {vlm_res['score']}分" if (vlm_res and vlm_res.get("score") is not None) else ""
                    cards[0]["status"] = "completed"
                    cards[0]["badge"] = f"✓ 第 {attempt} 轮通过{vlm_tag}"
                    cards[1] = {
                        "slot": 1,
                        "title": "02 YOLO 骨骼诊断",
                        "status": "completed",
                        "url": _output_view_url(out_base, skel_file),
                        "badge": f"✓ 17 点姿态通过（第 {attempt} 轮）",
                        "meta": "正在计算网格权重与柔性动画…",
                        "report": gate,
                    }
                    _emit(node_id, {"event": "card_update", "card": cards[0], "active_idx": idx})
                    _emit(node_id, {"event": "card_update", "card": cards[1], "active_idx": idx})
                    break

                reason = _explain_issues(gate.get("issues"))
                cards[1] = {
                    "slot": 1,
                    "title": "02 YOLO 骨骼诊断",
                    "status": "retrying" if attempt < max_attempts else "review",
                    "url": _output_view_url(out_base, skel_file),
                    "badge": f"↻ 第 {attempt} 轮拦截：{reason}" if attempt < max_attempts else f"⚠ 拦截：{reason}",
                    "meta": f"seed={cur_seed}",
                    "report": gate,
                }
                _emit(node_id, {"event": "card_update", "card": cards[1], "active_idx": idx})
                if attempt < max_attempts:
                    next_seed = (cur_seed + 1) % (2**53)
                    _emit(node_id, {
                        "event": "retry",
                        "stage_idx": 4,
                        "attempt": attempt,
                        "next_attempt": attempt + 1,
                        "reason": reason,
                        "detail": f"{prefix}↻ 第 {attempt} 轮拦截（{reason}）→ 自动换种子 (seed={next_seed}) 第 {attempt + 1} 轮重绘中…",
                    })
                    cur_seed = next_seed

            assert best_img is not None
            main_images.append(best_img)

            if rig_passed:
                passed_count += 1
                spec = replace(spec, seed=cur_seed)
                _emit(node_id, {
                    "event": "stage",
                    "stage_idx": 5,
                    "detail": f"{prefix}角色「{spec.name}」· 0 切割单体谐波权重扩散 + 2D 双四元数蒙皮 + 16 帧走路/待机渲染…",
                    "progress": base_p + span_p * 0.78,
                })
                item, sbundle = single_mesh_skinning.export_single_mesh_rig_bundle(
                    ns_root,
                    spec,
                    best_img,
                    best_points,
                    detector=pose_detector.MODEL,
                    stylized_chibi=False,
                    hand_review=best_hand,
                )
                export_dir = ns_root / effective_run_id / item["export_dir"]
                last_export_dir = export_dir
                last_sheet_img = sbundle.overview_sheet
                char_rgba_file = export_dir / "character_rgba.png"
                best_img.save(char_rgba_file, format="PNG")

                deliverables = sorted(p.name for p in export_dir.iterdir() if p.is_file())
                total_v = len(sbundle.vertices_canvas)
                total_t = len(sbundle.triangles)

                cards[0]["url"] = _output_view_url(out_base, char_rgba_file)
                idle_url = _output_view_url(out_base, export_dir / "idle_cycle.gif")
                walk_url = _output_view_url(out_base, export_dir / "walk_cycle.gif")
                skel_url = _output_view_url(out_base, export_dir / "rig_preview.png")
                weights_url = _output_view_url(out_base, export_dir / "mesh_weights_preview.png")
                sheet_url = _output_view_url(out_base, export_dir / "parts_sheet.png")

                cards[1] = {
                    "slot": 1,
                    "title": "02 实时柔性动画 · 待机 / 走路",
                    "status": "completed",
                    "url": walk_url,
                    "anim_mode": "walk",
                    "idle_url": idle_url,
                    "walk_url": walk_url,
                    "skeleton_url": skel_url,
                    "badge": f"✓ 0 切割 2D DQS（第 {used_attempt} 轮 · 16帧丝滑）",
                    "meta": "点右上角切换 待机 / 走路 / 骨骼",
                    "deliverables": [
                        "walk_cycle.gif", "idle_cycle.gif",
                        "walk_cycle_sheet.png", "idle_cycle_sheet.png",
                        "character_anim_preview.html",
                    ],
                    "report": best_gate,
                }
                cards[2] = {
                    "slot": 2,
                    "title": "03 0 切割谐波权重与网格",
                    "status": "completed",
                    "url": weights_url,
                    "badge": f"✓ 0 切割单体 · {total_v}顶点 / {total_t}三角面",
                    "meta": "轮廓内谐波扩散 · 保体积双四元数",
                    "deliverables": ["mesh_weights_preview.png", "spine_skeleton.json", "dragonbones_ske.json", "dragonbones_tex.json"],
                    "report": {"skinning_solver": "harmonic_2d_dqs", "zero_cut": True, "vertex_count": total_v, "triangle_count": total_t},
                }
                cards[3] = {
                    "slot": 3,
                    "title": "04 单体全柔性总览与工程包",
                    "status": "completed",
                    "url": sheet_url,
                    "badge": "✓ PSD · Spine 4.2 · 龙骨 5.5",
                    "meta": f"0 切割深度排序 · {len(deliverables)} 项交付文件",
                    "deliverables": deliverables,
                    "prompt": rig_prompt,
                    "vlm_qc": best_vlm,
                    "report": best_gate,
                }
                item_rel_dir = export_dir.resolve().relative_to(out_base.resolve()).as_posix()
                rig_summary = {
                    "passed": True,
                    "rig_mode": "single_mesh_dqs",
                    "attempts": used_attempt,
                    "seed": cur_seed,
                    "rig_view": spec.rig_view,
                    "vertex_count": total_v,
                    "triangle_count": total_t,
                    "export_dir": item_rel_dir,
                    "final_prompt": rig_prompt,
                    "warnings": rig_prompt_warnings,
                    "gate": best_gate,
                    "vlm_qc": best_vlm,
                    "deliverables": deliverables,
                }
                (export_dir / "character_studio_report.json").write_text(
                    json.dumps({"asset_id": spec.asset_id, "character_name": spec.name, "rig_2d": rig_summary}, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                batch_roster[idx].update({
                    "status": "completed",
                    "export_dir": item_rel_dir,
                    "rig_2d": rig_summary,
                    "cards": [dict(c) for c in cards],
                })
            else:
                cards[0]["status"] = "review"
                cards[0]["badge"] = f"⚠ {used_attempt} 轮均未过姿态门禁"
                cards[2]["status"] = "review"
                cards[2]["url"] = ""
                cards[2]["badge"] = "姿态门禁未通过 · 未建网格"
                cards[2]["meta"] = _explain_issues(best_gate.get("issues"))
                cards[3]["status"] = "review"
                cards[3]["url"] = ""
                cards[3]["badge"] = "待修正姿态后导出"
                cards[3]["meta"] = _explain_issues(best_gate.get("issues"))
                last_export_dir = last_export_dir or diag_dir
                if last_sheet_img is None:
                    last_sheet_img = character_rig.rig_preview(best_img, best_points)
                rig_summary = {
                    "passed": False,
                    "rig_mode": studio_mode,
                    "attempts": used_attempt,
                    "seed": cur_seed,
                    "rig_view": spec.rig_view,
                    "final_prompt": rig_prompt,
                    "warnings": rig_prompt_warnings,
                    "gate": best_gate,
                    "vlm_qc": best_vlm,
                }
                batch_roster[idx].update({
                    "status": "review",
                    "export_dir": diag_dir.resolve().relative_to(out_base.resolve()).as_posix(),
                    "rig_2d": rig_summary,
                    "cards": [dict(c) for c in cards],
                })

            for c in cards:
                _emit(node_id, {"event": "card_update", "card": c, "active_idx": idx})
            _emit(node_id, {
                "event": "batch_item_done",
                "active_idx": idx,
                "total_chars": total_chars,
                "passed_count": passed_count,
                "batch_items": batch_roster,
                "cards": cards,
            })

        total_sec = round(time.monotonic() - run_t0, 2)
        run_root_dir = ns_root / effective_run_id
        run_root_dir.mkdir(parents=True, exist_ok=True)
        if total_chars > 1:
            chars_dir = run_root_dir / "characters"
            rel_out_dir = (chars_dir if chars_dir.exists() else run_root_dir).resolve().relative_to(out_base.resolve()).as_posix()
        elif last_export_dir is not None:
            rel_out_dir = last_export_dir.resolve().relative_to(out_base.resolve()).as_posix()
        else:
            rel_out_dir = f"{CATEGORY}/{effective_run_id}"

        last_item = batch_roster[-1]
        summary_payload = {
            "event": "run_done",
            "studio_mode": studio_mode,
            "run_id": effective_run_id,
            "character_name": last_item["name"],
            "asset_id": last_item["asset_id"],
            "output_dir": rel_out_dir,
            "total_sec": total_sec,
            "skill_name": skill_name,
            "loras": applied_loras,
            "total_chars": total_chars,
            "passed_count": passed_count,
            "active_idx": len(batch_roster) - 1,
            "batch_items": batch_roster,
            "rig_2d": last_item["rig_2d"],
            "cards": last_item["cards"],
        }
        (run_root_dir / "batch_summary.json").write_text(
            json.dumps(summary_payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        _emit(node_id, summary_payload)

        blank = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        if main_images:
            same_size = all(im.size == main_images[0].size for im in main_images)
            if same_size:
                t_main = torch.cat([torch.from_numpy(image_spec.to_pixels(im.convert("RGBA"))) for im in main_images], dim=0)
            else:
                t_main = torch.from_numpy(image_spec.to_pixels(main_images[-1].convert("RGBA")))
        else:
            t_main = torch.from_numpy(image_spec.to_pixels(blank))
        t_sheet = torch.from_numpy(image_spec.to_pixels((last_sheet_img or (main_images[-1] if main_images else blank)).convert("RGB")))
        report_str = json.dumps(summary_payload, ensure_ascii=False, indent=2)
        return io.NodeOutput(
            t_main,
            t_sheet,
            rel_out_dir,
            report_str,
            ui={"char_studio_run": [summary_payload], "output_dir": [rel_out_dir]},
        )
