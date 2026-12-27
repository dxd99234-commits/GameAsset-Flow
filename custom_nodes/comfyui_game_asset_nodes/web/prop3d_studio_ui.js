/**
 * GameAsset-Flow · 3D Prop Studio Pro (One-Stop 2D -> 3D Multi-LOD Workstation UI)
 * Theme: Glacier Platinum x Deep Space Obsidian (matches Prop Studio Pro & Character Studio Pro)
 * Features:
 *   - Supports BOTH upstream 2D node chaining (source_image) AND standalone upload/library picking
 *   - Real-time 5-stage WebSocket progress stepper (`gameasset.prop3d_studio.progress`)
 *   - Embedded offline Three.js 0.170.0 360° PBR viewport (zero CDN)
 *   - Live LOD0 / LOD1 / LOD2 / LOD3 hot-switching, Wireframe toggle, Auto-Rotate, Topology Gate badge
 *   - 5-view Turnaround & 4-tier LOD sheet tabs + one-click GLB download & local folder open
 */

import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import * as THREE from "./vendor/three.module.min.js";
import { OrbitControls } from "./vendor/OrbitControls.js";
import { GLTFLoader } from "./vendor/GLTFLoader.js";
import { RoomEnvironment } from "./vendor/RoomEnvironment.js";

const STYLE_ID = "gameasset-prop3d-studio-glacier-v1";
const EVENT_PROGRESS = "gameasset.prop3d_studio.progress";

const STUDIO_CSS = `
.gp3-root {
    --gp3-bg: #080b11;
    --gp3-panel: #101725;
    --gp3-card: #141d2e;
    --gp3-card-hi: #1a263c;
    --gp3-border: rgba(186, 210, 240, 0.14);
    --gp3-border-soft: rgba(186, 210, 240, 0.08);
    --gp3-border-hi: rgba(56, 189, 248, 0.58);
    --gp3-text: #f3f7fc;
    --gp3-sub: #94a3b8;
    --gp3-muted: #64748b;
    --gp3-cyan: #38bdf8;
    --gp3-gold: #e8be72;
    --gp3-emerald: #34d399;
    --gp3-amber: #fbbf24;
    --gp3-rose: #fb7185;
    --gp3-font: "Inter", "Microsoft YaHei UI", "PingFang SC", system-ui, sans-serif;
    --gp3-mono: "JetBrains Mono", Consolas, monospace;

    position: relative;
    width: 100%;
    height: 100%;
    box-sizing: border-box;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    font-family: var(--gp3-font);
    color: var(--gp3-text);
    background:
        radial-gradient(ellipse 65% 42% at 14% 0%, rgba(56, 189, 248, 0.14), transparent 62%),
        radial-gradient(ellipse 50% 35% at 88% 0%, rgba(232, 190, 114, 0.10), transparent 60%),
        linear-gradient(180deg, #0b101a 0%, #070a10 100%);
    border: 1px solid var(--gp3-border);
    border-radius: 16px;
    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.65), inset 0 1px 0 rgba(255, 255, 255, 0.06);
    user-select: none;
}
.gp3-root *, .gp3-root *::before, .gp3-root *::after { box-sizing: border-box; }

/* Header */
.gp3-header {
    display: flex; align-items: center; justify-content: space-between;
    padding: 12px 18px 10px 18px;
    border-bottom: 1px solid var(--gp3-border-soft);
    background: rgba(12, 17, 27, 0.84);
    flex-shrink: 0;
}
.gp3-brand { display: flex; align-items: center; gap: 11px; }
.gp3-logo {
    width: 34px; height: 34px; border-radius: 10px;
    display: grid; place-items: center;
    background: linear-gradient(135deg, rgba(56, 189, 248, 0.22), rgba(232, 190, 114, 0.18));
    border: 1px solid rgba(56, 189, 248, 0.45);
    color: var(--gp3-gold); font-weight: 800; font-size: 13px;
}
.gp3-eyebrow {
    font-size: 10px; font-weight: 700; letter-spacing: 1.6px; color: var(--gp3-cyan);
    font-family: var(--gp3-mono);
}
.gp3-title { font-size: 15.5px; font-weight: 800; color: var(--gp3-text); margin-top: 1px; }
.gp3-header-right { display: flex; align-items: center; gap: 8px; }
.gp3-pill {
    padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 700;
    background: rgba(255, 255, 255, 0.05); border: 1px solid var(--gp3-border);
    color: var(--gp3-sub);
}
.gp3-pill.ok { color: var(--gp3-emerald); border-color: rgba(52, 211, 153, 0.4); background: rgba(52, 211, 153, 0.1); }
.gp3-pill.run { color: var(--gp3-cyan); border-color: rgba(56, 189, 248, 0.45); background: rgba(56, 189, 248, 0.12); }
.gp3-pill.gold { color: var(--gp3-gold); border-color: rgba(232, 190, 114, 0.4); background: rgba(232, 190, 114, 0.1); }

/* 5-Stage Stepper */
.gp3-stepper {
    display: flex; flex-direction: column; gap: 6px;
    padding: 9px 18px 10px 18px;
    border-bottom: 1px solid var(--gp3-border-soft);
    background: rgba(10, 14, 22, 0.65);
    flex-shrink: 0;
}
.gp3-steps-row { display: grid; grid-template-columns: repeat(5, 1fr); gap: 8px; }
.gp3-step {
    padding: 6px 9px; border-radius: 8px;
    background: rgba(20, 29, 46, 0.72); border: 1px solid var(--gp3-border-soft);
    display: flex; align-items: center; justify-content: space-between; gap: 6px;
    font-size: 11px; color: var(--gp3-muted);
    transition: border-color .15s, background .15s;
}
.gp3-step.active { border-color: var(--gp3-cyan); color: var(--gp3-text); background: rgba(56, 189, 248, 0.12); }
.gp3-step.done { border-color: rgba(52, 211, 153, 0.42); color: var(--gp3-emerald); background: rgba(52, 211, 153, 0.08); }
.gp3-step-num { font-family: var(--gp3-mono); font-size: 10px; opacity: 0.75; }
.gp3-progress-wrap { display: flex; align-items: center; gap: 10px; }
.gp3-progress-track { flex: 1; height: 4px; border-radius: 999px; background: rgba(148, 163, 184, 0.15); overflow: hidden; }
.gp3-progress-bar {
    height: 100%; width: 0%; border-radius: 999px;
    background: linear-gradient(90deg, var(--gp3-cyan), var(--gp3-emerald));
    transition: width .25s ease;
}
.gp3-progress-msg { font-size: 11px; color: var(--gp3-sub); white-space: nowrap; }

/* Main 2-Column Body */
.gp3-body {
    flex: 1; min-height: 0;
    display: grid; grid-template-columns: 336px 1fr;
}

/* Left Panel */
.gp3-left {
    display: flex; flex-direction: column; gap: 11px;
    padding: 13px 14px;
    border-right: 1px solid var(--gp3-border-soft);
    background: rgba(14, 20, 32, 0.72);
    overflow-y: auto;
    min-height: 0;
}
.gp3-sec-title {
    font-size: 11px; font-weight: 800; color: var(--gp3-gold); letter-spacing: 0.6px;
    display: flex; align-items: center; justify-content: space-between;
}
.gp3-chain-badge {
    padding: 7px 10px; border-radius: 9px; font-size: 11.5px; line-height: 1.4;
    background: rgba(52, 211, 153, 0.10); border: 1px solid rgba(52, 211, 153, 0.35);
    color: var(--gp3-emerald);
}
.gp3-drop {
    border: 1.5px dashed rgba(56, 189, 248, 0.42);
    border-radius: 10px; padding: 9px 10px;
    background: rgba(17, 25, 40, 0.75);
    display: flex; align-items: center; gap: 10px; cursor: pointer;
    transition: border-color .15s, background .15s;
}
.gp3-drop:hover, .gp3-drop.over { border-color: var(--gp3-cyan); background: rgba(56, 189, 248, 0.12); }
.gp3-drop-thumb {
    width: 44px; height: 44px; border-radius: 8px;
    background: #0c121e; border: 1px solid var(--gp3-border);
    object-fit: contain; flex-shrink: 0;
}
.gp3-drop-info { flex: 1; min-width: 0; }
.gp3-drop-title { font-size: 12px; font-weight: 700; color: var(--gp3-text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.gp3-drop-sub { font-size: 10.5px; color: var(--gp3-sub); margin-top: 2px; }

.gp3-src2d-strip {
    display: flex; gap: 6px; overflow-x: auto; padding-bottom: 3px;
}
.gp3-src2d-item {
    width: 52px; flex-shrink: 0; cursor: pointer;
    border-radius: 8px; padding: 3px;
    background: var(--gp3-card); border: 1px solid var(--gp3-border-soft);
    text-align: center; transition: border-color .14s;
}
.gp3-src2d-item:hover, .gp3-src2d-item.sel { border-color: var(--gp3-cyan); background: rgba(56, 189, 248, 0.12); }
.gp3-src2d-item img { width: 42px; height: 42px; object-fit: contain; display: block; margin: 0 auto; }
.gp3-src2d-item span { display: block; font-size: 9px; color: var(--gp3-sub); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; margin-top: 2px; }

.gp3-form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.gp3-field { display: flex; flex-direction: column; gap: 4px; }
.gp3-field.full { grid-column: 1 / -1; }
.gp3-field label { font-size: 10.5px; color: var(--gp3-sub); font-weight: 600; }
.gp3-input, .gp3-select {
    width: 100%; padding: 6px 9px; border-radius: 7px;
    background: #0c121e; border: 1px solid var(--gp3-border);
    color: var(--gp3-text); font-size: 12px; font-family: var(--gp3-font);
    outline: none;
}
.gp3-input:focus, .gp3-select:focus { border-color: var(--gp3-cyan); }

.gp3-toggles { display: flex; gap: 10px; align-items: center; font-size: 11px; color: var(--gp3-sub); }
.gp3-toggles label { display: flex; align-items: center; gap: 5px; cursor: pointer; }

.gp3-btn-run {
    width: 100%; padding: 10px 14px; border: none; border-radius: 10px;
    background: linear-gradient(135deg, #38bdf8 0%, #6366f1 100%);
    color: #fff; font-size: 13px; font-weight: 800; letter-spacing: 0.4px;
    cursor: pointer; box-shadow: 0 8px 22px rgba(56, 189, 248, 0.28);
    transition: transform .12s, filter .12s;
}
.gp3-btn-run:hover { filter: brightness(1.1); transform: translateY(-1px); }

/* Existing 3D Asset List */
.gp3-lib-list { display: flex; flex-direction: column; gap: 6px; }
.gp3-lib-card {
    display: flex; align-items: center; gap: 9px;
    padding: 6px 8px; border-radius: 9px;
    background: var(--gp3-card); border: 1px solid var(--gp3-border-soft);
    cursor: pointer; transition: border-color .14s, background .14s;
}
.gp3-lib-card:hover { border-color: rgba(56, 189, 248, 0.4); background: var(--gp3-card-hi); }
.gp3-lib-card.active { border-color: var(--gp3-gold); background: rgba(232, 190, 114, 0.11); }
.gp3-lib-card img { width: 38px; height: 38px; border-radius: 7px; object-fit: cover; background: #0c121e; flex-shrink: 0; }
.gp3-lib-meta { flex: 1; min-width: 0; }
.gp3-lib-name { font-size: 11.5px; font-weight: 700; color: var(--gp3-text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.gp3-lib-sub { font-size: 10px; color: var(--gp3-sub); margin-top: 2px; font-family: var(--gp3-mono); }

/* Right 3D Viewport Column */
.gp3-right {
    display: flex; flex-direction: column; min-height: 0; min-width: 0;
    background: #090d16;
}
.gp3-tabs {
    display: flex; align-items: center; justify-content: space-between;
    padding: 8px 14px; border-bottom: 1px solid var(--gp3-border-soft);
    background: rgba(14, 20, 32, 0.8);
    flex-shrink: 0;
}
.gp3-tab-group { display: flex; gap: 6px; }
.gp3-tab {
    padding: 5px 12px; border-radius: 7px; font-size: 11.5px; font-weight: 700;
    background: transparent; border: 1px solid transparent; color: var(--gp3-sub);
    cursor: pointer;
}
.gp3-tab.active { background: rgba(56, 189, 248, 0.14); border-color: rgba(56, 189, 248, 0.42); color: var(--gp3-cyan); }

.gp3-stage {
    flex: 1; min-height: 0; position: relative; overflow: hidden;
    background: radial-gradient(circle at 50% 42%, #1d283b 0%, #0b1019 72%);
}
.gp3-canvas-host { width: 100%; height: 100%; position: relative; }
.gp3-sheet-view {
    width: 100%; height: 100%; padding: 14px;
    display: none; align-items: center; justify-content: center;
    background: #0b1019;
}
.gp3-sheet-view img { max-width: 100%; max-height: 100%; object-fit: contain; border-radius: 10px; border: 1px solid var(--gp3-border); }

/* Viewport Overlays */
.gp3-ov-ref {
    position: absolute; top: 12px; left: 12px;
    width: 74px; height: 74px; border-radius: 10px; padding: 5px;
    background: rgba(10, 15, 24, 0.85); border: 1px solid var(--gp3-border);
    pointer-events: none;
}
.gp3-ov-ref img { width: 100%; height: 100%; object-fit: contain; display: block; }
.gp3-ov-stats {
    position: absolute; top: 12px; right: 12px;
    padding: 8px 11px; border-radius: 10px;
    background: rgba(10, 15, 24, 0.86); border: 1px solid var(--gp3-border);
    font-size: 11px; line-height: 1.55; color: var(--gp3-sub);
    font-family: var(--gp3-mono); pointer-events: none;
}
.gp3-ov-stats strong { color: var(--gp3-text); }
.gp3-ov-stats .ok { color: var(--gp3-emerald); font-weight: 700; }

.gp3-ov-bar {
    position: absolute; left: 50%; bottom: 14px; transform: translateX(-50%);
    display: flex; align-items: center; gap: 6px;
    padding: 6px 10px; border-radius: 999px;
    background: rgba(10, 15, 24, 0.90); border: 1px solid var(--gp3-border);
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.45);
}
.gp3-lod-btn {
    padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 700;
    background: rgba(255, 255, 255, 0.04); border: 1px solid transparent;
    color: var(--gp3-sub); cursor: pointer; white-space: nowrap;
}
.gp3-lod-btn.active { background: rgba(56, 189, 248, 0.2); border-color: var(--gp3-cyan); color: #fff; }
.gp3-lod-btn.gold-on { background: rgba(232, 190, 114, 0.2); border-color: var(--gp3-gold); color: var(--gp3-gold); }
.gp3-sep { width: 1px; height: 16px; background: var(--gp3-border); margin: 0 2px; }

/* Bottom Footer Bar */
.gp3-footer {
    display: flex; align-items: center; justify-content: space-between;
    padding: 8px 14px; border-top: 1px solid var(--gp3-border-soft);
    background: rgba(12, 17, 27, 0.88);
    font-size: 11px; color: var(--gp3-sub);
    flex-shrink: 0;
}
.gp3-foot-actions { display: flex; gap: 8px; }
.gp3-btn-sm {
    padding: 5px 11px; border-radius: 7px; font-size: 11px; font-weight: 700;
    background: var(--gp3-card); border: 1px solid var(--gp3-border);
    color: var(--gp3-text); cursor: pointer; text-decoration: none;
}
.gp3-btn-sm:hover { border-color: var(--gp3-cyan); color: var(--gp3-cyan); }
`;

function injectStyle() {
    if (document.getElementById(STYLE_ID)) return;
    const st = document.createElement("style");
    st.id = STYLE_ID;
    st.textContent = STUDIO_CSS;
    document.head.appendChild(st);
}

function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
}

function hideWidget(w) {
    if (!w) return;
    w.hidden = true;
    w.options = w.options || {};
    w.options.hidden = true;
    w.options.surfaces = { canvas: "never", vueNode: "never", panel: "never" };
}

function stopCanvasEvents(dom) {
    for (const ev of ["pointerdown", "mousedown", "wheel", "dblclick", "contextmenu"]) {
        dom.addEventListener(ev, (e) => e.stopPropagation(), { passive: ev === "wheel" ? false : true });
    }
}

class EmbeddedThreeViewer {
    constructor(host) {
        this.host = host;
        this.wireframe = false;
        this.autoRotate = true;
        this.currentModel = null;
        this.disposed = false;

        this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
        this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
        this.renderer.outputColorSpace = THREE.SRGBColorSpace;
        this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
        this.renderer.toneMappingExposure = 1.12;
        this.renderer.domElement.style.width = "100%";
        this.renderer.domElement.style.height = "100%";
        this.renderer.domElement.style.display = "block";
        this.host.appendChild(this.renderer.domElement);

        this.scene = new THREE.Scene();
        const pmrem = new THREE.PMREMGenerator(this.renderer);
        this.scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
        pmrem.dispose();

        const key = new THREE.DirectionalLight(0xfff4e0, 1.45);
        key.position.set(2.5, 3.2, 2.6);
        this.scene.add(key);
        const rim = new THREE.DirectionalLight(0x88c9ff, 0.9);
        rim.position.set(-2.4, 2.0, -2.5);
        this.scene.add(rim);
        this.scene.add(new THREE.AmbientLight(0xcbd5e1, 0.35));

        const disc = new THREE.Mesh(
            new THREE.CylinderGeometry(1.15, 1.15, 0.03, 64),
            new THREE.MeshStandardMaterial({ color: 0x1a2436, roughness: 0.78, metalness: 0.08 }),
        );
        disc.position.y = -0.015;
        this.scene.add(disc);

        this.camera = new THREE.PerspectiveCamera(36, 1, 0.05, 50);
        this.camera.position.set(1.45, 1.05, 1.85);

        this.controls = new OrbitControls(this.camera, this.renderer.domElement);
        this.controls.enableDamping = true;
        this.controls.dampingFactor = 0.07;
        this.controls.autoRotate = this.autoRotate;
        this.controls.autoRotateSpeed = 1.4;
        this.controls.target.set(0, 0.45, 0);

        this.loader = new GLTFLoader();
        this.ro = new ResizeObserver(() => this.resize());
        this.ro.observe(this.host);
        this.resize();

        const tick = () => {
            if (this.disposed) return;
            this._raf = requestAnimationFrame(tick);
            this.controls.autoRotate = this.autoRotate;
            this.controls.update();
            this.renderer.render(this.scene, this.camera);
        };
        tick();
    }

    resize() {
        const w = Math.max(120, this.host.clientWidth || 640);
        const h = Math.max(120, this.host.clientHeight || 420);
        this.camera.aspect = w / h;
        this.camera.updateProjectionMatrix();
        this.renderer.setSize(w, h, false);
    }

    resetCamera() {
        this.camera.position.set(1.45, 1.05, 1.85);
        this.controls.target.set(0, 0.45, 0);
        this.controls.update();
    }

    setWireframe(on) {
        this.wireframe = !!on;
        if (!this.currentModel) return;
        this.currentModel.traverse((obj) => {
            if (obj.isMesh && obj.material) {
                const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
                mats.forEach((m) => { m.wireframe = this.wireframe; });
            }
        });
    }

    loadGLB(url) {
        if (!url) return;
        this.loader.load(url, (gltf) => {
            if (this.disposed) return;
            if (this.currentModel) {
                this.scene.remove(this.currentModel);
                this.currentModel = null;
            }
            const root = gltf.scene;
            const box = new THREE.Box3().setFromObject(root);
            const size = new THREE.Vector3();
            const center = new THREE.Vector3();
            box.getSize(size);
            box.getCenter(center);
            const maxDim = Math.max(size.x, size.y, size.z, 0.001);
            const scale = 0.95 / maxDim;
            root.scale.setScalar(scale);
            root.position.set(-center.x * scale, -box.min.y * scale, -center.z * scale);
            this.scene.add(root);
            this.currentModel = root;
            this.setWireframe(this.wireframe);
            this.controls.target.set(0, (size.y * scale) * 0.5, 0);
            this.controls.update();
        });
    }

    dispose() {
        this.disposed = true;
        if (this._raf) cancelAnimationFrame(this._raf);
        if (this.ro) this.ro.disconnect();
        this.controls.dispose();
        this.renderer.dispose();
    }
}

class Prop3DStudioPanel {
    constructor(node) {
        this.node = node;
        this.widgets = {};
        for (const w of node.widgets || []) {
            this.widgets[w.name] = w;
            hideWidget(w);
        }
        this.assets3d = [];
        this.sources2d = [];
        this.activeAsset = null;
        this.activeLodIdx = 0;
        this.activeTab = "3d";

        this.root = el("div", "gp3-root");
        stopCanvasEvents(this.root);
        this._buildDOM();
        this._bindEvents();
        this._loadLibrary();
    }

    getW(name) { return this.widgets[name]?.value; }
    setW(name, val) {
        const w = this.widgets[name];
        if (!w) return;
        w.value = val;
        if (typeof w.callback === "function") w.callback(val);
        this.node.setDirtyCanvas?.(true, true);
    }

    _isUpstreamLinked() {
        const inp = (this.node.inputs || []).find((i) => i.name === "source_image");
        return Boolean(inp && inp.link != null);
    }

    _buildDOM() {
        // Header
        const header = el("div", "gp3-header");
        const brand = el("div", "gp3-brand");
        brand.append(el("div", "gp3-logo", "3D"));
        const btxt = el("div");
        btxt.append(el("div", "gp3-eyebrow", "GAMEASSET-FLOW · 3D PROP MULTI-LOD STUDIO"));
        btxt.append(el("div", "gp3-title", "3D 道具工坊 Pro · 一站式 2D→3D 多档 LOD"));
        brand.append(btxt);

        const hright = el("div", "gp3-header-right");
        hright.append(el("span", "gp3-pill gold", "Hunyuan3D-2.1 · Blender 方案 C"));
        this.statusPill = el("span", "gp3-pill ok", "就绪 · Three.js 离线");
        hright.append(this.statusPill);
        header.append(brand, hright);
        this.root.append(header);

        // 5-Stage Stepper
        const stepper = el("div", "gp3-stepper");
        const srow = el("div", "gp3-steps-row");
        const stepDefs = [
            ["01", "输入准备"],
            ["02", "神经几何"],
            ["03", "PBR 烘焙"],
            ["04", "方案 C 四档 LOD"],
            ["05", "门禁归档"],
        ];
        this.stepEls = stepDefs.map(([num, label]) => {
            const s = el("div", "gp3-step");
            s.append(el("span", "", label), el("span", "gp3-step-num", num));
            srow.append(s);
            return s;
        });
        const pwrap = el("div", "gp3-progress-wrap");
        const ptrack = el("div", "gp3-progress-track");
        this.pbar = el("div", "gp3-progress-bar");
        ptrack.append(this.pbar);
        this.pmsg = el("div", "gp3-progress-msg", "支持直连上游 2D 节点，或在左侧选图/拖入原画一键生成 3D");
        pwrap.append(ptrack, this.pmsg);
        stepper.append(srow, pwrap);
        this.root.append(stepper);

        // Main 2-Col Body
        const body = el("div", "gp3-body");

        // Left Control Column
        const left = el("div", "gp3-left");
        left.append(el("div", "gp3-sec-title", "01 · 2D 原画来源"));

        this.chainBanner = el("div", "gp3-chain-badge", "✦ 已串联上游 2D 节点（source_image），点击生成自动从 2D 直出 3D");
        this.chainBanner.style.display = this._isUpstreamLinked() ? "block" : "none";
        left.append(this.chainBanner);

        // Drag/drop upload zone
        this.dropZone = el("div", "gp3-drop");
        this.dropThumb = el("img", "gp3-drop-thumb");
        this.dropThumb.style.visibility = "hidden";
        const dinfo = el("div", "gp3-drop-info");
        this.dropTitle = el("div", "gp3-drop-title", "点击或拖入 2D 透明原画 PNG");
        this.dropSub = el("div", "gp3-drop-sub", "也可直接在下方点选已生成的 2D 道具");
        dinfo.append(this.dropTitle, this.dropSub);
        this.fileInp = document.createElement("input");
        this.fileInp.type = "file";
        this.fileInp.accept = ".png,.jpg,.jpeg,.webp";
        this.fileInp.style.display = "none";
        this.dropZone.append(this.dropThumb, dinfo, this.fileInp);
        left.append(this.dropZone);

        this.src2dStrip = el("div", "gp3-src2d-strip");
        left.append(this.src2dStrip);

        // Form Parameters
        left.append(el("div", "gp3-sec-title", "02 · 方案 C 多档 LOD 参数"));
        const form = el("div", "gp3-form-grid");

        const fName = el("div", "gp3-field");
        fName.append(el("label", "", "道具编号 / 名称"));
        this.inpName = el("input", "gp3-input");
        this.inpName.value = this.getW("prop_name") || "PROP_3D_001";
        fName.append(this.inpName);

        const fOct = el("div", "gp3-field");
        fOct.append(el("label", "", "几何精度"));
        this.selOct = el("select", "gp3-select");
        for (const v of ["384", "256"]) {
            const opt = el("option", "", v === "384" ? "384（高精浮雕）" : "256（快速草模）");
            opt.value = v;
            if (String(this.getW("octree_res") || "384") === v) opt.selected = true;
            this.selOct.append(opt);
        }
        fOct.append(this.selOct);

        const fLods = el("div", "gp3-field full");
        fLods.append(el("label", "", "四档 LOD 面数预算（方案 C：LOD0 保 UV 传法线 + LOD1–3 高烘低法线）"));
        this.inpLods = el("input", "gp3-input");
        this.inpLods.value = this.getW("lod_tiers") || "16000,6000,2500,1000";
        fLods.append(this.inpLods);

        form.append(fName, fOct, fLods);
        left.append(form);

        const toggles = el("div", "gp3-toggles");
        const lbSkip = el("label");
        this.chkSkip = document.createElement("input");
        this.chkSkip.type = "checkbox";
        this.chkSkip.checked = Boolean(this.getW("skip_existing"));
        lbSkip.append(this.chkSkip, document.createTextNode("复用已有 40k 高模"));

        const lbQc = el("label");
        this.chkQc = document.createElement("input");
        this.chkQc.type = "checkbox";
        this.chkQc.checked = Boolean(this.getW("enable_vlm_qc"));
        lbQc.append(this.chkQc, document.createTextNode("Qwen3.5-9B 审片"));
        toggles.append(lbSkip, lbQc);
        left.append(toggles);

        this.btnRun = el("button", "gp3-btn-run", "✦ 生成 3D 模型与四档零破面 LOD");
        left.append(this.btnRun);

        const libHead = el("div", "gp3-sec-title");
        libHead.append(el("span", "", "03 · 已生成 3D 资产库（点击 360° 检视）"));
        this.btnRefresh = el("button", "gp3-btn-sm", "刷新");
        libHead.append(this.btnRefresh);
        left.append(libHead);

        this.libList = el("div", "gp3-lib-list");
        left.append(this.libList);

        // Right 3D Viewport Column
        const right = el("div", "gp3-right");
        const tabs = el("div", "gp3-tabs");
        const tgrp = el("div", "gp3-tab-group");
        this.tabBtns = {
            "3d": el("button", "gp3-tab active", "360° 实时视口"),
            turnaround: el("button", "gp3-tab", "五视角转台图"),
            lod: el("button", "gp3-tab", "四档 LOD 对照"),
        };
        tgrp.append(this.tabBtns["3d"], this.tabBtns.turnaround, this.tabBtns.lod);
        this.activeTitle = el("div", "gp3-pill gold", "未加载资产");
        tabs.append(tgrp, this.activeTitle);
        right.append(tabs);

        const stage = el("div", "gp3-stage");
        this.canvasHost = el("div", "gp3-canvas-host");
        stage.append(this.canvasHost);

        this.ovRef = el("div", "gp3-ov-ref");
        this.ovRefImg = el("img");
        this.ovRef.append(this.ovRefImg);
        this.ovRef.style.display = "none";
        stage.append(this.ovRef);

        this.ovStats = el("div", "gp3-ov-stats");
        this.ovStats.innerHTML = "拖拽旋转 · 滚轮缩放";
        stage.append(this.ovStats);

        this.ovBar = el("div", "gp3-ov-bar");
        this.lodBtnWrap = el("div", "");
        this.lodBtnWrap.style.display = "flex";
        this.lodBtnWrap.style.gap = "4px";
        this.btnWire = el("button", "gp3-lod-btn", "线框");
        this.btnSpin = el("button", "gp3-lod-btn gold-on", "自转");
        this.btnReset = el("button", "gp3-lod-btn", "复位");
        this.ovBar.append(this.lodBtnWrap, el("div", "gp3-sep"), this.btnWire, this.btnSpin, this.btnReset);
        stage.append(this.ovBar);

        this.sheetTurn = el("div", "gp3-sheet-view");
        this.sheetTurnImg = el("img");
        this.sheetTurn.append(this.sheetTurnImg);
        stage.append(this.sheetTurn);

        this.sheetLod = el("div", "gp3-sheet-view");
        this.sheetLodImg = el("img");
        this.sheetLod.append(this.sheetLodImg);
        stage.append(this.sheetLod);

        right.append(stage);

        const footer = el("div", "gp3-footer");
        this.footInfo = el("div", "", "输出目录：GameAsset-Flow/prop3d_studio_demo");
        const fact = el("div", "gp3-foot-actions");
        this.btnDownload = el("a", "gp3-btn-sm", "下载当前 GLB");
        this.btnDownload.style.display = "none";
        this.btnOpenDir = el("button", "gp3-btn-sm", "打开本地目录");
        fact.append(this.btnDownload, this.btnOpenDir);
        footer.append(this.footInfo, fact);
        right.append(footer);

        body.append(left, right);
        this.root.append(body);

        // Initialize offline Three.js viewer once attached
        requestAnimationFrame(() => {
            if (!this.viewer && this.canvasHost.isConnected) {
                this.viewer = new EmbeddedThreeViewer(this.canvasHost);
                if (this.activeAsset) this._selectLod(this.activeLodIdx);
            }
        });
    }

    _bindEvents() {
        this.inpName.addEventListener("input", () => this.setW("prop_name", this.inpName.value.trim()));
        this.selOct.addEventListener("change", () => this.setW("octree_res", this.selOct.value));
        this.inpLods.addEventListener("input", () => {
            const raw = this.inpLods.value.trim();
            this.setW("lod_tiers", raw);
            const first = parseInt(raw.split(",")[0], 10);
            if (!Number.isNaN(first) && first >= 2000) this.setW("lod0_tris", first);
        });
        this.chkSkip.addEventListener("change", () => this.setW("skip_existing", this.chkSkip.checked));
        this.chkQc.addEventListener("change", () => this.setW("enable_vlm_qc", this.chkQc.checked));

        this.dropZone.addEventListener("click", () => this.fileInp.click());
        this.fileInp.addEventListener("change", () => {
            if (this.fileInp.files?.[0]) this._uploadFile(this.fileInp.files[0]);
        });
        this.dropZone.addEventListener("dragover", (e) => {
            e.preventDefault();
            this.dropZone.classList.add("over");
        });
        this.dropZone.addEventListener("dragleave", () => this.dropZone.classList.remove("over"));
        this.dropZone.addEventListener("drop", (e) => {
            e.preventDefault();
            this.dropZone.classList.remove("over");
            if (e.dataTransfer?.files?.[0]) this._uploadFile(e.dataTransfer.files[0]);
        });

        this.btnRun.addEventListener("click", () => {
            this.statusPill.className = "gp3-pill run";
            this.statusPill.textContent = "队列中...";
            app.queuePrompt(0, 1);
        });
        this.btnRefresh.addEventListener("click", () => this._loadLibrary());

        Object.entries(this.tabBtns).forEach(([k, btn]) => {
            btn.addEventListener("click", () => this._switchTab(k));
        });

        this.btnWire.addEventListener("click", () => {
            if (!this.viewer) return;
            const next = !this.viewer.wireframe;
            this.viewer.setWireframe(next);
            this.btnWire.classList.toggle("active", next);
        });
        this.btnSpin.addEventListener("click", () => {
            if (!this.viewer) return;
            this.viewer.autoRotate = !this.viewer.autoRotate;
            this.btnSpin.classList.toggle("gold-on", this.viewer.autoRotate);
        });
        this.btnReset.addEventListener("click", () => this.viewer?.resetCamera());

        this.btnOpenDir.addEventListener("click", async () => {
            const rel = this.activeAsset?.scope === "comfy_output"
                ? this.activeAsset.output_dir
                : `GameAsset-Flow/${this.getW("run_id") || "prop3d_studio_demo"}`;
            await api.fetchApi("/gameasset/open_output_dir", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ output_dir: rel }),
            });
        });

        this._onProgress = (ev) => {
            const d = ev?.detail || {};
            if (d.node_id && String(d.node_id) !== String(this.node.id)) return;
            this._applyProgress(d);
        };
        api.addEventListener(EVENT_PROGRESS, this._onProgress);
    }

    async _uploadFile(file) {
        const fd = new FormData();
        fd.append("image", file, file.name);
        const resp = await api.fetchApi("/gameasset/upload_ref_image", { method: "POST", body: fd });
        const data = await resp.json();
        if (!data.ok) return;
        this.setW("input_image_path", data.filename);
        const stem = file.name.replace(/\.[^.]+$/, "").replace(/[^A-Za-z0-9._-]/g, "_").slice(0, 36) || "PROP_3D_001";
        this.inpName.value = stem;
        this.setW("prop_name", stem);
        this.dropTitle.textContent = file.name;
        this.dropSub.textContent = `已上传至 input/${data.filename}`;
        this.dropThumb.src = URL.createObjectURL(file);
        this.dropThumb.style.visibility = "visible";
    }

    async _loadLibrary() {
        try {
            const resp = await api.fetchApi("/gameasset/prop3d/library");
            const data = await resp.json();
            if (!data.ok) return;
            this.assets3d = data.assets_3d || [];
            this.sources2d = data.sources_2d || [];
            this._render2dSources();
            this._render3dLibrary();
            if (!this.activeAsset && this.assets3d.length > 0) {
                this._selectAsset(this.assets3d[0]);
            }
        } catch (err) {
            console.warn("[Prop3DStudio] library load failed:", err);
        }
    }

    _render2dSources() {
        this.src2dStrip.innerHTML = "";
        for (const s of this.sources2d.slice(0, 14)) {
            const card = el("div", "gp3-src2d-item");
            const img = el("img");
            img.src = s.url;
            card.append(img, el("span", "", s.name));
            card.addEventListener("click", () => {
                this.src2dStrip.querySelectorAll(".gp3-src2d-item").forEach((c) => c.classList.remove("sel"));
                card.classList.add("sel");
                this.setW("input_image_path", s.path);
                this.inpName.value = s.name;
                this.setW("prop_name", s.name);
                this.dropTitle.textContent = s.name;
                this.dropSub.textContent = "已选 2D 道具库源图";
                this.dropThumb.src = s.url;
                this.dropThumb.style.visibility = "visible";
            });
            this.src2dStrip.append(card);
        }
    }

    _render3dLibrary() {
        this.libList.innerHTML = "";
        for (const item of this.assets3d) {
            const card = el("div", "gp3-lib-card" + (this.activeAsset?.id === item.id ? " active" : ""));
            const img = el("img");
            img.src = item.hero_url || item.ref_url || "";
            const meta = el("div", "gp3-lib-meta");
            meta.append(el("div", "gp3-lib-name", item.id));
            const lodCount = (item.lods || []).length;
            const gateOk = item.topology_audit?.all_lods_gate_pass;
            const gateTxt = gateOk === true ? "零破面 PASS" : `${lodCount} LODs`;
            meta.append(el("div", "gp3-lib-sub", `${item.final_tris || 16000}t · ${gateTxt}`));
            card.append(img, meta);
            card.addEventListener("click", () => this._selectAsset(item));
            this.libList.append(card);
        }
    }

    _selectAsset(asset) {
        this.activeAsset = asset;
        this.activeLodIdx = 0;
        this.activeTitle.textContent = asset.id;
        this.footInfo.textContent = `当前资产：${asset.id} (${(asset.lods || []).length} 档 LOD)`;
        this._render3dLibrary();

        if (asset.ref_url) {
            this.ovRefImg.src = asset.ref_url;
            this.ovRef.style.display = "block";
        } else {
            this.ovRef.style.display = "none";
        }
        if (asset.turnaround_url) this.sheetTurnImg.src = asset.turnaround_url;
        if (asset.lod_sheet_url) this.sheetLodImg.src = asset.lod_sheet_url;

        this.lodBtnWrap.innerHTML = "";
        (asset.lods || []).forEach((lod, idx) => {
            const b = el("button", "gp3-lod-btn" + (idx === 0 ? " active" : ""), `${lod.tier} (${Math.round((lod.actual_tris || 0) / 100) / 10}k)`);
            b.addEventListener("click", () => this._selectLod(idx));
            this.lodBtnWrap.append(b);
        });
        this._selectLod(0);
    }

    _selectLod(idx) {
        if (!this.activeAsset) return;
        const lods = this.activeAsset.lods || [];
        const lod = lods[idx] || lods[0];
        if (!lod) return;
        this.activeLodIdx = idx;
        Array.from(this.lodBtnWrap.children).forEach((b, i) => b.classList.toggle("active", i === idx));

        if (lod.glb_url) {
            this.viewer?.loadGLB(lod.glb_url);
            this.btnDownload.href = lod.glb_url;
            this.btnDownload.download = `${this.activeAsset.id}_${lod.tier}.glb`;
            this.btnDownload.style.display = "inline-block";
        }

        const kb = (lod.glb_bytes || 0) / 1024;
        const sz = kb >= 1024 ? `${(kb / 1024).toFixed(2)} MB` : `${Math.round(kb)} KB`;
        const openE = lod.topology?.open_boundary_edges;
        const nrmTag = lod.has_baked_normal_map ? "切线法线已烘焙" : "高模自定义法线";
        const topoLine = openE === 0
            ? `<div class="ok">闭合流形 · 开放裂边 0 · PASS</div>`
            : (openE !== undefined ? `<div>开放边: ${openE}</div>` : "");
        this.ovStats.innerHTML = `
            <div><strong>${lod.tier}</strong> · ${(lod.actual_tris || 0).toLocaleString()} tris · ${sz}</div>
            <div>${nrmTag}</div>
            ${topoLine}
        `;
    }

    _switchTab(tab) {
        this.activeTab = tab;
        Object.entries(this.tabBtns).forEach(([k, b]) => b.classList.toggle("active", k === tab));
        const is3d = tab === "3d";
        this.canvasHost.style.display = is3d ? "block" : "none";
        this.ovBar.style.display = is3d ? "flex" : "none";
        this.ovStats.style.display = is3d ? "block" : "none";
        this.ovRef.style.display = (is3d && this.activeAsset?.ref_url) ? "block" : "none";
        this.sheetTurn.style.display = tab === "turnaround" ? "flex" : "none";
        this.sheetLod.style.display = tab === "lod" ? "flex" : "none";
        if (is3d) this.viewer?.resize();
    }

    _applyProgress(d) {
        const st = Number(d.stage || 0);
        this.stepEls.forEach((elStep, idx) => {
            const num = idx + 1;
            elStep.classList.toggle("done", num < st || d.status === "done");
            elStep.classList.toggle("active", num === st && d.status !== "done");
        });
        if (typeof d.progress === "number") {
            this.pbar.style.width = `${Math.max(0, Math.min(100, d.progress))}%`;
        }
        if (d.message) this.pmsg.textContent = d.message;
        if (d.status === "done") {
            this.statusPill.className = "gp3-pill ok";
            this.statusPill.textContent = `完成 · ${d.elapsed_sec || ""}s`;
            if (d.asset) {
                this._loadLibrary().then(() => this._selectAsset(d.asset));
            }
        } else {
            this.statusPill.className = "gp3-pill run";
            this.statusPill.textContent = `STEP 0${st}/05`;
        }
    }

    refreshChainState() {
        if (this.chainBanner) {
            this.chainBanner.style.display = this._isUpstreamLinked() ? "block" : "none";
        }
    }

    dispose() {
        if (this._onProgress) api.removeEventListener(EVENT_PROGRESS, this._onProgress);
        this.viewer?.dispose();
    }
}

app.registerExtension({
    name: "GameAssetFlow.Prop3DStudioPro",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "GameAssetProp3DStudio") return;
        injectStyle();

        const origCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            origCreated?.apply(this, arguments);
            const panel = new Prop3DStudioPanel(this);
            this._prop3dPanel = panel;
            this.addDOMWidget("prop3d_studio_ui", "div", panel.root, {
                serialize: false,
                hideOnZoom: false,
            });
            this.setSize([1280, 780]);
        };

        const origConn = nodeType.prototype.onConnectionsChange;
        nodeType.prototype.onConnectionsChange = function () {
            origConn?.apply(this, arguments);
            this._prop3dPanel?.refreshChainState();
        };

        const origExec = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (output) {
            origExec?.apply(this, arguments);
            const asset = output?.prop3d_asset?.[0];
            if (asset && this._prop3dPanel) {
                this._prop3dPanel._selectAsset(asset);
            }
        };

        const origRemoved = nodeType.prototype.onRemoved;
        nodeType.prototype.onRemoved = function () {
            this._prop3dPanel?.dispose();
            origRemoved?.apply(this, arguments);
        };
    },
});
