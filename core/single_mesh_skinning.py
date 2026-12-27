"""0-Cut Single-Mesh Full-Flexible 2D Character Rigging Engine.

Pure CPU module (Pillow + NumPy + SciPy only; zero torch/comfy/transformers imports).
Rigs a validated full-body character RGBA as ONE unbroken continuous triangle mesh:
  - Air-gap-proof silhouette-conforming triangulation with anti-aliased outer rim skirt
  - True silhouette-interior Harmonic bone weight diffusion (`scipy.sparse.linalg.spsolve`)
  - Exact volume-preserving 2D Dual-Quaternion Skinning (2D DQS)
  - Painter's-order depth-sorted triangles (`arm_l -> leg_l -> torso/head -> leg_r -> arm_r`)
    for crossing legs & arms in CPU rendering, Spine 4.2 JSON, and DragonBones 5.5 JSON
  - Grounded 8-frame breathing idle + 16-frame smooth Catmull-Rom walk GIF & interactive HTML
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import math
from pathlib import Path
from typing import Any

from filelock import FileLock
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
from scipy import sparse
from scipy.sparse.linalg import spsolve

from . import character_rig as rig
from . import manifest_store as store
from . import mesh_skinning as ms
from . import walk_cycle as wc


BONE_DEPTH: dict[str, float] = {
    "upper_arm_l": 1.0,
    "lower_arm_l": 1.1,
    "thigh_l": 2.0,
    "calf_l": 2.1,
    "foot_l": 2.2,
    "hip": 3.0,
    "torso": 3.1,
    "head": 3.5,
    "thigh_r": 4.0,
    "calf_r": 4.1,
    "foot_r": 4.2,
    "upper_arm_r": 5.0,
    "lower_arm_r": 5.1,
}


@dataclass(frozen=True)
class SingleMeshRigBundle:
    bone_names: tuple[str, ...]
    vertices_canvas: np.ndarray
    uvs: np.ndarray
    triangles: np.ndarray
    weights: np.ndarray
    axes: dict[str, tuple[tuple[float, float], tuple[float, float]]]
    skeleton: dict[str, Any]
    dragonbones_ske: dict[str, Any]
    dragonbones_tex: dict[str, Any]
    rig_preview: Image.Image
    mesh_weights_preview: Image.Image
    overview_sheet: Image.Image
    walk_sheet: Image.Image
    walk_gif: bytes
    idle_sheet: Image.Image
    idle_gif: bytes
    anim_html: str


_ALWAYS_CONNECTED_PAIRS: frozenset[frozenset[str]] = frozenset({
    frozenset(("head", "torso")),
    frozenset(("upper_arm_r", "lower_arm_r")),
    frozenset(("upper_arm_l", "lower_arm_l")),
    frozenset(("torso", "thigh_r")),
    frozenset(("torso", "thigh_l")),
    frozenset(("thigh_r", "calf_r")),
    frozenset(("thigh_l", "calf_l")),
    frozenset(("calf_r", "foot_r")),
    frozenset(("calf_l", "foot_l")),
})


def _anatomically_connected(
    name_a: str,
    name_b: str,
    y_mid: float,
    axes: dict[str, tuple[tuple[float, float], tuple[float, float]]],
) -> bool:
    """Return True iff two fine body-part regions share an anatomical joint near `y_mid`.

    Prevents non-anatomical contacts (such as a far forearm or inner elbow brushing the waist,
    belt, or hip pouch) from leaking harmonic bone weights or stretching triangles across gaps.
    """
    if name_a == name_b:
        return True
    pair = frozenset((name_a, name_b))
    if pair in _ALWAYS_CONNECTED_PAIRS:
        return True
    for s in ("_r", "_l"):
        if pair == frozenset(("torso", "upper_arm" + s)):
            ua = axes.get("upper_arm" + s)
            if ua is None:
                return True
            sh_y, el_y = ua[0][1], ua[1][1]
            # Shoulder/armpit harmonic transition only in upper half of upper arm, never waist/elbow.
            armpit_cut = sh_y + 0.48 * max(20.0, el_y - sh_y)
            return y_mid <= armpit_cut
    if pair == frozenset(("thigh_r", "thigh_l")):
        th_l = axes.get("thigh_l")
        th_r = axes.get("thigh_r")
        if th_l is None or th_r is None:
            return False
        hip_y = 0.5 * (th_l[0][1] + th_r[0][1])
        th_len = max(24.0, 0.5 * (abs(th_l[1][1] - th_l[0][1]) + abs(th_r[1][1] - th_r[0][1])))
        return y_mid <= hip_y + 0.22 * th_len
    return False


def build_single_mesh_geometry(
    alpha: np.ndarray,
    *,
    step: int | None = None,
    owners: np.ndarray | None = None,
    axes: dict[str, tuple[tuple[float, float], tuple[float, float]]] | None = None,
    owner_names: tuple[str, ...] | list[str] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build ONE unbroken silhouette-conforming triangle mesh with anti-aliased rim and zero air-gap bridges."""
    h, w = alpha.shape
    if step is None:
        step = 15 if max(w, h) >= 1200 else 13
    step = max(8, int(step))
    xs = np.linspace(0.0, float(w - 1), max(4, int(math.ceil(w / step)) + 1))
    ys = np.linspace(0.0, float(h - 1), max(4, int(math.ceil(h / step)) + 1))
    nx, ny = len(xs), len(ys)

    fg = alpha >= 10
    dist_bg = ndi.distance_transform_edt(~fg)

    owner_grid: np.ndarray | None = None
    if owners is not None and axes is not None and owner_names is not None:
        gx = np.clip(np.rint(xs).astype(int), 0, w - 1)
        gy = np.clip(np.rint(ys).astype(int), 0, h - 1)
        owner_grid = owners[np.ix_(gy, gx)].copy()
        miss = owner_grid < 0
        if np.any(miss):
            idx_nn = ndi.distance_transform_edt(owners < 0, return_distances=False, return_indices=True)
            yy, xx = np.meshgrid(gy, gx, indexing="ij")
            owner_grid[miss] = owners[idx_nn[0, yy[miss], xx[miss]], idx_nn[1, yy[miss], xx[miss]]]

    def _edge_stays_on_body(r0: int, c0: int, r1: int, c1: int) -> bool:
        x0, y0 = xs[c0], ys[r0]
        x1, y1 = xs[c1], ys[r1]
        lim = max(5.0, step * 0.88)
        for t in (0.2, 0.4, 0.5, 0.6, 0.8):
            px = int(np.clip(round(x0 + (x1 - x0) * t), 0, w - 1))
            py = int(np.clip(round(y0 + (y1 - y0) * t), 0, h - 1))
            if dist_bg[py, px] > lim:
                return False
        p0_in = fg[int(np.clip(round(y0), 0, h - 1)), int(np.clip(round(x0), 0, w - 1))]
        p1_in = fg[int(np.clip(round(y1), 0, h - 1)), int(np.clip(round(x1), 0, w - 1))]
        mx = int(np.clip(round(0.5 * (x0 + x1)), 0, w - 1))
        my = int(np.clip(round(0.5 * (y0 + y1)), 0, h - 1))
        if p0_in and p1_in:
            if dist_bg[my, mx] > 2.0:
                return False
        elif not p0_in and not p1_in:
            if dist_bg[my, mx] > max(3.5, step * 0.45):
                return False
        if owner_grid is not None and axes is not None and owner_names is not None:
            o0 = int(owner_grid[r0, c0])
            o1 = int(owner_grid[r1, c1])
            if 0 <= o0 < len(owner_names) and 0 <= o1 < len(owner_names):
                na, nb = owner_names[o0], owner_names[o1]
                if not _anatomically_connected(na, nb, 0.5 * (y0 + y1), axes):
                    # Keep solid foreground-only cloth edges under armpit/crotch so zero pixels
                    # are dropped, while the harmonic Laplacian firewall blocks all weight leakage.
                    pair = frozenset((na, nb))
                    solid_fg = p0_in and p1_in and dist_bg[my, mx] == 0.0
                    is_armpit_cloth = pair in (
                        frozenset(("torso", "upper_arm_r")),
                        frozenset(("torso", "upper_arm_l")),
                    )
                    is_crotch_cloth = pair == frozenset(("thigh_r", "thigh_l"))
                    if not (solid_fg and (is_armpit_cloth or is_crotch_cloth)):
                        return False
        return True

    vert_map: dict[tuple[int, int], int] = {}
    verts_xy: list[tuple[float, float]] = []
    tris: list[tuple[int, int, int]] = []

    def _vid(r: int, c: int) -> int:
        k = (r, c)
        idx = vert_map.get(k)
        if idx is None:
            idx = len(verts_xy)
            vert_map[k] = idx
            verts_xy.append((float(xs[c]), float(ys[r])))
        return idx

    def _tri_valid(a: tuple[int, int], b: tuple[int, int], c: tuple[int, int]) -> bool:
        pts_rc = (a, b, c)
        xa, ya = xs[a[1]], ys[a[0]]
        xb, yb = xs[b[1]], ys[b[0]]
        xc, yc = xs[c[1]], ys[c[0]]
        # Sample inside the actual triangle (vertices + edge midpoints + centroid) so empty-air
        # cells whose bounding box barely touches a corner cannot bridge across air gaps.
        samples = (
            (xa, ya), (xb, yb), (xc, yc),
            (0.5 * (xa + xb), 0.5 * (ya + yb)),
            (0.5 * (xb + xc), 0.5 * (yb + yc)),
            (0.5 * (xc + xa), 0.5 * (yc + ya)),
            ((xa + xb + xc) / 3.0, (ya + yb + yc) / 3.0),
        )
        has_fg = any(
            alpha[int(np.clip(round(sy), 0, h - 1)), int(np.clip(round(sx), 0, w - 1))] >= 4
            for sx, sy in samples
        )
        if not has_fg:
            return False
        return (
            _edge_stays_on_body(*pts_rc[0], *pts_rc[1])
            and _edge_stays_on_body(*pts_rc[1], *pts_rc[2])
            and _edge_stays_on_body(*pts_rc[2], *pts_rc[0])
        )

    for r in range(ny - 1):
        for c in range(nx - 1):
            p00, p10, p01, p11 = (r, c), (r, c + 1), (r + 1, c), (r + 1, c + 1)
            pairs = (
                ((p00, p10, p11), (p00, p11, p01))
                if (r + c) % 2 == 0
                else ((p00, p10, p01), (p10, p11, p01))
            )
            for ta, tb, tc in pairs:
                if _tri_valid(ta, tb, tc):
                    tris.append((_vid(*ta), _vid(*tb), _vid(*tc)))

    if not tris:
        raise ValueError("single_mesh: foreground alpha produced zero valid mesh triangles")

    v_arr = np.asarray(verts_xy, dtype=np.float64)
    uvs = np.column_stack((v_arr[:, 0] / max(1.0, w - 1.0), v_arr[:, 1] / max(1.0, h - 1.0)))
    return v_arr, uvs, np.asarray(tris, dtype=np.int32)


def _point_to_seg_dist(
    vx: np.ndarray,
    vy: np.ndarray,
    a: tuple[float, float],
    b: tuple[float, float],
) -> tuple[np.ndarray, np.ndarray]:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    l2 = max(1e-6, dx * dx + dy * dy)
    t = np.clip(((vx - ax) * dx + (vy - ay) * dy) / l2, 0.0, 1.0)
    px = ax + t * dx
    py = ay + t * dy
    return np.hypot(vx - px, vy - py), t


def solve_harmonic_bone_weights(
    verts: np.ndarray,
    tris: np.ndarray,
    axes: dict[str, tuple[tuple[float, float], tuple[float, float]]],
    bone_names: list[str],
    alpha: np.ndarray,
    points: dict[str, tuple[float, float, float]],
    *,
    walk: bool = True,
    stylized_chibi: bool = False,
) -> np.ndarray:
    """Solve silhouette-interior Harmonic bone weights via sparse graph Laplacian."""
    n_v = len(verts)
    n_b = len(bone_names)
    b_idx = {name: i for i, name in enumerate(bone_names)}
    vx, vy = verts[:, 0], verts[:, 1]
    h, w = alpha.shape

    owners12 = rig._connected_owners(
        alpha, axes, points, walk,
        protect_chest=walk,
        use_airgap=(not walk),
        stylized_chibi=stylized_chibi,
    )
    if walk:
        rig._split_feet(owners12, alpha, axes, points)
    names_owner = rig.PARTS_12 if walk else rig.PARTS

    vxi = np.clip(np.rint(vx).astype(int), 0, w - 1)
    vyi = np.clip(np.rint(vy).astype(int), 0, h - 1)
    fg_vert = alpha[vyi, vxi] >= 10
    v_owner = owners12[vyi, vxi]
    outside = v_owner < 0
    if np.any(outside):
        idx_nn = ndi.distance_transform_edt(owners12 < 0, return_distances=False, return_indices=True)
        v_owner[outside] = owners12[idx_nn[0, vyi[outside], vxi[outside]], idx_nn[1, vyi[outside], vxi[outside]]]

    edges_i, edges_j, edges_w = [], [], []
    for i0, i1, i2 in tris:
        for u, v in ((i0, i1), (i1, i2), (i2, i0)):
            ou, ov = int(v_owner[u]), int(v_owner[v])
            if (
                0 <= ou < len(names_owner)
                and 0 <= ov < len(names_owner)
                and not _anatomically_connected(names_owner[ou], names_owner[ov], 0.5 * (vy[u] + vy[v]), axes)
            ):
                continue
            d = max(1.0, float(math.hypot(vx[u] - vx[v], vy[u] - vy[v])))
            wt = 1.0 / d
            edges_i.extend((u, v))
            edges_j.extend((v, u))
            edges_w.extend((wt, wt))
    adj = sparse.coo_matrix((edges_w, (edges_i, edges_j)), shape=(n_v, n_v)).tocsr()
    deg = np.asarray(adj.sum(axis=1)).ravel()
    lap = sparse.diags(deg) - adj

    pinned_bone = np.full(n_v, -1, dtype=np.int32)

    def _pin_segment(bname: str, fine_name: str, t0: float, t1: float, max_r_frac: float = 1.0):
        if bname not in b_idx or bname not in axes or fine_name not in names_owner:
            return
        fi = names_owner.index(fine_name)
        a_pt, b_pt = axes[bname]
        blen = max(12.0, math.dist(a_pt, b_pt))
        dist, t = _point_to_seg_dist(vx, vy, a_pt, b_pt)
        mask = fg_vert & (v_owner == fi) & (t >= t0) & (t <= t1) & (dist <= max_r_frac * blen)
        pinned_bone[mask] = b_idx[bname]

    for s in ("_r", "_l"):
        _pin_segment("upper_arm" + s, "upper_arm" + s, 0.34, 0.74, 0.58)
        _pin_segment("lower_arm" + s, "lower_arm" + s, 0.24, 1.00, 0.68)
        if ("lower_arm" + s) in b_idx and ("lower_arm" + s) in names_owner:
            wr = axes["lower_arm" + s][1]
            el = axes["lower_arm" + s][0]
            fl = max(16.0, math.dist(el, wr))
            fi_lo = names_owner.index("lower_arm" + s)
            hand_d = np.hypot(vx - wr[0], vy - wr[1])
            pinned_bone[fg_vert & (v_owner == fi_lo) & (hand_d <= 0.68 * fl)] = b_idx["lower_arm" + s]

        _pin_segment("thigh" + s, "thigh" + s, 0.28, 0.74, 0.65)
        _pin_segment("calf" + s, "calf" + s, 0.24, 0.76, 0.65)
        if ("foot" + s) in b_idx and ("foot" + s) in axes and ("foot" + s) in names_owner:
            fi_ft = names_owner.index("foot" + s)
            ft_len = max(16.0, math.dist(*axes["foot" + s]))
            dist_ft, t_ft = _point_to_seg_dist(vx, vy, *axes["foot" + s])
            pinned_bone[fg_vert & (v_owner == fi_ft) & (t_ft >= 0.25) & (dist_ft <= 0.90 * ft_len)] = b_idx["foot" + s]

    fi_head = names_owner.index("head")
    neck_pt = axes["head"][0]
    nose_pt = axes["head"][1]
    head_h = max(24.0, abs(neck_pt[1] - nose_pt[1]))
    pinned_bone[fg_vert & (v_owner == fi_head) & (vy <= neck_pt[1] - 0.16 * head_h)] = b_idx["head"]

    fi_torso = names_owner.index("torso")
    hip_pt, neck_t = axes["torso"]
    sh_r = np.asarray(axes["upper_arm_r"][0], dtype=float)
    sh_l = np.asarray(axes["upper_arm_l"][0], dtype=float)
    sh_span = max(24.0, abs(sh_l[0] - sh_r[0]))
    _, t_t = _point_to_seg_dist(vx, vy, hip_pt, neck_t)
    far_from_sh_r = np.hypot(vx - sh_r[0], vy - sh_r[1]) > 0.34 * sh_span
    far_from_sh_l = np.hypot(vx - sh_l[0], vy - sh_l[1]) > 0.30 * sh_span
    pinned_bone[
        fg_vert & (v_owner == fi_torso) & (t_t >= 0.22) & (t_t <= 0.88) & far_from_sh_r & far_from_sh_l
    ] = b_idx["torso"]

    if "hip" in b_idx:
        # Pin the full belt & hip-pouch band of torso cleanly to hip so pouches never drift to arms.
        pinned_bone[fg_vert & (v_owner == fi_torso) & (t_t <= 0.18)] = b_idx["hip"]

    for bi, bname in enumerate(bone_names):
        if not np.any(pinned_bone == bi) and bname in axes:
            mx = 0.5 * (axes[bname][0][0] + axes[bname][1][0])
            my = 0.5 * (axes[bname][0][1] + axes[bname][1][1])
            nearest = int(np.argmin((vx - mx) ** 2 + (vy - my) ** 2))
            pinned_bone[nearest] = bi

    is_pinned = pinned_bone >= 0
    free = np.flatnonzero(~is_pinned)
    pinned = np.flatnonzero(is_pinned)

    weights = np.zeros((n_v, n_b), dtype=np.float64)
    weights[pinned, pinned_bone[pinned]] = 1.0

    if len(free) > 0:
        l_ff = lap[free][:, free].tocsc() + sparse.eye(len(free), format="csc") * 1e-6
        l_fp = lap[free][:, pinned].tocsc()
        rhs = -(l_fp @ weights[pinned])
        w_free = spsolve(l_ff, rhs)
        if w_free.ndim == 1:
            w_free = w_free[:, None]
        weights[free] = np.clip(w_free, 0.0, 1.0)

    weights = np.power(np.clip(weights, 0.0, 1.0), 1.35)
    if n_b > 4:
        top4 = np.argpartition(weights, -4, axis=1)[:, :-4]
        rows = np.arange(n_v)[:, None]
        weights[rows, top4] = 0.0
    weights = np.where(weights < 0.012, 0.0, weights)
    row_sum = weights.sum(axis=1, keepdims=True)
    bad = row_sum[:, 0] < 1e-8
    if np.any(bad):
        for vi in np.flatnonzero(bad):
            oi = int(v_owner[vi])
            oname = names_owner[oi] if 0 <= oi < len(names_owner) else "torso"
            fallback_b = oname if oname in b_idx else ("calf" + oname[-2:] if oname.startswith("foot_") and ("calf" + oname[-2:]) in b_idx else "torso")
            weights[vi, b_idx[fallback_b]] = 1.0
        row_sum = weights.sum(axis=1, keepdims=True)
    weights /= row_sum
    return weights


def deform_vertices_2d_dqs(
    verts_canvas: np.ndarray,
    weights: np.ndarray,
    bone_names: list[str],
    size: tuple[int, int],
    setup_world: dict[str, tuple[float, float, float]],
    pose_world: dict[str, tuple[float, float, float]],
) -> np.ndarray:
    """Exact volume-preserving 2D Dual-Quaternion Skinning (zero origin drift, zero candy-wrapper collapse)."""
    w, h = size
    n_b = len(bone_names)

    qr = np.zeros(n_b, dtype=np.complex128)
    qd = np.zeros(n_b, dtype=np.complex128)
    for bi, bname in enumerate(bone_names):
        bx0, by0, r0 = setup_world[bname]
        bx1, by1, r1 = pose_world[bname]
        dr = math.radians(wc._short(math.degrees(r1 - r0)))
        c, s = math.cos(dr), math.sin(dr)
        tx = bx1 - (bx0 * c - by0 * s)
        ty = by1 - (bx0 * s + by0 * c)
        rot_half = complex(math.cos(0.5 * dr), math.sin(0.5 * dr))
        qr[bi] = rot_half
        qd[bi] = 0.5 * complex(tx, ty) * rot_half.conjugate()

    dom = np.argmax(weights, axis=1)
    q_ref = qr[dom]
    dots = np.real(q_ref[:, None] * np.conj(qr[None, :]))
    signs = np.where(dots < 0.0, -1.0, 1.0)
    w_signed = weights * signs

    qr_sum = w_signed @ qr
    qd_sum = w_signed @ qd
    norm = np.maximum(1e-9, np.abs(qr_sum))
    qr_hat = qr_sum / norm
    qd_hat = qd_sum / norm

    rot_c = qr_hat * qr_hat
    trans_c = 2.0 * qd_hat * qr_hat

    v_w = (verts_canvas[:, 0] - w * 0.5) + 1j * (h - verts_canvas[:, 1])
    out_w = rot_c * v_w + trans_c
    return np.column_stack((np.real(out_w) + w * 0.5, h - np.imag(out_w)))


def sort_triangles_by_depth(
    tris: np.ndarray,
    weights: np.ndarray,
    bone_names: list[str],
) -> np.ndarray:
    """Sort single-mesh triangles in Painter's Order (`arm_l -> leg_l -> torso/head -> leg_r -> arm_r`)."""
    b_depths = np.array([BONE_DEPTH.get(b, 3.0) for b in bone_names], dtype=np.float64)
    v_depth = weights @ b_depths
    t_depth = (v_depth[tris[:, 0]] + v_depth[tris[:, 1]] + v_depth[tris[:, 2]]) / 3.0
    order = np.argsort(t_depth, kind="mergesort")
    return tris[order]


def single_mesh_walk_animation(
    skeleton: dict[str, Any],
    verts: np.ndarray,
    weights: np.ndarray,
    bone_names: list[str],
    size: tuple[int, int],
    *,
    stylized_chibi: bool = False,
) -> dict[str, Any]:
    """Author a bold-stride 8-keyframe walk cycle tailored for 0-cut single-mesh 2D DQS."""
    rest = wc._world(skeleton)
    w, h = size
    steps = wc.STEPS

    lean = ([-2.6, -4.0, -3.0, -1.6] if stylized_chibi else [-3.6, -5.4, -4.0, -2.2]) * 2
    head_counter = (
        [1.8, 3.0, 1.8, 0.8, 1.8, 3.0, 1.8, 0.8]
        if stylized_chibi
        else [2.6, 4.0, 2.6, 1.2, 2.4, 3.8, 2.4, 1.2]
    )
    bones: dict[str, Any] = {
        "torso": {"rotate": wc._keys(lean)},
        "head": {"rotate": wc._keys(head_counter)},
    }

    arm_scale = 0.86 if stylized_chibi else 1.00
    arm_r_arc = (-26.0, -22.0, -8.0, 5.0, 13.0, 10.0, -2.0, -15.0)
    arm_l_arc = (-24.0, -19.0, -6.0, 10.0, 22.0, 17.0, 4.0, -12.0)
    elbow_base = (8.0, 10.0, 15.0, 22.0, 28.0, 30.0, 18.0, 11.0)

    for side, delay, arc in (("_r", 0, arm_r_arc), ("_l", steps // 2, arm_l_arc)):
        parent, child = "upper_arm" + side, "lower_arm" + side
        base = math.degrees(rest[parent][2])
        rel = math.degrees(rest[child][2]) - base
        swing = [wc._short(arc[(i + delay) % steps] * arm_scale - 90.0 - base) for i in range(steps)]
        swing = [max(-58.0, min(58.0, v)) for v in swing]
        curl = [max(-42.0, min(42.0, wc._short(elbow_base[(i + delay) % steps] - rel) * 0.85)) for i in range(steps)]
        bones[parent] = {"rotate": wc._keys(swing)}
        bones[child] = {"rotate": wc._keys(curl)}

    has_feet = "foot_r" in rest and "foot_l" in rest
    sockets = {}
    for side in ("_r", "_l"):
        hip_p, knee_p = rest["thigh" + side][:2], rest["calf" + side][:2]
        if has_feet:
            ankle_p = rest["foot" + side][:2]
            sockets[side] = (math.dist(hip_p, knee_p), math.dist(knee_p, ankle_p))
        else:
            calf_len = max(20.0, float(next((b.get("length", 60.0) for b in skeleton["bones"] if b["name"] == "calf" + side), 60.0)))
            sockets[side] = (math.dist(hip_p, knee_p), calf_len)
    reach = min(a + b for a, b in sockets.values())

    stride_scale = 0.78 if stylized_chibi else 1.00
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
        offset = float(np.clip((rest[thigh][0] - rest["hip"][0]) * 0.50, -0.075 * reach, 0.075 * reach))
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
            if has_feet:
                calf_world = base + thigh_keys[-1] + bind + knee_keys[-1]
                change = wc._short(calf_world - math.degrees(rest[calf][2]))
                ankle_ang = wc._short(sole_pitch_base[phase] * 0.92 - change)
                ankle_keys.append(float(np.clip(ankle_ang, -34.0, 28.0)))
        bones[thigh] = {"rotate": wc._keys(thigh_keys)}
        bones[calf] = {"rotate": wc._keys(knee_keys)}
        if has_feet:
            bones[foot] = {"rotate": wc._keys(ankle_keys)}

    motion = {"bones": bones}
    animated = dict(skeleton, animations={"walk": motion})

    b_idx = {b: i for i, b in enumerate(bone_names)}
    if has_feet:
        leg_r_mask = (weights[:, b_idx["foot_r"]] + weights[:, b_idx["calf_r"]]) > 0.45
        leg_l_mask = (weights[:, b_idx["foot_l"]] + weights[:, b_idx["calf_l"]]) > 0.45
    else:
        leg_r_mask = weights[:, b_idx["calf_r"]] > 0.45
        leg_l_mask = weights[:, b_idx["calf_l"]] > 0.45
    if not leg_r_mask.any():
        leg_r_mask = np.ones(len(verts), dtype=bool)
    if not leg_l_mask.any():
        leg_l_mask = np.ones(len(verts), dtype=bool)

    neutral_floor = float(h - verts[:, 1].max())
    floor_r, floor_l = [], []
    for i in range(steps):
        pose = wc._world(animated, i, anim="walk")
        def_xy = deform_vertices_2d_dqs(verts, weights, bone_names, size, rest, pose)
        floor_r.append(float(h - def_xy[leg_r_mask, 1].max()))
        floor_l.append(float(h - def_xy[leg_l_mask, 1].max()))

    bounce_amp = 0.020 if stylized_chibi else 0.028
    bounce_curve = (0.0, -1.0, 0.35, 0.95)
    min_clearance = (0.0, 0.040, 0.080, 0.035) if not stylized_chibi else (0.0, 0.030, 0.060, 0.025)
    max_shift = 0.055 * reach
    contact_centre = (floor_r[0] + floor_l[0] + floor_r[4] + floor_l[4]) / 4.0

    ty_r, ty_l, hip_lift = [], [], []
    for i in range(steps):
        sub = i % 4
        if i < 4:
            f_st, f_sw = floor_r[i], floor_l[i]
        else:
            f_st, f_sw = floor_l[i], floor_r[i]
        desired = contact_centre - bounce_curve[sub] * bounce_amp * reach
        support = float(np.clip(desired, f_st - max_shift, f_st + max_shift))
        st_shift = support - f_st
        clr = f_sw - support
        sw_shift = (
            float(np.clip(min_clearance[sub] * reach - clr, 0.0, max_shift))
            if clr < min_clearance[sub] * reach
            else 0.0
        )
        if i < 4:
            ty_r.append(st_shift)
            ty_l.append(sw_shift)
        else:
            ty_l.append(st_shift)
            ty_r.append(sw_shift)
        hip_lift.append(neutral_floor - support)

    bones["thigh_r"]["translate"] = wc._keys(ty_r, "y")
    bones["thigh_l"]["translate"] = wc._keys(ty_l, "y")
    bones["hip"] = {"translate": wc._keys(hip_lift, "y")}
    return motion


def single_mesh_idle_animation(
    skeleton: dict[str, Any],
    verts: np.ndarray,
    weights: np.ndarray,
    bone_names: list[str],
    size: tuple[int, int],
) -> dict[str, Any]:
    """Author a grounded 8-frame breathing idle cycle for 0-cut single-mesh 2D DQS."""
    rest = wc._world(skeleton)
    w, h = size
    steps = wc.STEPS
    phases = [2.0 * math.pi * i / steps for i in range(steps)]
    breath = [0.5 * (1.0 - math.cos(p)) for p in phases]

    bones: dict[str, Any] = {
        "torso": {"rotate": wc._keys([1.6 * math.sin(p) for p in phases], frame_ms=wc.IDLE_FRAME_MS)},
        "head": {"rotate": wc._keys([-2.0 * math.sin(p - math.pi / 4.0) for p in phases], frame_ms=wc.IDLE_FRAME_MS)},
        "upper_arm_r": {"rotate": wc._keys([3.2 * math.sin(p - 0.35) for p in phases], frame_ms=wc.IDLE_FRAME_MS)},
        "lower_arm_r": {"rotate": wc._keys([-3.0 * math.sin(p - 0.90) for p in phases], frame_ms=wc.IDLE_FRAME_MS)},
        "upper_arm_l": {"rotate": wc._keys([-2.8 * math.sin(p - 0.35) for p in phases], frame_ms=wc.IDLE_FRAME_MS)},
        "lower_arm_l": {"rotate": wc._keys([2.6 * math.sin(p - 0.90) for p in phases], frame_ms=wc.IDLE_FRAME_MS)},
    }
    for side in ("_r", "_l"):
        bones["thigh" + side] = {"rotate": wc._keys([2.2 * b for b in breath], frame_ms=wc.IDLE_FRAME_MS)}
        bones["calf" + side] = {"rotate": wc._keys([-4.4 * b for b in breath], frame_ms=wc.IDLE_FRAME_MS)}
        if "foot" + side in rest:
            bones["foot" + side] = {"rotate": wc._keys([2.2 * b for b in breath], frame_ms=wc.IDLE_FRAME_MS)}

    motion = {"bones": bones}
    animated = dict(skeleton, animations={"idle": motion})
    neutral_floor = float(h - verts[:, 1].max())
    lift = []
    for i in range(steps):
        pose = wc._world(animated, i, anim="idle")
        def_xy = deform_vertices_2d_dqs(verts, weights, bone_names, size, rest, pose)
        lift.append(neutral_floor - float(h - def_xy[:, 1].max()))
    bones["hip"] = {"translate": wc._keys(lift, "y", frame_ms=wc.IDLE_FRAME_MS)}
    return motion


def build_spine_single_mesh_json(
    size: tuple[int, int],
    axes: dict[str, tuple[tuple[float, float], tuple[float, float]]],
    image: Image.Image,
    verts: np.ndarray,
    uvs: np.ndarray,
    tris: np.ndarray,
    weights: np.ndarray,
    bone_names: list[str],
    image_rel_path: str = "character_rgba",
) -> dict[str, Any]:
    """Export official Spine 4.2 JSON with ONE unbroken depth-sorted weighted `type: "mesh"` attachment."""
    w, h = size
    stub = {"body": rig.RigPart("body", "torso", image, 0, 0, axes["torso"][0])}
    skel = rig.spine_json(size, axes, stub)
    all_bones = [b["name"] for b in skel["bones"]]
    bone_index = {name: i for i, name in enumerate(all_bones)}
    setup_world = wc._world(skel)

    wx = verts[:, 0] - w / 2.0
    wy = h - verts[:, 1]
    weighted_verts: list[float | int] = []
    for vi in range(len(verts)):
        row = weights[vi]
        active = [(bone_names[bi], float(row[bi])) for bi in range(len(bone_names)) if row[bi] > 0.0]
        weighted_verts.append(len(active))
        for bname, wt in active:
            bx, by, brot = setup_world[bname]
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

    uvs_flat = [round(float(val), 5) for pair in uvs for val in pair]
    tris_flat = [int(idx) for tri in tris for idx in tri]
    skel["slots"] = [{"name": "body", "bone": "torso", "attachment": "body"}]
    skel["skins"] = [{
        "name": "default",
        "attachments": {
            "body": {
                "body": {
                    "type": "mesh",
                    "path": image_rel_path,
                    "width": w,
                    "height": h,
                    "uvs": uvs_flat,
                    "triangles": tris_flat,
                    "vertices": weighted_verts,
                    "hull": 0,
                }
            }
        },
    }]
    return skel


def build_dragonbones_single_mesh_json(
    name: str,
    size: tuple[int, int],
    spine_skel: dict[str, Any],
    verts: np.ndarray,
    uvs: np.ndarray,
    tris: np.ndarray,
    weights: np.ndarray,
    bone_names: list[str],
    image_rel_path: str = "character_rgba",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Export DragonBones 5.5 weighted-mesh skeleton JSON (`*_ske.json`) for 0-cut single-mesh."""
    w, h = size
    setup_world = wc._world(spine_skel)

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
    local_vx = verts[:, 0] - w * 0.5
    local_vy = verts[:, 1] - h * 0.5
    verts_flat = [round(float(val), 3) for pair in zip(local_vx, local_vy) for val in pair]
    uvs_flat = [round(float(val), 5) for pair in uvs for val in pair]
    tris_flat = [int(idx) for tri in tris for idx in tri]

    weights_flat: list[int | float] = []
    for vi in range(len(verts)):
        row = weights[vi]
        active = [(db_bone_idx[bone_names[bi]], float(row[bi])) for bi in range(len(bone_names)) if row[bi] > 0.0]
        weights_flat.append(len(active))
        for b_i, wt in active:
            weights_flat.extend([b_i, round(wt, 5)])

    bone_pose: list[int | float] = []
    for bname in bone_names:
        bx, by, brot = setup_world[bname]
        ang = -brot
        ca, sa = math.cos(ang), math.sin(ang)
        bone_pose.extend([
            db_bone_idx[bname],
            round(ca, 5), round(sa, 5),
            round(-sa, 5), round(ca, 5),
            round(float(bx), 3), round(float(-by), 3),
        ])

    # Convert Spine animations to DragonBones keyframes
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
            if "rotateFrame" in entry_tl or "translateFrame" in entry_tl:
                bone_timelines.append(entry_tl)
        db_anims.append({"name": anim_name, "duration": max(1, max_dur), "playTimes": 0, "bone": bone_timelines})

    ske = {
        "frameRate": 24,
        "name": name,
        "version": "5.5",
        "compatibleVersion": "5.5",
        "armature": [{
            "type": "Armature",
            "frameRate": 24,
            "name": "Armature",
            "aabb": {"x": round(-w * 0.5, 1), "y": round(-h, 1), "width": w, "height": h},
            "bone": db_bones,
            "slot": [{"name": "body", "parent": "torso"}],
            "skin": [{
                "name": "default",
                "slot": [{
                    "name": "body",
                    "display": [{
                        "name": image_rel_path,
                        "type": "mesh",
                        "width": w,
                        "height": h,
                        "vertices": verts_flat,
                        "uvs": uvs_flat,
                        "triangles": tris_flat,
                        "weights": weights_flat,
                        "slotPose": [1, 0, 0, 1, 0.0, round(-h * 0.5, 3)],
                        "bonePose": bone_pose,
                    }],
                }],
            }],
            "animation": db_anims,
        }],
    }
    tex = {
        "name": name,
        "width": w,
        "height": h,
        "SubTexture": [{
            "name": image_rel_path,
            "path": f"{image_rel_path}.png",
            "x": 0,
            "y": 0,
            "width": w,
            "height": h,
        }],
    }
    return ske, tex


def render_single_mesh_frames(
    skeleton: dict[str, Any],
    image: Image.Image,
    verts: np.ndarray,
    tris: np.ndarray,
    weights: np.ndarray,
    bone_names: list[str],
    *,
    anim: str = "walk",
    num_frames: int = wc.STEPS,
) -> list[Image.Image]:
    """Render `num_frames` cyclic frames using exact 2D DQS + depth-sorted triangles."""
    w, h = image.size
    pad = max(w, h) // 4
    setup = wc._world(skeleton)
    src_arr = np.asarray(image.convert("RGBA"))
    count = max(1, int(num_frames))

    raw_frames: list[Image.Image] = []
    for i in range(count):
        if count == wc.STEPS:
            pose = wc._world(skeleton, i, anim=anim)
        else:
            pose = ms._world_at_phase(skeleton, i / float(count), anim=anim)
        dst_xy = deform_vertices_2d_dqs(verts, weights, bone_names, (w, h), setup, pose)
        buf = np.zeros((h + 2 * pad, w + 2 * pad, 4), dtype=np.float32)
        ms._rasterize_mesh_onto(buf, src_arr, verts, dst_xy, tris, pad, pad)
        raw_frames.append(ms._pm_to_pil(buf))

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


def render_single_mesh_weights_preview(
    image: Image.Image,
    verts: np.ndarray,
    tris: np.ndarray,
    weights: np.ndarray,
    bone_names: list[str],
    axes: dict[str, tuple[tuple[float, float], tuple[float, float]]],
) -> Image.Image:
    """Render an engineer-grade 0-cut harmonic bone-weight heatmap + wireframe visualization."""
    w, h = image.size
    base = Image.new("RGBA", (w, h), "#101b27")
    arr = np.asarray(image.convert("RGBA")).astype(np.float32)
    arr[..., :3] *= 0.50
    base.alpha_composite(Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA"))

    p_colors = np.array([ms.BONE_COLORS.get(b, (148, 163, 184)) for b in bone_names], dtype=np.float32)
    v_rgb = weights @ p_colors
    overlay = np.zeros((h, w, 4), dtype=np.float32)
    for i0, i1, i2 in tris:
        p0, p1, p2 = verts[i0], verts[i1], verts[i2]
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
            overlay[by + min_y, bx + min_x, 3] = 115.0

    char_a = np.asarray(image.getchannel("A")).astype(np.float32) / 255.0
    overlay[..., 3] *= char_a
    base.alpha_composite(Image.fromarray(np.clip(overlay, 0, 255).astype(np.uint8), "RGBA"))

    wire = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    wd = ImageDraw.Draw(wire)
    seen: set[tuple[int, int]] = set()
    for i0, i1, i2 in tris:
        for a, b in ((i0, i1), (i1, i2), (i2, i0)):
            k = (a, b) if a < b else (b, a)
            if k in seen:
                continue
            seen.add(k)
            wd.line(
                (float(verts[a][0]), float(verts[a][1]), float(verts[b][0]), float(verts[b][1])),
                fill=(220, 242, 255, 110),
                width=1,
            )
    w_arr = np.asarray(wire).copy()
    w_arr[..., 3] = np.where(ndi.binary_dilation(char_a >= 0.06, iterations=3), w_arr[..., 3], 0)
    base.alpha_composite(Image.fromarray(w_arr, "RGBA"))

    draw = ImageDraw.Draw(base)
    for bname, (a, b) in axes.items():
        col = ms.BONE_COLORS.get(bname, (248, 250, 252))
        draw.line((a[0], a[1], b[0], b[1]), fill="#09111a", width=7)
        draw.line((a[0], a[1], b[0], b[1]), fill=col, width=3)
    for bname, (a, b) in axes.items():
        for pt in (a, b):
            draw.ellipse((pt[0] - 6, pt[1] - 6, pt[0] + 6, pt[1] + 6), fill="#f8fafc", outline="#0b1320", width=2)
    draw.rounded_rectangle((18, 16, 720, 56), radius=8, fill=(9, 17, 29, 220), outline=(56, 189, 248, 170), width=1)
    draw.text(
        (30, 25),
        f"0-CUT SINGLE MESH · HARMONIC WEIGHTS + 2D DQS · {len(verts)}V / {len(tris)}T",
        "#7dd3fc",
        rig._font(15),
    )
    return base


def _build_overview_sheet(
    image: Image.Image,
    heatmap: Image.Image,
    walk_sheet: Image.Image,
    idle_sheet: Image.Image,
    *,
    num_verts: int,
    num_tris: int,
) -> Image.Image:
    """Build a crisp showcase board combining 0-cut sprite, harmonic mesh heatmap, walk & idle strips."""
    w_total = 1060
    ws_h = round(walk_sheet.height * (w_total - 24) / walk_sheet.width)
    is_h = round(idle_sheet.height * (w_total - 24) / idle_sheet.width)
    top_h = 460
    sheet = Image.new("RGBA", (w_total, top_h + ws_h + is_h + 44), wc.INK)
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (20, 16),
        f"0-CUT SINGLE-MESH RIG  /  HARMONIC WEIGHTS + 2D DQS  ·  {num_verts}V / {num_tris}T",
        wc.MINT,
        rig._font(21),
    )
    for idx, (card_img, label) in enumerate(((image, "01 UNBROKEN SPRITE (0 CUTS)"), (heatmap, "02 HARMONIC BONE WEIGHTS"))):
        cx = 16 + idx * 520
        draw.rounded_rectangle((cx, 56, cx + 504, top_h - 8), 12, fill="#152635")
        thumb = card_img.copy()
        thumb.thumbnail((472, 344), Image.Resampling.LANCZOS)
        sheet.alpha_composite(thumb, (cx + (504 - thumb.width) // 2, 66 + (348 - thumb.height) // 2))
        draw.text((cx + 16, top_h - 38), label, "#7dd3fc", rig._font(15))

    sheet.alpha_composite(walk_sheet.resize((w_total - 24, ws_h), Image.Resampling.LANCZOS), (12, top_h + 6))
    sheet.alpha_composite(idle_sheet.resize((w_total - 24, is_h), Image.Resampling.LANCZOS), (12, top_h + ws_h + 20))
    return sheet


def export_single_mesh_rig_bundle(
    output_root,
    spec: rig.CharacterSpec,
    image: Image.Image,
    keypoints,
    *,
    detector: str = "rtmpose_onnx",
    stylized_chibi: bool = False,
    hand_review: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], SingleMeshRigBundle]:
    """Export a complete 0-cut single-mesh full-flexible character rig bundle.

    Writes the unbroken RGBA PNG, 1-layer PSD, depth-sorted Spine 4.2 & DragonBones 5.5
    single-mesh JSONs, harmonic weight heatmap, 16-frame smooth walk GIF, 8-frame idle GIF,
    pose sheets, and standalone interactive HTML player.
    """
    rgba = image.convert("RGBA")
    walk = spec.rig_view == rig.THREE_QUARTER
    gate = rig.validate_rig_view(rgba, keypoints, spec.rig_view, stylized_chibi=stylized_chibi)
    if not gate["passed"]:
        raise ValueError("rig gate: " + ", ".join(gate["issues"]))
    if hand_review is not None:
        gate["hand_review"] = hand_review

    points = gate["keypoints"]
    axes = rig._segments(points)
    alpha = np.asarray(rgba)[..., 3]
    owners12 = rig._connected_owners(
        alpha, axes, points, walk,
        protect_chest=walk,
        use_airgap=(not walk),
        stylized_chibi=stylized_chibi,
    )
    if walk:
        rig._split_feet(owners12, alpha, axes, points)
    names_owner = rig.PARTS_12 if walk else rig.PARTS

    verts, uvs, tris_raw = build_single_mesh_geometry(
        alpha, owners=owners12, axes=axes, owner_names=names_owner,
    )
    base_stub = {"body": rig.RigPart("body", "torso", rgba, 0, 0, axes["torso"][0])}
    skel_proto = rig.spine_json(rgba.size, axes, base_stub)
    bone_names = [b["name"] for b in skel_proto["bones"] if b["name"] != "root"]

    weights = solve_harmonic_bone_weights(
        verts, tris_raw, axes, bone_names, alpha, points, walk=walk, stylized_chibi=stylized_chibi,
    )
    tris = sort_triangles_by_depth(tris_raw, weights, bone_names)

    base_name = "three_quarter_right" if walk else "apose"
    spine_skel = build_spine_single_mesh_json(
        rgba.size, axes, rgba, verts, uvs, tris, weights, bone_names, image_rel_path=base_name,
    )
    spine_skel["animations"] = {
        "walk": single_mesh_walk_animation(spine_skel, verts, weights, bone_names, rgba.size, stylized_chibi=stylized_chibi),
        "idle": single_mesh_idle_animation(spine_skel, verts, weights, bone_names, rgba.size),
    }
    db_ske, db_tex = build_dragonbones_single_mesh_json(
        spec.asset_id, rgba.size, spine_skel, verts, uvs, tris, weights, bone_names, image_rel_path=base_name,
    )

    walk_rgba_16 = render_single_mesh_frames(spine_skel, rgba, verts, tris, weights, bone_names, anim="walk", num_frames=16)
    walk_rgba_8 = walk_rgba_16[::2]
    idle_rgba = render_single_mesh_frames(spine_skel, rgba, verts, tris, weights, bone_names, anim="idle", num_frames=wc.STEPS)

    walk_sheet, walk_gif = ms._render_strip_and_gif(
        walk_rgba_8,
        title="0-CUT SINGLE MESH WALK  /  8 KEY POSES (16F SMOOTH)  ·  HARMONIC + 2D DQS",
        labels=wc.PHASES,
        frame_ms=wc.FRAME_MS,
        gif_rgba_frames=walk_rgba_16,
        gif_frame_ms=wc.FRAME_MS // 2,
    )
    idle_sheet, idle_gif = ms._render_strip_and_gif(
        idle_rgba,
        title="0-CUT SINGLE MESH IDLE  /  8 POSES  ·  BREATHING STANCE",
        labels=wc.IDLE_PHASES,
        frame_ms=wc.IDLE_FRAME_MS,
    )
    anim_html = wc.build_interactive_anim_html(spec.name, idle_rgba, walk_rgba_16)
    preview_img = rig.rig_preview(rgba, points)
    weights_img = render_single_mesh_weights_preview(rgba, verts, tris, weights, bone_names, axes)
    overview_sheet = _build_overview_sheet(
        rgba, weights_img, walk_sheet, idle_sheet, num_verts=len(verts), num_tris=len(tris),
    )

    psd = rig.layered_psd(rgba.size, {"body": rig.RigPart("body", "torso", rgba, 0, 0, axes["torso"][0])})
    mesh_meta = [{
        "name": "body",
        "bone": "torso",
        "bones": list(bone_names),
        "path": f"{base_name}.png",
        "x": 0,
        "y": 0,
        "width": rgba.width,
        "height": rgba.height,
        "pivot": [round(float(axes["torso"][0][0]), 3), round(float(axes["torso"][0][1]), 3)],
        "vertex_count": int(len(verts)),
        "triangle_count": int(len(tris)),
        "mesh_skinned": True,
        "zero_cut": True,
        "skinning_solver": "harmonic_2d_dqs",
    }]
    layout = {
        "origin": "top-left",
        "size": list(rgba.size),
        "rig_mode": "single_mesh_dqs",
        "layers": mesh_meta,
    }

    contract = asdict(spec)
    contract["rig_mode"] = "single_mesh_dqs"
    signature = rig.digest({
        "version": 4,
        "spec": contract,
        "gate": gate,
        "detector": detector,
        "layers": mesh_meta,
        "pixels": hashlib.sha256(rgba.tobytes()).hexdigest(),
        "spine": spine_skel,
    })[:16]

    rel = f"characters/{spec.tier}/{spec.asset_id}/{signature}"
    meta = {
        "run_id": spec.run_id,
        "asset_id": spec.asset_id,
        "plan_signature": signature,
        "source": "character_single_mesh_rig",
        "provenance": {
            "seed": spec.seed,
            "final_prompt": spec.apose_prompt,
            "detector": detector,
            "rig_mode": "single_mesh_dqs",
        },
    }
    png = store._png(rgba, meta)
    thumbs = store.previews(rgba)

    payload: dict[str, bytes] = {
        f"{base_name}.png": png,
        "rig_preview.png": store._png(preview_img, {}),
        "mesh_weights_preview.png": store._png(weights_img, {}),
        "parts_sheet.png": store._png(overview_sheet, {}),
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
        "rig_mode": "single_mesh_dqs",
        "plan_signature": signature,
        "selected_file": f"{rel}/{base_name}.png",
        "thumbnail_file": f"{rel}/_thumb64/{base_name}_64px.png",
        "export_dir": rel,
        "parts": mesh_meta,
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

    bundle = SingleMeshRigBundle(
        bone_names=tuple(bone_names),
        vertices_canvas=verts,
        uvs=uvs,
        triangles=tris,
        weights=weights,
        axes=axes,
        skeleton=spine_skel,
        dragonbones_ske=db_ske,
        dragonbones_tex=db_tex,
        rig_preview=preview_img,
        mesh_weights_preview=weights_img,
        overview_sheet=overview_sheet,
        walk_sheet=walk_sheet,
        walk_gif=walk_gif,
        idle_sheet=idle_sheet,
        idle_gif=idle_gif,
        anim_html=anim_html,
    )
    return item, bundle
