"""Directional underpainting for articulated, right-facing RGBA sprites."""

import math

import numpy as np
from PIL import Image
from scipy import ndimage as ndi


# Both trouser roots pivot under the jacket. The right leg is above the left
# and the near arm is above the jacket. Slots and PSD use this same order.
ORDER = ("upper_arm_l", "lower_arm_l", "calf_l", "thigh_l", "calf_r", "thigh_r",
         "torso", "head", "upper_arm_r", "lower_arm_r")

ORDER_12 = ("upper_arm_l", "lower_arm_l", "foot_l", "calf_l", "thigh_l", "foot_r",
            "calf_r", "thigh_r", "torso", "head", "upper_arm_r", "lower_arm_r")


def chest_zone(shape, axes, *, stylized_chibi=False):
    """The projected breastbone shifts towards the far shoulder in a 3/4 view."""
    y, x = np.ogrid[:shape[0], :shape[1]]
    far, near = (axes[k][0] for k in ("upper_arm_l", "upper_arm_r"))
    hip, neck = axes["torso"]
    span = far[0]-near[0]
    level = (far[1]+near[1])*.5
    t = (y-level)/(hip[1]-level)
    centre = neck[0]+t.clip(0, 1)*(hip[0]-neck[0])
    if stylized_chibi:
        # Compact chibi torsos have chunky pauldrons on the near side and horizontally
        # extended far arms: protect the central breastplate without invading either arm.
        return (
            (y >= neck[1])
            & (t <= .37)
            & (x >= np.maximum(near[0] + .36 * span, centre - .16 * span))
            & (x <= np.minimum(far[0] + .02 * span, centre + .50 * span))
        )
    # Protect the clasp up to the far shoulder and taper down the collar.
    taper = np.clip((t-.13)/.22, 0, 1)
    return ((y >= neck[1]) & (t <= .37) & (x >= centre-.30*span)
            & (x <= centre+span*(.74-.40*taper)))


def _unit(vec):
    return vec/max(1.e-6, np.linalg.norm(vec))


def _sections(mask, start, axis, length, offsets):
    """Measure the foreground run nearest the shaft at each sample."""
    w = max(3, math.ceil(length*.6))
    steps = np.arange(-w, w+1)
    normal = np.array([-axis[1], axis[0]])
    widths, centres = [], []
    for t in offsets:
        ray = start+axis*length*t+steps[:, None]*normal
        x, y = np.rint(ray).astype(int).T
        valid = (x >= 0) & (x < mask.shape[1]) & (y >= 0) & (y < mask.shape[0])
        cut = np.zeros_like(steps, dtype=bool)
        cut[valid] = mask[y[valid], x[valid]]
        runs = np.flatnonzero(np.diff(np.r_[False, cut, False])).reshape(-1, 2)
        if len(runs):
            lo, hi = min(runs, key=lambda pair: max(pair[0]-w, w-pair[1], 0))
            if hi-lo >= 2:
                widths.append(hi-lo)
                centres.append((lo+hi-1)/2-w)
    return widths, centres


def _ankle_fit(mask, start, proximal, length):
    # Measure just above the hinge, before the boot cuff flares. Offset
    # the cap inside the shaft while keeping the COCO pivot unchanged.
    widths, centres = _sections(mask, start, proximal, length, (.012, .025, .04, .055, .07))
    raw = np.median(widths)*.50 if widths else length*.14
    radius = max(2., float(np.clip(raw, .04*length, .26*length)))
    centre = float(np.clip(np.median(centres), -.3*radius, .3*radius)) if centres else 0.
    return radius, centre


def _radius(mask, start, axis, length, head):
    offsets = (.015, .045, .075) if head else (.25, .32, .40, .48, .55)
    widths, _ = _sections(mask, start, axis, length, offsets)
    raw = np.median(widths)*.54 if widths else length*.22
    return max(2., float(np.clip(raw, .10*length, (.31 if head else .46)*length)))


def _distance(x, y, a, b):
    """Distance to the spine of a capsule with round ends."""
    vx, vy = b-a
    t = np.clip(((x-a[0])*vx+(y-a[1])*vy)/max(1.e-6, vx*vx+vy*vy), 0, 1)
    return np.hypot(x-a[0]-vx*t, y-a[1]-vy*t)


def _texture(pixels, donor, x, y, direction, radius, target):
    """Extend fibres in the local bone frame using only this part's texture."""
    interior = ndi.binary_erosion(donor, iterations=max(1, round(radius*.06)))
    if not interior.any():
        interior = donor
    dy, dx = ndi.distance_transform_edt(~interior, return_distances=False, return_indices=True)
    rgb = pixels[dy, dx, :3].astype(np.float32)
    # Fill behind the seam with a compressed reflection of the fabric. Keep
    # the tangent coordinate continuous and soften as depth increases.
    u = x*direction[0]+y*direction[1]
    step = np.maximum(.40*radius-1.45*u, 0)
    sx = np.rint(np.arange(x.shape[1])+direction[0]*step).astype(int).clip(0, x.shape[1]-1)
    sy = np.rint(np.arange(y.shape[0])[:, None]+direction[1]*step).astype(int).clip(0, y.shape[0]-1)
    texture = rgb[sy, sx]
    smooth = ndi.gaussian_filter(texture, (max(1., radius*.055),)*2+(0.,))
    blend = np.clip(ndi.distance_transform_edt(~donor)*3/radius, 0, 1)[..., None]
    return np.rint(rgb+(smooth-rgb)*blend)[target].astype(np.uint8)


def _joints(axes):
    yield ("torso", "head", axes["torso"][0])
    for s in ("_l", "_r"):
        yield ("torso", "upper_arm"+s, axes["torso"][1])
        yield ("upper_arm"+s, "lower_arm"+s, axes["upper_arm"+s][0])
        yield ("torso", "thigh"+s, axes["torso"][1])
        yield ("thigh"+s, "calf"+s, axes["thigh"+s][0])
        if "foot"+s in axes:
            yield ("calf"+s, "foot"+s, axes["calf"+s][0])


def _pair(texture, original, weight):
    """Split soft coverage and undo underpaint tint at the setup pose."""
    a = original[:, 3].astype(float)
    # Aim for equal transmittance on solid caps. For a soft rim, solve for
    # the top alpha after the underpaint alpha has been rounded to 8 bits.
    under = np.rint((255-np.sqrt(255*(255-a)))*weight)
    top = np.rint(255-(255-a)*255/np.maximum(1, 255-under))
    src = original[:, :3].astype(float)
    factor = ((255-top)*under/(255*top))[:, None]
    rgb = np.rint(src+(src-texture)*factor)
    # Preserve saturated details that cannot be corrected in eight bits.
    clipped = ((rgb < 0) | (rgb > 255)).any(axis=1)
    rgb[clipped] = src[clipped]
    top[clipped] = a[clipped]
    under[clipped] = np.minimum(under[clipped], 127//(255-a[clipped]))
    return np.column_stack((texture, under)).astype('uint8'), np.column_stack((rgb, top)).astype('uint8')


def synthesize(pixels, owner, axes, names, *, stylized_chibi=False):
    """Return full-canvas RGBA layers and per-joint measurements before cropping.

    The top surface of an overlap keeps the original pixels. Underneath it
    we paint the texture of the concealed bone, never a copy of its occluder.
    """
    alpha = pixels[..., 3]
    chest = chest_zone(owner.shape, axes, stylized_chibi=True) if stylized_chibi else chest_zone(owner.shape, axes)
    layers = {}
    for idx, name in enumerate(names):
        layers[name] = np.zeros_like(pixels)
        selected = owner == idx
        layers[name][selected] = pixels[selected]
    metrics = {}
    shared = np.zeros_like(owner, dtype=bool)
    order = ORDER_12 if "foot_l" in axes else ORDER
    for parent, child, origin in _joints(axes):
        start, end = np.asarray(axes[child])
        axis = _unit(end-start)
        proximal = _unit(np.asarray(origin)-start)
        if child == "head":
            axis, proximal = np.array((0., -1.)), np.array((0., 1.))
        ankle = child.startswith("foot")
        if ankle:
            # Extend the boot along the shin, not diagonally toward its toe.
            axis = -proximal
            shaft = (owner == names.index(parent)) & (alpha >= 128)
            radius, centre = _ankle_fit(shaft, start, proximal, math.dist(start, origin))
        else:
            limb = (owner == names.index(child)) & (alpha >= 128)
            radius = _radius(limb, start, axis, math.dist(start, end), child == "head")
        if child.startswith("upper_arm"):
            # A projecting collar can hide almost the entire proximal sleeve.
            # Use its own exposed forearm as a lower bound on the sleeve width.
            forearm = "lower_arm"+child[-2:]
            a, b = map(np.asarray, axes[forearm])
            lower = _radius(owner == names.index(forearm), a, _unit(b-a), math.dist(a, b), False)
            radius = max(radius, .90*lower)
        bounds = np.s_[max(0, int(start[1]-3*radius)):min(owner.shape[0], int(start[1]+3*radius+1)),
                       max(0, int(start[0]-3*radius)):min(owner.shape[1], int(start[0]+3*radius+1))]
        yy, xx = np.ogrid[bounds]
        x, y = xx-start[0], yy-start[1]
        patch = pixels[bounds]
        parent_region = owner[bounds] == names.index(parent)
        child_region = owner[bounds] == names.index(child)
        # Join the concealed surface to the visible bone with a short bridge.
        front = order.index(child) > order.index(parent)
        if ankle:
            along = x*axis[0]+y*axis[1]
            across = x*axis[1]-y*axis[0]-centre
            delta = np.hypot(np.minimum(0., along), across)
        elif child == "upper_arm_l":
            delta = _distance(x, y, axis*.28*radius, axis*1.2*radius)
        elif front:
            delta = _distance(x, y, proximal*.30*radius, axis*.30*radius)
        else:
            delta = _distance(x, y, proximal*.16*radius, axis*.93*radius)
        weight = (radius+.5-delta).clip(0, 1)
        if ankle and (child_region & (along < 0)).any():
            # Join an upturned toe to the rounded boot where both lie behind
            # the shaft. The original silhouette remains the outer boundary.
            row = child_region | (weight >= .5)
            between = np.maximum.accumulate(row, axis=1) & np.maximum.accumulate(row[:, ::-1], axis=1)[:, ::-1]
            weight[between & parent_region] = 1.
        if front:
            # The front-facing part owns the curved edge. Transfer visible
            # pixels to it, then synthesize the hidden socket on the parent.
            cap = (weight >= .5) & parent_region
            if child == "upper_arm_r":
                cap &= (np.hypot(x, y) < .93*radius) & ~chest[bounds]
            if child == "head":
                cap &= np.hypot(x, y+radius*.40) < radius*.75
            layers[child][bounds][cap] = patch[cap]
            layers[parent][bounds][cap] = 0
            donor = parent_region & ~cap
            hidden = child_region | cap
            direction = proximal
            under = parent
        else:
            if ankle or child.startswith("calf"):
                # Continue the thigh in a shallow arc over the kneecap so a
                # flexed knee doesn't expose a straight, sawn-off edge.
                if ankle:
                    # A shallow arc on the shaft covers the circular boot socket.
                    cap = (np.abs(across) < radius) & (along < .42*np.sqrt(np.maximum(0, radius**2-across**2)))
                else:
                    cap = np.hypot(x+axis[0]*radius*.35, y+axis[1]*radius*.35) < radius*.94
                cap &= child_region
                layers[parent][bounds][cap] = patch[cap]
                layers[child][bounds][cap] = 0
                parent_region |= cap
                child_region &= ~cap
            donor, hidden = child_region, parent_region
            direction = axis
            under = child
        donor &= patch[..., 3] >= 128
        if child.startswith("upper_arm"):
            donor &= ~chest[bounds]
        target = hidden & (patch[..., 3] >= (32 if ankle else 240)) & (weight > .002)
        target &= ~shared[bounds]
        if not donor.any():
            target[:] = False
        if target.any():
            colour = _texture(patch, donor, x, y, direction, radius, target)
            behind, surface = _pair(colour, patch[target], weight[target])
            if "foot_l" in axes:
                # At a few translucent rim pixels, 8-bit colour compensation
                # rounds a channel by one. Match both colours there exactly.
                pair = Image.alpha_composite(Image.fromarray(behind[None]), Image.fromarray(surface[None]))
                mismatch = (np.asarray(pair)[0] != patch[target]).any(axis=1)
                behind[mismatch, :3] = surface[mismatch, :3] = patch[target][mismatch, :3]
            layers[under][bounds][target] = behind
            layers[child if front else parent][bounds][target] = surface
            shared[bounds][target] = True
        metrics[child] = dict(radius_px=round(radius, 2), underpaint_layer=under,
                              underpaint_px=int(target.sum()))
    return layers, metrics


FRONT_ORDER = ("calf_r", "calf_l", "thigh_r", "thigh_l", "upper_arm_r", "upper_arm_l",
               "torso", "lower_arm_r", "lower_arm_l", "head")


def synthesize_front(pixels, owner, axes, names):
    """Symmetric rounded joint-cap underpainting for front A-pose RGBA sprites.

    Every joint gets a smooth curved cap on the top layer and directional texture-matched
    underpainting on the concealed layer so rotating limbs in Spine/Live2D never exposes
    straight sawn-off edges, while re-compositing at the setup pose remains lossless.
    """
    alpha = pixels[..., 3]
    layers = {}
    for idx, name in enumerate(names):
        layers[name] = np.zeros_like(pixels)
        selected = owner == idx
        layers[name][selected] = pixels[selected]
    metrics = {}
    shared = np.zeros_like(owner, dtype=bool)
    order = FRONT_ORDER
    for parent, child, origin in _joints(axes):
        if parent not in names or child not in names:
            continue
        start, end = np.asarray(axes[child])
        axis = _unit(end - start)
        proximal = _unit(np.asarray(origin) - start)
        if child == "head":
            axis, proximal = np.array((0.0, -1.0)), np.array((0.0, 1.0))
        limb = (owner == names.index(child)) & (alpha >= 128)
        radius = _radius(limb, start, axis, math.dist(start, end), child == "head")
        if child.startswith("upper_arm"):
            forearm = "lower_arm" + child[-2:]
            if forearm in names:
                a, b = map(np.asarray, axes[forearm])
                lower = _radius(owner == names.index(forearm), a, _unit(b - a), math.dist(a, b), False)
                radius = max(radius, 0.90 * lower)
        bounds = np.s_[max(0, int(start[1] - 3 * radius)):min(owner.shape[0], int(start[1] + 3 * radius + 1)),
                       max(0, int(start[0] - 3 * radius)):min(owner.shape[1], int(start[0] + 3 * radius + 1))]
        yy, xx = np.ogrid[bounds]
        x, y = xx - start[0], yy - start[1]
        patch = pixels[bounds]
        parent_region = owner[bounds] == names.index(parent)
        child_region = owner[bounds] == names.index(child)
        front = order.index(child) > order.index(parent)

        if front:
            # Smooth rounded capsule cap on child (e.g. lower_arm elbow ball, head chin/neck)
            delta = _distance(x, y, proximal * 0.34 * radius, axis * 0.34 * radius)
        else:
            # Smooth rounded socket extension into parent (e.g. upper_arm shoulder ball, thigh hip ball, calf knee ball)
            delta = _distance(x, y, proximal * 0.28 * radius, axis * 0.95 * radius)
        weight = (radius + 0.5 - delta).clip(0, 1)

        if front:
            cap = (weight >= 0.5) & parent_region
            if child == "head":
                cap &= np.hypot(x, y + radius * 0.40) < radius * 0.75
            layers[child][bounds][cap] = patch[cap]
            layers[parent][bounds][cap] = 0
            donor = parent_region & ~cap
            hidden = child_region | cap
            direction = proximal
            under = parent
        else:
            if child.startswith("calf"):
                cap = np.hypot(x + axis[0] * radius * 0.35, y + axis[1] * radius * 0.35) < radius * 0.94
                cap &= child_region
                layers[parent][bounds][cap] = patch[cap]
                layers[child][bounds][cap] = 0
                parent_region |= cap
                child_region &= ~cap
            donor, hidden = child_region, parent_region
            direction = axis
            under = child

        donor &= patch[..., 3] >= 128
        target = hidden & (patch[..., 3] >= 240) & (weight > 0.002)
        target &= ~shared[bounds]
        if not donor.any():
            target[:] = False
        if target.any():
            colour = _texture(patch, donor, x, y, direction, radius, target)
            behind, surface = _pair(colour, patch[target], weight[target])
            layers[under][bounds][target] = behind
            layers[child if front else parent][bounds][target] = surface
            shared[bounds][target] = True
        metrics[child] = dict(radius_px=round(radius, 2), underpaint_layer=under,
                              underpaint_px=int(target.sum()))
    return layers, metrics
