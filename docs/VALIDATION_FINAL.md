# GameAsset-Flow v0.2 · 发布与合规审计

**本机交付完成，尚未公开。** 公开时仅使用干净压缩包。旧仓库含有脱敏前的提交历史，禁止直接推送。

[项目首页](../README.md) · [画布指南](../workflows/canvas/README.md) · [离线试玩](../examples/playtest/fog_quay_playtest.html) · [作品集底稿](PART02_PORTFOLIO_DATA.md) · [三分钟演示](DEMO_SCRIPT.md)

## 发布文件与核验方法

发布文件为 `GameAsset-Flow-v0.2-release.zip`。本机交付位置为 `<PROJECT_ROOT>/outputs/release/`，解压后使用顶层 `GameAsset-Flow/` 目录。项目元数据及锁文件中的虚拟项目均为 `0.2.0`，未调整依赖版本。

ZIP 文件的 SHA-256 为 `44f3b83a04489901ba69d278b56896808f46e05524bae659161b4a14e98bf616`。

压缩包与同名 `.sha256` 校验文件分开交付。校验值按最终 ZIP 全部字节计算，写入包内会再次改变摘要。可在交付文件所在目录下运行以下 PowerShell 核验命令。

```powershell
$archive = 'GameAsset-Flow-v0.2-release.zip'
$expected = ((Get-Content -LiteralPath ($archive + '.sha256') -Raw).Trim() -split '\s+')[0]
$actual = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash
if ($actual -ne $expected) { throw 'Archive checksum mismatch' }
$actual
```

| 核验范围 | 文件数 | 未压缩字节 | Markdown | 相对链接检查 | 规则命中 |
|---|---:|---:|---:|---:|---:|
| 本机 Git 已跟踪与未忽略文件 | 146 | 47,945,363 | 15 | 309 个，失效 0 | 0 |
| 最终 ZIP 解压目录 | 146 | 47,944,424 | 15 | 309 个，失效 0 | 0 |

两个范围的最大文件均为 [雾港试走 GIF](v02_scene_2d_side/04_playtest_walk.gif)，共 **4,846,625 字节**。按 1 MB = 1,000,000 字节统计，没有文件超过 5 MB。固定清单以文件内容字节数计，目录项、磁盘簇占用、压缩包本身和本机忽略项另计。

### 两份文件清单的区别

- 原仓库保留 4 件精选道具和对应的两档缩略图、清单。发布时只移动这 13 个样例文件到 `examples/samples/`，同步替换包内文档链接与命令路径，移除压缩包内忽略文件中旧样例目录的特例。随包[样例清单](../examples/outputs/manifest.json)的内部相对路径仍可直接解析。
- 本机历史 4 份 Phase 报告、6 份 v0.2 专项报告按原文件保留。历史报告内的原批次号、旧画布名、节点数量、性能数据只描述当时运行。位置以 [01–06 发布指南](../workflows/canvas/README.md)为准。
- 压缩包中没有 Git 历史、环境目录、缓存、运行输出目录、配置私件、密钥文件、模型权重或其他压缩包。只有配置示例。未添加 LICENSE。
- 原本机高清试走仍随已验收的关卡成品保留。仓库仅替换展示副本，不改变源级骨骼、舞台层或自动试走轨迹。

## 代码、宿主与画布验证

| 检查 | 结果与实测范围 |
|---|---|
| Python 3.13.18，CPU | 本机 **428/428**，解压后 **428/428**。关闭 GPU 可见性、pytest 插件自动发现及缓存写入，限制 Python 外部联网。核心模块静态导入检查未发现 ComfyUI 或 Torch 依赖。 |
| 独立环境 | 单独建立 Python 环境，复用本机已安装的 25 个依赖包，依赖兼容性检查通过。按锁文件离线核对版本。清除项目环境变量并检查 `core`、`orchestrator` 的实际导入文件位于解压目录内。未测试新机器首次联网安装。 |
| ComfyUI 0.46.0 | CPU 模式实际注册 **10 个 V3 节点**。用合成 RGBA 图跑通单图处理与清单回读，得到 512 / 64 / 128 px 三种尺寸。脚本见 [comfy_smoke.py](../tests/comfy_smoke.py)。 |
| API 模板 | [00 首步](../workflows/00_full_frame_base_api.json)、[01 道具](../workflows/01_prop_icon_batch_api.json)、[02 角色](../workflows/02_character_consistency_api.json)、[03 场景](../workflows/03_scene_multiview_api.json) 均通过 `orchestrator validate`。与收口前 SHA-256 相同。 |
| 可视画布 | 6/6 通过 JSON 与连线检查。前端 1.59.15 载入、编译为 API 图后，ComfyUI CPU 宿主对 6 份提示图完成参数校验，识别 30 个输出节点。03、04 在校验时提供本机参考图。 |
| 运行清单 | `orchestrator report` 成功解析 4/4 件样例，平均 7.46 秒，逐件复核主图、64 与 128 px 缩略图可达。此为 [Phase 3A](VALIDATION_PHASE_3A.md) 的精选子集，区别于[道具画布三轮试验](VALIDATION_V02_PROPS_BATCH.md)。 |
| 离线扫描 | 解压目录无私有配置，读取 `config.example.yaml`。空批次 `orchestrator scan` 得到 10 项计划和 10 项待办，没有发出生成请求。 |
| 完整性 | 检查归档路径、大小写重复、压缩流 CRC、解压后的逐文件 SHA-256。测试前后再次逐文件比对，发布内容未被改写。 |

### 六份画布的实际连线

| 发布副本 | 执行节点 | 连接 | 输出节点 | 输入约定 |
|---|---:|---:|---:|---|
| [01 道具导表](../workflows/canvas/01_props_csv_batch.json) | 20 | 26 | 6 | 默认读取前三行 |
| [02 角色骨骼](../workflows/canvas/02_character_2d_rig_12parts.json) | 20 | 24 | 7 | 默认朝右，双脚独立 |
| [03 建模三视图](../workflows/canvas/03_character_3d_turnaround.json) | 19 | 21 | 3 | 选择正面全身 A-Pose |
| [04 角色拆层对照](../workflows/canvas/04_character_qwen_layered_eval.json) | 19 | 24 | 1 | 选择右向透明稿 |
| [05 雾港关卡](../workflows/canvas/05_scene_2d_side_parallax.json) | 50 | 89 | 10 | 默认静态。粘贴 02 的导出目录后联动试走 |
| [06 场景拆层对照](../workflows/canvas/06_scene_qwen_layered_eval.json) | 28 | 36 | 3 | 先按表生成整图，再拆分 |
| **合计** | **156** | **220** | **30** | 另有 10 个注释节点 |

端口类型、连线双向回指、依赖无环、必填项、44 个分组及 546 个转接点均已核对。打包阶段验证宿主、编译与输入，未重新跑扩散生成。真实图像和耗时取自[角色](VALIDATION_V02_CHARACTER_ANKLE.md)、[场景](VALIDATION_V02_SCENE_2D_SIDE.md)等专项记录。

## 首页与离线试玩

| 展示文件 | 字节 | 核验 |
|---|---:|---|
| [v0.2 总览](hero_v02_overview.jpg) | 789,644 | 同批道具、弥菈骨骼与等高参考，雾港采用验收轨迹中的实际姿态 |
| [CSV 图标板](v02_props_csv.jpg) | 496,561 | 4 张透明主图及原始 64 px 缩略图，像素指标读取对应清单 |
| [首页动图](v02_scene_2d_side/04_playtest_walk_web.gif) | 3,848,012 | 720 × 520，32 帧循环 |
| [报告动图](v02_scene_2d_side/04_playtest_walk.gif) | 4,846,625 | 864 × 624，32 帧循环 |
| [单文件试玩](../examples/playtest/fog_quay_playtest.html) | 3,283,201 | 4 层场景和 8 个步态内嵌 WebP，断网可打开 |

两个 GIF 均保留 32 个不同画面，每帧 100 ms。HTML 的 4 个场景层逐像素无损，8 个角色姿态采用高质量有损颜色编码，12 张图的 Alpha 全部逐像素一致。图片就绪即绘制首帧，在 Chrome 本地文件模式核对 1366 × 768 首屏。另在 V8 环境用模拟界面事件执行实际脚本，核对 8 个方向键位、两种宽度的拖动、行走带开关、重置以及自动试走的 32/32 帧位置、相机、步态与绘制次序。未把事件模拟计为人工操作。页面内容安全策略的脚本、样式摘要通过核对，外部连接已禁用。

## 解压复测命令

在解压后的项目根目录，使用已备齐依赖的 Python 环境。首次准备可参照[首页](../README.md)。

```powershell
python -B -X utf8 -m pytest -q -p no:cacheprovider
python -B -X utf8 -m orchestrator report --manifest examples/outputs/manifest.json
Get-ChildItem -LiteralPath workflows -Filter '*_api.json' | ForEach-Object {
    python -B -X utf8 -m orchestrator validate --workflow $_.FullName
}
python -B -X utf8 -m orchestrator scan --csv examples/props.csv --workflow workflows/01_prop_icon_batch_api.json --run-id demo_props --size 1024 --stage final --backend comfyui_local --qc local_vlm --keep-attempts
```

离线测试关键输出节选如下。具体耗时会随机器和缓存状态变化。

```text
428 passed
清单条目 4
成品通过率 4/4（100.0%）
Valid ComfyUI API workflow
```

## 脱敏与发布前最后确认清单

扫描覆盖可追踪文件名、文本、解析后的 JSON、图片元数据和 HTML 内嵌图，检查本机盘符、用户路径、私密目录、前公司标识、常见令牌与密钥模式、内网地址和权重文件。按相对路径、大小写及目标存在性核对 Markdown 链接。结果为 **0 个匹配项、0 个失效相对链接**。范围不含本机被忽略的工作环境和历史对象，外部网站可用性不计入相对链接统计。

- [x] `core/`、`orchestrator/`、`custom_nodes/`、`tests/` 及原 API 模板保持原样。本轮未下载模型。列出的 8 个模型哈希来自本地文件，详见[模型表](../README.md)。
- [x] 保留 `outputs/release/GameAsset-Flow-Phase5.zip`。SHA-256 为 `4e26a25eda96f8beef5addb1696867f8f3d6f25d1c2c3dba4c5b0d419e9dcfb6`。
- [x] 本机 0 remote。未暂存、未提交、未改写历史、未推送。
- [ ] **严禁直接推送含历史提交 `7c9c022` 的旧 `.git`。** 该历史含脱敏前的环境记录。请只解压已核验的 v0.2 ZIP，在旧仓库之外新建干净仓库，不复制旧 Git 历史。
- [ ] 由项目所有者亲自选定并添加 `LICENSE`，明确代码与示例美术素材的使用范围，复核模型及素材的再分发条件。
- [ ] 由项目所有者确认仓库可见性和首次提交文件清单，再手动发布。公开前不带入私人配置、权重或本机输出。
