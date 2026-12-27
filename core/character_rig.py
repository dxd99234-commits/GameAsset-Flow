"""Character sheet, pose checks and segmentation. Coordinates are image pixels, y down."""

import csv
import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass, replace
from io import StringIO
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi
from filelock import FileLock
from PIL import Image, ImageDraw, ImageFont

from . import manifest_store as store
from . import joint_caps as caps, prompt_expander, prop_batch, style_config, style_guard, tiering, walk_cycle
from .plan_signature import digest
from .rig_formats import layered_psd, read_psd_layers, spine_json

DEFAULT_CSV = "examples/characters.csv"
DEFAULT_RUN = "canvas_character_rig"
WALK_RUN = "canvas_character_walk"
FRONT = "front_apose"
THREE_QUARTER = "three_quarter_right"
VIEWS = (THREE_QUARTER, FRONT)
WALK_PARTS = ("upper_arm_l", "lower_arm_l", "calf_l", "thigh_l", "torso",
              "head", "calf_r", "thigh_r", "upper_arm_r", "lower_arm_r")
COLUMNS = ("asset_id", "name", "tier", "group_flag", "max_spec_override", "description",
           "outfit_variants", "style_profile")
COCO = ("nose", "left_eye", "right_eye", "left_ear", "right_ear",
        "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
        "left_wrist", "right_wrist", "left_hip", "right_hip", "left_knee", "right_knee",
        "left_ankle", "right_ankle")
REQUIRED = tuple(k for k in COCO if not k.endswith("_ear"))
SIDES = ("left", "right")
# Draw from back to front. Left and right always refer to the character.
PARTS = ("calf_r", "calf_l", "thigh_r", "thigh_l", "upper_arm_r", "upper_arm_l",
         "torso", "lower_arm_r", "lower_arm_l", "head")

PARTS_12 = PARTS+("foot_l", "foot_r")


@dataclass(frozen=True)
class CharacterSpec:
    run_id: str
    asset_id: str
    name: str
    tier: str
    steps: tuple[str, ...]
    description: str
    outfit_variants: tuple[str, ...]
    style_profile: str
    seed: int
    apose_prompt: str
    rig_view: str = FRONT
    custom_style_prompt: str = ""
    trigger_words: tuple[str, ...] = ()
    lora_signature: str = ""


def _prompt(profile, description, outfit, *, custom_style_prompt="", trigger_words=()):
    style_text = custom_style_prompt.strip() or profile["style_prompt"]
    prefix = (", ".join(trigger_words) + ". ") if trigger_words else ""
    return (
        prefix +
        "One adult character in a wide, stable A-pose for rigging. Feet planted well apart, "
        "each boot directly below its own shoulder. Both legs angle OUTWARD from the hips "
        "like an inverted V with a large gap of visible background between the knees and boots. "
        "Orthographic full-body "
        "front elevation, level camera at eye height. Face, shoulders, hips and toes face "
        "straight toward the viewer. Both straight arms extend diagonally down and OUT "
        "at 40 degrees from vertical (30-45 degrees). Both hands wide apart, empty and open, "
        "clear triangular background gaps between arms and waist. Straight uncrossed legs "
        "spread shoulder-width apart, daylight between boots. Show the entire figure from hair to boot soles, "
        "centered with breathing room on all four sides. " + description.rstrip(".。") +
        ". Everyday outfit: " + outfit + ". A fitted short upper garment, visible elbows, "
        "belt at waist, separate trouser legs and distinct boots. " + style_text +
        " Detailed painted face, balanced adult proportions. Flat even light, no cast shadows. "
        "Plain solid warm light gray background. Isolated single figure, no lettering or scenery."
    )


def _walk_prompt(profile, description, outfit, *, custom_style_prompt="", trigger_words=()):
    colour = re.search(r"\b(black|white|grey|gray|red|ochre|blue|brown|teal|green|indigo|purple|navy) "
                       r"jacket\b", description, re.IGNORECASE)
    fabric = colour.group(1) if colour else "fitted"
    style_text = custom_style_prompt.strip() or profile["style_prompt"]
    prefix = (", ".join(trigger_words) + ". ") if trigger_words else ""
    return (
        prefix +
        "Two boots in matching parallel orientation, both flat soles on the same ground level and "
        "both toes facing RIGHT. One standing adult character with widely spaced legs, like an "
        "upside down V, a very clear triangular empty space between the knees and boots. The "
        "screen-right foot is slightly forward, the screen-left foot slightly back. Right-facing "
        "three-quarter game character idle stance, the face looks slightly back toward us, both eyes and nose bridge visible, "
        "hips and shoulders all turned to the right about 45 degrees (35-55 degrees). "
        + description.rstrip(".。") + ". Everyday outfit: " + outfit
        + f". Short waist-length {fabric} jacket. Close cropped collar and "
        "snug short shawl at the clavicle only. The brooch stays at the center of the chest. "
        "Both sleeves below the shoulders are fully visible. Belt. Fitted trousers, plain short dark ankle boots. "
        "No long garment. Both arms extended diagonally down to either side, hands below waist level, "
        "relaxed loose fists. Near right arm "
        "reaches back, far left arm reaches far to the right at waist level. Both hands and elbows fully visible against "
        "the background. Fingers gently curled into a half fist. Back of the near "
        "hand facing outward toward us, thumbs forward, tucked against index fingers. No open palms facing the viewer, "
        "no splayed fingers. Air spaces between waist and both arms. Eye-level full-body orthographic "
        "view. Isolated from head to boot soles with plenty of margin above and below. Plain solid "
        "warm ivory background. Flat diffuse lighting without cast shadows. "
        + style_text
    )


def _universal_prompt(profile, description, outfit, *, rig_view=FRONT, custom_style_prompt="",
                      trigger_words=(), lora_active=False):
    """Clean, non-Mistbell universal rigging prompt (style-first + user character + pose framing)."""
    guide = profile.get("llm_style_guide") if isinstance(profile.get("llm_style_guide"), dict) else {}
    if custom_style_prompt.strip():
        style_text = custom_style_prompt.strip()
    elif lora_active and profile.get("id") == "generic_universal":
        style_text = "Clean stylized 2D game character illustration."
    else:
        style_text = str(guide.get("character_composition") or profile["style_prompt"]).strip()
    prefix = (", ".join(trigger_words) + ". ") if trigger_words else ""
    pose_block = (
        prompt_expander.CHARACTER_POSE_WALK if rig_view == THREE_QUARTER
        else prompt_expander.CHARACTER_POSE_FRONT
    )
    clean_desc = description.rstrip(".。")
    clean_outfit = outfit.rstrip(".。")
    return (
        f"{prefix}{style_text.rstrip('.。')}. "
        f"Character design: {clean_desc}. Outfit: {clean_outfit}. "
        f"{pose_block}"
    )


def load_characters(csv_path=DEFAULT_CSV, *, csv_text="", start_row=1, limit=0, asset_id="",
                    run_id=DEFAULT_RUN, base_seed=42, use_art_notes=True,
                    rig_view=FRONT, project_root=prop_batch.PROJECT_ROOT,
                    style_bundle=None, single_name="", single_description="",
                    single_outfit="", output_root: Path | None = None) -> list[CharacterSpec]:
    """Filter by exact ID or single manual character before applying the one-based window."""
    if rig_view not in VIEWS:
        raise ValueError("unknown rig_view")
    if run_id == DEFAULT_RUN and rig_view == THREE_QUARTER:
        run_id = WALK_RUN
    store._token(run_id)
    if type(start_row) is not int or start_row < 1 or type(limit) is not int or limit < 0:
        raise ValueError("invalid start_row or limit")
    if type(base_seed) is not int or not 0 <= base_seed < 2**53:
        raise ValueError("invalid base_seed")
    root = Path(project_root).resolve()
    bundle = style_config.parse_style_bundle(style_bundle)
    profiles = style_guard.load_profiles()
    custom_style = bundle["custom_style_prompt"] if bundle else ""
    triggers = tuple(bundle["trigger_words"]) if bundle else ()
    lora_active = bool(bundle and bundle.get("enable_lora") and bundle.get("loras"))
    lora_sig = bundle["signature"] if (bundle and (bundle["loras"] or custom_style)) else ""

    def _resolve_run_id(style_id: str, aid: str) -> str:
        if bundle is None or output_root is None:
            return run_id
        folder = store._inside(Path(output_root), run_id)
        manifest = store._inside(folder, "manifest.json")
        if not manifest.is_file():
            return run_id
        try:
            existing = store._read_run(manifest, run_id, style_id)
            idx = {i["asset_id"]: i for i in existing["items"]}
            if aid in idx and idx[aid].get("rig_view", FRONT) != rig_view:
                raise ValueError("rig_view mismatch")
            return run_id
        except ValueError:
            slug = style_id.split("@", 1)[0]
            view_tag = "3q" if rig_view == THREE_QUARTER else "front"
            cand = f"{run_id}__{slug}_{view_tag}"
            store._token(cand)
            return cand

    manual_desc = (single_description or "").strip()
    inline_csv = (csv_text or "").strip()
    if manual_desc and not inline_csv:
        style = (bundle["style_profile"] if (bundle and bundle["style_profile"]) else style_guard.DEFAULT_PROFILE)
        if style not in profiles:
            raise ValueError(f"unknown style_profile: {style}")
        label = (single_name or "自定义角色").strip()
        outfit = (single_outfit or "fitted adventuring tunic, waist belt, tailored trousers and distinct boots").strip()
        uid = f"CHAR_CUSTOM_{digest(label + '|' + manual_desc)[:6].upper()}"
        eff_run = _resolve_run_id(style, uid)
        prompt = _universal_prompt(
            profiles[style], manual_desc, outfit, rig_view=rig_view,
            custom_style_prompt=custom_style, trigger_words=triggers, lora_active=lora_active,
        )
        return [CharacterSpec(eff_run, uid, label, "SSR", ("full_body",), manual_desc, (outfit,),
                              style, prop_batch.derive_seed(base_seed, uid), prompt, rig_view,
                              custom_style, triggers, lora_sig)]

    text = inline_csv or prop_batch._csv_file(root, csv_path).read_text("utf-8-sig")
    key = asset_id.strip()
    if key:
        store._token(key)
    reader = csv.DictReader(StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    selected, seen = [], set()
    try:
        if sorted(reader.fieldnames or []) != sorted(COLUMNS):
            raise ValueError("expected character columns: " + ",".join(COLUMNS))
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"line {reader.line_num}: wrong number of fields")
            row = {k: v.strip() for k, v in row.items()}
            uid = store._token(row["asset_id"])
            if uid.casefold() in seen:
                raise ValueError("duplicate character ID")
            seen.add(uid.casefold())
            if not key or uid == key:
                selected.append(row)
    except csv.Error as err:
        raise ValueError(f"invalid character CSV near line {reader.line_num}") from err
    if key and not selected:
        raise ValueError("character not found")
    notes = prop_batch._art_notes(root) if use_art_notes else {}
    results = []
    start = start_row - 1
    for row in selected[start:start + limit if limit else None]:
        uid = row["asset_id"]
        style = (bundle["style_profile"] if (bundle and bundle["style_profile"]) else row["style_profile"])
        tier, steps = tiering.character_plan(row["tier"], row["group_flag"], row["max_spec_override"])
        outfits = tuple(v.strip() for v in row["outfit_variants"].split("|") if v.strip())
        if not row["description"] or not row["name"] or not outfits or style not in profiles:
            raise ValueError(f"{uid}: check name, description, outfit and style")
        note = notes.get(uid, "")
        if not isinstance(note, str):
            raise ValueError(f"{uid}: invalid art note")
        desc = ". ".join(filter(None, (note.rstrip(" ."), row["description"])))
        eff_run = _resolve_run_id(style, uid)
        if tier == "group":
            prompt = ""
        elif bundle is not None:
            prompt = _universal_prompt(
                profiles[style], desc, outfits[0], rig_view=rig_view,
                custom_style_prompt=custom_style, trigger_words=triggers, lora_active=lora_active,
            )
        else:
            describe = _walk_prompt if rig_view == THREE_QUARTER else _prompt
            prompt = describe(profiles[style], desc, outfits[0],
                              custom_style_prompt=custom_style, trigger_words=triggers)
        results.append(CharacterSpec(eff_run, uid, row["name"], tier, steps, desc, outfits, style,
                                     prop_batch.derive_seed(base_seed, uid), prompt, rig_view,
                                     custom_style, triggers, lora_sig))
    return results


def _points(data):
    points = {}
    for i, name in enumerate(COCO):
        try:
            raw = data.get(name, data.get(i)) if isinstance(data, dict) else data[i]
            if isinstance(raw, dict):
                raw = (raw["x"], raw["y"], raw["score"])
            x, y, score = map(float, raw)
            if all(math.isfinite(v) for v in (x, y, score)):
                points[name] = (x, y, score)
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    return points


def _mid(points, name):
    a, b = points["left_" + name], points["right_" + name]
    return ((a[0]+b[0])/2, (a[1]+b[1])/2)


def _base_gate(image, keypoints, min_score, *, strict):
    """Use COCO image coordinates and raw SimCC peak scores (not probabilities)."""
    if not 0 < min_score <= 1:
        raise ValueError("invalid minimum pose score")
    w, h = image.size
    points = _points(keypoints)
    issues, angles = [], {}
    metrics = {"width": w, "height": h, "min_score": min_score}
    report = dict(passed=False, issues=issues, arm_spread_deg=angles,
                  pose_metrics=metrics, keypoints=points)
    if image.mode != "RGBA":
        issues.append("missing_alpha")
        return report
    alpha = np.asarray(image.getchannel("A"))
    mask = alpha >= 8
    metrics["coverage"] = round(float(mask.mean()), 5)
    if not mask.any() or alpha.max() < 128:
        issues.append("empty_alpha")
    if alpha.min() > 0:
        issues.append("opaque_background")
    margin = max(1, round(min(w, h)*.005))
    if mask[:margin].any() or mask[-margin:].any() or mask[:, :margin].any() or mask[:, -margin:].any():
        issues.append("border_clipped")
    for name in REQUIRED:
        if name not in points or points[name][2] < min_score:
            issues.append("missing_or_weak:" + name)
            continue
        x, y, _ = points[name]
        if not (0 <= x < w and 0 <= y < h):
            issues.append("out_of_bounds:" + name)
        elif strict and not mask[int(y), int(x)]:
            issues.append("off_foreground:" + name)
        elif not strict and not mask[max(0, int(y)-margin*3):int(y)+margin*3+1,
                                     max(0, int(x)-margin*3):int(x)+margin*3+1].any():
            issues.append("off_foreground:" + name)
    return report


def _opening(mask, a, b, radius):
    """Longest horizontal run of clear background between two projected positions."""
    x0, x1 = sorted((int(a[0]), int(b[0])))
    y = round((a[1]+b[1])*.5)
    band = mask[max(0, y-radius):y+radius+1, max(0, x0):x1+1]
    occupied = np.flatnonzero(np.r_[True, band.any(axis=0), True])
    return int(max(np.diff(occupied))-1)


def _forearm_opening(mask, elbow, wrist, hip, radius):
    """Measure the triangular opening from mid-forearm to the same-side hip.

    A horizontal line through a diagonal sleeve can intersect the upper arm.
    Require an entire band to clear the silhouette, just as at the wrist.
    """
    start = (np.asarray(elbow[:2])+wrist[:2])*.5
    axis = np.asarray(hip[:2])-start
    length = np.linalg.norm(axis)
    if length < 1:
        return 0
    line = np.linspace(start, hip[:2], round(length)+1)
    normal = np.array([-axis[1], axis[0]])/length
    band = line[:, None, :]+np.arange(-radius, radius+1)[None, :, None]*normal
    x, y = band.astype(int).T
    if x.min() < 0 or x.max() >= mask.shape[1] or y.min() < 0 or y.max() >= mask.shape[0]:
        return 0
    occupied = np.flatnonzero(np.r_[True, mask[y, x].any(axis=0), True])
    return int(max(np.diff(occupied))-1)


def _leg_regions(mask, points):
    scale = _mid(points, "hip")[1]-_mid(points, "shoulder")[1]
    start = max(0, int(min(points[s+"_knee"][1] for s in SIDES))-max(1, round(scale*.018)))
    labels, _ = ndi.label(mask[start:], structure=np.ones((3, 3)))
    tags = [labels[int(y)-start, int(x)] for x, y, _ in
            (points[s+"_ankle"] for s in SIDES)]
    return labels, tags, start


def _leg_checks(mask, points, scale, metrics, issues, *, stylized_chibi=False):
    # Track the connected foreground below the knees so a boot reaching into
    # its neighbour's column cannot be mistaken for the other foot.
    radius = max(1, round(scale*.018))
    min_dx = .18 if stylized_chibi else .25
    min_gap = .04 if stylized_chibi else .06
    for name in ("knee", "ankle"):
        far, near = (points[s+"_"+name] for s in SIDES)
        gap = _opening(mask, far, near, radius)
        metrics[name+"_gap_px"] = gap
        metrics[name+"_dx_px"] = round(far[0]-near[0], 2)
        if far[0]-near[0] < min_dx*scale or gap < min_gap*scale:
            issues.append("legs_crossed_or_together:"+name)
    labels, tags, start = _leg_regions(mask, points)
    if tags[0] == tags[1]:
        issues.append("legs_touch")
        return
    deltas = {}
    for side, label in zip(SIDES, tags, strict=True):
        x, y, _ = points[side+"_ankle"]
        kx, ky, _ = points[side+"_knee"]
        if label == 0 or labels[int(ky)-start, int(kx)] != label:
            issues.append("disconnected_boot:"+side)
            continue
        ys, xs = np.nonzero(labels[int(y)-start:] == label)
        # COCO has no toe point. Use the forefoot outline below the ankle.
        foot = xs[ys >= ys.max()*.26]
        if foot.size == 0 or ys.max() < radius:
            issues.append("missing_boot:"+side)
            continue
        lo, hi = np.percentile(foot, [1, 99])
        delta = (hi+lo)*.5-x
        deltas[side] = (float(delta), float(hi - lo))
        metrics[side+"_toe_offset_px"] = round(float(delta), 2)
        if not stylized_chibi:
            # Enforce BOTH boots pointing cleanly right in parallel 3/4 side-profile so the
            # screen-left rear boot never faces forward toward the camera or splays left.
            limit = max(2.0, 0.12 * (hi - lo)) if side == "right" else max(1.0, 0.055 * (hi - lo))
            if delta < limit:
                issues.append("toe_not_right:" + side)
    if stylized_chibi and len(deltas) == 2:
        # Chibi 3/4 heroes have chunky rounded boots where the near foot often angles slightly outward;
        # enforce overall rightward orientation without false-rejecting subtle natural 3/4 turnout.
        l_d, l_w = deltas["left"]
        r_d, r_w = deltas["right"]
        if l_d < -0.06 * l_w:
            issues.append("toe_not_right:left")
        if r_d < -0.20 * r_w:
            issues.append("toe_not_right:right")
        if max(l_d, r_d) < 1.0:
            issues.append("toe_not_right:both")


def validate_three_quarter_rig(image: Image.Image, keypoints, min_score=0.35, *, stylized_chibi=False) -> dict:
    """Screen-space evidence for a right-facing 3/4 walk rig. No 3D yaw estimate."""
    report = _base_gate(image, keypoints, min_score, strict=True)
    report["rig_view"] = THREE_QUARTER
    issues, p = report["issues"], report["keypoints"]
    if issues:
        return report
    metrics = report["pose_metrics"]
    mask = np.asarray(image.getchannel("A")) >= 8
    shoulder, hip = _mid(p, "shoulder"), _mid(p, "hip")
    scale = hip[1]-shoulder[1]
    if scale <= 0 or not p["nose"][1] < shoulder[1]:
        issues.append("invalid_torso")
        return report
    dx = {k: p["left_"+k][0]-p["right_"+k][0] for k in ("eye", "shoulder", "hip")}
    nose = p["nose"][0]
    offset = (nose-_mid(p, "eye")[0])/max(1., dx["eye"])
    metrics.update(nose_eye_offset=round(offset, 3), nose_hip_dx_px=round(nose-hip[0], 2),
                   shoulder_width_ratio=round(dx["shoulder"]/scale, 3),
                   hip_width_ratio=round(dx["hip"]/scale, 3),
                   eye_spacing_ratio=round(dx["eye"]/scale, 3))
    min_offset = .075 if stylized_chibi else .10
    min_nh = .025 if stylized_chibi else .04
    min_ns = .020 if stylized_chibi else .035
    if offset < min_offset or nose-hip[0] < min_nh*scale or nose-shoulder[0] < min_ns*scale:
        issues.append("not_facing_right")
    if (dx["eye"] < .055*scale or offset > .60 or dx["shoulder"] < .27*scale
            or dx["hip"] < .16*scale):
        issues.append("profile_or_hidden_far_side")
    max_sw = 1.42 if stylized_chibi else .85
    max_hw = 1.02 if stylized_chibi else .60
    if dx["shoulder"] > max_sw*scale or dx["hip"] > max_hw*scale:
        issues.append("too_frontal")
    min_w_reach = .13 if stylized_chibi else .20
    min_arm_gap = .035 if stylized_chibi else .06
    for side, sign in zip(SIDES, (1, -1), strict=True):
        s, e, w, h, k, a = [p[side+"_"+key] for key in
                            ("shoulder", "elbow", "wrist", "hip", "knee", "ankle")]
        if not h[1] < k[1] < a[1]:
            issues.append("invalid_leg:"+side)
        if (not s[1] < e[1] < w[1] or (e[0]-s[0])*sign < scale*.05
                or (w[0]-e[0])*sign < (-0.04*scale if stylized_chibi else 0)
                or (w[0]-s[0])*sign < min_w_reach*scale):
            issues.append("arm_folded:"+side)
        angle = math.degrees(math.atan2(sign*(w[0]-s[0]), w[1]-s[1]))
        report["arm_spread_deg"][side] = round(angle, 2)
        radius = max(1, round(scale*.018))
        wrist_gap = _opening(mask, w, (hip[0], w[1]), radius)
        forearm_gap = _forearm_opening(mask, e, w, h, radius)
        metrics[side+"_wrist_gap_px"] = wrist_gap
        metrics[side+"_forearm_gap_px"] = forearm_gap
        arm_clear = min(wrist_gap, forearm_gap) >= min_arm_gap*scale
        if stylized_chibi and not arm_clear and angle >= 30.0:
            # Wide-spread chibi arms sit at chest height, so wrist horizontal scan can cross
            # the arm/torso even when forearm_gap or the air below the wrist proves full separation.
            wx = int(np.clip(round(w[0]), 0, mask.shape[1] - 1))
            y_lo = int(np.clip(round(w[1]), 0, mask.shape[0] - 1))
            y_hi = int(np.clip(round(max(hip[1], w[1] + 0.25 * scale)), y_lo + 1, mask.shape[0]))
            below_air = int((~mask[y_lo:y_hi, wx]).sum())
            metrics[side + "_below_wrist_air_px"] = below_air
            if forearm_gap >= max(12, round(0.06 * scale)) or below_air >= max(10, round(0.05 * scale)):
                arm_clear = True
        if not arm_clear:
            issues.append("arm_touches_body:"+side)
    if not any(i.startswith("invalid_leg") for i in issues):
        _leg_checks(mask, p, scale, metrics, issues, stylized_chibi=stylized_chibi)
    report["passed"] = not issues
    return report


def validate_rig_view(image, keypoints, view, *, stylized_chibi=False):
    if view == FRONT:
        return validate_apose_rig(image, keypoints)
    if view == THREE_QUARTER:
        return validate_three_quarter_rig(image, keypoints, stylized_chibi=stylized_chibi)
    raise ValueError("unknown rig_view")


def validate_apose_rig(image: Image.Image, keypoints, min_score=0.35) -> dict:
    report = _base_gate(image, keypoints, min_score, strict=False)
    points, issues = report["keypoints"], report["issues"]
    metrics, angles = report["pose_metrics"], report["arm_spread_deg"]
    if image.mode != "RGBA" or any(k not in points for k in REQUIRED):
        return report
    mask = np.asarray(image.getchannel("A")) >= 8
    margin = max(1, round(min(image.size)*.005))
    if not mask.any():
        return report

    shoulder, hip = _mid(points, "shoulder"), _mid(points, "hip")
    length = max(1., hip[1]-shoulder[1])
    widths = {}
    for name in ("shoulder", "hip"):
        a, b = points["left_"+name], points["right_"+name]
        widths[name] = abs(a[0]-b[0])
        tilt = math.degrees(math.atan2(abs(a[1]-b[1]), widths[name]))
        metrics[name+"_tilt_deg"] = round(tilt, 2)
        metrics[name+"_width_ratio"] = round(widths[name]/length, 3)
        if tilt > 13:
            issues.append("tilted_" + name)
    sw = widths["shoulder"]
    separation = lambda part: points["left_"+part][0] - points["right_"+part][0]
    if (sw < .40*length or widths["hip"] < .23*length or abs(separation("eye")) < .085*sw
            or abs(points["nose"][0]-shoulder[0]) > sw*.39
            or abs(shoulder[0]-hip[0]) > .27*length or separation("hip")*separation("shoulder") <= 0):
        issues.append("not_frontal")
    if not points["nose"][1] < shoulder[1] < hip[1]:
        issues.append("invalid_torso")
    if (separation("knee")*separation("hip") <= 0 or
            separation("ankle")*separation("hip") <= 0 or abs(separation("ankle")) < .45*sw):
        issues.append("legs_crossed_or_together")
    for side in SIDES:
        s, e, wrist, pelvis, knee, ankle = (points[side+"_"+n] for n in
                                             ("shoulder", "elbow", "wrist", "hip", "knee", "ankle"))
        direction = 1 if s[0] > shoulder[0] else -1
        dx = direction*(wrist[0]-s[0])
        dy = wrist[1]-s[1]
        angle = math.degrees(math.atan2(dx, dy))
        angles[side] = round(angle, 2)
        metrics[side+"_wrist_clearance_px"] = round(dx, 2)
        if not 23 <= angle <= 55 or dx < .32*sw:
            issues.append("arm_spread:" + side)
        if (not s[1] < e[1] < wrist[1] or direction*(e[0]-s[0]) < .08*sw
                or direction*(wrist[0]-e[0]) < 0):
            issues.append("arm_folded:" + side)
        if not pelvis[1] < knee[1] < ankle[1]:
            issues.append("invalid_leg:" + side)
        # A flared sleeve or cloak can bridge the gap despite well separated wrists.
        x1, x2 = sorted((int(hip[0]), int(wrist[0])))
        band = mask[max(0, int(wrist[1])-margin):int(wrist[1])+margin+1, max(x1, 0):x2]
        opening = int((~band.any(axis=0)).sum()) if band.size else 0
        metrics[side+"_wrist_gap_px"] = opening
        if opening < .10*sw:
            issues.append("arm_touches_body:" + side)
    report["passed"] = not issues
    return report


@dataclass(frozen=True)
class RigPart:
    name: str
    bone: str
    image: Image.Image
    x: int
    y: int
    pivot: tuple[float, float]

    def metadata(self):
        return dict(name=self.name, bone=self.bone, x=self.x, y=self.y, width=self.image.width,
                    height=self.image.height, pivot=self.pivot, path=f"parts/{self.name}.png")


@dataclass(frozen=True)
class Slices:
    parts: dict[str, RigPart]
    rig_preview: Image.Image
    parts_sheet: Image.Image
    overlap_px: int
    walk: walk_cycle.WalkPreview | None = None
    joint_caps: dict | None = None
    axes: dict | None = None


def _panel(size):
    return Image.new("RGBA", size, "#122432")


def _font(size):
    return ImageFont.load_default(size=size)


def rig_preview(image: Image.Image, keypoints) -> Image.Image:
    points = _points(keypoints)
    view = _panel(image.size)
    view.alpha_composite(image.convert("RGBA"))
    draw = ImageDraw.Draw(view)
    radius = max(3, round(image.height/163))
    for side, color in zip(SIDES, ("#64ffdb", "#ffc064")):
        for names in (("eye", "shoulder"), ("wrist", "elbow", "shoulder", "hip", "knee", "ankle")):
            keys = [side+"_"+n for n in names]
            for a, b in zip(keys, keys[1:]):
                if a in points and b in points:
                    draw.line([points[a][:2], points[b][:2]], "#102330", radius)
                    draw.line([points[a][:2], points[b][:2]], color, max(2, radius//2))
    for k in ("hip", "shoulder", "eye"):
        if all(s+"_"+k in points for s in SIDES):
            draw.line([points[s+"_"+k][:2] for s in SIDES], "#f9fbff", max(1, radius//2))
    for x, y, score in points.values():
        if 0 <= x < image.width and 0 <= y < image.height:
            draw.ellipse((x-radius, y-radius, x+radius, y+radius),
                         "#f9fbff" if score >= .35 else "#ff665a", "#142637", max(1, radius//3))
    return view


def _sheet(parts):
    cols = 6 if len(parts) == 12 and {"foot_l", "foot_r"} <= parts.keys() else 5
    rows = math.ceil(len(parts)/cols)
    sheet = _panel((cols*304, 80+rows*398))
    draw = ImageDraw.Draw(sheet)
    draw.text((26, 22), f"RIG PARTS   /   {len(parts):02d}     +     RGBA", "#77dfca", _font(26))
    for i, part in enumerate(parts.values()):
        x, y = i % cols*304+10, i//cols*398+78
        draw.rounded_rectangle((x, y, x+283, y+378), 12, fill="#203847")
        thumb = part.image.copy()
        thumb.thumbnail((246, 282), Image.Resampling.LANCZOS)
        sheet.alpha_composite(thumb, (x+(284-thumb.width)//2, y+12+(288-thumb.height)//2))
        draw.text((x+16, y+309), f"{i+1:02d}    {part.name}", "#f9f4ea", _font(22))
        draw.text((x+16, y+343), f"{part.image.width} x {part.image.height}   /   {part.x}, {part.y}",
                  "#91b8c3", _font(17))
    return sheet


def _segments(points):
    center = _mid(points, "shoulder")
    hip = _mid(points, "hip")
    neck = (center[0], points["nose"][1]*.52+center[1]*.48)
    axes = {"head": (neck, points["nose"][:2]), "torso": (hip, neck)}
    for side in SIDES:
        for part, a, b in (("upper_arm", "shoulder", "elbow"), ("lower_arm", "elbow", "wrist"),
                           ("thigh", "hip", "knee"), ("calf", "knee", "ankle")):
            axes[part+"_"+side[0]] = points[side+"_"+a][:2], points[side+"_"+b][:2]
    return axes


def _classify(x, y, axes, points):
    # Separate the torso silhouette from the arms before splitting each chain.
    # A plain nearest-segment rule can attach a flared coat hem to the forearm.
    hip, neck = axes["torso"]
    shoulder = _mid(points, "shoulder")
    width = abs(points["left_shoulder"][0]-points["right_shoulder"][0])
    depth = hip[1]-shoulder[1]
    u = np.clip((y-shoulder[1])/depth, 0, 1)
    mid = shoulder[0]+(hip[0]-shoulder[0])*u
    rel = np.abs(x-mid)
    hem = hip[1] + depth*(.13-.125*np.minimum(1, rel/(width*.75))**2)
    owner = np.full(len(x), PARTS.index("torso"), dtype=np.int8)
    for side in SIDES:
        suffix = "_"+side[0]
        s, elbow = axes["upper_arm"+suffix]
        wrist = axes["lower_arm"+suffix][1]
        pelvis, knee = axes["thigh"+suffix]
        ankle = axes["calf"+suffix][1]
        direction = 1 if s[0] > shoulder[0] else -1
        on_side = (x-mid)*direction >= 0
        leg = on_side & (y >= hem)
        below_knee = (x-knee[0])*(ankle[0]-pelvis[0]) + (y-knee[1])*(ankle[1]-pelvis[1]) >= 0
        owner[leg] = PARTS.index("thigh"+suffix)
        owner[leg & below_knee] = PARTS.index("calf"+suffix)

        center = np.interp(y, (s[1], elbow[1], wrist[1]), (s[0], elbow[0], wrist[0]))
        seam = np.maximum(.47*width, (center-mid)*direction-.28*width)
        arm = on_side & (rel >= seam) & (y < wrist[1]+.43*depth) & (y > s[1]-.24*depth)
        below_elbow = (x-elbow[0])*(wrist[0]-s[0]) + (y-elbow[1])*(wrist[1]-s[1]) >= 0
        owner[arm] = PARTS.index("upper_arm"+suffix)
        owner[arm & below_elbow] = PARTS.index("lower_arm"+suffix)
    owner[(y <= neck[1]) & ((rel < .78*width) | (y < points["nose"][1]))] = PARTS.index("head")
    return owner


def _arm_seam(alpha, trunk, shoulder, elbow, wrist, width, depth, sign):
    """Follow the air gap beside each sleeve, including the full hand silhouette."""
    first = int(shoulder[1]+.16*depth)
    last = min(alpha.shape[0], int(wrist[1]+depth*.44))
    rows = np.arange(first, last)
    axis = np.interp(rows, [shoulder[1], elbow[1], wrist[1]],
                     [shoulder[0], elbow[0], wrist[0]])
    # Interpolate from the shoulder to the first opening. Further down, look
    # for the first sustained gap between the trunk and the hand, not fingers.
    anchors = [shoulder[1]]
    borders = [shoulder[0]+width*(.14 if sign > 0 else .105)]
    for j, y in enumerate(rows):
        a = int(trunk[y]+sign*.28*width)
        b = int(axis[j])
        strip = alpha[y, a:b:sign] >= 8
        if not strip.size:
            continue
        limits = np.flatnonzero(np.diff(np.r_[True, strip, True])).reshape(-1, 2)
        for lo, hi in limits:
            if hi-lo >= max(2, width*.025) and strip[hi:].any():
                anchors.append(y)
                borders.append(a+sign*(lo+hi)/2)
                break
    if len(anchors) == 1:
        anchors.append(wrist[1])
        borders.append((wrist[0]+trunk[int(wrist[1])])*.5)
    return np.interp(np.arange(len(trunk)), anchors, borders)


def _walk_owners(x, y, axes, points, alpha):
    """Partition a right-facing figure using projected limb axes and a curved hip seam."""
    mid = _mid(points, "shoulder")
    hip, neck = axes["torso"]
    length = hip[1]-mid[1]
    width = points["left_shoulder"][0]-points["right_shoulder"][0]
    ids = np.full(len(x), PARTS.index("torso"), dtype=np.int8)

    def centre(a, b, c):
        return np.interp(y, [a[1], b[1], c[1]], [a[0], b[0], c[0]])

    legs = [centre(*axes["thigh"+s], axes["calf"+s][1]) for s in ("_l", "_r")]
    crotch = (legs[0]+legs[1])*.5
    trunk = np.interp(np.arange(alpha.shape[0]), [neck[1], mid[1], hip[1]], [neck[0], mid[0], hip[0]])
    for suffix, sign in (("_l", 1), ("_r", -1)):
        pelvis, knee = axes["thigh"+suffix]
        ankle = axes["calf"+suffix][1]
        edge_ratio = np.minimum(1, np.abs(x-crotch)/(.72*width))
        hip_edge = pelvis[1]+length*(.065-.08*edge_ratio**2)
        leg = (x >= crotch if sign == 1 else x < crotch) & (y >= hip_edge)
        ids[leg] = PARTS.index("thigh"+suffix)
        split = (x-knee[0])*(ankle[0]-pelvis[0]) + (y-knee[1])*(ankle[1]-pelvis[1])
        ids[leg & (split >= 0)] = PARTS.index("calf"+suffix)
        shoulder, elbow = axes["upper_arm"+suffix]
        wrist = axes["lower_arm"+suffix][1]
        edge = _arm_seam(alpha, trunk, shoulder, elbow, wrist, width, length, sign)
        # The near sleeve has a rounded shoulder. Keep the far shoulder and
        # collar under the torso to avoid duplicating the neckline on rotation.
        cap = np.hypot(x-shoulder[0], y-shoulder[1]) < width*.21
        sleeve = (y >= shoulder[1]) | (cap & (sign < 0))
        hand_limit = wrist[1]+length*.44
        arm = sleeve & ((x-edge[y])*sign > 0) & (y < hand_limit)
        ids[arm] = PARTS.index("upper_arm"+suffix)
        split = (x-elbow[0])*(wrist[0]-shoulder[0]) + (y-elbow[1])*(wrist[1]-shoulder[1])
        ids[arm & (split >= 0)] = PARTS.index("lower_arm"+suffix)
    ids[y < neck[1]] = PARTS.index("head")
    return ids


def _front_owners_airgap(x, y, axes, points, alpha):
    """Air-gap-aware front A-pose partitioning so thick/muscular arms never leak slivers onto torso."""
    owner = _classify(x, y, axes, points)
    hip, neck = axes["torso"]
    shoulder_mid = _mid(points, "shoulder")
    width = abs(points["left_shoulder"][0] - points["right_shoulder"][0])
    depth = hip[1] - shoulder_mid[1]
    trunk = np.interp(
        np.arange(alpha.shape[0]),
        [neck[1], shoulder_mid[1], hip[1]],
        [neck[0], shoulder_mid[0], hip[0]],
    )
    torso_id = PARTS.index("torso")
    for side in SIDES:
        suffix = "_" + side[0]
        s, elbow = axes["upper_arm" + suffix]
        wrist = axes["lower_arm" + suffix][1]
        sign = 1 if s[0] > shoulder_mid[0] else -1
        edge = _arm_seam(alpha, trunk, s, elbow, wrist, width, depth, sign)
        in_arm_band = (y < wrist[1] + 0.45 * depth) & (y > s[1] - 0.24 * depth)
        outside_gap = (x - edge[y]) * sign > 0
        # Reassign any torso-labeled pixel beyond the air-gap seam to the arm,
        # and keep upper/lower split perpendicular to the shoulder->wrist axis.
        arm = in_arm_band & outside_gap & (
            (owner == torso_id)
            | (owner == PARTS.index("upper_arm" + suffix))
            | (owner == PARTS.index("lower_arm" + suffix))
        )
        below_elbow = (x - elbow[0]) * (wrist[0] - s[0]) + (y - elbow[1]) * (wrist[1] - s[1]) >= 0
        owner[arm] = PARTS.index("upper_arm" + suffix)
        owner[arm & below_elbow] = PARTS.index("lower_arm" + suffix)
    return owner


def _chibi_torso_side_edge(alpha, trunk, shoulder, elbow, hip_y, width, length, sign):
    """Locate the true torso side wall below the armpit for chunky 3/4 stylized characters.

    Unlike `_arm_seam`, which takes the midpoint of an air gap and can drift into a
    horizontally extended arm, this traces the actual outer chest/waist contour so the
    far arm is never stolen by `torso` and raised near shoulder pauldrons stay intact.
    """
    h, w_img = alpha.shape
    y_start = int(np.clip(round(shoulder[1] + 0.15 * length), 0, h - 1))
    y_end = int(np.clip(round(hip_y + 0.05 * length), y_start + 1, h))
    pit_rows, pit_xs = [], []
    elbow_dist = abs(elbow[0] - trunk[int(np.clip(round(elbow[1]), 0, h - 1))])
    max_torso_reach = max(0.55 * width, min(0.85 * width, elbow_dist - 0.05 * width))
    for y in range(y_start, y_end):
        cx = int(np.clip(round(trunk[y]), 0, w_img - 1))
        limit = int(np.clip(round(cx + sign * (max_torso_reach + 0.35 * width)), 0, w_img - 1))
        if cx == limit:
            continue
        strip = alpha[y, cx:limit:sign] >= 16
        runs = np.flatnonzero(np.diff(np.r_[True, strip, True])).reshape(-1, 2)
        for lo, hi in runs:
            if lo >= max(4, int(0.15 * width)) and (hi - lo) >= 4:
                edge_x = cx + sign * lo
                if abs(edge_x - cx) <= max_torso_reach:
                    pit_rows.append(y)
                    pit_xs.append(edge_x)
                break
    if pit_rows:
        y_pit = pit_rows[0]
        sample = min(40, len(pit_rows))
        dists = [abs(px - trunk[py]) for py, px in zip(pit_rows[:sample], pit_xs[:sample])]
        x_pit = float(trunk[y_pit] + sign * float(np.percentile(dists, 25)))
    else:
        y_pit = int(round(shoulder[1] + 0.45 * length))
        x_pit = float(shoulder[0] - sign * 0.02 * width)

    if sign > 0:
        # Far arm (behind torso): seam hugs the right chest wall cleanly from shoulder to armpit.
        top_x = max(shoulder[0] + 0.02 * width, x_pit - 4.0)
        sh_x = max(shoulder[0] + 0.04 * width, x_pit)
        anchors_y = [shoulder[1] - 0.16 * length, shoulder[1], y_pit]
        anchors_x = [top_x, sh_x, x_pit + 2.0]
    else:
        # Near arm (in front of torso): keep full shoulder/pauldron intact on upper_arm_r.
        top_x = shoulder[0] + 0.16 * width
        sh_x = shoulder[0] + 0.35 * width
        anchors_y = [shoulder[1] - 0.35 * length, shoulder[1] + 0.08 * length, y_pit]
        anchors_x = [top_x, sh_x, x_pit - 2.0]

    for py, px in zip(pit_rows[::8], pit_xs[::8]):
        if py > anchors_y[-1] + 12:
            clamped = min(px, x_pit + 6.0) if sign > 0 else max(px, x_pit - 6.0)
            anchors_y.append(py)
            anchors_x.append(clamped + sign * 2.0)

    return np.interp(np.arange(h), anchors_y, anchors_x)


def _walk_owners_chibi(x, y, axes, points, alpha):
    """Partition a chunky 3-4 head right-facing figure without slicing pauldrons or far arms."""
    mid = _mid(points, "shoulder")
    hip, neck = axes["torso"]
    length = hip[1] - mid[1]
    width = points["left_shoulder"][0] - points["right_shoulder"][0]
    ids = np.full(len(x), PARTS.index("torso"), dtype=np.int8)

    def centre(a, b, c):
        return np.interp(y, [a[1], b[1], c[1]], [a[0], b[0], c[0]])

    legs = [centre(*axes["thigh" + s], axes["calf" + s][1]) for s in ("_l", "_r")]
    crotch = (legs[0] + legs[1]) * 0.5
    trunk = np.interp(np.arange(alpha.shape[0]), [neck[1], mid[1], hip[1]], [neck[0], mid[0], hip[0]])

    for suffix, sign in (("_l", 1), ("_r", -1)):
        pelvis, knee = axes["thigh" + suffix]
        ankle = axes["calf" + suffix][1]
        edge_ratio = np.minimum(1, np.abs(x - crotch) / (0.72 * width))
        hip_edge = pelvis[1] + length * (0.065 - 0.08 * edge_ratio ** 2)
        leg = (x >= crotch if sign == 1 else x < crotch) & (y >= hip_edge)
        ids[leg] = PARTS.index("thigh" + suffix)
        split = (x - knee[0]) * (ankle[0] - pelvis[0]) + (y - knee[1]) * (ankle[1] - pelvis[1])
        ids[leg & (split >= 0)] = PARTS.index("calf" + suffix)

    # Detect the neck-shoulder air gap on the back/left side so raised pauldrons stay on upper_arm_r.
    h_img, w_img = alpha.shape
    head_left_bound = points["right_shoulder"][0] + 0.14 * width
    y_scan_lo = int(np.clip(round(neck[1] - 0.14 * length), 0, h_img - 1))
    y_scan_hi = int(np.clip(round(neck[1] - 0.02 * length), y_scan_lo + 1, h_img))
    gap_xs = []
    for yy in range(y_scan_lo, y_scan_hi):
        nx = int(np.clip(round(neck[0]), 0, w_img - 1))
        sx = int(np.clip(round(points["right_shoulder"][0] - 0.35 * width), 0, w_img - 1))
        if nx > sx:
            strip = alpha[yy, nx:sx:-1] >= 16
            runs = np.flatnonzero(np.diff(np.r_[True, strip, True])).reshape(-1, 2)
            for lo, hi in runs:
                if lo >= 5 and (hi - lo) >= 3 and strip[hi:].any():
                    gap_xs.append(nx - (lo + hi) * 0.5)
                    break
    if gap_xs:
        head_left_bound = float(np.median(gap_xs))

    leg_ids = {PARTS.index(k) for k in ("thigh_l", "thigh_r", "calf_l", "calf_r")}
    not_leg = ~np.isin(ids, list(leg_ids))
    for suffix, sign in (("_l", 1), ("_r", -1)):
        shoulder, elbow = axes["upper_arm" + suffix]
        wrist = axes["lower_arm" + suffix][1]
        seam = _chibi_torso_side_edge(alpha, trunk, shoulder, elbow, hip[1], width, length, sign)
        top_limit = shoulder[1] - (0.38 * length if sign < 0 else 0.18 * length)
        hand_limit = max(wrist[1], elbow[1]) + 0.44 * length
        arm = not_leg & (y >= top_limit) & (y < hand_limit) & ((x - seam[y]) * sign > 0)
        if sign < 0:
            arm &= ~((y < neck[1]) & (x >= head_left_bound))
        ids[arm] = PARTS.index("upper_arm" + suffix)
        vx = (wrist[0] - elbow[0]) * 0.65 + (wrist[0] - shoulder[0]) * 0.35
        vy = (wrist[1] - elbow[1]) * 0.65 + (wrist[1] - shoulder[1]) * 0.35
        split = (x - elbow[0]) * vx + (y - elbow[1]) * vy
        ids[arm & (split >= 0)] = PARTS.index("lower_arm" + suffix)

    pauldron_top = points["right_shoulder"][1] - 0.38 * length
    is_head = (y < neck[1]) & ((y < pauldron_top) | (x >= head_left_bound))
    ids[is_head] = PARTS.index("head")
    return ids


def _connected_owners(alpha, axes, points, walk, protect_chest=False, use_airgap=False, stylized_chibi=False):
    y, x = np.nonzero(alpha)
    owner = np.full(alpha.shape, -1, dtype=np.int8)
    if walk:
        if stylized_chibi:
            owner[y, x] = _walk_owners_chibi(x, y, axes, points, alpha)
        else:
            owner[y, x] = _walk_owners(x, y, axes, points, alpha)
    elif use_airgap:
        owner[y, x] = _front_owners_airgap(x, y, axes, points, alpha)
    else:
        owner[y, x] = _classify(x, y, axes, points)
    if protect_chest:
        zone = (
            caps.chest_zone(owner.shape, axes, stylized_chibi=True)
            if stylized_chibi
            else caps.chest_zone(owner.shape, axes)
        )
        owner[zone & (alpha > 0)] = PARTS.index('torso')
    # Reassign detached material to the nearest principal region, without
    # throwing away silhouette pixels or filling in hidden surfaces.
    detached = np.zeros(alpha.shape, dtype=bool)
    for idx in range(len(PARTS)):
        # A sub-visible matte bridge must not attach a visible rim pixel to
        # a different moving bone. Reassign it without removing any alpha.
        region = owner == idx
        if protect_chest and (alpha[region] >= 16).any():
            region &= alpha >= 16
        labels, count = ndi.label(region, structure=np.ones((3, 3)))
        if count == 0:
            raise ValueError(f"empty rig part: {PARTS[idx]}")
        if count > 1:
            main = np.argmax(np.bincount(labels.ravel())[1:])+1
            detached |= (labels > 0) & (labels != main)
    if detached.any():
        excluded = detached | (owner < 0)
        if protect_chest:
            excluded |= alpha < 16
        indices = ndi.distance_transform_edt(excluded, return_distances=False, return_indices=True)
        owner[detached] = owner[tuple(indices[:, detached])]
    return owner


def _split_feet(owner, alpha, axes, points):
    """Split each connected boot along the normal of its own ankle-knee axis."""
    labels, tags, start = _leg_regions(alpha >= 8, points)
    legs = owner[start:]
    calf_ids = [PARTS.index("calf_"+s[0]) for s in SIDES]
    # A long toe can project past the midpoint between the ankles. Assign
    # visible pixels by connected component, then attach faint matte edges.
    below = np.isin(legs, calf_ids)
    for tag, idx in zip(tags, calf_ids):
        legs[below & (labels == tag)] = idx
    fringe = below & ~np.isin(labels, tags)
    if fringe.any():
        near = ndi.distance_transform_edt(~(below & ~fringe), return_distances=False,
                                          return_indices=True)
        legs[fringe] = legs[tuple(near[:, fringe])]

    for side, idx in zip(SIDES, calf_ids):
        suffix = "_"+side[0]
        knee, ankle = axes["calf"+suffix]
        dx, dy = np.subtract(ankle, knee)
        y, x = np.nonzero(owner == idx)
        length = math.hypot(dx, dy)
        along = ((x-ankle[0])*dx + (y-ankle[1])*dy)/length
        across = ((x-ankle[0])*dy - (y-ankle[1])*dx)/length
        distal = along >= 0
        # A flared heel or a pointed upturned toe may extend above the
        # ankle plane. Keep that projecting lip on the foot, not the shin.
        shaft = (y >= ankle[1]-.19*dy) & (y < ankle[1]-.14*dy) & (alpha[y, x] >= 128)
        if shaft.any():
            lo, hi = np.percentile(across[shaft], (1, 99))
            for overhang in (across < lo-1, across > hi+1):
                # Ignore a projecting calf cuff that ends above ankle level.
                if (overhang & (np.abs(y-ankle[1]) <= 1) & (alpha[y, x] >= 32)).any():
                    distal |= overhang & (y >= ankle[1]-.14*dy)
        name = "foot"+suffix
        owner[y[distal], x[distal]] = PARTS_12.index(name)
        # COCO-17 has no toe marker. Estimate the end of the bone on the
        # midline of the visible toe box, excluding translucent outliers.
        boot = distal & (y >= ankle[1]) & (alpha[y, x] >= 32)
        if not boot.any():
            raise ValueError("empty boot: "+side)
        edge, tip = np.percentile(x[boot], (90, 99))
        mid = np.percentile(y[boot & (x >= edge)], (10, 90)).mean()
        axes[name] = ankle, (float(tip), float(mid))


def _joint_padding(owner, axes, padding, alpha, walk):
    regions = {name: owner == i for i, name in enumerate(PARTS)}
    if padding == 0:
        return regions
    shared = np.zeros_like(alpha, dtype=bool)
    joints = [("torso", "head")]
    for suffix in ("_l", "_r"):
        joints.extend([("torso", "upper_arm"+suffix), ("upper_arm"+suffix, "lower_arm"+suffix),
                       ("torso", "thigh"+suffix), ("thigh"+suffix, "calf"+suffix)])
    for parent, child in joints:
        x, y = map(round, axes[child][0])
        radius = 4*padding
        box = np.s_[max(0, y-radius):y+radius+1, max(0, x-radius):x+radius+1]
        under, over = owner[box] == PARTS.index(parent), owner[box] == PARTS.index(child)
        if not under.any() or not over.any():
            continue
        solid = alpha[box] >= 224
        if walk:
            # Round caps at the hinge, limited to the two adjacent pieces.
            yy, xx = np.ogrid[box]
            distance = np.hypot(xx-x, yy-y)
            solid &= distance <= 3.2*padding
        for part, own, neighbor in ((parent, under, over), (child, over, under)):
            depth = padding
            if walk:
                depth = np.maximum(padding, 2.9*padding-distance)
            extension = neighbor & solid & ~shared[box] & (ndi.distance_transform_edt(~own) <= depth)
            # A matte often oscillates between 254 and 255. Keep only padding
            # that can be reached from the actual piece without crossing a gap.
            connected = ndi.binary_propagation(own, structure=np.ones((3, 3)), mask=own | extension)
            regions[part][box] |= connected
            shared[box] |= connected & ~own
    return regions


def _part(name, bone, layer, axes):
    box = layer.getchannel("A").getbbox()
    if not box:
        raise ValueError(f"empty rig part: {name}")
    return RigPart(name, bone, layer.crop(box), box[0], box[1], axes[bone][0])


def _overlap_parts(pixels, owners, axes, overlap_px, walk):
    alpha = pixels[..., 3]
    regions = _joint_padding(owners, axes, overlap_px, alpha, walk)
    # Split the transmittance of shared pixels so that source-over restores
    # exactly the original alpha, including near-opaque soft masks.
    shared = np.sum(list(regions.values()), axis=0, dtype=np.uint8) == 2
    values = np.arange(256)
    product = 255*(255-values)
    first = np.rint(np.sqrt(product)).astype(int)
    second = np.rint(product/np.maximum(first, 1)).astype(int)
    parts = {}
    for idx, (name, selected) in enumerate(regions.items()):
        layer = np.zeros_like(pixels)
        layer[selected] = pixels[selected]
        reuse = selected & shared
        layer[..., 3][reuse] = 255-np.where(owners[reuse] == idx, first[alpha[reuse]], second[alpha[reuse]])
        parts[name] = _part(name, name, Image.fromarray(layer), axes)
    return parts


def slice_character_parts(image: Image.Image, keypoints, *, rig_view=FRONT,
                          overlap_px=None, extra_layers=None, joint_caps=True,
                          articulated_feet=None, front_joint_caps=False,
                          stylized_chibi=False) -> Slices:
    """Optional full-canvas RGBA layers replace same-name parts or append on a chosen bone.

    Additional entries are either an image (defaults to torso) or a (bone, image) pair.
    Right-facing rigs include articulated feet by default. Set articulated_feet=False
    for the ten-part capped version or joint_caps=False for the original overlap rig.
    Front rigs always use their original ten parts.
    """
    walk = rig_view == THREE_QUARTER
    gate = validate_rig_view(image, keypoints, rig_view, stylized_chibi=stylized_chibi)
    if not gate["passed"]:
        raise ValueError("rig gate: " + ", ".join(gate["issues"]))
    points = gate["keypoints"]
    axes = _segments(points)
    if overlap_px is None:
        overlap_px = max(2, round(math.dist(*axes["torso"])*(.056 if walk else .043)))
    if type(overlap_px) is not int or not 0 <= overlap_px <= max(image.size)//8:
        raise ValueError("invalid overlap")
    pixels = np.asarray(image)
    alpha = pixels[..., 3]
    owners = _connected_owners(alpha, axes, points, walk, protect_chest=walk and joint_caps,
                               use_airgap=(not walk) and front_joint_caps,
                               stylized_chibi=stylized_chibi)
    metrics = None
    if walk and joint_caps:
        names, order = PARTS, caps.ORDER
        if articulated_feet is not False:
            _split_feet(owners, alpha, axes, points)
            names, order = PARTS_12, caps.ORDER_12
        layers, metrics = caps.synthesize(pixels, owners, axes, names, stylized_chibi=stylized_chibi)
        parts = {name: _part(name, name, Image.fromarray(layers[name]), axes)
                 for name in order}
    elif (not walk) and joint_caps and front_joint_caps:
        layers, metrics = caps.synthesize_front(pixels, owners, axes, PARTS)
        parts = {name: _part(name, name, Image.fromarray(layers[name]), axes)
                 for name in caps.FRONT_ORDER}
    else:
        parts = _overlap_parts(pixels, owners, axes, overlap_px, walk)
        if walk:
            parts = {name: parts[name] for name in WALK_PARTS}

    for name, value in (extra_layers or {}).items():
        store._token(name)
        if name not in parts and name.casefold() in {k.casefold() for k in parts}:
            raise ValueError("ambiguous part name")
        bone, img = value if isinstance(value, tuple) else (name if name in axes else "torso", value)
        if bone not in axes or not isinstance(img, Image.Image) or img.mode != "RGBA" or img.size != image.size:
            raise ValueError("extra layer needs a known bone and a full-canvas RGBA image")
        parts[name] = _part(name, bone, img, axes)
    return Slices(parts, rig_preview(image, points), _sheet(parts), overlap_px, joint_caps=metrics, axes=axes)


def _json(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode()


def reference_name(spec: CharacterSpec):
    return f"GameAsset_{store._token(spec.run_id)}_{store._token(spec.asset_id)}_apose.png"


def _publish_reference(root, spec, png):
    path = store._inside(Path(root), reference_name(spec))
    if path.exists():
        with Image.open(path) as existing:
            if (existing.info.get("run_id"), existing.info.get("asset_id"),
                    existing.info.get("source")) != (spec.run_id, spec.asset_id, "character_rig"):
                raise FileExistsError("reference path belongs to another image")
    store._atomic_write(path, png)


def render_walk_cycle(bundle_dir) -> walk_cycle.WalkPreview:
    """Replay exported PNGs using the same skeleton, attachment offsets and walk keys."""
    folder = Path(bundle_dir)
    skeleton = json.loads((folder / "spine_skeleton.json").read_text("utf8"))
    layout = json.loads((folder / "parts.json").read_text("utf8"))
    png = {part["path"]: store._inside(folder, part["path"]).read_bytes()
           for part in layout["layers"]}
    return walk_cycle.render(skeleton, layout, png)


def sheet_preview(slices):
    """Stack both sheets in the existing V3 port without changing its signature."""
    if slices.walk is None:
        return slices.parts_sheet
    a, b = slices.parts_sheet, slices.walk.sheet
    scaled = b.resize((a.width, round(b.height*a.width/b.width)), Image.Resampling.LANCZOS)
    panel = _panel((a.width, a.height+scaled.height))
    panel.paste(a)
    panel.paste(scaled, (0, a.height))
    return panel


def export_2d_rig_bundle(output_root, spec: CharacterSpec, image: Image.Image, keypoints, *,
                         extra_layers=None, overlap_px=None, input_root=None, detector="external",
                         joint_caps=True, hand_review=None, articulated_feet=None,
                         front_joint_caps=False, stylized_chibi=False, include_idle=False):
    """Validate first, then publish a versioned bundle and update the run under a file lock."""
    if spec.tier not in tiering.LEVELS:
        raise ValueError("one character per rig required")
    folder = store._inside(Path(output_root), store._token(spec.run_id))
    store._token(spec.asset_id)
    walking = spec.rig_view == THREE_QUARTER
    gate = validate_rig_view(image, keypoints, spec.rig_view, stylized_chibi=stylized_chibi)
    if not gate["passed"]:
        raise ValueError("rig gate: " + ", ".join(gate["issues"]))
    if hand_review is not None:
        if not walking or not isinstance(hand_review, dict) or hand_review.get("passed") is not True:
            raise ValueError("hand_review requires a passed right-facing hand check")
        gate["hand_review"] = hand_review
    slices = slice_character_parts(image, keypoints, rig_view=spec.rig_view,
                                   overlap_px=overlap_px, extra_layers=extra_layers, joint_caps=joint_caps,
                                   articulated_feet=articulated_feet, front_joint_caps=front_joint_caps,
                                   stylized_chibi=stylized_chibi)
    bones = spine_json(image.size, slices.axes, slices.parts)
    layers = [p.metadata() for p in slices.parts.values()]
    source = dict(seed=spec.seed, final_prompt=spec.apose_prompt, detector=detector)
    layout = dict(origin="top-left", size=image.size, overlap_px=slices.overlap_px, layers=layers)
    attachments = {f"parts/{key}.png": store._png(layer.image, {})
                   for key, layer in slices.parts.items()}
    contract = asdict(spec)
    if "foot_l" in slices.axes:
        contract["articulated_feet"] = source["articulated_feet"] = True
    if slices.joint_caps is not None:
        layout["joint_caps"] = slices.joint_caps
        source["joint_caps"] = True
        contract["joint_caps"] = slices.joint_caps
    if walking:
        source["rig_view"] = spec.rig_view
        bones["animations"]["walk"] = walk_cycle.walk_animation(bones, slices.parts)
        walk = walk_cycle.render(bones, layout, attachments)
        slices = replace(slices, walk=walk)
        attachments.update({
            "walk_cycle_sheet.png": store._png(walk.sheet, {}),
            "walk_cycle.gif": walk.gif,
            "walk_joints.png": store._png(walk.detail, {}),
        })
        if include_idle:
            bones["animations"]["idle"] = walk_cycle.idle_animation(bones, slices.parts)
            idle = walk_cycle.render_idle(bones, layout, attachments)
            idle_rgba = walk_cycle.rgba_frames(bones, layout, attachments, anim="idle")
            walk_rgba = walk_cycle.rgba_frames(bones, layout, attachments, anim="walk")
            preview_html = walk_cycle.build_interactive_anim_html(spec.name, idle_rgba, walk_rgba)
            attachments.update({
                "idle_cycle_sheet.png": store._png(idle.sheet, {}),
                "idle_cycle.gif": idle.gif,
                "character_anim_preview.html": preview_html.encode("utf-8"),
            })
        contract["walk_files"] = {p: hashlib.sha256(v).hexdigest() for p, v in attachments.items()}
    else:
        # Existing front signatures and PNG metadata must stay byte-compatible.
        contract.pop("rig_view")
    psd = layered_psd(image.size, slices.parts)
    readback = read_psd_layers(psd)
    for part, (name, x, y, layer) in zip(slices.parts.values(), readback, strict=True):
        if ((part.name, part.x, part.y, part.image.size) != (name, x, y, layer.size)
                or part.image.tobytes() != layer.tobytes()):
            raise ValueError("PSD layer round trip failed")
    version = 2 if "articulated_feet" in contract else 1
    signature = digest(dict(version=version, spec=contract, gate=gate, detector=detector, layers=layers,
                            pixels=hashlib.sha256(image.tobytes()).hexdigest(),
                            psd=hashlib.sha256(psd).hexdigest(), spine=bones))[:16]
    rel = f"characters/{spec.tier}/{spec.asset_id}/{signature}"
    meta = dict(run_id=spec.run_id, asset_id=spec.asset_id, plan_signature=signature,
                source="character_rig", provenance=source)
    png = store._png(image, meta)
    thumbs = store.previews(image)
    base = "three_quarter_right" if walking else "apose"
    payload = {
        base+".png": png, "rig_preview.png": store._png(slices.rig_preview, {}),
        "parts_sheet.png": store._png(slices.parts_sheet, {}), "character_rig.psd": psd,
        "spine_skeleton.json": _json(bones), "rig_report.json": _json(gate),
        "parts.json": _json(layout),
        f"_thumb64/{base}_64px.png": store._png(thumbs.thumb64, meta),
        f"_thumb128/{base}_128px.png": store._png(thumbs.thumb128, meta),
    }
    if hand_review is not None:
        from .hand_review import hand_panel

        payload["hand_review.json"] = _json(hand_review)
        payload["hand_detail.png"] = store._png(hand_panel(image, gate["keypoints"]), {})
    payload.update(attachments)
    item = dict(asset_id=spec.asset_id, name=spec.name, asset_type="character", tier=spec.tier,
                plan_signature=signature, status="completed", attempts=1, selected_file=f"{rel}/{base}.png",
                thumbnail_file=f"{rel}/_thumb64/{base}_64px.png", provenance=source,
                rig_gate=gate, export_dir=rel, parts=layers,
                files={k: hashlib.sha256(v).hexdigest() for k, v in payload.items()})
    if walking:
        item.update(rig_view=spec.rig_view, walk_sheet=rel+"/walk_cycle_sheet.png",
                    walk_gif=rel+"/walk_cycle.gif", joint_preview=rel+"/walk_joints.png")
    folder.mkdir(parents=True, exist_ok=True)
    with FileLock(str(store._inside(folder, ".manifest.lock")), timeout=30):
        manifest = store._inside(folder, "manifest.json")
        data = store._read_run(manifest, spec.run_id, spec.style_profile)
        index = {entry["asset_id"]: entry for entry in data["items"]}
        if any(k != spec.asset_id and k.casefold() == spec.asset_id.casefold() for k in index):
            raise ValueError("case-insensitive character ID collision")
        if spec.asset_id in index and ("rig_gate" not in index[spec.asset_id] or
                                       index[spec.asset_id].get("rig_view", FRONT) != spec.rig_view):
            raise ValueError("choose a separate rig run_id")
        for name, blob in payload.items():
            path = store._inside(folder, rel+"/"+name)
            if not path.exists() or path.read_bytes() != blob:
                store._atomic_write(path, blob)
        if input_root is not None and not walking:
            _publish_reference(input_root, spec, png)
        index[spec.asset_id] = item
        data["items"] = [index[k] for k in sorted(index)]
        store._atomic_write(manifest, _json(data))
    return item, slices
