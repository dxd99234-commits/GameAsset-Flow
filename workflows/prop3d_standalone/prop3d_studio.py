"""Zero-ComfyUI Standalone 3D Prop Studio Workbench (Backend + 360° Three.js Multi-LOD Viewer).

Integrates the entire verified Route 2 workflow into one unified local web studio:
  2D Prop PNG (or 2D Prop Studio output folder)
    -> Hunyuan3D-2.1 (Shape + 6-View PBR Paint, 100% offline)
    -> Blender 4.2.9 LTS (Multi-LOD 16k/6k/2.5k/1k GLB Export + Cycles Turnaround)
    -> Qwen3.5-9B (Lightweight Multimodal 5-View Visual QC)
    -> Interactive 360° Three.js LOD Viewer + Auto-Updated Portfolio Board

Usage:
  python prop3d_studio.py --port 8095 --open-browser
"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from typing import Any
from urllib.parse import unquote, urlparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import webbrowser

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
WEB_DIR = SCRIPT_DIR / "web"

sys.path.insert(0, str(SCRIPT_DIR))
import batch_prop2d_to_3d_hy3d as batch_mod  # noqa: E402
import prop2d_to_3d_hy3d as r2_mod  # noqa: E402

SHOWCASE_DIR = Path(
    os.environ.get("GAMEASSET_3D_SHOWCASE_DIR", "").strip()
    or (r2_mod.TOOLS_ROOT / "outputs" / "oka_3d_prop_showcase")
)
SOURCE_2D_DIR = Path(
    os.environ.get("GAMEASSET_2D_PROPS_DIR", "").strip()
    or (REPO_ROOT / "outputs" / "prop_studio_demo" / "props")
)
UPLOAD_DIR = SHOWCASE_DIR / "_uploaded_2d"

TITLE_MAP = {item["id"]: (item["title"], item["rarity"]) for item in batch_mod.DEFAULT_SHOWCASE_ITEMS}


class JobManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.state: dict[str, Any] = {
            "running": False,
            "prop_id": "",
            "prop_title": "",
            "stage_idx": 0,
            "stage_label": "空闲",
            "progress": 0,
            "started_at": 0.0,
            "elapsed_s": 0.0,
            "error": "",
            "logs": [],
            "last_completed_id": "",
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            snap = dict(self.state)
            if snap["running"] and snap["started_at"] > 0:
                snap["elapsed_s"] = round(time.time() - snap["started_at"], 1)
            snap["logs"] = list(self.state["logs"][-40:])
            return snap

    def _update(self, **kwargs: Any) -> None:
        with self._lock:
            self.state.update(kwargs)

    def _append_log(self, line: str) -> None:
        clean = line.rstrip()
        if not clean:
            return
        with self._lock:
            self.state["logs"].append(clean)
            if len(self.state["logs"]) > 200:
                self.state["logs"] = self.state["logs"][-120:]
            # Infer live stage progress from stdout markers
            low = clean.lower()
            if "[1/2] loading shape" in low or "[1/2] generating 3d shape" in low:
                self.state["stage_idx"] = 1
                self.state["stage_label"] = "01 · Hunyuan3D-2.1 几何生成中..."
                self.state["progress"] = max(self.state["progress"], 14)
            elif "[1/2] shape done" in low:
                self.state["stage_idx"] = 2
                self.state["stage_label"] = "02 · 几何完成，加载 6 视角 PBR 贴图模型..."
                self.state["progress"] = max(self.state["progress"], 42)
            elif "[2/2] painting 6-view pbr" in low:
                self.state["stage_idx"] = 2
                self.state["stage_label"] = "02 · Hunyuan3D-2.1 6 视角 PBR 贴图烘焙中..."
                self.state["progress"] = max(self.state["progress"], 56)
            elif "step 2/3: running headless blender" in low:
                self.state["stage_idx"] = 3
                self.state["stage_label"] = "03 · Blender 4.2 多档 LOD 减面与棚拍渲染..."
                self.state["progress"] = max(self.state["progress"], 76)
            elif "blender_finish_ok" in low:
                self.state["stage_idx"] = 4
                self.state["stage_label"] = "04 · 启动轻量 Qwen3.5-9B 多视角视觉质检..."
                self.state["progress"] = max(self.state["progress"], 88)
            elif "visual qc:" in low:
                self.state["progress"] = max(self.state["progress"], 96)

    def start_single(
        self,
        *,
        image_path: Path,
        prop_id: str,
        prop_title: str,
        rarity: str,
        lods: str,
        vlm_backend: str = "qwen35_9b",
    ) -> tuple[bool, str]:
        with self._lock:
            if self.state["running"]:
                return False, f"当前已有任务正在运行：{self.state['prop_id']}"
            self.state = {
                "running": True,
                "prop_id": prop_id,
                "prop_title": prop_title or prop_id,
                "stage_idx": 1,
                "stage_label": "01 · 初始化 Hunyuan3D-2.1 推理管线...",
                "progress": 6,
                "started_at": time.time(),
                "elapsed_s": 0.0,
                "error": "",
                "logs": [f"[Studio] 启动 3D 生产任务: {prop_id} ({prop_title}) | LODs={lods}"],
                "last_completed_id": self.state.get("last_completed_id", ""),
            }

        def _worker() -> None:
            out_dir = SHOWCASE_DIR / prop_id
            out_dir.mkdir(parents=True, exist_ok=True)
            # Save display metadata for custom props
            meta_p = out_dir / "studio_meta.json"
            meta_p.write_text(
                json.dumps(
                    {"id": prop_id, "title": prop_title or prop_id, "rarity": rarity or "稀有", "source_image": str(image_path)},
                    indent=2,
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            cmd = [
                sys.executable,
                "-u",
                str(SCRIPT_DIR / "prop2d_to_3d_hy3d.py"),
                "--image", str(image_path),
                "--out-dir", str(out_dir),
                "--name", prop_id,
                "--max-tris", "16000",
                "--lods", lods,
                "--vlm-backend", vlm_backend,
            ]
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                assert proc.stdout is not None
                for line in proc.stdout:
                    self._append_log(line)
                rc = proc.wait()
                if rc != 0:
                    self._update(
                        running=False,
                        stage_label="任务失败",
                        error=f"进程退出码 {rc}，请查看日志详情",
                    )
                    return
                # Refresh portfolio master board with all completed props
                self._append_log("[Studio] 刷新作品集总览展板...")
                try:
                    _rebuild_boards_from_disk()
                except Exception as exc:
                    self._append_log(f"[Studio] 展板刷新提示: {exc}")
                self._update(
                    running=False,
                    stage_idx=4,
                    stage_label="全部完成",
                    progress=100,
                    elapsed_s=round(time.time() - self.state["started_at"], 1),
                    last_completed_id=prop_id,
                )
            except Exception as exc:
                self._update(running=False, stage_label="异常中断", error=str(exc))

        threading.Thread(target=_worker, daemon=True).start()
        return True, "任务已启动"


JOBS = JobManager()


def _scan_catalog() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not SHOWCASE_DIR.is_dir():
        return items

    order_index = {item["id"]: i for i, item in enumerate(batch_mod.DEFAULT_SHOWCASE_ITEMS)}
    dirs = [d for d in SHOWCASE_DIR.iterdir() if d.is_dir() and not d.name.startswith("_")]
    dirs.sort(key=lambda d: (order_index.get(d.name, 999), d.name))

    for d in dirs:
        if not (d / "prop_final.glb").is_file():
            continue
        pid = d.name
        title, rarity = TITLE_MAP.get(pid, (pid, "稀有"))
        src_img = ""

        meta_p = d / "studio_meta.json"
        if meta_p.is_file():
            try:
                m = json.loads(meta_p.read_text(encoding="utf-8"))
                title = m.get("title") or title
                rarity = m.get("rarity") or rarity
                src_img = m.get("source_image") or ""
            except Exception:
                pass

        hy_metrics: dict[str, Any] = {}
        if (d / "hy3d_metrics.json").is_file():
            hy_metrics = json.loads((d / "hy3d_metrics.json").read_text(encoding="utf-8"))
            if not src_img:
                src_img = str(hy_metrics.get("image") or "")

        bl_stats: dict[str, Any] = {}
        if (d / "blender_stats.json").is_file():
            bl_stats = json.loads((d / "blender_stats.json").read_text(encoding="utf-8"))

        qc_report: dict[str, Any] = {}
        if (d / "qwen4_qc_report.json").is_file():
            qc_report = json.loads((d / "qwen4_qc_report.json").read_text(encoding="utf-8"))

        lods_out: list[dict[str, Any]] = []
        lods_dir = d / "lods"
        raw_lods = bl_stats.get("lods") or []
        if raw_lods and lods_dir.is_dir():
            for l_entry in raw_lods:
                fname = Path(str(l_entry.get("glb_path", ""))).name
                actual_p = lods_dir / fname
                if actual_p.is_file():
                    lods_out.append(
                        {
                            "tier": l_entry.get("tier", "LOD0"),
                            "actual_tris": int(l_entry.get("actual_tris") or 0),
                            "actual_verts": int(l_entry.get("actual_verts") or 0),
                            "tex_size": int(l_entry.get("tex_size") or 2048),
                            "glb_bytes": actual_p.stat().st_size,
                            "url": f"/files/{pid}/lods/{fname}",
                            "filename": fname,
                        }
                    )
        if not lods_out:
            lods_out.append(
                {
                    "tier": "LOD0",
                    "actual_tris": int(bl_stats.get("final_tris") or 16000),
                    "actual_verts": int(bl_stats.get("final_verts") or 0),
                    "tex_size": 2048,
                    "glb_bytes": (d / "prop_final.glb").stat().st_size,
                    "url": f"/files/{pid}/prop_final.glb",
                    "filename": "prop_final.glb",
                }
            )

        # Ensure input_rgba.png is available for fast 2D reference display
        ref_url = f"/files/{pid}/input_rgba.png" if (d / "input_rgba.png").is_file() else ""
        if not ref_url and (d / "_blender_views" / "v_ref2d.png").is_file():
            ref_url = f"/files/{pid}/_blender_views/v_ref2d.png"

        items.append(
            {
                "id": pid,
                "title": title,
                "rarity": rarity,
                "source_image": src_img,
                "ref_url": ref_url,
                "hero_url": f"/files/{pid}/prop_hero_render.png" if (d / "prop_hero_render.png").is_file() else "",
                "turnaround_url": f"/files/{pid}/prop_render_sheet.png" if (d / "prop_render_sheet.png").is_file() else "",
                "lod_sheet_url": f"/files/{pid}/prop_lod_sheet.png" if (d / "prop_lod_sheet.png").is_file() else "",
                "back_url": f"/files/{pid}/_blender_views/v_back.png" if (d / "_blender_views" / "v_back.png").is_file() else "",
                "lods": lods_out,
                "hy3d_metrics": hy_metrics,
                "qc": qc_report,
            }
        )
    return items


def _rebuild_boards_from_disk() -> None:
    catalog = _scan_catalog()
    if not catalog:
        return
    entries = []
    for c in catalog:
        d = SHOWCASE_DIR / c["id"]
        src_p = Path(c["source_image"]) if c["source_image"] and Path(c["source_image"]).is_file() else (d / "input_rgba.png")
        bl_stats = json.loads((d / "blender_stats.json").read_text(encoding="utf-8")) if (d / "blender_stats.json").is_file() else {}
        entries.append(
            {
                "id": c["id"],
                "title": c["title"],
                "rarity": c["rarity"],
                "image": str(src_p),
                "out_dir": str(d),
                "hy3d_metrics": c["hy3d_metrics"],
                "blender_stats": bl_stats,
                "qwen4_qc": c["qc"],
                "outputs": {
                    "final_glb": str(d / "prop_final.glb"),
                    "hero_render": str(d / "prop_hero_render.png"),
                    "render_sheet": str(d / "prop_render_sheet.png"),
                    "lod_sheet": str(d / "prop_lod_sheet.png"),
                },
            }
        )
    batch_mod._compose_portfolio_board(SHOWCASE_DIR / "oka_3d_prop_portfolio_board.png", entries, vlm_label="Qwen3.5-9B")
    batch_mod._compose_lod_overview(SHOWCASE_DIR / "oka_3d_prop_turnaround_wall.png", entries)


def _scan_source_2d_props() -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    if not SOURCE_2D_DIR.is_dir():
        return results
    rarity_cn = {"common": "普通", "uncommon": "精良", "rare": "稀有", "epic": "史诗", "legendary": "传说"}
    for png in sorted(SOURCE_2D_DIR.rglob("*_v01.png")):
        if "_thumb" in str(png):
            continue
        rel = png.relative_to(SOURCE_2D_DIR).as_posix()
        pid = png.stem.replace("_v01", "")
        r_key = png.parent.name.lower()
        title, rarity = TITLE_MAP.get(pid, (pid, rarity_cn.get(r_key, "稀有")))
        results.append(
            {
                "id": pid,
                "title": title,
                "rarity": rarity,
                "rel": rel,
                "path": str(png),
                "preview_url": f"/src2d/{rel}",
                "has_3d": (SHOWCASE_DIR / pid / "prop_final.glb").is_file(),
            }
        )
    return results


def _safe_resolve(root: Path, rel_path: str) -> Path | None:
    try:
        cand = (root / rel_path).resolve()
        if root.resolve() in cand.parents or cand == root.resolve():
            return cand
    except Exception:
        pass
    return None


class StudioHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return  # Keep terminal clean

    def _send_json(self, obj: Any, status: int = 200) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, path: Path, force_mime: str | None = None) -> None:
        if not path.is_file():
            self.send_error(404, "File not found")
            return
        ext = path.suffix.lower()
        mime = force_mime or {
            ".html": "text/html; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".glb": "model/gltf-binary",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".json": "application/json; charset=utf-8",
        }.get(ext) or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        p = unquote(parsed.path)

        if p in ("/", "/index.html"):
            return self._send_file(WEB_DIR / "index.html", "text/html; charset=utf-8")
        if p.startswith("/vendor/"):
            target = _safe_resolve(WEB_DIR / "vendor", p[len("/vendor/"):])
            return self._send_file(target) if target else self.send_error(403)
        if p.startswith("/files/"):
            target = _safe_resolve(SHOWCASE_DIR, p[len("/files/"):])
            return self._send_file(target) if target else self.send_error(403)
        if p.startswith("/src2d/"):
            target = _safe_resolve(SOURCE_2D_DIR, p[len("/src2d/"):])
            return self._send_file(target) if target else self.send_error(403)
        if p == "/api/catalog":
            catalog = _scan_catalog()
            return self._send_json(
                {
                    "items": catalog,
                    "board_url": "/files/oka_3d_prop_portfolio_board.png"
                    if (SHOWCASE_DIR / "oka_3d_prop_portfolio_board.png").is_file()
                    else "",
                    "wall_url": "/files/oka_3d_prop_turnaround_wall.png"
                    if (SHOWCASE_DIR / "oka_3d_prop_turnaround_wall.png").is_file()
                    else "",
                    "total_glbs": sum(len(x["lods"]) for x in catalog),
                }
            )
        if p == "/api/source-props":
            return self._send_json({"items": _scan_source_2d_props()})
        if p == "/api/job":
            return self._send_json(JOBS.snapshot())

        self.send_error(404, "Not found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        p = unquote(parsed.path)
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(body.decode("utf-8"))
        except Exception:
            return self._send_json({"ok": False, "error": "Invalid JSON"}, status=400)

        if p == "/api/generate":
            lods = str(payload.get("lods") or "16000,6000,2500,1000").strip()
            prop_title = str(payload.get("title") or "").strip()
            rarity = str(payload.get("rarity") or "稀有").strip()

            img_path: Path | None = None
            raw_id = str(payload.get("id") or "").strip()

            if payload.get("upload_b64"):
                UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
                b64 = str(payload["upload_b64"])
                if "," in b64:
                    b64 = b64.split(",", 1)[1]
                safe_id = re.sub(r"[^A-Za-z0-9_\-]", "_", raw_id or f"PROP_{int(time.time())}")
                img_path = UPLOAD_DIR / f"{safe_id}.png"
                img_path.write_bytes(base64.b64decode(b64))
                raw_id = safe_id
            elif payload.get("source_path"):
                cand = Path(str(payload["source_path"]))
                if cand.is_file():
                    img_path = cand
                    if not raw_id:
                        raw_id = cand.stem.replace("_v01", "")
            if img_path is None or not img_path.is_file():
                return self._send_json({"ok": False, "error": "找不到输入的 2D 图片"}, status=400)

            prop_id = re.sub(r"[^A-Za-z0-9_\-]", "_", raw_id) or f"PROP_{int(time.time())}"
            ok, msg = JOBS.start_single(
                image_path=img_path,
                prop_id=prop_id,
                prop_title=prop_title or prop_id,
                rarity=rarity,
                lods=lods,
            )
            return self._send_json({"ok": ok, "message": msg, "prop_id": prop_id}, status=200 if ok else 409)

        self.send_error(404, "Not found")


def main() -> int:
    ap = argparse.ArgumentParser(description="Standalone 3D Prop Studio Workbench (Zero ComfyUI)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8095)
    ap.add_argument("--open-browser", action="store_true")
    args = ap.parse_args()

    url = f"http://{args.host}:{args.port}"
    server = ThreadingHTTPServer((args.host, args.port), StudioHandler)
    print(f"[3D Prop Studio] Running at {url} (Zero ComfyUI · 100% Offline)", flush=True)
    if args.open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[3D Prop Studio] Shutting down...", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
