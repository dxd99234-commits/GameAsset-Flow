# ComfyUI 画布指南 · Canvas workflows

**只想试走？** 下载项目并在浏览器中打开[雾港离线试玩页](../../examples/playtest/fog_quay_playtest.html)。无需安装 ComfyUI。  
**Just want to play?** Open the [offline demo](../../examples/playtest/fog_quay_playtest.html) from the extracted folder.

## 一体化 Studio 单节点画布（v0.4 最推荐） · All-in-One Pro Studio Canvases

直接拖入 ComfyUI 即可开箱运行，单节点内置可视化工作台、实时 WebSocket 阶段进度条与成品预览：

| 画布 / Pro Studio Canvas | 核心节点 | 说明 |
|---|---|---|
| [Pro 01 道具批量工坊 Pro](pro_01_props_studio.json) | `GameAssetPropStudio` | CSV 导表/单件输入、Qwen3-VL 扩写、双槽 LoRA、BiRefNet 抠图、双图画风审片与断点续跑 |
| [Pro 02 角色 2D 柔性绑定 Pro](pro_02_character_studio.json) | `GameAssetCharacterStudio` | 角色立绘、Qwen3-VL + SAM 2.1 六部件语义拆解、0-Cut 谐波权重蒙皮、实时待机/走路预览与 Spine 4.2 / 龙骨 5.5 直出 |
| [Pro 03 3D 道具工坊 Pro](pro_03_prop3d_studio.json) | `GameAssetProp3DStudio` | 拖入透明 PNG 或选图一键生成四档零破面 LOD（Hunyuan3D-2.1 + Blender 方案 C 高烘低），节点内嵌离线 Three.js 360° 视口 |
| [Pro 04 2D→3D 一站式串联](pro_04_prop_2d_to_3d_onestop.json) | `GameAssetPropStudio` → `GameAssetProp3DStudio` | 单画布完成 2D 道具批量生成并直接串联下游输出 3D 四档 LOD PBR 模型 |

## 通用封装版画布（Subgraph 透明架构） · Universal Subgraph Canvases

基于 ComfyUI 原生 Subgraph 封装，外部仅保留「① 导表/拖入 CSV/手填输入」「② 风格预设与双槽 Krea 2 LoRA」「③ 成品预览与一键打开输出目录」三列黑金全中文面板，底层 Krea 2 / 本地 Qwen3-VL 智能提示词扩写 / BiRefNet / 拆件 / 质检节点均折叠于引擎中（双击随时可展开）。支持 4 套内置风格（`generic_universal@v1` / `casual_cartoon@v1` / `ink_wuxia@v1` / `fantasy_handpainted@v1`）及任意自由画风词与自训 Krea 2 LoRA（放进 `models/loras/` 后下拉自动识别，选 `none` 或关闭总开关即零开销直通）。

| 画布 / Pro Canvas | 输入 / Input | 产物 / Output |
|---|---|---|
| [Pro 01 通用道具批量 · Props Pro](pro_01_props_universal.json) | 点击「📄 选择本地 CSV 表格」/ 拖入 `.csv` / 单件手填（支持任意品类） | 透明成品图标、128 px 缩略图、含 LoRA 溯源的 `manifest.json`、一键打开目录 |
| [Pro 02 通用角色 2D 骨骼 · Character Pro](pro_02_character_universal.json) | 选表 / 拖入角色 `.csv` / 单人外貌与服装手填 | 12 部件拆件图板、透明立绘、PSD + Spine 4.2、一键打开目录 |
| [Pro 02b 通用 3D 三视图 · Turnaround Pro](pro_02b_turnaround_universal.json) | 任意正面 A-Pose 参考图 + 服装描述 + 风格/LoRA | 等高对齐正侧背三视图、对齐报告、一键打开目录 |
| [Pro 03 通用 2D 横版场景 · Scene Pro](pro_03_scene_2d_universal.json) | 选表 / 拖入场景 `.csv` / 4 层题材手填（折叠 41 个内部节点，6 次生成共享 LoRA） | 4 层视差合成与拆解图、PSD、`level_layout.json`、一键打开目录 |

## 展开版画布（底层透明对照） · Legacy Full-Graph Canvases

拖入 ComfyUI 画布并点击运行。以下文件包含全部展开节点、分组和连线。命令行编排器使用上一级目录的四个 API 模板。  
Drop one JSON file onto the canvas. For the headless runner, use the [separate API templates](../).

| 画布 / Canvas | 输入 / Input | 产物 / Output |
|---|---|---|
| [01 批量道具 · Props](01_props_csv_batch.json) | [道具表](../../examples/props.csv) 或粘贴含表头的 CSV | 透明图标、64 / 128 px 缩略图、清单 · RGBA icons, thumbnails, manifest |
| [02 角色拆件 · Rig](02_character_2d_rig_12parts.json) | [角色表](../../examples/characters.csv)，默认右向弥菈 | 12 部件 PNG、PSD、Spine 4.2、步态预览 · 12 parts and walk loop |
| [03 三视图 · Turnaround](03_character_3d_turnaround.json) | 正面 A-Pose 全身图 · Front full-body PNG | 正侧背建模参考、等高检查 · Reference sheet and alignment report |
| [04 角色语义拆层 · Character layers](04_character_qwen_layered_eval.json) | 右向透明立绘 · Right-facing RGBA PNG | 全部原始图层 · Raw Qwen layers |
| [05 视差关卡 · Playable stage](05_scene_2d_side_parallax.json) | [场景表](../../examples/scenes_2d_side.csv)，可选 02 角色包 | 四层 PNG、PSD、布局 JSON、可选试走 · Stage and optional walk test |
| [06 场景整图拆层 · Scene layers](06_scene_qwen_layered_eval.json) | [场景表](../../examples/scenes_2d_side.csv)，自动绘制整图 | 原画与原始图层 · Concept and raw Qwen layers |

## 安装一次 · Install once

1. 保留完整项目目录，确保插件能导入 `core/`，读到 `examples/` 和配置示例。将 `GameAsset-Flow/` 与 `ComfyUI/` 放在同一父目录下。在项目根目录用 **ComfyUI 自己的 Python** 安装[插件依赖](../../custom_nodes/comfyui_game_asset_nodes/requirements.txt)。  
   Keep both folders side by side. From the project root, install dependencies using the ComfyUI interpreter.

   ```sh
   python -m pip install -r custom_nodes/comfyui_game_asset_nodes/requirements.txt
   ```

2. 在 ComfyUI 根目录的 `extra_model_paths.yaml` 中添加以下独立配置块，保留已有配置。如果两个目录位置不同，按 YAML 文件所在位置调整相对路径。  
   Append this entry to the existing ComfyUI path configuration. The example path is relative to that file.

   ```yaml
   gameasset_flow:
     base_path: ../GameAsset-Flow
     custom_nodes: custom_nodes/
   ```

3. 按下表准备所需模型，重启 ComfyUI 后搜索 `GameAsset-Flow`。验证版本为 ComfyUI 0.46.0+，共 16 个自定义 V3 节点（含 3 个一体化 Studio 节点与 13 个原子节点）。也支持直接将整个仓库 `git clone` 到 `<ComfyUI>/custom_nodes/GameAsset-Flow/` 生效。  
   Install the models for your selected canvases and restart. Search for 13 V3 nodes under `GameAsset-Flow`. Tests used ComfyUI 0.46.0 and frontend 1.59.15.

### 模型位置 · Model placement

路径从 `<COMFYUI_ROOT>/models/` 起算。包内不含权重。正式使用前请核对[项目主页的模型授权与校验值](../../README.md)。  
Paths are relative to the ComfyUI models folder. Weights are distributed separately. Check their terms and hashes before use.

| 用于 / Used by | 子目录 / Directory | 文件名 / Filename |
|---|---|---|
| 01, 02, 03, 05, 06 | `diffusion_models/` | `krea2_turbo_fp8_scaled.safetensors` |
| 01, 02, 03, 05, 06 | `text_encoders/` | `qwen3vl_4b_fp8_scaled.safetensors` |
| 01, 02, 03, 05, 06 | `vae/` | `qwen_image_vae.safetensors` |
| 01, 02, 05 | `background_removal/` | `BiRefNet-general.safetensors` |
| 02 | `detection/` | `rtmpose-m_body7_256x192.onnx` |
| 04, 06 | `diffusion_models/` | `qwen_image_layered_fp8mixed.safetensors` |
| 04, 06 | `text_encoders/` | `qwen_2.5_vl_7b_fp8_scaled.safetensors` |
| 04, 06 | `vae/` | `qwen_image_layered_vae.safetensors` |

## 按任务复现 · Reproduce a result

### 01　道具增量生产 · Resume a prop batch

- 保持 `start_row=1`、`limit=3`、`skip_completed=true`。在新批次运行一次，三条输入的目标尺寸依次为 256、256、512 px。全部通过像素检查后再运行同一批次，待办应为 0。把 `limit` 改成 4，只补第 4 件。行号不计表头，0 条上限表示读到表尾。非空 `csv_text` 优先于文件。
- 在 ComfyUI 输出目录下检查 `GameAsset-Flow/canvas_props_batch/manifest.json`。已完成项目需规格吻合且文件完整才会跳过。要做独立对比请更换 `run_id`。本画布执行像素检查，需要额外的本地视觉评分时可使用主页的无头流程。
- Start a fresh batch with three rows. Once all pass, rerun unchanged, then raise the limit to four. Expect 3 → 0 → 1 new items. The loader checks the manifest, file integrity and row specifications. Use a new run ID for independent trials.

### 02 → 05　从右向立绘到关卡试走 · Walk a character through a stage

1. 在 02 保持角色导表和骨骼节点的 `rig_view` 都为 `three_quarter_right`。默认使用 `CHAR_MIRA_001`、`base_seed=40`、896 × 1344。RTMPose-m 在 CPU 上检查姿态，连接的本地 Qwen3-VL 检查双手。若被拦截，先看 `rig_report`。成功后复制右侧显示的整个 `export_dir`，包含开头的 `GameAsset-Flow/`。
2. 05 默认生成雾港四层静态场景，`character_rig_dir` 留空即可独立运行。要看试走，把第 1 步的相对目录粘贴到打包节点的 `character_rig_dir`。保持 `packed_layers=false`，以便处理本画布生成的原始图像。打开输出报告的 `directory`，检查 `level_layout.json`、`scene_layers.psd` 和 `preview_playtest.gif`。仓库的交互 HTML 是已归档实例，生成新的关卡不会改写该页。
3. Run 02 with both views set to `three_quarter_right`. On success, paste the entire output-relative `export_dir` into 05's `character_rig_dir`. Leave it empty for a static package. Keep `packed_layers=false` for generated images. The bundled browser demo is a separate recorded build.

### 02 → 03　正面起稿与建模参考 · Front pose and model sheet

1. 在 02 同时将两个 `rig_view` 改为 `front_apose`。用独立批次 `run_id=canvas_character_rig`、`base_seed=42`，将空潜空间设为 768 × 1344。正面模式输出 10 部件，不生成行走轨道。检查通过后，它将正面参考写入 ComfyUI 输入目录。若当前次失败，目录里的旧参考可能仍在。
2. 打开 03，确认 `LoadImage` 选中本次生成的 `GameAsset_canvas_character_rig_CHAR_MIRA_001_apose.png`，也可直接上传角色包里的 `apose.png` 或自备正面全身图。换角色时同步修改服装描述。查看 `GameAsset-Flow/v02_turnaround/` 下的原图与等高图。若 `aligned=false`，检查保留的原图和对齐报告。三视图用于建模参考，背面衣饰仍需复核。
3. In 02 set both views to `front_apose`, use a separate run ID, seed 42 and 768 × 1344. In 03 select the accepted front image or upload your own full-body reference. Match its clothing in the prompt and check the alignment report.

### 04 与 06　语义拆层实验 · Layer decomposition tests

- 04 在 `LoadImage` 上传 02 右向角色包中的 `three_quarter_right.png`。它不会自动从输出目录找图。若更换角色，请一并修改文字描述。结果位于 `GameAsset-Flow/QwenLayered/`。
- 06 直接读取场景表，通过 Krea 2 Turbo 生成概念图后交给 Qwen-Image-Layered，**无需上传原图**。结果位于 `GameAsset-Flow/scene_layered/`。
- 两份画布均可只改变 `EmptyQwenImageLayeredLatentImage` 的 `layers`，先用 4，再用 6。保持原稿、种子、描述和采样设置相同，检查披肩下的袖口、前景物体下的地面及滚动后暴露的区域。比对[角色实验](../../docs/v02_character_rig_3q_v2/02_qwen_layered_eval.png)和[场景实验](../../docs/v02_scene_2d_side/03_qwen_layered_scene_eval.png)。
- Upload the right-facing transparent PNG for 04. Canvas 06 creates its own concept from CSV. Change only the layer count from four to six. Check exposed sleeves, floor continuity and gaps when layers move.

**验证范围 · Verification.** 六份 JSON 均已用本地前端导入、编译，并通过 CPU 后端参数校验。03 和 04 在测试输入目录中使用了对应的参考图，发布包不附这两张输入原图。正式生成需要准备对应模型与计算资源。  
All six canvases compiled and passed backend prompt validation. Provide the references for 03 and 04 locally. Rendering requires the listed models and suitable hardware.
