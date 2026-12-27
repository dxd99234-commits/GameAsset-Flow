"""All-in-One Prop Studio ComfyUI V3 node with live per-step WebSocket progress and in-node auto-retry.

Combines the entire GameAsset-Flow prop production pipeline into one studio-grade node:
  01 CSV / Manual Spec & LoRA Skill Matching
  02 Local Qwen3-VL Prompt Expansion (with LoRA Prompt Skill)
  03 Krea 2 Turbo + LoRA Stack Generation
  04 BiRefNet Background Removal + Spec Normalization + Pixel Quality Gate
  05 Local Qwen3-VL Dual-Image Style Audit (with LoRA QC Skill) + In-Node Seed-Offset Retry
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from urllib.parse import urlencode

import numpy as np
import torch
from PIL import Image
import folder_paths
from comfy_api.latest import io

from .core import (
    image_spec,
    lora_skills,
    manifest_store,
    prompt_expander,
    prop_batch,
    quality_gate,
    style_config,
    style_guard,
    vlm_qc,
)

CATEGORY = "GameAsset-Flow"
EVENT_PROGRESS = "gameasset.prop_studio.progress"

DEFAULT_CLIP = os.environ.get("GAMEASSET_DEFAULT_CLIP", "qwen3vl_4b_fp8_scaled.safetensors")
DEFAULT_UNET = os.environ.get("GAMEASSET_DEFAULT_UNET", "krea2_turbo_fp8_scaled.safetensors")
DEFAULT_VAE = os.environ.get("GAMEASSET_DEFAULT_VAE", "qwen_image_vae.safetensors")
DEFAULT_BIREFNET = os.environ.get("GAMEASSET_DEFAULT_BIREFNET", "BiRefNet-general.safetensors")

_MODEL_CACHE: dict[tuple[str, str], object] = {}
_LORA_WEIGHT_CACHE: dict[tuple[str, int, int], object] = {}


def _lora_options() -> list[str]:
    try:
        items = sorted(folder_paths.get_filename_list("loras"))
    except Exception:
        items = []
    return [style_config.NONE_LORA, *items]


def _default_lora() -> str:
    opts = _lora_options()
    for preferred in ("krea2_dxd_oka_v1.safetensors", "krea2_dxd_oka_s1500.safetensors"):
        if preferred in opts:
            return preferred
    return style_config.NONE_LORA


def _emit(node_id: str | None, payload: dict) -> None:
    """Push real-time stage progress to ComfyUI frontend via PromptServer WebSocket."""
    try:
        from server import PromptServer

        server = getattr(PromptServer, "instance", None)
        if server is None:
            return
        data = dict(payload)
        if node_id is not None:
            data["node_id"] = str(node_id)
        server.send_sync(EVENT_PROGRESS, data, server.client_id)
    except Exception:
        pass


def _view_url(run_id: str, rel_file: str) -> str:
    """Build a cache-busted ComfyUI /view URL for an archived output PNG."""
    rel = Path(CATEGORY) / run_id / rel_file
    subfolder = rel.parent.as_posix()
    filename = rel.name
    return "/view?" + urlencode({
        "filename": filename,
        "subfolder": subfolder,
        "type": "output",
        "t": str(int(time.time() * 1000)),
    })


def _array(tensor: torch.Tensor) -> np.ndarray:
    return tensor.detach().cpu().numpy()


def _get_cached_models() -> tuple[object, object, object, object]:
    """Load and cache Krea 2 CLIP (Qwen3-VL), UNET, VAE, and BiRefNet once per ComfyUI process."""
    from nodes import CLIPLoader, UNETLoader, VAELoader
    from comfy.bg_removal_model import load as load_bg_model

    clip = _MODEL_CACHE.get(("clip", DEFAULT_CLIP))
    if clip is None:
        clip = CLIPLoader().load_clip(DEFAULT_CLIP, type="krea2", device="default")[0]
        _MODEL_CACHE[("clip", DEFAULT_CLIP)] = clip

    unet = _MODEL_CACHE.get(("unet", DEFAULT_UNET))
    if unet is None:
        unet = UNETLoader().load_unet(DEFAULT_UNET, "default")[0]
        _MODEL_CACHE[("unet", DEFAULT_UNET)] = unet

    vae = _MODEL_CACHE.get(("vae", DEFAULT_VAE))
    if vae is None:
        vae = VAELoader().load_vae(DEFAULT_VAE)[0]
        _MODEL_CACHE[("vae", DEFAULT_VAE)] = vae

    birefnet = _MODEL_CACHE.get(("birefnet", DEFAULT_BIREFNET))
    if birefnet is None:
        bg_path = folder_paths.get_full_path_or_raise("background_removal", DEFAULT_BIREFNET)
        birefnet = load_bg_model(bg_path)
        if birefnet is None:
            raise RuntimeError(f"Failed to load background removal model: {DEFAULT_BIREFNET}")
        _MODEL_CACHE[("birefnet", DEFAULT_BIREFNET)] = birefnet

    return clip, unet, vae, birefnet


def _apply_lora_stack(unet: object, clip: object, bundle: dict) -> tuple[object, object, list[dict]]:
    if not bundle or not bundle.get("enable_lora") or not bundle.get("loras"):
        return unet, clip, []
    import comfy.sd
    import comfy.utils

    patched_unet, patched_clip = unet, clip
    applied = []
    for entry in bundle["loras"]:
        rel = entry["file"]
        full = folder_paths.get_full_path("loras", rel)
        if not full:
            raise FileNotFoundError(f"LoRA file not found in models/loras/: {rel}")
        path = Path(full).resolve()
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        weights = _LORA_WEIGHT_CACHE.get(key)
        if weights is None:
            weights = comfy.utils.load_torch_file(str(path), safe_load=True)
            if len(_LORA_WEIGHT_CACHE) > 4:
                _LORA_WEIGHT_CACHE.clear()
            _LORA_WEIGHT_CACHE[key] = weights
        clip_target = patched_clip if (entry.get("strength_clip", 0.0) != 0.0) else None
        patched_unet, new_clip = comfy.sd.load_lora_for_models(
            patched_unet, clip_target, weights, entry["strength_model"], entry.get("strength_clip", 0.0)
        )
        if clip_target is not None:
            patched_clip = new_clip
        applied.append({"name": rel, "weight": float(entry["strength_model"])})
    return patched_unet, patched_clip, applied


def _expand_prop_prompt(
    clip: object,
    spec: prop_batch.PropSpec,
    bundle: dict,
    profiles: dict,
    matched_skill: dict | None,
) -> tuple[str, list[str]]:
    override = {"style_prompt": bundle["custom_style_prompt"]} if bundle.get("custom_style_prompt") else None
    triggers = tuple(bundle.get("trigger_words") or getattr(spec, "trigger_words", ()))
    fallback_text, warnings = style_guard.build_prompt(
        spec.description,
        category=spec.category,
        asset_type="prop",
        rarity=spec.rarity,
        style_profile=spec.style_profile,
        style_override=override,
        allow_custom_category=True,
        trigger_words=triggers,
    )
    if not bundle.get("enable_llm_expand", True) or not str(spec.description or "").strip():
        return fallback_text, warnings

    from comfy_extras.nodes_textgen import TextGenerateV2

    prof = profiles.get(spec.style_profile, {})
    req = prompt_expander.build_expansion_request(
        spec.description,
        name=spec.name,
        category=spec.category,
        rarity=spec.rarity,
        style_profile=spec.style_profile,
        style_prompt=prof.get("style_prompt", ""),
        custom_style_prompt=(override or {}).get("style_prompt", ""),
        llm_style_guide=prof.get("llm_style_guide"),
        lora_active=bool(bundle.get("enable_lora") and bundle.get("loras")),
        lora_skill=matched_skill,
    )
    try:
        gen_text = TextGenerateV2.execute(
            clip=clip,
            prompt=req,
            max_length=220,
            sampling_mode={"sampling_mode": "off"},
            thinking=False,
            use_default_template=True,
        ).args[0]
        expanded, exp_warnings = prompt_expander.sanitize_expanded_prompt(
            gen_text,
            trigger_words=triggers,
            fallback_prompt=fallback_text,
            conflict_terms=prof.get("conflict_terms"),
            category=spec.category,
            lora_skill=matched_skill,
            skill_section="prop_skill",
        )
        return expanded, [*warnings, *exp_warnings]
    except Exception as exc:
        return fallback_text, [*warnings, f"Qwen 扩写降级为模板：{exc}"]


def _render_and_cutout(
    unet: object,
    clip: object,
    vae: object,
    birefnet: object,
    prompt: str,
    seed: int,
    target_size: int,
    smooth_upscale: bool,
) -> Image.Image:
    from nodes import CLIPTextEncode, ConditioningZeroOut, EmptyLatentImage, KSampler, VAEDecode

    positive = CLIPTextEncode().encode(clip, prompt)[0]
    negative = ConditioningZeroOut().zero_out(positive)[0]
    latent = EmptyLatentImage().generate(1024, 1024, 1)[0]
    sampled = KSampler().sample(
        unet, int(seed), 8, 1.0, "euler", "simple", positive, negative, latent, denoise=1.0
    )[0]
    decoded = VAEDecode().decode(vae, sampled)[0]
    mask = birefnet.encode_image(decoded)
    source = image_spec.from_pixels(_array(decoded), _array(mask), "foreground")
    icons = image_spec.normalize_image(
        source, int(target_size), 0.78, 8, smooth_upscale=smooth_upscale
    )
    return icons.image


def _run_vlm_style_qc(
    clip: object,
    icon: Image.Image,
    spec: prop_batch.PropSpec,
    final_prompt: str,
    vlm_threshold: float,
    matched_skill: dict | None,
    anchor_tensor: torch.Tensor | None,
) -> tuple[dict, bool]:
    from comfy_extras.nodes_textgen import TextGenerateV2

    rgba = icon.convert("RGBA")
    neutral = Image.new("RGBA", rgba.size, (215, 215, 215, 255))
    neutral.alpha_composite(rgba)
    rgb_tensor = torch.from_numpy(image_spec.to_pixels(neutral.convert("RGB")))

    qc_skill = (
        matched_skill.get("qc_skill")
        if isinstance(matched_skill, dict) and isinstance(matched_skill.get("qc_skill"), dict)
        else None
    )
    images_payload = {"image1": rgb_tensor}
    ref_used = False
    if qc_skill and anchor_tensor is not None:
        images_payload["image2"] = anchor_tensor
        ref_used = True

    brief = ". ".join(p for p in (spec.name, final_prompt.strip()) if p) or "isolated game item"
    q = vlm_qc.review_prompt(brief, "prop", qc_skill=qc_skill, has_reference=ref_used)
    try:
        raw_text = TextGenerateV2.execute(
            clip=clip,
            prompt=q,
            max_length=512,
            images=images_payload,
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
            "issues": [f"本地视觉审片异常：{exc}"],
        }
    if qc_skill:
        min_style = float(qc_skill.get("min_style_score", vlm_threshold))
        review["qc_skill"] = str(matched_skill.get("id") or "")
        review["style_name"] = str(qc_skill.get("style_name") or matched_skill.get("name") or "")
        review["reference_used"] = ref_used
        review["min_style_score"] = min_style
        style_val = (review.get("dimensions") or {}).get("style_consistency")
        if isinstance(style_val, (int, float)) and not isinstance(style_val, bool) and style_val < min_style:
            msg = f"style_consistency_below_min ({int(style_val)} < {int(min_style)})"
            if msg not in review.get("issues", []):
                review["issues"] = [*(review.get("issues") or []), msg]
    return review, vlm_qc.passes(review, threshold=vlm_threshold)


def _format_fail_reason(rule_report: dict, vlm_review: dict | None, vlm_threshold: float) -> str:
    reasons: list[str] = []
    if not rule_report.get("passed"):
        pix_issues = rule_report.get("issues") or []
        reasons.append("像素门禁(" + ", ".join(str(x) for x in pix_issues[:2]) + ")")
    if vlm_review and vlm_review.get("enabled"):
        hards = vlm_review.get("hard_failures") or []
        style_score = (vlm_review.get("dimensions") or {}).get("style_consistency")
        min_style = vlm_review.get("min_style_score")
        if any(str(h).startswith("style_drift") for h in hards):
            reasons.append(f"画风偏移({style_score if style_score is not None else '?'}分)")
        elif isinstance(style_score, (int, float)) and isinstance(min_style, (int, float)) and style_score < min_style:
            reasons.append(f"画风分不足({int(style_score)}<{int(min_style)})")
        elif not vlm_qc.passes(vlm_review, threshold=vlm_threshold):
            reasons.append(f"VLM 审片({vlm_review.get('score')}分)")
    return " · ".join(reasons) if reasons else "未通过质检"


class GameAssetPropStudio(io.ComfyNode):
    """Single-node all-in-one GameAsset Prop Studio with live WebSocket progress & in-node auto-retry."""

    @classmethod
    def define_schema(cls):
        loras = _lora_options()
        default_lora = _default_lora()
        hidden_kwargs = {"hidden": [io.Hidden.unique_id]} if hasattr(io, "Hidden") else {}
        return io.Schema(
            node_id=cls.__name__,
            display_name="道具批量工坊 Pro · GameAssetPropStudio",
            category=CATEGORY,
            description="一站式 2D 游戏道具批量生产工坊：支持 CSV 导表/单件输入、本地 Qwen3-VL 提示词扩写、Krea 2 + 双槽 LoRA 生图、BiRefNet 自动抠图归一化、双图画风审片与断点续跑。",
            is_output_node=True,
            **hidden_kwargs,
            inputs=[
                io.String.Input("csv_path", default="examples/medieval_knight_props.csv"),
                io.String.Input("csv_text", default="", multiline=True),
                io.String.Input("single_name", default=""),
                io.String.Input("single_category", default="weapon"),
                io.String.Input("single_description", default="", multiline=True),
                io.Combo.Input("single_rarity", options=list(manifest_store.RARITIES), default="rare"),
                io.Combo.Input("single_target_size", options=["256", "512"], default="512"),
                io.Combo.Input("style_profile", options=list(style_guard.load_profiles()), default="generic_universal@v1"),
                io.Boolean.Input("enable_lora", default=True),
                io.Combo.Input("lora_1", options=loras, default=default_lora),
                io.Float.Input("lora_1_strength", default=0.90, min=-2.0, max=2.0, step=0.05),
                io.String.Input("lora_1_trigger", default=""),
                io.Combo.Input("lora_2", options=loras, default=style_config.NONE_LORA),
                io.Float.Input("lora_2_strength", default=0.60, min=-2.0, max=2.0, step=0.05),
                io.String.Input("lora_2_trigger", default=""),
                io.String.Input("custom_style_prompt", default="", multiline=True),
                io.String.Input("custom_negative", default="", multiline=True),
                io.String.Input("run_id", default="prop_studio_demo"),
                io.Int.Input("start_row", default=1, min=1),
                io.Int.Input("limit", default=6, min=0),
                io.Int.Input("base_seed", default=42, min=0, max=2**53 - 1),
                io.Boolean.Input("skip_completed", default=True),
                io.Boolean.Input("enable_llm_expand", default=True),
                io.Boolean.Input("enable_vlm_qc", default=True),
                io.Int.Input("vlm_threshold", default=85, min=50, max=100),
                io.Int.Input("auto_retry_limit", default=2, min=0, max=4),
            ],
            outputs=[
                io.Image.Output("images"),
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
        csv_path,
        csv_text="",
        single_name="",
        single_category="weapon",
        single_description="",
        single_rarity="rare",
        single_target_size="512",
        style_profile="generic_universal@v1",
        enable_lora=True,
        lora_1=style_config.NONE_LORA,
        lora_1_strength=0.90,
        lora_1_trigger="",
        lora_2=style_config.NONE_LORA,
        lora_2_strength=0.60,
        lora_2_trigger="",
        custom_style_prompt="",
        custom_negative="",
        run_id="prop_studio_demo",
        start_row=1,
        limit=3,
        base_seed=42,
        skip_completed=True,
        enable_llm_expand=True,
        enable_vlm_qc=True,
        vlm_threshold=85,
        auto_retry_limit=2,
    ):
        import comfy.model_management

        node_id = getattr(cls.hidden, "unique_id", None) if hasattr(cls, "hidden") else None
        run_t0 = time.monotonic()

        profiles = style_guard.load_profiles()
        preset_loras = profiles.get(style_profile, {}).get("lora_stack", [])
        manual_loras = [
            {"file": lora_1, "strength_model": lora_1_strength, "strength_clip": 0.0, "trigger_words": lora_1_trigger},
            {"file": lora_2, "strength_model": lora_2_strength, "strength_clip": 0.0, "trigger_words": lora_2_trigger},
        ]
        bundle = style_config.build_style_bundle(
            style_profile,
            custom_style_prompt=custom_style_prompt,
            custom_negative=custom_negative,
            enable_lora=enable_lora,
            preset_loras=preset_loras,
            manual_loras=manual_loras,
            enable_llm_expand=enable_llm_expand,
            enable_vlm_qc=enable_vlm_qc,
            vlm_threshold=float(vlm_threshold),
        )
        matched_skill = lora_skills.match_lora_skill(bundle.get("loras"))
        qc_skill = (
            matched_skill.get("qc_skill")
            if isinstance(matched_skill, dict) and isinstance(matched_skill.get("qc_skill"), dict)
            else None
        )
        anchor_path = (
            lora_skills.resolve_skill_asset(matched_skill, qc_skill.get("reference_image"))
            if qc_skill
            else None
        )
        skill_name = str((matched_skill or {}).get("name") or "")

        out_root = Path(folder_paths.get_output_directory()) / CATEGORY
        # Load full window (skip_completed=False) so the right gallery displays the full set outline,
        # then load pending subset (skip_completed=skip_completed) to skip already-passed items cleanly.
        all_specs = prop_batch.load_props(
            csv_path,
            output_root=out_root,
            run_id=run_id,
            start_row=int(start_row),
            limit=int(limit),
            base_seed=int(base_seed),
            use_art_notes=True,
            skip_completed=False,
            csv_text=csv_text,
            style_bundle=bundle,
            single_name=single_name,
            single_description=single_description,
            single_category=single_category,
            single_rarity=single_rarity,
            single_target_size=int(single_target_size),
        )
        if not all_specs:
            raise ValueError("当前表格或输入为空，请导入 CSV 或填写单件道具描述。")

        pending_specs = prop_batch.load_props(
            csv_path,
            output_root=out_root,
            run_id=run_id,
            start_row=int(start_row),
            limit=int(limit),
            base_seed=int(base_seed),
            use_art_notes=True,
            skip_completed=bool(skip_completed),
            csv_text=csv_text,
            style_bundle=bundle,
            single_name=single_name,
            single_description=single_description,
            single_category=single_category,
            single_rarity=single_rarity,
            single_target_size=int(single_target_size),
        )
        pending_map = {s.asset_id: s for s in pending_specs}
        effective_run_id = all_specs[0].run_id
        rel_out_dir = f"{CATEGORY}/{effective_run_id}"

        # Read existing manifest entries for skipped items so gallery renders them immediately.
        existing_items: dict[str, dict] = {}
        manifest_file = out_root / effective_run_id / "manifest.json"
        if manifest_file.exists():
            try:
                mdata = json.loads(manifest_file.read_text(encoding="utf-8"))
                existing_items = {it["asset_id"]: it for it in mdata.get("items", []) if isinstance(it, dict)}
            except Exception:
                existing_items = {}

        outline = []
        for idx, sp in enumerate(all_specs):
            is_skipped = sp.asset_id not in pending_map
            prev = existing_items.get(sp.asset_id) if is_skipped else None
            outline.append({
                "index": idx,
                "asset_id": sp.asset_id,
                "name": sp.name,
                "rarity": sp.rarity,
                "category": sp.category,
                "target_size": sp.target_size,
                "status": "skipped" if is_skipped else "pending",
                "preview_url": _view_url(effective_run_id, prev["selected_file"]) if prev else "",
                "selected_file": prev.get("selected_file", "") if prev else "",
                "attempts": int(prev.get("attempts", 1)) if prev else 0,
                "final_prompt": (prev.get("provenance") or {}).get("final_prompt", "") if prev else "",
                "rule_gate": prev.get("rule_gate") if prev else None,
                "vlm_qc": prev.get("vlm_qc") if prev else None,
            })

        total = len(all_specs)
        _emit(node_id, {
            "event": "run_start",
            "run_id": effective_run_id,
            "output_dir": rel_out_dir,
            "total": total,
            "pending": len(pending_specs),
            "skill_name": skill_name,
            "has_qc_skill": bool(qc_skill),
            "has_anchor": anchor_path is not None,
            "enable_vlm_qc": bool(enable_vlm_qc),
            "vlm_threshold": int(vlm_threshold),
            "auto_retry_limit": int(auto_retry_limit),
            "items": outline,
        })

        _emit(node_id, {
            "event": "stage",
            "index": 0,
            "total": total,
            "stage_idx": 1,
            "stage_key": "plan",
            "stage_label": "01 导表与 Skill 匹配",
            "detail": (
                f"已加载 {total} 件（待生成 {len(pending_specs)} 件）"
                + (f" · 自动匹配 Skill「{skill_name}」" if skill_name else " · 通用底座模式")
            ),
            "progress": 0.04,
        })

        clip = unet = vae = birefnet = None
        patched_unet = patched_clip = None
        applied_loras: list[dict] = []
        anchor_tensor: torch.Tensor | None = None
        if pending_specs:
            clip, unet, vae, birefnet = _get_cached_models()
            patched_unet, patched_clip, applied_loras = _apply_lora_stack(unet, clip, bundle)
            if anchor_path is not None:
                with Image.open(anchor_path) as aim:
                    anchor_tensor = torch.from_numpy(image_spec.to_pixels(aim.convert("RGB")))

        max_extra_retries = max(0, min(4, int(auto_retry_limit)))
        smooth_upscale = not (bool((single_description or "").strip()) and not bool((csv_text or "").strip()))

        item_results: list[dict] = []
        out_tensors: list[torch.Tensor] = []
        passed_count = 0
        review_count = 0
        skipped_count = 0
        retried_count = 0

        for idx, base_spec in enumerate(all_specs):
            comfy.model_management.throw_exception_if_processing_interrupted()
            if base_spec.asset_id not in pending_map:
                skipped_count += 1
                prev = existing_items.get(base_spec.asset_id, {})
                rec = {
                    "index": idx,
                    "asset_id": base_spec.asset_id,
                    "name": base_spec.name,
                    "rarity": base_spec.rarity,
                    "category": base_spec.category,
                    "target_size": base_spec.target_size,
                    "status": "skipped",
                    "attempts": int(prev.get("attempts", 1)),
                    "seed": (prev.get("provenance") or {}).get("seed", base_spec.seed),
                    "duration_sec": 0.0,
                    "final_prompt": (prev.get("provenance") or {}).get("final_prompt", ""),
                    "selected_file": prev.get("selected_file", ""),
                    "preview_url": _view_url(effective_run_id, prev["selected_file"]) if prev.get("selected_file") else "",
                    "rule_gate": prev.get("rule_gate"),
                    "vlm_qc": prev.get("vlm_qc"),
                    "skill_name": skill_name,
                }
                item_results.append(rec)
                if prev.get("selected_file"):
                    img_file = out_root / effective_run_id / prev["selected_file"]
                    if img_file.exists():
                        with Image.open(img_file) as im:
                            out_tensors.append(torch.from_numpy(image_spec.to_pixels(im.convert("RGBA"))))
                _emit(node_id, {
                    "event": "item_done",
                    **rec,
                    "total": total,
                    "progress": (idx + 1) / max(1, total),
                })
                continue

            spec = pending_map[base_spec.asset_id]
            item_t0 = time.monotonic()

            # Stage 2: Local Qwen3-VL Prompt Expansion (once per item)
            _emit(node_id, {
                "event": "stage",
                "index": idx,
                "total": total,
                "asset_id": spec.asset_id,
                "name": spec.name,
                "attempt": spec.attempt,
                "stage_idx": 2,
                "stage_key": "expand",
                "stage_label": "02 Qwen 提示词扩写",
                "detail": f"[{idx + 1}/{total}] {spec.name} · "
                          + (f"按「{skill_name}」Skill 模板扩写提示词…" if skill_name else "本地 Qwen3-VL 扩写中…"),
                "progress": (idx + 0.15) / max(1, total),
            })
            final_prompt, prompt_warnings = _expand_prop_prompt(
                patched_clip, spec, bundle, profiles, matched_skill
            )

            # Retry loop inside the node!
            start_attempt = int(spec.attempt)
            max_attempt_for_item = min(vlm_qc.MAX_ATTEMPTS, start_attempt + max_extra_retries)
            cur_attempt = start_attempt
            cur_seed = int(spec.seed)
            last_exported: dict | None = None
            last_icon: Image.Image | None = None
            did_retry = False

            while True:
                comfy.model_management.throw_exception_if_processing_interrupted()

                # Stage 3: Krea 2 + LoRA Rendering
                _emit(node_id, {
                    "event": "stage",
                    "index": idx,
                    "total": total,
                    "asset_id": spec.asset_id,
                    "name": spec.name,
                    "attempt": cur_attempt,
                    "max_attempts": max_attempt_for_item,
                    "seed": cur_seed,
                    "expanded_prompt": final_prompt,
                    "stage_idx": 3,
                    "stage_key": "render",
                    "stage_label": "03 Krea2 逐张绘制",
                    "detail": f"[{idx + 1}/{total}] {spec.name} · 第 {cur_attempt} 轮绘制 (seed={cur_seed})…",
                    "progress": (idx + 0.42) / max(1, total),
                })

                icon = _render_and_cutout(
                    patched_unet, patched_clip, vae, birefnet,
                    final_prompt, cur_seed, spec.target_size, smooth_upscale,
                )

                # Stage 4: Pixel Quality Gate
                _emit(node_id, {
                    "event": "stage",
                    "index": idx,
                    "total": total,
                    "asset_id": spec.asset_id,
                    "name": spec.name,
                    "attempt": cur_attempt,
                    "stage_idx": 4,
                    "stage_key": "matting",
                    "stage_label": "04 抠图与像素门禁",
                    "detail": f"[{idx + 1}/{total}] {spec.name} · BiRefNet 抠图与 {spec.target_size}px 像素指标核验…",
                    "progress": (idx + 0.68) / max(1, total),
                })
                rule_report = quality_gate.check_image(icon, int(spec.target_size), 8)

                # Stage 5: Local Qwen3-VL Dual-Image Style Audit
                vlm_review = None
                vlm_ok = True
                if enable_vlm_qc:
                    _emit(node_id, {
                        "event": "stage",
                        "index": idx,
                        "total": total,
                        "asset_id": spec.asset_id,
                        "name": spec.name,
                        "attempt": cur_attempt,
                        "stage_idx": 5,
                        "stage_key": "qc",
                        "stage_label": "05 双图画风审片",
                        "detail": f"[{idx + 1}/{total}] {spec.name} · "
                                  + ("Qwen3-VL 对标 2×2 标杆图审片中…" if anchor_tensor is not None else "Qwen3-VL 5 维视觉审片中…"),
                        "progress": (idx + 0.86) / max(1, total),
                    })
                    vlm_review, vlm_ok = _run_vlm_style_qc(
                        patched_clip, icon, spec, final_prompt,
                        float(vlm_threshold), matched_skill, anchor_tensor,
                    )

                checked = quality_gate.CheckedAsset(
                    icon, rule_report, vlm_qc=vlm_review, vlm_threshold=float(vlm_threshold)
                )
                provenance = {
                    "backend": "comfyui_local",
                    "workflow": "pro_01_props_studio",
                    "base_model": DEFAULT_UNET,
                    "loras": applied_loras,
                    "seed": cur_seed,
                    "final_prompt": final_prompt,
                    "duration_sec": round(time.monotonic() - item_t0, 2),
                }
                exported = manifest_store.export_asset(
                    out_root,
                    checked,
                    run_id=effective_run_id,
                    asset_id=spec.asset_id,
                    name=spec.name,
                    asset_type="prop",
                    rarity=spec.rarity,
                    style_profile=spec.style_profile,
                    final_prompt=final_prompt,
                    provenance=provenance,
                    plan_signature=spec.plan_signature,
                    attempts=cur_attempt,
                    vlm_qc=vlm_review,
                    threshold=float(vlm_threshold),
                )
                last_exported = exported
                last_icon = icon

                dual_ok = bool(rule_report.get("passed") and vlm_ok)
                if dual_ok or cur_attempt >= max_attempt_for_item:
                    break

                # In-node automatic seed-offset retry!
                did_retry = True
                next_attempt = cur_attempt + 1
                next_seed = (cur_seed + 1) % (2**53)
                reason = _format_fail_reason(rule_report, vlm_review, float(vlm_threshold))
                _emit(node_id, {
                    "event": "item_retry",
                    "index": idx,
                    "total": total,
                    "asset_id": spec.asset_id,
                    "name": spec.name,
                    "rarity": spec.rarity,
                    "attempt": cur_attempt,
                    "next_attempt": next_attempt,
                    "max_attempts": max_attempt_for_item,
                    "old_seed": cur_seed,
                    "next_seed": next_seed,
                    "reason": reason,
                    "preview_url": _view_url(effective_run_id, exported["selected_file"]),
                    "rule_gate": rule_report,
                    "vlm_qc": vlm_review,
                })
                cur_attempt = next_attempt
                cur_seed = next_seed

            assert last_exported is not None and last_icon is not None
            if did_retry:
                retried_count += 1
            if last_exported["status"] == "completed":
                passed_count += 1
            else:
                review_count += 1

            out_tensors.append(torch.from_numpy(image_spec.to_pixels(last_icon.convert("RGBA"))))
            rec = {
                "index": idx,
                "asset_id": spec.asset_id,
                "name": spec.name,
                "rarity": spec.rarity,
                "category": spec.category,
                "target_size": spec.target_size,
                "status": last_exported["status"],
                "attempts": int(last_exported["attempts"]),
                "retried": did_retry,
                "seed": cur_seed,
                "duration_sec": round(time.monotonic() - item_t0, 2),
                "final_prompt": final_prompt,
                "warnings": prompt_warnings,
                "selected_file": last_exported["selected_file"],
                "preview_url": _view_url(effective_run_id, last_exported["selected_file"]),
                "rule_gate": last_exported["rule_gate"],
                "vlm_qc": last_exported["vlm_qc"],
                "skill_name": skill_name,
            }
            item_results.append(rec)
            _emit(node_id, {
                "event": "item_done",
                **rec,
                "total": total,
                "progress": (idx + 1) / max(1, total),
            })

        total_sec = round(time.monotonic() - run_t0, 2)
        summary_payload = {
            "event": "run_done",
            "run_id": effective_run_id,
            "output_dir": rel_out_dir,
            "total": total,
            "passed": passed_count,
            "needs_review": review_count,
            "skipped": skipped_count,
            "retried": retried_count,
            "total_sec": total_sec,
            "skill_name": skill_name,
            "has_qc_skill": bool(qc_skill),
            "has_anchor": anchor_path is not None,
            "items": item_results,
        }
        _emit(node_id, summary_payload)

        # Stack output batch uniformly at max resolution (usually 512x512)
        if out_tensors:
            max_h = max(int(t.shape[1]) for t in out_tensors)
            max_w = max(int(t.shape[2]) for t in out_tensors)
            normalized_batch = []
            for t in out_tensors:
                if int(t.shape[1]) == max_h and int(t.shape[2]) == max_w:
                    normalized_batch.append(t)
                else:
                    im = image_spec.from_pixels(_array(t)).resize((max_w, max_h), Image.Resampling.LANCZOS)
                    normalized_batch.append(torch.from_numpy(image_spec.to_pixels(im)))
            batch_tensor = torch.cat(normalized_batch, dim=0)
        else:
            blank = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
            batch_tensor = torch.from_numpy(image_spec.to_pixels(blank))

        report_str = json.dumps(summary_payload, ensure_ascii=False, indent=2)
        return io.NodeOutput(
            batch_tensor,
            rel_out_dir,
            report_str,
            ui={"studio_run": [summary_payload], "output_dir": [rel_out_dir]},
        )
