# GameAsset-Flow

**雾钟群岛 · 欧美手绘奇幻风**

面向游戏道具、角色与场景的本地美术资产管线。当前完成到 Phase 0，包含工程骨架、风格配置和原创策划表。计划范围为 Phase 0～3，每阶段经确认后再开始下一阶段。

**The Mistbell Isles · Hand-painted Western fantasy**

A local game art pipeline for props, characters and locations. Phase 0 provides original planning sheets, a shared style profile and an offline fixture test. Generation, scoring and training are outside this milestone.

## 本地验证 / Local checks

使用 Python 3.11 或更新版本及 uv。在仓库根目录用 PowerShell 执行以下命令。首次安装只需测试依赖，之后可在断网环境中直接运行测试。

Use Python 3.11+ and uv. Run from the repository root in PowerShell. The test requires neither ComfyUI nor a GPU.

```powershell
uv sync --locked --group dev
.\.venv\Scripts\python.exe -m pytest -q
```

如需本机配置，复制 `config.example.yaml` 到 `config.yaml`，保留自己已有的配置。模型名称相对于 ComfyUI 对应的模型子目录。视觉质检默认关闭，启用前需验证图像输入和结构化评分输出。

Copy `config.example.yaml` to `config.yaml` for local settings. Keep weights and secrets outside Git. The VLM is disabled until an image-to-score check succeeds.

## 示例表 / Example sheets

| 文件 | 内容 | 读取约定 |
| --- | --- | --- |
| [props.csv](examples/props.csv) | 10 件道具，4 档品质 | `target_size` 为图标边长，单位为像素 |
| [characters.csv](examples/characters.csv) | 4 名独立角色和 1 组群演 | `group_flag` 用 `true/false`。最高规格留空时沿用原档位，服装变体用 `\|` 分隔 |
| [scenes.csv](examples/scenes.csv) | 雾港码头、芦灯工坊各 4 个镜头 | 每组以全景确定空间关系，正打、反打、夜景都引用同组全景的 ID |

三表使用 UTF-8，资产 ID 全局唯一。道具和角色引用 [`fantasy_handpainted@v1`](custom_nodes/comfyui_game_asset_nodes/style_profiles/style_profile.json)，场景沿用默认风格。

The sheets use UTF-8 and unique IDs. Each location has an establishing view, a shot, a reverse shot and a night variant. The last three reference the same establishing view.

## 模块边界 / Module boundaries

- `core/` 保持纯 Python，可独立做 CPU 测试。Keep the core independent of ComfyUI and GPU libraries.
- `custom_nodes/` 和 `orchestrator/` 仅放框架适配。Keep node and runtime adapters thin.
- `workflows/`、`training/`、`engine_bridges/` 目前仅预留目录。These directories are placeholders.

[Phase 0 验收记录 / Validation report](docs/VALIDATION_PHASE_0.md)
