# 三分钟实录　让弥菈走过雾港，再看她是怎么做出来的

**GameAsset-Flow v0.2　/　作品集录屏与面试演示　/　180 秒**

[离线试玩](../examples/playtest/fog_quay_playtest.html)　·　[脚踝放大图](v02_character_rig_ankle/02_ankle_before_after.png)　·　[道具画布](../workflows/canvas/01_props_csv_batch.json)　·　[八页讲稿](PART02_PORTFOLIO_DATA.md)

开场直接操作角色。结束时让观众看到，新增一行需求只补一件道具，同一套交付规则也能在无显卡的机器上回归测试。

## 录前准备

- **窗口 A · 浏览器**　从解压目录双击 `examples/playtest/fog_quay_playtest.html`。确认看到“12 部件 / 独立脚踝”，点“回到起点”。若按钮显示“隐藏行走带”，先点一次关闭。网页仓库的 HTML 预览可能只显示源码。
- **窗口 B · 图板**　依次预开[八帧走路 GIF](v02_character_rig_ankle/03_walk_cycle_12parts.gif)、[12 层拆件与 PSD 回读](v02_character_rig_ankle/01_parts_12_and_psd.png)、[同帧对照](v02_character_rig_ankle/02_ankle_before_after.png)。本机已有角色成品时可打开 `character_rig.psd`，只切换 `foot_l`、`foot_r` 图层可见性，不保存改动。只有轻量发布包时展示回读图板。
- **窗口 C · ComfyUI**　按[画布指南](../workflows/canvas/README.md)准备本机模型与插件。拖入 `01_props_csv_batch.json`，选[道具表](../examples/props.csv)。清空 `csv_text`，设置 `start_row=1`、`limit=3`、`base_seed=42`、`use_art_notes=true`、`skip_completed=true`。三次都用下文生成的同一个新 `run_id`。只提交单次任务，关闭连续排队。
- **窗口 D · 终端**　打开项目根目录，激活已安装开发依赖的 Python 环境。在同一 PowerShell 会话中先执行下文的录前准备。只录程序内容区，隐藏真实路径、用户名、模型服务设置和通知。关闭外部后端，离线演示前完成环境准备。

## 镜头、动作与口播

| 时间 | 屏幕动作 | 建议口播 |
|---|---|---|
| 00:00–00:05 | 窗口 A。按住 D 向右走，接近灯柱松键，在角色被遮住时短暂停留 | “先看弥菈经过灯柱。灯柱挡住身体，脚还踩在栈桥上。” |
| 00:05–00:11 | 点“显示行走带”。按 W、S 展示纵深，按 A 折返，点“隐藏行走带”。也可按住角色拖动 | “我给角色划出了一条可走的区域，前后移动时人物大小也会变化。” |
| 00:11–00:15 | 点“自动试走”，播完一趟约 3.2 秒。到时间切窗口 B | “四层以不同速度滚动，近处的灯柱移得最快。” |
| 00:15–00:33 | 原地循环两次。切到拆件图板，点出两只靴子和靴筒的顺序。实机有 PSD 时切换脚掌图层 | “旧版靴子连在小腿上，一屈膝，整双鞋就斜了。我把脚掌独立出来，在靴筒后补齐靴面。12 层叠回原位，和这张原画的可见像素完全一致。” |
| 00:33–00:52 | 放大同帧对照下半区，沿远脚 F04、F05、F06、F00 依次讲着地、支撑、经过与后蹬 | “这里比较的是同一张原画。原来身体经过支撑脚时，鞋尖下压了 23.8 度。现在先计算小腿转了多少，再反算脚踝角度，让鞋底在支撑时保持水平，后蹬时再抬起脚跟。” |
| 00:52–01:05 | 窗口 C。指向 CSV 的前三行、批次号和 `limit=3`。点第一次“运行” | “接下来换成背包道具。一张表里同时有 256 和 512 像素两种交付尺寸，我把三件一起提交。” |
| 01:05–01:33 | 运行时沿画布从导表节点指向 Krea 2 Turbo、BiRefNet、规格化、质检和归档。完成后执行终端第 1 轮检查 | “每一行有自己的种子。抠图后按目标尺寸居中，检查白边、贴边和碎点。主图之外还要写出 64 和 128 像素的缩略图，方便美术师在游戏尺寸下确认轮廓。” |
| 01:33–01:48 | 原样再点“运行”。框出左侧“待生成 0 件，无需执行”。执行第 2 轮比对，看变动数 | “不改任何参数再跑一次。现在没有待办，我再核对这九张图和清单的哈希、修改时间，确认有没有重写文件。” |
| 01:48–02:10 | 只把 `limit` 改为 4，运行。展示芦芯灯预览和第 3 轮检查结果 | “策划多要一盏灯。扩大选取范围，前三件继续沿用，系统只补第四件。这是这批文件的实际变化。” |
| 02:10–02:28 | 选中退潮铃，切到[道具实测板](v02_props_csv.jpg)和[视觉漏检案例](phase3a/04_review.jpg)，第二张标注“Phase 3A 对照” | “轮廓合格，粗陶铃还是可能画出金属高光。这里的画布查像素，无头流程还能让本地视觉模型复核。模型也漏过无脸剪影，所以我保留原图和每一轮结果。” |
| 02:28–02:36 | 窗口 D。执行下方 CPU 测试命令，保留命令与进度 | “生成任务跑在本机显卡上。尺寸、分层、骨骼和断点恢复可以离开生成模型单独验证。” |
| 02:36–03:00 | 等待时展示[架构图](../README.md)，最后 5 秒切回本次测试的真实汇总行 | “这套流程把策划表变成能交付和复查的文件。本次生成和评分没有调用云端服务。这里是当前版本在 CPU 上跑出的回归结果。” |

**现场提示**　灯柱经过点可参考自动试走第 14 帧，脚底世界坐标约为 (655, 601)。手动操作不用追求坐标完全一致。远脚 F06 以 0 为起点，支撑角 0.0° 指鞋底中段拟合线。视频中脚底的自然弧度可见。十部件与十二部件两版同时调整了步幅和膝部曲线。

## 录前执行一次 · PowerShell

`Read-Host` 在开录前输入本机 ComfyUI **输出根目录**，即 `GameAsset-Flow` 文件夹的上一级。下面只读成品和清单。把终端生成的批次号填入画布的 **GameAssetCsvBatchLoader**，同一次录制不要重新运行本段。

```powershell
$root = (Resolve-Path -LiteralPath ((Read-Host 'ComfyUI output root').Trim().Trim('"')) -ErrorAction Stop).ProviderPath
$take = 'demo_' + (Get-Date -Format 'yyyyMMdd_HHmmss')
$batch = Join-Path (Join-Path $root 'GameAsset-Flow') $take
if (Test-Path -LiteralPath $batch) { throw 'Choose a new run_id' }
$manifest = Join-Path $batch 'manifest.json'
"run_id = $take"
Import-Csv -LiteralPath 'examples/props.csv' -Encoding utf8 |
    Select-Object -First 4 asset_id,name,target_size | Format-Table -AutoSize

function Get-GameAssetDemoSnapshot {
    $files = @(Get-ChildItem -LiteralPath $batch -Filter '*.png' -File -Recurse -ErrorAction Stop)
    $files += Get-Item -LiteralPath $manifest -ErrorAction Stop
    foreach ($file in $files) {
        [pscustomobject]@{
            Name = $file.FullName.Substring($batch.Length + 1)
            Hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
            Ticks = $file.LastWriteTimeUtc.Ticks
        }
    }
}

function Show-GameAssetDemoBatch {
    $record = Get-Content -LiteralPath $manifest -Raw -Encoding utf8 -ErrorAction Stop |
        ConvertFrom-Json
    $record.items | Select-Object asset_id,status,
        @{Name='px';Expression={$_.rule_gate.width}},
        @{Name='pixel_pass';Expression={$_.rule_gate.passed}} | Format-Table -AutoSize
}
```

## 录中执行 · 每轮等画布完成后再读盘

### 第 1 轮 · 记录三件成品

```powershell
Show-GameAssetDemoBatch
$first = @(Get-GameAssetDemoSnapshot)
"files = $($first.Count)"
```

应看到退潮铃、海萤瓶、拾潮罗盘。首次为新批次且三件通过时，共 3 张主图、6 张缩略图与 1 份清单。若状态为 `needs_review`，保留实际结果，先看 `rule_gate.issues`。

### 第 2 轮 · 不改参数，比较全部文件

```powershell
$again = @(Get-GameAssetDemoSnapshot)
$changes = @(Compare-Object $first $again -Property Name,Hash,Ticks)
"files = $($again.Count)    changed records = $($changes.Count)"
```

预期得到 `files = 10` 和 `changed records = 0`。这一步是画布的增量跳过（SKIP），界面显示待办件数。变动数统计差异记录，一次覆盖可能同时出现旧、新两条记录。

### 第 3 轮 · 仅扩到四行

```powershell
Show-GameAssetDemoBatch
$four = @(Get-GameAssetDemoSnapshot)
$oldImages = @($first | Where-Object Name -like '*.png')
$currentImages = @($four | Where-Object Name -like '*.png')
$delta = @(Compare-Object $oldImages $currentImages -Property Name,Hash,Ticks -PassThru)
$delta | Select-Object SideIndicator,Name | Format-Table -AutoSize
"images = $($currentImages.Count)"
```

清单会增加记录，此处只比较图片。预期 12 张 PNG，差异中只有 `PROP_LANTERN_001` 的主图和两档缩略图，方向均为 `=>`。若有 `<=`，说明旧图缺失或更改，需回查文件和规格。

### 收尾 · 纯 CPU 测试

```powershell
python -B -X utf8 -m pytest -q -p no:cacheprovider
```

v0.2 的[发布验收](VALIDATION_FINAL.md)为 **428 项通过**。现场只读本次实际结果。真实 V3 注册与图像生成有独立的宿主验证记录，CPU 单测计数不包括显卡生成次数。

## 无模型演示与时间预案

- **只带了发布包**　试玩页依旧可操作。PSD 用[实际回读图](v02_character_rig_ankle/01_parts_12_and_psd.png)展示，画布部分改用[三轮实测记录](VALIDATION_V02_PROPS_BATCH.md)和[道具图板](v02_props_csv.jpg)，画面标“验收回放”。有项目 Python 环境时，以下命令可以现场校验 API 模板并读取随包样例，两条都不发生成请求。
- **现场时间变化**　历史三轮主机执行用时依次为 21.250、0.031、7.457 秒。首次载入模型、机器配置和缓存都会影响耗时。录屏只压缩等待段并标倍速。现场超时时切到已标明来源的截图，待完成后再看真实输出。
- **重复运行仍有待办**　检查是否切换批次、改过描述或种子，主图和两档缩略图是否齐全。一次只改一个参数。保留真正的失败项，不调低通过门槛。

```powershell
python -B -X utf8 -m orchestrator validate --workflow workflows/01_prop_icon_batch_api.json
python -B -X utf8 -m orchestrator report --manifest examples/outputs/manifest.json
```

[随包四件样例](../examples/outputs/manifest.json)来自 Phase 3A，有钥匙和封浪瓶等道具。它们与本片实机前三行加芦芯灯的批次不同，不能拿样例报告证明刚才的增量跳过。
