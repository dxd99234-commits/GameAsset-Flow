"""All-in-One 3D Prop Studio ComfyUI V3 node (One-Stop 2D -> 3D Multi-LOD Plan C Pipeline).

Supports BOTH:
  1. Direct upstream ComfyUI IMAGE chaining (e.g. GameAssetPropStudio -> GameAssetProp3DStudio)
  2. Standalone 2D prop picking / drag-drop upload inside the node UI

Pipeline stages (real-time WebSocket progress via `gameasset.prop3d_studio.progress`):
  01 Prepare 2D RGBA concept & free ComfyUI GPU VRAM cleanly
  02 Hunyuan3D-2.1 neural 3D geometry reconstruction (local offline weights)
  03 Hunyuan3D-2.1 6-view PBR texture synthesis (Albedo / Metallic / Roughness)
  04 Headless Blender 4.2 Plan C hybrid multi-LOD (watertight weld + progressive decimate +
     Cycles high-to-low tangent normal bake + 4-tier LOD0..LOD3 + topology gate)
  05 Optional lightweight Qwen3.5-9B visual QC + turnaround/LOD sheets + interactive 360° archive
"""

from __future__ import annotations

import gc
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont
import folder_paths
from comfy_api.latest import io

from .core import style_config

CATEGORY = "GameAsset-Flow"
EVENT_PROGRESS = "gameasset.prop3d_studio.progress"


def _emit(node_id: str | None, payload: dict[str, Any]) -> None:
    """Push real-time stage progress to ComfyUI frontend via PromptServer WebSocket."""
    try:
        from server import PromptServer

        server = getattr(PromptServer, "instance", None)
        if server is None:
            return
        data = dict(payload)
        if node_id is not None:
            data["node_id"] = str(node_id)
        server.send_sync(EVENT_PROGRESS, data, server.client_id)
    except Exception:
        pass


def _discover_tools_root() -> Path | None:
    """Auto-discover local 3D_Tools directory via env var or sibling of ComfyUI root (zero hardcoded paths)."""
    env_root = os.environ.get("GAMEASSET_3D_ROOT", "").strip()
    if env_root:
        p = Path(env_root)
        if p.is_dir():
            return p

    candidates: list[Path] = []
    try:
        out_dir = Path(folder_paths.get_output_directory()).resolve()
        # ComfyUI/output -> ComfyUI -> workspace parent -> 3D_Tools
        candidates.extend([
            out_dir.parent.parent / "3D_Tools",
            out_dir.parent / "3D_Tools",
        ])
    except Exception:
        pass

    repo_root = Path(__file__).resolve().parents[2]
    candidates.extend([
        repo_root / "3D_Tools",
        repo_root.parent / "3D_Tools",
    ])

    for cand in candidates:
        if cand.is_dir():
            return cand
    return None


def resolve_3d_runtime() -> dict[str, Path | None]:
    """Resolve Hunyuan3D python/scripts/models and headless Blender executable cleanly."""
    tools_root = _discover_tools_root()
    repo_root = Path(__file__).resolve().parents[2]
    standalone_dir = repo_root / "workflows" / "prop3d_standalone"

    def _pick_env_or(env_key: str, rels: list[Path]) -> Path | None:
        val = os.environ.get(env_key, "").strip()
        if val:
            p = Path(val)
            if p.exists():
                return p
        for cand in rels:
            if cand and cand.exists():
                return cand
        return None

    hy3d_candidates: list[Path] = []
    if tools_root:
        hy3d_candidates.extend([
            tools_root / "hunyuan3d" / "Hunyuan3D2_WinPortable" / "python_standalone" / "python.exe",
            tools_root / "hunyuan3d" / ".venv" / "Scripts" / "python.exe",
            tools_root / "hunyuan3d" / ".venv" / "bin" / "python",
        ])
    hy3d_py = _pick_env_or("GAMEASSET_HY3D_PYTHON", hy3d_candidates)

    blender_candidates: list[Path] = []
    if tools_root:
        blender_candidates.append(tools_root / "blender" / "blender-4.2.9-windows-x64" / "blender.exe")
        if (tools_root / "blender").is_dir():
            for sub in sorted((tools_root / "blender").glob("blender*"), reverse=True):
                blender_candidates.extend([sub / "blender.exe", sub / "blender"])
    which_blender = shutil.which("blender")
    if which_blender:
        blender_candidates.append(Path(which_blender))
    pf_blender = Path(r"C:\Program Files\Blender Foundation")
    if pf_blender.is_dir():
        for sub in sorted(pf_blender.glob("Blender*"), reverse=True):
            blender_candidates.append(sub / "blender.exe")
    blender_exe = _pick_env_or("GAMEASSET_BLENDER_EXE", blender_candidates)
    hy3d_model_dir = _pick_env_or(
        "GAMEASSET_HY3D_MODEL_DIR",
        [tools_root / "models" / "Hunyuan3D-2.1"] if tools_root else [],
    )
    dino_dir = _pick_env_or(
        "GAMEASSET_DINO_DIR",
        [tools_root / "models" / "dinov2-giant"] if tools_root else [],
    )

    hy3d_runner = _pick_env_or(
        "GAMEASSET_HY3D_RUNNER",
        [
            standalone_dir / "run_hunyuan3d21_single.py",
            (tools_root / "prop_3d_pipeline" / "run_hunyuan3d21_single.py") if tools_root else Path(),
        ],
    )
    blender_script = _pick_env_or(
        "GAMEASSET_BLENDER_SCRIPT",
        [
            standalone_dir / "blender_prop_finish.py",
            (tools_root / "prop_3d_pipeline" / "blender_prop_finish.py") if tools_root else Path(),
        ],
    )
    showcase_dir = _pick_env_or(
        "GAMEASSET_3D_SHOWCASE_DIR",
        [tools_root / "outputs" / "oka_3d_prop_showcase"] if tools_root else [],
    )

    return {
        "tools_root": tools_root,
        "hy3d_py": hy3d_py,
        "blender_exe": blender_exe,
        "hy3d_model_dir": hy3d_model_dir,
        "dino_dir": dino_dir,
        "hy3d_runner": hy3d_runner,
        "blender_script": blender_script,
        "showcase_dir": showcase_dir,
    }


def _file_url(scope: str, rel_posix: str) -> str:
    return "/gameasset/prop3d/file?" + urlencode({
        "scope": scope,
        "rel": rel_posix,
        "t": str(int(time.time() * 1000)),
    })


def _load_font(size: int) -> ImageFont.ImageFont:
    for cand in (
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ):
        if Path(cand).is_file():
            try:
                return ImageFont.truetype(cand, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _fit_panel(img_path: Path, size: int = 512, bg: tuple[int, int, int] = (24, 32, 46)) -> Image.Image:
    im = Image.open(img_path).convert("RGBA")
    canvas = Image.new("RGBA", (size, size), (*bg, 255))
    im.thumbnail((size - 24, size - 24), Image.Resampling.LANCZOS)
    canvas.alpha_composite(im, ((size - im.width) // 2, (size - im.height) // 2))
    return canvas


def _compose_turnaround_sheet(out_sheet: Path, prop_name: str, ref_2d: Path, views_dir: Path) -> None:
    panels: list[tuple[str, Image.Image]] = []
    if ref_2d.is_file():
        panels.append(("01 2D CONCEPT", _fit_panel(ref_2d, 512, bg=(24, 32, 46))))
    for lbl, fname in (
        ("02 FRONT (3D)", "v_front.png"),
        ("03 HERO 3/4 (3D)", "v_hero.png"),
        ("04 SIDE (3D)", "v_side.png"),
        ("05 BACK (3D)", "v_back.png"),
    ):
        p = views_dir / fname
        if p.is_file():
            panels.append((lbl, Image.open(p).convert("RGBA").resize((512, 512), Image.Resampling.LANCZOS)))
    if not panels:
        return
    pw, ph, pad, head_h, foot_h = 512, 512, 16, 54, 36
    sheet = Image.new("RGBA", (pad + len(panels) * (pw + pad), head_h + ph + foot_h + pad), (12, 17, 26, 255))
    draw = ImageDraw.Draw(sheet)
    f_t = _load_font(18)
    f_l = _load_font(14)
    draw.text((pad, 16), f"3D PROP TURNAROUND · {prop_name}  (Hunyuan3D-2.1 x Blender 4.2 Plan C)", fill=(125, 211, 252, 255), font=f_t)
    for i, (lbl, im) in enumerate(panels):
        x = pad + i * (pw + pad)
        sheet.alpha_composite(im, (x, head_h))
        draw.text((x + 8, head_h + ph + 8), lbl, fill=(226, 232, 240, 255), font=f_l)
    sheet.convert("RGB").save(out_sheet, format="PNG")


def _compose_lod_sheet(out_sheet: Path, prop_name: str, lods_info: list[dict[str, Any]]) -> None:
    valid = [x for x in lods_info if x.get("preview_path") and Path(str(x["preview_path"])).is_file()]
    if not valid:
        return
    pw, pad, head_h, foot_h = 512, 18, 76, 68
    sheet = Image.new("RGBA", (pad + len(valid) * (pw + pad), head_h + pw + foot_h + pad), (11, 16, 25, 255))
    draw = ImageDraw.Draw(sheet)
    f_title = _load_font(22)
    f_sub = _load_font(14)
    f_lbl = _load_font(17)
    f_meta = _load_font(13)
    draw.text((pad, 14), f"方案 C 零破面多档 LOD 验收 · {prop_name}", fill=(125, 211, 252, 255), font=f_title)
    draw.text((pad, 44), "LOD0 焊点闭合+高模传法线 | LOD1-3 重展 UV + Cycles 高烘低切线法线贴图", fill=(148, 163, 184, 255), font=f_sub)
    usage_map = {"LOD0": "展示主模", "LOD1": "旗舰手游", "LOD2": "常规手游", "LOD3": "远景 SLG"}
    for idx, item in enumerate(valid):
        x = pad + idx * (pw + pad)
        im = _fit_panel(Path(str(item["preview_path"])), pw, bg=(20, 27, 39))
        border_col = (56, 189, 248, 255) if idx == 0 else (71, 85, 105, 255)
        draw.rectangle((x - 2, head_h - 2, x + pw + 1, head_h + pw + 1), outline=border_col, width=2)
        sheet.alpha_composite(im, (x, head_h))
        tier = str(item["tier"])
        tris = int(item.get("actual_tris", 0))
        verts = int(item.get("actual_verts", 0))
        kb = float(item.get("glb_bytes", 0)) / 1024.0
        sz_str = f"{kb/1024:.2f} MB" if kb >= 1024 else f"{kb:.0f} KB"
        open_e = item.get("topology", {}).get("open_boundary_edges", "-")
        draw.text((x + 6, head_h + pw + 8), f"{tier} · {usage_map.get(tier, 'Game LOD')}", fill=(241, 245, 249, 255), font=f_lbl)
        draw.text((x + 6, head_h + pw + 34), f"{tris:,} tris · {verts:,} verts · open={open_e} · {sz_str}", fill=(167, 243, 208, 255), font=f_meta)
    sheet.convert("RGB").save(out_sheet, format="PNG")


def _pil_to_comfy_tensor(path: Path) -> torch.Tensor:
    if not path.is_file():
        arr = np.zeros((1, 512, 512, 3), dtype=np.float32)
        return torch.from_numpy(arr)
    im = Image.open(path).convert("RGB")
    arr = np.asarray(im, dtype=np.float32) / 255.0
    return torch.from_numpy(arr[None, ...])


def _tensor_to_rgba_png(tensor: torch.Tensor, dest: Path) -> Path:
    """Save first frame of an upstream ComfyUI IMAGE tensor (RGB or RGBA) to PNG."""
    arr = tensor.detach().cpu().numpy()
    if arr.ndim == 4:
        arr = arr[0]
    arr = np.clip(arr * 255.0, 0, 255).astype(np.uint8)
    mode = "RGBA" if arr.shape[-1] == 4 else "RGB"
    dest.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr, mode=mode).save(dest, format="PNG")
    return dest


def _resolve_input_image_path(raw_path: str) -> Path | None:
    text = (raw_path or "").strip()
    if not text:
        return None
    direct = Path(text)
    if direct.is_file():
        return direct
    for getter in (folder_paths.get_input_directory, folder_paths.get_output_directory):
        try:
            base = Path(getter()).resolve()
            cand = (base / text.lstrip("/\\")).resolve()
            if cand.is_file() and cand.is_relative_to(base):
                return cand
        except Exception:
            pass
    return None


def _build_asset_payload(prop_dir: Path, scope: str, base_root: Path) -> dict[str, Any] | None:
    """Build a unified JSON descriptor for an archived 3D prop (for the in-node Three.js viewer)."""
    stats_p = prop_dir / "blender_stats.json"
    final_glb = prop_dir / "prop_final.glb"
    if not final_glb.is_file():
        return None
    stats = json.loads(stats_p.read_text(encoding="utf-8")) if stats_p.is_file() else {}
    hy_p = prop_dir / "hy3d_metrics.json"
    hy = json.loads(hy_p.read_text(encoding="utf-8")) if hy_p.is_file() else {}
    qc_p = prop_dir / "qwen4_qc_report.json"
    qc = json.loads(qc_p.read_text(encoding="utf-8")) if qc_p.is_file() else None

    def _rel_url(p: Path) -> str | None:
        if not p.is_file():
            return None
        try:
            rel = p.resolve().relative_to(base_root.resolve()).as_posix()
            return _file_url(scope, rel)
        except Exception:
            return None

    lods_out: list[dict[str, Any]] = []
    for item in stats.get("lods", []):
        gp = Path(str(item.get("glb_path", "")))
        if not gp.is_file():
            gp = prop_dir / "lods" / gp.name
        pp = Path(str(item.get("preview_path", "")))
        if not pp.is_file():
            pp = prop_dir / "_blender_views" / "lods" / f"{item.get('tier', 'LOD0')}.png"
        lods_out.append({
            "tier": item.get("tier", "LOD0"),
            "strategy": item.get("strategy", ""),
            "target_tris": item.get("target_tris"),
            "actual_tris": item.get("actual_tris"),
            "actual_verts": item.get("actual_verts"),
            "tex_size": item.get("tex_size"),
            "has_baked_normal_map": bool(item.get("has_baked_normal_map")),
            "glb_bytes": item.get("glb_bytes", gp.stat().st_size if gp.is_file() else 0),
            "glb_url": _rel_url(gp),
            "preview_url": _rel_url(pp),
            "topology": item.get("topology", {}),
        })

    if not lods_out:
        lods_out.append({
            "tier": "LOD0",
            "actual_tris": stats.get("final_tris", 0),
            "actual_verts": stats.get("final_verts", 0),
            "glb_bytes": final_glb.stat().st_size,
            "glb_url": _rel_url(final_glb),
            "preview_url": _rel_url(prop_dir / "prop_hero_render.png"),
            "topology": stats.get("topology_audit", {}).get("lod0", {}),
        })

    return {
        "id": prop_dir.name,
        "scope": scope,
        "output_dir": prop_dir.resolve().relative_to(base_root.resolve()).as_posix() if prop_dir.resolve().is_relative_to(base_root.resolve()) else prop_dir.name,
        "hero_url": _rel_url(prop_dir / "prop_hero_render.png"),
        "ref_url": _rel_url(prop_dir / "input_rgba.png"),
        "turnaround_url": _rel_url(prop_dir / "prop_render_sheet.png"),
        "lod_sheet_url": _rel_url(prop_dir / "prop_lod_sheet.png"),
        "final_glb_url": _rel_url(final_glb),
        "raw_tris": stats.get("raw_tris"),
        "final_tris": stats.get("final_tris"),
        "pipeline_version": stats.get("pipeline_version", "plan_c_hybrid_lod_bake_v1"),
        "topology_audit": stats.get("topology_audit", {}),
        "hy3d_metrics": hy,
        "vlm_qc": qc,
        "lods": lods_out,
        "mtime": final_glb.stat().st_mtime,
    }


def list_library_payload() -> dict[str, Any]:
    """Scan both ComfyUI output/GameAsset-Flow and optional local 3D_Tools showcase for 3D assets & 2D props."""
    rt = resolve_3d_runtime()
    assets_3d: list[dict[str, Any]] = []
    sources_2d: list[dict[str, Any]] = []

    out_root = Path(folder_paths.get_output_directory()).resolve()
    ga_root = out_root / CATEGORY

    # 1) Scan ComfyUI output/GameAsset-Flow for any generated 3D props
    if ga_root.is_dir():
        for glb in sorted(ga_root.rglob("prop_final.glb"), key=lambda p: p.stat().st_mtime, reverse=True):
            item = _build_asset_payload(glb.parent, "comfy_output", out_root)
            if item:
                assets_3d.append(item)

        # Scan generated 2D transparent props (e.g. from Prop Studio Pro)
        for png in sorted(ga_root.rglob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True):
            low = png.as_posix().lower()
            if any(skip in low for skip in ("_thumb", "_blender_views", "prop_hero_render", "prop_render_sheet", "prop_lod_sheet", "input_rgba")):
                continue
            if "/props/" in low or "\\props\\" in low:
                rel = png.relative_to(out_root).as_posix()
                sources_2d.append({
                    "name": png.stem.replace("_v01", ""),
                    "path": rel,
                    "scope": "comfy_output",
                    "url": _file_url("comfy_output", rel),
                })
                if len(sources_2d) >= 32:
                    break

    # 2) Also scan standalone 3D_Tools showcase directory if available
    showcase_dir = rt.get("showcase_dir")
    if showcase_dir and showcase_dir.is_dir():
        seen_ids = {x["id"] for x in assets_3d}
        for sub in sorted(showcase_dir.iterdir()):
            if not sub.is_dir() or sub.name in seen_ids:
                continue
            item = _build_asset_payload(sub, "showcase_3d", showcase_dir)
            if item:
                assets_3d.append(item)

    assets_3d.sort(key=lambda x: x.get("mtime", 0), reverse=True)
    return {
        "ok": True,
        "runtime_ready": bool(rt["hy3d_py"] and rt["blender_exe"] and rt["hy3d_runner"] and rt["blender_script"]),
        "assets_3d": assets_3d,
        "sources_2d": sources_2d,
    }


def resolve_scoped_file(scope: str, rel: str) -> Path:
    """Strictly sandbox-resolve a file requested by the ComfyUI 3D frontend."""
    clean_rel = (rel or "").strip().lstrip("/\\")
    if not clean_rel or ".." in Path(clean_rel).parts:
        raise ValueError("invalid relative path")
    if scope == "comfy_output":
        root = Path(folder_paths.get_output_directory()).resolve()
    elif scope == "comfy_input":
        root = Path(folder_paths.get_input_directory()).resolve()
    elif scope == "showcase_3d":
        rt = resolve_3d_runtime()
        if not rt["showcase_dir"]:
            raise ValueError("showcase_3d directory unavailable")
        root = rt["showcase_dir"].resolve()
    else:
        raise ValueError(f"unsupported scope: {scope}")

    target = (root / clean_rel).resolve()
    if not target.is_relative_to(root):
        raise ValueError("path escapes allowed root")
    if not target.is_file():
        raise FileNotFoundError(str(target))
    if target.suffix.lower() not in (".glb", ".png", ".jpg", ".jpeg", ".json"):
        raise ValueError("unsupported file extension")
    return target


def _free_comfy_vram() -> None:
    """Unload ComfyUI models cleanly before spawning Hunyuan3D-2.1 subprocess (prevents OOM in 2D->3D chain)."""
    try:
        import comfy.model_management as mm

        mm.unload_all_models()
        mm.soft_empty_cache()
    except Exception:
        pass
    gc.collect()
    if torch.cuda.is_available():
        try:
            torch.cuda.empty_cache()
        except Exception:
            pass


def _sanitize_name(name: str, fallback: str = "PROP_3D_001") -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch in "._-") else "_" for ch in (name or "").strip())
    return cleaned[:48].strip("._-") or fallback


class GameAssetProp3DStudio(io.ComfyNode):
    """Single-node One-Stop 2D -> 3D Multi-LOD Studio with embedded offline Three.js 360° viewport."""

    @classmethod
    def define_schema(cls):
        hidden_kwargs = {"hidden": [io.Hidden.unique_id]} if hasattr(io, "Hidden") else {}
        return io.Schema(
            node_id=cls.__name__,
            display_name="3D 道具工坊 Pro · GameAssetProp3DStudio",
            category=CATEGORY,
            description="一站式 2D→3D 多档 LOD 道具工坊（Hunyuan3D-2.1 + Blender 方案 C 闭合与高烘低法线 + 内嵌 Three.js 360° 视口）。支持直连上游 2D 节点或节点内独立选图/上传。",
            is_output_node=True,
            **hidden_kwargs,
            inputs=[
                io.Image.Input("source_image", optional=True),
                io.String.Input("input_image_path", default=""),
                io.String.Input("prop_name", default="PROP_3D_001"),
                io.String.Input("run_id", default="prop3d_studio_demo"),
                io.Int.Input("lod0_tris", default=16000, min=2000, max=40000, step=1000),
                io.String.Input("lod_tiers", default="16000,6000,2500,1000"),
                io.Int.Input("seed", default=42, min=0, max=2**31 - 1),
                io.Int.Input("steps", default=50, min=10, max=80),
                io.Combo.Input("octree_res", options=["256", "384"], default="384"),
                io.Boolean.Input("enable_vlm_qc", default=False),
                io.Boolean.Input("skip_existing", default=True),
            ],
            outputs=[
                io.Image.Output("hero_render"),
                io.Image.Output("turnaround_sheet"),
                io.Image.Output("lod_sheet"),
                io.String.Output("glb_path"),
                io.String.Output("output_dir"),
                io.String.Output("report_json"),
            ],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        return float("nan")

    @classmethod
    def execute(
        cls,
        source_image=None,
        input_image_path: str = "",
        prop_name: str = "PROP_3D_001",
        run_id: str = "prop3d_studio_demo",
        lod0_tris: int = 16000,
        lod_tiers: str = "16000,6000,2500,1000",
        seed: int = 42,
        steps: int = 50,
        octree_res: str = "384",
        enable_vlm_qc: bool = False,
        skip_existing: bool = True,
    ):
        node_id = getattr(cls.hidden, "unique_id", None) if hasattr(cls, "hidden") else None
        t0 = time.monotonic()

        rt = resolve_3d_runtime()
        missing = [k for k in ("hy3d_py", "blender_exe", "hy3d_runner", "blender_script") if not rt.get(k)]
        if missing:
            raise RuntimeError(
                f"3D 道具工坊运行环境缺失 {missing}。请设置环境变量 GAMEASSET_3D_ROOT 或将 3D_Tools 置于 ComfyUI 同级目录。"
            )

        safe_run = _sanitize_name(run_id, "prop3d_studio_demo")
        safe_prop = _sanitize_name(prop_name, "PROP_3D_001")
        out_root = Path(folder_paths.get_output_directory()).resolve()
        prop_dir = (out_root / CATEGORY / safe_run / safe_prop).resolve()
        if not prop_dir.is_relative_to(out_root):
            raise ValueError("Invalid run_id or prop_name path")
        prop_dir.mkdir(parents=True, exist_ok=True)
        rel_out_dir = prop_dir.relative_to(out_root).as_posix()

        # ---------------- STAGE 1: PREPARE 2D INPUT & FREE COMFY VRAM ----------------
        _emit(node_id, {
            "stage": 1, "status": "running", "progress": 8,
            "prop_name": safe_prop, "message": "准备 2D 原画并释放 ComfyUI 显存...",
        })

        input_rgba = prop_dir / "input_rgba.png"
        if source_image is not None:
            _tensor_to_rgba_png(source_image, input_rgba)
        else:
            src_file = _resolve_input_image_path(input_image_path)
            if src_file is None:
                raise ValueError("请连入上游 2D 图像（source_image），或在面板内拖拽上传 / 选择一件 2D 道具图。")
            im = Image.open(src_file)
            im.save(input_rgba, format="PNG")

        _free_comfy_vram()

        textured_obj = prop_dir / "hy3d_textured.obj"
        final_glb = prop_dir / "prop_final.glb"
        hero_png = prop_dir / "prop_hero_render.png"
        sheet_png = prop_dir / "prop_render_sheet.png"
        lod_sheet_png = prop_dir / "prop_lod_sheet.png"

        # ---------------- STAGE 2 & 3: HUNYUAN3D-2.1 SHAPE + 6-VIEW PBR ----------------
        if not (skip_existing and textured_obj.is_file()):
            _emit(node_id, {
                "stage": 2, "status": "running", "progress": 22,
                "prop_name": safe_prop, "message": "Hunyuan3D-2.1 正在重建 3D 几何结构...",
            })
            hy_cmd = [
                str(rt["hy3d_py"]),
                str(rt["hy3d_runner"]),
                "--image", str(input_rgba),
                "--out-dir", str(prop_dir),
                "--seed", str(int(seed)),
                "--steps", str(int(steps)),
                "--octree-res", str(octree_res),
            ]
            if rt.get("hy3d_model_dir"):
                hy_cmd.extend(["--model-dir", str(rt["hy3d_model_dir"])])
            if rt.get("dino_dir"):
                hy_cmd.extend(["--dino-dir", str(rt["dino_dir"])])

            proc = subprocess.Popen(
                hy_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            tail_lines: list[str] = []
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                tail_lines.append(line)
                if len(tail_lines) > 40:
                    tail_lines.pop(0)
                if "[2/2]" in line or "Texture Paint" in line or "Paint" in line:
                    _emit(node_id, {
                        "stage": 3, "status": "running", "progress": 54,
                        "prop_name": safe_prop, "message": "Hunyuan3D-2.1 正在烘焙 6 视角 PBR 贴图...",
                    })
            rc = proc.wait()
            if rc != 0 or not textured_obj.is_file():
                raise RuntimeError(f"Hunyuan3D-2.1 执行失败 (exit={rc}):\n" + "\n".join(tail_lines[-15:]))
        else:
            _emit(node_id, {
                "stage": 3, "status": "running", "progress": 58,
                "prop_name": safe_prop, "message": "复用已有 40k 高模，跳过神经重建...",
            })

        # ---------------- STAGE 4: BLENDER PLAN C HYBRID MULTI-LOD + NORMAL BAKE ----------------
        _emit(node_id, {
            "stage": 4, "status": "running", "progress": 72,
            "prop_name": safe_prop, "message": "Blender 方案 C：焊点闭合、四档渐进减面与高烘低法线贴图...",
        })
        bl_cmd = [
            str(rt["blender_exe"]),
            "--background",
            "--factory-startup",
            "--python", str(rt["blender_script"]),
            "--",
            "--input", str(textured_obj),
            "--out-glb", str(final_glb),
            "--out-hero", str(hero_png),
            "--out-sheet", str(sheet_png),
            "--name", safe_prop,
            "--ref-image", str(input_rgba),
            "--preserve-textures",
            "--max-tris", str(int(lod0_tris)),
            "--lods", str(lod_tiers),
            "--subtitle", "Hunyuan3D-2.1 x Blender 4.2 Plan C Watertight Multi-LOD",
        ]
        bl_res = subprocess.run(bl_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=360)
        if bl_res.returncode != 0 or not final_glb.is_file():
            raise RuntimeError(f"Blender 方案 C 失败 ({bl_res.returncode}):\n{bl_res.stdout[-1200:]}\n{bl_res.stderr[-1200:]}")

        stats_path = prop_dir / "blender_stats.json"
        blender_stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.is_file() else {}

        _compose_turnaround_sheet(sheet_png, safe_prop, input_rgba, prop_dir / "_blender_views")
        if blender_stats.get("lods"):
            _compose_lod_sheet(lod_sheet_png, safe_prop, blender_stats["lods"])

        # ---------------- STAGE 5: OPTIONAL LIGHTWEIGHT VLM QC & ARCHIVE ----------------
        _emit(node_id, {
            "stage": 5, "status": "running", "progress": 90,
            "prop_name": safe_prop, "message": "执行拓扑门禁核验与 360° 资产归档...",
        })

        qc_report: dict[str, Any] | None = None
        if enable_vlm_qc:
            try:
                standalone_dir = Path(__file__).resolve().parents[2] / "workflows" / "prop3d_standalone"
                if str(standalone_dir) not in sys.path:
                    sys.path.insert(0, str(standalone_dir))
                import prop2d_to_3d_hy3d as hy_pipe
                import prop2d_to_3d as q4_mod

                srv, prof = hy_pipe._ensure_vlm_server(prop_dir / "vlm_qc_server.log", vlm_key="qwen35_9b")
                try:
                    qc_report = hy_pipe._qwen4_visual_qc(input_rgba, sheet_png, safe_prop, model_alias=prof["alias"])
                    (prop_dir / "qwen4_qc_report.json").write_text(
                        json.dumps(qc_report, indent=2, ensure_ascii=False), encoding="utf-8"
                    )
                finally:
                    q4_mod._stop_server(srv)
            except Exception as err:
                qc_report = {"overall_score": None, "pass": None, "error": str(err)}

        asset_payload = _build_asset_payload(prop_dir, "comfy_output", out_root) or {}
        asset_payload["elapsed_sec"] = round(time.monotonic() - t0, 1)

        report_obj = {
            "prop_name": safe_prop,
            "run_id": safe_run,
            "output_dir": rel_out_dir,
            "elapsed_sec": asset_payload["elapsed_sec"],
            "topology_audit": blender_stats.get("topology_audit", {}),
            "lods": asset_payload.get("lods", []),
            "vlm_qc": qc_report,
        }
        report_json = json.dumps(report_obj, indent=2, ensure_ascii=False)
        (prop_dir / "route2_summary.json").write_text(report_json, encoding="utf-8")

        _emit(node_id, {
            "stage": 5,
            "status": "done",
            "progress": 100,
            "prop_name": safe_prop,
            "elapsed_sec": asset_payload["elapsed_sec"],
            "message": f"完成！4 档 LOD 零破面生成（耗时 {asset_payload['elapsed_sec']}s）",
            "asset": asset_payload,
        })

        return io.NodeOutput(
            _pil_to_comfy_tensor(hero_png),
            _pil_to_comfy_tensor(sheet_png),
            _pil_to_comfy_tensor(lod_sheet_png),
            str(final_glb),
            rel_out_dir,
            report_json,
            ui={"prop3d_asset": [asset_payload]},
        )
