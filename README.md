# GameAsset-Flow

**雾钟群岛 · 欧美手绘奇幻风**

面向游戏道具、角色与场景的本地美术资产管线。Phase 3A 已实测透明道具、SSR 角色和场景多视角的本机出图与质检。当前使用未挂载 LoRA 的基线。

**The Mistbell Isles · Hand-painted Western fantasy**

A local game art pipeline for props, characters and locations. Phase 3A adds transparent icons and reference-conditioned character and location workflows. Offline tests use synthetic inputs.

## 本地验证 / Local checks

使用 Python 3.11 或更新版本及 uv。在仓库根目录用 PowerShell 执行以下命令。首次安装只需测试依赖，之后可在断网环境中直接运行测试。

Use Python 3.11+ and uv. Run from the repository root in PowerShell. The test requires neither ComfyUI nor a GPU.

```powershell
uv sync --locked --group dev
.\.venv\Scripts\python.exe -m pytest -q
```

如需本机配置，复制 `config.example.yaml` 到 `config.yaml`，保留自己已有的配置。模型名称相对于 ComfyUI 对应的模型子目录。视觉质检默认关闭。使用 `--qc local_vlm` 启用经本机测试的 Qwen3-VL 与 TextGenerateV2 组合。

Copy `config.example.yaml` to `config.yaml` for local settings. Keep weights and secrets outside Git. Use `--qc local_vlm` to enable the local image reviewer.

## Phase 3A · 批量执行 / Batch commands

[真机验收与逐图耗时](docs/VALIDATION_PHASE_3A.md) · [透明道具](docs/phase3a/01_props.jpg) · [角色套图](docs/phase3a/02_mira.jpg) · [雾港码头](docs/phase3a/03_quay.jpg) · [失败案例](docs/phase3a/04_review.jpg) · [Phase 2 记录](docs/VALIDATION_PHASE_2.md)

使用 `config.yaml` 配置本机回环地址、Krea 2 Turbo、Qwen3-VL 和 VAE。道具模板还要在 `<COMFYUI_ROOT>/models/background_removal/` 存放 `BiRefNet-general.safetensors`，将相同文件名填入 `comfyui.models.background_removal`。下载来源、许可和校验值见验收记录。运行时不会自动下载模型。

下列命令在项目根目录执行。先离线校验和扫描，确认本机 ComfyUI 已启动后再运行 `run`。每条命令只处理对应的资产表。

```powershell
$python = '.\.venv\Scripts\python.exe'
Get-ChildItem workflows -Filter '*_api.json' | ForEach-Object { & $python -m orchestrator validate --workflow $_.FullName }
& $python -m orchestrator scan --csv examples/props.csv --workflow workflows/01_prop_icon_batch_api.json --size 1024 --run-id demo_props --stage final --qc local_vlm --keep-attempts
& $python -m orchestrator run --csv examples/props.csv --workflow workflows/01_prop_icon_batch_api.json --size 1024 --run-id demo_props --stage final --qc local_vlm --keep-attempts
& $python -m orchestrator run --csv examples/characters.csv --limit 1 --workflow workflows/00_full_frame_base_api.json --ref-workflow workflows/02_character_consistency_api.json --run-id demo_character --stage final --qc local_vlm --keep-attempts
& $python -m orchestrator run --csv examples/scenes.csv --location-group FOG_QUAY --workflow workflows/00_full_frame_base_api.json --ref-workflow workflows/03_scene_multiview_api.json --run-id demo_scene --stage final --qc local_vlm --keep-attempts
& $python -m orchestrator report --manifest outputs/demo_props/manifest.json --out outputs/demo_props/report.md
```

- 按 Ctrl+C 后，用原批次 ID 与参数运行 `scan`、`run` 即可补缺。换表或换风格请使用新 ID。原图、清单和逐轮结果保存在被 Git 忽略的 `outputs/` 下。
- `--size N` 覆盖所有步骤的生图边长。`--width W --height H` 可指定矩形，两者需同时给出，取 8 的正倍数且不超过 8192。道具交付边长仍由 CSV 决定。未指定时道具按 768 方图生成，角色按步骤选择画幅，场景默认 1280 × 720。
- `--stage final` 时道具先抠图、规整再检查透明像素，角色和场景保留全幅。`--qc local_vlm` 追加本地五维评分。每步最多 5 轮，未通过时保留得分最高的候选并标记 `needs_review`。`--keep-attempts` 另存每一轮 PNG 和 JSON。
- 首步使用 `--workflow`。有 `reference_id` 时，`--ref-workflow` 将上游已通过的 PNG 上传给本机 ComfyUI，绑定 `{{reference}}`。上游未通过会阻止衍生步骤。衍生图默认保存参考图 SHA-256 和评分记录。单独给带输入槽的主模板传图可用 `--reference`。
- `--stage generate` 只做单次生图检查点，配合 `00_full_frame_base_api.json` 可保留 RGB 基线。该模式不产生已通过的上游成品，衍生工作流请选择 `final`。
- `art_notes` 按 CSV 的资产 ID 增补美术说明，`style_overrides` 可按资产类型替换画风导语和构图要求。说明和画风通过最终提示词影响计划指纹。
- `comfyui.models.loras` 声明全局模型权重，`asset_loras` 用原始资产 ID 覆盖。相同文件名原位替换，新文件追加，空列表清除该资产全部 LoRA。以下为结构示例，默认配置不挂载任何 LoRA。

```yaml
# 放在 comfyui.models 下
loras:
  - {name: "<STYLE_FILE>", weight: 0.6}
asset_loras:
  CHAR_MIRA_001:
    - {name: "<CHARACTER_FILE>", weight: 0.7}
  PROP_BELL_001: []
```

- 只有显式选择 `--backend cloud_api` 或 `--qc compatible` 才会使用对照接口。分别通过 `GAMEASSET_CLOUD_` 或 `GAMEASSET_VISION_` 前缀加上 `BASE_URL`、`MODEL`、`API_KEY` 配置进程环境。地址包含版本前缀，远程服务必须使用 HTTPS。外部生成会发送提示词，外部质检还会发送图片。请勿把密钥写入仓库。

For a local batch, run the commands above against a loopback ComfyUI server. Resume with identical arguments. A generation checkpoint preserves RGB output without certifying a finished transparent icon. External comparison backends are opt-in.

## 示例表 / Example sheets

| 文件 | 内容 | 读取约定 |
| --- | --- | --- |
| [props.csv](examples/props.csv) | 10 件道具，4 档品质 | `target_size` 为图标边长，单位为像素 |
| [characters.csv](examples/characters.csv) | 4 名独立角色和 1 组群演 | `group_flag` 用 `true/false`。最高规格留空时沿用原档位，服装变体用 `\|` 分隔 |
| [scenes.csv](examples/scenes.csv) | 雾港码头、芦灯工坊各 4 个镜头 | 每组以全景确定空间关系，正打、反打、夜景都引用同组全景的 ID |

三表使用 UTF-8，资产 ID 全局唯一。道具和角色引用 [`fantasy_handpainted@v1`](custom_nodes/comfyui_game_asset_nodes/style_profiles/fantasy_handpainted.json)，场景沿用默认风格。

The sheets use UTF-8 and unique IDs. Each location has an establishing view, a shot, a reverse shot and a night variant. The last three reference the same establishing view.

## 单图验证 / One-image check

用装有本项目运行依赖的 ComfyUI Python 运行下列命令。两个尖括号参数需替换为本机路径。验证脚本在独立目录中调用真实 V3 加载器和图执行器，只加载本项目的自定义节点，无需启动网页、模型服务或训练任务。

```powershell
& '<COMFYUI_PYTHON>' -B -s -X utf8 tests/comfy_smoke.py --comfy-root '<COMFYUI_ROOT>'
```

Run this from the project root with the host interpreter. The test uses a synthetic RGBA bell and writes local results under `outputs/phase1-smoke/`. To use the nodes in a canvas, add the checkout's `custom_nodes/` to the host's custom node paths. Keep the adjacent `core/` directory in place.

| 节点 | 输入与连接 |
| --- | --- |
| GamePromptStyleGuard | 选择 `id@version` 画风。道具使用配置定义的类别名，角色和场景允许配饰。将 `final_prompt` 接到导出节点 |
| GameAssetSpecNormalizer | 输入一张 RGBA 图，或 RGB 图与同尺寸遮罩。LoadImage 用 `transparency`，前景抠图用 `foreground`。同时输出 64 和 128 像素缩略图 |
| GameAssetQualityGate | 将 `rgba` 接到 `image`，两节点的目标尺寸和透明度阈值保持一致。输出 `checked`、是否通过和 JSON 报告 |
| GameAssetManifestExporter | 将 `checked` 接到同名输入，填写批次和资产信息。结果按 `<OUTPUT_ROOT>/GameAsset-Flow/<run_id>/` 保存，未通过的图保留为 `needs_review` |

[Phase 1 验收记录 / Validation report](docs/VALIDATION_PHASE_1.md)

## 模块边界 / Module boundaries

- `core/` 保持纯 Python，可独立做 CPU 测试。Keep the core independent of ComfyUI and GPU libraries.
- `custom_nodes/` 只做节点注册与输入输出转换。The V3 adapter only handles registration and transport.
- `orchestrator/` 负责读取和执行计划，`workflows/` 存放 API 模板。训练和引擎桥接仍为预留目录。Training and engine integration are out of scope.

[Phase 0 验收记录 / Validation report](docs/VALIDATION_PHASE_0.md)
