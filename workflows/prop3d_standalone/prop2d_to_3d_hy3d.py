"""Route 2 Standalone 3D Prop Pipeline:
2D Prop Concept -> Hunyuan3D-2.1 (Shape + 6-View PBR Paint) -> Headless Blender 4.2.9 LTS
(Game-Budget Decimate + PBR GLB Pack + Cycles Studio Render) -> Local Qwen4-35B-A3B Visual QC
-> Side-by-Side Comparison Sheet vs Route 1 (Sculta v0.5.1).

Strictly sequential VRAM orchestration on RTX 5090 (32 GB):
  1. Hunyuan3D-2.1 subprocess exits completely before Qwen4-35B-A3B boots -> zero OOM.
  2. Zero ComfyUI dependency, 100% local offline weights.
"""

from __future__ import annotations

import argparse
import base64
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any
import urllib.request

from PIL import Image, ImageDraw, ImageFont


def _discover_tools_root() -> Path:
    env_root = os.environ.get("GAMEASSET_3D_ROOT", "").strip()
    if env_root:
        return Path(env_root).resolve()
    repo_root = Path(__file__).resolve().parents[2]
    for cand in (repo_root / "3D_Tools", repo_root.parent / "3D_Tools"):
        if cand.is_dir():
            return cand.resolve()
    return (repo_root / "3D_Tools").resolve()


TOOLS_ROOT = _discover_tools_root()
HY3D_PYTHON = Path(
    os.environ.get("GAMEASSET_HY3D_PYTHON", "").strip()
    or (TOOLS_ROOT / "hunyuan3d" / "Hunyuan3D2_WinPortable" / "python_standalone" / "python.exe")
)
HY3D_RUNNER = Path(__file__).resolve().parent / "run_hunyuan3d21_single.py"
BLENDER_EXE = Path(
    os.environ.get("GAMEASSET_BLENDER_EXE", "").strip()
    or (TOOLS_ROOT / "blender" / "blender-4.2.9-windows-x64" / "blender.exe")
)
BLENDER_SCRIPT = Path(__file__).resolve().parent / "blender_prop_finish.py"
LLAMA_SERVER_EXE = Path(
    os.environ.get("GAMEASSET_LLAMA_SERVER_EXE", "").strip()
    or (TOOLS_ROOT / "llama_cpp" / "llama-server.exe")
)
CUDA_CACHE_DIR = TOOLS_ROOT / "llama_cpp" / ".cuda_cache"

API_HOST = os.environ.get("GAMEASSET_VLM_HOST", "127.0.0.1")
API_PORT = int(os.environ.get("GAMEASSET_VLM_PORT", "8089"))
API_BASE = f"http://{API_HOST}:{API_PORT}"
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _http_json(url: str, payload: dict[str, Any] | None = None, timeout: float = 180.0) -> dict[str, Any]:
    if payload is None:
        req = urllib.request.Request(url, method="GET")
    else:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _server_healthy() -> bool:
    try:
        with _NO_PROXY_OPENER.open(f"{API_BASE}/health", timeout=2.0) as r:
            return r.status == 200 and "ok" in r.read().decode("utf-8", errors="ignore").lower()
    except Exception:
        return False


def _stop_server(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except Exception:
        proc.kill()
    fh = getattr(proc, "_log_fh", None)
    if fh is not None:
        fh.close()


def _encode_image_data_url(path: Path, max_side: int = 768, bg_rgb: tuple[int, int, int] = (232, 236, 242)) -> str:
    im = Image.open(path)
    if im.mode in ("RGBA", "LA") or "transparency" in im.info:
        rgba = im.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, (*bg_rgb, 255))
        canvas.alpha_composite(rgba)
        rgb = canvas.convert("RGB")
    else:
        rgb = im.convert("RGB")
    if max(rgb.size) > max_side:
        rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = BytesIO()
    rgb.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _strip_thinking(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()

VLM_PROFILES: dict[str, dict[str, Any]] = {
    "qwen35_9b": {
        "label": "Qwen3.5-9B",
        "alias": "qwen35-9b",
        "model": TOOLS_ROOT / "models" / "Qwen3.5-9B-GGUF" / "Qwen3.5-9B-Q4_K_M.gguf",
        "mmproj": TOOLS_ROOT / "models" / "Qwen3.5-9B-GGUF" / "mmproj-F16.gguf",
        "ctx": "8192",
    },
    "qwen4_35b": {
        "label": "Qwen4-35B-A3B",
        "alias": "qwen4-35b-a3b",
        "model": TOOLS_ROOT / "models" / "Qwen4-35B-A3B-GGUF" / "Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf",
        "mmproj": TOOLS_ROOT / "models" / "Qwen4-35B-A3B-GGUF" / "mmproj-F16.gguf",
        "ctx": "16384",
    },
}


def _ensure_vlm_server(log_file: Path, vlm_key: str = "qwen35_9b") -> tuple[subprocess.Popen | None, dict[str, Any]]:
    prof = VLM_PROFILES[vlm_key]
    if not prof["model"].is_file() or not prof["mmproj"].is_file():
        raise FileNotFoundError(f"VLM weights missing for {vlm_key}: {prof['model']} / {prof['mmproj']}")
    if _server_healthy():
        print(f"[{prof['label']}] Reusing running llama-server at {API_BASE}", flush=True)
        return None, prof
    CUDA_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["CUDA_CACHE_PATH"] = str(CUDA_CACHE_DIR)
    env["CUDA_CACHE_MAXSIZE"] = "2147483648"
    cmd = [
        str(LLAMA_SERVER_EXE),
        "-m", str(prof["model"]),
        "--mmproj", str(prof["mmproj"]),
        "--alias", prof["alias"],
        "--host", API_HOST,
        "--port", str(API_PORT),
        "-ngl", "999",
        "-c", prof["ctx"],
        "-b", "2048",
        "-ub", "512",
        "--parallel", "1",
        "-fa", "on",
        "--load-mode", "mmap",
        "--lazy-mode", "off",
        "--image-min-tokens", "1024",
        "--reasoning-budget", "0",
    ]
    print(f"[{prof['label']}] Starting local lightweight llama-server...", flush=True)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    fh = log_file.open("w", encoding="utf-8")
    proc = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, env=env)
    proc._log_fh = fh  # type: ignore[attr-defined]
    t0 = time.monotonic()
    while time.monotonic() - t0 < 180.0:
        if proc.poll() is not None:
            fh.close()
            tail = log_file.read_text(encoding="utf-8", errors="ignore")[-2000:]
            raise RuntimeError(f"llama-server exited early ({proc.returncode}):\n{tail}")
        if _server_healthy():
            print(f"[{prof['label']}] Ready in {time.monotonic() - t0:.1f}s", flush=True)
            return proc, prof
        time.sleep(0.5)
    proc.terminate()
    fh.close()
    raise TimeoutError(f"Timed out waiting for {prof['label']} llama-server")


def _load_font(size: int) -> ImageFont.ImageFont:
    for candidate in (
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ):
        if Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _qwen4_visual_qc(
    ref_png: Path,
    sheet_png: Path,
    prop_name: str,
    model_alias: str = "qwen35-9b",
) -> dict[str, Any]:
    """Use local multimodal VLM (default Qwen3.5-9B) to score 3D fidelity vs 2D concept across 4 angles."""
    ref_url = _encode_image_data_url(ref_png, max_side=640)
    sheet_url = _encode_image_data_url(sheet_png, max_side=1280)

    prompt = (
        f"You are a senior 3D game asset Technical Artist doing strict QA on a generated 3D game prop '{prop_name}'.\n"
        "Image 1 is the original 2D concept art (Western cartoon stylized game prop).\n"
        "Image 2 is the 3D render turnaround sheet (2D ref, Front, Hero 3/4, Side, Back) from Hunyuan3D-2.1 + Blender Cycles.\n"
        "Evaluate strictly and honestly. Return ONLY a JSON object with keys:\n"
        '{\n'
        '  "silhouette_score": <0-100 int>,\n'
        '  "pbr_texture_score": <0-100 int>,\n'
        '  "style_consistency_score": <0-100 int>,\n'
        '  "back_view_score": <0-100 int>,\n'
        '  "overall_score": <0-100 int>,\n'
        '  "pass": <true if overall_score >= 80 else false>,\n'
        '  "strengths": ["<short Chinese bullet>", "..."],\n'
        '  "issues": ["<short Chinese bullet>", "..."]\n'
        '}\n'
    )

    payload = {
        "model": model_alias,
        "temperature": 0.15,
        "max_tokens": 700,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": ref_url}},
                    {"type": "image_url", "image_url": {"url": sheet_url}},
                ],
            }
        ],
    }
    resp = _http_json(f"{API_BASE}/v1/chat/completions", payload, timeout=180.0)
    raw = resp["choices"][0]["message"]["content"]
    cleaned = _strip_thinking(raw)
    m = re.search(r"\{.*\}", cleaned, flags=re.S)
    if not m:
        return {"overall_score": 0, "pass": False, "model": model_alias, "raw": cleaned}
    res = json.loads(m.group(0))
    res["model"] = model_alias
    return res


def _fit_panel(img_path: Path, size: int = 560, bg: tuple[int, int, int] = (20, 27, 39)) -> Image.Image:
    im = Image.open(img_path).convert("RGBA")
    canvas = Image.new("RGBA", (size, size), (*bg, 255))
    im.thumbnail((size - 24, size - 24), Image.Resampling.LANCZOS)
    canvas.alpha_composite(im, ((size - im.width) // 2, (size - im.height) // 2))
    return canvas


def _compose_turnaround_sheet(
    out_sheet: Path,
    prop_name: str,
    ref_2d: Path,
    views_dir: Path,
    subtitle: str,
) -> None:
    """Compose clean 5-panel turnaround sheet (2D Ref + Front + Hero 3/4 + Side + Back) using PIL."""
    panel_specs = [
        ("01 2D CONCEPT", ref_2d),
        ("02 FRONT (3D)", views_dir / "v_front.png"),
        ("03 HERO 3/4 (3D)", views_dir / "v_hero.png"),
        ("04 SIDE (3D)", views_dir / "v_side.png"),
        ("05 BACK (3D)", views_dir / "v_back.png"),
    ]
    pw = 512
    pad = 16
    head_h = 56
    foot_h = 36
    panels = [(lbl, _fit_panel(p, pw, bg=(24, 32, 46))) for lbl, p in panel_specs if p.is_file()]
    sheet = Image.new("RGBA", (pad + len(panels) * (pw + pad), head_h + pw + foot_h + pad), (12, 17, 26, 255))
    draw = ImageDraw.Draw(sheet)
    f_head = _load_font(20)
    f_lbl = _load_font(16)
    draw.text((pad, 16), f"3D PROP TURNAROUND · {prop_name}  ({subtitle})", fill=(125, 211, 252, 255), font=f_head)
    for i, (lbl, im) in enumerate(panels):
        x = pad + i * (pw + pad)
        y = head_h
        sheet.alpha_composite(im, (x, y))
        draw.text((x + 8, y + pw + 8), lbl, fill=(226, 232, 240, 255), font=f_lbl)
    sheet.convert("RGB").save(out_sheet, format="PNG")


def _compose_lod_sheet(
    out_sheet: Path,
    prop_name: str,
    lods_info: list[dict[str, Any]],
) -> None:
    """Compose multi-tier LOD comparison strip (LOD0 16k -> LOD1 6k -> LOD2 2.5k -> LOD3 1k)."""
    valid = [x for x in lods_info if x.get("preview_path") and Path(str(x["preview_path"])).is_file()]
    if not valid:
        return
    pw = 512
    pad = 18
    head_h = 78
    foot_h = 68
    w = pad + len(valid) * (pw + pad)
    h = head_h + pw + foot_h + pad
    sheet = Image.new("RGBA", (w, h), (11, 16, 25, 255))
    draw = ImageDraw.Draw(sheet)
    f_title = _load_font(24)
    f_sub = _load_font(15)
    f_lbl = _load_font(18)
    f_meta = _load_font(14)

    draw.text((pad, 14), f"多档 LOD 自动减面与贴图分级验收 · {prop_name}", fill=(125, 211, 252, 255), font=f_title)
    draw.text(
        (pad, 46),
        "保留 LOD0 (16,000 tris / 2K 贴图) 展示高模，同步导出手游/远景多档低模 GLB（自动按档位缩放贴图与面数）",
        fill=(148, 163, 184, 255),
        font=f_sub,
    )

    tier_usage = {
        "LOD0": "PC / 展示主模",
        "LOD1": "中近景 / 旗舰手游",
        "LOD2": "常规手游道具",
        "LOD3": "远景 / 俯视角 SLG",
    }
    for idx, item in enumerate(valid):
        x = pad + idx * (pw + pad)
        y = head_h
        im = _fit_panel(Path(str(item["preview_path"])), pw, bg=(20, 27, 39))
        border_col = (56, 189, 248, 255) if idx == 0 else (71, 85, 105, 255)
        draw.rectangle((x - 2, y - 2, x + pw + 1, y + pw + 1), outline=border_col, width=2)
        sheet.alpha_composite(im, (x, y))
        tier = str(item["tier"])
        usage = tier_usage.get(tier, "Game LOD")
        tris = int(item["actual_tris"])
        verts = int(item["actual_verts"])
        tex_sz = int(item["tex_size"])
        kb = float(item["glb_bytes"]) / 1024.0
        sz_str = f"{kb/1024:.2f} MB" if kb >= 1024 else f"{kb:.0f} KB"
        draw.text((x + 6, y + pw + 8), f"{tier} · {usage}", fill=(241, 245, 249, 255), font=f_lbl)
        draw.text(
            (x + 6, y + pw + 34),
            f"{tris:,} tris · {verts:,} verts · {tex_sz}px PBR · {sz_str}",
            fill=(167, 243, 208, 255) if idx > 0 else (125, 211, 252, 255),
            font=f_meta,
        )
    sheet.convert("RGB").save(out_sheet, format="PNG")


def _compose_side_by_side(
    out_path: Path,
    prop_name: str,
    ref_2d: Path,
    sculta_hero: Path,
    hy3d_hero: Path,
    hy3d_back: Path,
    hy3d_metrics: dict[str, Any],
    blender_stats: dict[str, Any],
    qc_report: dict[str, Any],
) -> None:
    pw = 540
    pad = 20
    head_h = 84
    label_h = 56
    foot_h = 64

    panels = [
        ("01 2D 原画输入", "Krea2 欧卡 LoRA 道具原画", _fit_panel(ref_2d, pw)),
        ("02 路线 1：Sculta v0.5.1", "Qwen4 编写程序化几何 + Blender 材质", _fit_panel(sculta_hero, pw)),
        ("03 路线 2：Hunyuan3D-2.1 (正面 3/4)", "神经几何 + 6视角 PBR 贴图 + Blender", _fit_panel(hy3d_hero, pw)),
        ("04 路线 2：Hunyuan3D-2.1 (背面视角)", "360° 完整闭环 + PBR 金属/粗糙度", _fit_panel(hy3d_back, pw)),
    ]

    w = pad + len(panels) * (pw + pad)
    h = head_h + pw + label_h + foot_h + pad
    sheet = Image.new("RGBA", (w, h), (11, 16, 25, 255))
    draw = ImageDraw.Draw(sheet)

    f_title = _load_font(26)
    f_sub = _load_font(16)
    f_lbl = _load_font(19)
    f_desc = _load_font(14)

    draw.text((pad, 16), f"2D 道具 → 3D 资产双路线同图对照 · {prop_name}", fill=(125, 211, 252, 255), font=f_title)
    draw.text(
        (pad, 50),
        "同一张欧卡 2D 原画 · 零 ComfyUI 独立流水线 · 左侧路线 1 (Qwen4+Sculta) vs 右侧路线 2 (Hunyuan3D-2.1+Blender+Qwen4 质检)",
        fill=(148, 163, 184, 255),
        font=f_sub,
    )

    for idx, (title, desc, im) in enumerate(panels):
        x = pad + idx * (pw + pad)
        y = head_h
        # Subtle card border
        border_col = (56, 189, 248, 255) if idx >= 2 else (71, 85, 105, 255)
        draw.rectangle((x - 2, y - 2, x + pw + 1, y + pw + 1), outline=border_col, width=2)
        sheet.alpha_composite(im, (x, y))
        draw.text((x + 6, y + pw + 8), title, fill=(241, 245, 249, 255), font=f_lbl)
        draw.text((x + 6, y + pw + 34), desc, fill=(148, 163, 184, 255), font=f_desc)

    # Footer summary strip
    fy = head_h + pw + label_h + 10
    draw.rectangle((pad, fy, w - pad, fy + foot_h - 10), fill=(18, 26, 40, 255), outline=(51, 65, 85, 255), width=1)
    qc_score = qc_report.get("overall_score", "-")
    qc_pass = "PASS" if qc_report.get("pass") else "REVIEW"
    summary_line = (
        f"路线 2 实测数据 (RTX 5090)：几何 {hy3d_metrics.get('shape_sec', '-')}s + PBR贴图 {hy3d_metrics.get('paint_sec', '-')}s  |  "
        f"面数 {blender_stats.get('raw_tris', '-')} → {blender_stats.get('final_tris', '-')} tris (游戏预算)  |  "
        f"GLB {blender_stats.get('glb_bytes', 0)/1024/1024:.2f} MB  |  "
        f"Qwen4-35B-A3B 多视角质检：{qc_score}/100 ({qc_pass})"
    )
    draw.text((pad + 16, fy + 16), summary_line, fill=(167, 243, 208, 255), font=f_sub)

    sheet.convert("RGB").save(out_path, format="PNG")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True, help="2D prop PNG path")
    ap.add_argument("--out-dir", required=True, help="Output directory")
    ap.add_argument("--name", default="DXD_LANTERN_001")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--steps", type=int, default=50)
    ap.add_argument("--octree-res", type=int, default=384)
    ap.add_argument("--views", type=int, default=6)
    ap.add_argument("--paint-res", type=int, default=512)
    ap.add_argument("--tex-size", type=int, default=2048)
    ap.add_argument("--max-tris", type=int, default=16000)
    ap.add_argument("--lods", default="16000,6000,2500,1000", help="Comma-separated multi-tier LOD triangle budgets")
    ap.add_argument("--rotate-z", type=float, default=0.0)
    ap.add_argument("--compare-sculta", default="", help="Optional Route 1 Sculta prop_hero_render.png for side-by-side")
    ap.add_argument("--skip-hy3d", action="store_true", help="Reuse existing hy3d_textured.obj in out-dir")
    ap.add_argument("--skip-qc", action="store_true", help="Skip VLM visual QC")
    ap.add_argument("--vlm-backend", choices=list(VLM_PROFILES.keys()), default="qwen35_9b", help="Local VLM for visual QC")
    args = ap.parse_args()

    image_path = Path(args.image).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    t_all = time.monotonic()

    # ---------------- STEP 1: HUNYUAN3D-2.1 (STANDALONE SUBPROCESS) ----------------
    textured_obj = out_dir / "hy3d_textured.obj"
    if not (args.skip_hy3d and textured_obj.is_file()):
        hy_cmd = [
            str(HY3D_PYTHON),
            "-u",
            str(HY3D_RUNNER),
            "--image", str(image_path),
            "--out-dir", str(out_dir),
            "--seed", str(args.seed),
            "--steps", str(args.steps),
            "--octree-res", str(args.octree_res),
            "--views", str(args.views),
            "--paint-res", str(args.paint_res),
            "--tex-size", str(args.tex_size),
        ]
        print(f"[Route2] Step 1/3: Running Hunyuan3D-2.1 Shape + PBR Paint...", flush=True)
        subprocess.run(hy_cmd, check=True)
    else:
        print(f"[Route2] Step 1/3: Reusing existing {textured_obj}", flush=True)

    hy3d_metrics = json.loads((out_dir / "hy3d_metrics.json").read_text(encoding="utf-8"))

    # ---------------- STEP 2: BLENDER 4.2.9 LTS CLEANUP + GLB PACK + STUDIO RENDER ----------------
    final_glb = out_dir / "prop_final.glb"
    hero_png = out_dir / "prop_hero_render.png"
    sheet_png = out_dir / "prop_render_sheet.png"

    bl_cmd = [
        str(BLENDER_EXE),
        "--background",
        "--factory-startup",
        "--python", str(BLENDER_SCRIPT),
        "--",
        "--input", str(textured_obj),
        "--out-glb", str(final_glb),
        "--out-hero", str(hero_png),
        "--out-sheet", str(sheet_png),
        "--name", args.name,
        "--ref-image", str(image_path),
        "--preserve-textures",
        "--max-tris", str(args.max_tris),
        "--lods", str(args.lods),
        "--rotate-z", str(args.rotate_z),
        "--subtitle", f"Hunyuan3D-2.1 (Shape+PBR) x Blender 4.2 Cycles x {VLM_PROFILES[args.vlm_backend]['label']} QC",
    ]
    print(f"[Route2] Step 2/3: Running Headless Blender 4.2.9 (LODs={args.lods} + PBR GLB + Cycles)...", flush=True)
    subprocess.run(bl_cmd, check=True)
    blender_stats = json.loads((out_dir / "blender_stats.json").read_text(encoding="utf-8"))

    # Compose true 5-panel turnaround sheet using .venv PIL (Blender bundled Python lacks PIL)
    _compose_turnaround_sheet(
        out_sheet=sheet_png,
        prop_name=args.name,
        ref_2d=image_path,
        views_dir=out_dir / "_blender_views",
        subtitle=f"Hunyuan3D-2.1 (Shape+PBR) x Blender 4.2 Cycles x {VLM_PROFILES[args.vlm_backend]['label']} QC",
    )

    lod_sheet_png = None
    if blender_stats.get("lods"):
        lod_sheet_png = out_dir / "prop_lod_sheet.png"
        _compose_lod_sheet(lod_sheet_png, args.name, blender_stats["lods"])
        print(f"[Route2] Multi-LOD comparison sheet written -> {lod_sheet_png}", flush=True)

    # ---------------- STEP 3: LOCAL LIGHTWEIGHT VLM MULTIVIEW VISUAL QC ----------------
    qc_report: dict[str, Any] = {"overall_score": None, "pass": None, "skipped": True}
    if not args.skip_qc:
        vlm_label = VLM_PROFILES[args.vlm_backend]["label"]
        print(f"[Route2] Step 3/3: Booting {vlm_label} for 4-view visual QC (Hunyuan3D VRAM already freed)...", flush=True)
        srv, prof = _ensure_vlm_server(out_dir / "vlm_qc_server.log", vlm_key=args.vlm_backend)
        try:
            qc_report = _qwen4_visual_qc(image_path, sheet_png, args.name, model_alias=prof["alias"])
            (out_dir / "qwen4_qc_report.json").write_text(
                json.dumps(qc_report, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            print(
                f"[Route2] {vlm_label} Visual QC: overall={qc_report.get('overall_score')}/100 "
                f"(silhouette={qc_report.get('silhouette_score')}, pbr={qc_report.get('pbr_texture_score')}, "
                f"style={qc_report.get('style_consistency_score')}, back={qc_report.get('back_view_score')}) "
                f"pass={qc_report.get('pass')}",
                flush=True,
            )
        finally:
            _stop_server(srv)

    # ---------------- STEP 4: OPTIONAL SIDE-BY-SIDE COMPARISON SHEET ----------------
    comp_path = None
    if args.compare_sculta and Path(args.compare_sculta).is_file():
        hy3d_back = out_dir / "_blender_views" / "v_back.png"
        if not hy3d_back.is_file():
            hy3d_back = hero_png
        comp_path = out_dir / "sculta_vs_hunyuan3d_comparison.png"
        _compose_side_by_side(
            out_path=comp_path,
            prop_name=args.name,
            ref_2d=image_path,
            sculta_hero=Path(args.compare_sculta),
            hy3d_hero=hero_png,
            hy3d_back=hy3d_back,
            hy3d_metrics=hy3d_metrics,
            blender_stats=blender_stats,
            qc_report=qc_report,
        )
        print(f"[Route2] Comparison sheet written -> {comp_path}", flush=True)

    summary = {
        "route": "Route2_Hunyuan3D21_Blender_Qwen4QC",
        "prop_name": args.name,
        "total_wall_sec": round(time.monotonic() - t_all, 2),
        "hy3d_metrics": hy3d_metrics,
        "blender_stats": blender_stats,
        "qwen4_qc": qc_report,
        "outputs": {
            "final_glb": str(final_glb),
            "hero_render": str(hero_png),
            "render_sheet": str(sheet_png),
            "lod_sheet": str(lod_sheet_png) if lod_sheet_png else None,
            "comparison_sheet": str(comp_path) if comp_path else None,
        },
    }
    (out_dir / "route2_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[Route2] COMPLETE in {summary['total_wall_sec']}s -> {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
