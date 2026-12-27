# Phase 3A 验收记录 · 雾钟群岛

> **历史实测记录**　下文标为「本机」的素材仅在原验收目录或本机复现后可见。文末列出原始相对路径。仓库随附[四件透明样例](../examples/outputs/manifest.json)和[道具成图预览](phase3a/01_props.jpg)。
>
> 本页记录 3A 原始计划。收口时将换装、角色汇总、码头夜景的专属要求移入配置，这三项提示词指纹随之改变。以新配置扫描原批次会显示这三项计划变化。保留旧图与评分供核对，未为此次重构重新出图。

**2026-12-16　｜　本机 ComfyUI 实跑　｜　欧美手绘奇幻风　｜　未挂载 LoRA**

三条标准工作流已在本机生成 **10 件透明道具、1 名 SSR 的 6 张角色图、1 组地点的 4 张场景图**。当前清单的 20 张图全部通过自动检查。看图复核仍发现材质、服饰和机位偏差，建议将这组图作为后续对照基线，保留美术终审。

[道具预览](phase3a/01_props.jpg) · [角色套图](phase3a/02_mira.jpg) · [场景四视角](phase3a/03_quay.jpg) · [失败对照](phase3a/04_review.jpg) · 逐轮索引（本机 1）

## 01　先看结果

| 当前批次 | 通过像素检查 | 通过视觉评分 | 双重通过 | 选中轮次平均耗时 | 当前待补 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 道具（本机 2） | 10/10 | 10/10 | 10/10 | 7.87 秒 | 0 |
| 弥菈第二版（本机 3） | 6/6 | 6/6 | 6/6 | 8.49 秒 | 0 |
| 雾港码头（本机 4） | 4/4 | 4/4 | 4/4 | 7.21 秒 | 0 |
| **合计** | **20/20** | **20/20** | **20/20** | **7.92 秒** | **0** |

**全部生成尝试的双重通过率为 29/30（96.7%）。** 30 轮中有 10 轮道具、7 轮首版弥菈、8 轮第二版弥菈和 5 轮场景。首版表情图第 1 轮被否决，第 2 轮误放行。第二版三视图、设定汇总与场景夜景各改过一次构图提示，原始结果和新版分别计入。单步同一计划最多 5 轮，未改阈值，未手动改写评分或清单。另做的两项反例对照不计入 30 轮。

| 模板与用途 | 真机次数 | 像素通过 | 视觉通过 | 双重通过 | 平均秒/张 | 范围（秒） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [00 共用无参考首步](../workflows/00_full_frame_base_api.json) | 3 | 3 | 3 | 3/3 | 7.48 | 7.34–7.63 |
| [01 道具图标](../workflows/01_prop_icon_batch_api.json) | 10 | 10 | 10 | 10/10 | 7.87 | 7.09–11.11 |
| [02 角色衍生](../workflows/02_character_consistency_api.json) | 13 | 13 | 12 | 12/13 | 8.80 | 7.14–10.16 |
| [03 场景衍生](../workflows/03_scene_multiview_api.json) | 4 | 4 | 4 | 4/4 | 7.27 | 6.85–7.55 |

耗时取自每轮 `provenance.duration_sec`。计时从请求生成前开始，包含本地传图、排队、采样、解码、道具抠图与规整、像素检查和 Qwen3-VL 评分，在写入 PNG 与清单前结束。30 轮累计 244.59 秒。模型加载与缓存会影响单次时间，数据仅代表本机这一批。

## 02　真机环境与模型来源

本机使用 RTX 5090、ComfyUI 0.46.0 与 Python 3.13。验证服务只监听本机回环地址，使用独立输入、输出和 CUDA 缓存，关闭额外第三方节点与自动下载。三条 API 图使用内置节点，通过 HTTP 提交，借助 WebSocket 和历史记录跟踪任务，取回 PNG 后由纯 Python 的 `core/` 做规格检查与归档。未调用云端生成或评分接口。

| 作用 | 实际文件或节点 | 许可与来源 |
| --- | --- | --- |
| 生图 | `krea2_turbo_fp8_scaled.safetensors`，Euler、simple、8 步、CFG 1 | 本机已有。[Krea 2 Turbo](https://huggingface.co/krea/Krea-2-Turbo) 与 [Comfy-Org 分发页](https://huggingface.co/Comfy-Org/Krea-2) 标明 Krea 2 Community License，商业使用与再分发须核对相应许可条件。 |
| 提示词编码与视觉评分 | `qwen3vl_4b_fp8_scaled.safetensors`，`CLIPLoader` 选 `krea2`，`TextGenerateV2` 单图五维评分 | 本机已有。[Qwen3-VL-4B-Instruct 上游](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct) 标注 Apache-2.0。[同名 FP8 分发文件](https://huggingface.co/Comfy-Org/Krea-2/blob/main/text_encoders/qwen3vl_4b_fp8_scaled.safetensors) 仍需结合分发包条款核对。 |
| 图像编解码 | `qwen_image_vae.safetensors` | 本机已有。[Qwen-Image 上游](https://huggingface.co/Qwen/Qwen-Image) 标注 Apache-2.0。以上已有文件未重新下载，未对原下载批次做来源鉴定。 |
| 前景分割 | `BiRefNet-general.safetensors` | 本轮唯一下载的权重。[官方模型卡](https://huggingface.co/ZhengPeng7/BiRefNet) 标注 MIT，见 [MIT 许可原文](https://github.com/ZhengPeng7/BiRefNet/blob/main/LICENSE)。 |

### BiRefNet 核验

- [固定版本的官方 model.safetensors](https://huggingface.co/ZhengPeng7/BiRefNet/resolve/e2bf8e4460fc8fa32bba5ea4d94b3233d367b0e4/model.safetensors)，修订号 `e2bf8e4460fc8fa32bba5ea4d94b3233d367b0e4`。文件长 **444,473,596 字节**。
- SHA-256 为 `9ab37426bf4de0567af6b5d21b16151357149139362e6e8992021b8ce356a154`，与官方 LFS 记录相符。
- 实际存放于 `<COMFYUI_ROOT>/models/background_removal/BiRefNet-general.safetensors`。本机 `config.yaml` 与 [示例配置](../config.example.yaml) 均按文件名绑定。仓库不存权重。
- 权重含 `bb.layers.1.blocks.0.attn.relative_position_index`，形状为 `[144, 144]`。本机内置 `LoadBackgroundRemovalModel` 实际加载成功，`RemoveBackground` 输出前景遮罩。经过 `InvertMask` 匹配 `JoinImageWithAlpha` 的透明度方向后再保存 RGBA。
- 同一退潮铃的 RGB 画面单独重过一次抠图节点，用 `MaskToImage` 取回 1024 × 1024 遮罩（本机 5）。值域为 0–255，左上角 0、中心 254。以 8 为分界，与原始成图 Alpha 的前景交并比为 0.999935。10 张 原始 RGBA（本机 6） 重新规整后的像素均与各自交付 PNG 一致，见 逐图检查记录（本机 7）。

## 03　当前归档与看图复核

### 01　透明道具

![10 件道具的原图缩略预览，棋盘格用于显示透明区域](phase3a/01_props.jpg)

| 入选原图 | 资产 ID | 交付像素 | 前景占比 | 疑似白边比 | 视觉分 | 耗时（秒） |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 退潮铃（本机 8） | `PROP_BELL_001` | 256 × 256 | 33.98% | 1.02% | 85 | 11.114 |
| 海萤瓶（本机 9） | `PROP_FLASK_001` | 256 × 256 | 29.69% | 0.40% | 92 | 7.855 |
| [拾潮罗盘](../examples/outputs/props/uncommon/PROP_COMPASS_001_v01.png) | `PROP_COMPASS_001` | 512 × 512 | 37.90% | 2.88% | 95 | 7.497 |
| 芦芯灯（本机 10） | `PROP_LANTERN_001` | 512 × 512 | 17.94% | 1.62% | 92 | 7.320 |
| [闸亭钥匙](../examples/outputs/props/common/PROP_KEY_001_v01.png) | `PROP_KEY_001` | 256 × 256 | 17.14% | 0.26% | 92 | 7.086 |
| 双帆胸针（本机 11） | `PROP_BROOCH_001` | 512 × 512 | 18.64% | 0.88% | 92 | 7.438 |
| [封浪瓶](../examples/outputs/props/rare/PROP_FLASK_002_v01.png) | `PROP_FLASK_002` | 512 × 512 | 28.79% | 3.02% | 92 | 7.223 |
| [寻港星灯](../examples/outputs/props/epic/PROP_LANTERN_002_v01.png) | `PROP_LANTERN_002` | 1024 × 1024 | 15.37% | 2.05% | 95 | 8.032 |
| 雾门螺钥（本机 12） | `PROP_KEY_002` | 512 × 512 | 18.52% | 1.53% | 95 | 7.283 |
| 满月潮钟（本机 13） | `PROP_BELL_002` | 1024 × 1024 | 31.82% | 2.39% | 95 | 7.835 |

道具统一按 1024 × 1024 生成，依照 [道具表](../examples/props.csv) 规整至各自交付规格。10 张图均有真实透明通道，Alpha 最小值为 0、最大值为 255。没有触发贴边、白边、占比或孤立碎点拒绝规则。白边比是边缘像素中符合疑似白边条件的比例，不代表抠图误差率。

展示优先选 **封浪瓶、闸亭钥匙、拾潮罗盘**。瓶颈和链条之间能看到透明背景，钥匙的三齿与麻绳、罗盘的指针在小尺寸下仍可辨认。寻港星灯更接近单颗星形灯芯，设定中的双环不明显。建议保留寻港星灯、退潮铃和双帆胸针作为材质与造型复核样本。

### 02　SSR 守钟人弥菈

![弥菈角色套图，共六步](phase3a/02_mira.jpg)

| 入选原图 | 步骤 | 交付像素 | 视觉分 | 耗时（秒） |
| --- | --- | ---: | ---: | ---: |
| 头像基准（本机 14） | `portrait` | 896 × 1120 | 97 | 7.487 |
| 日常巡钟服（本机 15） | `full_body` | 768 × 1344 | 97 | 7.437 |
| 正、侧、背三视图（本机 16） | `three_views` | 1536 × 960 | 95 | 10.159 |
| 微笑、惊讶、皱眉（本机 17） | `expressions` | 1344 × 896 | 97 | 8.496 |
| 满月祭礼袍（本机 18） | `outfit` | 832 × 1216 | 95 | 7.367 |
| 角色设定汇总（本机 19） | `contact_sheet` | 1536 × 1024 | 95 | 9.971 |

读取 [角色表](../examples/characters.csv) 首位 SSR。第一步由无参考模板生成头像，后续五步均将同一张合格头像送入 `LoadImage → VAEEncode → ReferenceLatent`，由正向条件引导采样。全身、三视图和换装共用头像，单步偏差不会经连续引用传给下一步。代价是鞋靴、腰带和披肩下部只能靠模型补全，衣饰一致性需要人看图确认。

第二版的发色、披肩、胸针和三种表情可辨认。三视图已从带多余大头像的版本（本机 20）改成三个人物视角。初版汇总（本机 21）只有头像，新版包含全身像，但头像细节比要求多一幅。左眉断痕、胸针的帆形与衣摆纹样还未做到逐张一致。建议优先展示头像、表情和三视图。

### 03　雾港码头

![全景、正打、反打与夜景](phase3a/03_quay.jpg)

| 入选原图 | 资产 ID | 交付像素 | 视觉分 | 耗时（秒） |
| --- | --- | ---: | ---: | ---: |
| 雾港码头全景（本机 22） | `SCENE_QUAY_001` | 1280 × 720 | 95 | 7.335 |
| 沿栈桥望塔（本机 23） | `SCENE_QUAY_002` | 1280 × 720 | 92 | 6.848 |
| 从钟塔回望（本机 24） | `SCENE_QUAY_003` | 1280 × 720 | 92 | 7.349 |
| 夜潮入港（本机 25） | `SCENE_QUAY_004` | 1280 × 720 | 95 | 7.320 |

只选择 [场景表](../examples/scenes.csv) 的 `FOG_QUAY`。正打、反打、夜景均引用同组全景。正打中闸亭在左、白帆在右，反打中二者换边，岸上石阶进入画面。原夜景（本机 26）偏离高机位，修改描述后钟塔回到中央，左右地标更接近全景。栈桥长度、前景屋檐和钟塔形状仍有变化。适合作为美术视角探索，不能据此认定完成几何对齐。

## 04　失败样本与门禁实证

![早期成图与调整后的退潮铃、胸针和表情图](phase3a/04_review.jpg)

| 保留样本 | 实际结果 | 后续复核依据 |
| --- | --- | --- |
| Phase 2 退潮铃（本机 27） | 粗陶画成金属铃，65 分，VLM 拦截 | 本轮强调陶胎和缺口后得 85 分。画面仍有明显金属高光，缺口不够清楚，按材质偏差留样。 |
| Phase 2 双帆胸针（本机 28） | 白瓷饰品偏写实商品摄影，4B 模型打了 92 分，漏检画风 | 本轮绘制感增强，仍为 92 分，双帆合成四角星。需要分别看画风和形状。 |
| 弥菈首版表情第 1 轮（本机 29） | 缺五官与表情，65 分且有硬伤，自动重试 | 同一计划第 2 轮换种子，保留前后两轮证据。 |
| 弥菈首版表情第 2 轮（本机 30） | 仍为剪影，85 分，模型把缺脸放进一般问题，硬伤列表为空，自动放行 | 原始评分（本机 31）显示了评分与画面的矛盾。第二版去除角色导语中的剪影措辞，明示正面缺脸与缺指定表情应否决，表情图得到 97 分。 |

以上样本均无 LoRA。Phase 2 两张原图按字节复制并保留 原始清单字段与文件摘要（本机 32）。首版角色的完整清单（本机 33）、局部改稿前的第二版角色清单（本机 34）和场景清单（本机 35）均保留。构图提示和评分提示有过变化，分数差无法单独归因于某一处修改。

### 双重门禁怎样拦截错误

- 像素检查保留 [原规则](../core/quality_gate.py)。道具可见阈值为 Alpha ≥ 8，前景占比 8%–80%，最大主体边长占画布 55%–95%，贴边即拒绝，疑似白边比超过 18% 或独立碎点超过 4 个时按原规则判断。全幅图核对目标宽高，若带 Alpha 则拒绝完全透明的画面，不套用图标抠图规则。
- [视觉检查](../core/vlm_qc.py)使用主体准确性、风格一致性、构图可读性、完整性和瑕疵控制五维。必须同时满足 `passed == true`、总分 ≥ 85、硬伤列表为空，并通过像素检查。单图评分没有同时读取参考图，不能证明跨图一致性。
- 本轮最终清单没有 `needs_review`。未达标的历史轮次按原始记录保留，达到最大尝试数时取最高分候选待复核的逻辑由离线用例覆盖。

两组额外负面对照均使用真实退潮铃与本机视觉模型，详见对照记录（本机 36）。

| 对照 | 像素检查 | 视觉检查 | 联合决定 |
| --- | --- | --- | --- |
| 合格透明铃图配罗盘说明 | 通过 | 20 分，`wrong subject` | 拦截 |
| 相同铃图的原始 RGB 画面，未提供 Alpha | 缺 Alpha、覆盖率异常、贴边、主体范围异常 | 92 分，通过 | 拦截 |

## 05　编排修复与复现

### 本轮修复

1. [画幅与构图](../orchestrator/layout.py)按步骤设置默认值。`--size` 也对角色、场景生效，或同时传入 `--width` 和 `--height` 覆盖矩形分辨率。图标保留 CSV 指定的交付尺寸。全幅图按实际宽高核验，缩略图等比缩放并补透明留白。
2. [编排器](../orchestrator/runner.py)在首步使用 `--workflow`，衍生步使用 `--ref-workflow`，把已完成且指纹匹配的上游 PNG 注入 `{{reference}}`。上游未通过时记录 `BLOCKED`。本机 17 次带参考图的生成中，每轮记录的 SHA-256 均与上游 PNG 一致。
3. [补缺扫描](../core/gap_scanner.py)同时检查模板、参数、实际 PNG 和引用摘要。本轮只改动三视图、角色汇总与夜景描述时，扫描命中 3 项，重跑只生成这 3 项，另 7 项跳过。再次扫描三个当前批次，剩余项依次为 0、0、0。
4. `comfyui.models.asset_loras` 按 CSV 资产 ID 叠加全局 `loras`。同名覆盖、异名追加、空列表清空，顺序进入计划指纹。[配置示例](../README.md)使用占位名称。双 LoRA 的载入顺序、覆盖和参数绑定只做了离线验证，真机各轮 `loras` 均为空。

### 离线回归

在目标仓库执行 `python -m pytest -q -p no:cacheprovider tests/`，结果为 **184 项通过，0 失败**。原有 149 项未改动，新增 35 项，覆盖 [画幅、图结构和配置](../tests/test_phase3a_workflows.py) 以及 [上游阻断、断点续跑与引用失效](../tests/test_phase3a_runner.py)。这些用例使用 CPU、合成图与模拟后端。上文的耗时、成图和评分全部来自独立的本机实跑。

### 本机命令

在项目根目录使用已安装依赖的 Python。校验和扫描可离线执行。需要重新生成时启动本机 ComfyUI，核对 `config.yaml` 的本地服务地址与模型名，将对应命令的 `scan` 改为 `run`。使用相同参数会跳过已有合格项。独立复现时请另取批次 ID，保留验收证据。

```powershell
Get-ChildItem workflows -Filter '*_api.json' | ForEach-Object { python -m orchestrator validate --workflow $_.FullName }
python -m orchestrator scan --csv examples/props.csv --workflow workflows/01_prop_icon_batch_api.json --size 1024 --run-id p3a_props --stage final --qc local_vlm --keep-attempts
python -m orchestrator scan --csv examples/characters.csv --limit 1 --workflow workflows/00_full_frame_base_api.json --ref-workflow workflows/02_character_consistency_api.json --run-id p3a_mira_v2 --stage final --qc local_vlm --keep-attempts
python -m orchestrator scan --csv examples/scenes.csv --location-group FOG_QUAY --workflow workflows/00_full_frame_base_api.json --ref-workflow workflows/03_scene_multiview_api.json --run-id p3a_quay --stage final --qc local_vlm --keep-attempts
```

四个模板均通过 `orchestrator validate`，未带画布坐标。归档目录 `outputs/<run_id>/attempts/<asset_id>/<plan_signature>/` 内的 PNG 和 JSON 一一对应。JSON 记录实际种子、最终提示词、模型、耗时、检查结果与参考摘要。批次清单指向所选版本，旧图保留在原路径。

**本轮停在 Phase 3A。** Phase 2 已本地提交为 `0c61cdc`。本轮修改保持未暂存、未提交，Git 远端为 0。配置、原始成图和评分明细受忽略规则保护，文末索引中的原图需在本机查看。未下载其他权重，未训练 LoRA、未开发前端、未推送。

## 本机验收文件索引

以下路径相对于本报告。相同批次名下的历史版本和评分需要保留原验收目录才能逐字节核对。

| 编号 | 内容 | 相对路径 |
| ---: | --- | --- |
| 1 | 逐轮索引 | `../outputs/p3a_evidence/attempt_index.json` |
| 2 | 道具 | `../outputs/p3a_props/manifest.json` |
| 3 | 弥菈第二版 | `../outputs/p3a_mira_v2/manifest.json` |
| 4 | 雾港码头 | `../outputs/p3a_quay/manifest.json` |
| 5 | 1024 × 1024 遮罩 | `../outputs/p3a_evidence/bell_mask.png` |
| 6 | 原始 RGBA | `../outputs/p3a_props/raw/` |
| 7 | 逐图检查记录 | `../outputs/p3a_evidence/mattes.json` |
| 8 | 退潮铃 | `../outputs/p3a_props/props/common/PROP_BELL_001_v01.png` |
| 9 | 海萤瓶 | `../outputs/p3a_props/props/common/PROP_FLASK_001_v01.png` |
| 10 | 芦芯灯 | `../outputs/p3a_props/props/uncommon/PROP_LANTERN_001_v01.png` |
| 11 | 双帆胸针 | `../outputs/p3a_props/props/rare/PROP_BROOCH_001_v01.png` |
| 12 | 雾门螺钥 | `../outputs/p3a_props/props/uncommon/PROP_KEY_002_v01.png` |
| 13 | 满月潮钟 | `../outputs/p3a_props/props/epic/PROP_BELL_002_v01.png` |
| 14 | 头像基准 | `../outputs/p3a_mira_v2/characters/SSR/CHAR_MIRA_001__portrait_v01.png` |
| 15 | 日常巡钟服 | `../outputs/p3a_mira_v2/characters/SSR/CHAR_MIRA_001__full_body_v01.png` |
| 16 | 正、侧、背三视图 | `../outputs/p3a_mira_v2/characters/SSR/CHAR_MIRA_001__three_views_v02.png` |
| 17 | 微笑、惊讶、皱眉 | `../outputs/p3a_mira_v2/characters/SSR/CHAR_MIRA_001__expressions_v01.png` |
| 18 | 满月祭礼袍 | `../outputs/p3a_mira_v2/characters/SSR/CHAR_MIRA_001__outfit_v01.png` |
| 19 | 角色设定汇总 | `../outputs/p3a_mira_v2/characters/SSR/CHAR_MIRA_001__contact_sheet_v02.png` |
| 20 | 带多余大头像的版本 | `../outputs/p3a_mira_v2/characters/SSR/CHAR_MIRA_001__three_views_v01.png` |
| 21 | 初版汇总 | `../outputs/p3a_mira_v2/characters/SSR/CHAR_MIRA_001__contact_sheet_v01.png` |
| 22 | 雾港码头全景 | `../outputs/p3a_quay/scenes/FOG_QUAY/SCENE_QUAY_001_v01.png` |
| 23 | 沿栈桥望塔 | `../outputs/p3a_quay/scenes/FOG_QUAY/SCENE_QUAY_002_v01.png` |
| 24 | 从钟塔回望 | `../outputs/p3a_quay/scenes/FOG_QUAY/SCENE_QUAY_003_v01.png` |
| 25 | 夜潮入港 | `../outputs/p3a_quay/scenes/FOG_QUAY/SCENE_QUAY_004_v02.png` |
| 26 | 原夜景 | `../outputs/p3a_quay/scenes/FOG_QUAY/SCENE_QUAY_004_v01.png` |
| 27 | Phase 2 退潮铃 | `../outputs/p3a_evidence/phase2/PROP_BELL_001_v01.png` |
| 28 | Phase 2 双帆胸针 | `../outputs/p3a_evidence/phase2/PROP_BROOCH_001_v01.png` |
| 29 | 弥菈首版表情第 1 轮 | `../outputs/p3a_mira/characters/SSR/CHAR_MIRA_001__expressions_v01.png` |
| 30 | 弥菈首版表情第 2 轮 | `../outputs/p3a_mira/characters/SSR/CHAR_MIRA_001__expressions_v02.png` |
| 31 | 原始评分 | `../outputs/p3a_mira/attempts/CHAR_MIRA_001__expressions/a16790ce86ec2b4f/02.json` |
| 32 | 原始清单字段与文件摘要 | `../outputs/p3a_evidence/phase2/records.json` |
| 33 | 完整清单 | `../outputs/p3a_mira/manifest.json` |
| 34 | 第二版角色清单 | `../outputs/p3a_mira_v2/before_refinement.json` |
| 35 | 场景清单 | `../outputs/p3a_quay/before_refinement.json` |
| 36 | 对照记录 | `../outputs/p3a_evidence/gate_controls.json` |
