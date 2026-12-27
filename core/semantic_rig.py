"""Pure-Python semantic rigging planner: Qwen3-VL 2D grounding & SAM 2 prompt/mask fusion.

Bridges VLM visual understanding (bounding boxes + boot orientation inspection) with
pixel-level SAM 2 segmentation masks to produce clean, paint-edge-following 6-part
whole-limb ownership maps for 2D flexible weighted-mesh rigging.

Zero ComfyUI / PyTorch imports (100% offline testable).
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

import numpy as np
from scipy import ndimage as ndi

WHOLE_PARTS = ("arm_l", "leg_l", "leg_r", "torso", "head", "arm_r")

_JSON_RE = re.compile(r"\{[\s\S]*\}")


def build_qwen_part_grounding_prompt(
    *,
    rig_view: str = "three_quarter_right",
    character_name: str = "",
) -> str:
    """Build a concise prompt for local Qwen3-VL to ground 6 body parts + inspect boot orientation."""
    who = f" of character '{character_name}'" if character_name else ""
    view_note = (
        "right-facing 3/4 view (character faces toward the right edge of the image)"
        if rig_view == "three_quarter_right"
        else "front A-pose view facing straight toward the viewer"
    )
    return (
        f"Inspect this full-body isolated game character image{who} in {view_note}.\n"
        "Return ONLY one valid JSON object (no markdown fences, no commentary) with:\n"
        "1. 'boot_orientation': inspect BOTH boots carefully:\n"
        "   - 'screen_left_boot': one of 'right', 'front_right', 'front', 'left'\n"
        "   - 'screen_right_boot': one of 'right', 'front_right', 'front', 'left'\n"
        "   - 'both_facing_right': true ONLY if BOTH boots clearly angle rightward (never pointing straight at camera or left)\n"
        "2. 'parts': tight 2D bounding boxes in normalized 0..1000 integer coordinates [x1, y1, x2, y2] for:\n"
        "   - 'head': full head, hair, ears, beard/chin down to collar\n"
        "   - 'torso': central chest armor/tunic, waist belt, and lower tunic hem (excluding outer arms and legs)\n"
        "   - 'arm_r': ENTIRE screen-left (near) arm from outer shoulder/pauldron through elbow to hand\n"
        "   - 'arm_l': ENTIRE screen-right (far) arm from far shoulder/sleeve through elbow to hand\n"
        "   - 'leg_r': ENTIRE screen-left (near) leg from upper thigh through knee to boot sole\n"
        "   - 'leg_l': ENTIRE screen-right (far) leg from upper thigh through knee to boot sole\n"
        "3. 'costume_notes': short English note about shoulder pauldrons, sleeves, belt, or boots.\n"
        "JSON format:\n"
        '{"boot_orientation":{"screen_left_boot":"right","screen_right_boot":"right","both_facing_right":true},'
        '"costume_notes":"...","parts":{"head":[0,0,0,0],"torso":[0,0,0,0],"arm_r":[0,0,0,0],"arm_l":[0,0,0,0],"leg_r":[0,0,0,0],"leg_l":[0,0,0,0]}}'
    )


def _norm_box_to_pixels(
    raw_box: Any,
    width: int,
    height: int,
) -> tuple[float, float, float, float] | None:
    if isinstance(raw_box, dict):
        raw_box = raw_box.get("bbox_2d") or raw_box.get("box")
    if not isinstance(raw_box, (list, tuple)) or len(raw_box) != 4:
        return None
    try:
        x1, y1, x2, y2 = [float(v) for v in raw_box]
    except (TypeError, ValueError):
        return None
    if any(not math.isfinite(v) for v in (x1, y1, x2, y2)):
        return None
    if x2 <= x1 or y2 <= y1:
        return None
    # Detect 0..1, 0..1000 normalized vs pixel space
    mx = max(x1, y1, x2, y2)
    if mx <= 1.05:
        x1, x2 = x1 * width, x2 * width
        y1, y2 = y1 * height, y2 * height
    elif mx <= 1000.5 and (width != 1000 or height != 1000):
        # Qwen3-VL / Qwen2.5-VL standard 0..1000 normalized coordinates
        x1, x2 = x1 * width / 1000.0, x2 * width / 1000.0
        y1, y2 = y1 * height / 1000.0, y2 * height / 1000.0
    x1 = float(np.clip(x1, 0.0, width - 1.0))
    x2 = float(np.clip(x2, 1.0, float(width)))
    y1 = float(np.clip(y1, 0.0, height - 1.0))
    y2 = float(np.clip(y2, 1.0, float(height)))
    if (x2 - x1) < 12.0 or (y2 - y1) < 12.0:
        return None
    return (x1, y1, x2, y2)


def parse_qwen_grounding_json(
    raw_text: str,
    width: int,
    height: int,
) -> dict[str, Any]:
    """Parse Qwen3-VL JSON response into validated pixel boxes and boot orientation metadata."""
    text = str(raw_text or "").strip()
    m = _JSON_RE.search(text)
    if not m:
        return {"parsed": False, "parts": {}, "boot_orientation": {}, "costume_notes": "", "raw": text[:400]}
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {"parsed": False, "parts": {}, "boot_orientation": {}, "costume_notes": "", "raw": text[:400]}

    raw_parts = data.get("parts") if isinstance(data.get("parts"), dict) else {}
    parts_px: dict[str, tuple[float, float, float, float]] = {}
    for pname in WHOLE_PARTS:
        box = _norm_box_to_pixels(raw_parts.get(pname), width, height)
        if box is not None:
            parts_px[pname] = box

    boot = data.get("boot_orientation") if isinstance(data.get("boot_orientation"), dict) else {}
    return {
        "parsed": True,
        "parts": parts_px,
        "boot_orientation": {
            "screen_left_boot": str(boot.get("screen_left_boot") or "").strip().lower(),
            "screen_right_boot": str(boot.get("screen_right_boot") or "").strip().lower(),
            "both_facing_right": bool(boot.get("both_facing_right", False)),
        },
        "costume_notes": str(data.get("costume_notes") or "").strip(),
    }


def _lerp(a: tuple[float, float], b: tuple[float, float], t: float) -> tuple[float, float]:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _pad_box(pts: list[tuple[float, float]], pad_x: float, pad_y: float, w: int, h: int) -> tuple[float, float, float, float]:
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (
        float(np.clip(min(xs) - pad_x, 0.0, w - 2.0)),
        float(np.clip(min(ys) - pad_y, 0.0, h - 2.0)),
        float(np.clip(max(xs) + pad_x, 2.0, float(w))),
        float(np.clip(max(ys) + pad_y, 2.0, float(h))),
    )


def _validate_or_blend_box(
    qwen_box: tuple[float, float, float, float] | None,
    kp_box: tuple[float, float, float, float],
    required_pts: list[tuple[float, float]],
    w: int,
    h: int,
) -> tuple[float, float, float, float]:
    """Use Qwen's semantic box when it agrees with skeleton keypoints; expand safely if slightly tight."""
    if qwen_box is None:
        return kp_box
    qx1, qy1, qx2, qy2 = qwen_box
    kx1, ky1, kx2, ky2 = kp_box
    # Reject hallucinated box if it misses the center of the skeleton limb completely
    cx = sum(p[0] for p in required_pts) / len(required_pts)
    cy = sum(p[1] for p in required_pts) / len(required_pts)
    margin_x = max(24.0, 0.25 * (kx2 - kx1))
    margin_y = max(24.0, 0.25 * (ky2 - ky1))
    if not (qx1 - margin_x <= cx <= qx2 + margin_x and qy1 - margin_y <= cy <= qy2 + margin_y):
        return kp_box
    # Reject wildly oversized boxes (> 2.2x skeleton box width or height)
    if (qx2 - qx1) > max(260.0, 2.3 * (kx2 - kx1)) or (qy2 - qy1) > max(260.0, 2.3 * (ky2 - ky1)):
        return kp_box
    # Union slightly with required skeleton points so SAM 2 never clips fingertips/boots/pauldrons
    rx1 = min(qx1, min(p[0] for p in required_pts) - 10.0)
    ry1 = min(qy1, min(p[1] for p in required_pts) - 10.0)
    rx2 = max(qx2, max(p[0] for p in required_pts) + 10.0)
    ry2 = max(qy2, max(p[1] for p in required_pts) + 10.0)
    return (
        float(np.clip(rx1, 0.0, w - 2.0)),
        float(np.clip(ry1, 0.0, h - 2.0)),
        float(np.clip(rx2, 2.0, float(w))),
        float(np.clip(ry2, 2.0, float(h))),
    )


def build_sam2_part_prompts(
    keypoints: dict[str, Any],
    qwen_grounding: dict[str, Any] | None,
    image_size: tuple[int, int],
    *,
    stylized_chibi: bool = False,
) -> dict[str, dict[str, Any]]:
    """Build per-part SAM 2 prompts (box + positive points + negative points) for all 6 whole limbs."""
    w, h = image_size
    p = {k: (float(v[0]), float(v[1])) for k, v in keypoints.items()}
    sh_mid = _lerp(p["left_shoulder"], p["right_shoulder"], 0.5)
    hip_mid = _lerp(p["left_hip"], p["right_hip"], 0.5)
    torso_len = max(40.0, math.dist(sh_mid, hip_mid))
    sh_w = max(30.0, abs(p["left_shoulder"][0] - p["right_shoulder"][0]))

    chest_c = _lerp(sh_mid, hip_mid, 0.30)
    belly_c = _lerp(sh_mid, hip_mid, 0.68)
    waist_c = _lerp(sh_mid, hip_mid, 0.88)
    head_c = _lerp(p["nose"], _lerp(p["left_ear"], p["right_ear"], 0.5), 0.45)

    q_parts = (qwen_grounding or {}).get("parts") or {}
    limb_pad = 0.42 * sh_w if stylized_chibi else 0.30 * sh_w

    # 1. Head
    head_pts = [p["nose"], p["left_eye"], p["right_eye"], p["left_ear"], p["right_ear"], head_c]
    head_kp_box = _pad_box(head_pts, 0.50 * sh_w, 0.42 * torso_len, w, h)
    head_box = _validate_or_blend_box(q_parts.get("head"), head_kp_box, [p["nose"], head_c], w, h)

    # 2. Torso
    torso_pts = [p["left_shoulder"], p["right_shoulder"], p["left_hip"], p["right_hip"], chest_c, belly_c]
    torso_kp_box = _pad_box(torso_pts, 0.20 * sh_w, 0.16 * torso_len, w, h)
    torso_box = _validate_or_blend_box(q_parts.get("torso"), torso_kp_box, [chest_c, belly_c], w, h)

    # 3. Near arm (arm_r, screen-left)
    ar_pts = [p["right_shoulder"], p["right_elbow"], p["right_wrist"]]
    ar_kp_box = _pad_box(ar_pts, limb_pad, limb_pad * 1.15, w, h)
    ar_box = _validate_or_blend_box(q_parts.get("arm_r"), ar_kp_box, ar_pts, w, h)

    # 4. Far arm (arm_l, screen-right)
    al_pts = [p["left_shoulder"], p["left_elbow"], p["left_wrist"]]
    al_kp_box = _pad_box(al_pts, limb_pad, limb_pad, w, h)
    al_box = _validate_or_blend_box(q_parts.get("arm_l"), al_kp_box, al_pts, w, h)

    # 5. Near leg (leg_r, screen-left)
    lr_pts = [p["right_hip"], p["right_knee"], p["right_ankle"]]
    lr_kp_box = _pad_box(lr_pts, limb_pad * 1.15, 0.35 * torso_len, w, h)
    lr_box = _validate_or_blend_box(q_parts.get("leg_r"), lr_kp_box, lr_pts, w, h)

    # 6. Far leg (leg_l, screen-right)
    ll_pts = [p["left_hip"], p["left_knee"], p["left_ankle"]]
    ll_kp_box = _pad_box(ll_pts, limb_pad * 1.15, 0.35 * torso_len, w, h)
    ll_box = _validate_or_blend_box(q_parts.get("leg_l"), ll_kp_box, ll_pts, w, h)

    return {
        "head": {
            "box": head_box,
            "pos_points": [head_c, p["nose"], _lerp(p["left_eye"], p["right_eye"], 0.5)],
            "neg_points": [chest_c, p["right_shoulder"], p["left_shoulder"], belly_c],
        },
        "torso": {
            "box": torso_box,
            "pos_points": [chest_c, belly_c, waist_c],
            "neg_points": [head_c, p["right_elbow"], p["left_elbow"], p["right_knee"], p["left_knee"]],
        },
        "arm_r": {
            "box": ar_box,
            "pos_points": [
                p["right_shoulder"],
                _lerp(p["right_shoulder"], p["right_elbow"], 0.5),
                p["right_elbow"],
                _lerp(p["right_elbow"], p["right_wrist"], 0.5),
                p["right_wrist"],
            ],
            "neg_points": [chest_c, belly_c, head_c, p["left_shoulder"], p["right_hip"]],
        },
        "arm_l": {
            "box": al_box,
            "pos_points": [
                _lerp(p["left_shoulder"], p["left_elbow"], 0.55),
                p["left_elbow"],
                _lerp(p["left_elbow"], p["left_wrist"], 0.5),
                p["left_wrist"],
            ],
            "neg_points": [chest_c, belly_c, head_c, p["right_shoulder"], p["left_hip"]],
        },
        "leg_r": {
            "box": lr_box,
            "pos_points": [
                _lerp(p["right_hip"], p["right_knee"], 0.55),
                p["right_knee"],
                _lerp(p["right_knee"], p["right_ankle"], 0.5),
                p["right_ankle"],
            ],
            "neg_points": [chest_c, waist_c, p["left_knee"], p["left_ankle"], p["right_wrist"]],
        },
        "leg_l": {
            "box": ll_box,
            "pos_points": [
                _lerp(p["left_hip"], p["left_knee"], 0.55),
                p["left_knee"],
                _lerp(p["left_knee"], p["left_ankle"], 0.5),
                p["left_ankle"],
            ],
            "neg_points": [chest_c, waist_c, p["right_knee"], p["right_ankle"], p["left_wrist"]],
        },
    }


def fuse_sam2_masks_to_owners(
    alpha: np.ndarray,
    sam2_probs: dict[str, np.ndarray],
    fallback_owners: np.ndarray,
    order: tuple[str, ...],
    *,
    prior_weight: float = 0.22,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Fuse per-part SAM 2.1 soft probability maps with geometric fallback into a clean 6-part owner map.

    Every foreground pixel (`alpha > 0`) is assigned to a single connected part following real
    painted clothing/armor edges from SAM 2.1, while `prior_weight` prevents SAM 2 from accidentally
    swapping left/right limbs or stealing the entire body into one layer.
    """
    h, w = alpha.shape
    fg = alpha > 0
    num_parts = len(order)
    score = np.full((num_parts, h, w), -10.0, dtype=np.float32)

    valid_parts = 0
    coverage_report: dict[str, int] = {}
    for idx, pname in enumerate(order):
        prob = sam2_probs.get(pname)
        prior = (fallback_owners == idx).astype(np.float32)
        if prob is not None and prob.shape == (h, w):
            p_arr = np.clip(prob.astype(np.float32), 0.0, 1.0)
            # Guard against degenerate SAM 2 mask covering >75% of the entire character
            fg_ratio = float(((p_arr >= 0.5) & fg).sum()) / max(1, int(fg.sum()))
            if 0.01 <= fg_ratio <= 0.68:
                valid_parts += 1
                # Smooth spatial prior gently near fallback boundary so SAM 2 wins real cloth edges
                # while keeping left/right anatomy unambiguous.
                soft_prior = ndi.gaussian_filter(prior, sigma=18.0)
                score[idx] = p_arr + prior_weight * soft_prior
                coverage_report[pname] = int(((p_arr >= 0.5) & fg).sum())
                continue
        # Fallback to pure geometric prior for this part if SAM 2 mask was degenerate
        score[idx] = prior * 0.85

    owner = np.full((h, w), -1, dtype=np.int8)
    best_idx = np.argmax(score, axis=0).astype(np.int8)
    best_val = np.max(score, axis=0)

    # Assign confident pixels first, then fill any unconfident fringe pixels by nearest owner
    confident = fg & (best_val >= 0.25)
    owner[confident] = best_idx[confident]
    unresolved = fg & ~confident
    if unresolved.any():
        if confident.any():
            nearest = ndi.distance_transform_edt(~confident, return_distances=False, return_indices=True)
            owner[unresolved] = owner[tuple(nearest[:, unresolved])]
        else:
            owner[unresolved] = fallback_owners[unresolved]

    # Connected-component cleanup: keep each part's main body, reassign stray islands to nearest neighbor
    detached = np.zeros((h, w), dtype=bool)
    for idx in range(num_parts):
        region = (owner == idx) & (alpha >= 16)
        if not region.any():
            # Ensure no part goes empty — restore from fallback
            restore = fallback_owners == idx
            owner[restore] = idx
            region = (owner == idx) & (alpha >= 16)
        labels, count = ndi.label(region, structure=np.ones((3, 3)))
        if count > 1:
            sizes = np.bincount(labels.ravel())[1:]
            main = int(np.argmax(sizes)) + 1
            detached |= (labels > 0) & (labels != main)
    if detached.any():
        excluded = detached | (owner < 0) | (alpha < 16)
        if (~excluded).any():
            nearest = ndi.distance_transform_edt(excluded, return_distances=False, return_indices=True)
            owner[detached] = owner[tuple(nearest[:, detached])]

    return owner, {
        "sam2_valid_parts": valid_parts,
        "sam2_total_parts": num_parts,
        "part_mask_px": coverage_report,
    }
