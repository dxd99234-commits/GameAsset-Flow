"""Built-in 3D clay pose-mannequin templates and automatic rear-boot parallelization.

Pure CPU module (Pillow + NumPy only; zero torch/comfy/transformers imports).
Solves Krea 2's anatomical prior conflict in 2D side-scroller 3/4 character generation:
  1. Supplies gender-neutral, style-neutral 3D-shaded clay mannequin pose templates
     (adult 896x1344 and chibi 1024x1024) for latent Img2Img pose-guided generation.
  2. When a generated 3/4 character passes torso/arm/leg separation and has a crisp
     right-pointing screen-right front boot, `align_rear_boot_parallel_right` seamlessly
     aligns a forward/left-splayed rear boot to match the front boot's exact style,
     ankle width, horizontal ground line, and right-facing side-profile orientation.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from . import character_rig

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = REPO_ROOT / "assets" / "pose_templates"

TEMPLATE_MAP: dict[tuple[str, bool], str] = {
    ("three_quarter_right", False): "mannequin_normal_3q_right.png",
    ("three_quarter_right", True): "mannequin_chibi_3q_right.png",
    ("front_apose", False): "mannequin_normal_front.png",
    ("front_apose", True): "mannequin_normal_front.png",
}

DEFAULT_POSE_GUIDE_DENOISE = 0.70


def resolve_pose_template(
    rig_view: str,
    *,
    stylized_chibi: bool = False,
    templates_dir: Path | None = None,
) -> Path | None:
    """Return the built-in clay mannequin PNG path for `(rig_view, stylized_chibi)` if available."""
    base = Path(templates_dir) if templates_dir is not None else TEMPLATES_DIR
    fname = TEMPLATE_MAP.get((str(rig_view), bool(stylized_chibi)))
    if not fname:
        return None
    candidate = base / fname
    if candidate.is_file():
        return candidate
    return None


def load_pose_template_rgb(
    rig_view: str,
    *,
    stylized_chibi: bool = False,
    target_size: tuple[int, int] | None = None,
    templates_dir: Path | None = None,
) -> tuple[Image.Image | None, Path | None]:
    """Load the matching 3D clay pose template as RGB, optionally resized to `target_size`."""
    path = resolve_pose_template(rig_view, stylized_chibi=stylized_chibi, templates_dir=templates_dir)
    if path is None:
        return None, None
    img = Image.open(path).convert("RGB")
    if target_size is not None and img.size != tuple(target_size):
        img = img.resize(tuple(target_size), Image.Resampling.LANCZOS)
    return img, path


def align_rear_boot_parallel_right(
    rgba: Image.Image,
    points: dict[str, tuple[float, float, float]],
) -> tuple[Image.Image, dict]:
    """Seamlessly align the screen-left rear boot to match the screen-right front boot's
    right-pointing side-profile orientation, ankle width, shin lighting, and ground line.

    Uses convex smoothstep blending across the shin seam so alpha stays 255 (zero
    translucent band or halo) and preserves the character's exact art style and outlines.
    """
    w, h = rgba.size
    arr = np.asarray(rgba.convert("RGBA"), dtype=np.uint8)
    alpha_mask = arr[..., 3] >= 8
    labels, tags, start = character_rig._leg_regions(alpha_mask, points)
    l_tag, r_tag = tags  # left = screen-right front leg, right = screen-left rear leg
    if l_tag == 0 or r_tag == 0 or l_tag == r_tag:
        return rgba, {"applied": False, "reason": "legs_not_separable"}

    l_an = np.array(points["left_ankle"][:2], dtype=np.float64)
    r_an = np.array(points["right_ankle"][:2], dtype=np.float64)
    l_kn = np.array(points["left_knee"][:2], dtype=np.float64)
    r_kn = np.array(points["right_knee"][:2], dtype=np.float64)

    front_leg = np.zeros((h, w), dtype=bool)
    front_leg[start:] = labels == l_tag
    rear_leg = np.zeros((h, w), dtype=bool)
    rear_leg[start:] = labels == r_tag

    f_ys, _ = np.nonzero(front_leg)
    r_ys, _ = np.nonzero(rear_leg)
    if f_ys.size == 0 or r_ys.size == 0:
        return rgba, {"applied": False, "reason": "empty_leg_mask"}

    target_sole_y = float(max(f_ys.max(), r_ys.max()))
    l_shin_len = max(36.0, float(l_an[1] - l_kn[1]))
    r_shin_len = max(36.0, float(r_an[1] - r_kn[1]))

    src_y0 = max(0, int(round(l_an[1] - 0.24 * l_shin_len)))
    dst_y0 = max(0, int(round(r_an[1] - 0.24 * r_shin_len)))

    src_mask = front_leg.copy()
    src_mask[:src_y0, :] = False
    sy, sx = np.nonzero(src_mask)
    if sy.size == 0:
        return rgba, {"applied": False, "reason": "empty_front_boot"}
    bx0, bx1 = int(sx.min()), int(sx.max()) + 1
    by0, by1 = int(sy.min()), int(sy.max()) + 1

    boot_patch = np.zeros((by1 - by0, bx1 - bx0, 4), dtype=np.float32)
    pm = src_mask[by0:by1, bx0:bx1]
    boot_patch[pm] = arr[by0:by1, bx0:bx1][pm].astype(np.float32)

    band = max(4, int(round(0.05 * l_shin_len)))
    src_band_xs = np.nonzero(front_leg[src_y0 : min(h, src_y0 + band), :])[1]
    dst_band_xs = np.nonzero(rear_leg[dst_y0 : min(h, dst_y0 + band), :])[1]
    src_cx = float(np.median(src_band_xs)) if src_band_xs.size else float(l_an[0])
    dst_cx = float(np.median(dst_band_xs)) if dst_band_xs.size else float(r_an[0])
    src_w = (
        float(np.percentile(src_band_xs, 95) - np.percentile(src_band_xs, 5))
        if src_band_xs.size > 10
        else 60.0
    )
    dst_w = (
        float(np.percentile(dst_band_xs, 95) - np.percentile(dst_band_xs, 5))
        if dst_band_xs.size > 10
        else src_w
    )
    scale_x = float(np.clip(dst_w / max(src_w, 12.0), 0.85, 1.18))

    src_h = float(by1 - by0)
    dst_h = max(24.0, float(target_sole_y - dst_y0 + 1))
    scale_y = float(np.clip(dst_h / max(src_h, 18.0), 0.88, 1.15))

    new_w = max(8, int(round((bx1 - bx0) * scale_x)))
    new_h = max(8, int(round((by1 - by0) * scale_y)))
    boot_pil = Image.fromarray(np.clip(boot_patch, 0, 255).astype(np.uint8), mode="RGBA").resize(
        (new_w, new_h), Image.Resampling.LANCZOS
    )
    boot_rs = np.asarray(boot_pil, dtype=np.float32)

    # Softly harmonize boot luminance with the rear shin above the seam
    src_top = arr[src_y0 : min(h, src_y0 + band * 2), :][front_leg[src_y0 : min(h, src_y0 + band * 2), :]]
    dst_top = arr[max(0, dst_y0 - band * 2) : dst_y0 + band, :][
        rear_leg[max(0, dst_y0 - band * 2) : dst_y0 + band, :]
    ]
    if src_top.shape[0] > 20 and dst_top.shape[0] > 20:
        src_med = np.median(src_top[:, :3].astype(np.float32), axis=0)
        dst_med = np.median(dst_top[:, :3].astype(np.float32), axis=0)
        gain = np.clip((dst_med + 12.0) / (src_med + 12.0), 0.82, 1.18)
        blend_gain = 0.5 + 0.5 * gain
        boot_rs[..., :3] = np.clip(boot_rs[..., :3] * blend_gain[None, None, :], 0.0, 255.0)

    anchor_local_x = (src_cx - bx0) * scale_x
    paste_x = int(round(dst_cx - anchor_local_x))
    paste_y = int(round(target_sole_y - new_h + 1))

    patch_full = np.zeros((h, w, 4), dtype=np.float32)
    sx0 = max(0, -paste_x)
    sy0 = max(0, -paste_y)
    dx0 = max(0, paste_x)
    dy0 = max(0, paste_y)
    cw = min(new_w - sx0, w - dx0)
    ch = min(new_h - sy0, h - dy0)
    if cw <= 0 or ch <= 0:
        return rgba, {"applied": False, "reason": "out_of_bounds"}
    patch_full[dy0 : dy0 + ch, dx0 : dx0 + cw] = boot_rs[sy0 : sy0 + ch, sx0 : sx0 + cw]

    # Convex smoothstep blend across the seam band keeps alpha solid (zero translucent line!)
    feather = min(20, max(10, int(round(0.16 * new_h))))
    out = arr.astype(np.float32)
    p_a = patch_full[..., 3] > 2.0
    for y in range(max(0, paste_y), h):
        row_rear = rear_leg[y]
        row_patch = p_a[y]
        if not (np.any(row_rear) or np.any(row_patch)):
            continue
        if y < paste_y + feather:
            t = (y - paste_y) / float(max(1, feather))
            t = t * t * (3.0 - 2.0 * t)
            both = row_rear & row_patch
            only_rear = row_rear & (~row_patch)
            only_patch = (~row_rear) & row_patch
            if np.any(both):
                out[y, both] = (1.0 - t) * out[y, both] + t * patch_full[y, both]
            if np.any(only_rear):
                out[y, only_rear, 3] *= 1.0 - t
            if np.any(only_patch):
                out[y, only_patch, :3] = patch_full[y, only_patch, :3]
                out[y, only_patch, 3] = patch_full[y, only_patch, 3] * t
        else:
            if np.any(row_rear & (~row_patch)):
                out[y, row_rear & (~row_patch)] = 0.0
            if np.any(row_patch):
                out[y, row_patch] = patch_full[y, row_patch]

    aligned = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), mode="RGBA")
    return aligned, {
        "applied": True,
        "scale_x": round(scale_x, 3),
        "scale_y": round(scale_y, 3),
        "paste_xy": [paste_x, paste_y],
        "target_sole_y": round(target_sole_y, 1),
    }
