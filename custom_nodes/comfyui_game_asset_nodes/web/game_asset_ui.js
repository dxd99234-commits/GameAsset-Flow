import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const LEGACY_OUTPUT_NODES = new Set([
    "GameAssetManifestExporter",
    "GameCharacterRigBuilder",
    "GameSceneLayerPacker",
]);

const ICONS = {
    prop: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="m14.5 4.5 5 5-9.5 9.5H5v-5l9.5-9.5Z"/><path d="m12 7 5 5"/><path d="M5 19 3 21"/></svg>`,
    character: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="6" r="3"/><path d="M6 21v-2a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v2"/><path d="M4 11l4 2m12-2-4 2"/></svg>`,
    scene: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="m3 15 5-5 4 4 3-3 6 5"/><circle cx="9" cy="8.5" r="1.2"/></svg>`,
    style: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a9 9 0 1 0 0 18h1.5a2.5 2.5 0 0 0 0-5H12a2 2 0 0 1 0-4h4a5 5 0 0 0 0-9h-4Z"/><circle cx="8" cy="10" r="1"/><circle cx="12" cy="7.5" r="1"/><circle cx="16" cy="10" r="1"/></svg>`,
    output: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="3"/><path d="m3 16 5-5 4 4 4-4 5 5"/><circle cx="8.5" cy="8.5" r="1.5"/></svg>`,
    spark: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="m12 3 2.1 6.6L21 12l-6.9 2.4L12 21l-2.1-6.6L3 12l6.9-2.4L12 3Z"/></svg>`,
    folder: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" style="width:15px;height:15px"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z"/></svg>`,
    upload: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" style="width:16px;height:16px"><path d="M12 16V4m0 0-4 4m4-4 4 4"/><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/></svg>`,
};

const STYLE_PRESETS = [
    { id: "generic_universal@v1", title: "通用纯净底座", desc: "最适合挂载自训 LoRA / 自由画风" },
    { id: "casual_cartoon@v1", title: "欧美休闲卡通", desc: "SLG / 休闲图标与厚实倒角" },
    { id: "ink_wuxia@v1", title: "国风水墨武侠", desc: "东方仙侠工笔墨线与写意韵味" },
    { id: "fantasy_handpainted@v1", title: "奇幻厚涂手绘", desc: "经典水粉厚涂与暖铜高光" },
];

const PROP_CATEGORIES = [
    ["weapon", "武器"],
    ["flask", "药水"],
    ["bell", "铃铛"],
    ["compass", "罗盘"],
    ["lantern", "灯笼"],
    ["key", "钥匙"],
    ["chest", "宝箱"],
    ["armor", "护甲"],
    ["generic", "通用"],
];

const PROP_RARITIES = [
    ["common", "普通", "#a8afba"],
    ["uncommon", "精良", "#7ec9a3"],
    ["rare", "稀有", "#79b5ef"],
    ["epic", "史诗", "#bc98eb"],
];

const RIG_ISSUE_ZH = {
    legs_touch: "双腿粘连或被长裙遮挡",
    arm_touches_body: "手臂贴紧身体（缺少留空）",
    arm_folded: "手臂弯曲折叠",
    toe_not_right: "脚尖未朝向右方",
    palm_to_camera: "手掌朝向镜头（手检未通过）",
    not_facing_right: "角色未朝向右侧 3/4 视角",
    profile_or_hidden_far_side: "纯侧身遮挡了远侧肢体",
    legs_crossed_or_together: "双腿并拢或交叉",
    missing_or_weak: "关键骨骼点被遮挡或置信度不足",
    opaque_background: "背景未成功抠除透明",
};

function explainRigIssues(issues) {
    if (!Array.isArray(issues) || !issues.length) return "";
    const labels = [];
    for (const raw of issues) {
        const key = String(raw).split(":")[0];
        const zh = RIG_ISSUE_ZH[key] || raw;
        if (!labels.includes(zh)) labels.push(zh);
    }
    return labels.join("、");
}

function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

function hideWidget(widget) {
    if (!widget) return;
    widget.hidden = true;
    widget.options = widget.options || {};
    widget.options.hidden = true;
    widget.options.surfaces = { canvas: "never", vueNode: "never", panel: "never" };
}

function imageUrl(file) {
    return api.apiURL(
        `/view?${new URLSearchParams({
            filename: file.filename,
            subfolder: file.subfolder || "",
            type: file.type || "temp",
        })}`
    );
}

function countCsvRows(text) {
    const lines = String(text || "")
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean);
    return Math.max(0, lines.length - 1);
}

async function decodeCsvFile(file) {
    const buf = await file.arrayBuffer();
    try {
        return new TextDecoder("utf-8", { fatal: true }).decode(buf);
    } catch {
        try {
            return new TextDecoder("gb18030").decode(buf);
        } catch {
            return new TextDecoder("utf-8").decode(buf);
        }
    }
}

function pickLocalCsv(onLoaded) {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = ".csv,.txt,text/csv";
    input.style.display = "none";
    document.body.appendChild(input);
    input.onchange = async () => {
        try {
            const file = input.files?.[0];
            if (!file) return;
            const text = await decodeCsvFile(file);
            onLoaded(file.name, text);
        } finally {
            input.remove();
        }
    };
    input.click();
}

async function openOutputFolder(outputDir) {
    const resp = await api.fetchApi("/gameasset/open_output_dir", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ output_dir: outputDir || "" }),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || !data.ok) {
        throw new Error(data.error || `打开目录失败 (HTTP ${resp.status})`);
    }
    return data.opened || "GameAsset-Flow";
}

function extractDirFromPayload(val) {
    if (!val) return "";
    if (Array.isArray(val)) return extractDirFromPayload(val[0]);
    const text = String(val).trim();
    if (!text) return "";
    if (text.startsWith("{")) {
        try {
            const obj = JSON.parse(text);
            return obj.directory || obj.export_dir || obj.output_dir || "";
        } catch {
            return "";
        }
    }
    return text.startsWith("未归档") ? "" : text;
}

class StudioPanelBase {
    constructor(node, { name, title, eyebrow, subtitle, icon, minSize, widgetNames }) {
        this.node = node;
        this.widgetNames = widgetNames;
        this.widgets = {};
        for (const w of node.widgets || []) {
            if (widgetNames.includes(w.name)) {
                this.widgets[w.name] = w;
                hideWidget(w);
            }
        }
        this.root = el("div", "ga-root");
        this.root.innerHTML = `
            <header class="ga-header">
                <div class="ga-emblem">${icon}</div>
                <div class="ga-brand">
                    <div class="ga-eyebrow">${eyebrow}</div>
                    <h2>${title}</h2>
                    <p>${subtitle}</p>
                </div>
                <span class="ga-status" data-tone="idle"><i></i><span>准备就绪</span></span>
            </header>
            <div class="ga-body"></div>
            <footer class="ga-footer">
                <span class="ga-foot-left">本地离线运行 · 资产自动归档</span>
                <span class="ga-foot-right">GameAsset-Flow</span>
            </footer>
        `;
        this.body = this.root.querySelector(".ga-body");
        this.statusEl = this.root.querySelector(".ga-status");
        this.footLeft = this.root.querySelector(".ga-foot-left");
        this.footRight = this.root.querySelector(".ga-foot-right");

        // Isolate canvas pan/zoom/shortcuts when interacting with the studio UI.
        this.root.addEventListener("pointerdown", (e) => e.stopPropagation());
        this.root.addEventListener("wheel", (e) => e.stopPropagation(), { passive: true });
        this.root.addEventListener("keydown", (e) => {
            e.stopPropagation();
            if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && typeof this.queue === "function") {
                e.preventDefault();
                void this.queue();
            }
        });

        this.domWidget = node.addDOMWidget(name, "custom", this.root, {
            serialize: false,
            hideOnZoom: false,
            minNodeSize: minSize,
            afterResize() {
                this.width = node.size[0];
                this.element.style.width = `${Math.max(260, this.width - this.margin * 2)}px`;
            },
        });
        this.domWidget.serialize = false;
        this.domWidget.computeLayoutSize = () => ({
            minWidth: minSize[0] - 24,
            minHeight: Math.max(360, minSize[1] - 110),
        });

        node.color = "#2d2924";
        node.bgcolor = "#15171d";
        node.boxcolor = "#d3aa72";
        node.title = title;
        node.setSize([Math.max(minSize[0], node.size[0]), Math.max(minSize[1], node.size[1])]);

        this._installQueueListeners();
    }

    get(name) {
        return this.widgets[name]?.value;
    }

    set(name, value, skipSync = false) {
        const w = this.widgets[name];
        if (!w) return;
        w.value = value;
        if (typeof w.callback === "function") w.callback(value);
        this.node.graph?.change?.();
        this.node.setDirtyCanvas?.(true, true);
        if (!skipSync && typeof this.sync === "function") this.sync();
    }

    setStatus(text, tone = "idle") {
        this.statusEl.dataset.tone = tone;
        this.statusEl.querySelector("span").textContent = text;
    }

    async queue() {
        this.setStatus("正在本地运行…", "active");
        try {
            const ok = await app.queuePrompt(0, 1);
            if (ok === false) this.setStatus("未能提交队列", "warn");
        } catch (err) {
            this.setStatus("提交失败", "warn");
            console.error("[GameAsset-Flow] queuePrompt failed:", err);
        }
    }

    _installQueueListeners() {
        this._onExecuting = (e) => {
            if (e.detail == null) {
                if (this.statusEl.dataset.tone === "active") this.setStatus("已完成", "idle");
            } else if (this.statusEl.dataset.tone === "active") {
                this.setStatus("正在本地运行…", "active");
            }
        };
        this._onError = () => {
            if (this.statusEl.dataset.tone === "active") this.setStatus("运行出错", "warn");
        };
        this._onInterrupted = () => {
            if (this.statusEl.dataset.tone === "active") this.setStatus("已停止", "warn");
        };
        api.addEventListener("executing", this._onExecuting);
        api.addEventListener("execution_error", this._onError);
        api.addEventListener("execution_interrupted", this._onInterrupted);
    }

    buildDropzone({ defaultHint, onCsvLoaded, onClear }) {
        const wrap = el("div", "ga-section");
        const dz = el("div", "ga-dropzone");
        dz.innerHTML = `
            <div class="ga-dropzone-title">${ICONS.upload}<span>选择本地 CSV 表格，或直接拖入此处</span></div>
            <div class="ga-dropzone-sub">${defaultHint}</div>
        `;
        const meta = el("div", "ga-dropzone-meta");
        meta.hidden = true;
        const metaText = el("span", "", "");
        const clearBtn = el("button", "ga-chip-btn", "清除表格");
        clearBtn.type = "button";
        meta.append(metaText, clearBtn);

        const handleFile = async (file) => {
            if (!file) return;
            const text = await decodeCsvFile(file);
            onCsvLoaded(file.name, text);
        };

        dz.addEventListener("click", () => pickLocalCsv((name, text) => onCsvLoaded(name, text)));
        dz.addEventListener("dragover", (e) => {
            e.preventDefault();
            e.stopPropagation();
            dz.classList.add("is-dragover");
        });
        dz.addEventListener("dragleave", () => dz.classList.remove("is-dragover"));
        dz.addEventListener("drop", async (e) => {
            e.preventDefault();
            e.stopPropagation();
            dz.classList.remove("is-dragover");
            const file = e.dataTransfer?.files?.[0];
            if (file) await handleFile(file);
        });
        clearBtn.addEventListener("click", (e) => {
            e.stopPropagation();
            onClear();
        });

        wrap.append(dz, meta);
        return {
            el: wrap,
            update(filename, csvText) {
                const trimmed = String(csvText || "").trim();
                if (trimmed) {
                    const rows = countCsvRows(trimmed);
                    meta.hidden = false;
                    metaText.textContent = filename
                        ? `✓ 已载入「${filename}」 · 共 ${rows} 条数据`
                        : `✓ 已载入表格内容 · 共 ${rows} 条数据`;
                } else {
                    meta.hidden = true;
                }
            },
        };
    }

    buildAdvancedSection(drawerContent, toggleLabel = "高级选项") {
        const toggle = el("button", "ga-adv-toggle");
        toggle.type = "button";
        toggle.setAttribute("aria-expanded", "false");
        toggle.innerHTML = `<span>${toggleLabel}</span><i class="ga-adv-badge" hidden></i><span class="ga-caret">⌄</span>`;

        const drawer = el("section", "ga-adv-drawer");
        drawer.hidden = true;
        drawer.append(drawerContent);

        toggle.addEventListener("click", () => {
            drawer.hidden = !drawer.hidden;
            const open = !drawer.hidden;
            toggle.setAttribute("aria-expanded", String(open));
            toggle.querySelector(".ga-caret").textContent = open ? "⌃" : "⌄";
            if (open) {
                requestAnimationFrame(() => drawer.scrollIntoView({ behavior: "smooth", block: "nearest" }));
            }
        });

        return {
            toggle,
            drawer,
            setBadge(visible) {
                toggle.querySelector(".ga-adv-badge").hidden = !visible;
            },
        };
    }

    restore() {
        if (typeof this.sync === "function") this.sync();
    }

    destroy() {
        api.removeEventListener("executing", this._onExecuting);
        api.removeEventListener("execution_error", this._onError);
        api.removeEventListener("execution_interrupted", this._onInterrupted);
    }
}

/* ============================================================================
 * 1. GameAssetCsvBatchLoader — 道具批量工坊
 * ============================================================================ */
class PropsStudioPanel extends StudioPanelBase {
    constructor(node) {
        super(node, {
            name: "ga_props_studio",
            title: "道具批量工坊",
            eyebrow: "GAMEASSET-FLOW · PROPS",
            subtitle: "导表批量或单件手填，一键输出透明图标",
            icon: ICONS.prop,
            minSize: [520, 740],
            widgetNames: [
                "csv_path", "run_id", "start_row", "limit", "base_seed",
                "use_art_notes", "skip_completed", "csv_text",
                "single_name", "single_category", "single_rarity",
                "single_target_size", "single_description", "auto_retry_limit",
            ],
        });
        this.loadedFileName = "";
        this.mode = String(this.get("single_description") || "").trim() ? "single" : "csv";
        this._autoRetryActive = false;
        this._autoRetryLeft = 0;
        this._autoRetryRound = 0;
        this._needsReviewCount = 0;
        this._autoRetryTimer = null;
        this._onNodeExecuted = (e) => {
            if (!this._autoRetryActive) return;
            const statusList = e?.detail?.output?.status;
            if (Array.isArray(statusList) && statusList.some((s) => String(s) === "needs_review")) {
                this._needsReviewCount += 1;
            }
        };
        api.addEventListener("executed", this._onNodeExecuted);
        this.build();
        this.sync();
    }

    async queue() {
        clearTimeout(this._autoRetryTimer);
        this._autoRetryRound = 0;
        this._needsReviewCount = 0;
        const limit = Math.max(0, Math.min(4, Math.round(Number(this.get("auto_retry_limit") ?? 2))));
        this._autoRetryLeft = limit;
        this._autoRetryActive = true;
        return super.queue();
    }

    _installQueueListeners() {
        this._onExecuting = (e) => {
            if (e.detail == null) {
                if (
                    this._autoRetryActive &&
                    this._needsReviewCount > 0 &&
                    this._autoRetryLeft > 0 &&
                    Boolean(this.get("skip_completed"))
                ) {
                    const failedCnt = this._needsReviewCount;
                    this._autoRetryLeft -= 1;
                    this._autoRetryRound += 1;
                    this._needsReviewCount = 0;
                    this.setStatus(`质检自动返修 第 ${this._autoRetryRound} 轮…`, "active");
                    this.footLeft.textContent = `${failedCnt} 件未过门禁 · 自动跳过合格项并换新种子重画…`;
                    this._autoRetryTimer = setTimeout(async () => {
                        if (!this._autoRetryActive) return;
                        try {
                            await app.queuePrompt(0, 1);
                        } catch (err) {
                            this._autoRetryActive = false;
                            this.setStatus("自动返修提交失败", "warn");
                            console.error("[GameAsset-Flow] auto-retry failed:", err);
                        }
                    }, 350);
                    return;
                }
                const remFailed = this._needsReviewCount;
                this._autoRetryActive = false;
                if (this.statusEl.dataset.tone === "active") {
                    if (remFailed > 0) {
                        this.setStatus(`已完成 · ${remFailed} 件待复核`, "warn");
                    } else if (this._autoRetryRound > 0) {
                        this.setStatus(`自动返修全部过关`, "idle");
                    } else {
                        this.setStatus("已完成", "idle");
                    }
                }
            } else if (this.statusEl.dataset.tone === "active") {
                if (this._autoRetryRound > 0) {
                    this.setStatus(`质检自动返修 第 ${this._autoRetryRound} 轮…`, "active");
                } else {
                    this.setStatus("正在本地运行…", "active");
                }
            }
        };
        this._onError = () => {
            clearTimeout(this._autoRetryTimer);
            this._autoRetryActive = false;
            if (this.statusEl.dataset.tone === "active") this.setStatus("运行出错", "warn");
        };
        this._onInterrupted = () => {
            clearTimeout(this._autoRetryTimer);
            this._autoRetryActive = false;
            if (this.statusEl.dataset.tone === "active") this.setStatus("已停止", "warn");
        };
        api.addEventListener("executing", this._onExecuting);
        api.addEventListener("execution_error", this._onError);
        api.addEventListener("execution_interrupted", this._onInterrupted);
    }

    destroy() {
        clearTimeout(this._autoRetryTimer);
        api.removeEventListener("executed", this._onNodeExecuted);
        super.destroy();
    }

    build() {
        // 01 Mode tabs
        const secMode = el("section", "ga-section");
        secMode.innerHTML = `<div class="ga-sec-head"><span>01 <b>选择输入方式</b></span><span class="ga-hint">表格批量优先 · 也可单件即画</span></div>`;
        const tabs = el("div", "ga-tabs");
        this.tabCsv = el("button", "ga-tab", "📄 导入 CSV 表格");
        this.tabCsv.type = "button";
        this.tabSingle = el("button", "ga-tab", "✏️ 单件手填描述");
        this.tabSingle.type = "button";
        tabs.append(this.tabCsv, this.tabSingle);
        secMode.append(tabs);

        this.tabCsv.addEventListener("click", () => {
            this.mode = "csv";
            if (String(this.get("single_description") || "").trim()) {
                this.set("single_description", "", true);
            }
            this.sync();
        });
        this.tabSingle.addEventListener("click", () => {
            this.mode = "single";
            this.sync();
            this.singleDesc.focus();
        });

        // CSV Panel
        this.csvPane = el("div", "ga-section");
        this.dropzone = this.buildDropzone({
            defaultHint: "支持 Windows Excel 导出的 UTF-8 / GBK 表格；不选时默认读取项目示例表",
            onCsvLoaded: (name, text) => {
                this.loadedFileName = name;
                this.mode = "csv";
                this.set("single_description", "", true);
                this.set("csv_text", text);
            },
            onClear: () => {
                this.loadedFileName = "";
                this.set("csv_text", "");
            },
        });
        this.csvPane.append(this.dropzone.el);

        // Quantity row
        const qtyRow = el("div", "ga-row");
        const qtyLabel = el("span", "ga-label", "本次生成件数");
        const stepper = el("div", "ga-stepper");
        const btnMinus = el("button", "", "−");
        btnMinus.type = "button";
        this.qtyInput = el("input");
        this.qtyInput.type = "number";
        this.qtyInput.min = "0";
        this.qtyInput.max = "500";
        const btnPlus = el("button", "", "＋");
        btnPlus.type = "button";
        stepper.append(btnMinus, this.qtyInput, btnPlus);

        const qtyPresets = el("div", "ga-pills");
        this.qtyButtons = [];
        for (const [val, label] of [[1, "1 件"], [3, "3 件"], [6, "6 件"], [0, "全部"]]) {
            const b = el("button", "ga-pill", label);
            b.type = "button";
            b.dataset.val = String(val);
            b.addEventListener("click", () => this.set("limit", val));
            qtyPresets.append(b);
            this.qtyButtons.push(b);
        }
        btnMinus.addEventListener("click", () => this.set("limit", Math.max(0, Number(this.get("limit") || 0) - 1)));
        btnPlus.addEventListener("click", () => this.set("limit", Math.max(0, Number(this.get("limit") || 0) + 1)));
        this.qtyInput.addEventListener("change", () => {
            const n = Math.max(0, Math.round(Number(this.qtyInput.value) || 0));
            this.set("limit", n);
        });
        qtyRow.append(qtyLabel, stepper, qtyPresets);
        this.csvPane.append(qtyRow);

        // Single Manual Panel
        this.singlePane = el("div", "ga-section");
        const nameRow = el("div", "ga-grid-2");
        const fName = el("label", "ga-field");
        fName.innerHTML = `<span class="ga-label">道具名称</span>`;
        this.singleName = el("input", "ga-input");
        this.singleName.placeholder = "例如：青莲古剑";
        this.singleName.addEventListener("input", () => this.set("single_name", this.singleName.value, true));
        fName.append(this.singleName);

        const fCat = el("label", "ga-field");
        fCat.innerHTML = `<span class="ga-label">物品品类（可自定义）</span>`;
        this.singleCat = el("input", "ga-input");
        this.singleCat.placeholder = "如 sword / potion / bell";
        this.singleCat.addEventListener("input", () => this.set("single_category", this.singleCat.value));
        fCat.append(this.singleCat);
        nameRow.append(fName, fCat);

        this.catPills = el("div", "ga-pills");
        this.catButtons = [];
        for (const [code, label] of PROP_CATEGORIES) {
            const b = el("button", "ga-pill", label);
            b.type = "button";
            b.dataset.code = code;
            b.addEventListener("click", () => this.set("single_category", code));
            this.catPills.append(b);
            this.catButtons.push(b);
        }

        const fDesc = el("label", "ga-field");
        fDesc.innerHTML = `<span class="ga-label">道具画面描述 <span class="ga-hint">中英文均可</span></span>`;
        this.singleDesc = el("textarea", "ga-textarea");
        this.singleDesc.placeholder = "例如：玉柄青锋古剑，青铜莲花剑格，轮廓清晰，材质分明…";
        this.singleDesc.addEventListener("input", () => this.set("single_description", this.singleDesc.value, true));
        fDesc.append(this.singleDesc);

        const metaRow = el("div", "ga-row");
        metaRow.style.justifyContent = "space-between";
        const rarityBox = el("div", "ga-pills");
        this.rarityButtons = [];
        for (const [code, label, color] of PROP_RARITIES) {
            const b = el("button", "ga-pill", label);
            b.type = "button";
            b.dataset.code = code;
            b.style.borderColor = `${color}44`;
            b.addEventListener("click", () => this.set("single_rarity", code));
            rarityBox.append(b);
            this.rarityButtons.push(b);
        }
        const sizeBox = el("div", "ga-pills");
        this.sizeButtons = [];
        for (const sz of ["256", "512"]) {
            const b = el("button", "ga-pill", `${sz}px`);
            b.type = "button";
            b.dataset.val = sz;
            b.addEventListener("click", () => this.set("single_target_size", sz));
            sizeBox.append(b);
            this.sizeButtons.push(b);
        }
        metaRow.append(rarityBox, sizeBox);
        this.singlePane.append(nameRow, this.catPills, fDesc, metaRow);

        // Actions + Advanced Drawer
        const advWrap = el("div", "ga-section");
        const advGrid = el("div", "ga-grid-3");

        const mkNum = (title, key, min) => {
            const wrap = el("label", "ga-field");
            wrap.innerHTML = `<span class="ga-label">${title}</span>`;
            const inp = el("input", "ga-input");
            inp.type = "number";
            inp.min = String(min);
            inp.addEventListener("change", () => this.set(key, Math.max(min, Math.round(Number(inp.value) || min))));
            wrap.append(inp);
            return { wrap, inp };
        };
        const mkText = (title, key, placeholder = "") => {
            const wrap = el("label", "ga-field");
            wrap.innerHTML = `<span class="ga-label">${title}</span>`;
            const inp = el("input", "ga-input");
            inp.placeholder = placeholder;
            inp.addEventListener("change", () => this.set(key, inp.value));
            wrap.append(inp);
            return { wrap, inp };
        };

        this.fRunId = mkText("输出批次目录名", "run_id", "pro_props_universal");
        this.fStartRow = mkNum("起始数据行", "start_row", 1);
        this.fSeed = mkNum("基础随机种子", "base_seed", 0);
        advGrid.append(this.fRunId.wrap, this.fStartRow.wrap, this.fSeed.wrap);

        this.fCsvPath = mkText("默认相对表格路径（未拖入表格时生效）", "csv_path", "examples/props.csv");

        const switches = el("div", "ga-row");
        switches.style.justifyContent = "space-between";
        this.swArtNotes = this._makeSwitch("启用表内美术备注", "use_art_notes");
        this.swSkip = this._makeSwitch("自动跳过已完成道具", "skip_completed");
        switches.append(this.swArtNotes.el, this.swSkip.el);

        const retryRow = el("div", "ga-row");
        retryRow.style.justifyContent = "space-between";
        retryRow.append(el("span", "ga-label", "质检不合格自动换种子重跑"));
        const retryPills = el("div", "ga-pills");
        this.retryButtons = [];
        for (const [val, label] of [[0, "关闭"], [1, "1 轮"], [2, "2 轮"], [3, "3 轮"]]) {
            const b = el("button", "ga-pill", label);
            b.type = "button";
            b.dataset.val = String(val);
            b.addEventListener("click", () => this.set("auto_retry_limit", val));
            retryPills.append(b);
            this.retryButtons.push(b);
        }
        retryRow.append(retryPills);

        const fRawCsv = el("label", "ga-field");
        fRawCsv.innerHTML = `<span class="ga-label">已载入 / 粘贴的 CSV 原文</span>`;
        this.rawCsvArea = el("textarea", "ga-textarea");
        this.rawCsvArea.style.minHeight = "56px";
        this.rawCsvArea.placeholder = "也可以直接在此粘贴含表头的 CSV 文本…";
        this.rawCsvArea.addEventListener("change", () => this.set("csv_text", this.rawCsvArea.value));
        fRawCsv.append(this.rawCsvArea);

        advWrap.append(advGrid, this.fCsvPath.wrap, switches, retryRow, fRawCsv);
        this.adv = this.buildAdvancedSection(advWrap, "高级选项");

        const actions = el("div", "ga-actions");
        const btnRun = el("button", "ga-btn-primary");
        btnRun.type = "button";
        btnRun.innerHTML = `${ICONS.spark}<span>开始生成道具</span><small>本地运行</small>`;
        btnRun.title = "立即将当前工作流提交到本地 ComfyUI 队列（Ctrl + Enter）";
        btnRun.addEventListener("click", () => void this.queue());
        actions.append(btnRun, this.adv.toggle);

        this.body.append(secMode, this.csvPane, this.singlePane, actions, this.adv.drawer);
        this.footRight.textContent = "自动抠图 · 质检 · 透明归档";
    }

    _makeSwitch(label, key) {
        const wrap = el("label", "ga-switch");
        const inp = el("input");
        inp.type = "checkbox";
        inp.addEventListener("change", () => this.set(key, inp.checked));
        wrap.append(inp, el("span", "", label));
        return { el: wrap, inp };
    }

    sync() {
        const hasSingle = Boolean(String(this.get("single_description") || "").trim());
        if (hasSingle && this.mode !== "single") this.mode = "single";

        this.tabCsv.classList.toggle("is-active", this.mode === "csv");
        this.tabSingle.classList.toggle("is-active", this.mode === "single");
        this.csvPane.hidden = this.mode !== "csv";
        this.singlePane.hidden = this.mode !== "single";

        const csvText = String(this.get("csv_text") || "");
        this.dropzone.update(this.loadedFileName, csvText);
        const limit = Number(this.get("limit") ?? 0);
        this.qtyInput.value = String(limit);
        for (const b of this.qtyButtons) {
            b.classList.toggle("is-selected", Number(b.dataset.val) === limit);
        }

        this.singleName.value = String(this.get("single_name") || "");
        const cat = String(this.get("single_category") || "generic");
        this.singleCat.value = cat;
        for (const b of this.catButtons) b.classList.toggle("is-selected", b.dataset.code === cat);
        this.singleDesc.value = String(this.get("single_description") || "");
        const rar = String(this.get("single_rarity") || "common");
        for (const b of this.rarityButtons) b.classList.toggle("is-selected", b.dataset.code === rar);
        const sz = String(this.get("single_target_size") || "512");
        for (const b of this.sizeButtons) b.classList.toggle("is-selected", b.dataset.val === sz);

        this.fRunId.inp.value = String(this.get("run_id") || "");
        this.fStartRow.inp.value = String(this.get("start_row") ?? 1);
        this.fSeed.inp.value = String(this.get("base_seed") ?? 42);
        this.fCsvPath.inp.value = String(this.get("csv_path") || "");
        this.swArtNotes.inp.checked = Boolean(this.get("use_art_notes"));
        this.swSkip.inp.checked = Boolean(this.get("skip_completed"));
        const retryLim = Number(this.get("auto_retry_limit") ?? 2);
        for (const b of this.retryButtons || []) {
            b.classList.toggle("is-selected", Number(b.dataset.val) === retryLim);
        }
        this.rawCsvArea.value = csvText;

        this.footLeft.textContent =
            this.mode === "single"
                ? `单件模式 · ${sz}px 透明 PNG`
                : `批次 ${this.get("run_id") || "默认"} · ${limit === 0 ? "读取至表尾" : `生成 ${limit} 件`}`;
        this.footRight.textContent = retryLim > 0 ? `自动抠图 · 质检返修 ≤${retryLim}轮` : "自动抠图 · 质检 · 透明归档";
    }
}

/* ============================================================================
 * 2. GameCharacterCsvLoader — 角色拆件工坊
 * ============================================================================ */
class CharacterStudioPanel extends StudioPanelBase {
    constructor(node) {
        super(node, {
            name: "ga_character_studio",
            title: "角色拆件工坊",
            eyebrow: "GAMEASSET-FLOW · CHARACTER",
            subtitle: "从文字起稿到 12 部件 2D 骨骼与步态绑定",
            icon: ICONS.character,
            minSize: [520, 740],
            widgetNames: [
                "csv_path", "run_id", "asset_id", "start_row", "limit",
                "base_seed", "use_art_notes", "csv_text", "rig_view",
                "single_name", "single_description", "single_outfit",
            ],
        });
        this.loadedFileName = "";
        this.mode = String(this.get("single_description") || "").trim() ? "single" : "csv";
        this.build();
        this.sync();
    }

    build() {
        // 01 Rig view selector
        const secView = el("section", "ga-section");
        secView.innerHTML = `<div class="ga-sec-head"><span>01 <b>输出视角与用途</b></span><span class="ga-hint">决定拆件数量与骨骼结构</span></div>`;
        const viewGrid = el("div", "ga-choice-grid");
        this.viewCards = [];
        for (const item of [
            { val: "three_quarter_right", title: "右向 3/4 走路版", desc: "12 部件含脚踝 · PSD + Spine + 步态试走" },
            { val: "front_apose", title: "正面 A-Pose 建模版", desc: "10 部件正视 · 同步输出三视图参考图" },
        ]) {
            const card = el("button", "ga-choice-card");
            card.type = "button";
            card.dataset.val = item.val;
            card.innerHTML = `<strong>${item.title}</strong><span>${item.desc}</span>`;
            card.addEventListener("click", () => this.set("rig_view", item.val));
            viewGrid.append(card);
            this.viewCards.push(card);
        }
        secView.append(viewGrid);

        // 02 Input mode
        const secMode = el("section", "ga-section");
        secMode.innerHTML = `<div class="ga-sec-head"><span>02 <b>角色内容来源</b></span><span class="ga-hint">导表批量或单人手填</span></div>`;
        const tabs = el("div", "ga-tabs");
        this.tabCsv = el("button", "ga-tab", "📄 导入角色 CSV 表");
        this.tabCsv.type = "button";
        this.tabSingle = el("button", "ga-tab", "✏️ 单人手填设定");
        this.tabSingle.type = "button";
        tabs.append(this.tabCsv, this.tabSingle);
        secMode.append(tabs);

        this.tabCsv.addEventListener("click", () => {
            this.mode = "csv";
            if (String(this.get("single_description") || "").trim()) this.set("single_description", "", true);
            this.sync();
        });
        this.tabSingle.addEventListener("click", () => {
            this.mode = "single";
            this.sync();
            this.singleDesc.focus();
        });

        // CSV pane
        this.csvPane = el("div", "ga-section");
        this.dropzone = this.buildDropzone({
            defaultHint: "支持拖入或选择角色策划表 (.csv)；不选时默认读取项目示例角色表",
            onCsvLoaded: (name, text) => {
                this.loadedFileName = name;
                this.mode = "csv";
                this.set("single_description", "", true);
                this.set("csv_text", text);
            },
            onClear: () => {
                this.loadedFileName = "";
                this.set("csv_text", "");
            },
        });
        const fAssetId = el("label", "ga-field");
        fAssetId.innerHTML = `<span class="ga-label">指定角色编号 <span class="ga-hint">留空则按表格行号依次生成</span></span>`;
        this.assetIdInp = el("input", "ga-input");
        this.assetIdInp.placeholder = "例如：CHAR_MIRA_001（留空读首行）";
        this.assetIdInp.addEventListener("change", () => this.set("asset_id", this.assetIdInp.value));
        fAssetId.append(this.assetIdInp);
        this.csvPane.append(this.dropzone.el, fAssetId);

        // Single pane
        this.singlePane = el("div", "ga-section");
        const fName = el("label", "ga-field");
        fName.innerHTML = `<span class="ga-label">角色名称</span>`;
        this.singleName = el("input", "ga-input");
        this.singleName.placeholder = "例如：赤羽剑客";
        this.singleName.addEventListener("input", () => this.set("single_name", this.singleName.value, true));
        fName.append(this.singleName);

        const fDesc = el("label", "ga-field");
        fDesc.innerHTML = `<span class="ga-label">外貌与体型描述</span>`;
        this.singleDesc = el("textarea", "ga-textarea");
        this.singleDesc.placeholder = "例如：黑发高马尾青年侠客，眼神锐利，修长身材，带红色围巾…";
        this.singleDesc.addEventListener("input", () => this.set("single_description", this.singleDesc.value, true));
        fDesc.append(this.singleDesc);

        const fOutfit = el("label", "ga-field");
        fOutfit.innerHTML = `<span class="ga-label">服装与鞋靴描述 <span class="ga-hint">短上衣+清晰裤靴更利于 2D 拆件</span></span>`;
        this.singleOutfit = el("input", "ga-input");
        this.singleOutfit.placeholder = "例如：短款暗红夹克、束腰皮带、深色长裤与高帮皮靴";
        this.singleOutfit.addEventListener("input", () => this.set("single_outfit", this.singleOutfit.value, true));
        fOutfit.append(this.singleOutfit);
        this.singlePane.append(fName, fDesc, fOutfit);

        // Advanced drawer
        const advWrap = el("div", "ga-section");
        const advGrid = el("div", "ga-grid-3");
        const mkField = (title, key, type = "text", min = 0) => {
            const wrap = el("label", "ga-field");
            wrap.innerHTML = `<span class="ga-label">${title}</span>`;
            const inp = el("input", "ga-input");
            inp.type = type;
            if (type === "number") inp.min = String(min);
            inp.addEventListener("change", () => {
                this.set(key, type === "number" ? Math.max(min, Math.round(Number(inp.value) || min)) : inp.value);
            });
            wrap.append(inp);
            return { wrap, inp };
        };
        this.fRunId = mkField("输出批次目录名", "run_id", "text");
        this.fStartRow = mkField("起始数据行", "start_row", "number", 1);
        this.fLimit = mkField("生成人数（0=全部）", "limit", "number", 0);
        this.fSeed = mkField("基础随机种子", "base_seed", "number", 0);
        this.fCsvPath = mkField("默认相对表格路径", "csv_path", "text");
        advGrid.append(this.fRunId.wrap, this.fStartRow.wrap, this.fLimit.wrap);

        const advGrid2 = el("div", "ga-grid-2");
        advGrid2.append(this.fSeed.wrap, this.fCsvPath.wrap);

        const swWrap = el("label", "ga-switch");
        this.swNotes = el("input");
        this.swNotes.type = "checkbox";
        this.swNotes.addEventListener("change", () => this.set("use_art_notes", this.swNotes.checked));
        swWrap.append(this.swNotes, el("span", "", "启用表内美术备注"));

        const fRaw = el("label", "ga-field");
        fRaw.innerHTML = `<span class="ga-label">已载入 / 粘贴的角色 CSV 原文</span>`;
        this.rawCsvArea = el("textarea", "ga-textarea");
        this.rawCsvArea.style.minHeight = "54px";
        this.rawCsvArea.addEventListener("change", () => this.set("csv_text", this.rawCsvArea.value));
        fRaw.append(this.rawCsvArea);

        advWrap.append(advGrid, advGrid2, swWrap, fRaw);
        this.adv = this.buildAdvancedSection(advWrap, "高级选项");

        const actions = el("div", "ga-actions");
        const btnRun = el("button", "ga-btn-primary");
        btnRun.type = "button";
        btnRun.innerHTML = `${ICONS.spark}<span>生成角色与 2D 骨骼</span><small>本地运行</small>`;
        btnRun.addEventListener("click", () => void this.queue());
        actions.append(btnRun, this.adv.toggle);

        this.body.append(secView, secMode, this.csvPane, this.singlePane, actions, this.adv.drawer);
        this.footRight.textContent = "RTMPose · 手部复核 · PSD + Spine";
    }

    sync() {
        const view = String(this.get("rig_view") || "three_quarter_right");
        for (const c of this.viewCards) c.classList.toggle("is-selected", c.dataset.val === view);

        const hasSingle = Boolean(String(this.get("single_description") || "").trim());
        if (hasSingle && this.mode !== "single") this.mode = "single";
        this.tabCsv.classList.toggle("is-active", this.mode === "csv");
        this.tabSingle.classList.toggle("is-active", this.mode === "single");
        this.csvPane.hidden = this.mode !== "csv";
        this.singlePane.hidden = this.mode !== "single";

        const csvText = String(this.get("csv_text") || "");
        this.dropzone.update(this.loadedFileName, csvText);
        this.assetIdInp.value = String(this.get("asset_id") || "");
        this.singleName.value = String(this.get("single_name") || "");
        this.singleDesc.value = String(this.get("single_description") || "");
        this.singleOutfit.value = String(this.get("single_outfit") || "");

        this.fRunId.inp.value = String(this.get("run_id") || "");
        this.fStartRow.inp.value = String(this.get("start_row") ?? 1);
        this.fLimit.inp.value = String(this.get("limit") ?? 1);
        this.fSeed.inp.value = String(this.get("base_seed") ?? 40);
        this.fCsvPath.inp.value = String(this.get("csv_path") || "");
        this.swNotes.checked = Boolean(this.get("use_art_notes"));
        this.rawCsvArea.value = csvText;

        this.footLeft.textContent = view === "three_quarter_right" ? "右向 12 部件含脚踝" : "正面 10 部件建模版";
    }
}

/* ============================================================================
 * 3. GameSceneCsvLoader — 2D 横版场景工坊
 * ============================================================================ */
class SceneStudioPanel extends StudioPanelBase {
    constructor(node) {
        super(node, {
            name: "ga_scene_studio",
            title: "2D 横版场景工坊",
            eyebrow: "GAMEASSET-FLOW · 2D STAGE",
            subtitle: "自动分拆远景 / 中景 / 地面 / 3 件前景四层视差关卡",
            icon: ICONS.scene,
            minSize: [520, 820],
            widgetNames: [
                "csv_path", "scene_id", "csv_text", "single_name",
                "far_bg_desc", "midground_desc", "ground_desc",
                "fg_props_desc", "lighting_mood", "base_seed",
            ],
        });
        this.loadedFileName = "";
        this.mode = String(this.get("far_bg_desc") || "").trim() ? "single" : "csv";
        this.build();
        this.sync();
    }

    build() {
        const secMode = el("section", "ga-section");
        secMode.innerHTML = `<div class="ga-sec-head"><span>01 <b>选择关卡来源</b></span><span class="ga-hint">导表读取或手填任意新题材</span></div>`;
        const tabs = el("div", "ga-tabs");
        this.tabCsv = el("button", "ga-tab", "📄 导入场景 CSV 表");
        this.tabCsv.type = "button";
        this.tabSingle = el("button", "ga-tab", "✏️ 四层手填新关卡");
        this.tabSingle.type = "button";
        tabs.append(this.tabCsv, this.tabSingle);
        secMode.append(tabs);

        this.tabCsv.addEventListener("click", () => {
            this.mode = "csv";
            if (String(this.get("far_bg_desc") || "").trim()) {
                this.set("far_bg_desc", "", true);
                this.set("midground_desc", "", true);
                this.set("ground_desc", "", true);
            }
            this.sync();
        });
        this.tabSingle.addEventListener("click", () => {
            this.mode = "single";
            this.sync();
            this.fFar.focus();
        });

        // CSV pane
        this.csvPane = el("div", "ga-section");
        this.dropzone = this.buildDropzone({
            defaultHint: "支持拖入或选择 2D 横版场景表 (.csv)；不选默认读取项目示例关卡表",
            onCsvLoaded: (name, text) => {
                this.loadedFileName = name;
                this.mode = "csv";
                this.set("far_bg_desc", "", true);
                this.set("csv_text", text);
            },
            onClear: () => {
                this.loadedFileName = "";
                this.set("csv_text", "");
            },
        });
        const fSceneId = el("label", "ga-field");
        fSceneId.innerHTML = `<span class="ga-label">指定关卡编号 <span class="ga-hint">留空默认读取首行关卡</span></span>`;
        this.sceneIdInp = el("input", "ga-input");
        this.sceneIdInp.placeholder = "例如：STAGE_FOG_QUAY_01";
        this.sceneIdInp.addEventListener("change", () => this.set("scene_id", this.sceneIdInp.value));
        fSceneId.append(this.sceneIdInp);
        this.csvPane.append(this.dropzone.el, fSceneId);

        // 4-Layer manual pane
        this.singlePane = el("div", "ga-section");
        const mkLine = (label, key, placeholder, multi = false) => {
            const wrap = el("label", "ga-field");
            wrap.innerHTML = `<span class="ga-label">${label}</span>`;
            const inp = el(multi ? "textarea" : "input", multi ? "ga-textarea" : "ga-input");
            if (multi) inp.style.minHeight = "48px";
            inp.placeholder = placeholder;
            inp.addEventListener("input", () => this.set(key, inp.value, true));
            wrap.append(inp);
            return { wrap, inp };
        };
        const row1 = el("div", "ga-grid-2");
        const mName = mkLine("关卡名称", "single_name", "如：竹林古道");
        const mMood = mkLine("整体光影与氛围", "lighting_mood", "如：晨雾微光、冷青色调");
        row1.append(mName.wrap, mMood.wrap);

        const mFar = mkLine("① 远景天空与远山", "far_bg_desc", "如：云雾缭绕的竹海远峰与苍白晓月");
        const mMid = mkLine("② 中景建筑与立面", "midground_desc", "如：木质茶亭、石拱门与垂挂纸灯笼");
        const mGround = mkLine("③ 可行走地面材质", "ground_desc", "如：横向排布的湿润青石板古道，给角色预留平整行走带");
        const mProps = mkLine("④ 三件前景摆件（用 | 分隔）", "fg_props_desc", "石灯笼 | 竹篱笆桩 | 陶土酒坛");

        this.fSingleName = mName.inp;
        this.fMood = mMood.inp;
        this.fFar = mFar.inp;
        this.fMid = mMid.inp;
        this.fGround = mGround.inp;
        this.fProps = mProps.inp;
        this.singlePane.append(row1, mFar.wrap, mMid.wrap, mGround.wrap, mProps.wrap);

        // Advanced drawer
        const advWrap = el("div", "ga-section");
        const advGrid = el("div", "ga-grid-2");
        const fSeed = el("label", "ga-field");
        fSeed.innerHTML = `<span class="ga-label">基础随机种子</span>`;
        this.seedInp = el("input", "ga-input");
        this.seedInp.type = "number";
        this.seedInp.min = "0";
        this.seedInp.addEventListener("change", () => this.set("base_seed", Math.max(0, Math.round(Number(this.seedInp.value) || 0))));
        fSeed.append(this.seedInp);

        const fPath = el("label", "ga-field");
        fPath.innerHTML = `<span class="ga-label">默认相对场景表路径</span>`;
        this.pathInp = el("input", "ga-input");
        this.pathInp.addEventListener("change", () => this.set("csv_path", this.pathInp.value));
        fPath.append(this.pathInp);
        advGrid.append(fSeed, fPath);

        const fRaw = el("label", "ga-field");
        fRaw.innerHTML = `<span class="ga-label">已载入 / 粘贴的场景 CSV 原文</span>`;
        this.rawCsvArea = el("textarea", "ga-textarea");
        this.rawCsvArea.style.minHeight = "54px";
        this.rawCsvArea.addEventListener("change", () => this.set("csv_text", this.rawCsvArea.value));
        fRaw.append(this.rawCsvArea);

        advWrap.append(advGrid, fRaw);
        this.adv = this.buildAdvancedSection(advWrap, "高级选项");

        const actions = el("div", "ga-actions");
        const btnRun = el("button", "ga-btn-primary");
        btnRun.type = "button";
        btnRun.innerHTML = `${ICONS.spark}<span>生成四层横版场景</span><small>本地运行</small>`;
        btnRun.addEventListener("click", () => void this.queue());
        actions.append(btnRun, this.adv.toggle);

        this.body.append(secMode, this.csvPane, this.singlePane, actions, this.adv.drawer);
        this.footRight.textContent = "6 图共享 LoRA · PSD + 视差布局";
    }

    sync() {
        const hasManual = Boolean(String(this.get("far_bg_desc") || "").trim());
        if (hasManual && this.mode !== "single") this.mode = "single";
        this.tabCsv.classList.toggle("is-active", this.mode === "csv");
        this.tabSingle.classList.toggle("is-active", this.mode === "single");
        this.csvPane.hidden = this.mode !== "csv";
        this.singlePane.hidden = this.mode !== "single";

        const csvText = String(this.get("csv_text") || "");
        this.dropzone.update(this.loadedFileName, csvText);
        this.sceneIdInp.value = String(this.get("scene_id") || "");
        this.fSingleName.value = String(this.get("single_name") || "");
        this.fMood.value = String(this.get("lighting_mood") || "");
        this.fFar.value = String(this.get("far_bg_desc") || "");
        this.fMid.value = String(this.get("midground_desc") || "");
        this.fGround.value = String(this.get("ground_desc") || "");
        this.fProps.value = String(this.get("fg_props_desc") || "");
        this.seedInp.value = String(this.get("base_seed") ?? 38120);
        this.pathInp.value = String(this.get("csv_path") || "");
        this.rawCsvArea.value = csvText;
        this.footLeft.textContent = this.mode === "single" ? "四层手填自定义关卡" : `表内关卡：${this.get("scene_id") || "首行"}`;
    }
}

/* ============================================================================
 * 4. GameStyleConfig — 画风与 Krea 2 LoRA 控制面板
 * ============================================================================ */
class StyleLoraStudioPanel extends StudioPanelBase {
    constructor(node) {
        super(node, {
            name: "ga_style_lora_studio",
            title: "画风与 LoRA 控制",
            eyebrow: "STYLE & KREA 2 LORA",
            subtitle: "自由切换画风预设、自定义提示词与双槽 Krea 2 LoRA",
            icon: ICONS.style,
            minSize: [520, 580],
            widgetNames: [
                "style_profile", "custom_style_prompt", "custom_negative",
                "enable_lora", "lora_1", "lora_1_strength", "lora_1_trigger",
                "lora_2", "lora_2_strength", "lora_2_trigger", "enable_llm_expand",
                "enable_vlm_qc", "vlm_threshold",
            ],
        });
        this.build();
        this.sync();
    }

    _loraChoices(widgetName) {
        const raw = this.widgets[widgetName]?.options?.values;
        const list = typeof raw === "function" ? raw() : raw;
        return Array.isArray(list) && list.length ? list : ["none"];
    }

    _fillLoraSelect(selectEl, widgetName) {
        selectEl.innerHTML = "";
        for (const name of this._loraChoices(widgetName)) {
            const opt = el("option", "", name === "none" ? "不使用 LoRA（直通原底座）" : name);
            opt.value = name;
            selectEl.append(opt);
        }
    }

    build() {
        // 01 Style preset cards
        const secStyle = el("section", "ga-section");
        secStyle.innerHTML = `<div class="ga-sec-head"><span>01 <b>选择内置画风</b></span><span class="ga-hint">选「通用纯净底座」最适合自训 LoRA</span></div>`;
        const grid = el("div", "ga-style-grid");
        this.styleCards = [];
        for (const preset of STYLE_PRESETS) {
            const card = el("button", "ga-style-card");
            card.type = "button";
            card.dataset.id = preset.id;
            card.innerHTML = `<strong>${preset.title}</strong><span>${preset.desc}</span>`;
            card.addEventListener("click", () => this.set("style_profile", preset.id));
            grid.append(card);
            this.styleCards.push(card);
        }
        secStyle.append(grid);

        // 02 Primary Krea 2 LoRA slot (outside for instant access)
        const secLora = el("section", "ga-section");
        const head = el("div", "ga-sec-head");
        head.innerHTML = `<span>02 <b>Krea 2 LoRA 挂载（槽位 1）</b></span>`;
        const swWrap = el("label", "ga-switch");
        this.swEnable = el("input");
        this.swEnable.type = "checkbox";
        this.swEnable.addEventListener("change", () => this.set("enable_lora", this.swEnable.checked));
        swWrap.append(this.swEnable, el("span", "", "启用 LoRA"));
        head.append(swWrap);

        const box = el("div", "ga-box");
        this.lora1Sel = el("select", "ga-select");
        this._fillLoraSelect(this.lora1Sel, "lora_1");
        this.lora1Sel.addEventListener("change", () => this.set("lora_1", this.lora1Sel.value));

        const s1Row = el("div", "ga-range-row");
        s1Row.append(el("span", "ga-label", "影响强度"));
        this.lora1Range = el("input");
        this.lora1Range.type = "range";
        this.lora1Range.min = "0";
        this.lora1Range.max = "1.5";
        this.lora1Range.step = "0.05";
        this.lora1Val = el("span", "ga-range-val", "0.80");
        this.lora1Range.addEventListener("input", () => {
            const v = Number(this.lora1Range.value);
            this.lora1Val.textContent = v.toFixed(2);
            this.set("lora_1_strength", v, true);
            this._refreshStatus();
        });
        s1Row.append(this.lora1Range, this.lora1Val);
        box.append(this.lora1Sel, s1Row);
        secLora.append(head, box);

        // Advanced drawer: LLM prompt expansion toggle, custom style override, negative, trigger 1, LoRA slot 2
        const advWrap = el("div", "ga-section");

        const llmBox = el("div", "ga-box");
        const llmRow = el("div", "ga-row");
        llmRow.style.justifyContent = "space-between";
        const llmSw = el("label", "ga-switch");
        this.swLlm = el("input");
        this.swLlm.type = "checkbox";
        this.swLlm.addEventListener("change", () => this.set("enable_llm_expand", this.swLlm.checked));
        llmSw.append(this.swLlm, el("span", "", "启用本地 Qwen3-VL 智能提示词扩写"));
        llmRow.append(llmSw, el("span", "ga-hint", "支持 LoRA Skill"));

        const vlmRow = el("div", "ga-row");
        vlmRow.style.justifyContent = "space-between";
        vlmRow.style.marginTop = "8px";
        const vlmSw = el("label", "ga-switch");
        this.swVlmQc = el("input");
        this.swVlmQc.type = "checkbox";
        this.swVlmQc.addEventListener("change", () => this.set("enable_vlm_qc", this.swVlmQc.checked));
        vlmSw.append(this.swVlmQc, el("span", "", "启用本地 Qwen3-VL 视觉审片（含 LoRA 画风 Skill）"));
        const thrWrap = el("div", "ga-row");
        thrWrap.style.gap = "6px";
        thrWrap.append(el("span", "ga-hint", "过关分"));
        this.vlmThrInp = el("input", "ga-input");
        this.vlmThrInp.type = "number";
        this.vlmThrInp.min = "50";
        this.vlmThrInp.max = "100";
        this.vlmThrInp.style.width = "58px";
        this.vlmThrInp.style.padding = "3px 6px";
        this.vlmThrInp.addEventListener("change", () => {
            const v = Math.max(50, Math.min(100, Math.round(Number(this.vlmThrInp.value) || 85)));
            this.set("vlm_threshold", v);
        });
        thrWrap.append(this.vlmThrInp);
        vlmRow.append(vlmSw, thrWrap);

        llmBox.append(llmRow, vlmRow);

        const fCustomStyle = el("label", "ga-field");
        fCustomStyle.innerHTML = `<span class="ga-label">自定义自由画风描述 <span class="ga-hint">填写后覆盖上方预设</span></span>`;
        this.customStyleInp = el("textarea", "ga-textarea");
        this.customStyleInp.style.minHeight = "56px";
        this.customStyleInp.placeholder = "例如：暗黑哥特厚涂，冷银色金属高光，戏剧性侧逆光…";
        this.customStyleInp.addEventListener("input", () => {
            this.set("custom_style_prompt", this.customStyleInp.value, true);
            this._refreshStatus();
        });
        fCustomStyle.append(this.customStyleInp);

        const fNeg = el("label", "ga-field");
        fNeg.innerHTML = `<span class="ga-label">附加负向排除词（可选）</span>`;
        this.customNegInp = el("input", "ga-input");
        this.customNegInp.placeholder = "例如：照片写实, 噪点, 现代元素";
        this.customNegInp.addEventListener("input", () => this.set("custom_negative", this.customNegInp.value, true));
        fNeg.append(this.customNegInp);

        const fTrig1 = el("label", "ga-field");
        fTrig1.innerHTML = `<span class="ga-label">槽位 1 触发词（逗号分隔，自动拼进提示词）</span>`;
        this.trig1Inp = el("input", "ga-input");
        this.trig1Inp.placeholder = "例如：darkbrush, my_style_v1";
        this.trig1Inp.addEventListener("input", () => this.set("lora_1_trigger", this.trig1Inp.value, true));
        fTrig1.append(this.trig1Inp);

        // Slot 2
        const slot2Box = el("div", "ga-box");
        slot2Box.innerHTML = `<div class="ga-label"><span>叠加槽位 2（如材质 / 光影辅助 LoRA）</span></div>`;
        this.lora2Sel = el("select", "ga-select");
        this._fillLoraSelect(this.lora2Sel, "lora_2");
        this.lora2Sel.addEventListener("change", () => this.set("lora_2", this.lora2Sel.value));

        const s2Row = el("div", "ga-range-row");
        s2Row.append(el("span", "ga-label", "槽位 2 强度"));
        this.lora2Range = el("input");
        this.lora2Range.type = "range";
        this.lora2Range.min = "0";
        this.lora2Range.max = "1.5";
        this.lora2Range.step = "0.05";
        this.lora2Val = el("span", "ga-range-val", "0.60");
        this.lora2Range.addEventListener("input", () => {
            const v = Number(this.lora2Range.value);
            this.lora2Val.textContent = v.toFixed(2);
            this.set("lora_2_strength", v, true);
            this._refreshStatus();
        });
        s2Row.append(this.lora2Range, this.lora2Val);

        this.trig2Inp = el("input", "ga-input");
        this.trig2Inp.placeholder = "槽位 2 触发词（可选）";
        this.trig2Inp.addEventListener("input", () => this.set("lora_2_trigger", this.trig2Inp.value, true));
        slot2Box.append(this.lora2Sel, s2Row, this.trig2Inp);

        const note = el("p", "ga-adv-note", "提示：将你训练好的 Krea 2 LoRA (.safetensors) 放进 ComfyUI/models/loras/ 后刷新页面即可选中；智能扩写复用本地 Qwen3-VL 将中文描述按所选画风扩写为高质量英文提示词。");
        advWrap.append(llmBox, fCustomStyle, fNeg, fTrig1, slot2Box, note);

        this.adv = this.buildAdvancedSection(advWrap, "高级选项（自由画风 / 触发词 / 槽位 2）");
        const bar = el("div", "ga-row");
        bar.style.justifyContent = "flex-end";
        bar.append(this.adv.toggle);

        this.body.append(secStyle, secLora, bar, this.adv.drawer);
        this.footRight.textContent = "自动扫描 models/loras/";
    }

    _refreshStatus() {
        const enabled = Boolean(this.get("enable_lora"));
        const l1 = String(this.get("lora_1") || "none");
        const l2 = String(this.get("lora_2") || "none");
        const activeCount = enabled ? (l1 !== "none" ? 1 : 0) + (l2 !== "none" ? 1 : 0) : 0;
        if (activeCount > 0) {
            this.setStatus(`已挂载 ${activeCount} 个 LoRA`, "active");
        } else {
            this.setStatus("原底座直通", "idle");
        }
        const hasAdv =
            Boolean(String(this.get("custom_style_prompt") || "").trim()) ||
            Boolean(String(this.get("custom_negative") || "").trim()) ||
            Boolean(String(this.get("lora_1_trigger") || "").trim()) ||
            l2 !== "none";
        this.adv.setBadge(hasAdv);
        const presetObj = STYLE_PRESETS.find((p) => p.id === this.get("style_profile"));
        const styleName = String(this.get("custom_style_prompt") || "").trim()
            ? "自定义自由画风"
            : presetObj?.title || String(this.get("style_profile") || "");
        const llmOn = this.get("enable_llm_expand") !== false;
        const vlmOn = Boolean(this.get("enable_vlm_qc"));
        this.footLeft.textContent = `当前风格：${styleName}`;
        this.footRight.textContent = `${llmOn ? "Qwen 扩写: 开" : "模板直出"} · ${vlmOn ? "双门禁: 开" : "像素门禁"}`;
    }

    sync() {
        const cur = String(this.get("style_profile") || "generic_universal@v1");
        for (const c of this.styleCards) c.classList.toggle("is-selected", c.dataset.id === cur);

        const enabled = Boolean(this.get("enable_lora"));
        this.swEnable.checked = enabled;
        if (this.swLlm) this.swLlm.checked = this.get("enable_llm_expand") !== false;
        if (this.swVlmQc) this.swVlmQc.checked = Boolean(this.get("enable_vlm_qc"));
        if (this.vlmThrInp) {
            this.vlmThrInp.value = String(this.get("vlm_threshold") ?? 85);
            this.vlmThrInp.disabled = !Boolean(this.get("enable_vlm_qc"));
        }
        this.lora1Sel.disabled = !enabled;
        this.lora1Range.disabled = !enabled;

        this.lora1Sel.value = String(this.get("lora_1") || "none");
        const v1 = Number(this.get("lora_1_strength") ?? 0.8);
        this.lora1Range.value = String(v1);
        this.lora1Val.textContent = v1.toFixed(2);

        this.customStyleInp.value = String(this.get("custom_style_prompt") || "");
        this.customNegInp.value = String(this.get("custom_negative") || "");
        this.trig1Inp.value = String(this.get("lora_1_trigger") || "");

        this.lora2Sel.value = String(this.get("lora_2") || "none");
        this.lora2Sel.disabled = !enabled;
        const v2 = Number(this.get("lora_2_strength") ?? 0.6);
        this.lora2Range.value = String(v2);
        this.lora2Range.disabled = !enabled;
        this.lora2Val.textContent = v2.toFixed(2);
        this.trig2Inp.value = String(this.get("lora_2_trigger") || "");

        this._refreshStatus();
    }
}

/* ============================================================================
 * 5. GameAssetOutputViewer — 成品预览与导出面板
 * ============================================================================ */
class OutputStudioPanel extends StudioPanelBase {
    constructor(node) {
        super(node, {
            name: "ga_output_studio",
            title: "成品预览与导出",
            eyebrow: "OUTPUT GALLERY & FOLDER",
            subtitle: "实时预览透明成品、复制归档路径并一键打开本地文件夹",
            icon: ICONS.output,
            minSize: [520, 740],
            widgetNames: ["output_dir", "summary"],
        });
        this.lastDir = "";
        this.lastSummary = "";
        this.items = []; // [{url, label, filename}]
        this._onExecStart = () => {
            this.items = [];
            this.setStatus("等待成品…", "active");
            this.sync();
        };
        api.addEventListener("execution_start", this._onExecStart);
        this.build();
        this.sync();
    }

    build() {
        // 01 Gallery
        const secGal = el("section", "ga-section");
        secGal.innerHTML = `<div class="ga-sec-head"><span>01 <b>成品预览</b></span><span class="ga-hint">点击卡片可放大查看与下载</span></div>`;
        this.gallery = el("div", "ga-gallery");
        secGal.append(this.gallery);

        // 02 Folder & Copy bar
        const secDir = el("section", "ga-section");
        secDir.innerHTML = `<div class="ga-sec-head"><span>02 <b>成品输出目录</b></span><span class="ga-hint">自动归档至 ComfyUI/output/GameAsset-Flow</span></div>`;
        const dirBar = el("div", "ga-dir-bar");
        this.dirText = el("span", "ga-dir-path", "GameAsset-Flow（运行后定位到本次批次）");
        dirBar.append(this.dirText);

        const btnRow = el("div", "ga-actions");
        this.btnOpen = el("button", "ga-btn-primary");
        this.btnOpen.type = "button";
        this.btnOpen.innerHTML = `${ICONS.folder}<span>打开成品输出目录</span>`;
        this.btnOpen.addEventListener("click", async () => {
            try {
                const opened = await openOutputFolder(this.lastDir || this.get("output_dir") || "");
                this.setStatus("已打开文件夹", "idle");
                this.footLeft.textContent = `已打开：${opened}`;
            } catch (err) {
                this.setStatus("打开失败", "warn");
                this.footLeft.textContent = err.message;
            }
        });

        this.btnCopy = el("button", "ga-btn-secondary", "📋 复制路径");
        this.btnCopy.type = "button";
        this.btnCopy.addEventListener("click", async () => {
            const target = this.lastDir || "GameAsset-Flow";
            try {
                await navigator.clipboard.writeText(target);
                this.btnCopy.textContent = "✓ 已复制";
                setTimeout(() => { this.btnCopy.textContent = "📋 复制路径"; }, 1800);
            } catch {
                this.footLeft.textContent = target;
            }
        });
        btnRow.append(this.btnOpen, this.btnCopy);
        secDir.append(dirBar, btnRow);

        // Collapsible Report & Prompt Drawer
        const advWrap = el("div", "ga-section");
        this.promptBox = el("div", "ga-box");
        this.promptBox.hidden = true;
        const pHead = el("div", "ga-row");
        pHead.style.justifyContent = "space-between";
        this.promptMeta = el("span", "ga-label", "本次送入模型的提示词");
        this.btnCopyPrompt = el("button", "ga-chip-btn", "复制提示词");
        this.btnCopyPrompt.type = "button";
        this.btnCopyPrompt.addEventListener("click", async () => {
            if (!this.lastPrompt) return;
            try {
                await navigator.clipboard.writeText(this.lastPrompt);
                this.btnCopyPrompt.textContent = "✓ 已复制";
                setTimeout(() => { this.btnCopyPrompt.textContent = "复制提示词"; }, 1600);
            } catch { /* ignore */ }
        });
        pHead.append(this.promptMeta, this.btnCopyPrompt);
        this.promptPre = el("pre", "ga-report-pre", "");
        this.promptBox.append(pHead, this.promptPre);

        this.reportPre = el("pre", "ga-report-pre", "运行完成后将在此显示实际提示词、质检指标与归档记录。");
        advWrap.append(this.promptBox, this.reportPre);
        this.adv = this.buildAdvancedSection(advWrap, "查看提示词与归档详情");

        const advRow = el("div", "ga-row");
        advRow.style.justifyContent = "flex-end";
        advRow.append(this.adv.toggle);

        // Lightbox Detail Overlay
        this.detail = el("section", "ga-detail");
        this.detail.hidden = true;
        this.detail.innerHTML = `
            <div class="ga-row" style="justify-content:space-between">
                <button type="button" class="ga-btn-secondary ga-detail-back">← 返回成品列表</button>
                <a class="ga-btn-secondary ga-detail-dl" download>下载图片 ↗</a>
            </div>
            <div class="ga-detail-art"><img alt="成品大图预览"></div>
            <div class="ga-hint ga-detail-title"></div>
        `;
        this.detail.querySelector(".ga-detail-back").addEventListener("click", () => {
            this.detail.hidden = true;
        });

        this.body.append(secGal, secDir, advRow, this.adv.drawer);
        this.root.append(this.detail);
        this.footRight.textContent = "安全路径限制在输出目录内";
    }

    renderGallery() {
        this.gallery.innerHTML = "";
        if (!this.items.length) {
            for (const [idx, title] of [["01", "主成品图"], ["02", "缩略图 / 副预览"]]) {
                const card = el("div", "ga-art-card");
                card.innerHTML = `
                    <div class="ga-art-stage">
                        <span class="ga-art-tag">${idx}</span>
                        <div class="ga-art-empty">${ICONS.output}<span>等待运行生成</span></div>
                    </div>
                    <div class="ga-art-foot"><span>${title}</span><em>待生成</em></div>
                `;
                this.gallery.append(card);
            }
            return;
        }
        this.items.forEach((item, i) => {
            const card = el("button", "ga-art-card");
            card.type = "button";
            card.innerHTML = `
                <div class="ga-art-stage">
                    <span class="ga-art-tag">${String(i + 1).padStart(2, "0")}</span>
                    <img src="${item.url}" alt="${item.label}" loading="lazy">
                </div>
                <div class="ga-art-foot"><span>${item.label}</span><em>↗</em></div>
            `;
            card.addEventListener("click", () => {
                this.detail.querySelector("img").src = item.url;
                const dl = this.detail.querySelector(".ga-detail-dl");
                dl.href = item.url;
                dl.download = item.filename || "gameasset.png";
                this.detail.querySelector(".ga-detail-title").textContent = item.label;
                this.detail.hidden = false;
            });
            this.gallery.append(card);
        });
    }

    onExecutedMessage(message) {
        const dir = extractDirFromPayload(message?.output_dir) || extractDirFromPayload(message?.asset);
        if (dir) this.lastDir = dir;
        if (message?.summary?.[0]) this.lastSummary = String(message.summary[0]);
        const imgs = Array.isArray(message?.images) ? message.images : [];
        if (imgs.length) {
            const seen = new Set(this.items.map((x) => x.filename));
            imgs.forEach((file, idx) => {
                if (seen.has(file.filename)) return;
                seen.add(file.filename);
                this.items.push({
                    url: imageUrl(file),
                    filename: file.filename,
                    label: idx === 0 ? `主成品 #${this.items.length + 1}` : `缩略 / 副图 #${this.items.length + 1}`,
                });
            });
        }
        this.setStatus(`已归档 (${this.items.length})`, "idle");
        this.adv.setBadge(Boolean(this.lastSummary));
        this.sync();
    }

    destroy() {
        super.destroy();
        api.removeEventListener("execution_start", this._onExecStart);
    }

    sync() {
        this.renderGallery();
        const dir = this.lastDir || String(this.get("output_dir") || "").trim();
        this.dirText.textContent = dir || "GameAsset-Flow（运行后自动定位到本次批次）";
        if (this.lastSummary) {
            this.lastPrompt = "";
            try {
                const parsed = JSON.parse(this.lastSummary);
                const fp = parsed?.provenance?.final_prompt || parsed?.final_prompt || "";
                const blocked = parsed?.passed === false;
                const needsReview = parsed?.status === "needs_review";
                const vlmInfo = parsed?.vlm_qc;
                const attemptNo = Number(parsed?.attempts || 1);
                if (blocked) {
                    const reason = explainRigIssues(parsed?.issues);
                    this.setStatus("姿态未通过（未归档）", "warn");
                    this.dirText.textContent = `未归档：${reason || "请调整服装描述（避免长裙遮腿）或更换高级选项中的随机种子"}`;
                } else if (needsReview) {
                    const pixIssues = (parsed?.rule_gate?.issues || []).join(",");
                    const styleScore = vlmInfo?.dimensions?.style_consistency;
                    const minStyle = vlmInfo?.min_style_score;
                    const styleDrift = (vlmInfo?.hard_failures || []).some((x) => String(x).startsWith("style_drift"))
                        || (typeof styleScore === "number" && typeof minStyle === "number" && styleScore < minStyle);
                    const vlmScore = vlmInfo?.enabled
                        ? `总分 ${vlmInfo.score ?? "?"}${typeof styleScore === "number" ? ` · 画风 ${styleScore}` : ""}`
                        : "";
                    this.setStatus(styleDrift ? `画风偏移待返修（第 ${attemptNo} 轮）` : `待返修（第 ${attemptNo} 轮）`, "warn");
                    this.footLeft.textContent = styleDrift
                        ? `⚠️ 画风 Skill 拦截：${vlmScore}${minStyle ? ` (<${minStyle})` : ""}`
                        : `⚠️ 质检未全过：${[pixIssues, vlmScore].filter(Boolean).join(" · ") || "待复核"}`;
                }
                if (fp) {
                    this.lastPrompt = fp;
                    const loras = parsed?.provenance?.loras || [];
                    const loraTag = loras.length ? ` · LoRA: ${loras.map((x) => `${x.name}(${x.weight})`).join("+")}` : "";
                    const styleScore = vlmInfo?.dimensions?.style_consistency;
                    const vlmTag = vlmInfo?.enabled
                        ? ` · Qwen ${vlmInfo.score ?? "?"}分${typeof styleScore === "number" ? `/画风${styleScore}` : ""}`
                        : "";
                    const titleTag = parsed.name || parsed.asset_id || parsed.style_profile || "成品";
                    this.promptMeta.textContent = blocked
                        ? `⚠️ 被门禁拦截 · 原因：${explainRigIssues(parsed?.issues)}`
                        : `生效提示词（${titleTag}${loraTag}${vlmTag}）`;
                    this.promptPre.textContent = fp;
                    this.promptBox.hidden = false;
                } else {
                    this.promptBox.hidden = true;
                }
                this.reportPre.textContent = this.lastSummary;
                if (blocked) {
                    this.footLeft.textContent = `未通过拆件：${explainRigIssues(parsed?.issues) || "请换种子重抽"}`;
                } else if (!needsReview) {
                    if (vlmInfo?.enabled) {
                        const styleScore = vlmInfo?.dimensions?.style_consistency;
                        const styleTag = typeof styleScore === "number" ? ` · 画风 ${styleScore}分` : "";
                        const refTag = vlmInfo?.reference_used ? " · 标杆对标" : "";
                        this.footLeft.textContent = `✓ 双门禁通过 · Qwen ${vlmInfo.score ?? "?"}分${styleTag}${refTag}（第 ${attemptNo} 轮）`;
                    } else {
                        this.footLeft.textContent = this.lastPrompt
                            ? `已生成 · 点下方「查看提示词与归档详情」核对`
                            : this.lastSummary.split("\n")[0].slice(0, 42);
                    }
                }
            } catch {
                this.promptBox.hidden = true;
                this.reportPre.textContent = this.lastSummary;
                this.footLeft.textContent = this.lastSummary.split("\n")[0].slice(0, 42);
            }
        }
    }
}

function attachLegacyOpenButton(node) {
    if (node._gaLegacyBtnAttached) return;
    // Skip attaching extra button widgets on nodes inside a Subgraph (Pro workflows use GameAssetOutputViewer).
    if (node.graph && app.graph && node.graph !== app.graph) return;
    node._gaLegacyBtnAttached = true;
    const btn = node.addWidget("button", "📂 打开成品输出目录", null, async () => {
        try {
            await openOutputFolder(node._gaLastOutputDir || "");
        } catch (err) {
            alert(err.message);
        }
    });
    btn.serialize = false;
    const origExec = node.onExecuted;
    node.onExecuted = function (message) {
        const dir = extractDirFromPayload(message?.output_dir) || extractDirFromPayload(message?.asset);
        if (dir) node._gaLastOutputDir = dir;
        return origExec?.apply(this, arguments);
    };
}

const STUDIO_PANELS = {
    GameAssetCsvBatchLoader: PropsStudioPanel,
    GameCharacterCsvLoader: CharacterStudioPanel,
    GameSceneCsvLoader: SceneStudioPanel,
    GameStyleConfig: StyleLoraStudioPanel,
    GameAssetOutputViewer: OutputStudioPanel,
};

app.registerExtension({
    name: "GameAssetFlow.StudioUI",
    async setup() {
        if (!document.querySelector('link[data-ga-studio-css="1"]')) {
            const link = document.createElement("link");
            link.rel = "stylesheet";
            link.dataset.gaStudioCss = "1";
            link.href = new URL("./game_asset_ui.css", import.meta.url).href;
            document.head.appendChild(link);
        }
    },
    nodeCreated(node) {
        const PanelClass = STUDIO_PANELS[node.comfyClass];
        if (PanelClass) {
            const panel = new PanelClass(node);
            node._gaStudioPanel = panel;

            const origConfigure = node.onConfigure;
            node.onConfigure = function (...args) {
                const res = origConfigure?.apply(this, args);
                panel.restore();
                return res;
            };

            const origExecuted = node.onExecuted;
            node.onExecuted = function (message) {
                const res = origExecuted?.apply(this, arguments);
                if (typeof panel.onExecutedMessage === "function") {
                    panel.onExecutedMessage(message);
                }
                return res;
            };

            const origDrawBg = node.onDrawBackground;
            node.onDrawBackground = function (...args) {
                const res = origDrawBg?.apply(this, args);
                for (const w of this.widgets || []) {
                    if (w.name === "$$canvas-image-preview") hideWidget(w);
                }
                return res;
            };

            const origRemoved = node.onRemoved;
            node.onRemoved = function (...args) {
                panel.destroy();
                return origRemoved?.apply(this, args);
            };
            return;
        }
        if (LEGACY_OUTPUT_NODES.has(node.comfyClass)) {
            attachLegacyOpenButton(node);
        }
    },
});
