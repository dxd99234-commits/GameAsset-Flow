# GameAsset-Flow · Phase 1 验收记录

> **历史实测记录**　下文标为「本机」的素材仅在原验收目录或本机复现后可见。文末列出原始相对路径。仓库随附[四件透明样例](../examples/outputs/manifest.json)和[道具成图预览](phase3a/01_props.jpg)。

**通过，停在 Phase 1**　|　2026-12-16　|　雾钟群岛 · 欧美手绘奇幻风

本阶段完成 4 个纯 CPU 核心模块和 4 个 ComfyUI V3 节点。真实 ComfyUI 在本机读入一张程序绘制的 RGBA 退潮铃，完成规格化、像素质检和归档。没有调用生成模型或视觉评分模型。

| 检查 | 实测结果 |
| --- | --- |
| 离线测试 | Phase 1 共 100 项通过。加上 Phase 0 的策划表测试，全仓库共 101 项通过 |
| 代码覆盖 | 指定的 `core/` 与节点包共 375 条语句、124 个分支，未覆盖数均为 0。节点离线测试使用接口替身 |
| 本机 ComfyUI | 0.46.0，CPU 模式。真实加载器注册 4 个 V3 节点，图校验和执行通过 |
| 并发写入 | 另做 20 轮六线程检查，每轮 12 次导出、6 个不同 ID。共 240 次导出，得到 120 个独立条目，无重复 ID 或残留临时文件 |
| 重跑 | 同一张图再次执行后，3 个 PNG 与清单的 SHA-256 和修改时间全部不变 |
| 仓库 | 仅写入本地工作区。暂存区为空，未提交，未配置或推送远端。Phase 0 验收文档的 SHA-256 未变 |

## 单图验证

使用宿主的 `init_public_apis` 和 `init_external_custom_nodes` 加载插件。通过 `validate_prompt` 后，由 `PromptExecutor.execute_async` 执行。仅使用测试目录，无需启动 HTTP 服务或改动已有 ComfyUI。未进行浏览器界面操作。

| 节点 | 实际输入和结果 |
| --- | --- |
| GamePromptStyleGuard | 道具类别为 `bell`。保留“退潮铃”，移除刻意混入的“罗盘”，将最终提示词传给导出节点 |
| GameAssetSpecNormalizer | 通过原生 `LoadImage` 读取 720 × 680 的透明 PNG，接收 RGB 和反向透明遮罩。按 Alpha 阈值 8 裁边，主体最长边占比设为 0.78 |
| GameAssetQualityGate | `alpha_coverage = 0.344414`，`edge_halo_ratio = 0`，`border_clipped = false`，`issues = []`。图像与判定结果经同一个 `GAME_ASSET_CHECKED` 端口传递 |
| GameAssetManifestExporter | 清单版本 `1.0`，仅 1 个 `PROP_BELL_001` 条目，状态 `completed`。已回读 512、64、128 像素 RGBA PNG，并核对其中的来源信息与清单一致 |

### 本次产物

下列本机编号对应文末索引。换机后可通过下方命令重新生成。

原始测试图（本机 1） · 512 主图（本机 2） · 64 缩略图（本机 3） · 128 缩略图（本机 4） · manifest.json（本机 5）

## 规则与回归

- **风格与配饰**　递归扫描 [style_profiles](../custom_nodes/comfyui_game_asset_nodes/style_profiles/) 下的 JSON，按声明的 `id@version` 匹配。重复标识或找不到指定版本会报错。只有道具模式检查其他类别的别名，角色和场景可正常描述胸针、罗盘与手部。史诗档的装饰和微光贴合主体。
- **像素判定**　按可见像素计算面积占比，默认接受 8%～80%。主体外接框取最大八连通区域，最长边占比接受 55%～95%。检查尺寸、Alpha、贴边、白边和孤立碎点。白边检查结合邻近颜色对比，白色主体本身不会触发判定。这些阈值只经过合成图回归，尚未用批量实图校准。
- **首跑误报**　Lanczos 缩放后，铃铛轮廓附近出现 10 个 Alpha 为 8 的单像素小块，首次结果为 `needs_review`。修复后只豁免全部像素 Alpha 不高于 16、且距主体不超过 2 像素的小块。远处淡点、近处实色点仍计数，超过 4 个触发复核。保留了同一张铃铛的生成代码与反例测试。
- **并发路径误报**　Windows 在目录创建期间可能为同一路径返回不同别名，导致一次并发测试误判越界。改为逐段检查路径和重解析点，拒绝目录穿越、符号链接及联接点。已加入回归测试并重复运行并发写入。
- **中断与重跑**　进程间文件锁覆盖清单读取、文件发布和更新。PNG 和 UTF-8 清单先写同目录 `.tmp`，同步后用 `os.replace` 替换，最后发布清单。失败时已发布的旧文件与条目保持可读。相同输入复用，缺失缩略图可补写，变更图像保留旧版本。像素检查失败的样本保留为 `needs_review`。

## 复现命令

在 `<PROJECT_ROOT>` 以 PowerShell 执行。将 `<UV_BIN>`、`<COMFYUI_PYTHON>` 和 `<COMFYUI_ROOT>` 替换为本机工具位置。首次同步需要可用的依赖源或本机缓存。测试本身不依赖网络。

```powershell
& '<UV_BIN>' sync --locked --group dev
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$cases = (Get-ChildItem -File tests/test_core_*.py, tests/test_nodes_*.py).FullName
.\.venv\Scripts\python.exe -m coverage run --branch --source=core,custom_nodes/comfyui_game_asset_nodes -m pytest -q @cases
.\.venv\Scripts\python.exe -m coverage report -m
.\.venv\Scripts\python.exe -m pytest -q
& '<COMFYUI_PYTHON>' -B -s -X utf8 tests/comfy_smoke.py --comfy-root '<COMFYUI_ROOT>'
```

本次输出摘录如下。时长为本次测试耗时。

```text
100 passed in 4.46s
TOTAL    375    0    124    0    100%
101 passed in 3.99s
20/20 rounds, 240 exports, 120 distinct items, 0 duplicate IDs, 0 temp files
ComfyUI 0.46.0 CPU V3 registered 4
verified manifest 1.0, one completed item, 512 / 64 / 128 RGBA, PNG provenance
4 file hashes and mtimes unchanged
```

## 变更清单

| 区域 | 本阶段文件 |
| --- | --- |
| 核心 | [style_guard.py](../core/style_guard.py)、[image_spec.py](../core/image_spec.py)、[quality_gate.py](../core/quality_gate.py)、[manifest_store.py](../core/manifest_store.py) 和 `core/__init__.py` |
| V3 适配 | [注册入口](../custom_nodes/comfyui_game_asset_nodes/__init__.py) 与 [节点定义](../custom_nodes/comfyui_game_asset_nodes/nodes.py)。仅暴露 `comfy_entrypoint`，无旧式注册表 |
| 风格配置 | `style_profile.json` 更名为 [fantasy_handpainted.json](../custom_nodes/comfyui_game_asset_nodes/style_profiles/fantasy_handpainted.json)。标识仍为 `fantasy_handpainted@v1`。Phase 0 文档保留历史文件名 |
| 测试 | [tests](../tests/) 中四个 `test_core_*.py`、`test_nodes_v3.py`、`icon_fixture.py`、`comfy_smoke.py`，同步修改 `test_phase0_smoke.py` 的配置引用 |
| 依赖与说明 | [pyproject.toml](../pyproject.toml)、[uv.lock](../uv.lock)、[README.md](../README.md) 及本记录。项目环境使用 Python 3.13.18、Pillow 13.0.0、NumPy 2.5.5、SciPy 1.18.1、filelock 4.6.1 |

本次没有下载模型、训练 LoRA 或编写编排器。清单中的视觉评分保持关闭，独立导出时的签名只覆盖已提供的输入。后续完整计划指纹与批量续跑留待 Phase 2。当前等待确认。

## 本机验收文件索引

以下路径相对于本报告。相同批次名下的历史版本和评分需要保留原验收目录才能逐字节核对。

| 编号 | 内容 | 相对路径 |
| ---: | --- | --- |
| 1 | 原始测试图 | `../outputs/phase1-smoke/input/bell.png` |
| 2 | 512 主图 | `../outputs/phase1-smoke/output/GameAsset-Flow/phase1_bell/props/common/PROP_BELL_001_v01.png` |
| 3 | 64 缩略图 | `../outputs/phase1-smoke/output/GameAsset-Flow/phase1_bell/props/common/_thumb64/PROP_BELL_001_64px.png` |
| 4 | 128 缩略图 | `../outputs/phase1-smoke/output/GameAsset-Flow/phase1_bell/props/common/_thumb128/PROP_BELL_001_128px.png` |
| 5 | manifest.json | `../outputs/phase1-smoke/output/GameAsset-Flow/phase1_bell/manifest.json` |
