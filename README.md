# GameAsset-Flow v0.4 · ComfyUI 游戏美术资产自动化生产套件

**从一张策划表或原画，到引擎可用的 2D 图标、0-Cut 骨骼动画与 3D 多档 LOD 模型。**  
一套 **100% 本地离线运行的 ComfyUI V3 自定义节点套件与编排框架**，内置三大全中文可视化 Studio 单节点（**2D 道具批产** / **2D 角色 0-Cut 柔性绑定** / **一站式 2D→3D 多档 LOD**），以及离线可交互 2D 试玩关卡。

**From CSV briefs or 2D concepts to production-ready 2D icons, 0-Cut rigged characters, and multi-LOD 3D PBR assets — 100% local & offline.**

[开箱画布 · Canvases](workflows/canvas/README.md)　·　[3D 独立管线 · 3D Standalone](workflows/prop3d_standalone/README_3D_PROP_WORKFLOW.md)　·　[离线试玩 · Playtest](examples/playtest/fog_quay_playtest.html)　·　[第三方许可 · Third-Party Notices](THIRD_PARTY_LICENSES.md)

**ComfyUI V3 原生架构　·　16 个 V3 自定义节点　·　3 大一体化 Studio 面板　·　457 项纯 CPU 自动化测试　·　100% 离线零云端 API**

---

## 一、三大核心 Studio 节点（v0.4 推荐主入口）

将原本数十个连线节点收敛为 **3 个开箱即用的可视化工作台节点**，均支持实时 WebSocket 阶段进度条与内置资产预览：

| 核心节点 | ComfyUI 节点 ID | 核心链路与交付能力 | 开箱画布 |
|---|---|---|---|
| **① 道具批量工坊 Pro** | `GameAssetPropStudio` | CSV 导表/单件输入 → 本地 `Qwen3-VL` 扩写 → `Krea 2` + 双槽 LoRA 生图 → `BiRefNet` 自动抠图归一化 → 像素门禁 + 双图风格锚点审片自动重跑 → 输出 `512/128/64 px` 透明图标与 `manifest.json` | [pro_01_props_studio.json](workflows/canvas/pro_01_props_studio.json) |
| **② 角色 2D 柔性绑定 Pro** | `GameAssetCharacterStudio` | 角色立绘生成（3D 素体骨架引导）→ `Qwen3-VL` 语义定位 + `SAM 2.1` 六部件拆解 → 连续单网格狄利克雷谐波权重 0-Cut 2D DQS 蒙皮 → 面板内实时预览待机/走路/权重热力图 → 直出 **Spine 4.2 / 龙骨 5.5 / 分层 PSD** | [pro_02_character_studio.json](workflows/canvas/pro_02_character_studio.json) |
| **③ 3D 道具工坊 Pro** | `GameAssetProp3DStudio` | 直连上游 2D 节点或拖入透明 PNG → `Hunyuan3D-2.1` 几何与 6 视角 PBR 烘焙 → 无头 `Blender 4.2+` 方案 C（焊点闭合 + `LOD0` 保 UV 传法线 + `LOD1–3` 重展 UV 与 Cycles 高烘低切线法线 + 拓扑门禁）→ **节点内嵌离线 Three.js 360° 视口**热切 LOD0–LOD3 与导出 `.glb` | [pro_03_prop3d_studio.json](workflows/canvas/pro_03_prop3d_studio.json)<br>[pro_04_prop_2d_to_3d_onestop.json](workflows/canvas/pro_04_prop_2d_to_3d_onestop.json)（2D→3D 一站式串联） |

---

## 二、环境要求与安装

### 环境要求
- **ComfyUI**：`>= 0.46.0`（纯 V3 节点，需支持 `comfy_api.latest`、`Krea 2`、`TextGenerateV2` 与内置 `bg_removal_model`）
- **Python**：`>= 3.11`
- **硬件建议**：NVIDIA GPU（2D 节点建议 ≥ 16 GB 显存；3D 节点建议 ≥ 24 GB 显存；全链路在 RTX 5090 实测通过）
- **3D 节点额外外部工具（仅使用 `GameAssetProp3DStudio` 时需要）**：本机独立安装的 `Hunyuan3D-2.1` Python 环境及权重 + `Blender 4.2+`

### 安装方式（二选一）

#### 方式 A：直接克隆到 `ComfyUI/custom_nodes/`（推荐，即装即用）
```bash
cd <ComfyUI根目录>/custom_nodes
git clone https://github.com/dxd99234-commits/GameAsset-Flow.git
<ComfyUI_Python> -m pip install -r GameAsset-Flow/custom_nodes/comfyui_game_asset_nodes/requirements.txt
```

#### 方式 B：独立目录 + `extra_model_paths.yaml` 挂载（适合与 ComfyUI 分离管理）
1. 将仓库放在与 `ComfyUI/` 同级目录并安装依赖：
   ```bash
   <ComfyUI_Python> -m pip install -r GameAsset-Flow/custom_nodes/comfyui_game_asset_nodes/requirements.txt
   ```
2. 在 `<ComfyUI根目录>/extra_model_paths.yaml` 中追加：
   ```yaml
   gameasset_flow:
     base_path: ../GameAsset-Flow
     custom_nodes: custom_nodes/
   ```

> 若启用角色节点的 **SAM 2.1** 语义分割，请确保 ComfyUI 环境的 `transformers` 版本支持 `Sam2Model`（无需额外安装 `sam2` 包）。重启 ComfyUI 后，在搜索框输入 **`GameAsset-Flow`** 即可找到全部 16 个节点。

---

## 三、模型准备与放置路径

本仓库**不包含任何模型权重**。所有 2D 模型放在 `<ComfyUI根目录>/models/` 对应目录下（底座文件名也支持通过环境变量 `GAMEASSET_DEFAULT_UNET` / `GAMEASSET_DEFAULT_CLIP` / `GAMEASSET_DEFAULT_VAE` / `GAMEASSET_DEFAULT_BIREFNET` 覆盖）：

| 适用节点 | 相对路径（`<COMFYUI>/models/`） | 默认文件名 | 必选/可选 | 许可来源 |
|---|---|---|---|---|
| 道具 / 角色 | `diffusion_models/` | `krea2_turbo_fp8_scaled.safetensors` | 必选 | [Krea 2 Community License](https://huggingface.co/krea/Krea-2-Turbo) |
| 道具 / 角色 | `text_encoders/` | `qwen3vl_4b_fp8_scaled.safetensors` | 必选 | [Qwen3-VL Apache-2.0](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct) |
| 道具 / 角色 | `vae/` | `qwen_image_vae.safetensors` | 必选 | [Apache-2.0](https://huggingface.co/Qwen/Qwen-Image) |
| 道具 / 角色 | `background_removal/` | `BiRefNet-general.safetensors` | 必选 | [MIT](https://huggingface.co/ZhengPeng7/BiRefNet) |
| 道具 / 角色 | `loras/` | 任意自训 `Krea 2` LoRA `.safetensors` | 可选 | 下拉自动识别 |
| 角色 | `detection/` | `rtmpose-m_body7_256x192.onnx` | 必选 | [MMPose Apache-2.0](https://github.com/open-mmlab/mmpose/blob/main/LICENSE) |
| 角色 | `sam2/sam2.1-hiera-base-plus/` | `model.safetensors` + `config.json` | 推荐（缺失自动降级） | [SAM 2 Apache-2.0](https://huggingface.co/facebook/sam2.1-hiera-base-plus) |

### 3D 节点外部环境配置（环境变量）
将 `3D_Tools` 放在 `ComfyUI/` 同级目录会自动发现，也可显式配置环境变量：

| 环境变量 | 作用 |
|---|---|
| `GAMEASSET_3D_ROOT` | 3D 工具根目录（含 `hunyuan3d/`、`blender/`、`models/`） |
| `GAMEASSET_HY3D_PYTHON` | `Hunyuan3D-2.1` 独立 Python 解释器路径 |
| `GAMEASSET_HY3D_REPO` | `Hunyuan3D-2.1` 源码目录 |
| `GAMEASSET_BLENDER_EXE` | `Blender 4.2+` 可执行文件路径 |
| `GAMEASSET_HY3D_MODEL_DIR` | `Hunyuan3D-2.1` 本地权重目录 |
| `GAMEASSET_DINO_DIR` | `dinov2-giant` 本地权重目录（可选） |

---

## 四、节点使用要点与串联指南

1. **道具批量工坊 Pro (`GameAssetPropStudio`)**
   - 拖入 `workflows/canvas/pro_01_props_studio.json`，在面板左侧点选/拖入 `.csv`（示例：[examples/medieval_knight_props.csv](examples/medieval_knight_props.csv)）或切换单件手填。
   - 勾选 `enable_lora` 选择自训 LoRA；若 `custom_nodes/comfyui_game_asset_nodes/lora_skills/` 中存在同名 Skill JSON，自动激活专属提示词模板与双图画风锚点审片。
   - 勾选 `skip_completed` 可实现二次提交自动跳过已合格项（断点续跑）。
2. **角色 2D 柔性绑定 Pro (`GameAssetCharacterStudio`)**
   - 拖入 `workflows/canvas/pro_02_character_studio.json`，支持 CSV 批量（示例：[examples/demo_normal_characters.csv](examples/demo_normal_characters.csv)）或单人描述。
   - 建议保持 `rig_view = three_quarter_right`、`enable_pose_guide = True`，生成后可在节点内直接切换 **待机 / 走路 / 骨骼 / 谐波权重热力图**，并一键打开目录获取 Spine 4.2 / 龙骨 5.5 / PSD 工程包。
3. **3D 道具工坊 Pro (`GameAssetProp3DStudio`)**
   - **独立使用**：拖入 `workflows/canvas/pro_03_prop3d_studio.json`，直接拖入任意透明 PNG 道具图即可生成四档零破面 `.glb`（默认 `16000,6000,2500,1000`）。
   - **2D→3D 一站式串联**：拖入 `workflows/canvas/pro_04_prop_2d_to_3d_onestop.json`，已自动将 `GameAssetPropStudio.images` 连至 `GameAssetProp3DStudio.source_image`，一条画布直出 2D 图标与 3D 多档资产。
   - 生成完成后，直接在节点内置的离线 Three.js 360° 视口内拖拽旋转、热切 `LOD0–LOD3`、开启线框或点击下载 GLB。

---

## 五、全部 16 个 ComfyUI V3 节点一览

除上述 3 个一体化 Studio 节点外，套件还保留 13 个原子级 V3 节点供自由拼装（定义见 [nodes.py](custom_nodes/comfyui_game_asset_nodes/nodes.py)）：

| 分组 | 节点 ID | 用途 |
|---|---|---|
| **一体化 Studio（3）** | `GameAssetPropStudio`、`GameAssetCharacterStudio`、`GameAssetProp3DStudio` | 道具批产、角色 0-Cut 绑定、一站式 2D→3D 多档 LOD |
| **风格与 LoRA（2）** | `GameStyleConfig`、`GameLoraStackApply` | 4 套 JSON 画风预设、双槽 Krea 2 LoRA 无冲突路由与溯源 |
| **道具流水线（5）** | `GameAssetCsvBatchLoader`、`GamePromptStyleGuard`、`GameAssetSpecNormalizer`、`GameAssetQualityGate`、`GameAssetManifestExporter` | CSV 导表、Qwen 扩写清洗、居中缩放、像素门禁、版本归档 |
| **角色与场景（5）** | `GameCharacterCsvLoader`、`GameCharacterRigBuilder`、`GameCharacterViewAligner`、`GameSceneCsvLoader`、`GameSceneLayerPacker` | 角色拆件/三视图对齐、4 层视差横版场景打包与离线试走 |
| **预览工具（1）** | `GameAssetOutputViewer` | 成品画廊预览 + 带沙箱校验的一键打开本地输出目录 |

---

## 六、纯 CPU 本地测试与无头编排

无需 GPU 或模型权重即可运行全部 457 项纯 CPU 单元测试与工作流校验：

```powershell
uv sync --locked --group dev
$py = '.\.venv\Scripts\python.exe'
& $py -B -X utf8 -m pytest -q -p no:cacheprovider
& $py -m orchestrator report --manifest examples/outputs/manifest.json
```

---

## 七、常见问题（FAQ）

- **Q：节点启动报错找不到 `krea2_turbo_fp8_scaled.safetensors` 或 `BiRefNet-general.safetensors`？**  
  A：请按第三节核对模型子目录与文件名；若本地权重文件名不同，可设置环境变量 `GAMEASSET_DEFAULT_UNET` / `GAMEASSET_DEFAULT_CLIP` / `GAMEASSET_DEFAULT_VAE` / `GAMEASSET_DEFAULT_BIREFNET`。
- **Q：3D 节点提示 `3D 道具工坊运行环境缺失`？**  
  A：请配置 `GAMEASSET_3D_ROOT`（或分别指定 `GAMEASSET_HY3D_PYTHON`、`GAMEASSET_BLENDER_EXE`），确认 Blender 4.2+ 可命令行执行。
- **Q：没有下载 SAM 2.1 模型时，角色节点能运行吗？**  
  A：可以，缺失 `models/sam2/` 时会自动回退到骨骼语义分区 + 谐波权重蒙皮，不影响 Spine / 龙骨导出。
- **Q：产出文件保存在哪里？**  
  A：统一归档在 `<ComfyUI根目录>/output/GameAsset-Flow/<run_id>/`，点击节点右下角「打开本地目录」按钮即可直达。

---

## 八、开源协议与第三方模型声明 · License & Third-Party Notice

- **本项目原创代码**：本仓库内的原创 Python / JS / JSON / 文档代码采用 [MIT License](LICENSE) 开源（不涵盖任何第三方模型权重与外部二进制程序）。
- **内置前端依赖**：`custom_nodes/comfyui_game_asset_nodes/web/vendor/` 中打包的 Three.js r170 模块遵循其原始 [MIT License](THIRD_PARTY_LICENSES.md)。
- **第三方模型与工具**：本仓库**不包含、不二次分发**任何模型权重、Blender 程序或 Hunyuan3D 源码。用户需自行从官方渠道下载并遵守对应许可条款，详见 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)：
  - **Tencent Hunyuan3D-2.1**：遵循 [Tencent Hunyuan 3D 2.1 Community License Agreement](https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1/blob/main/LICENSE)（Copyright © 2025 Tencent. All Rights Reserved.）。该协议包含 **月活 100 万（1M MAU）免费商用上限**、**禁止用于训练或改进其他 AI 模型**以及**不适用于欧盟（EU）、英国（UK）和韩国（South Korea）地区**等限制。
  - **非背书与免责声明**：本项目为个人独立开源工具，与腾讯（Tencent）、Krea、Meta、Comfy-Org、Blender Foundation 等任何第三方机构**无隶属、关联、赞助或背书关系**。
