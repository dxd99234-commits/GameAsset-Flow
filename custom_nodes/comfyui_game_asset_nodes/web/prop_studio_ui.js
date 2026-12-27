/**
 * GameAsset-Flow · Prop Studio Pro (All-in-One Single-Node Workstation UI)
 * Theme: Glacier Platinum × Deep Space Obsidian (Linear / AAA TA Workstation)
 * Features:
 *   - Zero-wire single-node control center (CSV drag-drop / manual single item / LoRA Skill)
 *   - Real-time 5-stage pipeline stepper via PromptServer WebSocket (`gameasset.prop_studio.progress`)
 *   - Live card-by-card gallery illumination with in-node auto-retry badge & 5-dim QC detail lightbox
 *   - One-click local output directory launcher
 */

import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const STYLE_ID = "gameasset-prop-studio-glacier-v1";
const EVENT_PROGRESS = "gameasset.prop_studio.progress";

const STUDIO_CSS = `
.gps-root {
    --gps-bg: #080b11;
    --gps-shell: #0c111b;
    --gps-panel: #111827;
    --gps-card: #141c2c;
    --gps-card-hi: #192338;
    --gps-border: rgba(186, 210, 240, 0.13);
    --gps-border-soft: rgba(186, 210, 240, 0.08);
    --gps-border-hi: rgba(56, 189, 248, 0.55);
    --gps-text: #f4f7fb;
    --gps-sub: #94a3b8;
    --gps-muted: #64748b;
    --gps-cyan: #38bdf8;
    --gps-blue: #60a5fa;
    --gps-indigo: #818cf8;
    --gps-emerald: #34d399;
    --gps-amber: #fbbf24;
    --gps-rose: #fb7185;
    --gps-purple: #c084fc;
    --gps-radius: 14px;
    --gps-radius-sm: 9px;
    --gps-font: "Inter", "Microsoft YaHei UI", "PingFang SC", system-ui, sans-serif;
    --gps-mono: "JetBrains Mono", "Cascadia Code", Consolas, monospace;

    position: relative;
    width: 100%;
    height: 100%;
    box-sizing: border-box;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    font-family: var(--gps-font);
    color: var(--gps-text);
    background:
        radial-gradient(ellipse 65% 42% at 14% 0%, rgba(56, 189, 248, 0.14), transparent 62%),
        radial-gradient(ellipse 50% 35% at 88% 0%, rgba(129, 140, 248, 0.10), transparent 60%),
        linear-gradient(180deg, #0b101a 0%, #070a10 100%);
    border: 1px solid var(--gps-border);
    border-radius: 16px;
    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.65), inset 0 1px 0 rgba(255, 255, 255, 0.06);
    user-select: none;
}
.gps-root *, .gps-root *::before, .gps-root *::after { box-sizing: border-box; }
.gps-root [hidden] { display: none !important; }

/* Header */
.gps-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
    padding: 14px 18px 12px;
    border-bottom: 1px solid var(--gps-border-soft);
    background: linear-gradient(180deg, rgba(255, 255, 255, 0.025), transparent);
    flex-shrink: 0;
}
.gps-brand {
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
}
.gps-emblem {
    width: 40px;
    height: 40px;
    border-radius: 11px;
    display: grid;
    place-items: center;
    background: linear-gradient(145deg, rgba(56, 189, 248, 0.22), rgba(129, 140, 248, 0.14));
    border: 1px solid rgba(56, 189, 248, 0.42);
    color: #7dd3fc;
    box-shadow: 0 0 20px rgba(56, 189, 248, 0.16);
    flex-shrink: 0;
}
.gps-eyebrow {
    font-size: 9.5px;
    font-weight: 700;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: #7dd3fc;
    line-height: 1.1;
}
.gps-title-row {
    display: flex;
    align-items: baseline;
    gap: 8px;
    margin-top: 2px;
}
.gps-title {
    font-size: 17px;
    font-weight: 700;
    letter-spacing: -0.01em;
    color: var(--gps-text);
}
.gps-subtitle {
    font-size: 11.5px;
    color: var(--gps-sub);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.gps-header-right {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
}
.gps-skill-pill {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
    color: #bae6fd;
    background: rgba(56, 189, 248, 0.11);
    border: 1px solid rgba(56, 189, 248, 0.32);
}
.gps-skill-pill.muted {
    color: var(--gps-sub);
    background: rgba(148, 163, 184, 0.08);
    border-color: var(--gps-border-soft);
}
.gps-status-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 5px 11px;
    border-radius: 999px;
    font-size: 11.5px;
    font-weight: 600;
    background: rgba(148, 163, 184, 0.1);
    border: 1px solid var(--gps-border);
    color: var(--gps-text);
}
.gps-status-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--gps-sub);
}
.gps-status-pill.running {
    background: rgba(56, 189, 248, 0.14);
    border-color: rgba(56, 189, 248, 0.45);
    color: #e0f2fe;
}
.gps-status-pill.running .gps-status-dot {
    background: var(--gps-cyan);
    box-shadow: 0 0 10px var(--gps-cyan);
    animation: gpsPulse 1.2s ease-in-out infinite;
}
.gps-status-pill.done {
    background: rgba(52, 211, 153, 0.13);
    border-color: rgba(52, 211, 153, 0.4);
    color: #a7f3d0;
}
.gps-status-pill.done .gps-status-dot { background: var(--gps-emerald); }
.gps-status-pill.warn {
    background: rgba(251, 191, 36, 0.14);
    border-color: rgba(251, 191, 36, 0.42);
    color: #fde68a;
}
.gps-status-pill.warn .gps-status-dot { background: var(--gps-amber); }

@keyframes gpsPulse {
    0%, 100% { opacity: 1; transform: scale(1); }
    50% { opacity: 0.45; transform: scale(0.8); }
}

/* Main 2-column body */
.gps-main {
    flex: 1 1 auto;
    min-height: 0;
    min-width: 0;
    display: grid;
    grid-template-columns: 376px minmax(0, 1fr);
    overflow: hidden;
}
.gps-left {
    display: flex;
    flex-direction: column;
    gap: 11px;
    padding: 14px 16px;
    border-right: 1px solid var(--gps-border-soft);
    background: rgba(9, 13, 21, 0.55);
    overflow-y: auto;
}
.gps-right {
    display: flex;
    flex-direction: column;
    min-height: 0;
    overflow: hidden;
    background: rgba(6, 9, 15, 0.35);
}
.gps-left::-webkit-scrollbar, .gps-gallery-wrap::-webkit-scrollbar, .gps-detail-scroll::-webkit-scrollbar {
    width: 6px;
}
.gps-left::-webkit-scrollbar-thumb, .gps-gallery-wrap::-webkit-scrollbar-thumb, .gps-detail-scroll::-webkit-scrollbar-thumb {
    background: rgba(148, 163, 184, 0.22);
    border-radius: 99px;
}

/* Section blocks */
.gps-sec { display: flex; flex-direction: column; gap: 7px; }
.gps-sec-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 11.5px;
    color: var(--gps-sub);
}
.gps-sec-head b { color: var(--gps-text); font-weight: 600; margin-left: 4px; }
.gps-hint { font-size: 10.5px; color: var(--gps-muted); }

/* Mode segmented tabs */
.gps-seg {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 4px;
    padding: 3px;
    border-radius: 10px;
    background: rgba(15, 23, 42, 0.85);
    border: 1px solid var(--gps-border-soft);
}
.gps-seg-btn {
    border: 1px solid transparent;
    border-radius: 7px;
    background: transparent;
    color: var(--gps-sub);
    font-size: 12px;
    font-weight: 600;
    padding: 6px 8px;
    cursor: pointer;
    transition: all 0.16s ease;
}
.gps-seg-btn.active {
    background: linear-gradient(180deg, rgba(56, 189, 248, 0.18), rgba(56, 189, 248, 0.08));
    border-color: rgba(56, 189, 248, 0.42);
    color: #e0f2fe;
}

/* Surface boxes & inputs */
.gps-box {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 10px 11px;
    border-radius: var(--gps-radius-sm);
    background: var(--gps-panel);
    border: 1px solid var(--gps-border-soft);
}
.gps-dropzone {
    display: flex;
    flex-direction: column;
    gap: 7px;
    padding: 10px 12px;
    border-radius: var(--gps-radius-sm);
    background: rgba(17, 24, 39, 0.8);
    border: 1px dashed rgba(148, 163, 184, 0.28);
    transition: all 0.16s ease;
}
.gps-dropzone.dragover {
    border-color: var(--gps-cyan);
    background: rgba(56, 189, 248, 0.1);
}
.gps-drop-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
}
.gps-file-name {
    font-size: 12px;
    font-weight: 600;
    color: var(--gps-text);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.gps-drop-actions {
    display: flex;
    gap: 6px;
    flex-wrap: wrap;
}
.gps-input, .gps-textarea, .gps-select {
    width: 100%;
    border-radius: 8px;
    border: 1px solid var(--gps-border);
    background: rgba(8, 12, 20, 0.92);
    color: var(--gps-text);
    font-family: var(--gps-font);
    font-size: 12px;
    padding: 7px 9px;
    outline: none;
    transition: border-color 0.15s ease;
}
.gps-input:focus, .gps-textarea:focus, .gps-select:focus {
    border-color: var(--gps-cyan);
    box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.15);
}
.gps-textarea {
    resize: vertical;
    min-height: 58px;
    line-height: 1.45;
}
.gps-select option { background: #0d1320; color: #f4f7fb; }

/* Style preset mini grid */
.gps-style-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 6px;
}
.gps-style-card {
    text-align: left;
    padding: 7px 9px;
    border-radius: 8px;
    border: 1px solid var(--gps-border-soft);
    background: rgba(15, 22, 36, 0.8);
    color: var(--gps-sub);
    cursor: pointer;
    transition: all 0.15s ease;
}
.gps-style-card strong { display: block; font-size: 11.5px; color: var(--gps-text); }
.gps-style-card span { display: block; font-size: 10px; color: var(--gps-muted); margin-top: 2px; }
.gps-style-card.active {
    border-color: rgba(56, 189, 248, 0.55);
    background: linear-gradient(135deg, rgba(56, 189, 248, 0.14), rgba(129, 140, 248, 0.08));
}
.gps-style-card.active strong { color: #e0f2fe; }

/* Chips, rows, switches, sliders */
.gps-row { display: flex; align-items: center; gap: 7px; }
.gps-between { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.gps-chips { display: flex; flex-wrap: wrap; gap: 5px; }
.gps-chip {
    border: 1px solid var(--gps-border-soft);
    background: rgba(20, 28, 44, 0.85);
    color: var(--gps-sub);
    border-radius: 7px;
    padding: 4px 8px;
    font-size: 11px;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.14s ease;
}
.gps-chip:hover { border-color: rgba(148, 163, 184, 0.4); color: var(--gps-text); }
.gps-chip.active {
    background: rgba(56, 189, 248, 0.18);
    border-color: rgba(56, 189, 248, 0.52);
    color: #e0f2fe;
}
.gps-stepper-num {
    display: inline-flex;
    align-items: center;
    border: 1px solid var(--gps-border);
    border-radius: 8px;
    background: rgba(8, 12, 20, 0.9);
    overflow: hidden;
}
.gps-stepper-num button {
    width: 26px;
    height: 26px;
    border: none;
    background: transparent;
    color: var(--gps-sub);
    font-size: 14px;
    cursor: pointer;
}
.gps-stepper-num button:hover { color: var(--gps-text); background: rgba(255, 255, 255, 0.05); }
.gps-stepper-num span {
    min-width: 28px;
    text-align: center;
    font-size: 12.5px;
    font-weight: 700;
    font-family: var(--gps-mono);
}

.gps-switch {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 11.5px;
    color: var(--gps-text);
    cursor: pointer;
}
.gps-switch input {
    appearance: none;
    width: 30px;
    height: 17px;
    border-radius: 99px;
    background: #1e293b;
    border: 1px solid var(--gps-border);
    position: relative;
    cursor: pointer;
    transition: background 0.16s ease;
    flex-shrink: 0;
}
.gps-switch input::after {
    content: "";
    position: absolute;
    top: 2px;
    left: 2px;
    width: 11px;
    height: 11px;
    border-radius: 50%;
    background: #cbd5e1;
    transition: transform 0.16s ease, background 0.16s ease;
}
.gps-switch input:checked {
    background: rgba(56, 189, 248, 0.35);
    border-color: var(--gps-cyan);
}
.gps-switch input:checked::after {
    transform: translateX(13px);
    background: #e0f2fe;
}
.gps-range-row {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 11px;
    color: var(--gps-sub);
}
.gps-range-row input[type="range"] {
    flex: 1;
    accent-color: var(--gps-cyan);
    cursor: pointer;
}
.gps-range-val {
    min-width: 34px;
    text-align: right;
    font-family: var(--gps-mono);
    font-size: 11.5px;
    color: #bae6fd;
}

/* Primary CTA */
.gps-cta {
    width: 100%;
    border: none;
    border-radius: 11px;
    padding: 11px 16px;
    font-size: 13.5px;
    font-weight: 700;
    letter-spacing: 0.01em;
    color: #06121f;
    background: linear-gradient(135deg, #38bdf8 0%, #60a5fa 52%, #818cf8 100%);
    box-shadow: 0 10px 26px -8px rgba(56, 189, 248, 0.55), inset 0 1px 0 rgba(255, 255, 255, 0.45);
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    transition: transform 0.14s ease, filter 0.14s ease;
}
.gps-cta:hover { filter: brightness(1.07); transform: translateY(-1px); }
.gps-cta:active { transform: translateY(0); }
.gps-cta.running {
    background: linear-gradient(135deg, #1d4ed8 0%, #0284c7 50%, #38bdf8 100%);
    color: #f0f9ff;
}
.gps-cta-sub { font-size: 11px; font-weight: 600; opacity: 0.78; }

.gps-btn-ghost {
    border: 1px solid var(--gps-border);
    background: rgba(20, 28, 44, 0.85);
    color: var(--gps-text);
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 11.5px;
    font-weight: 600;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    transition: all 0.14s ease;
}
.gps-btn-ghost:hover { border-color: var(--gps-border-hi); background: rgba(56, 189, 248, 0.12); color: #e0f2fe; }
.gps-btn-open {
    border: 1px solid rgba(56, 189, 248, 0.4);
    background: linear-gradient(135deg, rgba(56, 189, 248, 0.18), rgba(129, 140, 248, 0.14));
    color: #e0f2fe;
    border-radius: 8px;
    padding: 5px 12px;
    font-size: 11.5px;
    font-weight: 600;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 6px;
}
.gps-btn-open:hover { border-color: var(--gps-cyan); background: rgba(56, 189, 248, 0.25); }

.gps-adv-toggle {
    display: flex;
    align-items: center;
    justify-content: space-between;
    width: 100%;
    border: 1px solid var(--gps-border-soft);
    background: rgba(15, 22, 36, 0.65);
    color: var(--gps-sub);
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 11.5px;
    font-weight: 600;
    cursor: pointer;
}
.gps-adv-toggle:hover { color: var(--gps-text); border-color: var(--gps-border); }
.gps-adv-drawer {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 10px;
    border-radius: 9px;
    background: rgba(10, 15, 26, 0.9);
    border: 1px solid var(--gps-border-soft);
}
.gps-adv-drawer[hidden] { display: none; }
.gps-field { display: flex; flex-direction: column; gap: 4px; }
.gps-field > span { font-size: 11px; color: var(--gps-sub); }
.gps-grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 7px; }

/* Right Top: 5-Stage Live Pipeline Monitor */
.gps-pipeline {
    padding: 12px 16px 11px;
    border-bottom: 1px solid var(--gps-border-soft);
    background: linear-gradient(180deg, rgba(17, 24, 39, 0.72), rgba(10, 14, 23, 0.45));
    flex-shrink: 0;
}
.gps-stages {
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 6px;
}
.gps-stage {
    position: relative;
    min-width: 0;
    padding: 7px 8px;
    border-radius: 9px;
    border: 1px solid var(--gps-border-soft);
    background: rgba(15, 22, 36, 0.65);
    display: flex;
    flex-direction: column;
    gap: 2px;
    transition: all 0.2s ease;
    overflow: hidden;
}
.gps-stage-num {
    font-family: var(--gps-mono);
    font-size: 9.5px;
    font-weight: 700;
    color: var(--gps-muted);
    display: flex;
    align-items: center;
    justify-content: space-between;
}
.gps-stage-name {
    font-size: 11.5px;
    font-weight: 600;
    color: var(--gps-sub);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.gps-stage.active {
    border-color: rgba(56, 189, 248, 0.68);
    background: linear-gradient(135deg, rgba(56, 189, 248, 0.18), rgba(129, 140, 248, 0.1));
    box-shadow: 0 0 18px -4px rgba(56, 189, 248, 0.45);
}
.gps-stage.active .gps-stage-num { color: #7dd3fc; }
.gps-stage.active .gps-stage-name { color: #f0f9ff; }
.gps-stage.done {
    border-color: rgba(52, 211, 153, 0.36);
    background: rgba(52, 211, 153, 0.08);
}
.gps-stage.done .gps-stage-num { color: var(--gps-emerald); }
.gps-stage.done .gps-stage-name { color: #d1fae5; }
.gps-stage.retry {
    border-color: rgba(251, 191, 36, 0.65);
    background: rgba(251, 191, 36, 0.14);
}
.gps-stage.retry .gps-stage-num { color: var(--gps-amber); }
.gps-stage.retry .gps-stage-name { color: #fef3c7; }

.gps-prog-track {
    margin-top: 9px;
    height: 4px;
    border-radius: 99px;
    background: rgba(148, 163, 184, 0.14);
    overflow: hidden;
}
.gps-prog-fill {
    height: 100%;
    width: 0%;
    border-radius: 99px;
    background: linear-gradient(90deg, #38bdf8, #60a5fa, #818cf8);
    box-shadow: 0 0 12px rgba(56, 189, 248, 0.7);
    transition: width 0.28s ease;
}
.gps-live-ticker {
    margin-top: 7px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    font-size: 11.5px;
    color: var(--gps-sub);
}
.gps-ticker-msg {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    color: #cbd5e1;
}
.gps-ticker-count {
    font-family: var(--gps-mono);
    font-size: 11px;
    color: #7dd3fc;
    flex-shrink: 0;
}

/* Right Main: Gallery Grid */
.gps-gallery-wrap {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    padding: 13px 16px;
}
.gps-gallery-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 10px;
    font-size: 11.5px;
    color: var(--gps-sub);
}
.gps-gallery-head b { color: var(--gps-text); font-weight: 600; margin-left: 4px; }
.gps-gallery {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 11px;
}
.gps-card {
    position: relative;
    display: flex;
    flex-direction: column;
    border-radius: 12px;
    border: 1px solid var(--gps-border-soft);
    background: var(--gps-card);
    overflow: hidden;
    cursor: pointer;
    text-align: left;
    padding: 0;
    color: var(--gps-text);
    transition: transform 0.15s ease, border-color 0.15s ease, box-shadow 0.15s ease;
}
.gps-card:hover {
    transform: translateY(-2px);
    border-color: rgba(56, 189, 248, 0.48);
    box-shadow: 0 12px 26px -10px rgba(0, 0, 0, 0.7);
}
.gps-card.active {
    border-color: var(--gps-cyan);
    box-shadow: 0 0 0 1px rgba(56, 189, 248, 0.35), 0 0 22px -6px rgba(56, 189, 248, 0.45);
}
.gps-card.retrying {
    border-color: rgba(251, 191, 36, 0.65);
    box-shadow: 0 0 18px -6px rgba(251, 191, 36, 0.45);
}
.gps-card.review { border-color: rgba(251, 113, 133, 0.55); }
.gps-card-stage {
    position: relative;
    aspect-ratio: 1 / 1;
    width: 100%;
    display: grid;
    place-items: center;
    background-color: #0e1420;
    background-image:
        linear-gradient(45deg, rgba(255, 255, 255, 0.035) 25%, transparent 25%),
        linear-gradient(-45deg, rgba(255, 255, 255, 0.035) 25%, transparent 25%),
        linear-gradient(45deg, transparent 75%, rgba(255, 255, 255, 0.035) 75%),
        linear-gradient(-45deg, transparent 75%, rgba(255, 255, 255, 0.035) 75%);
    background-size: 16px 16px;
    background-position: 0 0, 0 8px, 8px -8px, -8px 0;
    overflow: hidden;
}
.gps-card-stage img {
    width: 88%;
    height: 88%;
    object-fit: contain;
    filter: drop-shadow(0 8px 16px rgba(0, 0, 0, 0.45));
}
.gps-card-empty {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 6px;
    color: var(--gps-muted);
    font-size: 11px;
    padding: 12px;
    text-align: center;
}
.gps-card-idx {
    position: absolute;
    top: 7px;
    left: 7px;
    padding: 2px 6px;
    border-radius: 6px;
    font-family: var(--gps-mono);
    font-size: 10px;
    font-weight: 700;
    background: rgba(8, 11, 17, 0.78);
    border: 1px solid rgba(255, 255, 255, 0.08);
    color: #cbd5e1;
}
.gps-rarity {
    position: absolute;
    top: 7px;
    right: 7px;
    padding: 2px 7px;
    border-radius: 6px;
    font-size: 10px;
    font-weight: 700;
    backdrop-filter: blur(6px);
}
.gps-rarity.common { background: rgba(148, 163, 184, 0.22); color: #e2e8f0; border: 1px solid rgba(148, 163, 184, 0.35); }
.gps-rarity.uncommon { background: rgba(52, 211, 153, 0.2); color: #a7f3d0; border: 1px solid rgba(52, 211, 153, 0.42); }
.gps-rarity.rare { background: rgba(56, 189, 248, 0.22); color: #bae6fd; border: 1px solid rgba(56, 189, 248, 0.48); }
.gps-rarity.epic { background: rgba(192, 132, 252, 0.22); color: #f3e8ff; border: 1px solid rgba(192, 132, 252, 0.5); }

.gps-score-tag {
    position: absolute;
    bottom: 7px;
    left: 7px;
    right: 7px;
    padding: 3px 7px;
    border-radius: 6px;
    font-size: 10px;
    font-weight: 600;
    backdrop-filter: blur(8px);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.gps-score-tag.ok { background: rgba(6, 78, 59, 0.78); color: #a7f3d0; border: 1px solid rgba(52, 211, 153, 0.38); }
.gps-score-tag.retry { background: rgba(120, 53, 15, 0.85); color: #fde68a; border: 1px solid rgba(251, 191, 36, 0.48); }
.gps-score-tag.fail { background: rgba(136, 19, 55, 0.84); color: #fecdd3; border: 1px solid rgba(251, 113, 133, 0.48); }
.gps-score-tag.skip { background: rgba(30, 41, 59, 0.82); color: #cbd5e1; border: 1px solid rgba(148, 163, 184, 0.3); }

.gps-card-foot {
    padding: 8px 10px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    background: rgba(11, 16, 26, 0.92);
    border-top: 1px solid var(--gps-border-soft);
}
.gps-card-name {
    font-size: 12px;
    font-weight: 600;
    color: var(--gps-text);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.gps-card-meta {
    font-family: var(--gps-mono);
    font-size: 10.5px;
    color: var(--gps-muted);
    flex-shrink: 0;
}

/* Footer */
.gps-footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 9px 16px;
    border-top: 1px solid var(--gps-border-soft);
    background: rgba(8, 11, 17, 0.92);
    font-size: 11.5px;
    color: var(--gps-sub);
    flex-shrink: 0;
}
.gps-footer-right { display: flex; align-items: center; gap: 10px; }
.gps-engine-tag { font-family: var(--gps-mono); font-size: 10.5px; color: var(--gps-muted); }

/* Detail Lightbox Overlay */
.gps-detail {
    position: absolute;
    inset: 0;
    z-index: 30;
    background: rgba(7, 10, 16, 0.96);
    backdrop-filter: blur(14px);
    display: flex;
    flex-direction: column;
    padding: 16px 18px;
    gap: 12px;
}
.gps-detail[hidden] { display: none; }
.gps-detail-body {
    flex: 1 1 auto;
    min-height: 0;
    display: grid;
    grid-template-columns: 1fr 1.1fr;
    gap: 16px;
}
.gps-detail-art {
    border-radius: 12px;
    border: 1px solid var(--gps-border);
    display: grid;
    place-items: center;
    background-color: #0e1420;
    background-image:
        linear-gradient(45deg, rgba(255, 255, 255, 0.04) 25%, transparent 25%),
        linear-gradient(-45deg, rgba(255, 255, 255, 0.04) 25%, transparent 25%),
        linear-gradient(45deg, transparent 75%, rgba(255, 255, 255, 0.04) 75%),
        linear-gradient(-45deg, transparent 75%, rgba(255, 255, 255, 0.04) 75%);
    background-size: 20px 20px;
    background-position: 0 0, 0 10px, 10px -10px, -10px 0;
    overflow: hidden;
    padding: 18px;
}
.gps-detail-art img {
    max-width: 100%;
    max-height: 100%;
    object-fit: contain;
    filter: drop-shadow(0 14px 28px rgba(0, 0, 0, 0.55));
}
.gps-detail-scroll {
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding-right: 4px;
}
.gps-dim-row {
    display: grid;
    grid-template-columns: 92px 1fr 34px;
    align-items: center;
    gap: 8px;
    font-size: 11.5px;
}
.gps-dim-bar {
    height: 6px;
    border-radius: 99px;
    background: rgba(148, 163, 184, 0.14);
    overflow: hidden;
}
.gps-dim-bar > i {
    display: block;
    height: 100%;
    border-radius: 99px;
    background: linear-gradient(90deg, #38bdf8, #818cf8);
}
.gps-dim-bar > i.low { background: linear-gradient(90deg, #fb7185, #f59e0b); }
.gps-pre {
    margin: 0;
    padding: 9px 10px;
    border-radius: 8px;
    background: rgba(8, 11, 17, 0.9);
    border: 1px solid var(--gps-border-soft);
    font-family: var(--gps-mono);
    font-size: 11px;
    line-height: 1.5;
    color: #cbd5e1;
    white-space: pre-wrap;
    word-break: break-word;
    user-select: text;
}
`;

const RARITY_LABELS = {
    common: "普通",
    uncommon: "精良",
    rare: "稀有",
    epic: "史诗",
};

const DIM_LABELS = {
    subject_accuracy: "主体准确",
    style_consistency: "画风一致",
    composition_readability: "构图清晰",
    completeness: "结构完整",
    artifact_cleanliness: "画面干净",
};

const STAGES = [
    { idx: 1, key: "plan", num: "01", name: "导表与 Skill" },
    { idx: 2, key: "expand", num: "02", name: "Qwen 扩写" },
    { idx: 3, key: "render", num: "03", name: "Krea2 绘测" },
    { idx: 4, key: "matting", num: "04", name: "抠图与像素" },
    { idx: 5, key: "qc", num: "05", name: "画风审片" },
];

const STYLE_PRESETS = [
    { id: "generic_universal@v1", title: "通用纯净底座", desc: "最适合自训 LoRA" },
    { id: "casual_cartoon@v1", title: "欧美休闲卡通", desc: "厚重圆润色彩明快" },
    { id: "guofeng_wuxia@v1", title: "国风水墨武侠", desc: "东方仙侠青金水墨" },
    { id: "fantasy_handpainted@v1", title: "奇幻厚涂手绘", desc: "RPG 质感厚涂光影" },
];

const CATEGORIES = [
    ["weapon", "武器"], ["potion", "药水"], ["armor", "护甲"],
    ["chest", "宝箱"], ["crest", "徽章"], ["generic", "通用"],
];

const ICON_GEM = `<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 22 8.5 18 21 6 21 2 8.5 12 2"/><line x1="12" y1="22" x2="12" y2="8.5"/><polyline points="2 8.5 12 13 22 8.5"/></svg>`;
const ICON_FOLDER = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>`;
const ICON_SPARK = `<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2l2.4 7.2L22 12l-7.6 2.8L12 22l-2.4-7.2L2 12l7.6-2.8L12 2z"/></svg>`;

function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    const s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = STUDIO_CSS;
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

function countCsvRows(text) {
    const lines = String(text || "").split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    return Math.max(0, lines.length - 1);
}

class PropStudioProPanel {
    constructor(node) {
        this.node = node;
        this.mode = "csv";
        this.running = false;
        this.items = [];
        this.activeIndex = -1;
        this.activeStage = 0;
        this.stageRetry = false;
        this.lastOutputDir = "";
        this.lastSkillName = "";
        this.selectedDetailItem = null;

        this.widgetNames = [
            "csv_path", "csv_text", "single_name", "single_category", "single_description",
            "single_rarity", "single_target_size", "style_profile", "enable_lora",
            "lora_1", "lora_1_strength", "lora_1_trigger", "lora_2", "lora_2_strength",
            "lora_2_trigger", "custom_style_prompt", "custom_negative", "run_id",
            "start_row", "limit", "base_seed", "skip_completed",
            "enable_llm_expand", "enable_vlm_qc", "vlm_threshold", "auto_retry_limit",
        ];

        this._buildDOM();
        hideNativeWidgets(node, this.widgetNames);
        const minSize = [1240, 760];
        this.node.bgcolor = "#080b11";
        this.node.color = "#111827";
        this.node.boxcolor = "#38bdf8";

        const domWidget = node.addDOMWidget("prop_studio_pro_ui", "custom", this.root, {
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

    w(name) {
        return (this.node.widgets || []).find((x) => x.name === name);
    }

    get(name) {
        return this.w(name)?.value;
    }

    set(name, value, quiet = false) {
        const widget = this.w(name);
        if (!widget) return;
        widget.value = value;
        if (typeof widget.callback === "function") widget.callback(value);
        this.node.setDirtyCanvas?.(true, true);
        if (!quiet) this.sync();
    }

    _fillLoraSelect(selectEl, widgetName) {
        const opts = this.w(widgetName)?.options?.values || ["none"];
        selectEl.innerHTML = "";
        for (const opt of opts) {
            const o = document.createElement("option");
            o.value = opt;
            o.textContent = opt === "none" ? "不使用 LoRA（直通底座）" : opt;
            selectEl.append(o);
        }
    }

    _buildDOM() {
        this.root = el("div", "gps-root");
        for (const ev of ["mousedown", "pointerdown", "wheel", "keydown", "contextmenu"]) {
            this.root.addEventListener(ev, (e) => e.stopPropagation());
        }

        // Header
        const header = el("header", "gps-header");
        const brand = el("div", "gps-brand");
        const emblem = el("div", "gps-emblem");
        emblem.innerHTML = ICON_GEM;
        const titles = el("div");
        titles.append(el("div", "gps-eyebrow", "GAMEASSET-FLOW · PRODUCTION STUDIO"));
        const titleRow = el("div", "gps-title-row");
        titleRow.append(
            el("div", "gps-title", "道具批量工坊 Pro"),
            el("div", "gps-subtitle", "单节点全流程 · 双 Skill 约束 · 实时画风审片与原地返修"),
        );
        titles.append(titleRow);
        brand.append(emblem, titles);

        const hRight = el("div", "gps-header-right");
        this.skillPill = el("span", "gps-skill-pill muted", "通用底座模式");
        this.statusPill = el("span", "gps-status-pill");
        this.statusDot = el("i", "gps-status-dot");
        this.statusText = el("span", "", "准备就绪");
        this.statusPill.append(this.statusDot, this.statusText);
        hRight.append(this.skillPill, this.statusPill);
        header.append(brand, hRight);

        // Main 2-column body
        const main = el("div", "gps-main");
        const left = el("aside", "gps-left");
        const right = el("section", "gps-right");

        // --- LEFT 01: Input Mode ---
        const secIn = el("div", "gps-sec");
        secIn.innerHTML = `<div class="gps-sec-head"><span>01 <b>需求输入</b></span><span class="gps-hint">支持拖表或中文手填</span></div>`;
        const seg = el("div", "gps-seg");
        this.btnCsv = el("button", "gps-seg-btn active", "导表批量（CSV）");
        this.btnCsv.type = "button";
        this.btnManual = el("button", "gps-seg-btn", "单件手填描述");
        this.btnManual.type = "button";
        this.btnCsv.addEventListener("click", () => {
            this.mode = "csv";
            this.set("single_description", "", true);
            this.sync();
        });
        this.btnManual.addEventListener("click", () => {
            this.mode = "manual";
            this.set("csv_text", "", true);
            this.sync();
        });
        seg.append(this.btnCsv, this.btnManual);

        // CSV Dropzone
        this.csvPane = el("div", "gps-dropzone");
        this.fileInput = el("input");
        this.fileInput.type = "file";
        this.fileInput.accept = ".csv,text/csv";
        this.fileInput.hidden = true;
        this.fileInput.addEventListener("change", () => {
            const f = this.fileInput.files?.[0];
            if (f) this._readCsvFile(f);
            this.fileInput.value = "";
        });
        const dropTop = el("div", "gps-drop-top");
        this.csvNameEl = el("div", "gps-file-name", "examples/medieval_knight_props.csv");
        this.csvBadge = el("span", "gps-hint", "拖入 .csv 覆盖");
        dropTop.append(this.csvNameEl, this.csvBadge);
        const dropActs = el("div", "gps-drop-actions");
        const btnPick = el("button", "gps-btn-ghost", "选择本地 CSV");
        btnPick.type = "button";
        btnPick.addEventListener("click", () => this.fileInput.click());
        const btnKnight = el("button", "gps-btn-ghost", "骑士 10 件示例表");
        btnKnight.type = "button";
        btnKnight.addEventListener("click", () => {
            this.set("csv_text", "", true);
            this.set("csv_path", "examples/medieval_knight_props.csv");
        });
        const btnClearCsv = el("button", "gps-btn-ghost", "清空拖入");
        btnClearCsv.type = "button";
        btnClearCsv.addEventListener("click", () => this.set("csv_text", ""));
        dropActs.append(btnPick, btnKnight, btnClearCsv);
        this.csvPane.append(this.fileInput, dropTop, dropActs);
        this.csvPane.addEventListener("dragover", (e) => { e.preventDefault(); this.csvPane.classList.add("dragover"); });
        this.csvPane.addEventListener("dragleave", () => this.csvPane.classList.remove("dragover"));
        this.csvPane.addEventListener("drop", (e) => {
            e.preventDefault();
            this.csvPane.classList.remove("dragover");
            const f = e.dataTransfer?.files?.[0];
            if (f) this._readCsvFile(f);
        });

        // Manual Single Item Pane
        this.manualPane = el("div", "gps-box");
        this.manualPane.hidden = true;
        const mRow = el("div", "gps-grid-2");
        this.mName = el("input", "gps-input");
        this.mName.placeholder = "道具名称（如：狮心圣剑）";
        this.mName.addEventListener("input", () => this.set("single_name", this.mName.value, true));
        this.mCat = el("input", "gps-input");
        this.mCat.placeholder = "品类（weapon/armor…）";
        this.mCat.addEventListener("input", () => this.set("single_category", this.mCat.value, true));
        mRow.append(this.mName, this.mCat);

        const catChips = el("div", "gps-chips");
        this.catBtns = [];
        for (const [k, label] of CATEGORIES) {
            const b = el("button", "gps-chip", label);
            b.type = "button";
            b.dataset.val = k;
            b.addEventListener("click", () => this.set("single_category", k));
            catChips.append(b);
            this.catBtns.push(b);
        }
        this.mDesc = el("textarea", "gps-textarea");
        this.mDesc.placeholder = "输入中文画面描述，例如：厚重黄金狮头浮雕中世纪圆盾，蓝底镶金边…";
        this.mDesc.addEventListener("input", () => this.set("single_description", this.mDesc.value, true));

        const mFoot = el("div", "gps-between");
        const rarChips = el("div", "gps-chips");
        this.rarBtns = [];
        for (const [k, label] of Object.entries(RARITY_LABELS)) {
            const b = el("button", "gps-chip", label);
            b.type = "button";
            b.dataset.val = k;
            b.addEventListener("click", () => this.set("single_rarity", k));
            rarChips.append(b);
            this.rarBtns.push(b);
        }
        const szChips = el("div", "gps-chips");
        this.szBtns = [];
        for (const sz of ["256", "512"]) {
            const b = el("button", "gps-chip", `${sz}px`);
            b.type = "button";
            b.dataset.val = sz;
            b.addEventListener("click", () => this.set("single_target_size", sz));
            szChips.append(b);
            this.szBtns.push(b);
        }
        mFoot.append(rarChips, szChips);
        this.manualPane.append(mRow, catChips, this.mDesc, mFoot);

        secIn.append(seg, this.csvPane, this.manualPane);

        // --- LEFT 02: Style & LoRA ---
        const secStyle = el("div", "gps-sec");
        secStyle.innerHTML = `<div class="gps-sec-head"><span>02 <b>画风与 Krea 2 LoRA</b></span><span class="gps-hint">自动匹配扩写 + 画风审片 Skill</span></div>`;
        const sGrid = el("div", "gps-style-grid");
        this.styleCards = [];
        for (const p of STYLE_PRESETS) {
            const c = el("button", "gps-style-card");
            c.type = "button";
            c.dataset.id = p.id;
            c.innerHTML = `<strong>${p.title}</strong><span>${p.desc}</span>`;
            c.addEventListener("click", () => this.set("style_profile", p.id));
            sGrid.append(c);
            this.styleCards.push(c);
        }
        const loraBox = el("div", "gps-box");
        const loraTop = el("div", "gps-between");
        const swLora = el("label", "gps-switch");
        this.swEnableLora = el("input");
        this.swEnableLora.type = "checkbox";
        this.swEnableLora.addEventListener("change", () => this.set("enable_lora", this.swEnableLora.checked));
        swLora.append(this.swEnableLora, el("span", "", "挂载 Krea 2 LoRA"));
        this.loraHint = el("span", "gps-hint", "自动识别 Skill");
        loraTop.append(swLora, this.loraHint);

        this.lora1Sel = el("select", "gps-select");
        this._fillLoraSelect(this.lora1Sel, "lora_1");
        this.lora1Sel.addEventListener("change", () => this.set("lora_1", this.lora1Sel.value));

        const s1Row = el("div", "gps-range-row");
        s1Row.append(el("span", "", "权重"));
        this.lora1Range = el("input");
        this.lora1Range.type = "range";
        this.lora1Range.min = "0";
        this.lora1Range.max = "1.5";
        this.lora1Range.step = "0.05";
        this.lora1Val = el("span", "gps-range-val", "0.90");
        this.lora1Range.addEventListener("input", () => {
            const v = Number(this.lora1Range.value);
            this.lora1Val.textContent = v.toFixed(2);
            this.set("lora_1_strength", v, true);
        });
        s1Row.append(this.lora1Range, this.lora1Val);
        loraBox.append(loraTop, this.lora1Sel, s1Row);
        secStyle.append(sGrid, loraBox);

        // --- LEFT 03: Batch Count, Auto-Retry & CTA ---
        const secRun = el("div", "gps-sec");
        const batchBox = el("div", "gps-box");

        const cntRow = el("div", "gps-between");
        cntRow.append(el("span", "gps-hint", "批量条数"));
        const cntRight = el("div", "gps-row");
        const numStep = el("div", "gps-stepper-num");
        const btnMinus = el("button", "", "−");
        btnMinus.type = "button";
        btnMinus.addEventListener("click", () => this.set("limit", Math.max(0, Number(this.get("limit") || 0) - 1)));
        this.limitNum = el("span", "", "3");
        const btnPlus = el("button", "", "+");
        btnPlus.type = "button";
        btnPlus.addEventListener("click", () => this.set("limit", Number(this.get("limit") || 0) + 1));
        numStep.append(btnMinus, this.limitNum, btnPlus);

        const limChips = el("div", "gps-chips");
        this.limBtns = [];
        for (const [val, txt] of [[3, "3件"], [6, "6件"], [10, "10件"], [0, "全部"]]) {
            const b = el("button", "gps-chip", txt);
            b.type = "button";
            b.dataset.val = String(val);
            b.addEventListener("click", () => this.set("limit", val));
            limChips.append(b);
            this.limBtns.push(b);
        }
        cntRight.append(numStep, limChips);
        cntRow.append(cntRight);

        const retryRow = el("div", "gps-between");
        retryRow.append(el("span", "gps-hint", "不合格自动换种子返修"));
        const rChips = el("div", "gps-chips");
        this.retryBtns = [];
        for (const [val, txt] of [[0, "关闭"], [1, "1轮"], [2, "2轮"], [3, "3轮"]]) {
            const b = el("button", "gps-chip", txt);
            b.type = "button";
            b.dataset.val = String(val);
            b.addEventListener("click", () => this.set("auto_retry_limit", val));
            rChips.append(b);
            this.retryBtns.push(b);
        }
        retryRow.append(rChips);
        batchBox.append(cntRow, retryRow);

        this.btnRun = el("button", "gps-cta");
        this.btnRun.type = "button";
        this.btnRun.innerHTML = `${ICON_SPARK}<span>开始生成套图</span><span class="gps-cta-sub">本地实时运行</span>`;
        this.btnRun.addEventListener("click", () => {
            if (typeof app.queuePrompt === "function") app.queuePrompt(0, 1);
        });

        // Advanced Drawer
        this.advToggle = el("button", "gps-adv-toggle");
        this.advToggle.type = "button";
        this.advToggle.innerHTML = `<span>高级参数（双图画风审片 / 批次名 / 种子 / 槽位 2）</span><span>▾</span>`;
        this.advDrawer = el("div", "gps-adv-drawer");
        this.advDrawer.hidden = true;
        this.advToggle.addEventListener("click", () => {
            this.advDrawer.hidden = !this.advDrawer.hidden;
            this.advToggle.lastElementChild.textContent = this.advDrawer.hidden ? "▾" : "▴";
        });

        const swExpandRow = el("div", "gps-between");
        const swExp = el("label", "gps-switch");
        this.swExpand = el("input");
        this.swExpand.type = "checkbox";
        this.swExpand.addEventListener("change", () => this.set("enable_llm_expand", this.swExpand.checked));
        swExp.append(this.swExpand, el("span", "", "Qwen3-VL 智能扩写（含 LoRA Skill）"));
        swExpandRow.append(swExp);

        const swQcRow = el("div", "gps-between");
        const swQc = el("label", "gps-switch");
        this.swVlmQc = el("input");
        this.swVlmQc.type = "checkbox";
        this.swVlmQc.addEventListener("change", () => this.set("enable_vlm_qc", this.swVlmQc.checked));
        swQc.append(this.swVlmQc, el("span", "", "双图画风审片（红线）"));
        this.thrInp = el("input", "gps-input");
        this.thrInp.type = "number";
        this.thrInp.min = "50";
        this.thrInp.max = "100";
        this.thrInp.style.width = "64px";
        this.thrInp.addEventListener("change", () => this.set("vlm_threshold", Math.max(50, Math.min(100, Number(this.thrInp.value) || 85))));
        swQcRow.append(swQc, this.thrInp);

        const swSkipRow = el("div", "gps-between");
        const swSk = el("label", "gps-switch");
        this.swSkip = el("input");
        this.swSkip.type = "checkbox";
        this.swSkip.addEventListener("change", () => this.set("skip_completed", this.swSkip.checked));
        swSk.append(this.swSkip, el("span", "", "断点续跑（跳过已过关件）"));
        swSkipRow.append(swSk);

        const runGrid = el("div", "gps-grid-2");
        const fRun = el("label", "gps-field");
        fRun.append(el("span", "", "批次目录名 (run_id)"));
        this.runIdInp = el("input", "gps-input");
        this.runIdInp.addEventListener("input", () => this.set("run_id", this.runIdInp.value, true));
        fRun.append(this.runIdInp);
        const fSeed = el("label", "gps-field");
        fSeed.append(el("span", "", "基准随机种子"));
        this.seedInp = el("input", "gps-input");
        this.seedInp.type = "number";
        this.seedInp.addEventListener("change", () => this.set("base_seed", Math.max(0, Number(this.seedInp.value) || 0)));
        fSeed.append(this.seedInp);
        runGrid.append(fRun, fSeed);

        const startGrid = el("div", "gps-grid-2");
        const fStart = el("label", "gps-field");
        fStart.append(el("span", "", "起始行 (start_row)"));
        this.startInp = el("input", "gps-input");
        this.startInp.type = "number";
        this.startInp.min = "1";
        this.startInp.addEventListener("change", () => this.set("start_row", Math.max(1, Number(this.startInp.value) || 1)));
        fStart.append(this.startInp);
        const fTrig = el("label", "gps-field");
        fTrig.append(el("span", "", "LoRA 触发词（留空自动填）"));
        this.trig1Inp = el("input", "gps-input");
        this.trig1Inp.placeholder = "例如：DXD";
        this.trig1Inp.addEventListener("input", () => this.set("lora_1_trigger", this.trig1Inp.value, true));
        fTrig.append(this.trig1Inp);
        startGrid.append(fStart, fTrig);

        const fCustom = el("label", "gps-field");
        fCustom.append(el("span", "", "自由画风覆盖（可选）"));
        this.customStyleInp = el("input", "gps-input");
        this.customStyleInp.placeholder = "留空使用所选预设或 LoRA Skill";
        this.customStyleInp.addEventListener("input", () => this.set("custom_style_prompt", this.customStyleInp.value, true));
        fCustom.append(this.customStyleInp);

        const fL2 = el("label", "gps-field");
        fL2.append(el("span", "", "叠加 LoRA 槽位 2（可选）"));
        this.lora2Sel = el("select", "gps-select");
        this._fillLoraSelect(this.lora2Sel, "lora_2");
        this.lora2Sel.addEventListener("change", () => this.set("lora_2", this.lora2Sel.value));
        fL2.append(this.lora2Sel);

        this.advDrawer.append(swExpandRow, swQcRow, swSkipRow, runGrid, startGrid, fCustom, fL2);
        secRun.append(batchBox, this.btnRun, this.advToggle, this.advDrawer);

        left.append(secIn, secStyle, secRun);

        // --- RIGHT TOP: 5-Stage Live Pipeline Monitor ---
        const pipe = el("div", "gps-pipeline");
        const stagesRow = el("div", "gps-stages");
        this.stageEls = [];
        for (const st of STAGES) {
            const card = el("div", "gps-stage");
            const num = el("div", "gps-stage-num");
            num.innerHTML = `<span>STEP ${st.num}</span><span class="gps-stage-icon">○</span>`;
            const name = el("div", "gps-stage-name", st.name);
            card.append(num, name);
            stagesRow.append(card);
            this.stageEls.push({ card, icon: num.querySelector(".gps-stage-icon"), idx: st.idx });
        }
        const track = el("div", "gps-prog-track");
        this.progFill = el("div", "gps-prog-fill");
        track.append(this.progFill);

        const ticker = el("div", "gps-live-ticker");
        this.tickerMsg = el("div", "gps-ticker-msg", "等待开始：选择表格或手填描述，点击左侧按钮启动五步自动化管线。");
        this.tickerCount = el("div", "gps-ticker-count", "0 / 0");
        ticker.append(this.tickerMsg, this.tickerCount);
        pipe.append(stagesRow, track, ticker);

        // --- RIGHT MAIN: Live Gallery ---
        const galWrap = el("div", "gps-gallery-wrap");
        const galHead = el("div", "gps-gallery-head");
        galHead.innerHTML = `<span><b>实时成品画廊</b> · 完成一张，呈现一张</span><span class="gps-hint">点击卡片查看 5 维质检与生效提示词</span>`;
        this.gallery = el("div", "gps-gallery");
        galWrap.append(galHead, this.gallery);

        right.append(pipe, galWrap);
        main.append(left, right);

        // Footer
        const footer = el("footer", "gps-footer");
        this.footLeft = el("div", "", "输出目录：GameAsset-Flow/prop_studio_demo");
        const fRight = el("div", "gps-footer-right");
        this.btnOpenDir = el("button", "gps-btn-open");
        this.btnOpenDir.type = "button";
        this.btnOpenDir.innerHTML = `${ICON_FOLDER}<span>打开本地成品目录</span>`;
        this.btnOpenDir.addEventListener("click", () => this._openOutputDir());
        fRight.append(el("span", "gps-engine-tag", "Qwen3-VL × Krea2 × BiRefNet"), this.btnOpenDir);
        footer.append(this.footLeft, fRight);

        // Detail Lightbox Overlay
        this.detail = el("div", "gps-detail");
        this.detail.hidden = true;
        const dTop = el("div", "gps-between");
        const btnBack = el("button", "gps-btn-ghost", "← 返回成品画廊");
        btnBack.type = "button";
        btnBack.addEventListener("click", () => { this.detail.hidden = true; });
        this.detailTitle = el("div", "gps-title", "道具详情");
        this.detailDl = el("a", "gps-btn-open", "下载透明 PNG ↗");
        dTop.append(btnBack, this.detailTitle, this.detailDl);

        const dBody = el("div", "gps-detail-body");
        const dArt = el("div", "gps-detail-art");
        this.detailImg = el("img");
        dArt.append(this.detailImg);
        this.detailInfo = el("div", "gps-detail-scroll");
        dBody.append(dArt, this.detailInfo);
        this.detail.append(dTop, dBody);

        this.root.append(header, main, footer, this.detail);
        this._renderEmptySlots();
    }

    _readCsvFile(file) {
        const reader = new FileReader();
        reader.onload = () => {
            const text = String(reader.result || "");
            this.mode = "csv";
            this.set("single_description", "", true);
            this.set("csv_text", text);
            this.csvNameEl.textContent = `已拖入：${file.name}`;
        };
        reader.readAsText(file, "utf-8");
    }

    async _openOutputDir() {
        const dir = this.lastOutputDir || `GameAsset-Flow/${String(this.get("run_id") || "prop_studio_demo").trim()}`;
        try {
            const res = await fetch("/gameasset/open_output_dir", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ output_dir: dir }),
            });
            const data = await res.json();
            if (data?.ok) {
                this.footLeft.textContent = `✓ 已在文件管理器打开：${data.opened}`;
            } else {
                this.footLeft.textContent = `打开失败：${data?.error || "目录不存在"}`;
            }
        } catch (err) {
            this.footLeft.textContent = `打开目录失败：${err}`;
        }
    }

    _bindEvents() {
        this._onProgress = (ev) => {
            const d = ev?.detail;
            if (!d) return;
            if (d.node_id && String(d.node_id) !== String(this.node.id)) return;
            this._handleProgressEvent(d);
        };
        this._onExecErr = () => {
            this.running = false;
            this._setStatus("运行中断", "warn");
            this._updateCta();
        };
        api.addEventListener(EVENT_PROGRESS, this._onProgress);
        api.addEventListener("execution_error", this._onExecErr);
        api.addEventListener("execution_interrupted", this._onExecErr);
    }

    destroy() {
        api.removeEventListener(EVENT_PROGRESS, this._onProgress);
        api.removeEventListener("execution_error", this._onExecErr);
        api.removeEventListener("execution_interrupted", this._onExecErr);
    }

    _setStatus(text, tone = "idle") {
        this.statusText.textContent = text;
        this.statusPill.className = `gps-status-pill ${tone === "idle" ? "" : tone}`.trim();
    }

    _updateCta() {
        if (this.running) {
            this.btnRun.classList.add("running");
            this.btnRun.innerHTML = `${ICON_SPARK}<span>流水线运行中…</span><span class="gps-cta-sub">实时推送每步进度</span>`;
        } else {
            this.btnRun.classList.remove("running");
            this.btnRun.innerHTML = `${ICON_SPARK}<span>开始生成套图</span><span class="gps-cta-sub">本地实时运行</span>`;
        }
    }

    _updateStages(activeIdx, { allDone = false, isRetry = false } = {}) {
        this.activeStage = activeIdx;
        this.stageRetry = isRetry;
        for (const st of this.stageEls) {
            st.card.classList.remove("active", "done", "retry");
            if (allDone) {
                st.card.classList.add("done");
                st.icon.textContent = "✓";
            } else if (isRetry && st.idx === 5) {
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

    _handleProgressEvent(d) {
        if (d.event === "run_start") {
            this.running = true;
            this.activeIndex = 0;
            this.lastOutputDir = d.output_dir || "";
            this.lastSkillName = d.skill_name || "";
            this.items = (d.items || []).map((it) => ({ ...it, liveNote: "" }));
            this._setStatus(`运行中 0/${d.total}`, "running");
            this._updateCta();
            this._updateStages(1);
            this.progFill.style.width = "4%";
            this.tickerCount.textContent = `0 / ${d.total}`;
            this.tickerMsg.textContent = `批次 ${d.run_id} 启动 · 共 ${d.total} 件` + (d.has_anchor ? " · 已启用双图画风标杆审片" : "");
            if (d.skill_name) {
                this.skillPill.className = "gps-skill-pill";
                this.skillPill.textContent = `✦ ${d.skill_name}` + (d.has_anchor ? " · 双图对标" : "");
            }
            this.footLeft.textContent = `输出目录：${this.lastOutputDir}`;
            this._renderGallery();
        } else if (d.event === "stage") {
            this.running = true;
            this.activeIndex = typeof d.index === "number" ? d.index : this.activeIndex;
            this._updateStages(d.stage_idx || 1);
            const pct = Math.max(4, Math.min(99, Math.round((d.progress || 0) * 100)));
            this.progFill.style.width = `${pct}%`;
            this.tickerMsg.textContent = d.detail || d.stage_label || "";
            const doneCnt = this.items.filter((x) => ["completed", "needs_review", "skipped"].includes(x.status)).length;
            this.tickerCount.textContent = `${doneCnt} / ${d.total || this.items.length}`;
            if (this.items[this.activeIndex] && !["completed", "needs_review", "skipped"].includes(this.items[this.activeIndex].status)) {
                this.items[this.activeIndex].liveNote = d.stage_label || "处理中…";
                this._renderGallery();
            }
        } else if (d.event === "item_retry") {
            const idx = d.index;
            this._updateStages(5, { isRetry: true });
            this.tickerMsg.textContent = `↻ [${idx + 1}/${d.total}] ${d.name} · ${d.reason} → 自动换种子 (seed=${d.next_seed}) 第 ${d.next_attempt} 轮返修中…`;
            if (this.items[idx]) {
                this.items[idx] = {
                    ...this.items[idx],
                    status: "retrying",
                    attempts: d.next_attempt,
                    preview_url: d.preview_url || this.items[idx].preview_url,
                    liveNote: `↻ 第${d.attempt}轮拦截 · 返修第${d.next_attempt}轮`,
                    retryReason: d.reason,
                };
                this._renderGallery();
            }
        } else if (d.event === "item_done") {
            const idx = d.index;
            if (idx >= 0 && idx < this.items.length) {
                this.items[idx] = { ...this.items[idx], ...d, liveNote: "" };
            } else {
                this.items.push(d);
            }
            const doneCnt = this.items.filter((x) => ["completed", "needs_review", "skipped"].includes(x.status)).length;
            const total = d.total || this.items.length;
            this.progFill.style.width = `${Math.round((doneCnt / Math.max(1, total)) * 100)}%`;
            this.tickerCount.textContent = `${doneCnt} / ${total}`;
            this._setStatus(`运行中 ${doneCnt}/${total}`, "running");
            this._renderGallery();
        } else if (d.event === "run_done") {
            this.applyRunSummary(d);
        }
    }

    applyRunSummary(d) {
        if (!d) return;
        this.running = false;
        this.activeIndex = -1;
        this.lastOutputDir = d.output_dir || this.lastOutputDir;
        if (Array.isArray(d.items) && d.items.length) {
            this.items = d.items;
        }
        this._updateStages(5, { allDone: true });
        this.progFill.style.width = "100%";
        const okAll = (d.needs_review || 0) === 0;
        this._setStatus(okAll ? `已完成 ${d.total}/${d.total}` : `完成 · 待复核 ${d.needs_review}`, okAll ? "done" : "warn");
        this._updateCta();
        this.tickerCount.textContent = `${d.total} / ${d.total}`;
        const retryTxt = d.retried ? ` · 自动返修 ${d.retried} 件` : "";
        const skipTxt = d.skipped ? ` · 复用跳过 ${d.skipped} 件` : "";
        this.tickerMsg.textContent = `全部完成（耗时 ${d.total_sec ?? "?"}s）：通过 ${d.passed ?? 0} 件${skipTxt}${retryTxt}` +
            (d.needs_review ? ` · 待复核 ${d.needs_review} 件` : "");
        this.footLeft.textContent = `✓ 已归档至 ${this.lastOutputDir}（共 ${d.total} 件 · 含 64/128 缩略图与 manifest.json）`;
        this._renderGallery();
    }

    onExecutedMessage(message) {
        const runData = message?.studio_run?.[0];
        if (runData) this.applyRunSummary(runData);
        else if (message?.output_dir?.[0]) {
            this.lastOutputDir = String(message.output_dir[0]);
            this.footLeft.textContent = `输出目录：${this.lastOutputDir}`;
        }
    }

    _renderEmptySlots() {
        const count = Math.max(3, Math.min(9, Number(this.get("limit") || 3) || 6));
        this.gallery.innerHTML = "";
        for (let i = 0; i < count; i++) {
            const card = el("div", "gps-card");
            card.innerHTML = `
                <div class="gps-card-stage">
                    <span class="gps-card-idx">${String(i + 1).padStart(2, "0")}</span>
                    <div class="gps-card-empty">${ICON_GEM}<span>等待流水线生成</span></div>
                </div>
                <div class="gps-card-foot">
                    <span class="gps-card-name">道具槽位 ${String(i + 1).padStart(2, "0")}</span>
                    <span class="gps-card-meta">待规划</span>
                </div>
            `;
            this.gallery.append(card);
        }
    }

    _renderGallery() {
        if (!this.items.length) {
            this._renderEmptySlots();
            return;
        }
        this.gallery.innerHTML = "";
        this.items.forEach((it, idx) => {
            const card = el("button", "gps-card");
            card.type = "button";
            if (it.status === "retrying") card.classList.add("retrying");
            else if (it.status === "needs_review") card.classList.add("review");
            else if (this.running && idx === this.activeIndex && it.status === "pending") card.classList.add("active");

            const rarity = it.rarity || "common";
            const rLabel = RARITY_LABELS[rarity] || rarity;
            const vlm = it.vlm_qc;
            const styleScore = vlm?.dimensions?.style_consistency;

            let badgeHtml = "";
            if (it.status === "completed") {
                const retryTag = it.retried ? `↻第${it.attempts}轮过关 · ` : "✓ ";
                const scoreTxt = vlm?.enabled
                    ? `${retryTag}总${vlm.score ?? "?"} · 画风${styleScore ?? "?"}`
                    : `${retryTag}像素门禁通过`;
                badgeHtml = `<span class="gps-score-tag ok">${scoreTxt}</span>`;
            } else if (it.status === "retrying") {
                badgeHtml = `<span class="gps-score-tag retry">${it.liveNote || "↻ 自动换种子返修中…"}</span>`;
            } else if (it.status === "needs_review") {
                const scoreTxt = vlm?.enabled ? `总${vlm.score ?? "?"} · 画风${styleScore ?? "?"}` : "像素未达标";
                badgeHtml = `<span class="gps-score-tag fail">⚠ 拦截（第${it.attempts || 1}轮 · ${scoreTxt}）</span>`;
            } else if (it.status === "skipped") {
                badgeHtml = `<span class="gps-score-tag skip">✓ 已复用上次过关成品</span>`;
            } else if (it.liveNote) {
                badgeHtml = `<span class="gps-score-tag skip">${it.liveNote}</span>`;
            }

            const imgHtml = it.preview_url
                ? `<img src="${it.preview_url}" alt="${it.name || ""}" loading="lazy">`
                : `<div class="gps-card-empty">${ICON_GEM}<span>${it.liveNote || "队列等待中"}</span></div>`;

            card.innerHTML = `
                <div class="gps-card-stage">
                    <span class="gps-card-idx">${String(idx + 1).padStart(2, "0")}</span>
                    <span class="gps-rarity ${rarity}">${rLabel}</span>
                    ${imgHtml}
                    ${badgeHtml}
                </div>
                <div class="gps-card-foot">
                    <span class="gps-card-name">${it.name || it.asset_id || `道具 ${idx + 1}`}</span>
                    <span class="gps-card-meta">${it.duration_sec ? `${it.duration_sec}s` : (it.status === "skipped" ? "缓存" : "↗")}</span>
                </div>
            `;
            card.addEventListener("click", () => {
                if (it.preview_url) this._openDetail(it);
            });
            this.gallery.append(card);
        });
    }

    _openDetail(it) {
        this.selectedDetailItem = it;
        this.detailTitle.textContent = `${it.name || it.asset_id}（${RARITY_LABELS[it.rarity] || it.rarity} · 第 ${it.attempts || 1} 轮）`;
        this.detailImg.src = it.preview_url;
        this.detailDl.href = it.preview_url;
        this.detailDl.download = `${it.asset_id || "prop"}.png`;

        this.detailInfo.innerHTML = "";

        // Summary box
        const metaBox = el("div", "gps-box");
        const vlm = it.vlm_qc || {};
        const gate = it.rule_gate || {};
        const statusLabel = it.status === "completed" ? "✓ 双门禁通过" : (it.status === "skipped" ? "✓ 已复用过关成品" : "⚠ 门禁拦截待复核");
        metaBox.innerHTML = `
            <div class="gps-between"><b>${statusLabel}</b><span class="gps-hint">seed=${it.seed ?? "-"} · ${it.target_size || 512}px · 耗时 ${it.duration_sec ?? 0}s</span></div>
            <div class="gps-hint">文件：${it.selected_file || "-"}</div>
            <div class="gps-hint">像素门禁：${gate.passed ? "通过" : "未过"} · 占比 ${gate.alpha_coverage != null ? `${(gate.alpha_coverage * 100).toFixed(1)}%` : "-"} · 白边 ${gate.edge_halo_ratio != null ? `${(gate.edge_halo_ratio * 100).toFixed(2)}%` : "-"}</div>
            ${vlm.qc_skill ? `<div class="gps-hint" style="color:#7dd3fc">画风审片 Skill：${vlm.style_name || vlm.qc_skill}${vlm.reference_used ? "（已启用 2×2 标杆双图对标）" : ""}</div>` : ""}
        `;
        this.detailInfo.append(metaBox);

        // 5-Dim Visual QC bars
        if (vlm.enabled && vlm.dimensions && Object.keys(vlm.dimensions).length) {
            const dimBox = el("div", "gps-box");
            dimBox.append(el("div", "gps-between", ""));
            dimBox.firstElementChild.innerHTML = `<b>Qwen3-VL 五维视觉审片（总分 ${vlm.score ?? "-"}）</b><span class="gps-hint">画风红线 >= ${vlm.min_style_score ?? 85}</span>`;
            for (const [k, label] of Object.entries(DIM_LABELS)) {
                const val = Number(vlm.dimensions[k] ?? 0);
                const row = el("div", "gps-dim-row");
                const isLow = (k === "style_consistency" && val < (vlm.min_style_score || 85)) || val < 80;
                row.innerHTML = `
                    <span style="color:${k === "style_consistency" ? "#7dd3fc" : "#94a3b8"}">${label}</span>
                    <div class="gps-dim-bar"><i class="${isLow ? "low" : ""}" style="width:${Math.max(0, Math.min(100, val))}%"></i></div>
                    <span style="font-family:var(--gps-mono);text-align:right;color:${isLow ? "#fb7185" : "#e2e8f0"}">${val}</span>
                `;
                dimBox.append(row);
            }
            if ((vlm.hard_failures || []).length) {
                dimBox.append(el("div", "gps-hint", `一票否决项：${vlm.hard_failures.join(" ; ")}`));
            }
            if ((vlm.issues || []).length) {
                dimBox.append(el("div", "gps-hint", `审片备注：${vlm.issues.join(" ; ")}`));
            }
            this.detailInfo.append(dimBox);
        }

        // Expanded prompt box
        const pBox = el("div", "gps-box");
        const pHead = el("div", "gps-between");
        pHead.append(el("b", "", "生效英文提示词（Qwen3-VL 扩写结果）"));
        const btnCopy = el("button", "gps-btn-ghost", "复制提示词");
        btnCopy.type = "button";
        btnCopy.addEventListener("click", async () => {
            try {
                await navigator.clipboard.writeText(it.final_prompt || "");
                btnCopy.textContent = "✓ 已复制";
                setTimeout(() => { btnCopy.textContent = "复制提示词"; }, 1400);
            } catch { /* ignore */ }
        });
        pHead.append(btnCopy);
        pBox.append(pHead, el("pre", "gps-pre", it.final_prompt || "(暂无提示词记录)"));
        this.detailInfo.append(pBox);

        this.detail.hidden = false;
    }

    sync() {
        const hasManual = Boolean(String(this.get("single_description") || "").trim());
        const hasInlineCsv = Boolean(String(this.get("csv_text") || "").trim());
        if (hasManual && !hasInlineCsv) this.mode = "manual";

        this.btnCsv.classList.toggle("active", this.mode === "csv");
        this.btnManual.classList.toggle("active", this.mode === "manual");
        this.csvPane.hidden = this.mode !== "csv";
        this.manualPane.hidden = this.mode !== "manual";

        if (hasInlineCsv) {
            const rows = countCsvRows(this.get("csv_text"));
            this.csvBadge.textContent = `已载入 ${rows} 条`;
        } else {
            this.csvNameEl.textContent = String(this.get("csv_path") || "examples/medieval_knight_props.csv");
            this.csvBadge.textContent = "可拖拽 .csv 替换";
        }

        this.mName.value = String(this.get("single_name") || "");
        this.mCat.value = String(this.get("single_category") || "weapon");
        this.mDesc.value = String(this.get("single_description") || "");
        for (const b of this.catBtns) b.classList.toggle("active", b.dataset.val === this.mCat.value);
        for (const b of this.rarBtns) b.classList.toggle("active", b.dataset.val === String(this.get("single_rarity") || "rare"));
        for (const b of this.szBtns) b.classList.toggle("active", b.dataset.val === String(this.get("single_target_size") || "512"));

        const curStyle = String(this.get("style_profile") || "generic_universal@v1");
        for (const c of this.styleCards) c.classList.toggle("active", c.dataset.id === curStyle);

        const enLora = Boolean(this.get("enable_lora"));
        this.swEnableLora.checked = enLora;
        const l1 = String(this.get("lora_1") || "none");
        this.lora1Sel.value = l1;
        this.lora1Sel.disabled = !enLora;
        const s1 = Number(this.get("lora_1_strength") ?? 0.9);
        this.lora1Range.value = String(s1);
        this.lora1Range.disabled = !enLora;
        this.lora1Val.textContent = s1.toFixed(2);

        const isDxd = enLora && l1.toLowerCase().includes("krea2_dxd_oka");
        if (!this.running) {
            if (isDxd) {
                this.skillPill.className = "gps-skill-pill";
                this.skillPill.textContent = "✦ DXD 欧卡双 Skill · 标杆审片就绪";
                this.loraHint.textContent = "已匹配 DXD Skill";
            } else if (enLora && l1 !== "none") {
                this.skillPill.className = "gps-skill-pill";
                this.skillPill.textContent = `✦ LoRA: ${l1.replace(/\.safetensors$/i, "")}`;
                this.loraHint.textContent = "自定义 LoRA";
            } else {
                this.skillPill.className = "gps-skill-pill muted";
                this.skillPill.textContent = "通用底座模式";
                this.loraHint.textContent = "LoRA 已关闭";
            }
        }

        const lim = Number(this.get("limit") ?? 3);
        this.limitNum.textContent = lim === 0 ? "全" : String(lim);
        for (const b of this.limBtns) b.classList.toggle("active", Number(b.dataset.val) === lim);

        const retryLim = Number(this.get("auto_retry_limit") ?? 2);
        for (const b of this.retryBtns) b.classList.toggle("active", Number(b.dataset.val) === retryLim);

        this.swExpand.checked = Boolean(this.get("enable_llm_expand") ?? true);
        this.swVlmQc.checked = Boolean(this.get("enable_vlm_qc") ?? true);
        this.thrInp.value = String(this.get("vlm_threshold") ?? 85);
        this.swSkip.checked = Boolean(this.get("skip_completed") ?? true);
        this.runIdInp.value = String(this.get("run_id") || "prop_studio_demo");
        this.seedInp.value = String(this.get("base_seed") ?? 42);
        this.startInp.value = String(this.get("start_row") ?? 1);
        this.trig1Inp.value = String(this.get("lora_1_trigger") || "");
        this.customStyleInp.value = String(this.get("custom_style_prompt") || "");
        this.lora2Sel.value = String(this.get("lora_2") || "none");

        if (!this.running && !this.items.length) {
            this.footLeft.textContent = `输出目录：GameAsset-Flow/${this.runIdInp.value.trim() || "prop_studio_demo"}`;
            this._renderEmptySlots();
        }
    }
}

app.registerExtension({
    name: "GameAssetFlow.PropStudioPro",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "GameAssetPropStudio") return;
        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const res = onNodeCreated?.apply(this, arguments);
            ensureStyle();
            this._gaPropStudio = new PropStudioProPanel(this);
            return res;
        };
        const onConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const res = onConfigure?.apply(this, arguments);
            this._gaPropStudio?.sync();
            return res;
        };
        const onExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            const res = onExecuted?.apply(this, arguments);
            this._gaPropStudio?.onExecutedMessage(message);
            return res;
        };
        const onRemoved = nodeType.prototype.onRemoved;
        nodeType.prototype.onRemoved = function () {
            this._gaPropStudio?.destroy();
            return onRemoved?.apply(this, arguments);
        };
    },
});
