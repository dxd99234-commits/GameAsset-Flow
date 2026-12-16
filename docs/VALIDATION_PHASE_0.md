# GameAsset-Flow · Phase 0 验收记录

**本地环境核查与仓库初始化**　|　2026-12-16　|　欧美手绘奇幻风　|　本轮范围 Phase 0～3

**本次只执行 Phase 0。** 已在独立 Python 环境跑通 1 项离线测试，RTX 5090 通过小规模计算检查。没有下载新模型、运行出图、调用视觉评分或训练 LoRA。没有编写核心业务模块或安装节点。

| 验收项 | 实测结果 |
| --- | --- |
| 原创素材表 | 「雾钟群岛」共 23 条记录，10 件道具、4 名独立角色、1 组群演、8 个场景镜头 |
| 数据关系 | 三表字段与规范一致，ID 全局唯一。每处地点的正打、反打和夜景都引用本组全景 |
| 默认风格 | `fantasy_handpainted@v1`，配置和两份资产表的引用一致 |
| 本地测试 | 项目环境未安装 Torch 或 ComfyUI，`pytest 9.2.0`、`PyYAML 6.0.5` 已安装。7 个依赖包兼容性检查通过 |
| 隔离与隐私 | 独立 `.git`，远端数量 0。未创建 GitHub 仓库，未上传任何文件。已核对 14 个应忽略的路径样例 |

## 本机工具链

核查于 2026-12-16，Windows / PowerShell 7.7.0。仓库与 ComfyUI 使用两个独立虚拟环境，均基于本机 CPython 3.13.18。终端的默认 `python` 指向 WindowsApps 别名，`uv` 不在 PATH 中。复现时请使用下表中的路径。

| 用途 | 版本或入口 |
| --- | --- |
| 仓库 | `E:\作品集\GameAsset-Flow` |
| 独立 Python | `E:\铁匠模拟\.tools\python\cpython-3.13.18-windows-x86_64-none\python.exe` |
| 本项目 Python | `E:\作品集\GameAsset-Flow\.venv\Scripts\python.exe` |
| uv 0.13.10 | `E:\铁匠模拟\.tools\uv\uv.exe` |
| Git | `2.56.1.windows.2` |
| ComfyUI 0.46.0 | `E:\铁匠模拟\ComfyUI\main.py` · 本机版本 `026ed501e0ac` |
| ComfyUI Python | `E:\铁匠模拟\ComfyUI\.venv\Scripts\python.exe` |
| 本机入口 | `E:\铁匠模拟\start_comfyui.bat` 配置为 `http://127.0.0.1:8188`。核查时端口拒绝连接，本阶段未启动服务 |

### GPU 实测

- `nvidia-smi` 识别 NVIDIA GeForce RTX 5090，显存 32,607 MiB，驱动 610.88，计算能力 12.0。
- ComfyUI 环境的 PyTorch 为 `2.14.1+cu130`，`torch.version.cuda` 为 `13.0`，编译架构包含 `sm_120`。本机 PyTorch 满足规格要求的 CUDA 12.8+。未在 PATH 中找到 `nvcc`，此处记录的是 PyTorch 使用的 CUDA 版本。
- 在 GPU 上用全 1 的 FP16 小张量运行 PyTorch 原生 SDPA，输出为有限值且与输入一致。未安装 xformers，未改动原有 ComfyUI 环境。

### 节点兼容性

| 入口 | 核查结果 |
| --- | --- |
| V3 | `from comfy_api.latest import io, ComfyExtension` 成功，可取得 `io.ComfyNode`。本机加载器支持 `comfy_entrypoint` 和 `get_node_list()` |
| 传统注册 | `nodes.py` 第 2305 行检查 `NODE_CLASS_MAPPINGS`，第 2316 行再判断 `comfy_entrypoint`。两个入口同时存在时先走传统分支 |
| API 版本 | `comfy_api/version_list.py` 列出 `latest`、`v0_0_2`、`v0_0_1`。V3 指节点接口形式 |
| 后续选择 | 优先使用 V3。仅在缺少 V3 时启用传统注册。本阶段尚未安装自定义节点，也未验证画布搜索和连线 |

## 本地模型与工具

以下路径均相对 `E:\铁匠模拟\ComfyUI\models`。四个文件的 Safetensors 头部可解析，数据偏移连续且末端与文件大小一致。未读取完整权重或运行模型，文件头检查不能证明出图效果。

| 相对路径 | 大小 | 用途及验证范围 |
| --- | ---: | --- |
| `diffusion_models/krea2_turbo_fp8_scaled.safetensors` | 12,532.9 MiB | Krea 2 Turbo 推理候选，已找到本机 Krea 2 加载代码 |
| `text_encoders/qwen3vl_4b_fp8_scaled.safetensors` | 4,999.6 MiB | Qwen3-VL-4B 编码器及视觉质检候选，尚未验证图像问答与结构化评分 |
| `vae/qwen_image_vae.safetensors` | 242.0 MiB | 图像编解码候选，与示例配置中的文件名匹配 |
| `loras/krea2_darkbrush.safetensors` | 447.6 MiB | 本机已有 LoRA，未启用，未纳入项目训练成果 |

- **视觉质检**　Qwen3-VL 文件头含视觉层。本机有支持图片输入的 `TextGenerateV2`，可优先验证这一组合。当前通过真实图片评分验证的 VLM 为 0 个，配置中 `enabled: false`，模型与端点留空。
- **抠图**　内置 `LoadBackgroundRemovalModel` 与 `RemoveBackground`，加载器支持 BiRefNet。当前 `models/background_removal/` 下没有可用权重，未发现独立的 BiRefNet 或 RMBG 插件。后续优先验证内置方案。
- **训练及扩展**　本次检查的 ComfyUI 模型目录未见 Krea 2 Raw。未发现专门生成 PBR 材质贴图的插件。现有网格、材质导出代码不计为贴图生成能力。PBR 不在本轮范围内。

## 文件清单

| 内容 | 新增文件 |
| --- | --- |
| 环境与配置 | [README.md](../README.md)、[pyproject.toml](../pyproject.toml)、[uv.lock](../uv.lock)、[.gitignore](../.gitignore)、[config.example.yaml](../config.example.yaml) |
| 策划表 | [props.csv](../examples/props.csv)、[characters.csv](../examples/characters.csv)、[scenes.csv](../examples/scenes.csv) |
| 风格及测试 | [style_profile.json](../custom_nodes/comfyui_game_asset_nodes/style_profiles/style_profile.json)、[test_phase0_smoke.py](../tests/test_phase0_smoke.py) |
| 目录占位 | `core/`、`orchestrator/backends/`、`workflows/`、`training/configs/`、`training/eval_reports/`、`engine_bridges/unity_asset_importer/` 各含一个空 `.gitkeep` |
| 验收记录 | `docs/VALIDATION_PHASE_0.md`，即本文件 |
| 仅本机 | `config.yaml`、`.venv/`、`.uv-cache/` 已忽略，不进入 Git |

## 验收命令与输出

在仓库根目录用 PowerShell 复现。命令只使用已安装的依赖，关闭 pytest 的外部插件加载和缓存。

```powershell
$uv = 'E:\铁匠模拟\.tools\uv\uv.exe'
& $uv pip check --offline --no-cache --no-config --python .\.venv\Scripts\python.exe
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
.\.venv\Scripts\pytest.exe -q -p no:cacheprovider
git rev-parse --show-toplevel
git remote
git status --porcelain=v1 --untracked-files=all
```

本次测试与 GPU 检查的输出摘录如下。耗时来自单次运行。

```text
All installed packages are compatible
1 passed in 0.04s
E:/作品集/GameAsset-Flow
torch 2.14.1+cu130 CUDA 13.0 available True
SDPA FP16 (1, 1, 4, 32) finite True allclose True
ComfyUI ComfyNode ComfyExtension
```

在骨架提交 `23be9a4` 后执行 `git status --porcelain=v1 --untracked-files=all` 和 `git remote`，两者均无输出。暂存差异通过 `git diff --cached --check`。逐项核对文件清单、常见密钥格式、下载域名和大小，未发现匹配的密钥或权重文件。最大文件为 `uv.lock`，共 26,206 字节。提交使用项目署名，仅在本机保存。

上级目录 `E:\作品集` 自身是另一个 Git 仓库。在上级目录查询时，新目录显示为 `?? GameAsset-Flow/`。本阶段没有在上级仓库暂存或提交文件。项目仅限本机使用，未配置远端。

## 待确认

**目前停在 Phase 0。** 画风和范围已确认。后续建议以本机 Krea 2 Turbo 为首个推理候选，先用 V3 节点接口接入。Phase 1 验收可用合成测试图独立进行，无需先补齐训练或质检模型。收到进入 Phase 1 的确认后再开始编写核心模块和四个节点。
