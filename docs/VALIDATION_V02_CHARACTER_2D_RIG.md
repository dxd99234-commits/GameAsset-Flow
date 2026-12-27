# 角色从文字起稿到 2D 拆件与三视图

**GameAsset-Flow · v0.2 第 2 项 · 路线 1**　｜　2026-12-17　｜　守钟人弥菈 `CHAR_MIRA_001`　｜　待美术审查

**建议先看[关节试转](v02_character_rig/03_rotation.jpg)和[新旧三视图](v02_character_rig/04_turnaround.jpg)。** 弥菈从文字起稿成功。十个部件在原位能准确拼回，适合分层编辑、绑定预检查与建模参考。抬臂和抬腿会露出披肩、衣摆的切口。若交付目标包含大幅动作，建议补画遮挡部分，再验收动画。路线 2 尚未启动。

| 要核对的问题 | 本次证据 |
| --- | --- |
| 是否从零出图 | 画布 1 无图片输入。角色表、风格配置和文字补充生成 768 × 1344 RGBA 全身图，Alpha 范围 0–255 |
| 姿态能否通过 | 17 点全部检出，15 个必检点均达标。左臂外展 37.18°，右臂 38.01° |
| 交付件能否复用 | 10 个透明 PNG、10 层 PSD、Spine 4.2 JSON、骨架预览及拆件表。清单内 19 个文件的 SHA-256 全部匹配 |
| 三视图是否等高 | 1536 × 960 原图正、侧、背轮廓分别高 903、896、897 px。等比校正后均高 897 px，头顶 y=34，靴底 y=930 |
| 全身参考能否锁定服装 | 显式启用参考后，换图会影响结果。只用图片和简短构图提示仍会丢失服装，详细文字描述很重要 |
| 回归结果 | 离线 280/280，原有 229 项单独复测通过。8 个 V3 节点注册成功，原 4 条 API 工作流验证通过 |

## 1　打开画布并找到成品

已有本机插件通过 ComfyUI 的附加节点搜索路径加载。已启动的旧实例需重启后再打开这两张画布。两张文件均在 `<COMFYUI_ROOT>/user/default/workflows/`。

1. **GameAsset_Char_01_从零起稿到2D骨骼拆件.json**。默认读取 `examples/characters.csv` 中弥菈一行，`run_id=canvas_character_rig`、`start_row=1`、`limit=1`、`base_seed=42`、`use_art_notes=true`。点运行，查看透明图、关节叠加、拆件拼览、`rig_report` 和相对输出路径。只在 `passed=true` 时导出并同步参考图。若本次被拦下，先检查报告，旧的已通过参考仍会保留。
2. **GameAsset_Char_02_APose驱动3D强一致三视图.json**。确认第一张画布通过后打开。`LoadImage` 默认读取 `<COMFYUI_ROOT>/input/GameAsset_canvas_character_rig_CHAR_MIRA_001_apose.png`。点运行可同时看到原始图、校正图和对齐报告。若 `aligned=false`，右侧保留原图并给出原因。切换角色时需选择对应全身图并同步修改服装描述。
3. 粘贴多行 CSV 时保留表头，`csv_text` 优先。按 ID 筛选后再切片，清空 `asset_id` 可按表顺序读取，`limit=0` 读到末行。群演行不走单人骨架流程，同一批次使用相同风格。空选区会阻止下游采样。

下表路径均相对 `<COMFYUI_ROOT>/output/GameAsset-Flow/`。运行序号与目录签名来自本次实测。再次生成时请以 `manifest.json` 中当前的 `export_dir` 为准。

| 产物 | 本轮位置 |
| --- | --- |
| 角色清单 | `canvas_character_rig/manifest.json` |
| 正式拆件目录 | `canvas_character_rig/characters/SSR/CHAR_MIRA_001/7c381986704d5fb4/` |
| 目录内主文件 | `apose.png`、`rig_preview.png`、`parts_sheet.png`、`parts/*.png`、`parts.json`、`rig_report.json`、`character_rig.psd`、`spine_skeleton.json` 及两张缩略图 |
| 画布 2 原图、对齐版 | `v02_turnaround/Mira_APose_00004_.png`、`v02_turnaround/Mira_Fit_00002_.png` |
| 便携成品包 | `_validation/v02_character_rig/Mira_Route1.zip`，解压后保留 `parts/` 与 Spine JSON 的相对关系 |
| 验证材料 | `_validation/v02_character_rig/` 下的 `validation.json`、`canvas_01.png`、`canvas_02.png`、`rejected/`、`controls/`、`views/`。仅在本机保存 |

## 2　从文字到可拆件的 A-Pose

`GameCharacterCsvLoader` 复用 `tiering.character_plan`，保留 SSR、SR、R、group 和规格上限，按资产 ID 派生稳定种子。弥菈为 SSR，本轮实际采样种子为 `2350797262`。从默认服饰“日常巡钟服”起稿，提示词要求正交平视、双臂从垂直方向外展 30°–45°、双腿分开、头发至靴底全部入画、平光净底。校验的是这一张单人全身图，未批量重跑旧角色系列。

![同一角色的失败站姿、正式透明全身稿和实测骨架](v02_character_rig/01_pose.jpg)

**第一次为什么没过。** 最初用 42、43、44、45 四个基础种子都触发 `legs_crossed_or_together`。首张双踝相距 58.24 px，低于该图按肩宽计算的 82.37 px 下限。改用“双腿呈倒 V、膝间和靴间留出明显背景”的文字约束，恢复基础种子 42 后双踝间距为 367.65 px。没有降低阈值。四次均只留诊断，不写入成功清单。清单的 `attempts=1` 表示当前成功提交的单次执行，调试过程单独保存在验证记录中。

`GameCharacterRigBuilder` 接收 BiRefNet 生成的 RGBA，用 Alpha 外接框定位单人。边框扩展 1.25 倍，缩放到 192 × 256，按模型随附配置归一化，在 CPU 上解码 SimCC 坐标后映回原图。几何判断能排除明显侧身、交叉和贴边，仍需人眼检查手指与服饰细节。

| 规则 | 本次读数 |
| --- | --- |
| 鼻、双眼、双肩、双肘、双腕、双髋、双膝、双踝均需检出，原始峰值 ≥ 0.35 | 15 个必检点最低 0.737336，双耳也已检出。峰值可能大于 1，不能当作概率 |
| 肩线和髋线倾角各 ≤ 13°，核对正面宽度、眼距及躯干位置 | 肩 0.00°、髋 1.15°。肩宽与躯干长之比 0.646，髋宽比 0.448 |
| 肩腕连线相对垂直方向容许 23°–55°，检查手腕外展和透明间隔 | 左 37.18°、右 38.01°。腕侧空隙分别为 125、123 px |
| 含透明背景，前景未截断，关节点在前景附近 | Alpha ≥ 8 的前景占 23.295%，无贴边，`issues=[]` |

## 3　十部件与关节试转

以角色自身左右为准。`parts.json` 记录每层左上角、尺寸、旋转中心与绑定骨骼。头、躯干、左右上臂、前臂、大腿、小腿共十层。手随前臂，靴随小腿。算法先分离躯干和四肢，再处理肘膝、衣摆和孤立区域。

![原始十部件拆件拼览，标有各自的尺寸与偏移](v02_character_rig/02_parts.png)

实图排查发现，单按最近骨段分配会把衣摆边角分给前臂，现按袖口和躯干轮廓分区。BiRefNet 的近不透明区域还包含大量 Alpha 254 像素，只外扩 255 会漏掉膝肘。修正后相邻部件在关节附近外扩 15 px，按透明度分配重叠量。共 24,713 个像素被两层共享，按 Alpha ≥ 10 和八邻域计，每件均为一个连通区域。十层按原坐标叠加后，所有可见像素与原稿一致。

![实际部件按关节中心试转，右肩披肩、左髋衣摆与领口放大对照](v02_character_rig/03_rotation.jpg)

试转使用实际导出 PNG 和 `pivot`，子部件跟随父级。这里只做刚性旋转，未补画。图中浅色底便于辨认透明空隙。

- **右肩**轻抬 22° 时，披肩内缘已出现三角缺口。抬到 50° 时，披肩的一部分跟袖子走，肩部直切边明显。
- **左髋**外展 10° 时，短上衣下摆出现尖角。到 32° 时，大腿根部暴露原来被衣服遮挡的区域。头倾 23° 时，领口和发际的边缘也要修整。
- **路线选择**。若目标是分层稿、静态展示和建模参考，可保留路线 1。若目标是直接做抬臂、跑跳等大动作，建议先把披肩、衣摆独立分层，补齐肩后和髋部，再用相同角度复测。可先手工补画一个角色验证收益，或待批准后评估路线 2。`extra_layers` 已支持同名替换及追加，如 `{"shawl": ("torso", rgba)}`，传入原画布大小的透明图即可沿用 PNG、PSD 与 Spine 导出。

## 4　PSD 与 Spine 交付核验

- **PSD** 按 [Adobe 文件格式](https://www.adobe.com/devnet-apps/photoshop/fileformatashtml/) 写入 8 位 RGB、独立透明图层及合并预览。导出先自检，再用隔离安装的 `psd-tools 1.28.0` 回读真机文件。画布 768 × 1344，10 层的名称、顺序、坐标、尺寸和各层 RGBA 字节均与 PNG 一致。
- **半透明边缘** 另测只读取合并预览的软件。初版直接写入分层 RGB，预览去白底时边缘偏暗。修正为合并 RGB 按白底预混、Alpha 独立存储，编辑层仍保留原色。外部工具重算合成与读取内嵌预览时，Alpha 差异均为 0，合成在白底后的单通道最大差异为 1 个 8 位色阶。前文的“可见像素一致”指逐层 PNG 按原位复合。
- **Spine** 按 [Spine JSON 格式](https://esotericsoftware.com/spine-json-format) 输出 `4.2.00`，共 14 根骨骼、10 个插槽及默认皮肤下 10 个 region 附件。`root → hip → torso → head`，双肩从躯干分出再接上臂、前臂，双腿从髋分出。由关节点求骨长和旋转，转为底部居中、Y 向上的局部坐标。独立反算初始姿势，附件位置和关节中心最大误差小于 0.000003 px。所有贴图路径可达。
- **导入边界** 以上为文件解析与坐标验算。未在 Photoshop、Spine、Unity 2D PSD Importer、Rigby2D 或 Bone-2D 编辑器内做实际导入。JSON 提供刚性区域附件，没有蒙皮网格、IK 或动画关键帧。导入时保留整个目录，若编辑器要求指定贴图目录，选择同级 `parts/`。
- **归档** 以版本签名隔离成品目录，写入临时文件后原子替换，持锁更新清单。同一角色只保留当前选中记录。写入中断时旧清单仍能读取。导出目录还可能保留预览修正前的版本，本次只交付清单选中的 `7c381986704d5fb4`。

## 5　三视图的服装一致性

![左为 Phase 3A 已入选 v02，右为新画布的原始生成图](v02_character_rig/04_turnaround.jpg)

历史入选图位于 `<PROJECT_ROOT>/outputs/p3a_mira_v2/characters/SSR/CHAR_MIRA_001__three_views_v02.png`。旧稿的长袍、浅色蓬袖、双腰带和挎包在同一组视角内比较稳定。新稿保留本次正面稿的短卷发、深色长袖、短上衣、长裤和翻口靴，侧背轮廓更适合核对这一套服装。双帆胸针被简化，围巾末端变短，腰带与袖口细节有变化。背面是模型推测，左眉断痕也需人工复核。

**这张新旧对比不能单独证明全身参考更好。** 两次的服装设定、提示词和参考方式都变了。因此另做了以下控制实验。每对使用同一模型、构图、种子 `1681850735`、8 步、CFG 1、Euler / simple。逐项核对输入，每对只改 `LoadImage` 文件。使用 Phase 3A 原头像 v01 和本次透明全身图。只比较采样后的原始 RGB，排除等高处理、压缩与元数据影响。

![两行同条件对照，上行详细描述，下行只保留构图要求](v02_character_rig/05_control.jpg)

| 对照组 | 改变的 RGB 像素数 / 1,474,560 | 实际看到的结果 |
| --- | ---: | --- |
| 只接 `ReferenceLatent`，详细描述 | 0 | 更换头像和全身图后逐像素相同。两次采样器都实际执行 |
| 显式启用前段参考，详细描述 | 1,214,004 | 大件服饰在两组都保留，差别集中在腰带、袖口、褶皱等细节 |
| 显式启用前段参考，移除外观和服饰描述 | 1,471,928 | 两组都偏成棕衣长发，未保住赤褐短卷发与靛蓝制服 |

像素差异只说明输入产生了影响，不代表质量分数。**本例需要全身参考和明确的服装描述配合，无法凭单个角色证明全身图普遍优于头像。** 服装核对由人工完成，本轮未用 VLM 打分。

![参考设置对照，包含出框、网格重影和仅接参考节点时的反例](v02_character_rig/06_modes.jpg)

**参考接线排查。** 本机 ComfyUI 0.46.0 中，`comfy/ldm/krea2/model.py` 默认参考方法为空。`ReferenceLatent` 提供参考潜变量，`comfy/model_base.py` 的 `Krea2.extra_conds` 还需把方法传给模型。全程使用 `index` 出现正面截脚，全程使用 `index_timestep_zero` 出现网格和重影。最终将 `LoadImage → VAEEncode → ReferenceLatent` 接到内置 `FluxKontextMultiReferenceLatentMethod`，设置 `index_timestep_zero`。参考分支仅参与 `0–0.32` 的采样区间，权重 1，同时保留全程文本分支。该节点只设置参考方法，未引入其他生成权重。既有 API 模板未改，这次实验也不能反推历史运行状态。

**等高检查。** `GameCharacterViewAligner` 针对浅色净底、横向等宽三栏，按 RGB 最大通道小于 180 的深色连通轮廓测量。以中位身高和靴底位置为目标，等比缩放并平移，再量一次。原始靴底 y 为 933、930、930，对齐后均为 930，坐标从 0 起算。缺人、同栏多人、边缘截断、尺度或基线偏差过大以及复查失败时保留原图。等高检查只约束可见轮廓，不能保证内部解剖比例相同。成品为 3D 建模用二维参考图，未生成三维网格。

## 6　模型来源与环境

Windows x64，CPython 3.13.18，ComfyUI 0.46.0，前端 1.59.15，RTX 5090，PyTorch 2.14.1+cu130。使用隔离的本机离线 ComfyUI 实例，结束后已停止。Krea 2 Turbo、Qwen3-VL 4B 文本编码器、Qwen-Image VAE 和 BiRefNet 均复用原有文件。

- 下载前用本机兼容标签核对 [ONNX Runtime 1.23.2](https://pypi.org/project/onnxruntime/1.23.2/) 的 `cp313-cp313-win_amd64` 和 [rtmlib 0.0.16](https://pypi.org/project/rtmlib/0.0.16/) 的 `py3-none-any` 轮子。后者只核对发行包标签，未安装或验证全部依赖。实际在 ComfyUI 环境安装并调用 `onnxruntime 1.23.2` 的 `CPUExecutionProvider`。
- 唯一新增权重为 [OpenMMLab RTMPose-m body7 256×192](https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/rtmpose-m_simcc-body7_pt-body7_420e-256x192-e48f03d0_20230504.zip) 中的 `end2end.onnx`。依据 [RTMPose 项目](https://github.com/open-mmlab/mmpose/tree/main/projects/rtmpose)、[MMPose 主许可证](https://github.com/open-mmlab/mmpose/blob/main/LICENSE) 与[例外清单](https://github.com/open-mmlab/mmpose/blob/main/LICENSES.md)，上游项目采用 Apache-2.0。压缩包中没有独立权重许可文件。该记录不替代训练数据及其他模型的授权核查。
- 前景包围框已提供单人位置，无需另下载 YOLOX。未下载 Qwen-Image-Layered、Sapiens 或其他权重。模型与本机画布不在 Git 仓库中，未训练 LoRA。

| 文件 | 字节 | SHA-256 |
| --- | ---: | --- |
| 官方 ZIP，核对后已清理临时副本 | 50,799,818 | `f7fbb6c5c11a1bb70f3d445e4ddec5d144ea89ad5649c081ef976f9b24a0b741` |
| `<COMFYUI_ROOT>/models/detection/rtmpose-m_body7_256x192.onnx` | 54,330,655 | `5c0a4bf67953e6d2ac43ce15e77dc9d5d354ae18430a47d2c5963a7bc5683e3c` |

## 7　验证记录与复现

前端实际载入 JSON，再由 `graphToPrompt` 编译执行图。逐条校验端口，并将编译结果与本地 `/history` 记录比对。两张画布均无缺失节点。下表是最终连续提交的两次服务器执行时间，包含本轮节点处理，不是吞吐基准。第二次复用模型加载器，未复用采样结果。

| 画布 | 执行节点 / 连线 | 结果 | 执行时间 | 本机任务标识 |
| --- | ---: | --- | ---: | --- |
| 01 纯文字起稿、拆件、归档 | 20 / 23 | 成功 | 9.180 s | `37529293-2b54-4cb2-9a6f-c4f79e127296` |
| 02 全身参考三视图与等高处理 | 19 / 21 | 成功 | 11.221 s | `e349cb1a-a269-45ba-9e0c-da93c60c2a69` |

画布 1 归档图与画布 2 输入逐字节一致。修复 PSD 预览后重跑两张画布，签名和 PNG 内的版本信息随之更新，A-Pose 的 RGBA 像素、骨架、拼览图和三视图像素与此前对照样本相同。

| 核验对象 | SHA-256 |
| --- | --- |
| 正式 A-Pose 与画布 2 输入 | `49d17698ca903d4e69848c987f13202332e1d2e061166c37eca06c7f6178fc18` |
| 当前 PSD | `bf3744b2d5cb79391e4efe378371b1e9954648a07e8b92d77a05a1854cc22292` |
| 当前 Spine JSON | `df6023eb048a25005ebf46f50e85cfbfdf7fede27a3269ab9302d6f2bf9abe3d` |
| 画布 2 原图 | `69ed2e2b1fb3c360a35e76b578b0c2673bc7b142a8782a243928aa8e226c03ac` |
| 画布 2 等高版 | `ecf9157fe502ecbe5f947b181801394bb89892e7621ab3e048f55100f51813f3` |

### 代码和回归

- `core/character_rig.py` 负责角色表、提示词、硬检、骨段分区、预览与原子归档。`core/pose_detector.py` 延迟加载 ONNX Runtime 并验证权重。`core/rig_formats.py` 处理 PSD 和 Spine。`core/turnaround.py` 处理等高复核。以上模块均无 ComfyUI 或 Torch 导入。
- `custom_nodes/comfyui_game_asset_nodes/` 中更新 V3 注册、节点和依赖清单。原五个节点的端口与手填行为不变。`tests/test_core_character_rig.py` 新增 48 项，`tests/test_nodes_v3.py` 新增 3 项，另更新固定节点名单与 `tests/comfy_smoke.py`。
- 纯 CPU 测试用合成图和构造的 COCO 数据，不需要模型、ComfyUI 或 GPU。原有测试单独复测 229/229。合计 **280/280 通过**。真实 V3 CPU 加载 8 个节点，旧单图图标流程正常。`00_full_frame_base`、`01_prop_icon_batch`、`02_character_consistency`、`03_scene_multiview` 四份 API 模板均通过静态验证。
- 保留历史 Phase 验收文档、上一项道具报告、已有六张画布、四份 API 模板及 Phase 5 发布包。Git 远端数为 0，本轮未暂存、未提交、未推送。

在 `<PROJECT_ROOT>` 激活项目虚拟环境后可复测离线部分。

~~~powershell
python -m pytest -q -p no:cacheprovider
Get-ChildItem -LiteralPath workflows -Filter '*_api.json' | ForEach-Object {
    python -m orchestrator validate --workflow $_.FullName
}
~~~

**审查停点**　请先核对右肩披肩、衣摆和双帆胸针。当前保留路线 1，等待是否补充遮挡图层的决定。
