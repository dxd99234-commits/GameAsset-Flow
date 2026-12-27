"""Batch Route 2 Pipeline: 2D OKA Props -> 3D Multi-LOD GLBs + Qwen4-35B-A3B QC + Portfolio Master Board.

Strictly sequential VRAM orchestration on RTX 5090 (32 GB):
  Phase A: Run Hunyuan3D-2.1 (Shape + 6-View PBR) + Blender 4.2.9 (LOD0..LOD3 + Cycles renders) for every prop.
           Each Hunyuan3D subprocess exits cleanly after finishing, guaranteeing zero VRAM leak.
  Phase B: Boot Qwen4-35B-A3B llama-server ONCE, run 5-view visual QC on all props in batch, then shut down.
  Phase C: Compose high-res Portfolio Master Showcase Board (2D inset + 3D Hero + Back inset + LOD & QC badges)
           and batch_manifest.json.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prop2d_to_3d_hy3d as r2  # noqa: E402

SOURCE_2D_ROOT = Path(
    os.environ.get("GAMEASSET_2D_PROPS_DIR", "").strip()
    or (Path(__file__).resolve().parents[2] / "outputs" / "prop_studio_demo" / "props")
)

DEFAULT_SHOWCASE_ITEMS: list[dict[str, str]] = [
    {"id": "DXD_HELM_001", "title": "维京牛角铁盔", "rarity": "精良", "image": str(SOURCE_2D_ROOT / "uncommon" / "DXD_HELM_001_v01.png")},
    {"id": "DXD_SHIELD_001", "title": "雄狮纹铁边圆盾", "rarity": "稀有", "image": str(SOURCE_2D_ROOT / "rare" / "DXD_SHIELD_001_v01.png")},
    {"id": "DXD_HAMMER_001", "title": "符文石战锤", "rarity": "稀有", "image": str(SOURCE_2D_ROOT / "rare" / "DXD_HAMMER_001_v01.png")},
    {"id": "KNIGHT_GAUNTLET_001", "title": "重甲铁拳护手", "rarity": "精良", "image": str(SOURCE_2D_ROOT / "uncommon" / "KNIGHT_GAUNTLET_001_v01.png")},
    {"id": "DXD_AXE_001", "title": "维京重刃战斧", "rarity": "稀有", "image": str(SOURCE_2D_ROOT / "rare" / "DXD_AXE_001_v01.png")},
    {"id": "DXD_BOOK_001", "title": "翡翠锁扣秘典", "rarity": "精良", "image": str(SOURCE_2D_ROOT / "uncommon" / "DXD_BOOK_001_v01.png")},
]

RARITY_COLORS: dict[str, tuple[int, int, int]] = {
    "普通": (148, 163, 184),
    "精良": (74, 222, 128),
    "稀有": (56, 189, 248),
    "史诗": (192, 132, 252),
    "传说": (251, 191, 36),
}


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    cands = (
        [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\arialbd.ttf"]
        if bold
        else [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"]
    )
    for c in cands:
        if Path(c).is_file():
            try:
                return ImageFont.truetype(c, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _fit_square(img_path: Path, size: int, bg: tuple[int, int, int] = (22, 30, 44), pad: int = 8) -> Image.Image:
    im = Image.open(img_path).convert("RGBA")
    canvas = Image.new("RGBA", (size, size), (*bg, 255))
    im.thumbnail((size - pad * 2, size - pad * 2), Image.Resampling.LANCZOS)
    canvas.alpha_composite(im, ((size - im.width) // 2, (size - im.height) // 2))
    return canvas


def _compose_portfolio_board(out_png: Path, entries: list[dict[str, Any]], vlm_label: str = "Qwen3.5-9B") -> None:
    cols = 3
    rows = (len(entries) + cols - 1) // cols
    card_w = 780
    card_h = 840
    gap = 28
    margin = 36
    head_h = 128
    foot_h = 72

    W = margin * 2 + cols * card_w + (cols - 1) * gap
    H = head_h + rows * card_h + (rows - 1) * gap + foot_h + margin

    board = Image.new("RGBA", (W, H), (10, 14, 22, 255))
    draw = ImageDraw.Draw(board)

    f_h1 = _load_font(36, bold=True)
    f_h2 = _load_font(18, bold=False)
    f_card_title = _load_font(24, bold=True)
    f_tag = _load_font(15, bold=True)
    f_meta = _load_font(16, bold=False)
    f_small = _load_font(13, bold=True)

    # Header
    draw.text(
        (margin, 24),
        "欧卡 2D 原画 → 3D 游戏资产自动生产管线 · 作品集总览展板",
        fill=(241, 245, 249, 255),
        font=f_h1,
    )
    draw.text(
        (margin, 74),
        f"零 ComfyUI 独立管线：Krea2 欧卡 LoRA 原画  →  Hunyuan3D-2.1 (几何 + 6视角 PBR)  →  Blender 4.2 多档 LOD 减面打包  →  {vlm_label} 轻量视觉质检",
        fill=(148, 163, 184, 255),
        font=f_h2,
    )
    draw.line((margin, head_h - 14, W - margin, head_h - 14), fill=(38, 52, 74, 255), width=2)

    pass_count = 0
    scores: list[int] = []
    total_hy3d_s = 0.0

    for idx, entry in enumerate(entries):
        r, c = divmod(idx, cols)
        cx = margin + c * (card_w + gap)
        cy = head_h + r * (card_h + gap)

        qc = entry.get("qwen4_qc") or {}
        score = int(qc.get("overall_score") or 0)
        passed = bool(qc.get("pass"))
        if passed:
            pass_count += 1
        scores.append(score)
        hy = entry.get("hy3d_metrics") or {}
        total_hy3d_s += float(hy.get("total_sec") or 0.0)
        bl = entry.get("blender_stats") or {}
        lods = bl.get("lods") or []

        rarity = entry.get("rarity", "稀有")
        r_col = RARITY_COLORS.get(rarity, (56, 189, 248))

        # Card container
        draw.rounded_rectangle(
            (cx, cy, cx + card_w, cy + card_h),
            radius=16,
            fill=(16, 23, 36, 255),
            outline=(45, 62, 88, 255),
            width=2,
        )

        # Hero 3D image area
        hero_size = 640
        hx = cx + (card_w - hero_size) // 2
        hy_pos = cy + 20
        hero_p = Path(entry["outputs"]["hero_render"])
        hero_im = _fit_square(hero_p, hero_size, bg=(20, 28, 42), pad=0)
        board.alpha_composite(hero_im, (hx, hy_pos))
        draw.rectangle((hx, hy_pos, hx + hero_size, hy_pos + hero_size), outline=(51, 68, 94, 255), width=2)

        # Inset 1: Original 2D concept (top-left)
        inset_sz = 166
        ix1, iy1 = hx + 12, hy_pos + 12
        ref_im = _fit_square(Path(entry["image"]), inset_sz, bg=(28, 37, 54), pad=10)
        board.alpha_composite(ref_im, (ix1, iy1))
        draw.rectangle((ix1, iy1, ix1 + inset_sz, iy1 + inset_sz), outline=(125, 211, 252, 255), width=2)
        draw.rectangle((ix1, iy1 + inset_sz - 24, ix1 + inset_sz, iy1 + inset_sz), fill=(10, 15, 25, 220))
        draw.text((ix1 + 8, iy1 + inset_sz - 21), "2D 原画输入", fill=(186, 230, 253, 255), font=f_small)

        # Inset 2: 3D Back view (bottom-right)
        back_p = Path(entry["out_dir"]) / "_blender_views" / "v_back.png"
        if back_p.is_file():
            ix2, iy2 = hx + hero_size - inset_sz - 12, hy_pos + hero_size - inset_sz - 12
            back_im = _fit_square(back_p, inset_sz, bg=(20, 28, 42), pad=0)
            board.alpha_composite(back_im, (ix2, iy2))
            draw.rectangle((ix2, iy2, ix2 + inset_sz, iy2 + inset_sz), outline=(94, 234, 212, 255), width=2)
            draw.rectangle((ix2, iy2 + inset_sz - 24, ix2 + inset_sz, iy2 + inset_sz), fill=(10, 15, 25, 220))
            draw.text((ix2 + 8, iy2 + inset_sz - 21), "3D 背面实拍", fill=(153, 246, 228, 255), font=f_small)

        # QC badge (top-right)
        badge_col = (16, 185, 129) if passed else (245, 158, 11)
        badge_txt = f"{vlm_label} QC  {score}/100  {'PASS' if passed else 'REVIEW'}"
        bx2 = hx + hero_size - 12
        bx1 = bx2 - 238
        by1 = hy_pos + 12
        draw.rounded_rectangle((bx1, by1, bx2, by1 + 32), radius=8, fill=(10, 18, 30, 235), outline=(*badge_col, 255), width=2)
        draw.text((bx1 + 12, by1 + 6), badge_txt, fill=(*badge_col, 255), font=f_tag)

        # Title + Rarity pill
        ty = hy_pos + hero_size + 16
        draw.text((hx, ty), f"{idx + 1:02d}  {entry['title']}", fill=(248, 250, 252, 255), font=f_card_title)
        draw.text((hx + 340, ty + 6), entry["id"], fill=(100, 116, 139, 255), font=f_meta)

        # Rarity badge on right
        rx2 = hx + hero_size
        rx1 = rx2 - 68
        draw.rounded_rectangle((rx1, ty + 2, rx2, ty + 30), radius=6, fill=(24, 34, 52, 255), outline=(*r_col, 255), width=2)
        draw.text((rx1 + 18, ty + 5), rarity, fill=(*r_col, 255), font=f_tag)

        # Telemetry line 1: Multi-LOD
        if lods:
            lod_txt = "  |  ".join(
                f"{l['tier']} {int(l['actual_tris'])//1000 if int(l['actual_tris'])>=1000 else int(l['actual_tris'])}"
                + ("k" if int(l["actual_tris"]) >= 1000 else "")
                + f" ({float(l['glb_bytes'])/1024:.0f}KB)"
                for l in lods
            )
        else:
            lod_txt = f"LOD0 {bl.get('final_tris', 16000):,} tris ({float(bl.get('glb_bytes', 0))/1024:.0f}KB)"
        draw.text((hx, ty + 42), f"多档 GLB：{lod_txt}", fill=(167, 243, 208, 255), font=f_meta)

        # Telemetry line 2: Timing + QC breakdown
        t_shape = hy.get("shape_sec", "-")
        t_paint = hy.get("paint_sec", "-")
        qc_detail = (
            f"几何 {t_shape}s + PBR贴图 {t_paint}s   ·   "
            f"质检：轮廓 {qc.get('silhouette_score','-')} / 贴图 {qc.get('pbr_texture_score','-')} / "
            f"风格 {qc.get('style_consistency_score','-')} / 背面 {qc.get('back_view_score','-')}"
        )
        draw.text((hx, ty + 72), qc_detail, fill=(148, 163, 184, 255), font=f_meta)

    # Footer summary bar
    fy = H - foot_h - 14
    draw.rounded_rectangle((margin, fy, W - margin, fy + 56), radius=10, fill=(16, 25, 40, 255), outline=(51, 68, 94, 255), width=1)
    avg_score = round(sum(scores) / max(len(scores), 1), 1)
    avg_hy = round(total_hy3d_s / max(len(entries), 1), 1)
    footer_txt = (
        f"批量实测统计（RTX 5090 · 100% 本地离线）：共 {len(entries)} 件 3D 道具 × 4 档 LOD = {len(entries)*4} 个引擎可用 GLB   |   "
        f"单件平均建模+PBR {avg_hy}s   |   {vlm_label} 轻量质检通过率 {pass_count}/{len(entries)}（均分 {avg_score}/100）"
    )
    draw.text((margin + 20, fy + 16), footer_txt, fill=(125, 211, 252, 255), font=f_h2)

    board.convert("RGB").save(out_png, format="PNG")


def _compose_lod_overview(out_png: Path, entries: list[dict[str, Any]]) -> None:
    """Stack all 6 props' turnaround sheets into one crisp full-set turnaround wall."""
    sheets = []
    for e in entries:
        sp = Path(e["outputs"]["render_sheet"])
        if sp.is_file():
            sheets.append(Image.open(sp).convert("RGB"))
    if not sheets:
        return
    w = max(im.width for im in sheets)
    gap = 12
    total_h = sum(im.height for im in sheets) + gap * (len(sheets) - 1)
    wall = Image.new("RGB", (w, total_h), (10, 14, 22))
    y = 0
    for im in sheets:
        wall.paste(im, (0, y))
        y += im.height + gap
    wall.save(out_png, format="PNG")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--out-root",
        default=os.environ.get("GAMEASSET_3D_SHOWCASE_DIR", str(r2.TOOLS_ROOT / "outputs" / "oka_3d_prop_showcase")),
    )
    ap.add_argument("--lods", default="16000,6000,2500,1000")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--vlm-backend", choices=list(r2.VLM_PROFILES.keys()), default="qwen35_9b")
    ap.add_argument("--phase-a-only", action="store_true", help="Only run Hunyuan3D + Blender Multi-LOD (skip VLM QC)")
    ap.add_argument("--qc-only", action="store_true", help="Skip Phase A if prop_final.glb already exists; run VLM QC + boards")
    args = ap.parse_args()

    out_root = Path(args.out_root).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    vlm_label = r2.VLM_PROFILES[args.vlm_backend]["label"]
    t_batch = time.monotonic()

    prepared: list[dict[str, Any]] = []

    # ---------------- PHASE A: HUNYUAN3D-2.1 + BLENDER MULTI-LOD FOR ALL PROPS ----------------
    for idx, item in enumerate(DEFAULT_SHOWCASE_ITEMS, 1):
        pid = item["id"]
        img_p = Path(item["image"])
        prop_dir = out_root / pid
        prop_dir.mkdir(parents=True, exist_ok=True)
        print(f"\n================ [Phase A {idx}/{len(DEFAULT_SHOWCASE_ITEMS)}] {pid} ({item['title']}) ================", flush=True)

        reuse_dir = Path(item["reuse_dir"]) if item.get("reuse_dir") else None
        if args.qc_only and (prop_dir / "prop_final.glb").is_file() and (prop_dir / "blender_stats.json").is_file():
            print(f"[Batch] Reusing completed Phase A output in {prop_dir}", flush=True)
        elif reuse_dir and (reuse_dir / "prop_final.glb").is_file() and (reuse_dir / "lods").is_dir():
            print(f"[Batch] Reusing verified output from {reuse_dir}", flush=True)
            shutil.copytree(reuse_dir, prop_dir, dirs_exist_ok=True)
            # Re-stamp turnaround sheet header cleanly with current VLM label
            r2._compose_turnaround_sheet(
                out_sheet=prop_dir / "prop_render_sheet.png",
                prop_name=pid,
                ref_2d=img_p,
                views_dir=prop_dir / "_blender_views",
                subtitle=f"Hunyuan3D-2.1 (Shape+PBR) x Blender 4.2 Cycles x {vlm_label} QC",
            )
        else:
            cmd = [
                sys.executable,
                "-u",
                str(Path(__file__).resolve().parent / "prop2d_to_3d_hy3d.py"),
                "--image", str(img_p),
                "--out-dir", str(prop_dir),
                "--name", pid,
                "--seed", str(args.seed),
                "--max-tris", "16000",
                "--lods", args.lods,
                "--vlm-backend", args.vlm_backend,
                "--skip-qc",
            ]
            subprocess.run(cmd, check=True)

        hy_metrics = json.loads((prop_dir / "hy3d_metrics.json").read_text(encoding="utf-8"))
        bl_stats = json.loads((prop_dir / "blender_stats.json").read_text(encoding="utf-8"))
        prepared.append(
            {
                "id": pid,
                "title": item["title"],
                "rarity": item["rarity"],
                "image": str(img_p),
                "out_dir": str(prop_dir),
                "hy3d_metrics": hy_metrics,
                "blender_stats": bl_stats,
                "outputs": {
                    "final_glb": str(prop_dir / "prop_final.glb"),
                    "hero_render": str(prop_dir / "prop_hero_render.png"),
                    "render_sheet": str(prop_dir / "prop_render_sheet.png"),
                    "lod_sheet": str(prop_dir / "prop_lod_sheet.png"),
                },
            }
        )

    if args.phase_a_only:
        print(f"\n[Batch] Phase A COMPLETE ({len(prepared)} props) in {time.monotonic() - t_batch:.1f}s -> {out_root}", flush=True)
        return 0

    # ---------------- PHASE B: SINGLE-BOOT BATCH LIGHTWEIGHT VLM MULTIVIEW QC ----------------
    print(f"\n================ [Phase B] Single-Boot {vlm_label} Visual QC ({len(prepared)} props) ================", flush=True)
    srv, prof = r2._ensure_vlm_server(out_root / f"_{args.vlm_backend}_batch_qc.log", vlm_key=args.vlm_backend)
    try:
        for entry in prepared:
            prop_dir = Path(entry["out_dir"])
            qc_file = prop_dir / "qwen4_qc_report.json"
            qc_res = r2._qwen4_visual_qc(
                Path(entry["image"]),
                Path(entry["outputs"]["render_sheet"]),
                entry["id"],
                model_alias=prof["alias"],
            )
            qc_file.write_text(json.dumps(qc_res, indent=2, ensure_ascii=False), encoding="utf-8")
            entry["qwen4_qc"] = qc_res
            print(
                f"[Batch QC] {entry['id']} ({entry['title']}): overall={qc_res.get('overall_score')}/100 "
                f"(sil={qc_res.get('silhouette_score')}, pbr={qc_res.get('pbr_texture_score')}, "
                f"style={qc_res.get('style_consistency_score')}, back={qc_res.get('back_view_score')}) "
                f"pass={qc_res.get('pass')}",
                flush=True,
            )
            sum_p = prop_dir / "route2_summary.json"
            if sum_p.is_file():
                s_obj = json.loads(sum_p.read_text(encoding="utf-8"))
                s_obj["qwen4_qc"] = qc_res
                sum_p.write_text(json.dumps(s_obj, indent=2, ensure_ascii=False), encoding="utf-8")
    finally:
        r2._stop_server(srv)

    # ---------------- PHASE C: COMPOSE PORTFOLIO MASTER SHOWCASE BOARDS ----------------
    board_png = out_root / "oka_3d_prop_portfolio_board.png"
    wall_png = out_root / "oka_3d_prop_turnaround_wall.png"
    _compose_portfolio_board(board_png, prepared, vlm_label=vlm_label)
    _compose_lod_overview(wall_png, prepared)

    manifest = {
        "pipeline": f"Route2_Hunyuan3D21_BlenderMultiLOD_{args.vlm_backend}BatchQC",
        "vlm_qc_model": vlm_label,
        "total_props": len(prepared),
        "total_glbs_exported": sum(len((e["blender_stats"].get("lods") or [])) for e in prepared),
        "batch_wall_sec": round(time.monotonic() - t_batch, 2),
        "portfolio_board": str(board_png),
        "turnaround_wall": str(wall_png),
        "items": prepared,
    }
    (out_root / "batch_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[Batch] ALL {len(prepared)} PROPS COMPLETE in {manifest['batch_wall_sec']}s -> {board_png}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
