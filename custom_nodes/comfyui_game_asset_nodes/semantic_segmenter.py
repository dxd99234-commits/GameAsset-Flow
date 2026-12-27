"""Local Qwen3-VL + SAM 2.1 semantic part segmentation runner for ComfyUI.

Loads `models/sam2/sam2.1-hiera-base-plus` offline via native `transformers.Sam2Model`
(no extra pip packages required), runs local `Qwen3-VL` visual grounding to extract
part bounding boxes and boot orientation, and produces pixel-accurate soft probability
masks for all 6 whole-limb parts (`head`, `torso`, `arm_r`, `arm_l`, `leg_r`, `leg_l`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import torch
from PIL import Image

from .core import image_spec, semantic_rig

_SAM2_CACHE: dict[str, Any] = {}
DEFAULT_SAM2_SUBDIR = "sam2/sam2.1-hiera-base-plus"


def resolve_sam2_model_dir(models_root: Path | None = None) -> Path | None:
    """Locate local SAM 2.1 checkpoint directory under ComfyUI/models/sam2/."""
    candidates: list[Path] = []
    if models_root is not None:
        candidates.append(Path(models_root) / DEFAULT_SAM2_SUBDIR)
        candidates.append(Path(models_root) / "sam2" / "sam2.1-hiera-small")
    try:
        import folder_paths

        mroot = Path(folder_paths.models_dir)
        candidates.append(mroot / DEFAULT_SAM2_SUBDIR)
        candidates.append(mroot / "sam2" / "sam2.1-hiera-small")
    except Exception:
        pass
    for cand in candidates:
        if cand.is_dir() and (cand / "model.safetensors").is_file() and (cand / "config.json").is_file():
            return cand
    return None


def _get_sam2(model_dir: Path) -> tuple[Any, Any]:
    key = str(model_dir.resolve())
    cached = _SAM2_CACHE.get(key)
    if cached is not None:
        return cached
    from transformers import Sam2Model, Sam2Processor

    processor = Sam2Processor.from_pretrained(str(model_dir), local_files_only=True)
    model = Sam2Model.from_pretrained(str(model_dir), local_files_only=True)
    model.eval()
    _SAM2_CACHE[key] = (processor, model)
    return processor, model


def run_qwen_part_grounding(
    clip: object,
    rgba: Image.Image,
    *,
    rig_view: str = "three_quarter_right",
    character_name: str = "",
) -> dict[str, Any]:
    """Run local Qwen3-VL via native `TextGenerateV2` to ground 6 body parts + check boots."""
    from comfy_extras.nodes_textgen import TextGenerateV2

    bg = Image.new("RGBA", rgba.size, (232, 232, 232, 255))
    bg.alpha_composite(rgba)
    rgb = bg.convert("RGB")
    prompt = semantic_rig.build_qwen_part_grounding_prompt(
        rig_view=rig_view, character_name=character_name,
    )
    try:
        raw = TextGenerateV2.execute(
            clip=clip,
            prompt=prompt,
            max_length=420,
            images={"image1": torch.from_numpy(image_spec.to_pixels(rgb))},
            sampling_mode={"sampling_mode": "off"},
            thinking=False,
            use_default_template=True,
        ).args[0]
        return semantic_rig.parse_qwen_grounding_json(raw, rgba.width, rgba.height)
    except Exception as exc:
        return {"parsed": False, "parts": {}, "boot_orientation": {}, "error": str(exc)}


def run_sam2_part_masks(
    rgba: Image.Image,
    part_prompts: dict[str, dict[str, Any]],
    *,
    model_dir: Path | None = None,
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Run local SAM 2.1 on GPU (bf16) to produce soft probability masks (H, W) per body part."""
    resolved = model_dir or resolve_sam2_model_dir()
    if resolved is None:
        return {}, {"available": False, "reason": "sam2_model_not_found"}

    processor, model = _get_sam2(resolved)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    dtype = torch.bfloat16 if device.type == "cuda" else torch.float32

    # Composite character on clean neutral studio backdrop so SAM 2 sees crisp garment & body edges
    bg = Image.new("RGBA", rgba.size, (235, 235, 235, 255))
    bg.alpha_composite(rgba)
    rgb = bg.convert("RGB")

    # Compute image embeddings ONCE, then decode all 6 part masks rapidly
    masks_out: dict[str, np.ndarray] = {}
    scores_out: dict[str, float] = {}
    model.to(device=device, dtype=dtype)
    try:
        with torch.inference_mode():
            base_inputs = processor(images=rgb, return_tensors="pt")
            pixel_values = base_inputs["pixel_values"].to(device=device, dtype=dtype)
            image_embeddings = model.get_image_embeddings(pixel_values)
            orig_sizes = base_inputs["original_sizes"]

            for pname, spec in part_prompts.items():
                pos = spec.get("pos_points") or []
                neg = spec.get("neg_points") or []
                box = spec.get("box")
                pts = [[[[float(pt[0]), float(pt[1])] for pt in (*pos, *neg)]]]
                lbls = [[[1] * len(pos) + [0] * len(neg)]]
                boxes = [[[float(v) for v in box]]] if box is not None else None

                p_in = processor(
                    images=rgb,
                    input_points=pts,
                    input_labels=lbls,
                    input_boxes=boxes,
                    return_tensors="pt",
                )
                call_kwargs = {
                    "image_embeddings": image_embeddings,
                    "input_points": p_in["input_points"].to(device=device, dtype=dtype),
                    "input_labels": p_in["input_labels"].to(device=device),
                    "multimask_output": True,
                }
                if "input_boxes" in p_in and p_in["input_boxes"] is not None:
                    call_kwargs["input_boxes"] = p_in["input_boxes"].to(device=device, dtype=dtype)

                outputs = model(**call_kwargs)
                # Post-process low-res logits to full image resolution as smooth sigmoid probabilities
                logits_list = processor.post_process_masks(
                    outputs.pred_masks.float().cpu(),
                    orig_sizes,
                    binarize=False,
                )
                logits_3 = logits_list[0][0]  # (3, H, W)
                iou_scores = outputs.iou_scores[0, 0].float().cpu().numpy()  # (3,)
                # Pick highest-IoU candidate mask
                best_k = int(np.argmax(iou_scores))
                prob = torch.sigmoid(logits_3[best_k]).numpy().astype(np.float32)
                masks_out[pname] = prob
                scores_out[pname] = round(float(iou_scores[best_k]), 4)
    finally:
        # Offload SAM 2 back to CPU so VRAM remains free for Krea 2 / Qwen3-VL
        if device.type == "cuda":
            model.to("cpu")
            torch.cuda.empty_cache()

    return masks_out, {
        "available": True,
        "model": resolved.name,
        "iou_scores": scores_out,
    }


def segment_character_semantically(
    clip: object | None,
    rgba: Image.Image,
    keypoints: dict[str, Any],
    *,
    rig_view: str = "three_quarter_right",
    character_name: str = "",
    stylized_chibi: bool = False,
    model_dir: Path | None = None,
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """End-to-end Qwen3-VL grounding + SAM 2.1 pixel segmentation for 6 whole-limb parts."""
    qwen_info: dict[str, Any] = {"parsed": False, "parts": {}, "boot_orientation": {}}
    if clip is not None:
        qwen_info = run_qwen_part_grounding(
            clip, rgba, rig_view=rig_view, character_name=character_name,
        )
    prompts = semantic_rig.build_sam2_part_prompts(
        keypoints, qwen_info if qwen_info.get("parsed") else None,
        rgba.size, stylized_chibi=stylized_chibi,
    )
    masks, sam_info = run_sam2_part_masks(rgba, prompts, model_dir=model_dir)
    report = {
        "qwen_grounding": qwen_info,
        "sam2": sam_info,
        "backend": "qwen3vl_sam2" if (masks and qwen_info.get("parsed")) else ("sam2_pose" if masks else "geometric"),
    }
    return masks, report
