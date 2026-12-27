"""Replay an exported 2D walk between the ground and foreground in a bounded viewport."""

import json
import math
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import manifest_store as store, walk_cycle
from .scene_pack import PLANES

LAYERS = tuple(name for name, _ in PLANES)


def _read(root, path):
    return json.loads(store._inside(Path(root), path).read_text(encoding="utf8"))


def _sprites(root):
    skeleton = _read(root, "spine_skeleton.json")
    layout = _read(root, "parts.json")
    if "walk" not in skeleton.get("animations", {}):
        raise ValueError("character rig needs a walk track")
    png = {p["path"]: store._inside(Path(root), p["path"]).read_bytes()
           for p in layout["layers"]}
    return walk_cycle.rgba_frames(skeleton, layout, png)


def _size(data):
    return data["width"], data["height"]


def _scene(root):
    layout = _read(root, "level_layout.json")
    layers = sorted(layout["layers"], key=lambda layer: layer["z_order"])
    if tuple(layer["name"] for layer in layers) != LAYERS:
        raise ValueError("scene layer order does not match the four depth planes")
    images = {}
    for layer in layers:
        with Image.open(store._inside(Path(root), layer["path"])) as im:
            if im.size != _size(layout["canvas"]):
                raise ValueError("scene layer size differs from canvas")
            images[layer["name"]] = im.convert("RGBA")
    return layout, images


def camera_limit(layout):
    """Symmetric travel, in world pixels. The fastest plane runs out of margin first."""
    w, h = _size(layout["canvas"])
    vw, vh = _size(layout["viewport"])
    speed = max(abs(layer["parallax_x"]) for layer in layout["layers"])
    if not (0 < vw <= w and 0 < vh <= h and speed > 0):
        raise ValueError("invalid viewport or parallax")
    return math.floor((w-vw) / (2*speed))


def camera_offsets(layout, dx):
    """Left source pixel of each plane, in the original full-canvas PNG."""
    if abs(dx) > camera_limit(layout):
        raise ValueError("camera outside safe parallax range")
    margin = (layout["canvas"]["width"]-layout["viewport"]["width"])/2
    return {layer["name"]: round(margin+dx*layer["parallax_x"])
            for layer in layout["layers"]}


def _shadow(dest, sprite, left, floor):
    # Broad cast shadow plus a short, dark ellipse at each planted sole.
    w, h = sprite.size
    near_floor = np.asarray(sprite.getchannel("A"))[-max(1, round(.019*h)):] >= 32
    columns = np.flatnonzero(near_floor.any(axis=0))
    mask = Image.new("L", (w*2, h))
    pad = w//2
    draw = ImageDraw.Draw(mask)
    rx = max(.19*h, np.ptp(columns)*.72) if len(columns) else .19*h
    ry = .037*h
    draw.ellipse((w-rx, h/2-ry, w+rx, h/2+ry), fill=84)
    mask = mask.filter(ImageFilter.GaussianBlur(.021*h))
    if len(columns):
        sole = Image.new("L", mask.size)
        draw = ImageDraw.Draw(sole)
        for part in np.split(columns, np.flatnonzero(np.diff(columns) > .04*h)+1):
            draw.ellipse((pad+part[0]-.02*h, h/2-.011*h, pad+part[-1]+.02*h, h/2+.011*h),
                         fill=120)
        sole = sole.filter(ImageFilter.GaussianBlur(.009*h))
        mask = Image.fromarray(np.maximum(np.asarray(mask), np.asarray(sole)))
    shadow = Image.new("RGBA", mask.size, "#191929")
    shadow.putalpha(mask)
    dest.alpha_composite(shadow, (left-pad, floor-h//2))


def _compose(images, size, offsets, y0, sprite, x, y, height):
    vw, vh = size

    def window(name):
        sx = offsets[name]
        return images[name].crop((sx, y0, sx+vw, y0+vh))

    frame = window("bg_far")
    for name in ("midground", "walkable_ground"):
        frame.alpha_composite(window(name))
    sprite = sprite.resize((round(sprite.width*height/sprite.height), height),
                           Image.Resampling.LANCZOS)
    left, top = x-sprite.width//2, y-height
    _shadow(frame, sprite, left, y)
    frame.alpha_composite(sprite, (left, top))
    fg = window("fg_props")
    mask = np.asarray(sprite.getchannel("A")) >= 128
    occluder = fg.crop((left, top, left+sprite.width, y))
    blocked = int(np.count_nonzero(mask & (np.asarray(occluder.getchannel("A")) >= 128)))
    frame.alpha_composite(fg)
    box = sprite.getchannel("A").point(lambda a: 255 if a >= 32 else 0).getbbox()
    bbox = [left+box[0], top+box[1], left+box[2], top+box[3]]
    if bbox[0] < 0 or bbox[1] < 0 or bbox[2] > vw or bbox[3] > vh:
        raise ValueError("walk leaves viewport")
    return frame.convert("RGB"), {
        "bbox": bbox, "height_ratio": round((bbox[3]-bbox[1])/vh, 5),
        "foot": [x, y], "occluded_px": blocked,
        "occlusion_ratio": round(blocked/max(1, int(mask.sum())), 5),
        "uncovered_px": int(np.count_nonzero(np.asarray(frame.getchannel("A")) < 255)),
    }


def preview_standing(directory, rig_dir):
    """Full-size contact pose on the middle depth line, to the right of the foreground post."""
    layout, images = _scene(directory)
    w, h = _size(layout["canvas"])
    band = layout["walkable_band"]
    return _compose(images, (w, h), dict.fromkeys(LAYERS, 0), 0, _sprites(rig_dir)[0],
                    round(w*.60), (band["top_y"]+band["bottom_y"])//2,
                    round(h*layout["character_height_ratio"]))


def _gif(panels, records):
    # One palette for the entire shot. Include additional samples of the walker's costume
    # so that the colour quantizer does not spend every entry on sky and paving.
    sample = Image.new("RGB", (272, 128*len(panels)))
    for i, panel in enumerate(panels):
        sample.paste(panel.resize((208, 128)), (0, 128*i))
        sample.paste(panel.crop(records[i]["bbox"]).resize((64, 128)), (208, 128*i))
    palette = sample.quantize(colors=256)
    indexed = [p.quantize(palette=palette, dither=Image.Dither.NONE) for p in panels]
    out = BytesIO()
    indexed[0].save(out, "GIF", save_all=True, append_images=indexed[1:], optimize=False,
                    loop=0, duration=walk_cycle.FRAME_MS, disposal=1)
    return out.getvalue()


def _sheet(panels, records):
    peak = max(range(len(records)), key=lambda i: records[i]["occlusion_ratio"])
    indices = {0, peak}
    # Include the two depth extrema and vary poses instead of sampling identical contacts.
    for i in (len(records)//4-1, min(len(records)-1, len(records)*3//4+2), len(records)-1,
              len(records)//2, 2):
        if len(indices) < 4:
            indices.add(i)
    w, h = panels[0].size
    gutter, label = 18, 58
    sheet = Image.new("RGB", (2*w+3*gutter, 2*(h+label)+3*gutter), walk_cycle.INK)
    draw = ImageDraw.Draw(sheet)
    for j, idx in enumerate(sorted(indices)):
        x = gutter + (j % 2)*(w+gutter)
        y = gutter + (j // 2)*(h+label+gutter)
        sheet.paste(panels[idx], (x, y))
        rec = records[idx]
        line = (f"FRAME {idx+1:02d}     /     Y {rec['foot'][1]} px     /     "
                f"CAM {rec['camera_dx']:+d} px     /     OCCLUDED {rec['occlusion_ratio']:.1%}")
        font = ImageFont.load_default(size=max(5, min(23, int(w/37))))
        draw.text((x, y+h+12), line, fill=walk_cycle.MINT, font=font)
    return sheet


def render_playtest(directory, rig_dir, *, frames=32):
    """Render a rightward traversal. GIF replay resets the finite camera and actor together."""
    if frames < 8 or frames % walk_cycle.STEPS:
        raise ValueError("use whole eight-pose cycles")
    layout, images = _scene(directory)
    sprites = _sprites(rig_dir)
    w, h = _size(layout["canvas"])
    vw, vh = _size(layout["viewport"])
    y0 = (h-vh)//2
    x, y = layout["spawn"]["x"], layout["spawn"]["y"]
    band = layout["walkable_band"]
    clearance = min(y-band["top_y"], band["bottom_y"]-1-y)
    if clearance < 0:
        raise ValueError("spawn outside walkable band")
    nominal = layout["character_height_ratio"] * vh
    # Projected stride in this eight-pose cycle is about half a standing height.
    travel = min((frames-1)*.51*nominal/walk_cycle.STEPS, w-x-nominal*.35)
    limit = camera_limit(layout)
    sweep = min(limit, int(.29*travel))
    panels, records = [], []
    for i in range(frames):
        t = i / (frames-1)
        depth = -math.sin(2*math.pi*t)
        world_y = round(y+depth*.55*clearance)
        world_x = round(x+travel*t)
        dx = round(sweep*(2*t-1))
        offsets = camera_offsets(layout, dx)
        screen_x = world_x-offsets["walkable_ground"]
        pose = i % walk_cycle.STEPS
        frame, rec = _compose(images, (vw, vh), offsets, y0, sprites[pose], screen_x,
                              world_y-y0, round(nominal*(1+.033*depth)))
        panels.append(frame)
        records.append(dict(frame=i+1, pose=pose+1, world=[world_x, world_y],
                            camera_dx=dx, crop_x=offsets, crop_y=y0, **rec))
    metrics = {
        "frames": frames, "frame_ms": walk_cycle.FRAME_MS, "camera_limit": limit,
        "uncovered_px": sum(rec["uncovered_px"] for rec in records),
        "occluded_frames": sum(rec["occluded_px"] > 0 for rec in records),
        "peak_occlusion_ratio": max(rec["occlusion_ratio"] for rec in records),
        "samples": records,
    }
    for name, data in (
        ("preview_playtest.gif", _gif(panels, records)),
        ("preview_playtest_sheet.png", store._png(_sheet(panels, records), {})),
        ("preview_playtest.json", json.dumps(metrics, indent=2, allow_nan=False).encode()),
    ):
        store._atomic_write(store._inside(Path(directory), name), data)
    return metrics
