"""2D flexible mesh rigging & Linear Blend Skinning (LBS) engine.

Builds 6 whole-limb RGBA parts (head, torso, whole left/right arms, whole left/right legs)
so elbows, knees, and ankles are NEVER sliced into rigid sticks. Each part is automatically
triangulated and bound with smooth multi-bone weights, rendered via vectorized 2D LBS, and
exported to BOTH Spine 4.2 weighted-mesh JSON and DragonBones 5.5 weighted-mesh JSON.

Pure NumPy / SciPy / Pillow only (zero ComfyUI / PyTorch imports).
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw
from filelock import FileLock
from scipy import ndimage as ndi

from . import character_rig as rig
from . import joint_caps as caps
from . import manifest_store as store
from . import semantic_rig
from . import walk_cycle as wc

# 6 whole-limb parts in back-to-front draw order (3/4 right-facing)
MESH_ORDER = ("arm_l", "leg_l", "leg_r", "torso", "head", "arm_r")
MESH_ORDER_FRONT = ("leg_r", "leg_l", "arm_r", "arm_l", "torso", "head")

# Bone chain each whole-limb part binds to (INCLUDING cross-joint root bones torso/hip
# so shoulders, hips, and neck blend smoothly like 3D skinning with zero hard cut!).
PART_BONES: dict[str, tuple[str, ...]] = {
    "arm_l": ("torso", "upper_arm_l", "lower_arm_l"),
    "arm_r": ("torso", "upper_arm_r", "lower_arm_r"),
    "leg_l": ("hip", "thigh_l", "calf_l", "foot_l"),
    "leg_r": ("hip", "thigh_r", "calf_r", "foot_r"),
    "torso": ("hip", "torso"),
    "head": ("torso", "head"),
}

# Representative primary bone per part (for slot parenting / legacy metadata)
PART_PRIMARY_BONE: dict[str, str] = {
    "arm_l": "upper_arm_l",
    "arm_r": "upper_arm_r",
    "leg_l": "thigh_l",
    "leg_r": "thigh_r",
    "torso": "torso",
    "head": "head",
}

# Distinct per-bone RGB colors for the Maya/DragonBones-style weight heatmap preview
BONE_COLORS: dict[str, tuple[int, int, int]] = {
    "hip": (100, 116, 139),
    "torso": (52, 211, 153),
    "head": (56, 189, 248),
    "upper_arm_l": (251, 191, 36),
    "lower_arm_l": (251, 146, 60),
    "upper_arm_r": (245, 158, 11),
    "lower_arm_r": (244, 63, 94),
    "thigh_l": (96, 165, 250),
    "calf_l": (129, 140, 248),
    "foot_l": (192, 132, 252),
    "thigh_r": (34, 211, 238),
    "calf_r": (167, 139, 250),
    "foot_r": (232, 121, 249),
}


@dataclass(frozen=True)
class MeshPart:
    name: str
    bone: str
    image: Image.Image
    x: int
    y: int
    pivot: tuple[float, float]
    bones: tuple[str, ...]
    # Vertices in canvas pixel space (N, 2) float64, y-down
    vertices_canvas: np.ndarray
    # Local pixel UVs in [0, 1] (N, 2) float64
    uvs: np.ndarray
    # Triangle indices (T, 3) int32
    triangles: np.ndarray
    # Smooth bone weights (N, len(bones)) float64, rows sum to 1.0
    weights: np.ndarray

    def metadata(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "bone": self.bone,
            "bones": list(self.bones),
            "path": f"parts/{self.name}.png",
            "x": self.x,
            "y": self.y,
            "width": self.image.width,
            "height": self.image.height,
            "pivot": [round(float(self.pivot[0]), 3), round(float(self.pivot[1]), 3)],
            "vertex_count": int(len(self.vertices_canvas)),
            "triangle_count": int(len(self.triangles)),
            "mesh_skinned": True,
        }


@dataclass(frozen=True)
class MeshRigBundle:
    parts: dict[str, MeshPart]
    axes: dict[str, tuple[tuple[float, float], tuple[float, float]]]
    skeleton: dict[str, Any]
    dragonbones_ske: dict[str, Any]
    dragonbones_tex: dict[str, Any]
    rig_preview: Image.Image
    mesh_weights_preview: Image.Image
    parts_sheet: Image.Image
    walk_sheet: Image.Image
    walk_gif: bytes
    idle_sheet: Image.Image
    idle_gif: bytes
    anim_html: str
    joint_caps: dict[str, Any]


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -24.0, 24.0)))


def _interior_donor_mask(
    region: np.ndarray,
    patch: np.ndarray,
    radius: float,
) -> np.ndarray:
    """Select clean interior fabric/armor pixels away from dark ink outlines for underpainting."""
    solid = region & (patch[..., 3] >= 220)
    if not solid.any():
        return region & (patch[..., 3] >= 128)
    # Erode away from the sprite outer edge so dark cartoon outlines never smear into caps
    erode_px = max(2, min(8, round(radius * 0.14)))
    inner = ndi.binary_erosion(solid, iterations=erode_px)
    if inner.sum() < 24:
        inner = ndi.binary_erosion(solid, iterations=1)
    if inner.sum() < 12:
        inner = solid
    # Exclude very dark ink outline pixels when lighter interior surface tones exist
    lum = (
        0.299 * patch[..., 0].astype(np.float32)
        + 0.587 * patch[..., 1].astype(np.float32)
        + 0.114 * patch[..., 2].astype(np.float32)
    )
    med_lum = float(np.median(lum[inner]))
    if med_lum > 42.0:
        non_ink = inner & (lum >= max(24.0, 0.42 * med_lum))
        if non_ink.sum() >= 16:
            return non_ink
    return inner


def _synthesize_root_caps(
    pixels: np.ndarray,
    owner12: np.ndarray,
    axes: dict[str, tuple[tuple[float, float], tuple[float, float]]],
    names12: tuple[str, ...],
    *,
    walk: bool,
    stylized_chibi: bool = False,
    sam2_probs: dict[str, np.ndarray] | None = None,
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Build 6 whole-limb RGBA layers with anatomically centered ball-and-socket root caps.

    Key engineering guarantees:
      - Elbows, knees, and ankles stay 100% unbroken (bent purely via 2D LBS mesh weights).
      - Far arm (`arm_l`, behind torso): keeps torso chestplate crisp on top while extending
        a smooth, rotation-invariant circular sleeve ball centered RIGHT ON the shoulder pivot
        behind the torso (sampled strictly from clean interior sleeve fabric, never ink outlines).
      - Near arm (`arm_r`, in front of torso): owns a clean circular rotating shoulder dome
        centered on the shoulder pivot; `torso` is underpainted across the full armpit/chest
        socket strictly INSIDE the torso back contour (never protruding out behind the back
        and never leaving a missing-flesh notch under the armpit during wide forward swings).
    """
    order = MESH_ORDER if walk else MESH_ORDER_FRONT
    fine_to_whole = {
        "upper_arm_l": "arm_l",
        "lower_arm_l": "arm_l",
        "upper_arm_r": "arm_r",
        "lower_arm_r": "arm_r",
        "thigh_l": "leg_l",
        "calf_l": "leg_l",
        "foot_l": "leg_l",
        "thigh_r": "leg_r",
        "calf_r": "leg_r",
        "foot_r": "leg_r",
        "torso": "torso",
        "head": "head",
    }
    fallback_whole = np.full(owner12.shape, -1, dtype=np.int8)
    for fine_idx, fine_name in enumerate(names12):
        wname = fine_to_whole[fine_name]
        fallback_whole[owner12 == fine_idx] = order.index(wname)

    alpha = pixels[..., 3]
    sam2_fusion_info: dict[str, Any] = {"sam2_valid_parts": 0, "sam2_total_parts": len(order)}
    if sam2_probs:
        whole_owner, sam2_fusion_info = semantic_rig.fuse_sam2_masks_to_owners(
            alpha, sam2_probs, fallback_whole, order,
        )
    else:
        whole_owner = fallback_whole

    # Clean up far-shoulder (`arm_l`) straight vertical chop on 3/4 walk rigs BEFORE cap synthesis:
    # keep pixels on the outer/lower side of the far shoulder socket smoothly curved around the pivot.
    if walk:
        sh_l = np.asarray(axes["upper_arm_l"][0], dtype=float)
        el_l = np.asarray(axes["upper_arm_l"][1], dtype=float)
        u_l = caps._unit(el_l - sh_l)
        arm_l_idx = order.index("arm_l")
        torso_idx = order.index("torso")
        arm_l_mask = (whole_owner == arm_l_idx) & (alpha >= 128)
        r_l_est = caps._radius(arm_l_mask, sh_l, u_l, math.dist(sh_l, el_l), False)
        r_l_est = float(min(max(r_l_est, 14.0), 0.52 * math.dist(sh_l, el_l)))
        # Ensure `torso` keeps its clean curved front-chest edge over the inner half of the far shoulder socket,
        # eliminating straight horizontal/vertical stair cuts at `y == sh_l[1]`.
        yy_all, xx_all = np.ogrid[: whole_owner.shape[0], : whole_owner.shape[1]]
        dx_l = xx_all - sh_l[0]
        dy_l = yy_all - sh_l[1]
        # Far chest wall sits to the screen-left of sh_l; smoothly curve the armhole seam around sh_l
        far_seam_x = sh_l[0] + 0.12 * r_l_est - 0.18 * np.clip(dy_l / max(1.0, r_l_est), -1.2, 1.5) * r_l_est
        near_far_pivot = (np.hypot(dx_l, dy_l) <= 1.35 * r_l_est) & (alpha >= 16)
        above_arm_axis = (dx_l * u_l[0] + dy_l * u_l[1]) < 0.25 * r_l_est
        # Reassign any stray torso-side shoulder rim pixels on the chest side cleanly to torso
        # so the visible chest silhouette stays 100% smooth while arm_l's circular dome slides behind it.
        chest_side = near_far_pivot & above_arm_axis & (xx_all < far_seam_x) & (whole_owner == arm_l_idx)
        whole_owner[chest_side] = torso_idx

    layers: dict[str, np.ndarray] = {}
    for idx, name in enumerate(order):
        layer = np.zeros_like(pixels)
        sel = whole_owner == idx
        layer[sel] = pixels[sel]
        layers[name] = layer

    chest = (
        caps.chest_zone(whole_owner.shape, axes, stylized_chibi=True)
        if (walk and stylized_chibi)
        else (caps.chest_zone(whole_owner.shape, axes) if walk else np.zeros(whole_owner.shape, dtype=bool))
    )

    root_hinges = [
        ("torso", "head", "head", axes["torso"][0]),
        ("torso", "arm_l", "upper_arm_l", axes["torso"][1]),
        ("torso", "arm_r", "upper_arm_r", axes["torso"][1]),
        ("torso", "leg_l", "thigh_l", axes["torso"][1]),
        ("torso", "leg_r", "thigh_r", axes["torso"][1]),
    ]

    metrics: dict[str, Any] = {}
    shared = np.zeros(whole_owner.shape, dtype=bool)
    for parent, child, bone_key, origin in root_hinges:
        start, end = np.asarray(axes[bone_key], dtype=float)
        axis = caps._unit(end - start)
        proximal = caps._unit(np.asarray(origin, dtype=float) - start)
        if child == "head":
            axis, proximal = np.array((0.0, -1.0)), np.array((0.0, 1.0))

        limb_mask = (whole_owner == order.index(child)) & (alpha >= 128)
        radius = caps._radius(limb_mask, start, axis, math.dist(start, end), child == "head")
        if child.startswith("arm"):
            forearm = "lower_arm" + child[-2:]
            a, b = map(lambda v: np.asarray(v, dtype=float), axes[forearm])
            lower_r = caps._radius(limb_mask, a, caps._unit(b - a), math.dist(a, b), False)
            radius = max(radius, 0.85 * lower_r)
        radius = float(min(radius, 0.55 * math.dist(start, end)))

        pad_r = max(3.2 * radius, 12.0)
        bounds = np.s_[
            max(0, int(start[1] - pad_r)) : min(whole_owner.shape[0], int(start[1] + pad_r + 1)),
            max(0, int(start[0] - pad_r)) : min(whole_owner.shape[1], int(start[0] + pad_r + 1)),
        ]
        yy, xx = np.ogrid[bounds]
        x, y = xx - start[0], yy - start[1]
        patch = pixels[bounds]
        parent_region = whole_owner[bounds] == order.index(parent)
        child_region = whole_owner[bounds] == order.index(child)
        front = order.index(child) > order.index(parent)

        if child == "arm_l" and walk:
            # Far arm (behind torso): full, continuous rounded sleeve behind the chestplate,
            # covering BOTH the shoulder rotation ball (0, 0) AND the inner armpit zone behind the ribcage
            # so the isolated `arm_l.png` has ZERO straight vertical chop and rotates seamlessly!
            cap_r = radius * 1.16
            d_shaft = caps._distance(
                x, y,
                np.array((-0.24 * radius, -0.08 * radius)),
                axis * 1.42 * radius,
            )
            d_armpit = caps._distance(
                x, y,
                np.array((-0.24 * radius, 0.05 * radius)),
                np.array((-0.04 * radius, 2.25 * radius)),
            )
            delta = np.minimum(d_shaft, d_armpit)
            weight = (cap_r + 0.5 - delta).clip(0.0, 1.0)
            donor = _interior_donor_mask(child_region, patch, radius)
            hidden = parent_region
            direction = axis
            under = child
        elif child == "arm_r" and walk:
            # Near arm (in front of torso):
            # 1) Round BOTH the shoulder dome AND upper armpit arc cleanly around the shoulder pivot
            #    without stealing the fixed inner chestplate/collar rim (`x > 0.45 * radius` stays on torso).
            sh_r = radius * 0.94
            d_cap = caps._distance(x, y, np.array((0.0, 0.0)), axis * 0.55 * radius)
            cap = (d_cap <= sh_r) & (x <= 0.46 * radius) & parent_region & ~chest[bounds]
            layers[child][bounds][cap] = patch[cap]
            layers[parent][bounds][cap] = 0

            # 2) Underpaint `torso` along a SMOOTH ELLIPTICAL shoulder-to-armpit rib envelope
            #    (ZERO flat square top corner, ZERO protruding back mushroom, ZERO armpit bite!).
            #    Anchored inward of the back contour (`cx = +0.42 * radius`) and reaching smoothly
            #    from the upper shoulder socket down past the armpit (`cy = +1.45 * radius`).
            socket_d = caps._distance(
                x, y,
                np.array((0.46 * radius, 0.02 * radius)),
                np.array((0.52 * radius, 1.55 * radius)),
            )
            # Smooth elliptical shoulder-top & back-wall clip (no hard rectangular edges!)
            back_cx = 0.52 * radius
            back_cy = 0.72 * radius
            ellip_d = np.hypot((x - back_cx) / max(1.0, 0.78 * radius), (y - back_cy) / max(1.0, 1.48 * radius))
            smooth_env = np.clip((1.04 - ellip_d) * 5.0, 0.0, 1.0)
            weight = (radius * 1.12 + 0.5 - socket_d).clip(0.0, 1.0) * smooth_env

            # Sample `torso` donor strictly from the darker side-chest/rib region (below collar highlight)
            rib_donor_zone = parent_region & ~cap & (y >= 0.15 * radius)
            donor = _interior_donor_mask(rib_donor_zone, patch, radius)
            if donor.sum() < 16:
                donor = _interior_donor_mask(parent_region & ~cap, patch, radius)
            hidden = (child_region | cap) & (smooth_env > 0.02)
            direction = proximal
            under = parent
        else:
            if front:
                delta = caps._distance(x, y, proximal * 0.25 * radius, axis * 0.28 * radius)
            else:
                delta = caps._distance(x, y, proximal * 0.16 * radius, axis * 0.88 * radius)
            weight = (radius + 0.5 - delta).clip(0.0, 1.0)

            if front:
                cap = (weight >= 0.5) & parent_region
                if child == "head":
                    cap &= np.hypot(x, y + radius * 0.40) < radius * 0.75
                layers[child][bounds][cap] = patch[cap]
                layers[parent][bounds][cap] = 0
                donor = _interior_donor_mask(parent_region & ~cap, patch, radius)
                hidden = child_region | cap
                direction = proximal
                under = parent
            else:
                donor = _interior_donor_mask(child_region, patch, radius)
                hidden = parent_region
                direction = axis
                under = child

        if child.startswith("arm") and walk and child != "arm_r":
            donor = donor & ~chest[bounds]
        if not donor.any():
            donor = (child_region if under == child else parent_region) & (patch[..., 3] >= 128)
        target = hidden & (patch[..., 3] >= 240) & (weight > 0.002) & ~shared[bounds]
        if not donor.any():
            target[:] = False
        if target.any():
            colour = caps._texture(patch, donor, x, y, direction, radius, target)
            behind, surface = caps._pair(colour, patch[target], weight[target])
            pair = Image.alpha_composite(Image.fromarray(behind[None]), Image.fromarray(surface[None]))
            mismatch = (np.asarray(pair)[0] != patch[target]).any(axis=1)
            behind[mismatch, :3] = surface[mismatch, :3] = patch[target][mismatch, :3]
            layers[under][bounds][target] = behind
            layers[child if front else parent][bounds][target] = surface
            shared[bounds][target] = True

        metrics[child] = {
            "radius_px": round(radius, 2),
            "underpaint_layer": under,
            "underpaint_px": int(target.sum()),
        }

    metrics["_sam2_fusion"] = sam2_fusion_info
    return layers, metrics


def _build_part_mesh(alpha: np.ndarray, ox: int, oy: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Generate a clean manifold triangle mesh covering every foreground pixel of a part."""
    h, w = alpha.shape
    step = max(12, min(26, round(max(w, h) / 13.0)))
    xs = np.linspace(0.0, float(w - 1), max(3, int(math.ceil(w / step)) + 1))
    ys = np.linspace(0.0, float(h - 1), max(3, int(math.ceil(h / step)) + 1))
    nx, ny = len(xs), len(ys)

    fg = alpha >= 4
    dilated = ndi.binary_dilation(fg, iterations=max(2, int(step * 0.25)))

    active_cells: list[tuple[int, int]] = []
    for r in range(ny - 1):
        y0 = max(0, int(math.floor(ys[r])))
        y1 = min(h, int(math.ceil(ys[r + 1])) + 1)
        for c in range(nx - 1):
            x0 = max(0, int(math.floor(xs[c])))
            x1 = min(w, int(math.ceil(xs[c + 1])) + 1)
            if dilated[y0:y1, x0:x1].any():
                active_cells.append((r, c))

    if not active_cells:
        # Fallback to full-quad triangulation
        active_cells = [(r, c) for r in range(ny - 1) for c in range(nx - 1)]

    vert_map: dict[tuple[int, int], int] = {}
    verts_local: list[tuple[float, float]] = []
    tris: list[tuple[int, int, int]] = []

    def _vid(r: int, c: int) -> int:
        key = (r, c)
        idx = vert_map.get(key)
        if idx is None:
            idx = len(verts_local)
            vert_map[key] = idx
            verts_local.append((float(xs[c]), float(ys[r])))
        return idx

    for r, c in active_cells:
        v00 = _vid(r, c)
        v10 = _vid(r, c + 1)
        v01 = _vid(r + 1, c)
        v11 = _vid(r + 1, c + 1)
        # Consistent CCW winding in image space (alternate diagonals slightly to avoid shear bias)
        if (r + c) % 2 == 0:
            tris.append((v00, v10, v11))
            tris.append((v00, v11, v01))
        else:
            tris.append((v00, v10, v01))
            tris.append((v10, v11, v01))

    v_arr = np.asarray(verts_local, dtype=np.float64)
    uvs = np.column_stack((
        v_arr[:, 0] / max(1.0, float(w - 1)),
        v_arr[:, 1] / max(1.0, float(h - 1)),
    ))
    v_canvas = np.column_stack((v_arr[:, 0] + ox, v_arr[:, 1] + oy))
    return v_canvas, uvs, np.asarray(tris, dtype=np.int32)


def _compute_bone_weights(
    part_name: str,
    bones: tuple[str, ...],
    verts_canvas: np.ndarray,
    axes: dict[str, tuple[tuple[float, float], tuple[float, float]]],
) -> np.ndarray:
    """Compute smooth 3D-style cross-joint bone weights (including torso/hip root blending)."""
    n = len(verts_canvas)
    if len(bones) == 1:
        return np.ones((n, 1), dtype=np.float64)

    vx, vy = verts_canvas[:, 0], verts_canvas[:, 1]

    if part_name in ("arm_l", "arm_r") and len(bones) == 3:
        # Cross-joint smooth chain: torso -> upper_arm -> lower_arm
        _, b_up, b_lo = bones
        sh, el = np.asarray(axes[b_up][0]), np.asarray(axes[b_up][1])
        wr = np.asarray(axes[b_lo][1])
        u_up = caps._unit(el - sh)
        u_lo = caps._unit(wr - el)
        l_up = max(20.0, math.dist(sh, el))
        l_lo = max(20.0, math.dist(el, wr))

        # Subtle torso->upper_arm transition strictly at the extreme upper collar/socket rim.
        # Because `arm_r` (front) and `arm_l` (behind) are 2-layer ball-and-socket overlaps,
        # keeping `w_torso` light (<= 0.22 on the inner rim, 0.0 along the sleeve shaft) prevents
        # 2D LBS "candy-wrapper" volume collapse / armpit pinching during wide ±55° walk swings
        # while keeping the unbroken elbow (`upper_arm <-> lower_arm`) 100% smoothly flexible!
        s_sh = (vx - sh[0]) * u_up[0] + (vy - sh[1]) * u_up[1]
        sig_sh = max(7.0, 0.085 * l_up)
        t_sh = _sigmoid((s_sh + 0.08 * l_up) / sig_sh)
        w_torso = (1.0 - t_sh) * 0.20

        # Smooth upper_arm->lower_arm blend across elbow
        axis_el = caps._unit(u_up + u_lo)
        s_el = (vx - el[0]) * axis_el[0] + (vy - el[1]) * axis_el[1]
        sig_el = max(9.0, 0.20 * min(l_up, l_lo))
        t_el = _sigmoid(s_el / sig_el)

        arm_rem = 1.0 - w_torso
        w_up = arm_rem * (1.0 - t_el)
        w_lo = arm_rem * t_el
        w = np.column_stack((w_torso, w_up, w_lo))

    elif part_name in ("leg_l", "leg_r") and len(bones) == 4:
        # Cross-joint smooth chain: hip -> thigh -> calf -> foot
        _, b_th, b_ca, _ = bones
        hip_j, knee = np.asarray(axes[b_th][0]), np.asarray(axes[b_th][1])
        ankle = np.asarray(axes[b_ca][1])
        u_th = caps._unit(knee - hip_j)
        u_ca = caps._unit(ankle - knee)
        l_th = max(20.0, math.dist(hip_j, knee))
        l_ca = max(20.0, math.dist(knee, ankle))

        # Tight hip->thigh root blend keeps waist/groin seamless without restricting wide walk strides
        s_hip = (vx - hip_j[0]) * u_th[0] + (vy - hip_j[1]) * u_th[1]
        sig_hip = max(8.0, 0.14 * l_th)
        t_hip = _sigmoid((s_hip + 0.03 * l_th) / sig_hip)
        w_hip = (1.0 - t_hip) * 0.40

        # Smooth thigh->calf blend across knee (handles deep 56-degree swing flexion cleanly)
        axis_k = caps._unit(u_th + u_ca)
        s_knee = (vx - knee[0]) * axis_k[0] + (vy - knee[1]) * axis_k[1]
        sig_k = max(9.0, 0.20 * min(l_th, l_ca))
        t_knee = _sigmoid(s_knee / sig_k)

        # Smooth calf->foot blend across ankle
        s_ankle = (vx - ankle[0]) * u_ca[0] + (vy - ankle[1]) * u_ca[1]
        sig_a = max(7.0, 0.14 * l_ca)
        t_ankle = _sigmoid(s_ankle / sig_a)

        leg_rem = 1.0 - w_hip
        w_th = leg_rem * (1.0 - t_knee)
        w_ca = leg_rem * t_knee * (1.0 - t_ankle)
        w_ft = leg_rem * t_knee * t_ankle
        w = np.column_stack((w_hip, w_th, w_ca, w_ft))

    elif part_name in ("leg_l", "leg_r") and len(bones) == 3:
        _, b_th, b_ca = bones
        hip_j, knee = np.asarray(axes[b_th][0]), np.asarray(axes[b_th][1])
        ankle = np.asarray(axes[b_ca][1])
        u_th = caps._unit(knee - hip_j)
        u_ca = caps._unit(ankle - knee)
        l_th = max(20.0, math.dist(hip_j, knee))
        l_ca = max(20.0, math.dist(knee, ankle))
        s_hip = (vx - hip_j[0]) * u_th[0] + (vy - hip_j[1]) * u_th[1]
        w_hip = (1.0 - _sigmoid((s_hip + 0.03 * l_th) / max(8.0, 0.14 * l_th))) * 0.40
        axis_k = caps._unit(u_th + u_ca)
        s_knee = (vx - knee[0]) * axis_k[0] + (vy - knee[1]) * axis_k[1]
        t_knee = _sigmoid(s_knee / max(9.0, 0.20 * min(l_th, l_ca)))
        leg_rem = 1.0 - w_hip
        w = np.column_stack((w_hip, leg_rem * (1.0 - t_knee), leg_rem * t_knee))

    elif part_name == "torso" and len(bones) == 2:
        hip_c, neck_c = np.asarray(axes["torso"][0]), np.asarray(axes["torso"][1])
        span = max(20.0, math.dist(hip_c, neck_c))
        u_up = caps._unit(neck_c - hip_c)
        proj = (vx - hip_c[0]) * u_up[0] + (vy - hip_c[1]) * u_up[1]
        w_torso = _sigmoid((proj - 0.18 * span) / (0.20 * span))
        w = np.column_stack((1.0 - w_torso, w_torso))

    elif part_name == "head" and len(bones) == 2:
        # Smooth torso->head neck transition at the collar base
        neck_c, nose_c = np.asarray(axes["head"][0]), np.asarray(axes["head"][1])
        head_h = max(20.0, abs(neck_c[1] - nose_c[1]))
        s_neck = neck_c[1] - vy  # positive upward into the head
        t_head = _sigmoid((s_neck + 0.10 * head_h) / max(8.0, 0.26 * head_h))
        w_torso = (1.0 - t_head) * 0.55
        w = np.column_stack((w_torso, 1.0 - w_torso))

    else:
        w = np.ones((n, len(bones)), dtype=np.float64) / len(bones)

    # Zero out negligible weights (< 0.008) for crisp JSON compactness & renormalize
    w = np.where(w < 0.008, 0.0, w)
    row_sum = np.maximum(1e-9, w.sum(axis=1, keepdims=True))
    return w / row_sum


def build_spine_mesh_json(
    size: tuple[int, int],
    axes: dict[str, tuple[tuple[float, float], tuple[float, float]]],
    parts: dict[str, MeshPart],
) -> dict[str, Any]:
    """Export official Spine 4.2 JSON with weighted `type: "mesh"` attachments."""
    w, h = size
    # Reuse the exact bone hierarchy builder from character_rig
    base_parts_stub = {
        name: rig.RigPart(name, p.bone, p.image, p.x, p.y, p.pivot)
        for name, p in parts.items()
    }
    skel = rig.spine_json(size, axes, base_parts_stub)
    bone_names = [b["name"] for b in skel["bones"]]
    bone_index = {name: i for i, name in enumerate(bone_names)}
    setup_world = wc._world(skel)

    slots = []
    attachments: dict[str, dict[str, Any]] = {}
    for name, part in parts.items():
        slots.append({"name": name, "bone": part.bone, "attachment": name})
        # Convert canvas vertices (y-down) to Spine world (y-up, origin at bottom-center)
        wx = part.vertices_canvas[:, 0] - w / 2.0
        wy = h - part.vertices_canvas[:, 1]

        weighted_verts: list[float | int] = []
        for vi in range(len(part.vertices_canvas)):
            row = part.weights[vi]
            active = [(part.bones[bi], float(row[bi])) for bi in range(len(part.bones)) if row[bi] > 0.0]
            weighted_verts.append(len(active))
            for bname, wt in active:
                bx, by, brot = setup_world[bname]
                # Transform world point into bone's local coordinate system
                dx, dy = wx[vi] - bx, wy[vi] - by
                c, s = math.cos(-brot), math.sin(-brot)
                lx = dx * c - dy * s
                ly = dx * s + dy * c
                weighted_verts.extend([
                    bone_index[bname],
                    round(float(lx), 3),
                    round(float(ly), 3),
                    round(float(wt), 5),
                ])

        uvs_flat = [round(float(val), 5) for pair in part.uvs for val in pair]
        tris_flat = [int(idx) for tri in part.triangles for idx in tri]

        attachments[name] = {
            name: {
                "type": "mesh",
                "path": f"parts/{name}",
                "width": part.image.width,
                "height": part.image.height,
                "uvs": uvs_flat,
                "triangles": tris_flat,
                "vertices": weighted_verts,
                "hull": 0,
            }
        }

    skel["slots"] = slots
    skel["skins"] = [{"name": "default", "attachments": attachments}]
    return skel


def build_dragonbones_json(
    name: str,
    size: tuple[int, int],
    spine_skel: dict[str, Any],
    parts: dict[str, MeshPart],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Export DragonBones 5.5 weighted-mesh skeleton JSON (`*_ske.json`) and texture descriptor."""
    w, h = size
    setup_world = wc._world(spine_skel)

    # DragonBones uses y-down coordinates; Spine uses y-up.
    db_bones = []
    for b in spine_skel["bones"]:
        entry: dict[str, Any] = {"name": b["name"]}
        if "parent" in b:
            entry["parent"] = b["parent"]
        if b.get("length", 0) > 0:
            entry["length"] = round(float(b["length"]), 2)
        tx = round(float(b.get("x", 0.0)), 3)
        ty = round(-float(b.get("y", 0.0)), 3)
        rot = round(-float(b.get("rotation", 0.0)), 3)
        transform: dict[str, float] = {}
        if abs(tx) > 1e-4:
            transform["x"] = tx
        if abs(ty) > 1e-4:
            transform["y"] = ty
        if abs(rot) > 1e-4:
            transform["skX"] = rot
            transform["skY"] = rot
        if transform:
            entry["transform"] = transform
        db_bones.append(entry)

    db_bone_idx = {b["name"]: i for i, b in enumerate(db_bones)}

    db_slots = []
    db_skin_slots = []
    for pname, part in parts.items():
        db_slots.append({"name": pname, "parent": part.bone})
        # Vertices relative to image center in DragonBones y-down local space
        cx = part.x + part.image.width * 0.5
        cy = part.y + part.image.height * 0.5
        local_vx = part.vertices_canvas[:, 0] - cx
        local_vy = part.vertices_canvas[:, 1] - cy
        verts_flat = [round(float(val), 3) for pair in zip(local_vx, local_vy) for val in pair]
        uvs_flat = [round(float(val), 5) for pair in part.uvs for val in pair]
        tris_flat = [int(idx) for tri in part.triangles for idx in tri]

        weights_flat: list[int | float] = []
        for vi in range(len(part.vertices_canvas)):
            row = part.weights[vi]
            active = [(db_bone_idx[part.bones[bi]], float(row[bi])) for bi in range(len(part.bones)) if row[bi] > 0.0]
            weights_flat.append(len(active))
            for b_i, wt in active:
                weights_flat.extend([b_i, round(wt, 5)])

        # DragonBones slotPose (2x3 affine matrix of the mesh center in armature y-down space)
        slot_tx = round(float(cx - w * 0.5), 3)
        slot_ty = round(float(cy - h), 3)
        bone_pose: list[int | float] = []
        for bname in part.bones:
            bx, by, brot = setup_world[bname]
            # Convert y-up world transform to y-down DragonBones armature transform
            ang = -brot
            ca, sa = math.cos(ang), math.sin(ang)
            bone_pose.extend([
                db_bone_idx[bname],
                round(ca, 5), round(sa, 5),
                round(-sa, 5), round(ca, 5),
                round(float(bx), 3), round(float(-by), 3),
            ])

        db_skin_slots.append({
            "name": pname,
            "display": [{
                "name": f"parts/{pname}",
                "type": "mesh",
                "width": part.image.width,
                "height": part.image.height,
                "vertices": verts_flat,
                "uvs": uvs_flat,
                "triangles": tris_flat,
                "weights": weights_flat,
                "slotPose": [1, 0, 0, 1, slot_tx, slot_ty],
                "bonePose": bone_pose,
            }],
        })

    # Convert Spine animations (idle + walk) to DragonBones timeline keyframes
    db_anims = []
    for anim_name, anim_data in (spine_skel.get("animations") or {}).items():
        fps = 24
        bone_timelines = []
        max_dur = 0
        for bname, tracks in (anim_data.get("bones") or {}).items():
            rot_keys = tracks.get("rotate") or []
            tr_keys = tracks.get("translate") or []
            entry_tl: dict[str, Any] = {"name": bname}
            if rot_keys:
                rf = []
                for k_i, k in enumerate(rot_keys):
                    nxt_t = rot_keys[k_i + 1]["time"] if k_i + 1 < len(rot_keys) else k["time"]
                    dur = max(0, round((nxt_t - k["time"]) * fps))
                    rf.append({"duration": dur, "rotate": round(-float(k.get("value", 0.0)), 3)})
                entry_tl["rotateFrame"] = rf
                max_dur = max(max_dur, sum(f["duration"] for f in rf))
            if tr_keys:
                tf = []
                for k_i, k in enumerate(tr_keys):
                    nxt_t = tr_keys[k_i + 1]["time"] if k_i + 1 < len(tr_keys) else k["time"]
                    dur = max(0, round((nxt_t - k["time"]) * fps))
                    tf.append({
                        "duration": dur,
                        "x": round(float(k.get("x", 0.0)), 3),
                        "y": round(-float(k.get("y", 0.0)), 3),
                    })
                entry_tl["translateFrame"] = tf
                max_dur = max(max_dur, sum(f["duration"] for f in tf))
            bone_timelines.append(entry_tl)
        db_anims.append({
            "name": anim_name,
            "duration": max(1, max_dur),
            "playTimes": 0,
            "bone": bone_timelines,
        })

    ske = {
        "frameRate": 24,
        "name": name,
        "version": "5.5",
        "compatibleVersion": "5.5",
        "armature": [{
            "type": "Armature",
            "frameRate": 24,
            "name": "character",
            "aabb": {"x": round(-w * 0.5, 1), "y": -h, "width": w, "height": h},
            "bone": db_bones,
            "slot": db_slots,
            "skin": [{"name": "default", "slot": db_skin_slots}],
            "animation": db_anims,
            "defaultActions": [{"gotoAndPlay": "idle" if "idle" in (spine_skel.get("animations") or {}) else "walk"}],
        }],
    }
    tex = {
        "name": name,
        "width": w,
        "height": h,
        "SubTexture": [
            {
                "name": f"parts/{pname}",
                "path": f"parts/{pname}.png",
                "x": 0,
                "y": 0,
                "width": part.image.width,
                "height": part.image.height,
            }
            for pname, part in parts.items()
        ],
    }
    return ske, tex


def _deform_vertices_lbs(
    part: MeshPart,
    size: tuple[int, int],
    setup_world: dict[str, tuple[float, float, float]],
    pose_world: dict[str, tuple[float, float, float]],
) -> np.ndarray:
    """Compute deformed canvas-space vertex positions via vectorized 2D Linear Blend Skinning."""
    w, h = size
    # Bind vertices in Spine y-up world coordinates
    vx_w = part.vertices_canvas[:, 0] - w * 0.5
    vy_w = h - part.vertices_canvas[:, 1]

    out_x = np.zeros_like(vx_w)
    out_y = np.zeros_like(vy_w)

    for bi, bname in enumerate(part.bones):
        wt = part.weights[:, bi]
        if not np.any(wt > 0.0):
            continue
        bx0, by0, r0 = setup_world[bname]
        bx1, by1, r1 = pose_world[bname]
        dr = r1 - r0
        c, s = math.cos(dr), math.sin(dr)
        dx = vx_w - bx0
        dy = vy_w - by0
        px = bx1 + dx * c - dy * s
        py = by1 + dx * s + dy * c
        out_x += wt * px
        out_y += wt * py

    # Convert back to canvas y-down pixel space
    return np.column_stack((out_x + w * 0.5, h - out_y))


def _rasterize_mesh_onto(
    canvas_rgba: np.ndarray,
    src_rgba: np.ndarray,
    src_uv_px: np.ndarray,
    dst_xy: np.ndarray,
    triangles: np.ndarray,
    pad_x: int,
    pad_y: int,
) -> None:
    """Rasterize a deformed 2D triangle mesh onto `canvas_rgba` (float32 premultiplied) with bilinear sampling."""
    ch, cw = canvas_rgba.shape[:2]
    sh, sw = src_rgba.shape[:2]
    # Premultiply source once for clean halo-free bilinear interpolation
    src_f = src_rgba.astype(np.float32)
    src_a = src_f[..., 3:4] / 255.0
    src_pm = np.concatenate((src_f[..., :3] * src_a, src_f[..., 3:4]), axis=-1)

    dst_s = dst_xy + np.array((pad_x, pad_y), dtype=np.float64)

    for i0, i1, i2 in triangles:
        p0, p1, p2 = dst_s[i0], dst_s[i1], dst_s[i2]
        x0, y0 = p0[0], p0[1]
        x1, y1 = p1[0], p1[1]
        x2, y2 = p2[0], p2[1]

        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(area) < 1e-4:
            continue

        min_x = max(0, int(math.floor(min(x0, x1, x2))))
        max_x = min(cw - 1, int(math.ceil(max(x0, x1, x2))))
        min_y = max(0, int(math.floor(min(y0, y1, y2))))
        max_y = min(ch - 1, int(math.ceil(max(y0, y1, y2))))
        if min_x > max_x or min_y > max_y:
            continue

        gx = np.arange(min_x, max_x + 1, dtype=np.float64)[None, :] + 0.5
        gy = np.arange(min_y, max_y + 1, dtype=np.float64)[:, None] + 0.5

        inv_a = 1.0 / area
        l0 = ((x1 - gx) * (y2 - gy) - (x2 - gx) * (y1 - gy)) * inv_a
        l1 = ((x2 - gx) * (y0 - gy) - (x0 - gx) * (y2 - gy)) * inv_a
        l2 = 1.0 - l0 - l1

        inside = (l0 >= -1e-4) & (l1 >= -1e-4) & (l2 >= -1e-4)
        if not inside.any():
            continue

        u0, v0 = src_uv_px[i0]
        u1, v1 = src_uv_px[i1]
        u2, v2 = src_uv_px[i2]

        b_y, b_x = np.nonzero(inside)
        w0, w1, w2 = l0[b_y, b_x], l1[b_y, b_x], l2[b_y, b_x]
        su = np.clip(w0 * u0 + w1 * u1 + w2 * u2, 0.0, sw - 1.001)
        sv = np.clip(w0 * v0 + w1 * v1 + w2 * v2, 0.0, sh - 1.001)

        ix = np.floor(su).astype(np.int32)
        iy = np.floor(sv).astype(np.int32)
        fx = (su - ix).astype(np.float32)[:, None]
        fy = (sv - iy).astype(np.float32)[:, None]

        c00 = src_pm[iy, ix]
        c10 = src_pm[iy, ix + 1]
        c01 = src_pm[iy + 1, ix]
        c11 = src_pm[iy + 1, ix + 1]
        sample = (
            c00 * ((1.0 - fx) * (1.0 - fy))
            + c10 * (fx * (1.0 - fy))
            + c01 * ((1.0 - fx) * fy)
            + c11 * (fx * fy)
        )
        valid = sample[:, 3] > 0.5
        if not valid.any():
            continue

        py = b_y[valid] + min_y
        px = b_x[valid] + min_x
        s_pix = sample[valid]
        sa = s_pix[:, 3:4] / 255.0
        dst_pix = canvas_rgba[py, px]
        canvas_rgba[py, px] = s_pix + dst_pix * (1.0 - sa)


def _pm_to_pil(canvas_pm: np.ndarray) -> Image.Image:
    a = np.clip(canvas_pm[..., 3:4], 0.0, 255.0)
    rgb = np.where(a > 0.5, canvas_pm[..., :3] * (255.0 / np.maximum(a, 1e-3)), 0.0)
    out = np.concatenate((np.clip(np.rint(rgb), 0, 255), np.clip(np.rint(a), 0, 255)), axis=-1).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def _cyclic_catmull_rom(values: list[float], u: float) -> float:
    """Periodic Catmull-Rom spline interpolation for silky cyclic walk/idle frames."""
    n = len(values)
    if n == 0:
        return 0.0
    if n == 1:
        return float(values[0])
    pos = (u % 1.0) * n
    i1 = int(math.floor(pos)) % n
    t = pos - math.floor(pos)
    p0 = float(values[(i1 - 1) % n])
    p1 = float(values[i1])
    p2 = float(values[(i1 + 1) % n])
    p3 = float(values[(i1 + 2) % n])
    t2 = t * t
    t3 = t2 * t
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
    )


def _world_at_phase(skeleton: dict[str, Any], phase_u: float, anim: str = "walk") -> dict[str, tuple[float, float, float]]:
    """Evaluate smooth interpolated Spine world transforms at normalized cycle phase `phase_u in [0, 1)`."""
    tracks = skeleton["animations"][anim]["bones"]
    result: dict[str, tuple[float, float, float]] = {}
    for bone in skeleton["bones"]:
        name = bone["name"]
        ox, oy, base = result[bone["parent"]] if "parent" in bone else (0.0, 0.0, 0.0)
        modifiers = tracks.get(name, {})
        tx, ty = 0.0, 0.0
        if "translate" in modifiers:
            keys = modifiers["translate"][:-1] or modifiers["translate"]
            xs = [float(k.get("x", 0.0)) for k in keys]
            ys = [float(k.get("y", 0.0)) for k in keys]
            tx = _cyclic_catmull_rom(xs, phase_u)
            ty = _cyclic_catmull_rom(ys, phase_u)
        angle = 0.0
        if "rotate" in modifiers:
            keys = modifiers["rotate"][:-1] or modifiers["rotate"]
            rs = [float(k.get("value", 0.0)) for k in keys]
            angle = _cyclic_catmull_rom(rs, phase_u)
        x, y = wc._rotate(bone.get("x", 0.0) + tx, bone.get("y", 0.0) + ty, base)
        result[name] = (x + ox, y + oy, base + math.radians(bone.get("rotation", 0.0) + angle))
    return result


def mesh_walk_animation(
    skeleton: dict[str, Any],
    parts: dict[str, MeshPart],
    size: tuple[int, int],
    *,
    stylized_chibi: bool = False,
    toe_offsets: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Author a dynamic, full-stride 8-keyframe 3/4 walk cycle for 2D flexible mesh skinning.

    Features classic Contact -> Down -> Pass -> Up weight transfer, bold heroic stride span
    (~0.60 * leg reach for normal adults, ~0.48 * leg reach for chibi), crisp high-knee
    swing foot clearance, full heel-strike to toe-off ankle roll, forward torso momentum,
    and counter-phase arm swings with elbow follow-through.
    """
    rest = wc._world(skeleton)
    w, h = size
    steps = wc.STEPS
    # Purposeful forward walking lean (deepens on Down recoil, rises on Up push-off)
    lean = ([-2.8, -4.4, -3.2, -1.8] if stylized_chibi else [-3.8, -5.8, -4.2, -2.4]) * 2
    head_counter = (
        [2.0, 3.4, 2.0, 0.9, 1.9, 3.2, 1.8, 0.8]
        if stylized_chibi
        else [2.8, 4.4, 2.8, 1.4, 2.6, 4.2, 2.6, 1.2]
    )
    bones: dict[str, Any] = {
        "torso": {"rotate": wc._keys(lean)},
        "head": {"rotate": wc._keys(head_counter)},
    }

    # Dynamic, symmetric counter-phase arm swing with natural downward-forward elbow follow-through
    arm_scale = 0.86 if stylized_chibi else 1.00
    arm_base = (-28.0, -22.0, -7.0, 11.0, 23.0, 18.0, 4.0, -14.0)
    elbow_base = (8.0, 10.0, 15.0, 22.0, 28.0, 30.0, 20.0, 12.0)
    for side, delay in (("_r", 0), ("_l", steps // 2)):
        parent, child = "upper_arm" + side, "lower_arm" + side
        base = math.degrees(rest[parent][2])
        rel = math.degrees(rest[child][2]) - base
        # Swing freely around natural downward arc (-90°) without clipping the forward swing
        swing = [wc._short(arm_base[(i + delay) % steps] * arm_scale - 90.0 - base) for i in range(steps)]
        max_rot = 76.0 if stylized_chibi else 74.0
        swing = [max(-max_rot, min(max_rot, v)) for v in swing]
        curl = [max(-48.0, min(48.0, wc._short(elbow_base[(i + delay) % steps] - rel) * 0.88)) for i in range(steps)]
        bones[parent] = {"rotate": wc._keys(swing)}
        bones[child] = {"rotate": wc._keys(curl)}

    # Full-stride lower-body kinematics with high-knee swing clearance and full ankle roll
    sockets = {}
    for side in ("_r", "_l"):
        hip_p, knee_p, ankle_p = (rest[k + side][:2] for k in ("thigh", "calf", "foot"))
        sockets[side] = (math.dist(hip_p, knee_p), math.dist(knee_p, ankle_p))
    reach = min(a + b for a, b in sockets.values())

    stride_scale = 0.78 if stylized_chibi else 1.00
    # Contact(+0.31) -> Down(+0.15) -> Pass(-0.03) -> Up(-0.20) -> ToeOff(-0.34) -> Lift(-0.24) -> KneeDrive(+0.02) -> Reach(+0.23)
    path = tuple(v * stride_scale for v in (0.310, 0.150, -0.030, -0.200, -0.340, -0.240, 0.020, 0.230))
    flexion = (
        (6.0, 24.0, 10.0, 8.0, 14.0, 40.0, 46.0, 20.0)
        if stylized_chibi
        else (6.0, 30.0, 10.0, 8.0, 16.0, 50.0, 56.0, 22.0)
    )
    sole_pitch_base = (16.0, 0.0, 0.0, -14.0, -24.0, -20.0, -8.0, 8.0)

    for side, delay in (("_r", 0), ("_l", steps // 2)):
        thigh, calf, foot = (n + side for n in ("thigh", "calf", "foot"))
        a, b = sockets[side]
        base = math.degrees(rest[thigh][2])
        bind = math.degrees(rest[calf][2]) - base
        # Blend hip sockets slightly closer to stride centerline so BOTH Contact frames open equally wide
        offset = float(np.clip((rest[thigh][0] - rest["hip"][0]) * 0.50, -0.075 * reach, 0.075 * reach))
        side_key = "right" if side == "_r" else "left"
        toe_dx = (toe_offsets or {}).get(side_key, 24.0)
        pitch_damp = 0.45 if toe_dx < 10.0 else 0.95

        thigh_keys, knee_keys, ankle_keys = [], [], []
        for i in range(steps):
            phase = (i + delay) % steps
            bend = math.radians(flexion[phase])
            dx = path[phase] * reach - offset
            diag = math.hypot(a + b * math.cos(bend), b * math.sin(bend))
            ratio = max(-0.88, min(0.88, dx / max(1e-6, diag)))
            femur = math.asin(ratio) + math.atan2(b * math.sin(bend), a + b * math.cos(bend))
            thigh_keys.append(wc._short(math.degrees(femur) - 90.0 - base))
            knee_keys.append(wc._short(-flexion[phase] - bind))
            calf_world = base + thigh_keys[-1] + bind + knee_keys[-1]
            change = wc._short(calf_world - math.degrees(rest[calf][2]))
            target_pitch = sole_pitch_base[phase] * pitch_damp
            ankle_ang = wc._short(target_pitch - change)
            ankle_keys.append(float(np.clip(ankle_ang, -34.0, 28.0)))

        bones[thigh] = {"rotate": wc._keys(thigh_keys)}
        bones[calf] = {"rotate": wc._keys(knee_keys)}
        bones[foot] = {"rotate": wc._keys(ankle_keys)}

    motion = {"bones": bones}
    animated = dict(skeleton, animations={"walk": motion})

    # Ground stance foot solidly on the floor, preserve rhythmic Contact -> Down -> Pass -> Up
    # pelvic vertical bounce, and enforce unmistakable swing-foot clearance above the ground!
    floor_y: dict[str, list[float]] = {"leg_r": [], "leg_l": []}
    neutral_floor = min(
        float(h - parts[ln].vertices_canvas[:, 1].max()) for ln in ("leg_r", "leg_l")
    )
    for i in range(steps):
        pose = wc._world(animated, i, anim="walk")
        for ln in ("leg_r", "leg_l"):
            def_xy = _deform_vertices_lbs(parts[ln], size, rest, pose)
            floor_y[ln].append(float(h - def_xy[:, 1].max()))

    # Contact(0,4) baseline, Down(1,5) cushioned drop, Pass(2,6) rising, Up(3,7) high point
    bounce_amp = 0.020 if stylized_chibi else 0.028
    # Desired relative hip height rhythm (in y-up) + minimum swing foot clearance above floor
    bounce_curve = (0.0, -1.0, 0.35, 0.95)
    min_clearance_curve = (0.0, 0.045, 0.085, 0.040) if not stylized_chibi else (0.0, 0.035, 0.065, 0.030)
    max_socket_shift = 0.060 * reach

    # Anchor hip height so Contact feet rest cleanly at neutral_floor while preserving Up/Down arc
    contact_centre = sum(floor_y[ln][i] for ln in ("leg_r", "leg_l") for i in (0, 4)) / 4.0
    thigh_ty: dict[str, list[float]] = {"leg_r": [], "leg_l": []}
    hip_lift: list[float] = []
    for i in range(steps):
        sub = i % 4
        stance, swing = ("leg_r", "leg_l") if i < 4 else ("leg_l", "leg_r")
        target_clearance = min_clearance_curve[sub] * reach
        # Desired support y-offset: negative bounce_curve moves hip DOWN -> floor_y goes higher relative to hip
        desired_support = contact_centre - bounce_curve[sub] * bounce_amp * reach
        # Keep stance foot strictly planted on ground line within physical hip-socket allowance
        low = floor_y[stance][i] - max_socket_shift
        high = floor_y[stance][i] + max_socket_shift
        support = float(np.clip(desired_support, low, high))
        stance_shift = support - floor_y[stance][i]
        # Ensure swing foot lifts at least `target_clearance` above the planted ground line
        actual_clearance = floor_y[swing][i] - support
        if actual_clearance < target_clearance:
            swing_shift = float(np.clip(target_clearance - actual_clearance, 0.0, max_socket_shift))
        else:
            swing_shift = 0.0
        thigh_ty[stance].append(stance_shift)
        thigh_ty[swing].append(swing_shift)
        hip_lift.append(neutral_floor - support)

    bones["thigh_r"]["translate"] = wc._keys(thigh_ty["leg_r"], "y")
    bones["thigh_l"]["translate"] = wc._keys(thigh_ty["leg_l"], "y")
    bones["hip"] = {"translate": wc._keys(hip_lift, "y")}
    return motion


def mesh_idle_animation(
    skeleton: dict[str, Any],
    parts: dict[str, MeshPart],
    size: tuple[int, int],
) -> dict[str, Any]:
    """Author a grounded 8-frame breathing idle loop using flexible mesh weights."""
    rest = wc._world(skeleton)
    w, h = size
    steps = wc.STEPS
    phases = [2.0 * math.pi * i / steps for i in range(steps)]
    breath = [0.5 * (1.0 - math.cos(p)) for p in phases]

    bones: dict[str, Any] = {
        "torso": {"rotate": wc._keys([1.8 * math.sin(p) for p in phases], frame_ms=wc.IDLE_FRAME_MS)},
        "head": {"rotate": wc._keys([-2.2 * math.sin(p - math.pi / 4.0) for p in phases], frame_ms=wc.IDLE_FRAME_MS)},
        "upper_arm_r": {"rotate": wc._keys([3.6 * math.sin(p - 0.35) for p in phases], frame_ms=wc.IDLE_FRAME_MS)},
        "lower_arm_r": {"rotate": wc._keys([-3.4 * math.sin(p - 0.90) for p in phases], frame_ms=wc.IDLE_FRAME_MS)},
        "upper_arm_l": {"rotate": wc._keys([-3.0 * math.sin(p - 0.35) for p in phases], frame_ms=wc.IDLE_FRAME_MS)},
        "lower_arm_l": {"rotate": wc._keys([2.8 * math.sin(p - 0.90) for p in phases], frame_ms=wc.IDLE_FRAME_MS)},
    }
    for side in ("_r", "_l"):
        bones["thigh" + side] = {"rotate": wc._keys([2.4 * b for b in breath], frame_ms=wc.IDLE_FRAME_MS)}
        bones["calf" + side] = {"rotate": wc._keys([-4.8 * b for b in breath], frame_ms=wc.IDLE_FRAME_MS)}
        if "foot" + side in rest:
            bones["foot" + side] = {"rotate": wc._keys([2.4 * b for b in breath], frame_ms=wc.IDLE_FRAME_MS)}

    motion = {"bones": bones}
    animated = dict(skeleton, animations={"idle": motion})
    neutral_floor = min(float(h - parts[ln].vertices_canvas[:, 1].max()) for ln in ("leg_r", "leg_l"))
    lift = []
    for i in range(steps):
        pose = wc._world(animated, i, anim="idle")
        lowest = min(
            float(h - _deform_vertices_lbs(parts[ln], size, rest, pose)[:, 1].max())
            for ln in ("leg_r", "leg_l")
        )
        lift.append(neutral_floor - lowest)
    bones["hip"] = {"translate": wc._keys(lift, "y", frame_ms=wc.IDLE_FRAME_MS)}
    return motion


def render_mesh_frames(
    skeleton: dict[str, Any],
    parts: dict[str, MeshPart],
    size: tuple[int, int],
    *,
    anim: str = "walk",
    num_frames: int = wc.STEPS,
) -> list[Image.Image]:
    """Render `num_frames` cyclic frames of an animation using true 2D LBS mesh deformation.

    When `num_frames == wc.STEPS` (8), evaluates the exact authored Spine keyframes.
    When `num_frames > wc.STEPS` (e.g. 16 for silky 20 FPS GIFs), uses periodic Catmull-Rom
    spline interpolation across the cycle so transitions are fluid and loop seamlessly.
    """
    w, h = size
    pad = max(w, h) // 4
    setup = wc._world(skeleton)
    part_arrays = {name: np.asarray(p.image) for name, p in parts.items()}
    part_uv_px = {
        name: np.column_stack((p.vertices_canvas[:, 0] - p.x, p.vertices_canvas[:, 1] - p.y))
        for name, p in parts.items()
    }
    order = [s["name"] for s in skeleton["slots"]]
    count = max(1, int(num_frames))

    raw_frames: list[Image.Image] = []
    for i in range(count):
        if count == wc.STEPS:
            pose = wc._world(skeleton, i, anim=anim)
        else:
            pose = _world_at_phase(skeleton, i / float(count), anim=anim)
        buf = np.zeros((h + 2 * pad, w + 2 * pad, 4), dtype=np.float32)
        for pname in order:
            p = parts[pname]
            dst_xy = _deform_vertices_lbs(p, size, setup, pose)
            _rasterize_mesh_onto(buf, part_arrays[pname], part_uv_px[pname], dst_xy, p.triangles, pad, pad)
        raw_frames.append(_pm_to_pil(buf))

    # Tight shared bounding box across all rendered frames (identical framing to walk_cycle.py)
    boxes = [f.getchannel("A").getbbox() for f in raw_frames]
    boxes = [b for b in boxes if b is not None]
    if not boxes:
        return raw_frames
    lo_x = min(b[0] for b in boxes)
    lo_y = min(b[1] for b in boxes)
    hi_x = max(b[2] for b in boxes)
    hi_y = max(b[3] for b in boxes)
    span = max(hi_x - lo_x, hi_y - lo_y)
    margin = max(14, round(span * 0.045))
    cx = (lo_x + hi_x) // 2
    cy = (lo_y + hi_y) // 2
    half = span // 2 + margin
    crop_box = (cx - half, cy - half, cx + half, cy + half)
    return [f.crop(crop_box).resize((512, 512), Image.Resampling.LANCZOS) for f in raw_frames]


def _render_strip_and_gif(
    sheet_rgba_frames: list[Image.Image],
    *,
    title: str,
    labels: tuple[str, ...],
    frame_ms: int,
    gif_rgba_frames: list[Image.Image] | None = None,
    gif_frame_ms: int | None = None,
) -> tuple[Image.Image, bytes]:
    panels = []
    for frame in sheet_rgba_frames:
        panel = Image.new("RGBA", frame.size, wc.BG)
        panel.alpha_composite(frame)
        panels.append(panel)

    tile_w, tile_h = 260, 260
    sheet = Image.new("RGBA", (tile_w * len(panels) + 16, tile_h + 110), wc.INK)
    draw = ImageDraw.Draw(sheet)
    draw.text((18, 16), title, wc.MINT, rig._font(22))
    for i, panel in enumerate(panels):
        thumb = panel.resize((tile_w - 6, tile_h), Image.Resampling.LANCZOS)
        x = 8 + i * tile_w
        sheet.alpha_composite(thumb, (x, 56))
        lbl = f"{i + 1:02d}  {labels[i % len(labels)]}"
        draw.text((x + 8, tile_h + 68), lbl, wc.MINT if i % 4 == 0 else "#d8e6ea", rig._font(16))

    if gif_rgba_frames is not None:
        gif_panels = []
        for frame in gif_rgba_frames:
            panel = Image.new("RGBA", frame.size, wc.BG)
            panel.alpha_composite(frame)
            gif_panels.append(panel)
    else:
        gif_panels = panels
    dur = int(gif_frame_ms if gif_frame_ms is not None else frame_ms)
    gif_bytes = wc._gif([p.resize((448, 448), Image.Resampling.LANCZOS).convert("RGB") for p in gif_panels], duration_ms=dur)
    return sheet, gif_bytes


def render_mesh_weights_preview(
    image: Image.Image,
    parts: dict[str, MeshPart],
    axes: dict[str, tuple[tuple[float, float], tuple[float, float]]],
    points: dict[str, Any],
    *,
    backend_tag: str = "2D MESH SKINNING",
) -> Image.Image:
    """Render an engineer-grade 2D mesh wireframe + bone-weight heatmap visualization."""
    w, h = image.size
    base = Image.new("RGBA", (w, h), "#101b27")
    # Faintly show the original character underneath so weights & wireframe pop clearly
    dim = image.copy()
    arr = np.asarray(dim).astype(np.float32)
    arr[..., :3] *= 0.52
    base.alpha_composite(Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA"))

    # Paint vertex-blended bone-weight heatmap onto a semi-transparent overlay
    overlay = np.zeros((h, w, 4), dtype=np.float32)
    for part in parts.values():
        p_colors = np.array([BONE_COLORS.get(b, (148, 163, 184)) for b in part.bones], dtype=np.float32)
        v_rgb = part.weights @ p_colors  # (N, 3)
        for i0, i1, i2 in part.triangles:
            p0, p1, p2 = part.vertices_canvas[i0], part.vertices_canvas[i1], part.vertices_canvas[i2]
            c_tri = (v_rgb[i0] + v_rgb[i1] + v_rgb[i2]) / 3.0
            min_x = max(0, int(math.floor(min(p0[0], p1[0], p2[0]))))
            max_x = min(w - 1, int(math.ceil(max(p0[0], p1[0], p2[0]))))
            min_y = max(0, int(math.floor(min(p0[1], p1[1], p2[1]))))
            max_y = min(h - 1, int(math.ceil(max(p0[1], p1[1], p2[1]))))
            if min_x > max_x or min_y > max_y:
                continue
            area = (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p2[0] - p0[0]) * (p1[1] - p0[1])
            if abs(area) < 1e-4:
                continue
            gx = np.arange(min_x, max_x + 1, dtype=np.float64)[None, :] + 0.5
            gy = np.arange(min_y, max_y + 1, dtype=np.float64)[:, None] + 0.5
            inv = 1.0 / area
            l0 = ((p1[0] - gx) * (p2[1] - gy) - (p2[0] - gx) * (p1[1] - gy)) * inv
            l1 = ((p2[0] - gx) * (p0[1] - gy) - (p0[0] - gx) * (p2[1] - gy)) * inv
            l2 = 1.0 - l0 - l1
            inside = (l0 >= -1e-4) & (l1 >= -1e-4) & (l2 >= -1e-4)
            if inside.any():
                by, bx = np.nonzero(inside)
                overlay[by + min_y, bx + min_x, :3] = c_tri
                overlay[by + min_y, bx + min_x, 3] = 110.0

    # Mask heatmap strictly to the character alpha silhouette
    char_a = np.asarray(image.getchannel("A")).astype(np.float32) / 255.0
    overlay[..., 3] *= char_a
    base.alpha_composite(Image.fromarray(np.clip(overlay, 0, 255).astype(np.uint8), "RGBA"))

    # Draw crisp mesh triangle wireframe clipped cleanly to character silhouette (+4px halo)
    wire_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    wdraw = ImageDraw.Draw(wire_layer)
    total_v = sum(len(p.vertices_canvas) for p in parts.values())
    total_t = sum(len(p.triangles) for p in parts.values())
    for part in parts.values():
        verts = part.vertices_canvas
        drawn_edges: set[tuple[int, int]] = set()
        for i0, i1, i2 in part.triangles:
            for a, b in ((i0, i1), (i1, i2), (i2, i0)):
                key = (a, b) if a < b else (b, a)
                if key in drawn_edges:
                    continue
                drawn_edges.add(key)
                wdraw.line(
                    (float(verts[a][0]), float(verts[a][1]), float(verts[b][0]), float(verts[b][1])),
                    fill=(226, 244, 255, 138),
                    width=1,
                )
    wire_arr = np.asarray(wire_layer).copy()
    wire_mask = ndi.binary_dilation(char_a >= 0.06, iterations=4)
    wire_arr[..., 3] = np.where(wire_mask, wire_arr[..., 3], 0)
    base.alpha_composite(Image.fromarray(wire_arr, "RGBA"))

    draw = ImageDraw.Draw(base)

    # Overlay clean bone hierarchy lines & joint dots
    for bname, (a, b) in axes.items():
        col = BONE_COLORS.get(bname, (248, 250, 252))
        draw.line((a[0], a[1], b[0], b[1]), fill="#09111a", width=7)
        draw.line((a[0], a[1], b[0], b[1]), fill=col, width=3)
    for bname, (a, b) in axes.items():
        for pt in (a, b):
            draw.ellipse((pt[0] - 6, pt[1] - 6, pt[0] + 6, pt[1] + 6), fill="#f8fafc", outline="#0b1320", width=2)

    # Header badge
    draw.rounded_rectangle((18, 16, 620, 56), radius=8, fill=(9, 17, 29, 215), outline=(56, 189, 248, 160), width=1)
    draw.text(
        (30, 25),
        f"{backend_tag}  ·  6 PARTS  ·  {total_v} VERTS  ·  {total_t} TRIS",
        "#7dd3fc",
        rig._font(15),
    )
    return base


def _mesh_parts_sheet(parts: dict[str, MeshPart], walk_sheet: Image.Image) -> Image.Image:
    cols = 3
    rows = math.ceil(len(parts) / cols)
    card_w, card_h = 340, 380
    top_h = 74 + rows * card_h
    w_total = cols * card_w + 24
    # Fit walk strip neatly under the 6 whole-limb cards
    ws_h = round(walk_sheet.height * (w_total - 24) / walk_sheet.width)
    sheet = Image.new("RGBA", (w_total, top_h + ws_h + 24), wc.INK)
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (20, 20),
        f"2D MESH PARTS  /  {len(parts):02d} WHOLE LIMBS  +  BONE WEIGHTS",
        wc.MINT,
        rig._font(24),
    )
    for i, part in enumerate(parts.values()):
        x = 12 + (i % cols) * card_w
        y = 70 + (i // cols) * card_h
        draw.rounded_rectangle((x, y, x + card_w - 14, y + card_h - 14), 12, fill="#1c3140")
        thumb = part.image.copy()
        thumb.thumbnail((card_w - 48, 256), Image.Resampling.LANCZOS)
        sheet.alpha_composite(thumb, (x + (card_w - 14 - thumb.width) // 2, y + 14 + (260 - thumb.height) // 2))
        draw.text((x + 16, y + 286), f"{i + 1:02d}  {part.name}", "#f9f4ea", rig._font(21))
        draw.text(
            (x + 16, y + 316),
            f"{part.image.width}x{part.image.height}  |  {len(part.vertices_canvas)}V / {len(part.triangles)}T",
            "#91b8c3",
            rig._font(15),
        )
        draw.text(
            (x + 16, y + 338),
            "Bones: " + " + ".join(part.bones),
            "#7dd3fc",
            rig._font(14),
        )

    ws_resized = walk_sheet.resize((w_total - 24, ws_h), Image.Resampling.LANCZOS)
    sheet.alpha_composite(ws_resized, (12, top_h + 6))
    return sheet


def slice_character_mesh_parts(
    image: Image.Image,
    keypoints,
    *,
    rig_view: str = rig.THREE_QUARTER,
    stylized_chibi: bool = False,
    sam2_probs: dict[str, np.ndarray] | None = None,
) -> tuple[dict[str, MeshPart], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Slice a validated character into 6 whole-limb weighted meshes with root-hinge underpainting."""
    walk = rig_view == rig.THREE_QUARTER
    gate = rig.validate_rig_view(image, keypoints, rig_view, stylized_chibi=stylized_chibi)
    if not gate["passed"]:
        raise ValueError("rig gate: " + ", ".join(gate["issues"]))
    points = gate["keypoints"]
    axes = rig._segments(points)

    pixels = np.asarray(image)
    alpha = pixels[..., 3]
    owners = rig._connected_owners(
        alpha, axes, points, walk,
        protect_chest=walk,
        use_airgap=(not walk),
        stylized_chibi=stylized_chibi,
    )
    names = rig.PARTS
    if walk:
        rig._split_feet(owners, alpha, axes, points)
        names = rig.PARTS_12

    layers, cap_metrics = _synthesize_root_caps(
        pixels, owners, axes, names, walk=walk, stylized_chibi=stylized_chibi, sam2_probs=sam2_probs,
    )

    order = MESH_ORDER if walk else MESH_ORDER_FRONT
    parts: dict[str, MeshPart] = {}
    for name in order:
        layer_img = Image.fromarray(layers[name], "RGBA")
        box = layer_img.getchannel("A").getbbox()
        if not box:
            raise ValueError(f"empty mesh rig part: {name}")
        cropped = layer_img.crop(box)
        ox, oy = box[0], box[1]
        part_bones = PART_BONES[name]
        if not walk and name in ("leg_l", "leg_r"):
            part_bones = part_bones[:3]  # ("hip", "thigh_*", "calf_*")
        v_canvas, uvs, tris = _build_part_mesh(np.asarray(cropped.getchannel("A")), ox, oy)
        weights = _compute_bone_weights(name, part_bones, v_canvas, axes)
        primary_bone = PART_PRIMARY_BONE[name]
        pivot = axes[primary_bone][0]
        parts[name] = MeshPart(
            name=name,
            bone=primary_bone,
            image=cropped,
            x=ox,
            y=oy,
            pivot=pivot,
            bones=part_bones,
            vertices_canvas=v_canvas,
            uvs=uvs,
            triangles=tris,
            weights=weights,
        )
    return parts, axes, gate, cap_metrics


def export_2d_mesh_rig_bundle(
    output_root,
    spec: rig.CharacterSpec,
    image: Image.Image,
    keypoints,
    *,
    detector: str = "rtmpose_onnx",
    stylized_chibi: bool = False,
    hand_review: dict[str, Any] | None = None,
    sam2_probs: dict[str, np.ndarray] | None = None,
    semantic_report: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], MeshRigBundle]:
    """Export a complete 2D flexible weighted-mesh character rig bundle.

    Writes 6 whole-limb PNGs, 6-layer PSD, Spine 4.2 weighted-mesh JSON, DragonBones 5.5
    weighted-mesh JSON, weight-heatmap preview, flexible idle+walk GIFs/sheets, and interactive HTML.
    """
    parts, axes, gate, cap_metrics = slice_character_mesh_parts(
        image, keypoints, rig_view=spec.rig_view, stylized_chibi=stylized_chibi, sam2_probs=sam2_probs,
    )
    if hand_review is not None:
        gate["hand_review"] = hand_review
    if semantic_report is not None:
        gate["semantic_segmentation"] = semantic_report

    spine_skel = build_spine_mesh_json(image.size, axes, parts)
    pose_m = gate.get("pose_metrics") or {}
    toe_offsets = {
        "left": float(pose_m.get("left_toe_offset_px", 25.0)),
        "right": float(pose_m.get("right_toe_offset_px", 25.0)),
    }
    spine_skel["animations"] = {
        "walk": mesh_walk_animation(
            spine_skel, parts, image.size, stylized_chibi=stylized_chibi, toe_offsets=toe_offsets,
        ),
        "idle": mesh_idle_animation(spine_skel, parts, image.size),
    }

    db_ske, db_tex = build_dragonbones_json(spec.asset_id, image.size, spine_skel, parts)

    # Render 16 silky Catmull-Rom frames for GIF/HTML (20 FPS, 0.80s cycle); slice every 2nd for the 8-pose sheet!
    walk_rgba_16 = render_mesh_frames(spine_skel, parts, image.size, anim="walk", num_frames=16)
    walk_rgba_8 = walk_rgba_16[::2]
    idle_rgba = render_mesh_frames(spine_skel, parts, image.size, anim="idle", num_frames=wc.STEPS)
    walk_sheet, walk_gif = _render_strip_and_gif(
        walk_rgba_8,
        title="2D MESH WALK  /  8 KEY POSES (16F SMOOTH)  ·  LBS WEIGHTED SKINNING",
        labels=wc.PHASES,
        frame_ms=wc.FRAME_MS,
        gif_rgba_frames=walk_rgba_16,
        gif_frame_ms=wc.FRAME_MS // 2,
    )
    idle_sheet, idle_gif = _render_strip_and_gif(
        idle_rgba, title="2D MESH IDLE  /  8 POSES  ·  BREATHING STANCE", labels=wc.IDLE_PHASES, frame_ms=wc.IDLE_FRAME_MS,
    )
    anim_html = wc.build_interactive_anim_html(spec.name, idle_rgba, walk_rgba_16)
    preview_img = rig.rig_preview(image, gate["keypoints"])
    seg_backend = str((semantic_report or {}).get("backend") or ("sam2_pose" if sam2_probs else "geometric"))
    badge_tag = "QWEN3-VL + SAM 2.1 MESH" if seg_backend == "qwen3vl_sam2" else ("SAM 2.1 MESH" if seg_backend == "sam2_pose" else "2D MESH SKINNING")
    weights_img = render_mesh_weights_preview(image, parts, axes, gate["keypoints"], backend_tag=badge_tag)
    parts_sheet = _mesh_parts_sheet(parts, walk_sheet)

    rig_parts_for_psd = {
        name: rig.RigPart(name, p.bone, p.image, p.x, p.y, p.pivot)
        for name, p in parts.items()
    }
    psd = rig.layered_psd(image.size, rig_parts_for_psd)
    layers_meta = [p.metadata() for p in parts.values()]
    layout = {
        "origin": "top-left",
        "size": list(image.size),
        "rig_mode": "2d_mesh_lbs",
        "joint_caps": cap_metrics,
        "layers": layers_meta,
    }

    contract = asdict(spec)
    contract["rig_mode"] = "2d_mesh_lbs"
    signature = rig.digest({
        "version": 3,
        "spec": contract,
        "gate": gate,
        "detector": detector,
        "layers": layers_meta,
        "pixels": hashlib.sha256(image.tobytes()).hexdigest(),
        "psd": hashlib.sha256(psd).hexdigest(),
        "spine": spine_skel,
    })[:16]

    rel = f"characters/{spec.tier}/{spec.asset_id}/{signature}"
    meta = {
        "run_id": spec.run_id,
        "asset_id": spec.asset_id,
        "plan_signature": signature,
        "source": "character_mesh_rig",
        "provenance": {"seed": spec.seed, "final_prompt": spec.apose_prompt, "detector": detector, "rig_mode": "2d_mesh_lbs"},
    }
    png = store._png(image, meta)
    thumbs = store.previews(image)
    base_name = "three_quarter_right" if spec.rig_view == rig.THREE_QUARTER else "apose"

    payload: dict[str, bytes] = {
        f"{base_name}.png": png,
        "rig_preview.png": store._png(preview_img, {}),
        "mesh_weights_preview.png": store._png(weights_img, {}),
        "parts_sheet.png": store._png(parts_sheet, {}),
        "parts.json": rig._json(layout),
        "rig_report.json": rig._json(gate),
        "character_rig.psd": psd,
        "spine_skeleton.json": rig._json(spine_skel),
        "dragonbones_ske.json": rig._json(db_ske),
        "dragonbones_tex.json": rig._json(db_tex),
        "walk_cycle_sheet.png": store._png(walk_sheet, {}),
        "walk_cycle.gif": walk_gif,
        "idle_cycle_sheet.png": store._png(idle_sheet, {}),
        "idle_cycle.gif": idle_gif,
        "character_anim_preview.html": anim_html.encode("utf-8"),
        f"_thumb128/{base_name}_128px.png": store._png(thumbs.thumb128, meta),
        f"_thumb64/{base_name}_64px.png": store._png(thumbs.thumb64, meta),
    }
    for pname, part in parts.items():
        payload[f"parts/{pname}.png"] = store._png(part.image, {})

    run_dir = store._inside(Path(output_root), store._token(spec.run_id))
    folder = store._inside(run_dir, rel)
    folder.mkdir(parents=True, exist_ok=True)
    for name_key, data in payload.items():
        store._atomic_write(store._inside(folder, name_key), data)

    files = {k: hashlib.sha256(v).hexdigest() for k, v in payload.items()}
    item = {
        "asset_id": spec.asset_id,
        "name": spec.name,
        "asset_type": "character",
        "tier": spec.tier,
        "status": "completed",
        "attempts": 1,
        "rig_view": spec.rig_view,
        "rig_mode": "2d_mesh_lbs",
        "plan_signature": signature,
        "selected_file": f"{rel}/{base_name}.png",
        "thumbnail_file": f"{rel}/_thumb64/{base_name}_64px.png",
        "export_dir": rel,
        "parts": layers_meta,
        "files": files,
    }
    run_dir.mkdir(parents=True, exist_ok=True)
    with FileLock(str(store._inside(run_dir, ".manifest.lock")), timeout=30):
        manifest = store._inside(run_dir, "manifest.json")
        data = store._read_run(manifest, spec.run_id, spec.style_profile)
        items = [e for e in data.get("items", []) if e.get("asset_id") != spec.asset_id]
        items.append(item)
        data["items"] = items
        store._atomic_write(manifest, rig._json(data))

    bundle = MeshRigBundle(
        parts=parts,
        axes=axes,
        skeleton=spine_skel,
        dragonbones_ske=db_ske,
        dragonbones_tex=db_tex,
        rig_preview=preview_img,
        mesh_weights_preview=weights_img,
        parts_sheet=parts_sheet,
        walk_sheet=walk_sheet,
        walk_gif=walk_gif,
        idle_sheet=idle_sheet,
        idle_gif=idle_gif,
        anim_html=anim_html,
        joint_caps=cap_metrics,
    )
    return item, bundle
