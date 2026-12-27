# 雾港码头栈桥 · 2.5D 横版关卡验收

**GameAsset-Flow v0.2　/　第 3 项　/　2026-12-18**

**交付选用独立分层。** 弥菈沿木栈桥向右走过灯柱，脚底同时向远处和近处移动。32 帧都在安全视口内。6 层整图拆解能得到可用的海天和单独的灯柱，但闸亭带走了一块木地板。移动镜头后，货箱下面会露出海水。

> **脚踝更新**　下方试走、交互页和关卡包现已使用独立双脚的 12 部件弥菈。四张场景原层不变，旧版 10 部件的遮挡峰值为 46.87%，新版复测为 47.63%。详见[同稿对照及复跑记录](VALIDATION_V02_CHARACTER_ANKLE.md)。

## 先看试走

![弥菈从灯柱后经过，四层横向视差与纵深移动](v02_scene_2d_side/04_playtest_walk.gif)

![同一趟试走中的四个关键帧，标出脚底纵坐标、镜头位移、人物被遮挡比例](v02_scene_2d_side/04_playtest_walk_sheet.png)

- 本机成品目录为 `<COMFYUI_ROOT>/output/GameAsset-Flow/side_stages/STAGE_FOG_QUAY_01/6192d78491b2/`。每次打包用独立子目录，节点的 `report.directory` 返回实际位置。
- 验收资料目录为 `<COMFYUI_ROOT>/output/GameAsset-Flow/_validation/v02_scene_2d_side/`。打开其中的 `Fog_Quay_Playtest.html` 即可离线试走。方向键、WASD 或按住画面拖动可移动，支持显示行走带、回到起点和自动试走。左行采用镜像，沿纵深移动复用侧向步态。
- `Fog_Quay_Stage.zip` 包含成品、离线试走页、两份画布、原始拆层、实测记录和本报告。解压后 `stage/` 内各文件按相对路径配套使用。试走页内嵌四层及实际骨骼渲染的 8 张透明精灵，自动试走读取记录轨迹。浏览器与 CPU 的阴影绘制和插值略有区别。
- 画布保存于 `<COMFYUI_ROOT>/user/default/workflows/`，仓库中原来的四份 API 模板保持原样。已打开旧插件的 ComfyUI 进程需重启后再加载新增节点。

## 01　关卡拆件与引擎接入

![四层拆解、视差系数与脚底碰撞范围](v02_scene_2d_side/01_layer_breakdown.png)

| 从后到前 | 图层与用途 | 横向系数 | 成品 PNG |
|---|---|---:|---|
| 0 | 远岛、海雾、钟塔。全画幅不透明 | 0.15 | `00_bg_far.png` |
| 1 | 闸亭、矮墙、货箱与船。拱门和索具间可透出远景 | 0.55 | `01_midground.png` |
| 2 | 木栈桥。墙根压暗，平铺至下边界 | 1.00 | `02_walkable_ground.png` |
| 插入角色 | 先画脚底接触阴影，再画弥菈 | 1.00 | 由已验收的骨骼实时合成 |
| 3 | 灯柱、系缆桩与渔网木桶。三件分开生成、抠像后定位 | 1.30 | `03_fg_props.png` |

导入 Unity、Godot 或 Cocos 时，四张 PNG 共用 1600 × 832 的原点与尺寸，保留透明留白，关闭独立紧边裁切。按 `level_layout.json` 的 `z_order` 排序。角色使用脚底锚点，出生点为 (400, 632)。左上角原点、Y 向下，区间右端和下端不含端点。引擎若用左下角原点，需转换 Y 轴和像素单位。

安全视口为 1152 × 832，横向余量每侧 224 px。相机偏移取 −172 至 +172 px，每层裁取起点为 `round(224 + camera_dx × parallax_x)`。纵向系数都为 0，纵深由角色脚底 Y 和缩放表现。最前层从 0 走到 448 px，最远层从 198 走到 250 px。所有 345 个整数镜头位置逐层核算均未越界。放大视口须重算余量。

`scene_layers.psd` 的四个透明图层按底到顶回读，名称、偏移、尺寸和 RGBA 字节与四张 PNG 一致。Pillow 另读到 4 层，合并预览与 `composite.png` 的 RGB 像素差为 0。交付为通用贴图、PSD 与布局数据，未在三款引擎编辑器内逐一导入，也未生成引擎专用场景或碰撞组件。

## 02　可玩性与视觉复核

![完整关卡、脚底通行区域和角色身高实测](v02_scene_2d_side/02_composite_and_playability.png)

| 检查 | 结果 | 口径 |
|---|---:|---|
| 行走带 | 233 px，28.00% H | Y ∈ [516, 749)，允许 22%–36% |
| 静态角色可见高度 | 299 px，35.94% H | 站位 (960, 632)，按 Alpha ≥ 32 的可见边界计算 |
| 走动时身高与脚底 | 35.22%–38.22% H，Y 568–696 | 世界横坐标 400 → 1008，近处略放大 |
| 前景覆盖整条行走带 | **4.83%** | 前景 Alpha ≥ 8 的带内面积，上限 18% |
| 人物被挡 | 9 / 32 帧，峰值 **47.63%** | 第 10–18 帧穿过灯柱，第 14 帧峰值。人物与前景 Alpha 均 ≥ 128 的交集占人物实像面积 |
| 中景顶部残留 | 0.00% | 顶部 6% 高度的非透明像素比例，上限 1% |
| 前景灰底与半透明残留 | 0.064% / 0.113% | 近灰色集中色阶与低透明度区域占整张画布比例 |
| 地面连续性 | 0 个断层像素 | 上缘预留 2% H 的柔和过渡，其下直到画底 Alpha ≥ 250 |
| 局部高频风险 | 峰值 6.78%，持续竖切 0% | 亮度跳变密度上限 20%，持续竖切上限 75%。纹理筛查无法替代语义复核 |
| 镜头露底 | **0 px** | 32 帧合成后逐像素核对 Alpha，另回读 GIF 每帧边缘与时长 |

当前试走使用 `CHAR_MIRA_001` 的 12 部件角色包 `db3df107d8ac507e`。直接读取 `spine_skeleton.json`、`parts.json` 和 `parts/*.png`，复用真实骨架枢轴、父子变换与绘制顺序。脚下叠加柔化椭圆和鞋底阴影。新版 8 帧走路姿势重复 4 次，每帧 100 ms，共 3.2 秒。GIF 是一趟有限行程，播完会回起点，未把场景伪装成无限平铺。灯罩经过人物躯干时遮挡较明显，适合检查层次；若战斗要求全程看清手部，可调低灯柱或移到边缘。

**Qwen3-VL-4B 原始返回**　输入为未放入弥菈的全幅合成图。使用本机 `TextGenerateV2`，关闭思考和随机采样。原文保存在 `playability.json → visual_review.raw`。

```json
{
  "level_side_view": true,
  "no_people": true,
  "continuous_lane": true,
  "distinct_depth": true,
  "observations": "The scene is a well-composed side-view stage with clear depth planes. The stone dock, lantern, and barrels create foreground depth, while the building, ship, and tower establish mid-to-background layers. No people or creatures are present, and the flat ground between 62-90% down forms a continuous lane suitable for left/right combat."
}
```

四项布尔判定都通过。模型把木栈桥称为石码头，说明材质描述仍需人工确认。闸亭和船处于远于角色的立面层，门洞是背景尺度，未按可进入建筑制作。局部索具、屋顶边缘仍可见少量亮边。地面无柱、箱或断崖遮住横向通道。本次验证了矩形脚底行走区、视差与遮挡，没有做战斗、寻路、斜坡或纵向转身动画。

## 03　整图拆层横评

![Krea 整图、Qwen 原始四层和六层、三组滚动测试及量化横评](v02_scene_2d_side/03_qwen_layered_scene_eval.png)

**实测条件**　ComfyUI 0.46.0、前端 1.59.15、RTX 5090（整卡 32,607 MiB）、Python 3.13。本轮只用本机已有权重，服务仅在回环地址离线运行。所有耗时为各次成功任务的 ComfyUI 开始至结束时间。显存按 NVML 约每 100 ms 采样整卡用量，包含系统、已有缓存和其他占用，可能漏过瞬时峰值。各路线工作量、输出分辨率和缓存状态不同，数字用于估算本机复现成本。

| 真机单次执行 | 耗时 | 起始 / 峰值 MiB | 任务号 |
|---|---:|---:|---|
| 画布 01 终版，含六次生成、三次抠图、打包、视觉复核与试走 | 32.762 s | 28,116 / 28,116 | `c7fcdf6c-56a2-4f4f-8625-900e7e9e8cac` |
| 画布 02，整图 + 4 层 | 74.846 s | 21,116 / 31,710 | `5d3bd087-204b-4e09-a59f-72e6c74ca27f` |
| 画布 02，整图 + 6 层 | 107.524 s | 28,542 / 32,102 | `546ffc3f-fc84-499f-8287-bbc7824466bc` |

最初的单独生成里，左侧钟塔会被闸亭盖住，调整远景提示后把钟塔放在中央开口。正式试跑前还比较了三组远中景构图。终版用一个原生 `BatchImagesNode` 合并三件前景，取代试跑时的两个旧合批节点。早期整流程空缓存试跑耗时 33.055 s，峰值 23,592 MiB。当时复跑复用部分加载节点，四层 PNG、PSD 和旧版 GIF 与该次试跑按字节相同。脚踝更新沿用原场景，另行渲染新版 GIF。计时表未把选构图的探索成本算入单次运行。

**对照条件**　两轮 Krea 2 Turbo 原画均为 1600 × 832，seed 38126，保存的 PNG 经 SHA-256 核对一致，均为 `47d2dd1be2e603afebcd4fb0607edaa0bba7b0d67af15baf4829f7dee6cd2999`。Qwen-Image-Layered FP8 使用自带 VAE 与 Qwen 2.5 VL 7B，按 0.48 MP、16 px 对齐至 976 × 512，固定 seed 42、20 步、CFG 2.5、Euler / simple，仅改变 layers。展示每一张原始输出，棋盘格只用于显示透明度。无手工修补或人为裁出语义物件。

| 同一规则检查 | 独立生成 | 整图拆 4 层 | 整图拆 6 层 |
|---|---|---|---|
| 远景 | 低对比、全幅不透明 | 第 2 层干净，底部透明，实像占 67.14% | 第 2 层补全整幅海天，实像占 100% |
| 地面候选层 | 第 3 层，仅地面 | 第 4 层缺左半，粘连灯柱 | 第 5 层仍带系缆桩、石墙和部分箱子 |
| 候选地面覆盖走道 | 99.57% | 61.22% | 93.97% |
| 前景 | 三件独立生成，统一定位 | 第 3 层帆船独立，灯柱无法单移 | 第 6 层灯柱较完整，但第 3 层船带海面倒影 |
| 视差移动后 | 接地连续 | 保留整幅底图有重影，移除后露空 | 背景完整，货箱下方却能看见海水 |

覆盖率使用各自画幅 62%–90% 高度内的候选地面层，统一按 Alpha ≥ 128 统计。独立地面顶端有一行半透明接地过渡。此数与角色遮挡、最终合成透明孔洞分别计算。

**压力测试**　按原顺序叠加图层，视口宽取 72%，在各自安全范围内采样 32 个位置。4 层按 0.15 / 0.15 / 0.55 / 1.00 移动，灯柱未拆开，无法独设 1.30。第 1 层内仍有整幅原画，保留它会把左边的木桩重复画出来，移除它后视口中最多有 43,952 个 Alpha < 128 的像素。6 层按 0.15 / 0.15 / 0.55 / 0.55 / 1.00 / 1.30 移动，背景兜住所有像素，仍能看到第 4 层闸亭携带的木地板和第 5 层错位。各组完整原始叠图的透明孔洞数都为零，单测 Alpha 无法发现这种语义错位。

**选型**　这张雾港图使用独立分层作为游戏交付。6 层结果中的海天和灯柱值得作为备选素材，4 层的帆船也可用于单独编辑。没有把对照图层混进正式场景。结论仅适用于这张原画、这组参数。

## 04　复现与文件索引

1. 打开 `GameAsset_Scene_01_2D横版可玩场景分层.json`，默认选择 `STAGE_FOG_QUAY_01`，直接运行。角色包相对于 ComfyUI 输出根目录，填入 `GameAsset-Flow/canvas_character_walk_ankle/characters/SSR/CHAR_MIRA_001/db3df107d8ac507e`。清空 `character_rig_dir` 只导出静态场景。若换机器，需先提供原角色包或改走静态模式。
2. 打开 `GameAsset_Scene_02_QwenLayered场景整图拆层对照.json`，先按默认 4 层运行，再在第 05 组把 `layers` 改为 6。输出为 `<COMFYUI_ROOT>/output/GameAsset-Flow/scene_layered/`，重跑时编号会递增。
3. `examples/scenes_2d_side.csv` 还包含 `STAGE_REED_KILN_01` 芦灯工坊街巷。两条记录均通过导表和提示词测试，本轮只对雾港跑了真机出图。两条均锁定 `fantasy_handpainted@v1` 和同场景光照。前景描述用竖线分隔三个独立物件。
4. `GameSceneCsvLoader` 输出 JSON、六个图层及摆件提示、完整概念图提示、负向提示和七个可复现种子。Krea 2 Turbo 使用 8 步、CFG 1、Euler / simple。CFG 1 下主要依靠正向构图约束和后验检查，负向端口保留供后续调参。
5. `GameSceneLayerPacker` 要求三张底板和一批独立 RGBA 摆件。导出前做白底透明度估计和去白边、墙根对齐、地面纵深映射、雾化与暗部融合。远景上部配合开口缩放，下部用末行颜色扩散至雾色，隐藏在地面后。`atmosphere` 从 0 到 1 控制雾化、接地和明暗；布局及抠像保持不变。未连 `review_clip` 时只做像素检查。质检不通过时保留证据并标注 `needs_review`，输出路径限制在本机 ComfyUI 输出目录下。

### 画布节点清单

- **画布 01**　50 个运行节点，89 条连线。GameSceneCsvLoader ×1、UNETLoader ×1、CLIPLoader ×1、VAELoader ×1、CLIPTextEncode ×7、EmptyLatentImage ×6、KSampler ×6、VAEDecode ×6、LoadBackgroundRemovalModel ×1、RemoveBackground ×3、InvertMask ×3、JoinImageWithAlpha ×3、BatchImagesNode ×1、GameSceneLayerPacker ×1、PreviewImage ×8、PreviewAny ×1。Qwen3-VL-4B 复用编码器，在打包节点内调用原生 TextGenerateV2。
- **画布 02**　28 个运行节点，36 条连线。GameSceneCsvLoader ×1、UNETLoader ×2、CLIPLoader ×2、VAELoader ×2、CLIPTextEncode ×4、EmptyLatentImage ×1、KSampler ×2、VAEDecode ×2、ImageScaleToTotalPixels ×1、GetImageSize ×1、ModelSamplingAuraFlow ×1、VAEEncode ×1、ReferenceLatent ×2、EmptyQwenImageLayeredLatentImage ×1、LatentCut ×1、LatentCutToBatch ×1、SaveImage ×2、PreviewImage ×1。
- 两份均在隔离的真实前端加载后编译并提交，节点类型和输入与实跑图逐项核对。每份另有 3 个画布说明便签。验收包的 `evidence/canvas_01.png` 和 `canvas_02.png` 为真实执行历史回显。

### 检验记录

- `core/scene_layers.py` 处理导表、提示和图层归一化，`core/scene_pack.py` 管理像素门禁、PSD、布局与预览，`core/scene_playtest.py` 负责相机、阴影、遮挡与试走。原 `core/walk_cycle.py` 仅抽出共享回放和透明帧接口。以上模块均不依赖 ComfyUI 或 Torch。
- 在项目根目录执行 `python -m pytest -q`，**414 / 414 通过**。单跑原有 360 项也全部通过。原有注册测试和 CPU 冒烟脚本的节点清单从 8 扩到 10，保留原 8 项的顺序和端口断言。新增 54 项覆盖 CSV、提示防冲突、几何、前景、PSD 回读、相机全程、行走、节点和路径约束。
- ComfyUI 0.46.0 CPU 模式实际注册 10 个 V3 节点，旧版单图道具流程跑通。原 `workflows/00–03` 四份 API 模板分别通过 `python -m orchestrator validate --workflow <API_JSON>`。旧场景表和 Phase 5 发布包的哈希未变。
- 验收包 `evidence/production/` 保留六张生成结果（含三件 BiRefNet 透明前景）。`evidence/layers_4/`、`evidence/layers_6/` 各自保留全部原始 RGBA，`concept.png` 为同源整图。各目录附 `actual.json`、`execution.json`、`stats.json` 与整卡采样 `gpu.json`。运行时间以服务端开始、结束事件毫秒时间戳之差计算。
- `evidence/comparison.json` 保存逐帧窗口、露底统计与各层覆盖率。每层五列依次为全幅、走道上方、走道内、走道下方的实像比例，以及走道内整列 Alpha 均 ≥ 250 的列比例，单位为百分比。另附 `ghost0.png`、`shift4_0.png` 与 `shift6_0.png` 便于核对重复木桩、地面缺失和海水穿透。