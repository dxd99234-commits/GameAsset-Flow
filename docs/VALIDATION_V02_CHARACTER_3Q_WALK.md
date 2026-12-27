# 弥菈的右向行走循环 · v0.2 角色骨骼验收

**供美术审查。** 弥菈的左右腿能交替迈步，手臂反向摆动，远侧手臂会被身体遮住。建议按横版游戏的实际显示尺寸看一次动图，再放大看第 1 帧的近侧髋部和第 5 帧的披肩。当前结果可用于动作预演，近景使用前还要处理接缝。

![弥菈向右原地行走，8 帧循环](v02_character_rig_3q/walk_cycle.gif)

[8 帧分解图](v02_character_rig_3q/walk_cycle_sheet.png) · [肩髋膝放大图](v02_character_rig_3q/walk_joints.png) · [10 层原始拆件](v02_character_rig_3q/parts_sheet.png) · [画布实录截图](v02_character_rig_3q/canvas.jpg)

## 先看动作

![从近侧脚开始着地到下一次换脚的八个姿势](v02_character_rig_3q/walk_cycle_sheet.png)

| 观察位置 | 实图表现 | 对制作的影响 |
| --- | --- | --- |
| 第 1 帧与第 5 帧 | 近腿先向前，半个周期后远腿在前。近膝与远膝的横坐标差从 +78.7 px 变为 −217.7 px。 | 两次跨步在画面中的宽度有差别。双腿交换时有遮挡，近侧裤腿始终画在前面。 |
| 第 3 帧与第 7 帧 | 支撑腿伸直，另一条腿屈膝通过，靴底分别抬高约 29 px、38 px。近手前摆时经过腰带，远手后摆时藏到身后。 | 大臂与同侧大腿反向摆动。手掌沿用原稿张开的姿势，近手显得偏大，手指没有单独动作。 |
| 第 1、5、7 帧的肩与髋 | 近髋外缘能看到三角缺口。近肩转动时披肩花纹出现直切边和折角，部分衣摆随大腿转动。 | 关节外扩能缓解裂缝，无法画出原稿遮住的布料。近景可先补画近肩和髋部底色、分离披肩与衣摆，再复查相同姿势。 |
| 膝盖与靴底 | 两次屈膝时裤腿仍相连，膝窝轮廓偏硬。两次接触帧中，双靴最低点处于同一高度。 | 小腿和靴子共用一张图。缺少独立踝关节和水平锁脚，接地时可能滑步。还需要结合游戏移动速度调节。 |

![第 1、3、5、7 帧的远近肩、髋、膝。从左到右每两列为一组](v02_character_rig_3q/walk_joints.png)

**读图方法**　每两列依次是远侧与近侧。前三组分别看肩、髋和膝。这里用原尺寸渲染结果截取关节区域，再放大展示。静止时叠合的像素差为零，旋转后仍能看到上面的接缝。

## 起稿与筛选

![正面参考、腿部交叉、手臂贴身、靴尖分向、最终右向稿和关节点](v02_character_rig_3q/pose_comparison.jpg)

- A 是保留的正面建模参考。用它回测右向检查会触发 `not_facing_right`。B 的左右膝、踝顺序反转。C 的远侧腕部与躯干间隙为 0 px。D 的近侧靴子轮廓中心比脚踝偏左 38.90 px。三张试稿均被拦截。
- E 和 F 来自同一次正式运行。没有使用 A 或其他参考图片。右向提示词要求约 35°–55° 侧身、面部可见双眼、双靴向右、腿间留空、远臂前伸、近臂后展、短上衣和分腿长裤。
- 调试时改过文字、画幅和种子。对 165 份留存的临时透明预览与检测点，用最终检查逻辑复算，10 份满足条件。不同试稿的参数和筛选目标不相同，这组记录不能推算随机起稿成功率。最终选用的配置另行在重启后的隔离服务里完整运行 1 次，缓存命中节点为 0。
- COCO 17 点不含脚尖。系统结合鼻尖相对双眼和骨盆的位置、肩髋投影宽度、眼距与踝下靴子轮廓作二维判断。35°–55° 是起稿要求，单张图无法据此精确测量身体的三维转角。还要肉眼检查两只靴子的透视和手臂遮挡。

| 实测项 | 弥菈正式结果 |
| --- | --- |
| 关键点 | 返回 17 点。除双耳外的 15 点均在前景内，最低分 0.713697，要求至少 0.35。画布边缘无前景截断。 |
| 朝向 | 鼻尖比骨盆中心偏右 64.31 px，偏离眼睛中点 0.233 倍眼距。肩宽和髋宽分别为躯干投影高度的 0.489、0.329。 |
| 双臂 | 远侧左腕 / 近侧右腕净空 75 / 76 px，前臂净空 79 / 66 px。腕部水平测量，前臂从中点朝同侧髋部测量，避免扫描线穿过斜伸的上臂。 |
| 双腿 | 双膝水平间距 207.05 px，背景净空 76 px。双踝水平间距 316.86 px，背景净空 224 px。两靴轮廓中心相对脚踝均偏右，远侧 66.66 px，近侧 40.52 px。 |

## 从画布复现

![画布 01 实际结果，左下为透明立绘与骨架，右下为拆件、八帧步态与报告](v02_character_rig_3q/canvas.jpg)

1. 在已加载本地节点的 ComfyUI 中打开 `GameAsset_Char_01_从零起稿到2D骨骼拆件.json`。若服务在更新前已启动，先重启服务并刷新页面。两个角色节点的 `rig_view` 都选 `three_quarter_right`。
2. 保留 `examples/characters.csv`、`CHAR_MIRA_001`、首行起取 1 项、`use_art_notes=true`、`base_seed=48`。导表节点按角色 ID 派生实际种子 `2350797268`。Krea 2 Turbo 使用 896 × 1344、8 步、CFG 1、Euler / Simple，BiRefNet 生成透明前景，已有的 RTMPose 负责检测。
3. 运行一次。底部依次看透明稿、COCO 骨架、上下排列的拆件和试走分解图、检查报告。拆件和步态合用 `parts_sheet`，原四个输出端口与连线顺序保留。两处视角不一致会提示修正。姿态不合格时保留检测预览和原因，不发布新成品。
4. 画布沿用通用的 `canvas_character_rig` 输入。右向模式会自动分流到 `canvas_character_walk`，手动指定的其他运行名会保留。要重新制作正面参考，把两个下拉都切为 `front_apose`，可打开备份恢复原正面画幅与种子。只有正面模式会发布三视图用的输入图。

**实跑环境**　ComfyUI 0.46.0，前端 1.59.15，NVIDIA GeForce RTX 5090。模型均来自本机，检测文件为 `rtmpose-m_body7_256x192.onnx`。通过真实前端导入、检查全部 23 条连线、导出执行图，再交给本机服务。画布 01 有 20 个执行节点和 1 个说明框，无 `LoadImage`。任务 `123cbc53-a571-41d6-96e6-0f64ee0f74be` 成功，服务端起止事件相差 11.402 秒，含此次模型加载和归档，不含试稿时间。

**正式输出**　`<COMFYUI_ROOT>/output/GameAsset-Flow/canvas_character_walk/` 下的 `manifest.json` 已记录本次成品和各文件 SHA-256。成品子目录为 `characters/SSR/CHAR_MIRA_001/9cc73a85bff34770/`。

| 文件 | 内容 |
| --- | --- |
| `three_quarter_right.png`、`rig_preview.png`、`rig_report.json` | 透明基准图、骨点叠加和检查数据 |
| `parts/*.png`、`parts.json`、`parts_sheet.png` | 独立透明部件、裁剪框与旋转轴、拆件拼览 |
| `character_rig.psd`、`spine_skeleton.json` | 10 个透明图层和 14 根骨骼。导入时保持同级 `parts/` 目录，动画名 `walk` |
| `walk_cycle_sheet.png`、`walk_cycle.gif`、`walk_joints.png` | 1864 × 550 分解图、383 × 720 循环动图、1696 × 1260 局部检查图 |

**本机复核记录**　`<COMFYUI_ROOT>/output/GameAsset-Flow/_validation/v02_character_3q_walk/` 下保存画布原版备份 `canvas1_previous.json`、本次画布和执行图、`validation.json`、`probe_results.json`、`rejected/` 反例与截图。角色成品包 `Mira_Walk_3Q.zip` 仅保存在本机。

## 导出与回放核验

- 从后向前的 PSD 图层、部件索引、Spine slots 按同一顺序排列。左右以角色自身为准。

```text
upper_arm_l → lower_arm_l → calf_l → thigh_l → torso → head
            → calf_r → thigh_r → upper_arm_r → lower_arm_r
```

- 前景按肢体轴、手臂与躯干之间的空隙、髋部弧线分区。关节圆形外扩以 24 px 为基准，共享区拆分透明度。Pillow 读取 PSD 的 10 层名称、顺序与边界，另逐层解码与对应 PNG 对比。10 层按偏移叠合后和归档原稿比较，**可见区域 RGBA 不同的像素数为 0**。画布临时预览截断小数，归档时四舍五入，临时预览与原稿单通道最大相差 1 个灰阶。
- 核对 22 份成品文件的哈希。用独立矩阵复算静止骨架父子变换与附件位置，误差小于 0.001 px。按 [Spine 4.2 官方运行时的时间线读取逻辑](https://github.com/EsotericSoftware/spine-runtimes/blob/4.2/spine-ts/spine-core/src/SkeletonJson.ts#L648-L653) 写入旋转与位移。没有在 Spine 编辑器、Photoshop 或游戏引擎内做导入验收。
- 按原图真实锚点，从 10 张 PNG 和 Spine 轨道正向计算骨骼位置。大腿、膝部及手臂两侧错开半个周期，躯干与头部轻微跟随。按两靴底部轮廓调整骨盆高度与大腿起点。每 100 毫秒一帧，8 个独立姿势，0.8 秒处重复首姿用来闭环，GIF 不重复计入尾帧。
- 重新读取归档 PNG、`parts.json` 与 `spine_skeleton.json` 调用 `core.character_rig.render_walk_cycle`。GIF 逐字节相同，接触表和特写像素一致。8 帧在 Alpha ≥ 16 时各有 1 个八连通前景。这项检查只能发现脱开的部件，不能排除局部切口。
- 全套离线测试 **321 / 321**，单独排除新增文件重跑原测试 **280 / 280**。真实 CPU V3 冒烟注册 8 个节点，原有 4 条 API 工作流全部通过 `orchestrator validate`。

```sh
python -m pytest -q
python -m pytest -q tests/test_core_character_walk.py
python -m pytest -q --ignore=tests/test_core_character_walk.py
```

## 兼容性与范围

- 纯 CPU 入口 [character_rig.py](../core/character_rig.py) 与 [walk_cycle.py](../core/walk_cycle.py) 不依赖 ComfyUI 或 Torch。画布选项及预览位于 [V3 节点](../custom_nodes/comfyui_game_asset_nodes/nodes.py)，新增用例见 [步态测试](../tests/test_core_character_walk.py)。
- 老调用省略视角时保留正面接口。拿原正面稿和原关键点重新导出，计划签名仍为 `7c381986704d5fb4`，19 份文件哈希与原归档一致。
- 画布 02 在真实前端重新编译，19 个执行节点全部连线核对通过。文件与原正面输入图 SHA-256 保持不变。本次没有重新生成三视图。
- 本次仅验证路线 1。没有新增权重、改动场景、训练 LoRA、提交或推送 Git。保留原验收文档和发布包，暂停等待肉眼审查。
