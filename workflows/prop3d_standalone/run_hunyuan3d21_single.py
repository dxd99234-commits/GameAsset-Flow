"""Standalone Hunyuan3D-2.1 Shape + PBR Paint runner (100% local weights, zero ComfyUI).

Executed with Hunyuan3D2_WinPortable\\python_standalone\\python.exe on RTX 5090 (CUDA 12.9).
Runs Shape Generation -> frees VRAM -> runs Multiview PBR Texture Paint -> outputs OBJ + PBR maps.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

def _discover_tools_root() -> Path:
    env_root = os.environ.get("GAMEASSET_3D_ROOT", "").strip()
    if env_root:
        return Path(env_root).resolve()
    # When launched via `<3D_TOOLS>/hunyuan3d/Hunyuan3D2_WinPortable/python_standalone/python.exe`
    exe_path = Path(sys.executable).resolve()
    for parent in exe_path.parents:
        if (parent / "models" / "Hunyuan3D-2.1").is_dir() or (parent / "hunyuan3d").is_dir():
            return parent
    return Path(__file__).resolve().parents[2] / "3D_Tools"


def _discover_hy3d_repo(tools_root: Path) -> Path:
    env_repo = os.environ.get("GAMEASSET_HY3D_REPO", "").strip()
    if env_repo:
        return Path(env_repo).resolve()
    exe_sibling = Path(sys.executable).resolve().parent.parent / "Hunyuan3D-2.1"
    if exe_sibling.is_dir():
        return exe_sibling
    return tools_root / "hunyuan3d" / "Hunyuan3D2_WinPortable" / "Hunyuan3D-2.1"


TOOLS_ROOT = _discover_tools_root()
DEFAULT_HY3D_REPO = _discover_hy3d_repo(TOOLS_ROOT)
DEFAULT_MODEL_DIR = Path(os.environ.get("GAMEASSET_HY3D_MODEL_DIR", "").strip() or (TOOLS_ROOT / "models" / "Hunyuan3D-2.1"))
DEFAULT_DINO_DIR = Path(os.environ.get("GAMEASSET_DINO_DIR", "").strip() or (TOOLS_ROOT / "models" / "dinov2-giant"))
os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "gameasset_hy3d_mpl_cache"))


def _patch_local_hub(local_model_dir: Path) -> None:
    """Redirect huggingface_hub.snapshot_download for tencent/Hunyuan3D-2.1 to local folder."""
    import huggingface_hub

    orig_snapshot = huggingface_hub.snapshot_download
    local_str = str(local_model_dir)

    def _local_snapshot_download(repo_id: str, *args, **kwargs):
        norm = str(repo_id).replace("\\", "/").lower()
        if "hunyuan3d-2.1" in norm or os.path.isdir(str(repo_id)):
            return local_str
        return orig_snapshot(repo_id, *args, **kwargs)

    huggingface_hub.snapshot_download = _local_snapshot_download


def _load_rgba_image(image_path: Path):
    from PIL import Image

    im = Image.open(image_path)
    if im.mode == "RGBA":
        alpha = im.getchannel("A")
        lo, hi = alpha.getextrema()
        if lo < 250:
            return im
    # Fallback to rembg only if input has no transparency cutout
    from hy3dshape.rembg import BackgroundRemover

    print("[Hunyuan3D] Input has no alpha cutout, running BackgroundRemover...", flush=True)
    rembg = BackgroundRemover()
    return rembg(im.convert("RGB"))


def _patch_paint_resize_bug() -> None:
    """Fix upstream typo in textureGenPipeline.py where `range(len(enhance_images))` only resized 2 views."""
    import textureGenPipeline as tgp
    import copy
    import numpy as np
    import pymeshlab
    import trimesh
    from PIL import Image
    from typing import List
    from utils.uvwrap_utils import mesh_uv_wrap
    from DifferentiableRenderer.mesh_utils import convert_obj_to_glb
    import torch

    def _pymeshlab_remesh(in_mesh_path: str, out_obj_path: str, target_faces: int = 40000) -> None:
        ms = pymeshlab.MeshSet()
        if in_mesh_path.lower().endswith(".glb"):
            ms.load_new_mesh(in_mesh_path, load_in_a_single_layer=True)
        else:
            ms.load_new_mesh(in_mesh_path)
        if ms.current_mesh().face_number() > target_faces:
            ms.meshing_decimation_quadric_edge_collapse(
                targetfacenum=target_faces,
                preservenormal=True,
                planarquadric=True,
            )
        ms.save_current_mesh(out_obj_path, save_textures=False)

    @torch.no_grad()
    def _fixed_call(self, mesh_path=None, image_path=None, output_mesh_path=None, use_remesh=True, save_glb=True):
        if isinstance(image_path, str):
            with Image.open(image_path) as _im:
                image_prompt = _im.copy()
        elif isinstance(image_path, Image.Image):
            image_prompt = image_path.copy()
        else:
            image_prompt = image_path
        if not isinstance(image_prompt, List):
            image_prompt = [image_prompt]

        path = os.path.dirname(mesh_path)
        if use_remesh:
            processed_mesh_path = os.path.join(path, "white_mesh_remesh.obj")
            _pymeshlab_remesh(mesh_path, processed_mesh_path, target_faces=40000)
        else:
            processed_mesh_path = mesh_path

        if output_mesh_path is None:
            output_mesh_path = os.path.join(path, "textured_mesh.obj")

        mesh = trimesh.load(processed_mesh_path)
        mesh = mesh_uv_wrap(mesh)
        self.render.load_mesh(mesh=mesh)

        selected_camera_elevs, selected_camera_azims, selected_view_weights = self.view_processor.bake_view_selection(
            self.config.candidate_camera_elevs,
            self.config.candidate_camera_azims,
            self.config.candidate_view_weights,
            self.config.max_selected_view_num,
        )

        normal_maps = self.view_processor.render_normal_multiview(
            selected_camera_elevs, selected_camera_azims, use_abs_coor=True
        )
        position_maps = self.view_processor.render_position_multiview(selected_camera_elevs, selected_camera_azims)

        image_caption = "high quality"
        image_style = []
        for image in image_prompt:
            image = image.resize((512, 512))
            if image.mode == "RGBA":
                white_bg = Image.new("RGB", image.size, (255, 255, 255))
                white_bg.paste(image, mask=image.getchannel("A"))
                image = white_bg
            image_style.append(image)
        image_style = [image.convert("RGB") for image in image_style]

        multiviews_pbr = self.models["multiview_model"](
            image_style,
            normal_maps + position_maps,
            prompt=image_caption,
            custom_view_size=self.config.resolution,
            resize_input=True,
        )

        enhance_images = {
            "albedo": copy.deepcopy(multiviews_pbr["albedo"]),
            "mr": copy.deepcopy(multiviews_pbr["mr"]),
        }
        num_views = len(enhance_images["albedo"])
        for i in range(num_views):
            enhance_images["albedo"][i] = self.models["super_model"](enhance_images["albedo"][i])
            enhance_images["mr"][i] = self.models["super_model"](enhance_images["mr"][i])
            if enhance_images["albedo"][i].size != (self.config.render_size, self.config.render_size):
                enhance_images["albedo"][i] = enhance_images["albedo"][i].resize(
                    (self.config.render_size, self.config.render_size)
                )
            if enhance_images["mr"][i].size != (self.config.render_size, self.config.render_size):
                enhance_images["mr"][i] = enhance_images["mr"][i].resize(
                    (self.config.render_size, self.config.render_size)
                )

        texture, mask = self.view_processor.bake_from_multiview(
            enhance_images["albedo"], selected_camera_elevs, selected_camera_azims, selected_view_weights
        )
        mask_np = (mask.squeeze(-1).cpu().numpy() * 255).astype(np.uint8)
        texture_mr, mask_mr = self.view_processor.bake_from_multiview(
            enhance_images["mr"], selected_camera_elevs, selected_camera_azims, selected_view_weights
        )
        mask_mr_np = (mask_mr.squeeze(-1).cpu().numpy() * 255).astype(np.uint8)

        texture = self.view_processor.texture_inpaint(texture, mask_np)
        self.render.set_texture(texture, force_set=True)
        if "mr" in enhance_images:
            texture_mr = self.view_processor.texture_inpaint(texture_mr, mask_mr_np)
            self.render.set_texture_mr(texture_mr)

        self.render.save_mesh(output_mesh_path, downsample=True)

        if save_glb:
            convert_obj_to_glb(output_mesh_path, output_mesh_path.replace(".obj", ".glb"))

        return output_mesh_path

    tgp.Hunyuan3DPaintPipeline.__call__ = _fixed_call


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True, help="Input 2D RGBA prop PNG")
    ap.add_argument("--out-dir", required=True, help="Output directory")
    ap.add_argument("--hy3d-repo", default=str(DEFAULT_HY3D_REPO), help="Local Hunyuan3D-2.1 source directory")
    ap.add_argument("--model-dir", default=str(DEFAULT_MODEL_DIR), help="Local Hunyuan3D-2.1 weights directory")
    ap.add_argument("--dino-dir", default=str(DEFAULT_DINO_DIR), help="Optional local dinov2-giant weights directory")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--steps", type=int, default=50, help="Shape diffusion steps")
    ap.add_argument("--octree-res", type=int, default=384, help="Marching cubes octree resolution")
    ap.add_argument("--views", type=int, default=6, help="Multiview paint view count (6-9)")
    ap.add_argument("--paint-res", type=int, default=512, help="Multiview paint resolution (512 or 768)")
    ap.add_argument("--tex-size", type=int, default=2048, help="Baked PBR UV texture resolution (2048 or 4096)")
    args = ap.parse_args()

    hy3d_repo = Path(args.hy3d_repo).resolve()
    dino_dir = Path(args.dino_dir).resolve()
    for p in (hy3d_repo, hy3d_repo / "hy3dshape", hy3d_repo / "hy3dpaint"):
        p_str = str(p)
        if p.is_dir() and p_str not in sys.path:
            sys.path.insert(0, p_str)

    image_path = Path(args.image).resolve()
    out_dir = Path(args.out_dir).resolve()
    model_dir = Path(args.model_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if not image_path.is_file():
        raise FileNotFoundError(f"Input image not found: {image_path}")
    if not (model_dir / "hunyuan3d-dit-v2-1" / "model.fp16.ckpt").is_file():
        raise FileNotFoundError(f"Hunyuan3D-2.1 DiT checkpoint missing under: {model_dir}")

    # Compatibility fix for realesrgan/basicsr with modern torchvision
    try:
        from torchvision_fix import apply_fix
        apply_fix()
    except Exception as exc:
        print(f"[Hunyuan3D] torchvision_fix notice: {exc}", flush=True)

    _patch_local_hub(model_dir)

    import torch
    import trimesh
    from hy3dshape.pipelines import Hunyuan3DDiTFlowMatchingPipeline

    print(f"[Hunyuan3D] GPU: {torch.cuda.get_device_name(0)} (CUDA {torch.version.cuda})", flush=True)
    rgba_img = _load_rgba_image(image_path)

    # Save a clean white-background preview of the preprocessed input for paint consistency
    prep_rgba_path = out_dir / "input_rgba.png"
    rgba_img.save(prep_rgba_path, format="PNG")

    # ---------------- STAGE 1: 3D SHAPE GENERATION ----------------
    t_total_0 = time.monotonic()
    t0 = time.monotonic()
    torch.cuda.reset_peak_memory_stats()
    print(f"[Hunyuan3D] [1/2] Loading Shape DiT+VAE from {model_dir}...", flush=True)
    shape_pipe = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(str(model_dir))

    generator = torch.Generator(device="cuda").manual_seed(args.seed)
    print(f"[Hunyuan3D] [1/2] Generating 3D shape (seed={args.seed}, steps={args.steps}, octree={args.octree_res})...", flush=True)
    mesh = shape_pipe(
        image=rgba_img,
        num_inference_steps=args.steps,
        octree_resolution=args.octree_res,
        generator=generator,
    )[0]

    shape_glb = out_dir / "hy3d_shape.glb"
    mesh.export(str(shape_glb))
    shape_verts = int(len(mesh.vertices))
    shape_faces = int(len(mesh.faces))
    shape_sec = time.monotonic() - t0
    shape_vram_gb = torch.cuda.max_memory_allocated() / (1024 ** 3)
    print(
        f"[Hunyuan3D] [1/2] Shape done in {shape_sec:.1f}s | verts={shape_verts}, faces={shape_faces} | peak VRAM={shape_vram_gb:.2f} GB",
        flush=True,
    )

    # Explicitly release Shape pipeline VRAM before loading Paint pipeline
    del shape_pipe
    del mesh
    gc.collect()
    torch.cuda.empty_cache()

    # ---------------- STAGE 2: MULTIVIEW PBR TEXTURE PAINT ----------------
    t1 = time.monotonic()
    torch.cuda.reset_peak_memory_stats()
    print(f"[Hunyuan3D] [2/2] Loading Multiview PBR Paint (views={args.views}, res={args.paint_res}, tex={args.tex_size})...", flush=True)

    _patch_paint_resize_bug()
    from textureGenPipeline import Hunyuan3DPaintConfig, Hunyuan3DPaintPipeline

    conf = Hunyuan3DPaintConfig(args.views, args.paint_res)
    conf.device = "cuda"
    conf.texture_size = args.tex_size
    conf.render_size = 2048
    conf.multiview_pretrained_path = "tencent/Hunyuan3D-2.1"
    if dino_dir.is_dir() and (dino_dir / "config.json").is_file():
        conf.dino_ckpt_path = str(dino_dir)
    conf.realesrgan_ckpt_path = str(hy3d_repo / "hy3dpaint" / "ckpt" / "RealESRGAN_x4plus.pth")
    conf.multiview_cfg_path = str(hy3d_repo / "hy3dpaint" / "cfgs" / "hunyuan-paint-pbr.yaml")

    paint_pipe = Hunyuan3DPaintPipeline(conf)

    textured_obj = out_dir / "hy3d_textured.obj"
    print(f"[Hunyuan3D] [2/2] Painting 6-view PBR (Albedo + Metallic + Roughness)...", flush=True)
    # Stage through a pure-ASCII temp directory because pymeshlab & cv2.imwrite fail on CJK paths on Windows
    with tempfile.TemporaryDirectory(prefix="hy3d_paint_", ignore_cleanup_errors=True) as tmp_str:
        tmp_dir = Path(tmp_str)
        ascii_shape = tmp_dir / "hy3d_shape.glb"
        ascii_out_obj = tmp_dir / "hy3d_textured.obj"
        shutil.copy2(shape_glb, ascii_shape)

        paint_pipe(
            mesh_path=str(ascii_shape),
            image_path=rgba_img.copy(),
            output_mesh_path=str(ascii_out_obj),
            use_remesh=True,
            save_glb=False,
        )

        # Copy all generated OBJ/MTL/JPG PBR outputs back to out_dir
        for fname in (
            "hy3d_textured.obj",
            "hy3d_textured.mtl",
            "hy3d_textured.jpg",
            "hy3d_textured_metallic.jpg",
            "hy3d_textured_roughness.jpg",
            "hy3d_textured_normal.jpg",
        ):
            src_f = tmp_dir / fname
            if src_f.is_file():
                shutil.copy2(src_f, out_dir / fname)

    paint_sec = time.monotonic() - t1
    paint_vram_gb = torch.cuda.max_memory_allocated() / (1024 ** 3)
    total_sec = time.monotonic() - t_total_0

    tex_mesh = trimesh.load(str(textured_obj), process=False)
    if isinstance(tex_mesh, trimesh.Scene):
        tex_verts = sum(len(g.vertices) for g in tex_mesh.geometry.values())
        tex_faces = sum(len(g.faces) for g in tex_mesh.geometry.values())
    else:
        tex_verts = int(len(tex_mesh.vertices))
        tex_faces = int(len(tex_mesh.faces))

    metrics = {
        "image": str(image_path),
        "seed": args.seed,
        "steps": args.steps,
        "octree_res": args.octree_res,
        "views": args.views,
        "paint_res": args.paint_res,
        "texture_size": args.tex_size,
        "shape_glb": str(shape_glb),
        "textured_obj": str(textured_obj),
        "albedo_map": str(out_dir / "hy3d_textured.jpg"),
        "metallic_map": str(out_dir / "hy3d_textured_metallic.jpg"),
        "roughness_map": str(out_dir / "hy3d_textured_roughness.jpg"),
        "shape_verts": shape_verts,
        "shape_faces": shape_faces,
        "textured_verts": tex_verts,
        "textured_faces": tex_faces,
        "shape_sec": round(shape_sec, 2),
        "paint_sec": round(paint_sec, 2),
        "total_sec": round(total_sec, 2),
        "shape_vram_gb": round(shape_vram_gb, 2),
        "paint_vram_gb": round(paint_vram_gb, 2),
    }
    (out_dir / "hy3d_metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[Hunyuan3D] ALL DONE in {total_sec:.1f}s (Shape {shape_sec:.1f}s / Paint {paint_sec:.1f}s) | "
        f"textured faces={tex_faces} | paint peak VRAM={paint_vram_gb:.2f} GB",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
