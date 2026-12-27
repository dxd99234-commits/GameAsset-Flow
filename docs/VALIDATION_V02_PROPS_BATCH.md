# v0.2 · 道具画布导表批量生产验收

**通过。** 在同一台 RTX 5090 上连续提交三次，依次生成 **3 件、0 件、1 件**。最终一份清单包含 4 件道具，4 张透明成品和 8 张缩略图。第二次提交没有改写任何成品、缩略图或清单。离线测试 **229/229** 通过。

## 打开画布

1. 在已加载本项目自定义节点的本机 ComfyUI 中打开 `GameAsset_Props_CSV一键批量生产.json`。已在运行的旧进程需要先重启一次，使第 5 个节点生效。
2. 左侧「道具导表」已经选好 `examples/props.csv`。保留 `start_row=1`、`limit=3`、`base_seed=42`、`use_art_notes=true` 和 `skip_completed=true`，点一次「运行」。预览依次展示退潮铃、海萤瓶、拾潮罗盘。右侧列出本轮归档路径。
3. 原样再运行一次，左侧会显示「待生成 0 件，无需执行」。把 `limit` 改为 4 再运行，只补芦芯灯。改成 0 会选到表尾。先按行选取，再跳过已完成项。表头不计入行号。
4. 快速试表时，将含表头的多行 CSV 粘入 `csv_text`。清空文本后恢复读文件。若要保留现有批次并另做一组，修改导表节点的 `run_id`。关闭 `skip_completed` 会强制重算选中的行。

| 用途 | 本机位置 |
| --- | --- |
| 唯一新增的前端画布 | `<COMFYUI_ROOT>/user/default/workflows/GameAsset_Props_CSV一键批量生产.json` |
| 默认批次，未被验收占用 | `<COMFYUI_ROOT>/output/GameAsset-Flow/canvas_props_batch/` |
| 三轮实测清单 | `<COMFYUI_ROOT>/output/GameAsset-Flow/v02_canvas_props_smoke/manifest.json` |
| 独立验收记录 | `<COMFYUI_ROOT>/output/GameAsset-Flow/_validation/v02_canvas_props_smoke/` |

以上为本机默认输出目录。自定义输出根目录时，插件跟随 ComfyUI 的实际设置。验收记录包含 `round_1.json`、`round_2.json`、`round_3.json` 和 `round_1_canvas.png`。截图来自首轮真实执行历史的前端回看。画布及验收图片均保存在仓库外。

## 三轮真机结果

本机 ComfyUI 0.46.0，前端 1.59.15，NVIDIA GeForce RTX 5090。启动独立的离线进程，用本机前端载入已安装画布的同一份 JSON，核对 5 个分组、20 个执行节点、1 个说明节点和 26 条连线。通过 `graphToPrompt()` 编译执行图，首轮只改导表节点的 `run_id`。三轮分别提交一次 `/prompt`，在同一进程内通过 WebSocket 和 `/history` 取证，保留正常缓存。

| 轮次 | 选取行 | 实际生成 | 采样进度 | 新增 PNG | 清单条数 | 主机执行耗时 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 1–3 | 退潮铃、海萤瓶、拾潮罗盘 | 3 × 8 步 | 9 | 3 | 21.250 秒 | success |
| 2 | 1–3 | 无 | 0 步 | 0 | 3 | 0.031 秒 | success |
| 3 | 1–4 | 芦芯灯 | 1 × 8 步 | 3 | 4 | 7.457 秒 | success |

耗时按主机历史中 `execution_start` 至 `execution_success` 的毫秒时间戳计算。三轮从提交到客户端取回结果分别用时 21.401、0.036、7.662 秒，仅记录本次环境。

- 第 1 轮任务号为 `90b8aa47-adf4-4581-b3ca-e3a28e78d2df`。
- 第 2 轮任务号为 `320280af-2889-4f91-b256-069a6c0fe305`。
- 第 3 轮任务号为 `0be4c1d0-8db7-48e8-ab87-da9188567f94`。

### 道具与文件核验

以下路径均相对实测清单所在目录，顺序与原表一致。每件另有同稀有度目录下的 `_thumb64/` 和 `_thumb128/` 缩略图。

| 道具 | 资产 ID | 成品尺寸 | 种子 | 前景占比 | 成品 PNG |
| --- | --- | --- | --- | --- | --- |
| 退潮铃 | `PROP_BELL_001` | 256 × 256 | 1820663897 | 33.24% | `props/common/PROP_BELL_001_v01.png` |
| 海萤瓶 | `PROP_FLASK_001` | 256 × 256 | 3724478536 | 28.27% | `props/common/PROP_FLASK_001_v01.png` |
| 拾潮罗盘 | `PROP_COMPASS_001` | 512 × 512 | 2768456887 | 39.53% | `props/uncommon/PROP_COMPASS_001_v01.png` |
| 芦芯灯 | `PROP_LANTERN_001` | 512 × 512 | 2504385972 | 18.03% | `props/uncommon/PROP_LANTERN_001_v01.png` |

- 12 张 PNG 均可完整解码，尺寸匹配，RGBA 的透明度范围均为 0–255。逐张比对资产 ID、计划指纹和来源信息。4 张成品与透明预览的 RGBA 像素逐字节一致。
- 4 件均为 `completed`。从磁盘重新执行像素检查，结果与清单一致，未触发白边、占比、贴边、碎点或尺寸错误。未下调任何门槛。
- 第 2 轮将 3 张成品、6 张缩略图和清单逐个与第 1 轮比对。**10/10 份文件 SHA-256 和 `mtime_ns` 均未变化**。第 3 轮前 9 张图仍无变化，原 3 条记录内容一致，仅增补芦芯灯的 3 张图并更新清单。各轮 JSON 的 `files` 保留完整哈希、修改时间与字节数。
- 前两轮清单 SHA-256 均为 `177333aed20d0986f350af54e47d87df786989ab9631318088086c73e550f662`，第 3 轮为 `f70b4434701463c6ba8be119b07b8811b07596ecc35dff35fbe8c4ea5f5a4b54`。
- 画布 SHA-256 为 `60c299192f60634a0eb9b5a69059209d8b2d4a4c6ff8295fa113b2a692eeff7c`。

**美术复核**　退潮铃已收到粗陶材质与蓝绳描述，成图高光仍偏金属。此画布只执行像素检查，Qwen3-VL 用于文本编码，没有接入视觉评分。材质、造型与设定的一致性需要另行确认。

## 运行约定与边界

- `core/prop_batch.py` 新增冻结的 `PropSpec` 与 `load_props`。仅接受项目根目录内的相对 CSV 文件，拒绝绝对路径、上级目录和越界链接。支持 UTF-8 BOM、引号与多行字段。表头与 `examples/props.csv` 相同，资产 ID 在表内唯一，同一批次采用同一风格版本。
- 按资产 ID 读取 `config.yaml` 的 `art_notes`，缺少该文件时回退至 `config.example.yaml`。补充指导与原描述共同进入风格护栏。每行种子沿用 CLI 首轮公式 `(base_seed + int(digest(asset_id)[:8], 16)) % 2**53`，换行序或扩大选取范围不影响原行。
- 跳过条件包括同批次、规格与有效描述的指纹匹配、已完成、像素检查通过，以及主图和两档缩略图的 PNG 校验、元数据与尺寸均有效。名称、类别、稀有度、目标尺寸、说明、指导或种子变化会触发对应行重算。手动更换模型、采样设置或整套风格时，请更换 `run_id`。行指纹不追踪整张画布的改动。
- 新节点 `GameAssetCsvBatchLoader` 输出三组对齐列表 `asset_spec`、`seed`、`summary`。导表节点每次重新检查磁盘。主规格连接风格护栏、规格化、质检、归档这 4 个节点。接线后按行覆盖对应字段，界面仍会显示手动默认值。若来源 JSON 已明确给出 `seed`，则保留其值。
- 生成链采用现有 Krea 2 Turbo、Qwen3-VL 编码器、Qwen-Image VAE、BiRefNet。每件独立采样 1024 × 1024，8 步、CFG 1、Euler、simple，前景遮罩采用 `foreground`，主体比例 0.78，透明度阈值 8。仅导表放大时复用编排器的平滑插值，消除合成图放大至 1024 时出现的边缘碎点。手动模式仍使用原插值。真机本轮覆盖 256 和 512，1024 交付尺寸由离线混合列表测试覆盖。
- **空队列**　在 0.46.0 的原生映射函数中，裸空列表与非空手动参数共同展开会触发 `IndexError`。改为让规格和种子各返回一个 `ExecutionBlocker(None)`，摘要单独输出 0 件。第 2 轮虽有节点调度事件，采样进度、预览图与导出结果均为零，主机报告成功。

## 离线回归和变更范围

| 核验项 | 结果 |
| --- | --- |
| 原有测试单独运行 | 189/189 通过。更新原注册表断言以包含第 5 个节点，保留原四节点的顺序和手动模式检查 |
| 新增回归 | 38 项导表核心测试和 2 项 V3 适配测试通过，含路径、粘贴优先、切片、换种子、指导变化、损坏文件、混合尺寸、空批次和显式种子 |
| 完整 pytest | 229/229 通过，0 失败，0 跳过 |
| 真机 CPU 单图兼容性 | 5 个 V3 节点注册成功，原四节点手动图不接规格线，512 成品和 64、128 缩略图均通过 |
| 仓库 API 工作流 | 4/4 通过 `orchestrator validate`，文件逐一比对未变 |

在 `<PROJECT_ROOT>` 下使用对应环境复查。单图检查的工作目录应与生产批次分开。

```text
<PROJECT_PYTHON> -m pytest -q
<COMFYUI_PYTHON> tests/comfy_smoke.py --comfy-root <COMFYUI_ROOT> --work-dir <TEST_ROOT>/single-check
<PROJECT_PYTHON> -m orchestrator validate --workflow workflows/00_full_frame_base_api.json
<PROJECT_PYTHON> -m orchestrator validate --workflow workflows/01_prop_icon_batch_api.json
<PROJECT_PYTHON> -m orchestrator validate --workflow workflows/02_character_consistency_api.json
<PROJECT_PYTHON> -m orchestrator validate --workflow workflows/03_scene_multiview_api.json
```

**新增**　`core/prop_batch.py`、`tests/test_core_prop_batch.py`、本报告及本机用户画布。

**更新**　`custom_nodes/comfyui_game_asset_nodes/` 下的 `__init__.py`、`nodes.py` 和 `requirements.txt`，以及 `tests/test_nodes_v3.py`、`tests/comfy_smoke.py`。插件声明读取指导所需的 PyYAML，本机已有依赖。

与本轮开始时的字节哈希比对，Phase 0、1、2、3A、FINAL 五份历史报告、Phase 5 发布包、原有 5 份本机画布、配置和仓库 API 工作流均未变化。没有下载模型、训练 LoRA、改动角色或场景流程。Git 远端为 0，未暂存、未提交、未推送。停在道具批量功能审查点。
