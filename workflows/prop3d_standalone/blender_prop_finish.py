"""Headless Blender 4.2.9 LTS Stylized PBR Material Upgrader, Texture Baker & Studio Renderer.

Invoked via:
  blender --background --factory-startup --python blender_prop_finish.py -- \
    --input prop_raw.glb --out-glb prop_final.glb --out-hero hero.png --out-sheet sheet.png --name "Iron Lantern" --ref-image 2d.png
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile

import bmesh
import bpy
from mathutils import Vector


def _parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out-glb", required=True)
    ap.add_argument("--out-hero", required=True)
    ap.add_argument("--out-sheet", required=True)
    ap.add_argument("--name", default="GameProp")
    ap.add_argument("--ref-image", default="")
    ap.add_argument("--preserve-textures", action="store_true", help="Keep imported/baked PBR textures instead of procedural overwrite")
    ap.add_argument("--max-tris", type=int, default=0, help="Optional target triangle budget for primary LOD0 via UV-preserving Decimate (0 = off)")
    ap.add_argument("--lods", default="16000,6000,2500,1000", help="Comma-separated LOD triangle budgets to export when --preserve-textures is set (empty = off)")
    ap.add_argument("--rotate-z", type=float, default=0.0, help="Optional Z-axis rotation in degrees to align front view")
    ap.add_argument("--subtitle", default="Qwen4-35B-A3B x Sculta v0.5.1 x Blender 4.2 Cycles")
    return ap.parse_args(argv)


def _clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _get_world_bounds(objs: list[bpy.types.Object]) -> tuple[Vector, Vector]:
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    for obj in objs:
        if obj.type != "MESH":
            continue
        for corner in obj.bound_box:
            wc = obj.matrix_world @ Vector(corner)
            lo.x = min(lo.x, wc.x)
            lo.y = min(lo.y, wc.y)
            lo.z = min(lo.z, wc.z)
            hi.x = max(hi.x, wc.x)
            hi.y = max(hi.y, wc.y)
            hi.z = max(hi.z, wc.z)
    return lo, hi


def _normalize_prop(mesh_objs: list[bpy.types.Object], target_size: float = 1.0) -> tuple[Vector, Vector]:
    bpy.context.view_layer.update()
    lo, hi = _get_world_bounds(mesh_objs)
    size = hi - lo
    max_dim = max(size.x, size.y, size.z, 1e-4)
    scale = target_size / max_dim
    cx = 0.5 * (lo.x + hi.x)
    cy = 0.5 * (lo.y + hi.y)
    min_z = lo.z

    root = bpy.data.objects.new("PropRoot", None)
    bpy.context.collection.objects.link(root)

    top_objs = [o for o in bpy.context.scene.objects if o is not root and o.parent is None]
    for o in top_objs:
        o.parent = root
        o.matrix_parent_inverse = root.matrix_world.inverted()

    root.scale = (scale, scale, scale)
    root.location = (-cx * scale, -cy * scale, -min_z * scale)
    bpy.context.view_layer.update()

    # Ensure clean UVs on every mesh for game engine compatibility
    bpy.ops.object.select_all(action="DESELECT")
    for obj in mesh_objs:
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        if not obj.data.uv_layers:
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_all(action="SELECT")
            bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.02)
            bpy.ops.object.mode_set(mode="OBJECT")
        obj.select_set(False)

    return _get_world_bounds(mesh_objs)


def _upgrade_stylized_pbr_material(mat: bpy.types.Material) -> None:
    if mat is None:
        return
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return

    lname = mat.name.lower()
    base_col = tuple(bsdf.inputs["Base Color"].default_value)
    metallic = float(bsdf.inputs["Metallic"].default_value)
    roughness = float(bsdf.inputs["Roughness"].default_value)
    alpha = float(bsdf.inputs["Alpha"].default_value)
    emissive = tuple(bsdf.inputs["Emission Color"].default_value) if "Emission Color" in bsdf.inputs else (0, 0, 0, 1)
    em_strength = float(bsdf.inputs["Emission Strength"].default_value) if "Emission Strength" in bsdf.inputs else 0.0
    trans = float(bsdf.inputs["Transmission Weight"].default_value) if "Transmission Weight" in bsdf.inputs else 0.0

    is_glass = any(k in lname for k in ("glass", "crystal", "lens", "jar", "bottle")) or alpha < 0.85 or trans > 0.25
    is_flame = any(k in lname for k in ("flame", "fire", "glow", "emissive", "rune", "lava", "energy")) or (
        em_strength > 0.1 and max(emissive[:3]) > 0.15
    )
    is_leather_wood = any(k in lname for k in ("leather", "grip", "strap", "wood", "oak", "bark", "cloth", "wrap", "rope"))
    is_metal = (not is_glass and not is_flame and not is_leather_wood) and (
        any(k in lname for k in ("iron", "steel", "gold", "brass", "bronze", "copper", "silver", "metal", "armor", "rivet", "blade", "guard", "cap", "base", "ring"))
        or metallic > 0.45
    )

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-950, 0)

    if is_flame:
        # Warm glowing stylized flame / rune with rich bright core -> deep orange edge
        grad = nt.nodes.new("ShaderNodeTexGradient")
        grad.location = (-700, 180)
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.location = (-820, 180)
        mapping.inputs["Rotation"].default_value = (0.0, math.radians(90.0), 0.0)
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.location = (-460, 180)
        c0 = ramp.color_ramp.elements[0]
        c0.position = 0.0
        c0.color = (1.0, 0.78, 0.14, 1.0)
        c1 = ramp.color_ramp.elements[1]
        c1.position = 0.78
        c1.color = (1.0, 0.22, 0.01, 1.0)
        nt.links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])
        nt.links.new(mapping.outputs["Vector"], grad.inputs["Vector"])
        nt.links.new(grad.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
        if "Emission Color" in bsdf.inputs:
            nt.links.new(ramp.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = 3.2
        bsdf.inputs["Roughness"].default_value = 0.30
        return

    if is_glass:
        bsdf.inputs["Base Color"].default_value = (0.94, 0.96, 1.0, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.0
        bsdf.inputs["Roughness"].default_value = 0.06
        if "IOR" in bsdf.inputs:
            bsdf.inputs["IOR"].default_value = 1.46
        if "Transmission Weight" in bsdf.inputs:
            bsdf.inputs["Transmission Weight"].default_value = 0.92
        bsdf.inputs["Alpha"].default_value = 0.34
        return

    # Stylized Western-cartoon cavity AO + hand-painted surface variation
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 8
    ao.inputs["Distance"].default_value = 0.14
    ao.inputs["Color"].default_value = base_col
    ao.location = (-680, 220)

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-720, -100)
    noise.inputs["Scale"].default_value = 14.0 if is_metal else 24.0
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.58
    nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

    # Color variation: slight warm/cool brushstroke shift + dark AO crevices
    col_dark = (base_col[0] * 0.42, base_col[1] * 0.44, base_col[2] * 0.50, 1.0)
    mix_ao = nt.nodes.new("ShaderNodeMix")
    mix_ao.data_type = "RGBA"
    mix_ao.location = (-400, 220)
    mix_ao.inputs["A"].default_value = col_dark
    mix_ao.inputs["B"].default_value = base_col
    nt.links.new(ao.outputs["AO"], mix_ao.inputs["Factor"])

    # Subtle stylized mottled brushstroke tint
    col_hi = (min(1.0, base_col[0] * 1.22 + 0.04), min(1.0, base_col[1] * 1.22 + 0.04), min(1.0, base_col[2] * 1.24 + 0.05), 1.0)
    mix_paint = nt.nodes.new("ShaderNodeMix")
    mix_paint.data_type = "RGBA"
    mix_paint.location = (-210, 200)
    nt.links.new(mix_ao.outputs["Result"], mix_paint.inputs["A"])
    mix_paint.inputs["B"].default_value = col_hi
    ramp_n = nt.nodes.new("ShaderNodeValToRGB")
    ramp_n.location = (-460, -20)
    ramp_n.color_ramp.elements[0].position = 0.35
    ramp_n.color_ramp.elements[1].position = 0.72
    nt.links.new(noise.outputs["Fac"], ramp_n.inputs["Fac"])

    # Scale noise factor gently (~0.28 strength) so colors stay faithful to 2D concept
    math_mul = nt.nodes.new("ShaderNodeMath")
    math_mul.operation = "MULTIPLY"
    math_mul.location = (-290, 20)
    math_mul.inputs[1].default_value = 0.30 if is_metal else 0.22
    nt.links.new(ramp_n.outputs["Color"], math_mul.inputs[0])
    nt.links.new(math_mul.outputs["Value"], mix_paint.inputs["Factor"])
    nt.links.new(mix_paint.outputs["Result"], bsdf.inputs["Base Color"])

    # Roughness modulation
    r_map = nt.nodes.new("ShaderNodeMapRange")
    r_map.location = (-280, -180)
    base_r = max(0.16, min(0.85, roughness if roughness > 0.05 else (0.34 if is_metal else 0.65)))
    r_map.inputs["To Min"].default_value = max(0.12, base_r - 0.14)
    r_map.inputs["To Max"].default_value = min(0.92, base_r + 0.14)
    nt.links.new(noise.outputs["Fac"], r_map.inputs["Value"])
    nt.links.new(r_map.outputs["Result"], bsdf.inputs["Roughness"])

    # Stylized hammered metal / leather / wood procedural bump
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (-200, -340)
    bump.inputs["Strength"].default_value = 0.18 if is_metal else 0.24
    bump.inputs["Distance"].default_value = 0.008
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    if is_metal:
        bsdf.inputs["Metallic"].default_value = max(0.75, metallic)
    elif is_leather_wood:
        bsdf.inputs["Metallic"].default_value = 0.0


def _setup_studio_scene(lo: Vector, hi: Vector) -> tuple[bpy.types.Object, Vector, float]:
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 48
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 8
    scene.cycles.transparent_max_bounces = 8
    scene.cycles.transmission_bounces = 8
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"

    # Subtle neutral dark-slate studio world
    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.045, 0.060, 0.088, 1.0)
        bg.inputs["Strength"].default_value = 0.85

    center = 0.5 * (lo + hi)
    radius = max((hi - lo).length * 0.5, 0.35)

    # Studio matte ground pedestal disc for soft grounded shadow
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=radius * 2.4, depth=0.02, location=(center.x, center.y, -0.01))
    floor = bpy.context.active_object
    floor.name = "StudioFloor"
    fmat = bpy.data.materials.new("StudioFloorMat")
    fmat.use_nodes = True
    fbsdf = fmat.node_tree.nodes.get("Principled BSDF")
    fbsdf.inputs["Base Color"].default_value = (0.075, 0.095, 0.130, 1.0)
    fbsdf.inputs["Roughness"].default_value = 0.72
    floor.data.materials.append(fmat)

    # 3-Point Studio Lighting (Warm Key + Cool Fill + Crisp Rim)
    def _add_area(name: str, loc: tuple[float, float, float], energy: float, size: float, color: tuple[float, float, float]) -> None:
        ld = bpy.data.lights.new(name=name, type="AREA")
        ld.energy = energy
        ld.size = size
        ld.color = color
        lo_obj = bpy.data.objects.new(name=name, object_data=ld)
        bpy.context.collection.objects.link(lo_obj)
        lo_obj.location = loc
        direction = center - Vector(loc)
        lo_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    _add_area("KeyLight", (2.2, -2.4, 2.5), energy=260.0, size=1.8, color=(1.0, 0.96, 0.90))
    _add_area("FillLight", (-2.6, -1.6, 1.4), energy=115.0, size=2.4, color=(0.76, 0.88, 1.0))
    _add_area("RimLight", (-0.8, 2.6, 2.2), energy=220.0, size=1.4, color=(0.82, 0.92, 1.0))

    # Add subtle warm inner firelight if any emissive/flame object exists
    for obj in bpy.context.scene.objects:
        if obj.type == "MESH" and any(k in obj.name.lower() for k in ("flame", "fire", "glow", "lava")):
            blo, bhi = _get_world_bounds([obj])
            fpos = 0.5 * (blo + bhi)
            pl = bpy.data.lights.new(name="InnerFireGlow", type="POINT")
            pl.energy = 16.0
            pl.color = (1.0, 0.48, 0.08)
            pl.shadow_soft_size = 0.08
            po = bpy.data.objects.new(name="InnerFireGlow", object_data=pl)
            bpy.context.collection.objects.link(po)
            po.location = fpos
            break

    cam_data = bpy.data.cameras.new("StudioCam")
    cam_data.lens = 52.0
    cam = bpy.data.objects.new("StudioCam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam
    return cam, center, radius


def _aim_camera(cam: bpy.types.Object, target: Vector, radius: float, azim_deg: float, elev_deg: float) -> None:
    dist = radius * 3.15
    az = math.radians(azim_deg)
    el = math.radians(elev_deg)
    cam.location = (
        target.x + dist * math.cos(el) * math.sin(az),
        target.y - dist * math.cos(el) * math.cos(az),
        target.z + dist * math.sin(el),
    )
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()


def _compose_sheet(panel_paths: list[tuple[str, Path]], out_sheet: Path, title: str, subtitle: str) -> None:
    # Pure Blender/Python-free-of-PIL fallback using Blender's Image API or PIL if available
    try:
        from PIL import Image, ImageDraw
        imgs = [(lbl, Image.open(p).convert("RGBA")) for lbl, p in panel_paths]
        pw, ph = imgs[0][1].size
        pad = 16
        head_h = 54
        foot_h = 34
        cols = len(imgs)
        sheet = Image.new("RGBA", (pad + cols * (pw + pad), head_h + ph + foot_h + pad), (12, 17, 26, 255))
        draw = ImageDraw.Draw(sheet)
        draw.text((pad, 16), f"3D PROP PIPELINE · {title}  ({subtitle})", fill=(125, 211, 252, 255))
        for i, (lbl, im) in enumerate(imgs):
            x = pad + i * (pw + pad)
            y = head_h
            sheet.alpha_composite(im, (x, y))
            draw.text((x + 8, y + ph + 8), lbl, fill=(226, 232, 240, 255))
        sheet.convert("RGB").save(out_sheet, format="PNG")
    except Exception:
        # Fallback: copy hero image
        import shutil
        shutil.copyfile(panel_paths[-1][1], out_sheet)


def _wire_pbr_maps_from_obj(
    mesh_objs: list[bpy.types.Object],
    input_path: Path,
    tex_max_size: int = 0,
    mat_name: str = "Hunyuan3D_PBR",
) -> tuple[list[str], bpy.types.Material | None]:
    """Explicitly wire Hunyuan3D-Paint Albedo / Metallic / Roughness maps with exact colorspaces."""
    base = input_path.with_suffix("")
    albedo_p = Path(f"{base}.jpg")
    if not albedo_p.is_file():
        albedo_p = Path(f"{base}.png")
    metallic_p = Path(f"{base}_metallic.jpg")
    roughness_p = Path(f"{base}_roughness.jpg")
    normal_p = Path(f"{base}_normal.jpg")

    wired: list[str] = []
    if not albedo_p.is_file():
        return wired, None

    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out_node = nt.nodes.new("ShaderNodeOutputMaterial")
    out_node.location = (400, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (60, 0)
    nt.links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])

    def _add_tex(path: Path, colorspace: str, loc: tuple[int, int]):
        img = bpy.data.images.load(str(path), check_existing=False)
        if tex_max_size > 0 and max(img.size[0], img.size[1]) > tex_max_size:
            img.scale(tex_max_size, tex_max_size)
        try:
            img.colorspace_settings.name = colorspace
        except Exception:
            pass
        img.pack()
        node = nt.nodes.new("ShaderNodeTexImage")
        node.image = img
        node.location = loc
        return node

    t_alb = _add_tex(albedo_p, "sRGB", (-360, 260))
    nt.links.new(t_alb.outputs["Color"], bsdf.inputs["Base Color"])
    wired.append(albedo_p.name)

    if metallic_p.is_file():
        t_met = _add_tex(metallic_p, "Non-Color", (-360, 0))
        nt.links.new(t_met.outputs["Color"], bsdf.inputs["Metallic"])
        wired.append(metallic_p.name)

    if roughness_p.is_file():
        t_rgh = _add_tex(roughness_p, "Non-Color", (-360, -260))
        nt.links.new(t_rgh.outputs["Color"], bsdf.inputs["Roughness"])
        wired.append(roughness_p.name)

    if normal_p.is_file():
        t_nrm = _add_tex(normal_p, "Non-Color", (-520, -520))
        nrm_map = nt.nodes.new("ShaderNodeNormalMap")
        nrm_map.location = (-200, -520)
        nt.links.new(t_nrm.outputs["Color"], nrm_map.inputs["Color"])
        nt.links.new(nrm_map.outputs["Normal"], bsdf.inputs["Normal"])
        wired.append(normal_p.name)

    for obj in mesh_objs:
        obj.data.materials.clear()
        obj.data.materials.append(mat)
    return wired, mat


def _count_tris(mesh_objs: list[bpy.types.Object]) -> tuple[int, int]:
    deps = bpy.context.evaluated_depsgraph_get()
    verts = 0
    tris = 0
    for obj in mesh_objs:
        ev = obj.evaluated_get(deps)
        me = ev.to_mesh()
        verts += len(me.vertices)
        me.calc_loop_triangles()
        tris += len(me.loop_triangles)
        ev.to_mesh_clear()
    return verts, tris


def _inspect_topology(mesh_objs: list[bpy.types.Object]) -> dict[str, object]:
    """Run quantitative topology health audit via bmesh (open cracks, non-manifold, degenerate)."""
    total_verts = 0
    total_tris = 0
    open_boundary_edges = 0
    multi_face_edges = 0
    degenerate_tris = 0
    loose_verts = 0
    components = 0

    for obj in mesh_objs:
        if obj.type != "MESH":
            continue
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.triangulate(bm, faces=list(bm.faces), quad_method="BEAUTY", ngon_method="BEAUTY")
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        total_verts += len(bm.verts)
        total_tris += len(bm.faces)
        open_boundary_edges += sum(1 for e in bm.edges if e.is_boundary)
        multi_face_edges += sum(1 for e in bm.edges if len(e.link_faces) > 2)
        degenerate_tris += sum(1 for f in bm.faces if f.calc_area() < 1e-8)
        loose_verts += sum(1 for v in bm.verts if len(v.link_faces) == 0)

        visited: set[int] = set()
        for f in bm.faces:
            if f.index in visited:
                continue
            components += 1
            stack = [f]
            visited.add(f.index)
            while stack:
                cur = stack.pop()
                for e in cur.edges:
                    for nf in e.link_faces:
                        if nf.index not in visited:
                            visited.add(nf.index)
                            stack.append(nf)
        bm.free()

    watertight = (open_boundary_edges == 0) and (multi_face_edges == 0)
    gate_pass = watertight and (degenerate_tris == 0) and (loose_verts == 0)
    return {
        "verts": total_verts,
        "tris": total_tris,
        "open_boundary_edges": open_boundary_edges,
        "multi_face_edges": multi_face_edges,
        "degenerate_tris": degenerate_tris,
        "loose_verts": loose_verts,
        "components": components,
        "watertight": watertight,
        "gate_pass": gate_pass,
    }


def _repair_mesh_topology(
    obj: bpy.types.Object,
    weld_dist: float = 1e-4,
    drop_small_shells_ratio: float = 0.015,
    fill_hole_sides: int = 24,
) -> None:
    """Weld split UV seams into watertight manifold geometry, remove debris/slivers, unify normals."""
    if obj.type != "MESH":
        return
    bm = bmesh.new()
    bm.from_mesh(obj.data)

    # 1) Weld coincident XYZ seam vertices (bmesh preserves per-loop UVs automatically)
    if weld_dist > 0.0:
        bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=weld_dist)

    # 2) Dissolve zero-area / sliver degenerate geometry
    bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=list(bm.edges))

    # 3) Remove tiny disconnected floating debris shells (keep primary shell + shells >= ratio of total area)
    bm.faces.ensure_lookup_table()
    if drop_small_shells_ratio > 0.0 and len(bm.faces) > 64:
        comps: list[tuple[float, list[bmesh.types.BMFace]]] = []
        visited: set[int] = set()
        total_area = 0.0
        for f in bm.faces:
            if f.index in visited:
                continue
            stack = [f]
            visited.add(f.index)
            comp_faces: list[bmesh.types.BMFace] = []
            comp_area = 0.0
            while stack:
                cur = stack.pop()
                comp_faces.append(cur)
                comp_area += cur.calc_area()
                for e in cur.edges:
                    for nf in e.link_faces:
                        if nf.index not in visited:
                            visited.add(nf.index)
                            stack.append(nf)
            comps.append((comp_area, comp_faces))
            total_area += comp_area

        if len(comps) > 1 and total_area > 0.0:
            comps.sort(key=lambda x: x[0], reverse=True)
            del_faces: list[bmesh.types.BMFace] = []
            for idx_c, (area, cfaces) in enumerate(comps):
                if idx_c > 0 and area < total_area * drop_small_shells_ratio:
                    del_faces.extend(cfaces)
            if del_faces:
                bmesh.ops.delete(bm, geom=del_faces, context="FACES")

    # 4) Remove interior non-manifold fin faces (edges with >2 adjacent faces) if any
    for _ in range(3):
        bm.edges.ensure_lookup_table()
        bad_edges = [e for e in bm.edges if len(e.link_faces) > 2]
        if not bad_edges:
            break
        fin_faces = set()
        for e in bad_edges:
            # Drop the smallest-area fin face attached to this non-manifold edge
            smallest = min(e.link_faces, key=lambda ff: ff.calc_area())
            fin_faces.add(smallest)
        if fin_faces:
            bmesh.ops.delete(bm, geom=list(fin_faces), context="FACES")

    # 5) Delete loose edges & verts
    loose_edges = [e for e in bm.edges if len(e.link_faces) == 0]
    if loose_edges:
        bmesh.ops.delete(bm, geom=loose_edges, context="EDGES")
    loose_verts = [v for v in bm.verts if len(v.link_faces) == 0]
    if loose_verts:
        bmesh.ops.delete(bm, geom=loose_verts, context="VERTS")

    # 6) Fill any remaining open boundary holes (sides=0 closes arbitrary perimeter loops cleanly)
    if fill_hole_sides >= 0:
        open_edges = [e for e in bm.edges if e.is_boundary]
        if open_edges:
            bmesh.ops.holes_fill(bm, edges=open_edges, sides=0)

    # 7) Final clean triangulation + consistent outward normals
    bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=list(bm.edges))
    bmesh.ops.triangulate(bm, faces=list(bm.faces), quad_method="BEAUTY", ngon_method="BEAUTY")
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))

    # Strip any remaining loose geometry after triangulation
    loose_verts = [v for v in bm.verts if len(v.link_faces) == 0]
    if loose_verts:
        bmesh.ops.delete(bm, geom=loose_verts, context="VERTS")

    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def _set_smooth_shading(mesh_objs: list[bpy.types.Object]) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    for obj in mesh_objs:
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.shade_smooth()
        obj.select_set(False)


def _transfer_normals_from_highpoly(low_objs: list[bpy.types.Object], high_objs: list[bpy.types.Object]) -> None:
    """Transfer smooth custom loop normals from the 40k watertight high-poly onto LOD0."""
    if not high_objs:
        return
    src_high = high_objs[0]
    prev_vh = src_high.hide_viewport
    src_high.hide_viewport = False
    bpy.context.view_layer.update()

    bpy.ops.object.select_all(action="DESELECT")
    for obj in low_objs:
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.shade_smooth()
        mod = obj.modifiers.new(name="HighPolyNormalTransfer", type="DATA_TRANSFER")
        mod.object = src_high
        mod.use_loop_data = True
        mod.data_types_loops = {"CUSTOM_NORMAL"}
        mod.loop_mapping = "POLYINTERP_NEAREST"
        bpy.ops.object.modifier_apply(modifier=mod.name)
        obj.select_set(False)

    src_high.hide_viewport = prev_vh
    bpy.context.view_layer.update()


def _decimate_progressive(
    mesh_objs: list[bpy.types.Object],
    max_tris: int,
    preserve_uv_seams: bool = True,
) -> None:
    """Progressive manifold-safe decimation with per-step topology repair (prevents cracks & thin-wall flips)."""
    if max_tris <= 0:
        return
    _, cur_tris = _count_tris(mesh_objs)
    if cur_tris <= max_tris:
        return

    # Build progressive step schedule (never collapse more than ~55% in a single jump)
    steps: list[int] = []
    t = cur_tris
    while t > max_tris:
        nxt = max(max_tris, int(t * 0.48))
        if nxt >= t:
            nxt = max_tris
        steps.append(nxt)
        t = nxt

    for step_target in steps:
        _, now_tris = _count_tris(mesh_objs)
        if now_tris <= step_target:
            continue
        ratio = max(0.05, min(0.98, float(step_target) / float(now_tris)))
        bpy.ops.object.select_all(action="DESELECT")
        for obj in mesh_objs:
            bpy.context.view_layer.objects.active = obj
            obj.select_set(True)
            mod = obj.modifiers.new(name="GameBudgetDecimate", type="DECIMATE")
            mod.decimate_type = "COLLAPSE"
            mod.ratio = ratio
            mod.use_collapse_triangulate = True
            if preserve_uv_seams and obj.data.uv_layers:
                mod.delimit = {"UV"}
            bpy.ops.object.modifier_apply(modifier=mod.name)
            obj.select_set(False)
            _repair_mesh_topology(obj, weld_dist=1e-5, drop_small_shells_ratio=0.005, fill_hole_sides=24)


def _decimate_if_needed(mesh_objs: list[bpy.types.Object], max_tris: int) -> None:
    _decimate_progressive(mesh_objs, max_tris, preserve_uv_seams=True)


def _unwrap_clean_lowpoly_uv(mesh_objs: list[bpy.types.Object], island_margin: float = 0.03) -> None:
    """Replace fragmented xatlas UVs with clean non-overlapping game-ready Smart UV projection."""
    bpy.ops.object.select_all(action="DESELECT")
    for obj in mesh_objs:
        while obj.data.uv_layers:
            obj.data.uv_layers.remove(obj.data.uv_layers[0])
        obj.data.uv_layers.new(name="UVMap")
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(
            angle_limit=math.radians(66.0),
            island_margin=island_margin,
            area_weight=1.0,
            correct_aspect=True,
        )
        bpy.ops.object.mode_set(mode="OBJECT")
        obj.select_set(False)


def _bake_pbr_and_normal_from_highpoly(
    low_objs: list[bpy.types.Object],
    high_objs: list[bpy.types.Object],
    input_path: Path,
    tex_size: int,
    tier_name: str,
) -> tuple[list[str], bpy.types.Material]:
    """Cycles High-to-Low baking: transfers exact Albedo/Metallic/Roughness via EMIT + Tangent Normal Map."""
    scene = bpy.context.scene
    prev_engine = scene.render.engine
    prev_samples = scene.cycles.samples
    prev_denoise = scene.cycles.use_denoising

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False

    # Hide any studio environment meshes so baking only sees high_objs -> low_objs
    hidden_env: list[tuple[bpy.types.Object, bool, bool]] = []
    keep_set = set(low_objs) | set(high_objs)
    for o in bpy.context.scene.objects:
        if o.type == "MESH" and o not in keep_set:
            hidden_env.append((o, o.hide_viewport, o.hide_render))
            o.hide_viewport = True
            o.hide_render = True

    prev_high_vis: list[tuple[bpy.types.Object, bool, bool]] = []
    for h in high_objs:
        prev_high_vis.append((h, h.hide_viewport, h.hide_render))
        h.hide_viewport = False
        h.hide_render = False
    for lo_obj in low_objs:
        lo_obj.hide_viewport = False
        lo_obj.hide_render = False

    _set_smooth_shading(high_objs)
    _set_smooth_shading(low_objs)

    base = input_path.with_suffix("")
    albedo_p = Path(f"{base}.jpg")
    if not albedo_p.is_file():
        albedo_p = Path(f"{base}.png")
    metallic_p = Path(f"{base}_metallic.jpg")
    roughness_p = Path(f"{base}_roughness.jpg")

    # Temporary emission baker material on high-poly for exact raw channel transfer (works even at Metallic=1.0!)
    src_bake_mat = bpy.data.materials.new(f"HighPolyEmitBaker_{tier_name}")
    src_bake_mat.use_nodes = True
    s_nt = src_bake_mat.node_tree
    s_nt.nodes.clear()
    s_out = s_nt.nodes.new("ShaderNodeOutputMaterial")
    s_emit = s_nt.nodes.new("ShaderNodeEmission")
    s_tex = s_nt.nodes.new("ShaderNodeTexImage")
    s_nt.links.new(s_tex.outputs["Color"], s_emit.inputs["Color"])
    s_nt.links.new(s_emit.outputs["Emission"], s_out.inputs["Surface"])

    prev_high_mats: list[list[bpy.types.Material | None]] = []
    for h in high_objs:
        prev_high_mats.append(list(h.data.materials))
        h.data.materials.clear()
        h.data.materials.append(src_bake_mat)

    # Temporary target bake material on low-poly
    tgt_bake_mat = bpy.data.materials.new(f"LowPolyBakeTarget_{tier_name}")
    tgt_bake_mat.use_nodes = True
    t_nt = tgt_bake_mat.node_tree
    t_nt.nodes.clear()
    t_out = t_nt.nodes.new("ShaderNodeOutputMaterial")
    t_bsdf = t_nt.nodes.new("ShaderNodeBsdfPrincipled")
    t_nt.links.new(t_bsdf.outputs["BSDF"], t_out.inputs["Surface"])
    t_img_node = t_nt.nodes.new("ShaderNodeTexImage")
    t_nt.nodes.active = t_img_node

    for lo_obj in low_objs:
        lo_obj.data.materials.clear()
        lo_obj.data.materials.append(tgt_bake_mat)

    scene.render.bake.use_selected_to_active = True
    scene.render.bake.cage_extrusion = 0.045
    scene.render.bake.max_ray_distance = 0.12
    scene.render.bake.margin = max(8, tex_size // 64)
    scene.render.bake.use_clear = True

    def _run_bake_channel(out_name: str, bake_type: str, colorspace: str, src_img_path: Path | None = None) -> bpy.types.Image:
        img = bpy.data.images.new(name=out_name, width=tex_size, height=tex_size, alpha=False)
        try:
            img.colorspace_settings.name = colorspace
        except Exception:
            pass
        t_img_node.image = img
        t_nt.nodes.active = t_img_node

        loaded_src = None
        if src_img_path is not None and src_img_path.is_file():
            loaded_src = bpy.data.images.load(str(src_img_path), check_existing=False)
            try:
                loaded_src.colorspace_settings.name = colorspace
            except Exception:
                pass
            s_tex.image = loaded_src

        bpy.ops.object.select_all(action="DESELECT")
        for h in high_objs:
            h.select_set(True)
        for lo_obj in low_objs:
            lo_obj.select_set(True)
            bpy.context.view_layer.objects.active = lo_obj
            if bake_type == "NORMAL":
                scene.render.bake.normal_space = "TANGENT"
            bpy.ops.object.bake(type=bake_type)
            lo_obj.select_set(False)
        bpy.ops.object.select_all(action="DESELECT")

        if loaded_src is not None:
            s_tex.image = None
            bpy.data.images.remove(loaded_src)
        return img

    baked_albedo = _run_bake_channel(f"{tier_name}_albedo", "EMIT", "sRGB", albedo_p)
    baked_metallic = _run_bake_channel(f"{tier_name}_metallic", "EMIT", "Non-Color", metallic_p) if metallic_p.is_file() else None
    baked_roughness = _run_bake_channel(f"{tier_name}_roughness", "EMIT", "Non-Color", roughness_p) if roughness_p.is_file() else None
    baked_normal = _run_bake_channel(f"{tier_name}_normal", "NORMAL", "Non-Color", None)

    # Save & re-load cleanly (JPEG for color/MR to stay compact, lossless PNG for Tangent Normal Map!)
    final_mat = bpy.data.materials.new(f"Hunyuan3D_PBR_Baked_{tier_name}")
    final_mat.use_nodes = True
    f_nt = final_mat.node_tree
    f_nt.nodes.clear()
    f_out = f_nt.nodes.new("ShaderNodeOutputMaterial")
    f_out.location = (420, 0)
    f_bsdf = f_nt.nodes.new("ShaderNodeBsdfPrincipled")
    f_bsdf.location = (60, 0)
    f_nt.links.new(f_bsdf.outputs["BSDF"], f_out.inputs["Surface"])

    wired: list[str] = []
    with tempfile.TemporaryDirectory(prefix="hy3d_bake_") as td:
        tdir = Path(td)

        def _pack_baked(img: bpy.types.Image, fname: str, fmt: str, colorspace: str, loc: tuple[int, int]):
            fp = tdir / fname
            img.filepath_raw = str(fp)
            img.file_format = fmt
            img.save()
            bpy.data.images.remove(img)
            reloaded = bpy.data.images.load(str(fp), check_existing=False)
            try:
                reloaded.colorspace_settings.name = colorspace
            except Exception:
                pass
            reloaded.pack()
            node = f_nt.nodes.new("ShaderNodeTexImage")
            node.image = reloaded
            node.location = loc
            return node

        scene.render.image_settings.quality = 90
        n_alb = _pack_baked(baked_albedo, f"{tier_name}_albedo.jpg", "JPEG", "sRGB", (-360, 260))
        f_nt.links.new(n_alb.outputs["Color"], f_bsdf.inputs["Base Color"])
        wired.append("baked_albedo.jpg")

        if baked_metallic is not None:
            n_met = _pack_baked(baked_metallic, f"{tier_name}_metallic.jpg", "JPEG", "Non-Color", (-360, 0))
            f_nt.links.new(n_met.outputs["Color"], f_bsdf.inputs["Metallic"])
            wired.append("baked_metallic.jpg")

        if baked_roughness is not None:
            n_rgh = _pack_baked(baked_roughness, f"{tier_name}_roughness.jpg", "JPEG", "Non-Color", (-360, -260))
            f_nt.links.new(n_rgh.outputs["Color"], f_bsdf.inputs["Roughness"])
            wired.append("baked_roughness.jpg")

        n_nrm = _pack_baked(baked_normal, f"{tier_name}_normal.png", "PNG", "Non-Color", (-520, -520))
        nrm_map = f_nt.nodes.new("ShaderNodeNormalMap")
        nrm_map.location = (-200, -520)
        f_nt.links.new(n_nrm.outputs["Color"], nrm_map.inputs["Color"])
        f_nt.links.new(nrm_map.outputs["Normal"], f_bsdf.inputs["Normal"])
        wired.append("baked_normal.png")

    for lo_obj in low_objs:
        lo_obj.data.materials.clear()
        lo_obj.data.materials.append(final_mat)

    # Restore high-poly materials & visibility + studio environment
    for h, mats in zip(high_objs, prev_high_mats):
        h.data.materials.clear()
        for m in mats:
            h.data.materials.append(m)
    for h, hv, hr in prev_high_vis:
        h.hide_viewport = hv
        h.hide_render = hr
    for o, hv, hr in hidden_env:
        o.hide_viewport = hv
        o.hide_render = hr

    bpy.data.materials.remove(src_bake_mat)
    bpy.data.materials.remove(tgt_bake_mat)
    scene.render.engine = prev_engine
    scene.cycles.samples = prev_samples
    scene.cycles.use_denoising = prev_denoise
    bpy.context.view_layer.update()
    return wired, final_mat


def _lod_tex_budget(target_tris: int) -> int:
    if target_tris >= 12000:
        return 2048
    if target_tris >= 4000:
        return 1024
    if target_tris >= 2000:
        return 1024
    return 512


def _parse_lod_list(lods_arg: str, primary_tris: int) -> list[int]:
    vals: list[int] = []
    for tok in (lods_arg or "").split(","):
        tok = tok.strip()
        if not tok:
            continue
        try:
            n = int(tok)
            if n > 0 and n not in vals:
                vals.append(n)
        except ValueError:
            pass
    if primary_tris > 0 and primary_tris not in vals:
        vals.insert(0, primary_tris)
    return sorted(vals, reverse=True)


def _export_selected_meshes_glb(mesh_objs: list[bpy.types.Object], out_glb: Path, image_format: str = "AUTO") -> int:
    out_glb.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in mesh_objs:
        obj.select_set(True)
    if mesh_objs:
        bpy.context.view_layer.objects.active = mesh_objs[0]
    bpy.ops.export_scene.gltf(
        filepath=str(out_glb),
        export_format="GLB",
        export_materials="EXPORT",
        export_image_format=image_format,
        export_image_quality=88,
        export_yup=True,
        export_apply=True,
        use_selection=True,
    )
    bpy.ops.object.select_all(action="DESELECT")
    return out_glb.stat().st_size if out_glb.is_file() else 0


def _clone_meshes_from_source(src_objs: list[bpy.types.Object], suffix: str) -> list[bpy.types.Object]:
    clones: list[bpy.types.Object] = []
    for src in src_objs:
        c = src.copy()
        c.data = src.data.copy()
        c.name = f"{src.name}_{suffix}"
        bpy.context.collection.objects.link(c)
        clones.append(c)
    bpy.context.view_layer.update()
    return clones


def _remove_objects(objs: list[bpy.types.Object]) -> None:
    for obj in objs:
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if data is not None and data.users == 0:
            bpy.data.meshes.remove(data)


def main() -> int:
    args = _parse_args()
    _clear_scene()

    in_path = Path(args.input)
    ext = in_path.suffix.lower()
    if ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(in_path))
    else:
        bpy.ops.import_scene.gltf(filepath=str(in_path))

    mesh_objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not mesh_objs:
        raise RuntimeError(f"No meshes imported from {args.input}")

    # Optional Z rotation before normalization (to align front view if needed)
    if abs(args.rotate_z) > 1e-3:
        for obj in mesh_objs:
            obj.rotation_euler.z += math.radians(args.rotate_z)
        bpy.context.view_layer.update()

    # Smooth shading & pre-decimation watertight manifold repair on neural high-poly meshes
    raw_topo_before = _inspect_topology(mesh_objs)
    if args.preserve_textures:
        for obj in mesh_objs:
            ext_dim = max(max(obj.dimensions.x, obj.dimensions.y, obj.dimensions.z), 1e-3)
            _repair_mesh_topology(
                obj,
                weld_dist=max(1e-5, ext_dim * 1e-4),
                drop_small_shells_ratio=0.015,
                fill_hole_sides=24,
            )
        _set_smooth_shading(mesh_objs)
    raw_topo_clean = _inspect_topology(mesh_objs)

    raw_verts, raw_tris = _count_tris(mesh_objs)
    lo, hi = _normalize_prop(mesh_objs, target_size=1.0)

    # Keep a clean normalized watertight backup of the full 40k source for LOD0 normal transfer & LOD1-3 baking
    lod_targets = _parse_lod_list(args.lods, args.max_tris) if args.preserve_textures else []
    source_backup: list[bpy.types.Object] = []
    if args.preserve_textures:
        source_backup = _clone_meshes_from_source(mesh_objs, "SRC40K")
        for sb in source_backup:
            sb.hide_render = True
            sb.hide_viewport = True

    # LOD0 (Strategy A): UV-seam-protected progressive decimation + high-poly custom normal transfer
    _decimate_progressive(mesh_objs, args.max_tris, preserve_uv_seams=True)
    if args.preserve_textures and source_backup:
        _transfer_normals_from_highpoly(mesh_objs, source_backup)
    lod0_topo = _inspect_topology(mesh_objs)

    wired_maps: list[str] = []
    if args.preserve_textures:
        if ext == ".obj":
            wired_maps, _ = _wire_pbr_maps_from_obj(mesh_objs, in_path, tex_max_size=2048, mat_name="Hunyuan3D_PBR_LOD0")
    else:
        seen_mats = set()
        for obj in mesh_objs:
            for mat in obj.data.materials:
                if mat and mat.name not in seen_mats:
                    seen_mats.add(mat.name)
                    _upgrade_stylized_pbr_material(mat)

    final_verts, final_tris = _count_tris(mesh_objs)

    # Export clean normalized primary game-ready GLB (LOD0) BEFORE adding studio floor/lights/camera
    glb_bytes = _export_selected_meshes_glb(mesh_objs, Path(args.out_glb), image_format="JPEG")

    # Set up studio scene (floor + 3-point lights + camera)
    cam, center, radius = _setup_studio_scene(lo, hi)
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"

    # 1) High-res Hero 3/4 render (1024x1024) of LOD0
    scene.render.resolution_x = 1024
    scene.render.resolution_y = 1024
    _aim_camera(cam, center, radius, azim_deg=32.0, elev_deg=18.0)
    scene.render.filepath = str(args.out_hero)
    bpy.ops.render.render(write_still=True)

    # 2) Turntable 4 angles (512x512) of LOD0
    tmp_dir = Path(args.out_sheet).parent / "_blender_views"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    scene.render.resolution_x = 512
    scene.render.resolution_y = 512
    scene.cycles.samples = 36

    views = [
        ("02 FRONT (3D)", 0.0, 12.0, tmp_dir / "v_front.png"),
        ("03 HERO 3/4 (3D)", 36.0, 18.0, tmp_dir / "v_hero.png"),
        ("04 SIDE (3D)", 72.0, 14.0, tmp_dir / "v_side.png"),
        ("05 BACK (3D)", 180.0, 16.0, tmp_dir / "v_back.png"),
    ]
    panels: list[tuple[str, Path]] = []
    ref_p = Path(args.ref_image) if args.ref_image else None
    if ref_p and ref_p.is_file():
        try:
            from PIL import Image
            ref_im = Image.open(ref_p).convert("RGBA")
            bg = Image.new("RGBA", (512, 512), (24, 32, 46, 255))
            ref_im.thumbnail((476, 476), Image.Resampling.LANCZOS)
            bg.alpha_composite(ref_im, ((512 - ref_im.width) // 2, (512 - ref_im.height) // 2))
            ref_512 = tmp_dir / "v_ref2d.png"
            bg.convert("RGB").save(ref_512, format="PNG")
            panels.append(("01 2D CONCEPT", ref_512))
        except Exception:
            pass

    for lbl, az, el, out_p in views:
        _aim_camera(cam, center, radius, azim_deg=az, elev_deg=el)
        scene.render.filepath = str(out_p)
        bpy.ops.render.render(write_still=True)
        panels.append((lbl, out_p))

    _compose_sheet(panels, Path(args.out_sheet), args.name, args.subtitle)

    # 3) Multi-tier LOD export + per-LOD Hero 3/4 render (all decimated cleanly from the normalized 40k source)
    lods_info: list[dict[str, object]] = []
    if len(lod_targets) > 1 and source_backup:
        lods_dir = Path(args.out_glb).parent / "lods"
        lods_dir.mkdir(parents=True, exist_ok=True)
        lod_views_dir = tmp_dir / "lods"
        lod_views_dir.mkdir(parents=True, exist_ok=True)

        # Hide LOD0 primary meshes while exporting/rendering each LOD cleanly
        for m in mesh_objs:
            m.hide_render = True
            m.hide_viewport = True

        _aim_camera(cam, center, radius, azim_deg=32.0, elev_deg=18.0)
        scene.render.resolution_x = 512
        scene.render.resolution_y = 512
        scene.cycles.samples = 32

        for idx, target_tris in enumerate(lod_targets):
            tier_name = f"LOD{idx}"
            tex_sz = _lod_tex_budget(target_tris)
            lod_glb = lods_dir / f"{args.name}_{tier_name}_{target_tris}tris.glb"
            lod_preview = lod_views_dir / f"{tier_name}.png"

            if idx == 0 and target_tris == args.max_tris:
                # LOD0 matches primary prop_final.glb (Strategy A: original 2K UV + high-poly normal transfer)
                shutil.copy2(args.out_glb, lod_glb)
                shutil.copy2(tmp_dir / "v_hero.png", lod_preview)
                lods_info.append({
                    "tier": tier_name,
                    "strategy": "A_preserve_uv_normal_transfer",
                    "target_tris": target_tris,
                    "actual_tris": final_tris,
                    "actual_verts": final_verts,
                    "tex_size": tex_sz,
                    "has_baked_normal_map": False,
                    "topology": lod0_topo,
                    "glb_path": str(lod_glb),
                    "glb_bytes": lod_glb.stat().st_size,
                    "preview_path": str(lod_preview),
                })
                continue

            # LOD1~LOD3 (Strategy B): manifold geometry decimate -> clean low-poly UV -> Cycles High-to-Low PBR + Normal Bake
            lod_objs = _clone_meshes_from_source(source_backup, tier_name)
            for lo_obj in lod_objs:
                lo_obj.hide_render = False
                lo_obj.hide_viewport = False
                # Clear fragmented xatlas high-poly UVs so decimation follows pure 3D curvature & silhouette
                while lo_obj.data.uv_layers:
                    lo_obj.data.uv_layers.remove(lo_obj.data.uv_layers[0])

            _decimate_progressive(lod_objs, target_tris, preserve_uv_seams=False)
            _unwrap_clean_lowpoly_uv(lod_objs, island_margin=0.03)
            lod_topo = _inspect_topology(lod_objs)

            baked_maps: list[str] = []
            if ext == ".obj":
                baked_maps, _ = _bake_pbr_and_normal_from_highpoly(
                    lod_objs,
                    source_backup,
                    in_path,
                    tex_size=tex_sz,
                    tier_name=tier_name,
                )

            lv, lt = _count_tris(lod_objs)
            lb = _export_selected_meshes_glb(lod_objs, lod_glb, image_format="AUTO")

            scene.render.filepath = str(lod_preview)
            bpy.ops.render.render(write_still=True)

            lods_info.append({
                "tier": tier_name,
                "strategy": "B_manifold_decimate_reuv_bake_normal",
                "target_tris": target_tris,
                "actual_tris": lt,
                "actual_verts": lv,
                "tex_size": tex_sz,
                "has_baked_normal_map": "baked_normal.png" in baked_maps,
                "wired_maps": baked_maps,
                "topology": lod_topo,
                "glb_path": str(lod_glb),
                "glb_bytes": lb,
                "preview_path": str(lod_preview),
            })
            _remove_objects(lod_objs)

        _remove_objects(source_backup)
    elif source_backup:
        _remove_objects(source_backup)

    stats = {
        "pipeline_version": "plan_c_hybrid_lod_bake_v1",
        "raw_verts": raw_verts,
        "raw_tris": raw_tris,
        "final_verts": final_verts,
        "final_tris": final_tris,
        "glb_bytes": glb_bytes,
        "preserve_textures": bool(args.preserve_textures),
        "wired_maps": wired_maps,
        "topology_audit": {
            "source_before_weld": raw_topo_before,
            "source_after_weld": raw_topo_clean,
            "lod0": lod0_topo,
            "all_lods_watertight": all(bool(x.get("topology", {}).get("watertight")) for x in lods_info) if lods_info else bool(lod0_topo["watertight"]),
            "all_lods_gate_pass": all(bool(x.get("topology", {}).get("gate_pass")) for x in lods_info) if lods_info else bool(lod0_topo["gate_pass"]),
        },
        "lods": lods_info,
    }
    stats_path = Path(args.out_glb).parent / "blender_stats.json"
    stats_path.write_text(json.dumps(stats, indent=2, ensure_ascii=False), encoding="utf-8")

    lod_summary = ", ".join(
        f"{x['tier']}={x['actual_tris']}t/open={x['topology']['open_boundary_edges']}/{x['glb_bytes']/1024:.0f}KB"
        for x in lods_info
    )
    print(
        f"BLENDER_FINISH_OK: glb={args.out_glb} ({glb_bytes/1024/1024:.2f}MB) "
        f"src_open={raw_topo_before['open_boundary_edges']}->{raw_topo_clean['open_boundary_edges']} "
        f"tris={raw_tris}->{final_tris} maps={wired_maps} lods=[{lod_summary}]",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
