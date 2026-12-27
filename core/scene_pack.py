"""Pixel-space stage export. Bounds use half-open intervals and a top-left origin."""

import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi

from . import manifest_store as store
from .rig_formats import layered_psd, read_psd_layers

PLANES = (("bg_far", .15), ("midground", .55), ("walkable_ground", 1.), ("fg_props", 1.30))


def make_layout(spec: dict, size: tuple[int, int]) -> dict:
    w, h = size
    top, bottom = spec["walkable_top_ratio"], spec["walkable_bottom_ratio"]
    if not 0 <= top < bottom <= 1 or min(w, h) < 16:
        raise ValueError("invalid stage dimensions or band")
    y0, y1 = round(top*h), round(bottom*h)
    # Keep exactly legal ratios legal when quantizing to whole pixel rows.
    if .22 <= round(bottom-top, 6) <= .36:
        depth = min(math.floor(.36*h), max(math.ceil(.22*h), y1-y0))
        y0 = min(y0, h-depth)
        y1 = y0+depth
    view = round(.72*w)
    layers = [dict(name=name, path=f"{i:02d}_{name}.png", z_order=i,
                   parallax_x=speed, parallax_y=0) for i, (name, speed) in enumerate(PLANES)]
    return dict(
        schema_version="1.0", scene_id=spec["scene_id"], camera_mode=spec["camera_mode"],
        coordinates="pixels from top left, y down, right and bottom edges exclusive",
        canvas=dict(width=w, height=h), viewport=dict(width=view, height=h),
        camera_dx_limit=math.floor((w-view)/2/max(speed for _, speed in PLANES)),
        walkable_band=dict(top_y=y0, bottom_y=y1),
        walkable_polygon=[[0, y0], [w, y0], [w, y1], [0, y1]],
        layers=layers, character_height_ratio=.37, character_before="fg_props",
        spawn=dict(x=round(.25*w), y=(y0+y1)//2),
    )


def _ground_risk(band):
    """Look for local texture spikes and persistent sharp cross-lane cuts.

    A texture check cannot identify every painted obstacle. The scene review
    separately inspects scale, perspective, NPCs and semantic obstructions.
    """
    gray = np.asarray(band.convert("L"), dtype=np.int16)
    dx = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
    dy = np.abs(np.diff(gray, axis=0, prepend=gray[:1]))
    patch = max(5, round(band.height/4))
    density = ndi.uniform_filter((np.maximum(dx, dy) >= 54).astype(np.float32), patch)
    return float(density.max()), float((dx >= 88).mean(axis=0).max())


def playability_gate(layers: list[Image.Image], layout: dict) -> dict:
    """Validate export planes, rather than inferring alpha from the composite."""
    issues, metrics = [], {}
    w, h = layout["canvas"]["width"], layout["canvas"]["height"]
    band = layout["walkable_band"]
    top, bottom = band["top_y"], band["bottom_y"]
    if len(layers) != len(PLANES):
        issues.append("layer_count")
    if any(layer.size != (w, h) for layer in layers):
        issues.append("layer_size")
    if any(layer.mode != "RGBA" for layer in layers):
        issues.append("missing_rgba")
    if not 0 <= top < bottom <= h or not .22 <= (bottom-top)/h <= .36:
        issues.append("band_height")
    if issues:
        return dict(passed=False, issues=issues, metrics=metrics)

    far, mid, floor, fg = [np.asarray(layer.getchannel("A")) for layer in layers]
    metrics["alpha_coverage"] = {
        name: round(float((alpha >= 8).mean()), 6)
        for (name, _), alpha in zip(PLANES, (far, mid, floor, fg))
    }
    if far.min() != 255:
        issues.append("backdrop_hole")
    if not .04 <= (mid >= 128).mean() <= .85:
        issues.append("midground_coverage")
    sky = float((mid[:max(1, round(.06*h))] >= 8).mean())
    if sky > .01:
        issues.append("sky_residue")

    # Allow a narrow blended seam, never a broken floor below the seam.
    seam = round(.02*h)
    gaps = int((floor[top+seam:] < 250).sum())
    if gaps:
        issues.append("ground_gap")
    if (floor[:max(0, top-seam)] >= 128).any():
        issues.append("ground_above_band")
    density, cut = _ground_risk(layers[2].crop((0, top, w, bottom)))
    if density > .20 or cut > .75:
        issues.append("ground_obstacle_risk")

    visible = fg >= 8
    cover = float(visible[top:bottom].mean())
    if cover > .18:
        issues.append("foreground_blocks_lane")
    if not (fg >= 128).any() or visible.mean() > .40:
        issues.append("foreground_coverage")
    # Detect broad translucent residue or a flat neutral plate, not the thin
    # anti-aliased contours and small gray metal details of individual props.
    haze = float((visible & (fg < 128)).mean())
    rgb = np.asarray(layers[3])[:, :, :3]
    neutral = visible & (np.ptp(rgb, axis=2) <= 10)
    counts = np.bincount(rgb[:, :, 0][neutral], minlength=256)
    flat_gray = int(np.convolve(counts, np.ones(5, dtype=int), mode="valid").max())/(w*h)
    if haze > .04 or flat_gray > .035:
        issues.append("foreground_matte")

    metrics.update(band_height_ratio=round((bottom-top)/h, 6), sky_residue=round(sky, 6),
                   ground_gap_pixels=gaps, peak_edge_density=round(density, 6),
                   vertical_cut_ratio=round(cut, 6), foreground_occlusion=round(cover, 6),
                   foreground_haze=round(haze, 6), flat_gray_ratio=round(flat_gray, 6))
    return dict(passed=not issues, issues=issues, metrics=metrics)


def _font(size, mono=False):
    fonts = ("consolab.ttf", "DejaVuSansMono-Bold.ttf") if mono else ("arialbd.ttf", "DejaVuSans-Bold.ttf")
    for font in fonts:
        try:
            return ImageFont.truetype(font, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def _checker(plate, size):
    tile = plate.resize(size, Image.Resampling.LANCZOS)
    y, x = np.ogrid[:size[1], :size[0]]
    checks = Image.fromarray(np.where((x//18+y//18)%2, 170, 200).astype(np.uint8)).convert("RGB")
    checks.paste(tile, mask=tile.getchannel("A"))
    return checks


def preview_exploded(layers, composite, layout):
    """Four front elevations at identical scale and their stacked collision view."""
    ink, mint, paper, accent = "#0c2229", "#72d9bf", "#f7f2df", "#ff955f"
    margin, gap, width = 52, 52, 1600
    cell = (width-gap)//2
    h = round(width*composite.height/composite.width)
    plate_h = round(cell*composite.height/composite.width)
    y = 148
    board = Image.new("RGB", (width+margin*2, y+h+2*(plate_h+92)+margin), ink)
    d = ImageDraw.Draw(board)
    label, note, title = _font(31), _font(25, True), _font(56)
    left, right = margin, margin+width
    d.text((left, 44), "PARALLAX   /   STAGE  LAYERS", mint, note, anchor="lm")
    d.text((right, 44), layout["scene_id"][:56], mint, note, anchor="rm")
    d.text((left, 97), "Walkable corridor", paper, title, anchor="lm")
    band = layout["walkable_band"]
    depth = (band["bottom_y"]-band["top_y"])/composite.height
    d.text((right, 101), f"{composite.width} x {composite.height}     /     BAND  {depth:.1%} H",
           paper, note, anchor="rm")

    board.paste(composite.resize((width, h), Image.Resampling.LANCZOS), (left, y))
    y0, y1 = [y+round(band[key]*h/composite.height) for key in ("top_y", "bottom_y")]
    green = "#52ff99"
    ImageDraw.Draw(board, "RGBA").rectangle((left, y0, right-1, y1-1), (0, 255, 95, 28),
                                            outline=green, width=4)
    for pos, text in ((y0, f"Y  {band['top_y']}"), (y1, f"Y  {band['bottom_y']}")):
        d.rectangle((left, pos-19, left+123, pos+19), green)
        d.text((left+12, pos), text, ink, note, anchor="lm")

    names = ("Far background", "Midground", "Walkable ground", "Foreground props")
    for i, (layer, meta, name) in enumerate(zip(layers, layout["layers"], names, strict=True)):
        x = left+(i%2)*(cell+gap)
        yy = y+h+92+(i//2)*(plate_h+92)
        d.text((x, yy-39), f"{i:02d}", accent, _font(31, True), anchor="lm")
        d.text((x+58, yy-39), name, paper, label, anchor="lm")
        d.text((x+cell, yy-39), f"PARALLAX X  {meta['parallax_x']:.2f}", mint, note, anchor="rm")
        board.paste(_checker(layer, (cell, plate_h)), (x, yy))
    return board


def _json(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")


def pack_scene(directory: Path, spec: dict, layers: list[Image.Image]) -> dict:
    """Write editable plates and a PSD, then publish the check result last."""
    if len(layers) != len(PLANES):
        raise ValueError("expected four scene planes")
    size = layers[0].size
    layout = make_layout(spec, size)
    report = playability_gate(layers, layout)
    if not report["metrics"]:
        raise ValueError(", ".join(report["issues"]))
    composite = Image.new("RGBA", size)
    parts = {}
    for meta, image in zip(layout["layers"], layers, strict=True):
        name = meta["name"]
        parts[name] = SimpleNamespace(name=name, image=image, x=0, y=0)
        composite.alpha_composite(image)
    psd = layered_psd(size, parts)
    for part, (name, x, y, image) in zip(parts.values(), read_psd_layers(psd), strict=True):
        if (name, x, y, image.size) != (part.name, 0, 0, size) or image.tobytes() != part.image.tobytes():
            raise ValueError("scene PSD failed lossless verification")

    exploded = preview_exploded(layers, composite, layout)
    files = {meta["path"]: store._png(image, {})
             for meta, image in zip(layout["layers"], layers, strict=True)}
    files.update({"scene_layers.psd": psd, "level_layout.json": _json(layout),
                  "composite.png": store._png(composite, {}),
                  "preview_exploded.png": store._png(exploded, {})})
    report["files"] = [*files, "playability.json"]
    files["playability.json"] = _json(report)
    for name, blob in files.items():
        store._atomic_write(store._inside(Path(directory), name), blob)
    return report
