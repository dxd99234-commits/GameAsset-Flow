/**
 * GameAsset-Flow · Character Studio Pro (Single-Pipeline 0-Cut 2D Flexible Rigging UI)
 * Theme: Glacier Platinum × Deep Space Obsidian (matching Prop Studio Pro)
 * Pipeline:
 *   3D Clay Pose Guide -> Qwen3-VL Prompt/QC -> Normal-Proportion 3/4 Character ->
 *   0-Cut Single-Mesh Harmonic Weights + 2D Dual-Quaternion Skinning (Spine 4.2 + DragonBones 5.5 + PSD)
 */

import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const STYLE_ID = "gameasset-char-studio-glacier-v1";
const EVENT_PROGRESS = "gameasset.character_studio.progress";

const CHAR_STUDIO_CSS = `
.gcs-root {
    --gcs-bg: #080b11;
    --gcs-panel: #111827;
    --gcs-card: #141c2c;
    --gcs-border: rgba(186, 210, 240, 0.13);
    --gcs-border-soft: rgba(186, 210, 240, 0.08);
    --gcs-border-hi: rgba(56, 189, 248, 0.55);
    --gcs-text: #f4f7fb;
    --gcs-sub: #94a3b8;
    --gcs-muted: #64748b;
    --gcs-cyan: #38bdf8;
    --gcs-indigo: #818cf8;
    --gcs-emerald: #34d399;
    --gcs-amber: #fbbf24;
    --gcs-rose: #fb7185;
    --gcs-font: "Inter", "Microsoft YaHei UI", "PingFang SC", system-ui, sans-serif;
    --gcs-mono: "JetBrains Mono", "Cascadia Code", Consolas, monospace;

    position: relative;
    width: 100%;
    height: 100%;
    box-sizing: border-box;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    font-family: var(--gcs-font);
    color: var(--gcs-text);
    background:
        radial-gradient(ellipse 65% 42% at 14% 0%, rgba(56, 189, 248, 0.14), transparent 62%),
        radial-gradient(ellipse 50% 35% at 88% 0%, rgba(129, 140, 248, 0.12), transparent 60%),
        linear-gradient(180deg, #0b101a 0%, #070a10 100%);
    border: 1px solid var(--gcs-border);
    border-radius: 16px;
    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.65), inset 0 1px 0 rgba(255, 255, 255, 0.06);
    user-select: none;
}
.gcs-root *, .gcs-root *::before, .gcs-root *::after { box-sizing: border-box; }
.gcs-root [hidden] { display: none !important; }

/* Header */
.gcs-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
    padding: 13px 18px 11px;
    border-bottom: 1px solid var(--gcs-border-soft);
    background: linear-gradient(180deg, rgba(255, 255, 255, 0.025), transparent);
    flex-shrink: 0;
}
.gcs-brand { display: flex; align-items: center; gap: 12px; min-width: 0; }
.gcs-emblem {
    width: 40px; height: 40px; border-radius: 11px;
    display: grid; place-items: center;
    background: linear-gradient(145deg, rgba(56, 189, 248, 0.22), rgba(129, 140, 248, 0.18));
    border: 1px solid rgba(56, 189, 248, 0.42);
    color: #7dd3fc;
    box-shadow: 0 0 20px rgba(56, 189, 248, 0.16);
    flex-shrink: 0;
}
.gcs-eyebrow {
    font-size: 9.5px; font-weight: 700; letter-spacing: 0.14em;
    text-transform: uppercase; color: #7dd3fc; line-height: 1.1;
}
.gcs-title-row { display: flex; align-items: baseline; gap: 8px; margin-top: 2px; }
.gcs-title { font-size: 17px; font-weight: 700; letter-spacing: -0.01em; color: var(--gcs-text); }
.gcs-subtitle { font-size: 11.5px; color: var(--gcs-sub); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.gcs-header-right { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
.gcs-skill-pill {
    display: inline-flex; align-items: center; gap: 5px;
    padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 600;
    color: #bae6fd; background: rgba(56, 189, 248, 0.11);
    border: 1px solid rgba(56, 189, 248, 0.32);
}
.gcs-skill-pill.muted { color: var(--gcs-sub); background: rgba(148, 163, 184, 0.08); border-color: var(--gcs-border-soft); }
.gcs-status-pill {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 5px 11px; border-radius: 999px; font-size: 11.5px; font-weight: 600;
    background: rgba(148, 163, 184, 0.1); border: 1px solid var(--gcs-border); color: var(--gcs-text);
}
.gcs-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--gcs-sub); }
.gcs-status-pill.running { background: rgba(56, 189, 248, 0.14); border-color: rgba(56, 189, 248, 0.45); color: #e0f2fe; }
.gcs-status-pill.running .gcs-dot { background: var(--gcs-cyan); box-shadow: 0 0 10px var(--gcs-cyan); animation: gcsPulse 1.2s ease-in-out infinite; }
.gcs-status-pill.done { background: rgba(52, 211, 153, 0.13); border-color: rgba(52, 211, 153, 0.4); color: #a7f3d0; }
.gcs-status-pill.done .gcs-dot { background: var(--gcs-emerald); }
.gcs-status-pill.warn { background: rgba(251, 191, 36, 0.14); border-color: rgba(251, 191, 36, 0.42); color: #fde68a; }
.gcs-status-pill.warn .gcs-dot { background: var(--gcs-amber); }
@keyframes gcsPulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.4; } }

/* Body */
.gcs-main {
    flex: 1 1 auto; min-height: 0; min-width: 0;
    display: grid; grid-template-columns: 382px minmax(0, 1fr); overflow: hidden;
}
.gcs-left {
    display: flex; flex-direction: column; gap: 7px;
    padding: 10px 14px; border-right: 1px solid var(--gcs-border-soft);
    background: rgba(9, 13, 21, 0.55); overflow-y: auto;
}
.gcs-right {
    display: flex; flex-direction: column; min-height: 0; min-width: 0;
    overflow: hidden; background: rgba(6, 9, 15, 0.35);
}
.gcs-left::-webkit-scrollbar, .gcs-gallery-wrap::-webkit-scrollbar, .gcs-detail-scroll::-webkit-scrollbar { width: 6px; }
.gcs-left::-webkit-scrollbar-thumb, .gcs-gallery-wrap::-webkit-scrollbar-thumb, .gcs-detail-scroll::-webkit-scrollbar-thumb { background: rgba(148, 163, 184, 0.22); border-radius: 99px; }

.gcs-sec { display: flex; flex-direction: column; gap: 6px; }
.gcs-sec-head { display: flex; align-items: center; justify-content: space-between; font-size: 11.5px; color: var(--gcs-sub); }
.gcs-sec-head b { color: var(--gcs-text); font-weight: 600; margin-left: 4px; }
.gcs-hint { font-size: 10.5px; color: var(--gcs-muted); }

/* Mode bar */
.gcs-seg-3 {
    display: grid; grid-template-columns: 1.15fr 1fr 1fr; gap: 4px; padding: 3px;
    border-radius: 10px; background: rgba(15, 23, 42, 0.88); border: 1px solid var(--gcs-border-soft);
}
.gcs-seg-2 {
    display: grid; grid-template-columns: 1fr 1fr; gap: 4px; padding: 3px;
    border-radius: 9px; background: rgba(15, 23, 42, 0.82); border: 1px solid var(--gcs-border-soft);
}
.gcs-seg-btn {
    border: 1px solid transparent; border-radius: 7px; background: transparent;
    color: var(--gcs-sub); font-size: 11.5px; font-weight: 600; padding: 6px 6px; cursor: pointer;
    transition: all 0.15s ease;
}
.gcs-seg-btn.active {
    background: linear-gradient(180deg, rgba(56, 189, 248, 0.2), rgba(56, 189, 248, 0.08));
    border-color: rgba(56, 189, 248, 0.45); color: #e0f2fe;
}

.gcs-box {
    display: flex; flex-direction: column; gap: 7px; padding: 9px 10px;
    border-radius: 9px; background: var(--gcs-panel); border: 1px solid var(--gcs-border-soft);
}
.gcs-dropzone {
    display: flex; flex-direction: column; gap: 7px; padding: 10px 11px;
    border-radius: 9px; background: rgba(17, 24, 39, 0.82);
    border: 1px dashed rgba(148, 163, 184, 0.28); transition: all 0.15s ease;
}
.gcs-dropzone.dragover { border-color: var(--gcs-cyan); background: rgba(56, 189, 248, 0.1); }
.gcs-file-name { font-size: 11.5px; font-weight: 600; color: var(--gcs-text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.gcs-input, .gcs-textarea, .gcs-select {
    width: 100%; border-radius: 8px; border: 1px solid var(--gcs-border);
    background: rgba(8, 12, 20, 0.92); color: var(--gcs-text);
    font-family: var(--gcs-font); font-size: 12px; padding: 6px 9px; outline: none;
}
.gcs-input:focus, .gcs-textarea:focus, .gcs-select:focus { border-color: var(--gcs-cyan); box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.15); }
.gcs-textarea { resize: vertical; min-height: 52px; line-height: 1.42; }
.gcs-select option { background: #0d1320; color: #f4f7fb; }

.gcs-style-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
.gcs-style-card {
    text-align: left; padding: 6px 9px; border-radius: 8px;
    border: 1px solid var(--gcs-border-soft); background: rgba(15, 22, 36, 0.8);
    color: var(--gcs-sub); cursor: pointer;
}
.gcs-style-card strong { display: block; font-size: 11.5px; color: var(--gcs-text); }
.gcs-style-card span { display: block; font-size: 10px; color: var(--gcs-muted); margin-top: 1px; }
.gcs-style-card.active {
    border-color: rgba(56, 189, 248, 0.55);
    background: linear-gradient(135deg, rgba(56, 189, 248, 0.15), rgba(129, 140, 248, 0.08));
}
.gcs-style-card.active strong { color: #e0f2fe; }

.gcs-row { display: flex; align-items: center; gap: 7px; }
.gcs-between { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.gcs-chips { display: flex; flex-wrap: wrap; gap: 5px; }
.gcs-chip {
    border: 1px solid var(--gcs-border-soft); background: rgba(20, 28, 44, 0.85);
    color: var(--gcs-sub); border-radius: 7px; padding: 4px 8px;
    font-size: 11px; font-weight: 600; cursor: pointer;
}
.gcs-chip.active { background: rgba(56, 189, 248, 0.18); border-color: rgba(56, 189, 248, 0.52); color: #e0f2fe; }

.gcs-switch { display: inline-flex; align-items: center; gap: 6px; font-size: 11.5px; color: var(--gcs-text); cursor: pointer; }
.gcs-switch input {
    appearance: none; width: 30px; height: 17px; border-radius: 99px;
    background: #1e293b; border: 1px solid var(--gcs-border); position: relative; cursor: pointer; flex-shrink: 0;
}
.gcs-switch input::after {
    content: ""; position: absolute; top: 2px; left: 2px; width: 11px; height: 11px;
    border-radius: 50%; background: #cbd5e1; transition: transform 0.16s ease;
}
.gcs-switch input:checked { background: rgba(56, 189, 248, 0.35); border-color: var(--gcs-cyan); }
.gcs-switch input:checked::after { transform: translateX(13px); background: #e0f2fe; }
.gcs-range-row { display: flex; align-items: center; gap: 8px; font-size: 11px; color: var(--gcs-sub); }
.gcs-range-row input[type="range"] { flex: 1; accent-color: var(--gcs-cyan); cursor: pointer; }
.gcs-range-val { min-width: 34px; text-align: right; font-family: var(--gcs-mono); font-size: 11.5px; color: #bae6fd; }

.gcs-cta {
    width: 100%; border: none; border-radius: 11px; padding: 10px 14px;
    font-size: 13px; font-weight: 700; color: #06121f;
    background: linear-gradient(135deg, #38bdf8 0%, #60a5fa 52%, #818cf8 100%);
    box-shadow: 0 10px 26px -8px rgba(56, 189, 248, 0.55), inset 0 1px 0 rgba(255, 255, 255, 0.45);
    cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 8px;
    transition: transform 0.14s ease, filter 0.14s ease;
}
.gcs-cta:hover { filter: brightness(1.07); transform: translateY(-1px); }
.gcs-cta.running { background: linear-gradient(135deg, #1d4ed8 0%, #0284c7 50%, #38bdf8 100%); color: #f0f9ff; }
.gcs-btn-ghost {
    border: 1px solid var(--gcs-border); background: rgba(20, 28, 44, 0.85); color: var(--gcs-text);
    border-radius: 8px; padding: 4px 9px; font-size: 11px; font-weight: 600; cursor: pointer;
    display: inline-flex; align-items: center; gap: 5px;
}
.gcs-btn-ghost:hover { border-color: var(--gcs-border-hi); background: rgba(56, 189, 248, 0.12); color: #e0f2fe; }
.gcs-btn-open {
    border: 1px solid rgba(56, 189, 248, 0.4);
    background: linear-gradient(135deg, rgba(56, 189, 248, 0.18), rgba(129, 140, 248, 0.14));
    color: #e0f2fe; border-radius: 8px; padding: 5px 12px; font-size: 11.5px; font-weight: 600;
    cursor: pointer; display: inline-flex; align-items: center; gap: 6px; text-decoration: none;
}
.gcs-btn-open:hover { border-color: var(--gcs-cyan); background: rgba(56, 189, 248, 0.25); }

.gcs-adv-toggle {
    display: flex; align-items: center; justify-content: space-between; width: 100%;
    border: 1px solid var(--gcs-border-soft); background: rgba(15, 22, 36, 0.65);
    color: var(--gcs-sub); border-radius: 8px; padding: 6px 10px; font-size: 11px; font-weight: 600; cursor: pointer;
}
.gcs-adv-drawer {
    display: flex; flex-direction: column; gap: 7px; padding: 9px;
    border-radius: 9px; background: rgba(10, 15, 26, 0.9); border: 1px solid var(--gcs-border-soft);
}
.gcs-grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 7px; }
.gcs-field { display: flex; flex-direction: column; gap: 3px; }
.gcs-field > span { font-size: 10.5px; color: var(--gcs-sub); }

/* Right Top: 5-Stage Live Pipeline Monitor */
.gcs-pipeline {
    padding: 12px 16px 10px; border-bottom: 1px solid var(--gcs-border-soft);
    background: linear-gradient(180deg, rgba(17, 24, 39, 0.72), rgba(10, 14, 23, 0.45));
    flex-shrink: 0;
}
.gcs-stages { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 6px; }
.gcs-stage {
    min-width: 0; padding: 7px 8px; border-radius: 9px;
    border: 1px solid var(--gcs-border-soft); background: rgba(15, 22, 36, 0.65);
    display: flex; flex-direction: column; gap: 2px; transition: all 0.2s ease;
}
.gcs-stage-num { font-family: var(--gcs-mono); font-size: 9.5px; font-weight: 700; color: var(--gcs-muted); display: flex; justify-content: space-between; }
.gcs-stage-name { font-size: 11.5px; font-weight: 600; color: var(--gcs-sub); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.gcs-stage.active { border-color: rgba(56, 189, 248, 0.68); background: linear-gradient(135deg, rgba(56, 189, 248, 0.18), rgba(129, 140, 248, 0.1)); box-shadow: 0 0 18px -4px rgba(56, 189, 248, 0.45); }
.gcs-stage.active .gcs-stage-num { color: #7dd3fc; }
.gcs-stage.active .gcs-stage-name { color: #f0f9ff; }
.gcs-stage.done { border-color: rgba(52, 211, 153, 0.36); background: rgba(52, 211, 153, 0.08); }
.gcs-stage.done .gcs-stage-num { color: var(--gcs-emerald); }
.gcs-stage.done .gcs-stage-name { color: #d1fae5; }
.gcs-stage.retry { border-color: rgba(251, 191, 36, 0.65); background: rgba(251, 191, 36, 0.14); }
.gcs-stage.retry .gcs-stage-num { color: var(--gcs-amber); }
.gcs-stage.retry .gcs-stage-name { color: #fef3c7; }

.gcs-prog-track { margin-top: 8px; height: 4px; border-radius: 99px; background: rgba(148, 163, 184, 0.14); overflow: hidden; }
.gcs-prog-fill { height: 100%; width: 0%; border-radius: 99px; background: linear-gradient(90deg, #38bdf8, #60a5fa, #818cf8); box-shadow: 0 0 12px rgba(56, 189, 248, 0.7); transition: width 0.28s ease; }
.gcs-ticker { margin-top: 6px; display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 11.5px; color: #cbd5e1; }
.gcs-ticker-msg { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

/* Right Main: 2x2 Engineering Showcase Gallery */
.gcs-gallery-wrap { flex: 1 1 auto; min-height: 0; display: flex; flex-direction: column; overflow: hidden; padding: 10px 14px; }
.gcs-gallery-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; font-size: 11.5px; color: var(--gcs-sub); flex-shrink: 0; }
.gcs-gallery-head b { color: var(--gcs-text); }
.gcs-batch-bar {
    display: flex; align-items: center; gap: 6px; overflow-x: auto;
    padding: 0 0 8px; margin-bottom: 2px; flex-shrink: 0;
}
.gcs-batch-bar::-webkit-scrollbar { height: 4px; }
.gcs-batch-bar::-webkit-scrollbar-thumb { background: rgba(148, 163, 184, 0.25); border-radius: 99px; }
.gcs-batch-pill {
    display: inline-flex; align-items: center; gap: 5px; flex-shrink: 0;
    padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 600;
    border: 1px solid var(--gcs-border-soft); background: rgba(15, 22, 36, 0.85);
    color: var(--gcs-sub); cursor: pointer; transition: all 0.14s ease;
}
.gcs-batch-pill:hover { border-color: rgba(56, 189, 248, 0.45); color: var(--gcs-text); }
.gcs-batch-pill.selected {
    background: linear-gradient(135deg, rgba(56, 189, 248, 0.22), rgba(129, 140, 248, 0.14));
    border-color: var(--gcs-cyan); color: #f0f9ff;
}
.gcs-batch-pill.done { border-color: rgba(52, 211, 153, 0.35); color: #a7f3d0; }
.gcs-batch-pill.done.selected { border-color: var(--gcs-cyan); color: #f0f9ff; }
.gcs-batch-pill.running { border-color: rgba(56, 189, 248, 0.6); color: #bae6fd; }
.gcs-batch-pill.review { border-color: rgba(251, 191, 36, 0.5); color: #fde68a; }
.gcs-gallery { flex: 1 1 auto; min-height: 0; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: repeat(2, minmax(0, 1fr)); gap: 10px; }
.gcs-card {
    min-height: 0; display: flex; flex-direction: column; border-radius: 12px;
    border: 1px solid var(--gcs-border-soft); background: var(--gcs-card);
    overflow: hidden; cursor: pointer; text-align: left; padding: 0; color: var(--gcs-text);
    transition: transform 0.15s ease, border-color 0.15s ease;
}
.gcs-card:hover { transform: translateY(-2px); border-color: rgba(56, 189, 248, 0.48); }
.gcs-card.active { border-color: var(--gcs-cyan); box-shadow: 0 0 18px -6px rgba(56, 189, 248, 0.45); }
.gcs-card.retrying { border-color: rgba(251, 191, 36, 0.65); }
.gcs-card.review { border-color: rgba(251, 113, 133, 0.55); }
.gcs-card.disabled { opacity: 0.48; cursor: default; }
.gcs-card-stage {
    position: relative; flex: 1 1 auto; min-height: 0; width: 100%;
    display: grid; place-items: center;
    background-color: #0e1420;
    background-image:
        linear-gradient(45deg, rgba(255, 255, 255, 0.035) 25%, transparent 25%),
        linear-gradient(-45deg, rgba(255, 255, 255, 0.035) 25%, transparent 25%),
        linear-gradient(45deg, transparent 75%, rgba(255, 255, 255, 0.035) 75%),
        linear-gradient(-45deg, transparent 75%, rgba(255, 255, 255, 0.035) 75%);
    background-size: 16px 16px; background-position: 0 0, 0 8px, 8px -8px, -8px 0;
    overflow: hidden;
}
.gcs-card-stage img { position: absolute; inset: 6px 8px 28px 8px; width: calc(100% - 16px); height: calc(100% - 34px); object-fit: contain; filter: drop-shadow(0 6px 14px rgba(0, 0, 0, 0.42)); }
.gcs-card-empty { display: flex; flex-direction: column; align-items: center; gap: 5px; color: var(--gcs-muted); font-size: 11px; padding: 12px; text-align: center; }
.gcs-badge {
    position: absolute; bottom: 7px; left: 7px; right: 7px;
    padding: 3px 8px; border-radius: 6px; font-size: 10.5px; font-weight: 600;
    backdrop-filter: blur(8px); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.gcs-badge.ok { background: rgba(6, 78, 59, 0.8); color: #a7f3d0; border: 1px solid rgba(52, 211, 153, 0.38); }
.gcs-badge.retry { background: rgba(120, 53, 15, 0.85); color: #fde68a; border: 1px solid rgba(251, 191, 36, 0.48); }
.gcs-badge.fail { background: rgba(136, 19, 55, 0.84); color: #fecdd3; border: 1px solid rgba(251, 113, 133, 0.48); }
.gcs-badge.idle { background: rgba(30, 41, 59, 0.82); color: #cbd5e1; border: 1px solid rgba(148, 163, 184, 0.25); }
.gcs-anim-tabs {
    position: absolute; top: 6px; right: 7px; z-index: 4;
    display: inline-flex; gap: 3px; padding: 2px; border-radius: 7px;
    background: rgba(8, 11, 17, 0.86); border: 1px solid rgba(186, 210, 240, 0.2);
    backdrop-filter: blur(8px);
}
.gcs-anim-tab {
    border: none; border-radius: 5px; padding: 2px 7px; font-size: 10px; font-weight: 700;
    background: transparent; color: #94a3b8; cursor: pointer; transition: all 0.14s ease;
}
.gcs-anim-tab:hover { color: #f4f7fb; }
.gcs-anim-tab.active {
    background: linear-gradient(135deg, #38bdf8, #818cf8); color: #06121f;
}
.gcs-card-foot {
    padding: 7px 10px; display: flex; align-items: center; justify-content: space-between; gap: 6px;
    background: rgba(11, 16, 26, 0.92); border-top: 1px solid var(--gcs-border-soft);
}
.gcs-card-title { font-size: 12px; font-weight: 600; color: var(--gcs-text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.gcs-card-meta { font-family: var(--gcs-mono); font-size: 10px; color: var(--gcs-muted); flex-shrink: 0; }

/* Footer */
.gcs-footer {
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    padding: 9px 16px; border-top: 1px solid var(--gcs-border-soft);
    background: rgba(8, 11, 17, 0.92); font-size: 11.5px; color: var(--gcs-sub); flex-shrink: 0;
}
.gcs-footer-right { display: flex; align-items: center; gap: 10px; }
.gcs-engine-tag { font-family: var(--gcs-mono); font-size: 10.5px; color: var(--gcs-muted); }

/* Detail Overlay */
.gcs-detail {
    position: absolute; inset: 0; z-index: 30; background: rgba(7, 10, 16, 0.96);
    backdrop-filter: blur(14px); display: flex; flex-direction: column; padding: 16px 18px; gap: 12px;
}
.gcs-detail-body { flex: 1 1 auto; min-height: 0; display: grid; grid-template-columns: 1.2fr 1fr; gap: 16px; }
.gcs-detail-art {
    border-radius: 12px; border: 1px solid var(--gcs-border); display: grid; place-items: center;
    background-color: #0e1420;
    background-image:
        linear-gradient(45deg, rgba(255, 255, 255, 0.04) 25%, transparent 25%),
        linear-gradient(-45deg, rgba(255, 255, 255, 0.04) 25%, transparent 25%),
        linear-gradient(45deg, transparent 75%, rgba(255, 255, 255, 0.04) 75%),
        linear-gradient(-45deg, transparent 75%, rgba(255, 255, 255, 0.04) 75%);
    background-size: 20px 20px; background-position: 0 0, 0 10px, 10px -10px, -10px 0;
    padding: 16px; overflow: hidden;
}
.gcs-detail-art img { max-width: 100%; max-height: 100%; object-fit: contain; }
.gcs-detail-scroll { overflow-y: auto; display: flex; flex-direction: column; gap: 9px; padding-right: 4px; }
.gcs-pre {
    margin: 0; padding: 9px 10px; border-radius: 8px; background: rgba(8, 11, 17, 0.9);
    border: 1px solid var(--gcs-border-soft); font-family: var(--gcs-mono); font-size: 11px;
    line-height: 1.48; color: #cbd5e1; white-space: pre-wrap; word-break: break-word; user-select: text;
}
.gcs-deliv-list { display: flex; flex-wrap: wrap; gap: 5px; }
.gcs-deliv-tag {
    padding: 3px 7px; border-radius: 6px; font-family: var(--gcs-mono); font-size: 10.5px;
    background: rgba(56, 189, 248, 0.1); border: 1px solid rgba(56, 189, 248, 0.28); color: #bae6fd;
}
`;

const STAGES = [
    { idx: 1, num: "01", name: "设定与 Skill" },
    { idx: 2, num: "02", name: "Qwen 扩写" },
    { idx: 3, num: "03", name: "Krea2 绘测" },
    { idx: 4, num: "04", name: "姿态 / 画风审片" },
    { idx: 5, num: "05", name: "网格权重 / 导出" },
];

const STYLE_PRESETS = [
    { id: "casual_cartoon@v1", title: "欧美休闲卡通", desc: "清晰轮廓 · 明快赛璐璐" },
    { id: "fantasy_handpainted@v1", title: "奇幻厚涂手绘", desc: "RPG 质感 · 厚涂光影" },
    { id: "ink_wuxia@v1", title: "国风水墨武侠", desc: "东方仙侠 · 青金水墨" },
    { id: "generic_universal@v1", title: "通用纯净底座", desc: "适合挂载自训 LoRA" },
];

const CTA_LABEL = "生成 2D 角色与全柔性绑定（Spine + 龙骨）";

const ICON_USER = `<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="7" r="4"/><path d="M5.5 21a6.5 6.5 0 0 1 13 0"/></svg>`;
const ICON_FOLDER = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>`;
const ICON_SPARK = `<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2l2.4 7.2L22 12l-7.6 2.8L12 22l-2.4-7.2L2 12l7.6-2.8L12 2z"/></svg>`;

function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    const s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = CHAR_STUDIO_CSS;
    document.head.appendChild(s);
}

function el(tag, cls = "", text = "") {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
}

function hideNativeWidgets(node, names) {
    for (const w of node.widgets || []) {
        if (!names.includes(w.name)) continue;
        w.hidden = true;
        w.computeSize = () => [0, -4];
        w.draw = () => {};
    }
}

class CharacterStudioProPanel {
    constructor(node) {
        this.node = node;
        this.inputMode = "manual";
        this.running = false;
        this.lastOutputDir = "";
        this.batchItems = [];
        this.activeBatchIdx = 0;
        this.cards = [
            { slot: 0, title: "01 主立绘 · 透明底", status: "pending", url: "", badge: "待生成", meta: "896×1344 RGBA" },
            { slot: 1, title: "02 实时柔性动画 · 待机 / 走路", status: "pending", url: "", badge: "0 切割 2D DQS", meta: "16帧丝滑走路 / 待机" },
            { slot: 2, title: "03 0 切割谐波权重与网格", status: "pending", url: "", badge: "轮廓内谐波扩散", meta: "0切缝 · 保体积双四元数" },
            { slot: 3, title: "04 单体全柔性总览与工程包", status: "pending", url: "", badge: "PSD · Spine 4.2 · 龙骨 5.5", meta: "深度排序单体 Mesh" },
        ];
        this.widgetNames = [
            "studio_mode", "csv_path", "csv_text", "asset_id",
            "single_name", "single_description", "single_outfit", "rig_view", "stylized_chibi", "ref_image",
            "style_profile", "enable_lora", "lora_1", "lora_1_strength", "lora_1_trigger",
            "lora_2", "lora_2_strength", "lora_2_trigger", "custom_style_prompt",
            "run_id", "base_seed", "enable_llm_expand", "enable_hand_review",
            "enable_vlm_qc", "vlm_threshold", "auto_retry_limit",
            "enable_pose_guide", "pose_guide_denoise",
        ];

        this._buildDOM();
        hideNativeWidgets(node, this.widgetNames);
        const minSize = [1260, 820];
        this.node.bgcolor = "#080b11";
        this.node.color = "#111827";
        this.node.boxcolor = "#38bdf8";

        const domWidget = node.addDOMWidget("char_studio_pro_ui", "custom", this.root, {
            serialize: false,
            hideOnZoom: false,
            minNodeSize: minSize,
            afterResize() {
                this.width = node.size[0];
                this.element.style.width = `${Math.max(600, this.width - (this.margin || 10) * 2)}px`;
            },
        });
        domWidget.serialize = false;
        domWidget.computeLayoutSize = () => ({
            minWidth: minSize[0] - 24,
            minHeight: minSize[1] - 110,
        });
        node.setSize([Math.max(minSize[0], node.size[0] || 0), Math.max(minSize[1], node.size[1] || 0)]);

        this._bindEvents();
        this.sync();
    }

    w(name) { return (this.node.widgets || []).find((x) => x.name === name); }
    get(name) { return this.w(name)?.value; }
    set(name, value, quiet = false) {
        const widget = this.w(name);
        if (!widget) return;
        widget.value = value;
        if (typeof widget.callback === "function") widget.callback(value);
        this.node.setDirtyCanvas?.(true, true);
        if (!quiet) this.sync();
    }

    _fillLoraSelect(sel, wName) {
        const opts = this.w(wName)?.options?.values || ["none"];
        sel.innerHTML = "";
        for (const opt of opts) {
            const o = document.createElement("option");
            o.value = opt;
            o.textContent = opt === "none" ? "不使用 LoRA（直通底座）" : opt;
            sel.append(o);
        }
    }

    _buildDOM() {
        this.root = el("div", "gcs-root");
        for (const ev of ["mousedown", "pointerdown", "wheel", "keydown", "contextmenu"]) {
            this.root.addEventListener(ev, (e) => e.stopPropagation());
        }

        // Header
        const header = el("header", "gcs-header");
        const brand = el("div", "gcs-brand");
        const emblem = el("div", "gcs-emblem");
        emblem.innerHTML = ICON_USER;
        const titles = el("div");
        titles.append(el("div", "gcs-eyebrow", "GAMEASSET-FLOW · 2D MESH RIGGING STUDIO"));
        const tRow = el("div", "gcs-title-row");
        tRow.append(
            el("div", "gcs-title", "角色 2D 柔性绑定 Pro"),
            el("div", "gcs-subtitle", "0 切割谐波权重 × 2D 双四元数保体积蒙皮 × 3D 素体控姿（Spine 4.2 + 龙骨 5.5）"),
        );
        titles.append(tRow);
        brand.append(emblem, titles);

        const hRight = el("div", "gcs-header-right");
        this.skillPill = el("span", "gcs-skill-pill muted", "通用底座模式");
        this.statusPill = el("span", "gcs-status-pill");
        this.statusPill.append(el("i", "gcs-dot"), this.statusText = el("span", "", "准备就绪"));
        hRight.append(this.skillPill, this.statusPill);
        header.append(brand, hRight);

        // Main 2-column body
        const main = el("div", "gcs-main");
        const left = el("aside", "gcs-left");
        const right = el("section", "gcs-right");

        // --- LEFT 01: Character Input (Streamlined Single-Pipeline: 0-Cut 2D DQS, Normal Proportion 3/4) ---
        this.secChar = el("div", "gcs-sec");
        this.secChar.innerHTML = `<div class="gcs-sec-head"><span>01 <b>角色设定</b></span><span class="gcs-hint">标准比例 · 右向 3/4 · 0 切割</span></div>`;
        const inTabs = el("div", "gcs-seg-2");
        this.btnManual = el("button", "gcs-seg-btn active", "单角色手填");
        this.btnManual.type = "button";
        this.btnCsv = el("button", "gcs-seg-btn", "CSV 导表");
        this.btnCsv.type = "button";
        this.btnManual.addEventListener("click", () => {
            this.inputMode = "manual";
            this.set("csv_text", "", true);
            this.sync();
        });
        this.btnCsv.addEventListener("click", () => {
            this.inputMode = "csv";
            this.set("single_description", "", true);
            this.sync();
        });
        inTabs.append(this.btnManual, this.btnCsv);

        // Manual pane (default primary view)
        this.manualPane = el("div", "gcs-box");
        const mRow = el("div", "gcs-grid-2");
        this.mName = el("input", "gcs-input");
        this.mName.placeholder = "角色名（如：铁风游侠）";
        this.mName.addEventListener("input", () => this.set("single_name", this.mName.value, true));
        this.mOutfit = el("input", "gcs-input");
        this.mOutfit.placeholder = "服装（合身短甲/长裤/皮靴）";
        this.mOutfit.addEventListener("input", () => this.set("single_outfit", this.mOutfit.value, true));
        mRow.append(this.mName, this.mOutfit);
        this.mDesc = el("textarea", "gcs-textarea");
        this.mDesc.style.minHeight = "74px";
        this.mDesc.placeholder = "中文外貌描述：成年男性森林游侠，棕色短发微卷，神情自信利落，双手空握…";
        this.mDesc.addEventListener("input", () => this.set("single_description", this.mDesc.value, true));
        this.manualPane.append(mRow, this.mDesc);

        // CSV dropzone (secondary tab)
        this.csvPane = el("div", "gcs-dropzone");
        this.csvPane.hidden = true;
        this.csvFileInp = el("input");
        this.csvFileInp.type = "file";
        this.csvFileInp.accept = ".csv,text/csv";
        this.csvFileInp.hidden = true;
        this.csvFileInp.addEventListener("change", () => {
            const f = this.csvFileInp.files?.[0];
            if (f) this._readCsvFile(f);
            this.csvFileInp.value = "";
        });
        const csvTop = el("div", "gcs-between");
        this.csvNameEl = el("div", "gcs-file-name", "examples/demo_normal_characters.csv");
        this.csvHint = el("span", "gcs-hint", "拖入 .csv · 留空ID全量批量");
        csvTop.append(this.csvNameEl, this.csvHint);
        const csvActs = el("div", "gcs-row");
        const bPickCsv = el("button", "gcs-btn-ghost", "选本地 CSV");
        bPickCsv.type = "button";
        bPickCsv.addEventListener("click", () => this.csvFileInp.click());
        const bDemoCsv = el("button", "gcs-btn-ghost", "欧卡 6 角色表");
        bDemoCsv.type = "button";
        bDemoCsv.addEventListener("click", () => {
            this.set("csv_text", "", true);
            this.set("csv_path", "examples/demo_oka_normal_characters.csv");
        });
        this.assetIdInp = el("input", "gcs-input");
        this.assetIdInp.style.flex = "1";
        this.assetIdInp.placeholder = "留空=全表批量 / 填ID单跑";
        this.assetIdInp.addEventListener("input", () => this.set("asset_id", this.assetIdInp.value, true));
        csvActs.append(bPickCsv, bDemoCsv, this.assetIdInp);
        this.csvPane.append(this.csvFileInp, csvTop, csvActs);
        this.csvPane.addEventListener("dragover", (e) => { e.preventDefault(); this.csvPane.classList.add("dragover"); });
        this.csvPane.addEventListener("dragleave", () => this.csvPane.classList.remove("dragover"));
        this.csvPane.addEventListener("drop", (e) => {
            e.preventDefault();
            this.csvPane.classList.remove("dragover");
            const f = e.dataTransfer?.files?.[0];
            if (f) this._readCsvFile(f);
        });

        this.secChar.append(inTabs, this.manualPane, this.csvPane);

        // --- LEFT 02: Style & Optional Collapsible Krea 2 LoRA ---
        const secStyle = el("div", "gcs-sec");
        secStyle.innerHTML = `<div class="gcs-sec-head"><span>02 <b>目标画风</b></span><span class="gcs-hint">一键切换预设画风</span></div>`;
        const sGrid = el("div", "gcs-style-grid");
        this.styleCards = [];
        for (const p of STYLE_PRESETS) {
            const c = el("button", "gcs-style-card");
            c.type = "button";
            c.dataset.id = p.id;
            c.innerHTML = `<strong>${p.title}</strong><span>${p.desc}</span>`;
            c.addEventListener("click", () => this.set("style_profile", p.id));
            sGrid.append(c);
            this.styleCards.push(c);
        }
        const loraBox = el("div", "gcs-box");
        const lTop = el("div", "gcs-between");
        const swL = el("label", "gcs-switch");
        this.swLora = el("input");
        this.swLora.type = "checkbox";
        this.swLora.addEventListener("change", () => this.set("enable_lora", this.swLora.checked));
        swL.append(this.swLora, el("span", "", "挂载 Krea 2 LoRA（可选）"));
        this.loraHint = el("span", "gcs-hint", "已关闭");
        lTop.append(swL, this.loraHint);
        this.loraBody = el("div", "gcs-sec");
        this.loraBody.style.marginTop = "4px";
        this.lora1Sel = el("select", "gcs-select");
        this._fillLoraSelect(this.lora1Sel, "lora_1");
        this.lora1Sel.addEventListener("change", () => this.set("lora_1", this.lora1Sel.value));
        const s1Row = el("div", "gcs-range-row");
        s1Row.append(el("span", "", "权重"));
        this.lora1Range = el("input");
        this.lora1Range.type = "range";
        this.lora1Range.min = "0";
        this.lora1Range.max = "1.5";
        this.lora1Range.step = "0.05";
        this.lora1Val = el("span", "gcs-range-val", "0.85");
        this.lora1Range.addEventListener("input", () => {
            const v = Number(this.lora1Range.value);
            this.lora1Val.textContent = v.toFixed(2);
            this.set("lora_1_strength", v, true);
        });
        s1Row.append(this.lora1Range, this.lora1Val);
        this.loraBody.append(this.lora1Sel, s1Row);
        loraBox.append(lTop, this.loraBody);
        secStyle.append(sGrid, loraBox);

        // --- LEFT 03: Primary CTA & Collapsed Advanced Drawer ---
        const secRun = el("div", "gcs-sec");

        this.btnRun = el("button", "gcs-cta");
        this.btnRun.type = "button";
        this.btnRun.innerHTML = `${ICON_SPARK}<span>${CTA_LABEL}</span>`;
        this.btnRun.addEventListener("click", () => {
            if (typeof app.queuePrompt === "function") app.queuePrompt(0, 1);
        });

        this.advToggle = el("button", "gcs-adv-toggle");
        this.advToggle.type = "button";
        this.advToggle.innerHTML = `<span>高级参数（种子 / 3D 控姿 / 重试 / 审片 / 批次）</span><span>▾</span>`;
        this.advDrawer = el("div", "gcs-adv-drawer");
        this.advDrawer.hidden = true;
        this.advToggle.addEventListener("click", () => {
            this.advDrawer.hidden = !this.advDrawer.hidden;
            this.advToggle.lastElementChild.textContent = this.advDrawer.hidden ? "▾" : "▴";
        });

        const gRun = el("div", "gcs-grid-2");
        const fRun = el("label", "gcs-field");
        fRun.append(el("span", "", "批次目录 (run_id)"));
        this.runIdInp = el("input", "gcs-input");
        this.runIdInp.addEventListener("input", () => this.set("run_id", this.runIdInp.value, true));
        fRun.append(this.runIdInp);
        const fSeed = el("label", "gcs-field");
        fSeed.append(el("span", "", "随机种子"));
        this.seedInp = el("input", "gcs-input"); this.seedInp.type = "number";
        this.seedInp.addEventListener("change", () => this.set("base_seed", Math.max(0, Number(this.seedInp.value) || 0)));
        fSeed.append(this.seedInp);
        gRun.append(fRun, fSeed);

        const guideTop = el("div", "gcs-between");
        const swG = el("label", "gcs-switch");
        this.swPoseGuide = el("input");
        this.swPoseGuide.type = "checkbox";
        this.swPoseGuide.addEventListener("change", () => this.set("enable_pose_guide", this.swPoseGuide.checked));
        swG.append(this.swPoseGuide, el("span", "", "3D 素体控姿底图"));
        this.poseGuideHint = el("span", "gcs-hint", "锁姿 + 对齐双靴");
        guideTop.append(swG, this.poseGuideHint);
        const guideRangeRow = el("div", "gcs-range-row");
        guideRangeRow.append(el("span", "", "重绘幅度"));
        this.poseDenoiseRange = el("input");
        this.poseDenoiseRange.type = "range";
        this.poseDenoiseRange.min = "0.56";
        this.poseDenoiseRange.max = "0.88";
        this.poseDenoiseRange.step = "0.02";
        this.poseDenoiseVal = el("span", "gcs-range-val", "0.70");
        this.poseDenoiseRange.addEventListener("input", () => {
            const v = Number(this.poseDenoiseRange.value);
            this.poseDenoiseVal.textContent = v.toFixed(2);
            this.set("pose_guide_denoise", v, true);
        });
        guideRangeRow.append(this.poseDenoiseRange, this.poseDenoiseVal);

        const retryRow = el("div", "gcs-between");
        retryRow.append(el("span", "gcs-hint", "自动换种子重试"));
        const rChips = el("div", "gcs-chips");
        this.retryBtns = [];
        for (const [v, txt] of [[0, "关"], [1, "1轮"], [2, "2轮"], [3, "3轮"]]) {
            const b = el("button", "gcs-chip", txt);
            b.type = "button";
            b.dataset.val = String(v);
            b.addEventListener("click", () => this.set("auto_retry_limit", v));
            rChips.append(b);
            this.retryBtns.push(b);
        }
        retryRow.append(rChips);

        const swExp = el("label", "gcs-switch");
        this.swExpand = el("input"); this.swExpand.type = "checkbox";
        this.swExpand.addEventListener("change", () => this.set("enable_llm_expand", this.swExpand.checked));
        swExp.append(this.swExpand, el("span", "", "启用 Qwen3-VL 角色扩写"));

        const swHand = el("label", "gcs-switch");
        this.swHand = el("input"); this.swHand.type = "checkbox";
        this.swHand.addEventListener("change", () => this.set("enable_hand_review", this.swHand.checked));
        swHand.append(this.swHand, el("span", "", "启用 Qwen3-VL 双手结构审片"));

        const qcRow = el("div", "gcs-between");
        const swQc = el("label", "gcs-switch");
        this.swQc = el("input"); this.swQc.type = "checkbox";
        this.swQc.addEventListener("change", () => this.set("enable_vlm_qc", this.swQc.checked));
        swQc.append(this.swQc, el("span", "", "角色视觉画风审片（过关分）"));
        this.thrInp = el("input", "gcs-input");
        this.thrInp.type = "number"; this.thrInp.min = "50"; this.thrInp.max = "100"; this.thrInp.style.width = "60px";
        this.thrInp.addEventListener("change", () => this.set("vlm_threshold", Math.max(50, Math.min(100, Number(this.thrInp.value) || 82))));
        qcRow.append(swQc, this.thrInp);

        const fTrig = el("label", "gcs-field");
        fTrig.append(el("span", "", "LoRA 触发词（留空自动填充）"));
        this.trigInp = el("input", "gcs-input"); this.trigInp.placeholder = "例如：DXD";
        this.trigInp.addEventListener("input", () => this.set("lora_1_trigger", this.trigInp.value, true));
        fTrig.append(this.trigInp);

        const fCust = el("label", "gcs-field");
        fCust.append(el("span", "", "自由画风覆盖（可选）"));
        this.custInp = el("input", "gcs-input");
        this.custInp.addEventListener("input", () => this.set("custom_style_prompt", this.custInp.value, true));
        fCust.append(this.custInp);

        const fL2 = el("label", "gcs-field");
        fL2.append(el("span", "", "叠加 LoRA 槽位 2（可选）"));
        this.lora2Sel = el("select", "gcs-select");
        this._fillLoraSelect(this.lora2Sel, "lora_2");
        this.lora2Sel.addEventListener("change", () => this.set("lora_2", this.lora2Sel.value));
        fL2.append(this.lora2Sel);

        this.advDrawer.append(gRun, guideTop, guideRangeRow, retryRow, swExp, swHand, qcRow, fTrig, fCust, fL2);
        secRun.append(this.btnRun, this.advToggle, this.advDrawer);

        left.append(this.secChar, secStyle, secRun);

        // --- RIGHT TOP: 5-Stage Pipeline Monitor ---
        const pipe = el("div", "gcs-pipeline");
        const stRow = el("div", "gcs-stages");
        this.stageEls = [];
        for (const st of STAGES) {
            const c = el("div", "gcs-stage");
            const num = el("div", "gcs-stage-num");
            num.innerHTML = `<span>STEP ${st.num}</span><span class="gcs-st-ico">○</span>`;
            c.append(num, el("div", "gcs-stage-name", st.name));
            stRow.append(c);
            this.stageEls.push({ card: c, icon: num.querySelector(".gcs-st-ico"), idx: st.idx });
        }
        const track = el("div", "gcs-prog-track");
        this.progFill = el("div", "gcs-prog-fill");
        track.append(this.progFill);
        const ticker = el("div", "gcs-ticker");
        this.tickerMsg = el("div", "gcs-ticker-msg", "等待开始：3D 素体控姿生成标准比例 3/4 立绘，自动 0 切割谐波蒙皮并导出 Spine 4.2 + 龙骨 5.5 + PSD。");
        ticker.append(this.tickerMsg);
        pipe.append(stRow, track, ticker);

        // --- RIGHT MAIN: 2x2 2D Flexible Rigging Gallery ---
        const galWrap = el("div", "gcs-gallery-wrap");
        const galHead = el("div", "gcs-gallery-head");
        galHead.innerHTML = `<span><b>2D 全柔性绑定画廊</b> · 立绘 / 实时柔性动画 / 谐波权重热力图 / 单体全柔性工程包</span><span class="gcs-hint">点击任意卡片放大并查看交付清单</span>`;
        this.batchBar = el("div", "gcs-batch-bar");
        this.batchBar.hidden = true;
        this.gallery = el("div", "gcs-gallery");
        galWrap.append(galHead, this.batchBar, this.gallery);

        right.append(pipe, galWrap);
        main.append(left, right);

        // Footer
        const footer = el("footer", "gcs-footer");
        this.footLeft = el("div", "", "输出目录：GameAsset-Flow/char_studio_demo");
        const fRight = el("div", "gcs-footer-right");
        this.btnOpen = el("button", "gcs-btn-open");
        this.btnOpen.type = "button";
        this.btnOpen.innerHTML = `${ICON_FOLDER}<span>打开本地成品目录</span>`;
        this.btnOpen.addEventListener("click", () => void this._openOutputDir());
        fRight.append(el("span", "gcs-engine-tag", "3D 控姿 × 0 切割谐波权重 × 2D DQS"), this.btnOpen);
        footer.append(this.footLeft, fRight);

        // Detail Lightbox Overlay
        this.detail = el("div", "gcs-detail");
        this.detail.hidden = true;
        const dTop = el("div", "gcs-between");
        const bBack = el("button", "gcs-btn-ghost", "← 返回四视图画廊");
        bBack.type = "button";
        bBack.addEventListener("click", () => { this.detail.hidden = true; });
        this.detailTitle = el("div", "gcs-title", "工程详情");
        const dlWrap = el("div", "gcs-row");
        this.detailCleanDl = el("a", "gcs-btn-ghost", "下载纯净对齐图 ↗");
        this.detailCleanDl.hidden = true;
        this.detailDl = el("a", "gcs-btn-open", "下载当前大图 ↗");
        dlWrap.append(this.detailCleanDl, this.detailDl);
        dTop.append(bBack, this.detailTitle, dlWrap);

        const dBody = el("div", "gcs-detail-body");
        const dArt = el("div", "gcs-detail-art");
        this.detailImg = el("img");
        dArt.append(this.detailImg);
        this.detailInfo = el("div", "gcs-detail-scroll");
        dBody.append(dArt, this.detailInfo);
        this.detail.append(dTop, dBody);

        this.root.append(header, main, footer, this.detail);
    }

    _readCsvFile(file) {
        const reader = new FileReader();
        reader.onload = () => {
            this.inputMode = "csv";
            this.set("single_description", "", true);
            this.set("csv_text", String(reader.result || ""));
            this.csvNameEl.textContent = `已拖入：${file.name}`;
        };
        reader.readAsText(file, "utf-8");
    }

    async _openOutputDir() {
        const dir = this.lastOutputDir || `GameAsset-Flow/${String(this.get("run_id") || "char_studio_demo").trim()}`;
        try {
            const res = await fetch("/gameasset/open_output_dir", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ output_dir: dir }),
            });
            const data = await res.json();
            this.footLeft.textContent = data?.ok
                ? `✓ 已打开目录：${data.opened}`
                : `打开失败：${data?.error || "目录尚未生成"}`;
        } catch (err) {
            this.footLeft.textContent = `打开目录失败：${err}`;
        }
    }

    _bindEvents() {
        this._onProg = (ev) => {
            const d = ev?.detail;
            if (!d) return;
            if (d.node_id && String(d.node_id) !== String(this.node.id)) return;
            this._handleProgress(d);
        };
        this._onErr = () => {
            this.running = false;
            this._setStatus("运行中断", "warn");
            this._updateCta();
        };
        api.addEventListener(EVENT_PROGRESS, this._onProg);
        api.addEventListener("execution_error", this._onErr);
        api.addEventListener("execution_interrupted", this._onErr);
    }

    destroy() {
        api.removeEventListener(EVENT_PROGRESS, this._onProg);
        api.removeEventListener("execution_error", this._onErr);
        api.removeEventListener("execution_interrupted", this._onErr);
    }

    _setStatus(text, tone = "idle") {
        this.statusText.textContent = text;
        this.statusPill.className = `gcs-status-pill ${tone === "idle" ? "" : tone}`.trim();
    }

    _updateCta() {
        this.btnRun.classList.toggle("running", this.running);
        this.btnRun.innerHTML = this.running
            ? `${ICON_SPARK}<span>0 切割全柔性绑定运行中…</span>`
            : `${ICON_SPARK}<span>${CTA_LABEL}</span>`;
    }

    _updateStages(activeIdx, { allDone = false, isRetry = false } = {}) {
        for (const st of this.stageEls) {
            st.card.classList.remove("active", "done", "retry");
            if (allDone) {
                st.card.classList.add("done");
                st.icon.textContent = "✓";
            } else if (isRetry && st.idx === activeIdx) {
                st.card.classList.add("retry");
                st.icon.textContent = "↻";
            } else if (st.idx < activeIdx) {
                st.card.classList.add("done");
                st.icon.textContent = "✓";
            } else if (st.idx === activeIdx) {
                st.card.classList.add("active");
                st.icon.textContent = "●";
            } else {
                st.icon.textContent = "○";
            }
        }
    }

    _renderBatchBar() {
        if (!Array.isArray(this.batchItems) || this.batchItems.length <= 1) {
            this.batchBar.hidden = true;
            this.batchBar.innerHTML = "";
            return;
        }
        this.batchBar.hidden = false;
        this.batchBar.innerHTML = "";
        for (const item of this.batchItems) {
            const ico = item.status === "completed" ? "✓" : (item.status === "running" ? "●" : (item.status === "review" ? "⚠" : "○"));
            const cls = [
                "gcs-batch-pill",
                item.status === "completed" ? "done" : (item.status === "running" ? "running" : (item.status === "review" ? "review" : "")),
                item.idx === this.activeBatchIdx ? "selected" : "",
            ].filter(Boolean).join(" ");
            const pill = el("button", cls, `${String(item.idx + 1).padStart(2, "0")} ${item.name} ${ico}`);
            pill.type = "button";
            pill.addEventListener("click", () => {
                this.activeBatchIdx = item.idx;
                if (Array.isArray(item.cards) && item.cards.length) {
                    this.cards = item.cards;
                }
                this._renderBatchBar();
                this._renderGallery();
            });
            this.batchBar.append(pill);
        }
    }

    _handleProgress(d) {
        if (d.event === "run_start") {
            this.running = true;
            this.batchItems = Array.isArray(d.batch_items) ? d.batch_items : [];
            this.activeBatchIdx = Number(d.active_idx || 0);
            if (Array.isArray(d.cards)) this.cards = d.cards;
            this._setStatus(this.batchItems.length > 1 ? `批量运行中 (0/${this.batchItems.length})…` : "运行中…", "running");
            this._updateCta();
            this._updateStages(1);
            this.progFill.style.width = "4%";
            this.tickerMsg.textContent = this.batchItems.length > 1
                ? `启动批量流水线（共 ${this.batchItems.length} 位角色）…`
                : "启动 0 切割全柔性角色流水线…";
            this._renderBatchBar();
            this._renderGallery();
        } else if (d.event === "batch_item_start") {
            this.running = true;
            if (Array.isArray(d.batch_items)) this.batchItems = d.batch_items;
            this.activeBatchIdx = Number(d.active_idx || 0);
            if (Array.isArray(d.cards)) this.cards = d.cards;
            if (this.batchItems.length > 1) {
                this._setStatus(`批量中 (${this.activeBatchIdx + 1}/${this.batchItems.length})`, "running");
            }
            this._renderBatchBar();
            this._renderGallery();
        } else if (d.event === "batch_item_done") {
            if (Array.isArray(d.batch_items)) this.batchItems = d.batch_items;
            this.activeBatchIdx = Number(d.active_idx || 0);
            if (Array.isArray(d.cards)) this.cards = d.cards;
            this._renderBatchBar();
            this._renderGallery();
        } else if (d.event === "stage") {
            this.running = true;
            this._updateStages(d.stage_idx || 1);
            this.progFill.style.width = `${Math.max(4, Math.min(98, Math.round((d.progress || 0) * 100)))}%`;
            this.tickerMsg.textContent = d.detail || "";
        } else if (d.event === "retry") {
            this._updateStages(d.stage_idx || 4, { isRetry: true });
            this.tickerMsg.textContent = d.detail || `↻ 自动换种子第 ${d.next_attempt} 轮重试…`;
        } else if (d.event === "card_update" && d.card) {
            const idx = d.active_idx;
            if (idx !== undefined && this.batchItems[idx] && Array.isArray(this.batchItems[idx].cards)) {
                this.batchItems[idx].cards[d.card.slot] = d.card;
            }
            if (idx === undefined || idx === this.activeBatchIdx) {
                this.cards[d.card.slot] = d.card;
                this._renderGallery();
            }
        } else if (d.event === "run_done") {
            this.applySummary(d);
        }
    }

    applySummary(d) {
        if (!d) return;
        this.running = false;
        this.lastOutputDir = d.output_dir || this.lastOutputDir;
        if (Array.isArray(d.batch_items) && d.batch_items.length) {
            this.batchItems = d.batch_items;
            this.activeBatchIdx = Number(d.active_idx ?? (d.batch_items.length - 1));
            const cur = this.batchItems[this.activeBatchIdx];
            if (cur && Array.isArray(cur.cards) && cur.cards.length) this.cards = cur.cards;
        } else if (Array.isArray(d.cards) && d.cards.length) {
            this.cards = d.cards;
        }
        this._updateStages(5, { allDone: true });
        this.progFill.style.width = "100%";
        const total = Number(d.total_chars || 1);
        const passed = Number(d.passed_count ?? (d.rig_2d?.passed ? 1 : 0));
        const allOk = passed >= total;
        this._setStatus(
            total > 1 ? `批量完成 ${passed}/${total}` : (allOk ? "全部完成" : "完成 · 姿态待复核"),
            allOk ? "done" : "warn",
        );
        this._updateCta();
        let detail = "";
        if (total > 1) {
            detail = `批量完成 ${passed}/${total} 位角色 0 切割全柔性绑定（点击上方角色胶囊切换查看）`;
        } else if (d.rig_2d) {
            if (d.rig_2d.passed) {
                detail = `0 切割单体全柔性通过(第${d.rig_2d.attempts}轮 · ${d.rig_2d.vertex_count || "-"}顶点/${d.rig_2d.triangle_count || "-"}三角面 · Spine + 龙骨)`;
            } else {
                detail = `姿态门禁未过(${d.rig_2d.attempts}轮)`;
            }
        }
        this.tickerMsg.textContent = `完成（耗时 ${d.total_sec ?? "?"}s）：${detail}`;
        this.footLeft.textContent = `✓ 已归档至 ${this.lastOutputDir}`;
        this._renderBatchBar();
        this._renderGallery();
    }

    onExecutedMessage(msg) {
        const data = msg?.char_studio_run?.[0];
        if (data) this.applySummary(data);
    }

    _renderGallery() {
        this.gallery.innerHTML = "";
        for (const c of this.cards) {
            const btn = el("button", "gcs-card");
            btn.type = "button";
            if (c.status === "active") btn.classList.add("active");
            else if (c.status === "retrying") btn.classList.add("retrying");
            else if (c.status === "review") btn.classList.add("review");
            else if (c.status === "disabled") btn.classList.add("disabled");

            const badgeCls = c.status === "completed" ? "ok" : (c.status === "retrying" ? "retry" : (c.status === "review" ? "fail" : "idle"));
            const media = c.url
                ? `<img src="${c.url}" alt="${c.title}" loading="lazy">`
                : `<div class="gcs-card-empty">${ICON_USER}<span>${c.badge || "等待运行"}</span></div>`;

            btn.innerHTML = `
                <div class="gcs-card-stage">
                    ${media}
                    <span class="gcs-badge ${badgeCls}">${c.badge || "待运行"}</span>
                </div>
                <div class="gcs-card-foot">
                    <span class="gcs-card-title">${c.title}</span>
                    <span class="gcs-card-meta">${c.meta || "↗"}</span>
                </div>
            `;
            if (c.idle_url && c.walk_url) {
                const tabs = el("div", "gcs-anim-tabs");
                const mode = c.anim_mode || "idle";
                for (const [k, lbl, targetUrl] of [
                    ["idle", "待机", c.idle_url],
                    ["walk", "走路", c.walk_url],
                    ["skeleton", "骨骼", c.skeleton_url || c.idle_url],
                ]) {
                    const tb = el("button", `gcs-anim-tab${mode === k ? " active" : ""}`, lbl);
                    tb.type = "button";
                    tb.addEventListener("click", (e) => {
                        e.stopPropagation();
                        c.anim_mode = k;
                        c.url = targetUrl;
                        this._renderGallery();
                    });
                    tabs.append(tb);
                }
                btn.querySelector(".gcs-card-stage").append(tabs);
            }
            btn.addEventListener("click", () => {
                if (c.url) this._openDetail(c);
            });
            this.gallery.append(btn);
        }
    }

    _openDetail(c) {
        this.detailTitle.textContent = c.title;
        this.detailImg.src = c.url;
        this.detailDl.href = c.url;
        this.detailDl.download = `character_slot_${c.slot + 1}.png`;
        if (c.clean_url) {
            this.detailCleanDl.hidden = false;
            this.detailCleanDl.href = c.clean_url;
            this.detailCleanDl.download = "turnaround_aligned_clean.png";
        } else {
            this.detailCleanDl.hidden = true;
        }
        this.detailInfo.innerHTML = "";

        const statusBox = el("div", "gcs-box");
        statusBox.innerHTML = `<b>${c.badge || "详情"}</b><span class="gcs-hint">${c.meta || ""}</span>`;
        this.detailInfo.append(statusBox);

        if (Array.isArray(c.deliverables) && c.deliverables.length) {
            const dBox = el("div", "gcs-box");
            dBox.append(el("b", "", `工程交付文件清单（${c.deliverables.length} 项）`));
            const list = el("div", "gcs-deliv-list");
            for (const f of c.deliverables) list.append(el("span", "gcs-deliv-tag", f));
            dBox.append(list);
            this.detailInfo.append(dBox);
        }

        if (c.prompt) {
            const pBox = el("div", "gcs-box");
            const pHead = el("div", "gcs-between");
            pHead.append(el("b", "", "生效英文提示词"));
            const bCopy = el("button", "gcs-btn-ghost", "复制");
            bCopy.type = "button";
            bCopy.addEventListener("click", async () => {
                try {
                    await navigator.clipboard.writeText(c.prompt);
                    bCopy.textContent = "✓ 已复制";
                    setTimeout(() => { bCopy.textContent = "复制"; }, 1400);
                } catch { /* ignore */ }
            });
            pHead.append(bCopy);
            pBox.append(pHead, el("pre", "gcs-pre", c.prompt));
            this.detailInfo.append(pBox);
        }

        if (c.vlm_qc || c.report) {
            const rBox = el("div", "gcs-box");
            rBox.append(el("b", "", "质检与对齐原始报告"));
            rBox.append(el("pre", "gcs-pre", JSON.stringify({ vlm_qc: c.vlm_qc, report: c.report }, null, 2)));
            this.detailInfo.append(rBox);
        }

        this.detail.hidden = false;
    }

    sync() {
        // Always lock hidden node widgets to the single clean 0-cut normal-proportion 3/4 pipeline
        const wMode = this.w("studio_mode");
        if (wMode && wMode.value !== "single_mesh") wMode.value = "single_mesh";
        const wView = this.w("rig_view");
        if (wView && wView.value !== "three_quarter_right") wView.value = "three_quarter_right";
        const wChibi = this.w("stylized_chibi");
        if (wChibi && wChibi.value !== false) wChibi.value = false;

        const hasManual = Boolean(String(this.get("single_description") || "").trim());
        const hasInlineCsv = Boolean(String(this.get("csv_text") || "").trim());
        if (hasInlineCsv && !hasManual) this.inputMode = "csv";
        else if (hasManual && !hasInlineCsv) this.inputMode = "manual";
        this.btnCsv.classList.toggle("active", this.inputMode === "csv");
        this.btnManual.classList.toggle("active", this.inputMode === "manual");
        this.csvPane.hidden = this.inputMode !== "csv";
        this.manualPane.hidden = this.inputMode !== "manual";

        if (!hasInlineCsv) this.csvNameEl.textContent = String(this.get("csv_path") || "examples/demo_normal_characters.csv");
        this.assetIdInp.value = String(this.get("asset_id") || "");
        this.mName.value = String(this.get("single_name") || "");
        this.mOutfit.value = String(this.get("single_outfit") || "");
        this.mDesc.value = String(this.get("single_description") || "");

        const enGuide = Boolean(this.get("enable_pose_guide") ?? true);
        this.swPoseGuide.checked = enGuide;
        const gDen = Number(this.get("pose_guide_denoise") ?? 0.70);
        this.poseDenoiseRange.value = String(gDen);
        this.poseDenoiseRange.disabled = !enGuide;
        this.poseDenoiseVal.textContent = gDen.toFixed(2);
        this.poseGuideHint.textContent = enGuide ? "锁姿 + 对齐双靴" : "纯文生图";

        const st = String(this.get("style_profile") || "casual_cartoon@v1");
        for (const c of this.styleCards) c.classList.toggle("active", c.dataset.id === st);

        const enLora = Boolean(this.get("enable_lora"));
        this.swLora.checked = enLora;
        this.loraBody.hidden = !enLora;
        const l1 = String(this.get("lora_1") || "none");
        this.lora1Sel.value = l1;
        this.lora1Sel.disabled = !enLora;
        const s1 = Number(this.get("lora_1_strength") ?? 0.85);
        this.lora1Range.value = String(s1);
        this.lora1Range.disabled = !enLora;
        this.lora1Val.textContent = s1.toFixed(2);

        const isDxd = enLora && l1.toLowerCase().includes("krea2_dxd_oka");
        if (!this.running) {
            if (isDxd) {
                this.skillPill.className = "gcs-skill-pill";
                this.skillPill.textContent = "✦ DXD 欧卡 Skill";
                this.loraHint.textContent = "已启用";
            } else if (enLora && l1 !== "none") {
                this.skillPill.className = "gcs-skill-pill";
                this.skillPill.textContent = `✦ LoRA: ${l1.replace(/\.safetensors$/i, "")}`;
                this.loraHint.textContent = "已启用";
            } else {
                this.skillPill.className = "gcs-skill-pill muted";
                this.skillPill.textContent = "0 切割全柔性模式";
                this.loraHint.textContent = "已关闭";
            }
        }

        const rLim = Number(this.get("auto_retry_limit") ?? 3);
        for (const b of this.retryBtns) b.classList.toggle("active", Number(b.dataset.val) === rLim);

        this.swExpand.checked = Boolean(this.get("enable_llm_expand") ?? true);
        this.swHand.checked = Boolean(this.get("enable_hand_review") ?? false);
        this.swQc.checked = Boolean(this.get("enable_vlm_qc") ?? true);
        this.thrInp.value = String(this.get("vlm_threshold") ?? 82);
        this.runIdInp.value = String(this.get("run_id") || "char_studio_demo");
        this.seedInp.value = String(this.get("base_seed") ?? 42);
        this.trigInp.value = String(this.get("lora_1_trigger") || "");
        this.custInp.value = String(this.get("custom_style_prompt") || "");
        this.lora2Sel.value = String(this.get("lora_2") || "none");

        this._updateCta();
        if (!this.running && !this.cards.some((x) => x.url)) {
            this.cards[1].status = "pending";
            this.cards[2].status = "pending";
            this.cards[3].status = "pending";
            this.footLeft.textContent = `输出目录：GameAsset-Flow/${this.runIdInp.value.trim() || "char_studio_demo"}`;
            this._renderGallery();
        }
    }
}

app.registerExtension({
    name: "GameAssetFlow.CharacterStudioPro",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "GameAssetCharacterStudio") return;
        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const res = onNodeCreated?.apply(this, arguments);
            ensureStyle();
            this._gaCharStudio = new CharacterStudioProPanel(this);
            return res;
        };
        const onConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const res = onConfigure?.apply(this, arguments);
            this._gaCharStudio?.sync();
            return res;
        };
        const onExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            const res = onExecuted?.apply(this, arguments);
            this._gaCharStudio?.onExecutedMessage(message);
            return res;
        };
        const onRemoved = nodeType.prototype.onRemoved;
        nodeType.prototype.onRemoved = function () {
            this._gaCharStudio?.destroy();
            return onRemoved?.apply(this, arguments);
        };
    },
});
