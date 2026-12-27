# GameAsset-Flow · Phase 2 验收记录

> **历史实测记录**　下文标为「本机」的素材仅在原验收目录或本机复现后可见。文末列出原始相对路径。仓库随附[四件透明样例](../examples/outputs/manifest.json)和[道具成图预览](phase3a/01_props.jpg)。

**2026-12-16　|　雾钟群岛　|　本地生成、续跑与视觉质检**

本轮按无抠图权重时的验收范围，跑通了本地生图、定向中断、断点续跑和视觉评分。**6 件道具均已生成，5 件通过视觉评分，0 件达到透明图标交付要求。** 另用 1 张已有透明通道的测试图验证了像素与视觉双重检查，成功归档。

| 验收项 | 结果 |
| --- | --- |
| 离线测试 | 149 项全通过，含原有 101 项和新增 48 项。项目虚拟环境的 25 个已安装依赖通过一致性检查 |
| 本机视觉评分 | 同一张铃铛 3 次正向测试均输出完整五维 JSON，错图对照触发否决 |
| 实际生图 | ComfyUI 0.46.0、RTX 5090、Krea 2 Turbo FP8，首批 6 件，1024 × 1024 RGB。未启用 LoRA |
| 中断与恢复 | 第 3 件采样时中断。保留前 2 件，恢复后只执行其余 4 件。再运行一次跳过全部 6 件 |
| 交付边界 | `<COMFYUI_ROOT>/models/background_removal/` 未发现可用权重。没有下载模型、训练 LoRA 或执行云端请求 |
| Git | Phase 1 已单独提交为 `f34ab18`。Phase 2 留在工作区，未暂存、未提交。远端数量为 0 |

## 01 · 先验证模型是否真的看图

在只监听本机回环地址的临时 ComfyUI 上，使用 `qwen3vl_4b_fp8_scaled.safetensors`、`CLIPLoader` 的 `krea2` 模式和 `TextGenerateV2`。通过 `images.image1` 输入 Phase 1 的退潮铃（本机 1）。模型未收到物体名称时，仍能描述铃铛、橙金与青绿色和中央菱形装饰。

| 提示条件 | 实测总分 | 判断 |
| --- | --- | --- |
| 给出带数字的示例 JSON | 88、88、88 | 五维分数也逐项照抄。舍弃该模板及这 3 次评分 |
| 移除数字示例，目标设为奇幻铃铛 | 95、95、95 | 三次都返回有效结构。五维分数均为 90、95、90、95、100 |
| 同图改要求绿色液体玻璃瓶 | 0 | 返回 `passed=false` 和 `wrong subject`，判定未通过 |

五个维度依次为主体准确性、风格一致性、构图可读性、完整性、瑕疵控制。该测试验证单图重复性和一次错图拦截，不能据此推断全品类准确率。查看 7 次原始返回（本机 2）

## 02 · 原图结果与质量判断

下表使用 [道具表](../examples/props.csv) 的前 6 项，原图路径见文末本机索引。默认通过条件为模型明确通过、总分至少 85 且硬伤列表为空。成品还须通过像素规则。

| 预览 | 原图 | 视觉分 | 视觉判定 |
| --- | --- | ---: | --- |
| 缩略图（本机 3） | 退潮铃（本机 4） | 65 | 未通过，模型识别为金属铃，目标为陶铃 |
| 缩略图（本机 5） | 海萤瓶（本机 6） | 92 | 通过 |
| 缩略图（本机 7） | 拾潮罗盘（本机 8） | 92 | 通过 |
| 缩略图（本机 9） | 芦芯灯（本机 10） | 95 | 通过 |
| 缩略图（本机 11） | 闸亭钥匙（本机 12） | 92 | 通过 |
| 缩略图（本机 13） | 双帆胸针（本机 14） | 92 | 通过 |

生成清单（本机 15） · 批次统计（本机 16） · [当前版道具工作流](../workflows/01_prop_icon_batch_api.json)（Phase 2 原模板见该阶段提交）

**为什么原图全部保留为待复核。** 当时的模板输出 RGB，未完成抠图和目标尺寸归一化。生成阶段用单独的签名与文件哈希记录进度，清单仍标记 `needs_review`。例如，海萤瓶视觉分为 92，仍缺少透明通道。退潮铃还有材质不符的问题，后续需要单独返工。入选的 6 次生图与评分平均耗时为 8.25 秒，不含中断的未完成尝试。

**独立验证成品路径。** [透明图回读工作流](../tests/fixtures/phase2_rgba.json) 将已有的透明测试图上传至 ComfyUI，合并 RGB 和遮罩后回读，由核心完成规格检查和本地视觉评分。该图在单独的测试描述下得分 92，像素检查通过，1 次归档为 `completed`。此项复用了现有透明图，不计入上表的 Krea 生图结果。测试清单（本机 17） · 归档图（本机 18）

## 03 · 中断与断点补缺

1. 在第三件拾潮罗盘的采样进度到达时，测试进程触发 SIGINT。客户端用当前任务号请求取消，服务端记录 `Processing interrupted`，命令退出码为 130。
2. 扫描发现缺少罗盘、芦芯灯、钥匙、胸针。重启时跳过已保存的退潮铃和海萤瓶。对比恢复前后，前两条记录完全一致，2 张原图和 4 张缩略图的 SHA-256 与修改时间都未变化。
3. 续跑后，生图阶段扫描结果为空。成品扫描仍会指出未达标的项目。损坏或缺失的图片、缩略图、错误指纹和过期的生成凭据也会触发补缺。

中断时清单（本机 19） · 续跑比对记录（本机 20）

## 04 · 核心规则与离线验证

| 模块 | 行为及验证边界 |
| --- | --- |
| [角色分级](../core/tiering.py) | SSR、SR、R 和群体分开规划。上限只允许降档。现有 5 条角色记录展开为 11 个步骤，场景表有 2 组共 8 个镜头 |
| [计划指纹](../core/plan_signature.py) | 规范化 JSON 后计算 SHA-256，取前 16 位。覆盖策划行、步骤、提示词、风格、工作流内容、模型标识、LoRA 顺序与权重、种子、尺寸、质检设置和参考图摘要。模型按配置名识别，不读取大权重做全量散列 |
| [补缺扫描](../core/gap_scanner.py) | 比对清单、计划签名、实际 PNG 和内嵌来源信息。生图模式额外核对原图哈希。只读扫描不会创建批次 |
| [视觉规则](../core/vlm_qc.py) | 支持围栏 JSON、前后解释及尾逗号。拒绝缺维度、错误类型、重复字段和破损响应。合格候选优先，连续 5 轮未过则保留最高分，进入人工复核 |
| [归档](../core/manifest_store.py) | 道具沿用原有路径，角色按档位、场景按地点分组。每轮保存最佳结果和真实尝试次数。中断后继续未用完的预算，同一计划不会开启第 6 次尝试 |
| [本机适配](../orchestrator/backends/comfyui_backend.py) | 实测上传、HTTP 提交、WebSocket 进度、历史查询、图像回读及定向取消。离线替身还覆盖断线回查、超时、错误返回 |
| [对照接口](../orchestrator/backends/cloud_backend.py) | 可选生成与 OpenAI-compatible 视觉接口仅用离线替身测试。默认禁用，环境变量配置方法见 README |

一次离线回归发现，256 像素图标放大后，Lanczos 会在轮廓外产生较淡的孤点。编排器仅在自动放大时改用双三次插值，保留 Phase 1 节点默认行为和原有质检阈值。

## 05 · 复现与文件清单

从 `<PROJECT_ROOT>` 执行。项目配置里的本地地址需与当前 ComfyUI 端口一致。临时验收实例已关闭，所有正式产物保存在 Git 忽略的 `outputs/` 中。下方使用新批次名以保留本次记录。

```powershell
& '<UV_BIN>' sync --locked --group dev
$python = '.\.venv\Scripts\python.exe'
& $python -m pytest -q tests/
& $python -m orchestrator validate --workflow workflows/01_prop_icon_batch_api.json
$batch = @('--csv','examples/props.csv','--run-id','repro6','--stage','generate','--limit','6','--size','1024','--qc','local_vlm')
& $python -m orchestrator scan @batch
& $python -m orchestrator run @batch --verbose
# 第三件采样时按 Ctrl+C，再依次扫描、续跑和统计
& $python -m orchestrator scan @batch
& $python -m orchestrator run @batch
& $python -m orchestrator report --manifest outputs/repro6/manifest.json --out outputs/repro6/report.md
& $python -m orchestrator run --csv tests/fixtures/phase2_bell.csv --workflow tests/fixtures/phase2_rgba.json --run-id repro_rgba --reference outputs/phase1-smoke/output/GameAsset-Flow/phase1_bell/props/common/PROP_BELL_001_v01.png --qc local_vlm
```

本次终端结果摘录如下。

```text
149 passed in 6.01s
All installed packages are compatible
Valid ComfyUI API workflow
return 130 saved 2 sent True
SKIP PROP_BELL_001
SKIP PROP_FLASK_001
SAVED TEST_BELL_001 completed attempts=1
{"stage":"generate","planned":6,"pending":{}}
{"stage":"final","planned":1,"pending":{}}
```

- 核心新增分级、指纹、补缺、视觉质检四个模块，扩展清单归档、图像规格化与质量检查。
- 新增 [CLI](../orchestrator/cli.py)、[运行器](../orchestrator/runner.py)、[工作流校验与注入](../orchestrator/workflow.py)、[执行后端](../orchestrator/backends/) 及包入口。新增最小道具工作流和两份透明图测试输入。
- 补齐 [插件依赖](../custom_nodes/comfyui_game_asset_nodes/requirements.txt) 和节点分组参数，更新项目依赖、锁文件、示例配置与 [README](../README.md)。[测试目录](../tests/) 新增三组 Phase 2 测试。原有两份阶段报告未改动。

**阶段门禁**　当前停在 Phase 2。后续需另行确认抠图权重与真实透明成品验证。角色和场景目前已验证规划与归档，尚未实测专属出图工作流。

## 本机验收文件索引

以下路径相对于本报告。相同批次名下的历史版本和评分需要保留原验收目录才能逐字节核对。

| 编号 | 内容 | 相对路径 |
| ---: | --- | --- |
| 1 | Phase 1 的退潮铃 | `../outputs/phase1-smoke/output/GameAsset-Flow/phase1_bell/props/common/PROP_BELL_001_v01.png` |
| 2 | 查看 7 次原始返回 | `../outputs/phase2-evidence/qwen_checks.json` |
| 3 | 退潮铃 | `../outputs/props6/props/common/_thumb128/PROP_BELL_001_128px.png` |
| 4 | 退潮铃 | `../outputs/props6/props/common/PROP_BELL_001_v01.png` |
| 5 | 海萤瓶 | `../outputs/props6/props/common/_thumb128/PROP_FLASK_001_128px.png` |
| 6 | 海萤瓶 | `../outputs/props6/props/common/PROP_FLASK_001_v01.png` |
| 7 | 拾潮罗盘 | `../outputs/props6/props/uncommon/_thumb128/PROP_COMPASS_001_128px.png` |
| 8 | 拾潮罗盘 | `../outputs/props6/props/uncommon/PROP_COMPASS_001_v01.png` |
| 9 | 芦芯灯 | `../outputs/props6/props/uncommon/_thumb128/PROP_LANTERN_001_128px.png` |
| 10 | 芦芯灯 | `../outputs/props6/props/uncommon/PROP_LANTERN_001_v01.png` |
| 11 | 闸亭钥匙 | `../outputs/props6/props/common/_thumb128/PROP_KEY_001_128px.png` |
| 12 | 闸亭钥匙 | `../outputs/props6/props/common/PROP_KEY_001_v01.png` |
| 13 | 双帆胸针 | `../outputs/props6/props/rare/_thumb128/PROP_BROOCH_001_128px.png` |
| 14 | 双帆胸针 | `../outputs/props6/props/rare/PROP_BROOCH_001_v01.png` |
| 15 | 生成清单 | `../outputs/props6/manifest.json` |
| 16 | 批次统计 | `../outputs/props6/report.md` |
| 17 | 测试清单 | `../outputs/rgba_verified/manifest.json` |
| 18 | 归档图 | `../outputs/rgba_verified/props/common/TEST_BELL_001_v01.png` |
| 19 | 中断时清单 | `../outputs/phase2-evidence/before_resume.json` |
| 20 | 续跑比对记录 | `../outputs/phase2-evidence/resume.json` |
