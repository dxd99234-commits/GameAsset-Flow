"""Small, uniform scale corrections for orthographic three-view sheets on light paper."""

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage as ndi


def _bounds(panel, mask_panel: np.ndarray | None = None):
    """Return exclusive bounds of one tall, isolated silhouette, or None."""
    w, h = panel.size
    if mask_panel is not None:
        mask = ndi.binary_closing(np.asarray(mask_panel, dtype=np.float32) > 0.35, structure=np.ones((9, 9)))
    else:
        mask = np.asarray(panel).max(axis=2) < 180
    labels, _ = ndi.label(mask, structure=np.ones((3, 3)))
    tall = [(y, x) for y, x in ndi.find_objects(labels) if y.stop-y.start > h*.35]
    if len(tall) != 1:
        return None
    y, x = tall[0]
    min_margin = 2 if mask_panel is not None else max(3, round(h*.012))
    if (min(x.start, y.start, w-x.stop, h-y.stop) < min_margin
            or y.stop-y.start < h*.50 or x.stop-x.start < w*.10):
        return None
    return x.start, y.start, x.stop, y.stop


def _bg_color(panel: Image.Image) -> tuple[int, int, int]:
    arr = np.asarray(panel.convert("RGB"), dtype=np.uint8)
    border = np.concatenate([arr[0, :, :], arr[-1, :, :], arr[:, 0, :], arr[:, -1, :]], axis=0)
    med = np.median(border, axis=0)
    return int(med[0]), int(med[1]), int(med[2])


def _fit(panel, bounds, top, height, fillcolor="white"):
    x0, y0, x1, y1 = bounds
    if y0 == top and y1-y0 == height:
        return panel
    cx = (x0+x1)/2
    ratio = (y1-y0)/height
    # Preserve paper at the joins. The only scale applied to the character is uniform.
    margin = min(x0, y0, panel.width-x1, panel.height-y1, top, panel.height-top-height)
    feather = max(1, margin//5)
    pad = max(2*feather, round((x1-x0)*abs(1-1/ratio)/2)+2)
    mask = Image.new("L", panel.size)
    ImageDraw.Draw(mask).rectangle((x0-pad, min(y0, top)-pad,
                                    x1+pad, max(y1, top+height)+pad), 255)
    mask = mask.filter(ImageFilter.GaussianBlur(feather))
    transformed = panel.transform(panel.size, Image.Transform.AFFINE,
                                  (ratio, 0, cx*(1-ratio), 0, ratio, y0-top*ratio),
                                  Image.Resampling.BICUBIC, fillcolor=fillcolor)
    return Image.composite(transformed, panel, mask)


def align_three_views(
    image: Image.Image,
    *,
    foreground_mask: np.ndarray | None = None,
    max_scale_diff: float = 1.06,
    max_sole_ratio: float = 0.06,
) -> tuple[Image.Image, dict]:
    """Align the bounds of three equal panels. Optionally accepts a BiRefNet HxW foreground mask."""
    w, h = image.size
    if image.mode != "RGB" or w % 3:
        return image, {"aligned": False, "reason": "expected_three_equal_rgb_panels"}
    pw = w // 3
    panels = [image.crop((i*pw, 0, (i+1)*pw, h)) for i in range(3)]
    mask_panels: list[np.ndarray | None] = [None, None, None]
    if foreground_mask is not None:
        m = np.asarray(foreground_mask, dtype=np.float32)
        if m.ndim == 3 and m.shape[0] == 1:
            m = m[0]
        if m.shape == (h, w):
            mask_panels = [m[:, i*pw:(i+1)*pw] for i in range(3)]
    bounds = [_bounds(panel, mp) for panel, mp in zip(panels, mask_panels, strict=True)]
    if not all(bounds):
        return image, {"aligned": False, "reason": "ambiguous_or_clipped_silhouette"}
    heights = [b[3]-b[1] for b in bounds]
    report = dict(aligned=False, heights_px=heights, soles_y=[b[3]-1 for b in bounds])
    if max(heights) > max_scale_diff*min(heights) or np.ptp(report["soles_y"]) > h*max_sole_ratio:
        return image, dict(report, reason="large_scale_or_baseline_difference")
    height = sorted(heights)[1]
    top = sorted(report["soles_y"])[1]+1-height
    min_top_margin = 2 if foreground_mask is not None else max(3, round(h*.012))
    if min(top, h-height-top) < min_top_margin:
        return image, dict(report, reason="insufficient_margin")
    result = image.copy()
    bg = _bg_color(image) if foreground_mask is not None else "white"
    for i, (panel, box, mp) in enumerate(zip(panels, bounds, mask_panels, strict=True)):
        corrected = _fit(panel, box, top, height, fillcolor=bg)
        if mp is None:
            check = _bounds(corrected)
            if not check or (check[1], check[3]) != (top, top+height):
                return image, dict(report, reason="post_check_failed")
        result.paste(corrected, (i*pw, 0))
    extra = {"mask_assisted": True} if foreground_mask is not None else {}
    return result, dict(
        report,
        aligned=True,
        height_px=height,
        top_y=top,
        sole_y=top+height-1,
        **extra,
    )


def draw_alignment_guides(sheet: Image.Image, report: dict) -> Image.Image:
    """Draw hairline/baseline horizontal guides and panel dividers onto a copy of the 3-view sheet."""
    out = sheet.convert("RGB").copy()
    draw = ImageDraw.Draw(out)
    w, h = out.size
    pw = w // 3
    for x in (pw, pw * 2):
        draw.line([(x, 0), (x, h)], fill=(120, 140, 165), width=2)
    if report.get("aligned"):
        top_y = int(report["top_y"])
        sole_y = int(report["sole_y"])
        mid_y = (top_y + sole_y) // 2
        draw.line([(0, top_y), (w, top_y)], fill=(52, 211, 153), width=3)
        draw.line([(0, sole_y), (w, sole_y)], fill=(56, 189, 248), width=3)
        for x in range(0, w, 18):
            draw.line([(x, mid_y), (min(w, x + 9), mid_y)], fill=(148, 163, 184), width=1)
    return out


def split_three_views(sheet: Image.Image) -> dict[str, Image.Image]:
    """Split a 3-panel turnaround sheet into standalone front / side / back views."""
    w, h = sheet.size
    pw = w // 3
    return {
        "front": sheet.crop((0, 0, pw, h)),
        "side": sheet.crop((pw, 0, pw * 2, h)),
        "back": sheet.crop((pw * 2, 0, pw * 3, h)),
    }
