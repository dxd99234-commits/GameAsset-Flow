"""CSV to side-scrolling stage plates. All operations run on one CPU host."""
import csv
import json
import re
import shutil
import uuid
from io import StringIO
from tempfile import mkdtemp
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter
from scipy import ndimage

from . import manifest_store as store, prop_batch, scene_playtest, style_config, style_guard
from .plan_signature import digest
from .scene_pack import make_layout, pack_scene, playability_gate

DEFAULT_CSV = "examples/scenes_2d_side.csv"
DEFAULT_ID = "STAGE_FOG_QUAY_01"
PARALLAX_PRESETS = ("harbor_4", "generic_4")
FIELDS = ("scene_id location_group name camera_mode walkable_top_ratio walkable_bottom_ratio "
          "far_bg_desc midground_desc ground_desc fg_props_desc lighting_mood parallax_preset seed").split()
OPTIONAL_FIELDS = {"style_profile"}
CHANNELS = ("far", "mid", "ground", "pole", "mooring", "barrel", "concept")
CAMERA = ("Side-scrolling 2D fantasy action game environment, straight-on orthographic side elevation. "
          "Camera perfectly level, horizontal lines parallel to frame, zero roll. No people, "
          "no creatures, no writing, no HUD, no border, no vanishing street.")


def load_scene(scene_id=DEFAULT_ID, csv_path=DEFAULT_CSV, *, project_root=prop_batch.PROJECT_ROOT,
               csv_text="", style_bundle=None, single_name="", far_bg_desc="", midground_desc="",
               ground_desc="", fg_props_desc="", lighting_mood="",
               walkable_top_ratio=0.62, walkable_bottom_ratio=0.90, seed=38120):
    bundle = style_config.parse_style_bundle(style_bundle)
    inline_csv = (csv_text or "").strip()
    manual_parts = [s.strip() for s in (far_bg_desc, midground_desc, ground_desc, fg_props_desc)]
    if any(manual_parts) and not inline_csv:
        if not all(manual_parts):
            raise ValueError("manual scene requires far_bg, midground, ground, and fg_props descriptions")
        top, bottom = float(walkable_top_ratio), float(walkable_bottom_ratio)
        if not 0 < top < bottom <= 1 or not .22 <= round(bottom-top, 6) <= .36:
            raise ValueError("invalid walkable band")
        if not 0 <= int(seed) < 2**53-7:
            raise ValueError("invalid seed")
        label = (single_name or "自定义横版场景").strip()
        sid = f"STAGE_CUSTOM_{digest(label + '|' + '|'.join(manual_parts))[:6].upper()}"
        style_id = (bundle["style_profile"] if (bundle and bundle["style_profile"]) else style_guard.DEFAULT_PROFILE)
        row = {
            "scene_id": sid, "location_group": "CUSTOM_STAGE", "name": label,
            "camera_mode": "belt_scroller", "walkable_top_ratio": top, "walkable_bottom_ratio": bottom,
            "far_bg_desc": manual_parts[0], "midground_desc": manual_parts[1],
            "ground_desc": manual_parts[2], "fg_props_desc": manual_parts[3],
            "lighting_mood": (lighting_mood or "soft balanced game environment lighting").strip(),
            "parallax_preset": "generic_4", "seed": int(seed), "style_profile": style_id,
        }
        prompts, warnings = scene_prompts(row, style_bundle=bundle)
        return dict(row, prompts=prompts, warnings=warnings, style_profile=style_id,
                    style_bundle=bundle)

    text = inline_csv or prop_batch._csv_file(Path(project_root).resolve(), csv_path).read_text(encoding="utf-8-sig")
    rows = {}
    reader = csv.DictReader(StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    header = list(reader.fieldnames or [])
    extra_cols = set(header) - set(FIELDS)
    if len(header) != len(set(header)) or not set(FIELDS).issubset(header) or not extra_cols.issubset(OPTIONAL_FIELDS):
        raise ValueError("invalid scene columns")
    for fields in reader:
        if None in fields or not all(s and s.strip() for k, s in fields.items() if k in FIELDS):
            raise ValueError("missing or extra scene fields")
        row = {k: (v or "").strip() for k, v in fields.items()}
        key = row["scene_id"]
        if key in rows or not re.fullmatch(r"STAGE_[A-Z0-9_]{1,72}", key):
            raise ValueError("duplicate or invalid scene_id")
        if row["camera_mode"] != "belt_scroller" or row["parallax_preset"] not in PARALLAX_PRESETS:
            raise ValueError("unsupported camera or parallax preset")
        top, bottom = (float(row[f"walkable_{k}_ratio"]) for k in ("top", "bottom"))
        if not 0 < top < bottom <= 1 or not .22 <= round(bottom-top, 6) <= .36:
            raise ValueError("invalid walkable band")
        row.update(walkable_top_ratio=top, walkable_bottom_ratio=bottom, seed=int(row["seed"]))
        if not 0 <= row["seed"] < 2**53-7:
            raise ValueError("invalid seed")
        rows[key] = row
    if not rows:
        raise ValueError("empty scene CSV")
    selected_id = (scene_id or "").strip()
    if selected_id and selected_id in rows:
        row = rows[selected_id]
    elif not selected_id:
        row = next(iter(rows.values()))
    else:
        raise ValueError("unknown scene_id")
    style_id = (bundle["style_profile"] if (bundle and bundle["style_profile"])
                else (row.get("style_profile") or style_guard.DEFAULT_PROFILE))
    row = dict(row, style_profile=style_id)
    prompts, warnings = scene_prompts(row, style_bundle=bundle)
    return dict(row, prompts=prompts, warnings=warnings, style_profile=style_id,
                **({"style_bundle": bundle} if bundle is not None else {}))


def scene_prompts(row, *, style_bundle=None):
    bundle = style_config.parse_style_bundle(style_bundle)
    props = [v.strip() for v in row["fg_props_desc"].split("|")]
    if len(props) != 3 or not all(props):
        raise ValueError("expected three independent foreground descriptions")
    far, mid, ground = (row[k+"_desc"] for k in ("far_bg", "midground", "ground"))
    descriptions = [
        f"{CAMERA} Distant sky backdrop only. {far}. Very soft edges, atmospheric depth. "
        "Open sky fills upper two thirds. No foreground, no nearby objects or buildings, no land at bottom.",
        f"{CAMERA} Cutout asset isolated on pure solid WHITE background. {mid}. "
        "Single continuous side-view facade strip spanning the entire image width. All feet aligned "
        "on one straight horizontal baseline. Blank white above and below, no water, no sky, no floor.",
        "Entire frame filled edge to edge by a seamless repeating floor texture for a wide 2D game "
        f"walkway. {ground}. Straight perfectly level horizontal rows from left to right. "
        "Only floor surface, simple low contrast, no obstructions, no horizon or other objects.",
        *(f"One isolated {obj}. Single vertical game sprite, straight-on side view. Entire object "
          "visible from top to base, centered on solid off-white background, clear margins. "
          "No shadows on the background, no people or lettering." for obj in props),
        f"{CAMERA} A complete beautiful layered fantasy belt-scroller level. Far background: {far}. "
        f"Midground: {mid}. Lower forty percent is one broad flat unobstructed walkable lane of "
        f"{ground}, spanning left to right, slight depth, parallel edges. "
        f"At extreme bottom corners only: {props[0]} and {props[1]}. Empty stage.",
    ]
    profiles = style_guard.load_profiles()
    style_id = (bundle["style_profile"] if (bundle and bundle["style_profile"])
                else (row.get("style_profile") or style_guard.DEFAULT_PROFILE))
    if style_id not in profiles:
        raise ValueError(f"unknown style_profile: {style_id}")
    override = {"composition": "Traditional illustrated game background production art"}
    if bundle and bundle["custom_style_prompt"]:
        override["style_prompt"] = bundle["custom_style_prompt"]
    triggers = bundle["trigger_words"] if bundle else []
    prompts, warnings = {}, []
    for k, description in zip(CHANNELS, descriptions, strict=True):
        prompts[k], notes = style_guard.build_prompt(
            description + " " + row["lighting_mood"], asset_type="scene",
            style_profile=style_id, style_override=override, trigger_words=triggers)
        warnings.extend(notes)
    extra_neg = f", {bundle['custom_negative']}" if (bundle and bundle["custom_negative"]) else ""
    prompts["negative"] = (profiles[style_id]["negative_prompt"]
                           + ", people, NPCs, crowd, isometric view, aerial view, diagonal horizon, "
                           "one-point perspective, blocked walkway, obstacles, broken floor" + extra_neg)
    return prompts, warnings


REVIEW_PROMPT = (
    "Review this painted game stage as a level artist. Look at the ground, horizon, buildings and props. "
    "Is this a level side view suited to left/right combat, rather than an aerial or diagonal shot? "
    "Are there people or creatures? Is there a broad continuous strip of flat ground across the image "
    "between 62 and 90 percent down, behind any foreground props? Are there distinct depth planes? "
    "Report problems honestly. Return only a JSON object with booleans level_side_view, "
    "no_people, continuous_lane, distinct_depth, and a short string observations."
)


def _rgba(rgb, alpha):
    img = Image.fromarray(np.clip(np.rint(rgb), 0, 255).astype(np.uint8))
    img.putalpha(Image.fromarray(np.clip(np.rint(alpha*255), 0, 255).astype(np.uint8)))
    return img


def _sky_key(source):
    """Remove the white studio matte, including enclosed archways and rigging gaps."""
    im = source.convert("RGBA")
    if im.getchannel("A").getextrema()[0] < 8:
        return im
    rgb = np.asarray(im, dtype=np.float32)[:, :, :3]
    # Matte distance controls fractional edge coverage. Undo white premultiplication.
    delta = 255-rgb.min(axis=2)
    alpha = np.clip((delta-7)/46, 0., 1.)
    connected, count = ndimage.label(alpha > .04)
    sizes = np.bincount(connected.ravel(), minlength=count+1)
    alpha[sizes[connected] < max(4, im.width*im.height//120000)] = 0
    color = 255-(255-rgb)/np.maximum(alpha[:, :, None], .03)
    return _rgba(color, alpha)


def _backdrop(image, size, top, strength):
    w, h = size
    # Move a high-sky composition's sea line into the open window behind the wall.
    # Continue the opaque lower plate behind the entirely opaque floor.
    height = min(h, top+round(.043*h))
    sky = image.convert("RGB").resize((w, height), Image.Resampling.LANCZOS)
    plate = Image.new("RGB", size)
    plate.paste(sky)
    if h > height:
        # Diffuse the last scanline into the distant haze without duplicating landmarks.
        edge = np.asarray(sky, dtype=np.float32)[-1:]
        fade = np.exp(-np.linspace(0, 9, h-height)[:, None, None])
        mist = edge*fade+np.mean(edge, axis=1)*(1-fade)
        plate.paste(Image.fromarray(np.rint(mist).astype(np.uint8)), (0, height))
    plate = plate.filter(ImageFilter.GaussianBlur(strength*w/1850))
    plate = ImageEnhance.Contrast(plate).enhance(1-.10*strength)
    fog = np.clip((np.arange(h)[:, None, None]/top-.25)*.32, .03, .23)*strength
    rgb = np.asarray(plate)*(1-fog)+np.array([209, 223, 221])*fog
    return Image.fromarray(np.rint(rgb).astype(np.uint8)).convert("RGBA")


def _facade(source, size, top, strength):
    w, h = size
    plane = _sky_key(source)
    bounds = plane.getchannel("A").point(lambda a: 255 if a > 96 else 0).getbbox()
    if not bounds:
        raise ValueError("empty midground")
    plane = plane.crop((0, bounds[1], plane.width, bounds[3]))
    height = max(1, round(top*.91))
    plane = plane.resize((w, height), Image.Resampling.LANCZOS)
    alpha = plane.getchannel("A")
    plane = Image.blend(plane.convert("RGB"), Image.new("RGB", plane.size, "#a9c9cb"), .09*strength)
    plane.putalpha(alpha)
    layer = Image.new("RGBA", size)
    layer.alpha_composite(plane, (0, top-height+max(1, round(.019*h))))
    return layer


def _floor(source, size, top, strength):
    w, h = size
    start = top-max(1, round(.004*h))
    depth = h-start
    # Slight foreshortening at the back edge, with horizontal rows kept level.
    t = np.linspace(0, 1, depth)[:, None]
    y = np.rint((1.24*t-.24*t*t)*(source.height-1)).astype(int)
    x = np.rint(((np.arange(w)/(w-1)-.5)*(1-.09*t)+.5)*(source.width-1)).astype(int)
    floor = np.asarray(source.convert("RGB"))[y, x].astype(np.float32)
    shade = .43*np.exp(-t*23)+.20*t**3
    rgb = floor*(1-strength*shade[:, :, None])+np.array([21, 30, 52])*strength*shade[:, :, None]
    alpha = np.broadcast_to(np.clip(t/.019, 0, 1), (depth, w))
    layer = Image.new("RGBA", size)
    layer.alpha_composite(_rgba(rgb, alpha), (0, start))
    return layer


def _foreground(props, size, strength):
    w, h = size
    if len(props) not in (2, 3):
        raise ValueError("provide two or three separate RGBA props")
    layer = Image.new("RGBA", size)
    placements = ((.405, .64, 1.04), (.115, .202, 1.058), (.885, .253, 1.072))
    for sprite, (cx, scale, base) in zip(props, placements):
        if sprite.mode != "RGBA" or sprite.getchannel("A").getextrema()[0] > 7:
            raise ValueError("expected transparent foreground sprites")
        bounds = sprite.getchannel("A").point(lambda a: 255 if a >= 16 else 0).getbbox()
        if not bounds:
            raise ValueError("empty foreground sprite")
        sprite = sprite.crop(bounds)
        ratio = min(h*scale/sprite.height, w*.15/sprite.width)
        sw, sh = max(1, round(sprite.width*ratio)), max(1, round(sprite.height*ratio))
        sprite = sprite.resize((sw, sh), Image.Resampling.LANCZOS)
        a = sprite.getchannel("A")
        # Taper bright matte traces on subpixel contours only.
        rgb = np.asarray(sprite.convert("RGB"), dtype=np.float32)
        edge = 1-np.asarray(a, dtype=np.float32)/255
        rgb *= 1-strength*(.13+.41*edge[:, :, None])
        sprite = _rgba(rgb, np.asarray(a)/255)
        layer.alpha_composite(sprite, (round(cx*w-sw/2), round(base*h)-sh))
    return layer


def normalize_layers(spec, bg_far, midground, walkable_ground, fg_props, *, atmosphere=1.):
    if not 0 <= atmosphere <= 1:
        raise ValueError("atmosphere must be in [0,1]")
    size = bg_far.size
    layout = make_layout(spec, size)
    top = layout["walkable_band"]["top_y"]
    if bg_far.convert("RGBA").getchannel("A").getextrema()[0] != 255:
        raise ValueError("backdrop must be fully opaque")
    return [
        _backdrop(bg_far, size, top, atmosphere),
        _facade(midground, size, top, atmosphere),
        _floor(walkable_ground, size, top, atmosphere),
        _foreground(fg_props, size, atmosphere),
    ]


def _review(raw):
    try:
        text = raw.strip().removeprefix("```json").removesuffix("```")
        data = json.loads(text)
    except (ValueError, TypeError):
        data = {}
    checks = ("level_side_view", "no_people", "continuous_lane", "distinct_depth")
    return {"raw": raw, "passed": isinstance(data, dict) and all(data.get(k) is True for k in checks)}


def export_stage(output_root, output_dir, spec, bg_far, midground, walkable_ground, fg_props,
                 *, atmosphere=1., character_rig_dir="", reviewer=None, packed_layers=False):
    key = store._token(spec["scene_id"])
    if spec["camera_mode"] != "belt_scroller" or spec["parallax_preset"] not in PARALLAX_PRESETS:
        raise ValueError("unsupported stage")
    output_root = Path(output_root)
    target = store._inside(output_root, output_dir+"/"+key)
    rig = store._inside(output_root, character_rig_dir) if character_rig_dir else None
    if packed_layers:
        # Replay a finished stage without keying a second time or double-applying fog.
        if len(fg_props) != 1:
            raise ValueError("expected one assembled foreground layer")
        layers = [bg_far, midground, walkable_ground, fg_props[0]]
    else:
        layers = normalize_layers(spec, bg_far, midground, walkable_ground, fg_props, atmosphere=atmosphere)
    target.mkdir(parents=True, exist_ok=True)
    directory = Path(mkdtemp(dir=target, prefix=".build-"))
    try:
        report = pack_scene(directory, spec, layers)
        with Image.open(directory/"composite.png") as image:
            composite = image.copy()
        with Image.open(directory/"preview_exploded.png") as image:
            exploded = image.copy()
        if reviewer is not None:
            result = _review(reviewer(composite))
            report["visual_review"] = result
            if not result["passed"]:
                report["issues"].append("visual_review")
        report["passed"] = not report["issues"]
        report["status"] = "completed" if report["passed"] else "needs_review"
        if rig:
            metrics = scene_playtest.render_playtest(directory, rig)
            report["playtest"] = {k: v for k, v in metrics.items() if k != "samples"}
        report["files"] = sorted({p.name for p in directory.iterdir()} | {"scene_spec.json"})
        (directory/"scene_spec.json").write_text(
            json.dumps(dict(spec, packed_layers=True) if packed_layers else dict(spec, atmosphere=atmosphere),
                       ensure_ascii=False, indent=2), "utf8")
        # Separate versions keep static runs and playtests from mixing files.
        final = target / uuid.uuid4().hex[:12]
        report["directory"] = final.relative_to(output_root).as_posix()
        (directory/"playability.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), "utf8")
        directory.rename(final)
    finally:
        if directory.exists():
            shutil.rmtree(directory)
    return composite, exploded, report
