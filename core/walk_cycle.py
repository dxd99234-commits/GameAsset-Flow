"""Walk timelines, forward kinematics and CPU previews from the same Spine setup pose."""

import json
import math
from dataclasses import dataclass
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw, ImageFont

STEPS = 8
FRAME_MS = 100
IDLE_FRAME_MS = 140
BG = "#e9e4d7"
INK = "#112631"
MINT = "#71d8c1"
PHASES = ("CONTACT", "DOWN", "PASS", "UP")
IDLE_PHASES = ("INHALE", "EXPAND", "PEAK", "HOLD", "EXHALE", "RELAX", "REST", "RISE")


def _rotate(x, y, angle):
    c, s = math.cos(angle), math.sin(angle)
    return x*c-y*s, x*s+y*c


def _world(skeleton, index=None, anim="walk"):
    """Local Spine rotations add to the setup pose. Output is y-up in radians."""
    tracks = skeleton["animations"][anim]["bones"] if index is not None else {}
    result = {}
    for bone in skeleton["bones"]:
        name = bone["name"]
        ox, oy, base = result[bone["parent"]] if "parent" in bone else (0, 0, 0)
        modifiers = tracks.get(name, {})
        shift = modifiers["translate"][index] if "translate" in modifiers else {}
        angle = modifiers["rotate"][index]["value"] if "rotate" in modifiers else 0
        x, y = _rotate(bone.get("x", 0)+shift.get("x", 0), bone.get("y", 0)+shift.get("y", 0), base)
        result[name] = (x+ox, y+oy, base+math.radians(bone.get("rotation", 0)+angle))
    return result


def _short(degrees):
    return (degrees+180) % 360-180


def _keys(values, kind="value", frame_ms=FRAME_MS):
    # One closing sample at the period gives interpolation back to contact.
    return [{"time": round(i*frame_ms/1000, 4), kind: round(float(values[i % STEPS]), 6)}
            for i in range(STEPS+1)]


# Degrees above the ground in Spine's y-up frame, starting on heel strike.
SOLE_PITCH = (12., 0., 0., -12., -22., -18., -4., 8.)
ANKLE_LIMITS = (-35., 30.)


def _pixels(part):
    y, x = np.nonzero(np.asarray(part.image.getchannel("A")) >= 32)
    return x+part.x+.5-part.pivot[0], part.pivot[1]-part.y-y-.5


def sole_angle(image, ankle_y):
    """Fit the outsole, not the ankle-to-toe bone. Trim both curved extremities."""
    y, x = np.nonzero(np.asarray(image.getchannel("A")) >= 32)
    line = np.full(image.width, -1)
    valid = y+.5 >= ankle_y
    np.maximum.at(line, x[valid], y[valid])
    columns = np.flatnonzero(line >= 0)
    if len(columns) < 2:
        raise ValueError("no measurable boot sole below ankle")
    trim = math.ceil(.09*(len(columns)-1)) if len(columns) >= 5 else 0
    columns = columns[trim:len(columns)-trim]
    slope = np.polyfit(columns, -line[columns], 1)[0]
    return math.degrees(math.atan(slope))


def _ankle_motion(rest, parts, tracks):
    """Plan projected strides first, then solve local foot pitch and floor contact."""
    sockets = {}
    for suffix in ("_r", "_l"):
        hip, knee, ankle = (rest[k+suffix][:2] for k in ("thigh", "calf", "foot"))
        sockets[suffix] = math.dist(hip, knee), math.dist(knee, ankle)
    reach = min(a+b for a, b in sockets.values())
    # Horizontal heel roll, planted travel, toe push and forward recovery.
    path = (.207, .104, -.045, -.142, -.245, -.213, -.020, .155)
    flexion = (9, 28, 14, 13, 23, 47, 51, 24)
    motion = {"bones": tracks}
    soles = {}
    for side, delay in (("_r", 0), ("_l", 4)):
        thigh, calf, foot = (n+side for n in ("thigh", "calf", "foot"))
        a, b = sockets[side]
        base = math.degrees(rest[thigh][2])
        bind = math.degrees(rest[calf][2])-base
        # Preserve part of the projected socket separation through crossover.
        offset = np.clip((rest[thigh][0]-rest["hip"][0])*.76, -.12*reach, .12*reach)
        soles[foot] = _pixels(parts[foot])
        pitch = sole_angle(parts[foot].image, parts[foot].pivot[1]-parts[foot].y)
        thigh_keys, knee_keys, ankle_keys = [], [], []
        for i in range(STEPS):
            phase = (i+delay) % STEPS
            bend = math.radians(flexion[phase])
            # Solve the projected two-bone triangle at the chosen knee flexion.
            dx = path[phase]*reach-offset
            diagonal = math.hypot(a+b*math.cos(bend), b*math.sin(bend))
            femur = math.asin(dx/diagonal)+math.atan2(b*math.sin(bend), a+b*math.cos(bend))
            thigh_keys.append(_short(math.degrees(femur)-90-base))
            knee_keys.append(_short(-flexion[phase]-bind))
            calf_world = base+thigh_keys[-1]+bind+knee_keys[-1]
            change = _short(calf_world-math.degrees(rest[calf][2]))
            # Relative animation keys add to the authored rest rotation.
            angle = _short(SOLE_PITCH[phase]-pitch-change)
            ankle_keys.append(float(np.clip(angle, *ANKLE_LIMITS)))
        tracks[thigh] = {"rotate": _keys(thigh_keys)}
        tracks[calf] = {"rotate": _keys(knee_keys)}
        tracks[foot] = {"rotate": _keys(ankle_keys)}
    return motion, soles, reach


def _ground_feet(rest, animated, soles, reach):
    """Use transformed alpha extrema, with two contacts at each weight transfer."""
    bones = animated["animations"]["walk"]["bones"]
    floor = {name: [] for name in soles}
    for i in range(STEPS):
        world = _world(animated, i)
        for name, (x, y) in soles.items():
            delta = world[name][2]-rest[name][2]
            floor[name].append(float(world[name][1]+_rotate(x, y, delta)[1].min()))
    neutral = min(rest[n][1]+y.min() for n, (_, y) in soles.items())
    # Distribute differences in projected leg length across the two hip sockets.
    centre = sum(floor[n][i] for n in floor for i in (0, 4))/4
    limit = .055*reach
    changes = {n: [] for n in soles}
    lift = []
    for i in range(STEPS):
        stance, swing = ("foot_r", "foot_l") if i < 4 else ("foot_l", "foot_r")
        clearance = (0., .032, .069, .032)[i % 4]*reach
        wanted = centre+(0., .022, -.005, -.019)[i % 4]*reach
        low = max(floor[stance][i], floor[swing][i]-clearance)-limit
        high = min(floor[stance][i], floor[swing][i]-clearance)+limit
        support = np.clip(wanted, low, high) if low <= high else (low+high)*.5
        changes[stance].append(support-floor[stance][i])
        changes[swing].append(support+clearance-floor[swing][i])
        lift.append(neutral-support)
    for name, offsets in changes.items():
        bones["thigh"+name[-2:]]["translate"] = _keys(offsets, "y")
    bones["hip"] = {"translate": _keys(lift, "y")}


def walk_animation(skeleton, parts):
    """Author eight poses relative to the measured axes, in anatomical left/right pairs."""
    rest = _world(skeleton)
    lean = [-.8, -1.8, -1.2, .4]*2
    bones = {
        "torso": {"rotate": _keys(lean)},
        "head": {"rotate": _keys([1.3, 2.1, .5, -.8, 1.1, 1.9, .3, -1])},
    }
    articulated = "foot_r" in rest and "foot_l" in rest
    # Angles from the downward vertical, positive toward screen right.
    thigh = (19, 16, 6, -5, -14, 1, 23, 27)
    bend = (6, 17, 12, 5, 9, 40, 51, 26)
    arm = (-28, -25, -10, 9, 21, 16, 1, -15)
    elbow = (8, 10, 13, 16, 19, 20, 17, 12)
    # Counter the projected separation of the hip sockets so both strides
    # cross the centreline. The shoulder pivots retain their original depth.
    span = rest["thigh_l"][0] - rest["thigh_r"][0]
    reach = sum(math.dist(rest["thigh"+s][:2], rest["calf"+s][:2]) for s in ("_l", "_r"))
    yaw = min(6., math.degrees(math.atan2(span*.42, reach)))
    for side, delay in (("_r", 0), ("_l", STEPS//2)):
        for proximal, distal, angle, flexion, sign in (
            ("thigh", "calf", thigh, bend, -1), ("upper_arm", "lower_arm", arm, elbow, 1)
        ):
            if articulated and proximal == "thigh":
                continue
            parent, child = proximal+side, distal+side
            base = math.degrees(rest[parent][2])
            relative = math.degrees(rest[child][2])-base
            bias = (yaw if side == "_r" else -yaw) if proximal == "thigh" else 0
            swing = [_short(angle[(i+delay) % STEPS]+bias-90-base) for i in range(STEPS)]
            curl = [_short(sign*flexion[(i+delay) % STEPS]-relative) for i in range(STEPS)]
            bones[parent] = {"rotate": _keys(swing)}
            bones[child] = {"rotate": _keys(curl)}
    if articulated:
        motion, soles, reach = _ankle_motion(rest, parts, bones)
        animated = dict(skeleton, animations={"walk": motion})
        _ground_feet(rest, animated, soles, reach)
        return motion
    motion = {"bones": bones}
    animated = dict(skeleton, animations={"walk": motion})
    soles = {}
    for name in ("calf_r", "calf_l"):
        soles[name] = _pixels(parts[name])
    # Account for the sole embedded in each calf when computing hip height.
    # Pose both soles on contact, then transfer weight to the stance leg.
    # Compensate only within the overlap of the hip joint. With no separate
    # foot bones, severe perspective differences cannot be fully corrected.
    floor = {n: [] for n in soles}
    for i in range(STEPS):
        world = _world(animated, i)
        for name, (x, y) in soles.items():
            dy = _rotate(x, y, world[name][2]-rest[name][2])[1]
            floor[name].append(float(world[name][1]+dy.min()))
    neutral = min(rest[n][1]+y.min() for n, (_, y) in soles.items())
    limit = .10*min(math.dist(rest["thigh"+s][:2], rest["calf"+s][:2]) for s in ("_l", "_r"))
    shifts = {"calf_r": [], "calf_l": []}
    lift = []
    for i in range(STEPS):
        stance, free = ("calf_r", "calf_l") if i < STEPS//2 else ("calf_l", "calf_r")
        # Minimum free-foot clearance from contact through toe-off and passing.
        clearance = (0., .55, 1.1, .55)[i % 4]*limit
        delta = (floor[free][i]-floor[stance][i]-clearance)*.5
        adjust = max(-limit, min(limit, delta if clearance == 0 else min(0, delta)))
        shifts[stance].append(adjust)
        shifts[free].append(-adjust)
        lift.append(neutral-min(floor[n][i]+shifts[n][i] for n in shifts))
    for name, offsets in shifts.items():
        bones["thigh"+name[-2:]]["translate"] = _keys(offsets, "y")
    bones["hip"] = {"translate": _keys(lift, "y")}
    return motion


@dataclass(frozen=True)
class WalkPreview:
    sheet: Image.Image
    detail: Image.Image
    gif: bytes


@dataclass(frozen=True)
class IdlePreview:
    sheet: Image.Image
    gif: bytes


def idle_animation(skeleton, parts):
    """Author a grounded 8-frame breathing idle loop in the character's 3/4 stance.

    Both feet stay planted flat on the floor while hip/knees softly breathe, torso gently
    expands, head nods with 1-frame follow-through, and arms sway naturally.
    """
    rest = _world(skeleton)
    articulated = "foot_r" in rest and "foot_l" in rest
    phases = [2.0 * math.pi * i / STEPS for i in range(STEPS)]
    breath = [0.5 * (1.0 - math.cos(p)) for p in phases]  # 0 -> 1 -> 0 smooth curve

    bones = {
        "torso": {"rotate": _keys([1.6 * math.sin(p) for p in phases], frame_ms=IDLE_FRAME_MS)},
        "head": {"rotate": _keys([-2.1 * math.sin(p - math.pi / 4.0) for p in phases], frame_ms=IDLE_FRAME_MS)},
        "upper_arm_r": {"rotate": _keys([3.4 * math.sin(p - 0.35) for p in phases], frame_ms=IDLE_FRAME_MS)},
        "lower_arm_r": {"rotate": _keys([-2.8 * math.sin(p - 0.90) for p in phases], frame_ms=IDLE_FRAME_MS)},
        "upper_arm_l": {"rotate": _keys([-2.8 * math.sin(p - 0.35) for p in phases], frame_ms=IDLE_FRAME_MS)},
        "lower_arm_l": {"rotate": _keys([2.4 * math.sin(p - 0.90) for p in phases], frame_ms=IDLE_FRAME_MS)},
    }
    for side in ("_r", "_l"):
        # Gentle rhythmic knee bend in sync with breathing; ankle counter-rotates so soles stay flat.
        thigh_rot = [2.2 * b for b in breath]
        calf_rot = [-4.4 * b for b in breath]
        bones["thigh" + side] = {"rotate": _keys(thigh_rot, frame_ms=IDLE_FRAME_MS)}
        bones["calf" + side] = {"rotate": _keys(calf_rot, frame_ms=IDLE_FRAME_MS)}
        if articulated:
            bones["foot" + side] = {"rotate": _keys([2.2 * b for b in breath], frame_ms=IDLE_FRAME_MS)}

    motion = {"bones": bones}
    animated = dict(skeleton, animations={"idle": motion})
    sole_names = ("foot_r", "foot_l") if articulated else ("calf_r", "calf_l")
    soles = {n: _pixels(parts[n]) for n in sole_names}
    neutral = min(rest[n][1] + y.min() for n, (_, y) in soles.items())
    lift = []
    for i in range(STEPS):
        world = _world(animated, i, anim="idle")
        lowest = min(
            float(world[n][1] + _rotate(x, y, world[n][2] - rest[n][2])[1].min())
            for n, (x, y) in soles.items()
        )
        lift.append(neutral - lowest)
    bones["hip"] = {"translate": _keys(lift, "y", frame_ms=IDLE_FRAME_MS)}
    return motion


def _place(dst, sprite, cx, cy, angle):
    # Invert the y-up rotation around the region centre for Pillow's y-down grid.
    c, s = math.cos(angle), math.sin(angle)
    w, h = sprite.size
    dx = (abs(w*c)+abs(h*s))/2
    dy = (abs(h*c)+abs(w*s))/2
    left, top = math.floor(cx-dx)-1, math.floor(cy-dy)-1
    box = (math.ceil(2*dx)+3, math.ceil(2*dy)+3)
    x, y = left-cx, top-cy
    tile = sprite.transform(box, Image.Transform.AFFINE,
                            (c, -s, c*x-s*y+w/2, s, c, s*x+c*y+h/2),
                            Image.Resampling.BICUBIC)
    dst.alpha_composite(tile, (left, top))


def _frames(skeleton, layout, textures, anim="walk"):
    w, h = layout["size"]
    pad = max(w, h)//3
    setup = _world(skeleton)
    slots = skeleton["slots"]
    attachments = skeleton["skins"][0]["attachments"]
    layers = layout["layers"]
    if [s["name"] for s in slots] != [p["name"] for p in layers]:
        raise ValueError("draw order differs from exported layers")
    for part in layers:
        name = part["name"]
        x, y, _ = setup[part["bone"]]
        if (math.dist(part["pivot"], (x+w/2, h-y)) > .001 or
                textures[name].size != (part["width"], part["height"])):
            raise ValueError("part pivot or texture does not match skeleton")
    frames, joints = [], []
    for i in range(STEPS):
        world = _world(skeleton, i, anim=anim)
        im = Image.new("RGBA", (w+2*pad, h+2*pad))
        pivots = {k: (x+w/2+pad, h-y+pad) for k, (x, y, _) in world.items()}
        for slot in slots:
            key = slot["name"]
            att = attachments[key][slot["attachment"]]
            a = world[slot["bone"]][2]
            px, py = pivots[slot["bone"]]
            rx, ry = _rotate(att["x"], att["y"], a)
            _place(im, textures[key], px+rx, py-ry, a+math.radians(att["rotation"]))
        frames.append(im)
        joints.append(pivots)
    return frames, joints


def _paper(image):
    base = Image.new("RGB", image.size, BG)
    base.paste(image, mask=image.getchannel("A"))
    return base


def _gif(panels, duration_ms=FRAME_MS):
    # One shared palette avoids colour changes between exposures.
    sample = Image.new("RGB", (4*144, 2*216))
    for i, panel in enumerate(panels):
        sample.paste(panel.resize((144, 216)), (i%4*144, i//4*216))
    palette = sample.quantize(colors=256)
    frames = [panel.quantize(palette=palette, dither=Image.Dither.NONE) for panel in panels]
    stream = BytesIO()
    frames[0].save(stream, format="GIF", save_all=True, append_images=frames[1:],
                   duration=duration_ms, loop=0, optimize=False, disposal=2)
    return stream.getvalue()


def _closeups(frames, joints, size):
    names = (("upper_arm", "SHOULDER"), ("thigh", "HIP"), ("calf", "KNEE"))
    ankles = "foot_l" in joints[0] and "foot_r" in joints[0]
    if ankles:
        names += (("foot", "ANKLE"),)
    indices = range(STEPS) if ankles else (0, 2, 4, 6)
    output = Image.new("RGB", (172+508*len(names), 160+275*len(indices)), INK)
    draw = ImageDraw.Draw(output)
    title, label = ImageFont.load_default(size=32), ImageFont.load_default(size=22)
    heading = "JOINT CHECK    /    CONTACT   +   PASSING"
    if ankles:
        heading = "JOINT CHECK    /    HEEL STRIKE    +    STANCE    +    TOE-OFF    +    SWING"
    draw.text((32, 21), heading, MINT, title)
    radius = max(12, round(size[1]*.072))
    for col, (name, text) in enumerate(names):
        for j, side in enumerate(("_l", "_r")):
            x = 150+(2*col+j)*254
            draw.text((x, 84), text+("  /  FAR" if not j else "  /  NEAR"), "#fbf6e6", label)
            for row, idx in enumerate(indices):
                y = 137+row*275
                draw.text((32, y+104), f"{idx+1:02}  /  08", MINT, label)
                cx, cy = map(round, joints[idx][name+side])
                if name == "foot":
                    extent = max(12, round(size[1]*.115))
                    cx += round(extent*.32)
                    cy += round(extent*.38)
                else:
                    extent = radius
                crop = frames[idx].crop((cx-extent, cy-extent, cx+extent, cy+extent))
                output.paste(_paper(crop).resize((248, 248), Image.Resampling.LANCZOS), (x, y))
    return output


def _replay(skeleton, layout, png, anim="walk"):
    textures = {}
    for layer in layout["layers"]:
        with Image.open(BytesIO(png[layer["path"]])) as image:
            textures[layer["name"]] = image.convert("RGBA")
    return _frames(skeleton, layout, textures, anim=anim)


def rgba_frames(skeleton, layout, png, anim="walk"):
    """Replay the eight exported poses with a shared floor and fixed horizontal hip axis."""
    frames, joints = _replay(skeleton, layout, png, anim=anim)
    bounds = [im.getchannel("A").getbbox() for im in frames]
    if not all(bounds):
        raise ValueError(f"empty pose in {anim}")
    cx = round(joints[0]["hip"][0])
    half = max(max(cx-left, right-cx) for left, _, right, _ in bounds)
    box = (cx-half, min(b[1] for b in bounds), cx+half, max(b[3] for b in bounds))
    return tuple(im.crop(box) for im in frames)


def render_idle(skeleton, layout, png):
    """Render the 8-frame breathing idle contact sheet and looping GIF from exported PNGs."""
    frames, _ = _replay(skeleton, layout, png, anim="idle")
    boxes = [im.getchannel("A").getbbox() for im in frames]
    x0, y0, x1, y1 = (func(box[i] for box in boxes)
                      for i, func in enumerate((min, min, max, max)))
    h = y1 - y0
    margin = max(4, round(h * 0.04))
    common = (x0 - margin, y0 - margin, x1 + margin, y1 + margin)
    panels = []
    for im in frames:
        panel = _paper(im.crop(common))
        if panel.height > 720:
            panel = panel.resize((round(panel.width * 720 / panel.height), 720), Image.Resampling.LANCZOS)
        panels.append(panel)
    cell_w = max(218, round(panels[0].width * 410 / panels[0].height) + 12)
    sheet = Image.new("RGB", (8 * cell_w + 24, 550), INK)
    draw = ImageDraw.Draw(sheet)
    label = ImageFont.load_default(size=21)
    draw.text((20, 16), "IDLE    /    8 POSES    +    1.12 s    /    BREATHING STANCE", MINT,
              ImageFont.load_default(size=25))
    for i, panel in enumerate(panels):
        x = 12 + i * cell_w
        cell = Image.new("RGB", (cell_w - 4, 412), BG)
        width = round(panel.width * 410 / panel.height)
        cell.paste(panel.resize((width, 410), Image.Resampling.LANCZOS), ((cell.width - width) // 2, 1))
        sheet.paste(cell, (x, 65))
        draw.text((x + 10, 499), f"{i + 1:02}   {IDLE_PHASES[i % STEPS]}", MINT if i % 4 == 0 else "#fff8e8", label)
    return IdlePreview(sheet, _gif(panels, duration_ms=IDLE_FRAME_MS))


def build_interactive_anim_html(name: str, idle_frames: tuple[Image.Image, ...], walk_frames: tuple[Image.Image, ...]) -> str:
    """Build a standalone zero-dependency HTML preview where stopping movement smoothly switches to breathing idle."""
    import base64

    def _encode(frames):
        out = []
        for fr in frames:
            im = fr.copy()
            im.thumbnail((512, 512), Image.Resampling.LANCZOS)
            buf = BytesIO()
            im.save(buf, format="PNG", optimize=True)
            out.append("data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"))
        return out

    payload = json.dumps({"name": name, "idle": _encode(idle_frames), "walk": _encode(walk_frames)}, ensure_ascii=False)
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{name} · 待机/走路交互试玩</title>
<style>
body{{margin:0;background:#080b11;color:#f4f7fb;font-family:"Microsoft YaHei UI",system-ui,sans-serif;display:grid;place-items:center;min-height:100vh}}
.stage{{width:860px;background:#0d1320;border:1px solid rgba(186,210,240,.16);border-radius:16px;padding:18px;box-shadow:0 24px 60px rgba(0,0,0,.6)}}
.top{{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px}}
.pills{{display:flex;gap:8px}}
button{{border:1px solid rgba(186,210,240,.22);background:#141d2e;color:#cbd5e1;padding:6px 14px;border-radius:8px;cursor:pointer;font-weight:600}}
button.active{{background:linear-gradient(135deg,#38bdf8,#818cf8);color:#06121f;border-color:transparent}}
canvas{{width:100%;height:460px;display:block;border-radius:12px;background:radial-gradient(circle at 50% 80%,#1a2538,#0a0f18 75%)}}
.hint{{margin-top:10px;font-size:12px;color:#94a3b8;display:flex;justify-content:space-between}}
</style></head><body><div class="stage">
<div class="top"><div><b>{name}</b> · 3/4 侧身 2D 骨骼动画预览（待机呼吸 + 走路循环）</div>
<div class="pills"><button id="bIdle" class="active">待机呼吸 Idle</button><button id="bWalk">原地走路 Walk</button><button id="bAuto">自动巡逻</button></div></div>
<canvas id="cv" width="860" height="460"></canvas>
<div class="hint"><span id="st">状态：待机呼吸（按住 A/D 或 ←/→ 行走，松手立刻自动切回待机呼吸）</span><span id="fr">IDLE 01/08</span></div>
</div><script>
const DATA={payload};
const cv=document.getElementById('cv'),ctx=cv.getContext('2d'),st=document.getElementById('st'),fr=document.getElementById('fr');
const bIdle=document.getElementById('bIdle'),bWalk=document.getElementById('bWalk'),bAuto=document.getElementById('bAuto');
let idleImgs=[],walkImgs=[],mode='idle',x=430,face=1,clock=0,keys=new Set(),last=performance.now();
function load(list){{return Promise.all(list.map(s=>new Promise(r=>{{const i=new Image();i.onload=()=>r(i);i.src=s}})))}}
function setMode(m){{mode=m;bIdle.classList.toggle('active',m==='idle');bWalk.classList.toggle('active',m==='walk');bAuto.classList.toggle('active',m==='auto');clock=0}}
bIdle.onclick=()=>setMode('idle');bWalk.onclick=()=>setMode('walk');bAuto.onclick=()=>setMode('auto');
window.onkeydown=e=>{{if(['ArrowLeft','ArrowRight','KeyA','KeyD'].includes(e.code)){{e.preventDefault();keys.add(e.code);if(mode==='auto')setMode('idle')}}}};
window.onkeyup=e=>keys.delete(e.code);
function loop(t){{
  const dt=Math.min((t-last)/1000,.07);last=t;
  let vx=(keys.has('KeyD')||keys.has('ArrowRight')?1:0)-(keys.has('KeyA')||keys.has('ArrowLeft')?1:0);
  let moving=false;
  if(vx!==0){{moving=true;face=vx>0?1:-1;x=Math.max(120,Math.min(740,x+vx*210*dt))}}
  else if(mode==='walk'){{moving=true}}
  else if(mode==='auto'){{
    const cyc=(t/1000)%6;
    if(cyc<2.2){{moving=true;face=1;x=Math.min(680,x+160*dt)}}
    else if(cyc<3.2){{moving=false}}
    else if(cyc<5.4){{moving=true;face=-1;x=Math.max(180,x-160*dt)}}
    else{{moving=false}}
  }}
  const list=moving?walkImgs:idleImgs;
  const total=Math.max(1,list.length);
  const cycleSec=moving?0.80:1.12;
  clock=(clock+dt/cycleSec)%1.0;
  const idx=Math.floor(clock*total)%total;
  const im=list[idx];
  ctx.clearRect(0,0,cv.width,cv.height);
  ctx.strokeStyle='rgba(56,189,248,.22)';ctx.beginPath();ctx.moveTo(40,402);ctx.lineTo(820,402);ctx.stroke();
  if(im){{
    const h=310,w=im.width*h/im.height;
    ctx.save();ctx.translate(x,402);ctx.scale(face,1);
    ctx.fillStyle='rgba(0,0,0,.35)';ctx.beginPath();ctx.ellipse(0,0,w*.28,12,0,0,Math.PI*2);ctx.fill();
    ctx.drawImage(im,-w/2,-h,w,h);ctx.restore();
  }}
  st.textContent=moving?'状态：走路循环 Walk（松开方向键立刻切回自然呼吸待机）':'状态：待机呼吸 Idle（双脚稳踩地面 · 胸腔与双臂自然呼吸）';
  fr.textContent=(moving?'WALK ':'IDLE ')+String(idx+1).padStart(2,'0')+'/'+String(total).padStart(2,'0');
  requestAnimationFrame(loop);
}}
Promise.all([load(DATA.idle),load(DATA.walk)]).then(([a,b])=>{{idleImgs=a;walkImgs=b;requestAnimationFrame(loop)}});
</script></body></html>"""


def render(skeleton, layout, png):
    """Use the exported crop PNG bytes, slot order and keyed transforms for all previews."""
    frames, pivots = _replay(skeleton, layout, png)
    boxes = [im.getchannel("A").getbbox() for im in frames]
    x0, y0, x1, y1 = (func(box[i] for box in boxes)
                      for i, func in enumerate((min, min, max, max)))
    h = y1-y0
    margin = max(4, round(h*.04))
    common = (x0-margin, y0-margin, x1+margin, y1+margin)
    panels = []
    for im in frames:
        panel = _paper(im.crop(common))
        if panel.height > 720:
            panel = panel.resize((round(panel.width*720/panel.height), 720), Image.Resampling.LANCZOS)
        panels.append(panel)
    cell_w = max(218, round(panels[0].width*410/panels[0].height)+12)
    sheet = Image.new("RGB", (8*cell_w+24, 550), INK)
    draw = ImageDraw.Draw(sheet)
    label = ImageFont.load_default(size=21)
    draw.text((20, 16), "WALK    /    8 POSES    +    0.80 s    /    NEAR R   ·   FAR L", MINT,
              ImageFont.load_default(size=25))
    for i, panel in enumerate(panels):
        x = 12+i*cell_w
        cell = Image.new("RGB", (cell_w-4, 412), BG)
        width = round(panel.width*410/panel.height)
        cell.paste(panel.resize((width, 410), Image.Resampling.LANCZOS), ((cell.width-width)//2, 1))
        sheet.paste(cell, (x, 65))
        draw.text((x+10, 499), f"{i+1:02}   {PHASES[i%4]}", MINT if i%4==0 else "#fff8e8", label)
    return WalkPreview(sheet, _closeups(frames, pivots, layout["size"]), _gif(panels))