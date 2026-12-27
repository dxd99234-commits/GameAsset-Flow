# 2D 原画 → 3D 多档 LOD 游戏资产独立工作流（100% 本地离线）

本目录提供与 ComfyUI 节点 `GameAssetProp3DStudio` 共用底层核心的 **无头命令行工具与独立 Web 360° 工作台**，支持脱离 ComfyUI 运行，也可被 ComfyUI 节点直接调用。

## 1. 完整架构链路

`2D 透明底道具 PNG`
→ **`Hunyuan3D-2.1`**（DiT+VAE 高精度几何 + 6 视角 PBR 贴图：Albedo / Metallic / Roughness）
→ **`Blender 4.2+` 方案 C 混合多档管线**（`bmesh` 焊点闭合修复 + 拓扑审计门禁 + `LOD0` 保原 2K UV/高模传法线 + `LOD1–3` 重展 UV 与 Cycles 高烘低切线法线贴图，导出 `16k / 6k / 2.5k / 1k` 四档零破面 `.glb`）
→ **`Qwen3.5-9B` 轻量多视角质检（可选）**
→ **离线 Three.js 360° 交互工作台**

---

## 2. 环境变量配置

将外部工具放在 `3D_Tools/`（置于仓库或 ComfyUI 同级目录可自动识别），或通过环境变量显式指定：

| 环境变量 | 说明 |
|---|---|
| `GAMEASSET_3D_ROOT` | 3D 工具根目录（包含 `hunyuan3d/`、`blender/`、`models/`） |
| `GAMEASSET_HY3D_PYTHON` | Hunyuan3D-2.1 独立 Python 解释器路径 |
| `GAMEASSET_HY3D_REPO` | Hunyuan3D-2.1 本地源码目录 |
| `GAMEASSET_BLENDER_EXE` | Blender 4.2+ 可执行文件路径 |
| `GAMEASSET_HY3D_MODEL_DIR` | `Hunyuan3D-2.1` 本地权重目录 |
| `GAMEASSET_DINO_DIR` | `dinov2-giant` 本地权重目录（可选） |
| `GAMEASSET_3D_SHOWCASE_DIR` | 独立工作台默认输出目录（可选） |
| `GAMEASSET_2D_PROPS_DIR` | 独立工作台可选 2D 原画来源目录（可选） |

---

## 3. 使用方式

### 方式 A：ComfyUI 内一站式使用（推荐）
直接将 `workflows/canvas/pro_03_prop3d_studio.json` 或 `workflows/canvas/pro_04_prop_2d_to_3d_onestop.json` 拖入 ComfyUI 画布。

### 方式 B：独立 Web 360° 工作台（零 ComfyUI）
```bat
workflows\prop3d_standalone\启动_3D道具工作台.bat
```
打开 `http://127.0.0.1:8095`，支持 360° 实时 PBR 预览、LOD0–LOD3 热切、线框叠加、五视角转台与一键上传 2D PNG 生成。

### 方式 C：命令行单件 / 批量运行
```bat
workflows\prop3d_standalone\run_prop2d_to_3d_hy3d.bat "输入2D道具PNG路径" [道具名] [输出根目录]
```

```bash
python -u workflows/prop3d_standalone/batch_prop2d_to_3d_hy3d.py --out-root ./outputs/prop3d_showcase
```

---

## 4. 核心文件说明

- `run_hunyuan3d21_single.py`：`Hunyuan3D-2.1` 独立推理脚本（自动修复中文路径临时目录中转与多视角尺寸 bug）
- `blender_prop_finish.py`：`Blender 4.2+` 方案 C 闭合修复、多档 LOD、Cycles 高烘低法线贴图与拓扑门禁脚本
- `prop2d_to_3d_hy3d.py`：单件端到端编排器（严格串行释放显存，支持可选轻量 `Qwen3.5-9B` 审片）
- `batch_prop2d_to_3d_hy3d.py`：批量多件生产与展板合成器
- `prop3d_studio.py` + `web/`：独立 Web 360° 工作台（离线 Three.js）
- `workflow_manifest.json`：管线阶段与配置清单

> **合规提醒**：本目录不含 Hunyuan3D-2.1 权重或源码、不含 Blender 程序。使用 `Hunyuan3D-2.1` 前请阅读项目根目录 [THIRD_PARTY_LICENSES.md](../../THIRD_PARTY_LICENSES.md) 中的腾讯混元 3D 2.1 社区许可协议说明。
