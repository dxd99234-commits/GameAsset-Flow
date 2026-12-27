# 弥菈的右向步态复审 · 手部、关节补面与语义拆层

**本次选择**　采用 10 层活动关节补面版。两手自然收拢，胸针完整留在躯干，近髋缺口在试走中闭合。Qwen 的 4 层和 6 层输出都把披肩与其他衣物混在一起。建议重点复审第 5 帧近肩的布纹折线和第 7 帧的膝窝。

![新版 8 帧原地行走](v02_character_rig_3q_v2/04_walk_cycle.gif)

[手与胸针对照](v02_character_rig_3q_v2/01_hands_and_parts.png)　·　[所有语义图层](v02_character_rig_3q_v2/02_qwen_layered_eval.png)　·　[肩、髋、膝放大](v02_character_rig_3q_v2/03_walk_joints_compare.png)　·　[同稿复切](v02_character_rig_3q_v2/03b_same_pose_control.png)　·　[8 帧分解表](v02_character_rig_3q_v2/04_walk_cycle_sheet.png)

## 01　先查手，再拆件

![两组手部、远臂与躯干，以及新版十个部件](v02_character_rig_3q_v2/01_hands_and_parts.png)

从文字表重新起稿。要求指节轻曲、拇指向前内收，近手以手背朝向镜头。缩小披肩覆盖范围，保留靛蓝披肩、赤褐短卷发和中央双帆胸针。旧稿仅用来比较，不作为生成参考。

- 开发筛选时共保存 28 份不同提示词与种子的临时透明预览。用最终姿态规则回测，8 份通过。其中选一份双眼和衣饰可读、手臂留有空隙的配置做正式视觉验收。没有把这 8 份都算作手检通过。
- 最终画布以 `CHAR_MIRA_001`、`base_seed=40`、实际种子 `2350797260` 运行。Krea 2 Turbo 生成 896 × 1344 全身图，8 步，CFG 1。BiRefNet 分离前景，RTMPose 返回 17 点。15 个必检点的最低分为 0.728241，门槛为 0.35。远近腕部净空分别为 70、108 px。
- 姿态通过后，按腕、肘的位置裁出双手，保留画面左右关系。使用本机 `qwen3vl_4b_fp8_scaled.safetensors` 和原生 `TextGenerateV2`，关闭随机采样与思考模式。两手都要可辨认，任一手有外翻摊掌、反向拇指或明显畸形都拦截。缺字段、重复键、非布尔值和解析失败也拦截。
- 旧稿在相同复核条件下同时触发 `palm_to_camera:near` 与 `palm_to_camera:far`。新稿两手均通过。肉眼能看到近手指节与收拢的拇指，远拳的指缝仍较简略。模型不能从被遮挡的部分证实每一根手指的形状。新旧原始回答分别在成品的 `hand_review.json` 与复核目录的 `review/old/review.json`。
- 胸针检查使用**同一张新稿**。取左上角为原点，检查 x=419–550、y=280–395，按 R>156、G>121、B<230、Alpha>80 计数。原切法在远上臂重复出现 818 个亮色像素。新切法在躯干保留全部 2,531 个样本，两侧上臂均为 0。这个取样框仅用于验收，拆件代码按肩、颈与骨盆的相对位置确定保护区。

## 02　语义拆层能否单独拿出披肩

![Qwen-Image-Layered 两组未挑选的原始输出](v02_character_rig_3q_v2/02_qwen_layered_eval.png)

两次都用已通过手检的同一份透明稿，输入文件 SHA-256 为 `6dc792fabe0ca84387a05490e351b79e336e71227e4a75b89b39b1ea0c23d32a`。从前端编译画布 03，用原生 `EmptyQwenImageLayeredLatentImage`、`ReferenceLatent` 与专用 VAE 推理。输入按面积缩放至 512 × 768。固定种子 42、20 步、CFG 2.5、Euler / Simple，第二次只改层数。保留所有原始 RGBA，拼图按输出顺序等比例缩放。底图方格仅用于辨识透明度。

| 实跑 | 服务端耗时 | 逐层观察 |
| --- | ---: | --- |
| 4 层 | 53.115 秒 | ① 近乎全透明，最大 Alpha 仅 4。② 脸、手与半透明人形。③ 头发、披肩、衣裤和靴子在同层。④ 线稿。 |
| 6 层 | 66.629 秒 | ① 白色人形。② 人物与灰调服装。③ 披肩、袖子和部分靴子。④ 腰部、长裤等。⑤ 靴子和裤腿的深色碎块。⑥ 轮廓线与局部阴影。 |

6 层结果的第 3 层最接近目标。以 Alpha ≥ 128 计算，这层有 37,771 个有效像素，其中 12,662 个位于 y ≥ 560 的下部区域，占 33.5%。放大可见两只靴子的纹理。第 2 层仍有披肩的灰色轮廓，不能当作干净的肩袖底图。若直接叠到躯干，手臂和脚运动时会留下第二套衣袖与靴子。此次未把这些层传入 `extra_layers`，没有制作虚假的 11 层成品。结论只适用于本次角色、提示词和参数。

4 层任务为 `cbc34ace-6b2e-4374-839b-72abaa1f3a9f`，6 层任务为 `8f95d0d5-7714-450c-9d23-d04df28968ec`。后一轮复用了前 14 个输入、编码及条件节点的缓存。两条记录不能用来估算每增加一层的固定耗时。原图在复核目录的 `layered_4/`、`layered_6/`，每组 `validation.json` 记录文件名、尺寸、透明度范围和 SHA-256。

验收要求是披肩轮廓完整、没有夹带脸和躯干、下方肩袖有可用的填充，并且合回原稿后位置和颜色可靠。图层张数本身不能说明是否满足这些条件。

## 03　旋转时，缺口是否还在

![同一原稿分别使用原切法和新版切法](v02_character_rig_3q_v2/03b_same_pose_control.png)

**先排除换稿的影响。** 上图使用同一透明稿、同一组关节与相同步态曲线。右大腿前抬时，原切法在上衣和大腿之间露出明显的三角形背景。新版用裤料补出近髋圆弧，把腿根放在上衣下方，图中缺口已经闭合。近肩的尖角变圆，仍能看到披肩和袖子一起转动。左右膝盖弯折处比原版连续，膝窝还有明暗分界。

![初版与新版走路时的双肩、双髋与双膝](v02_character_rig_3q_v2/03_walk_joints_compare.png)

上图每组先初版、后新版。第 1 帧看近髋，第 3、7 帧看屈膝，第 5 帧看近肩。两版分别从文字起稿，站姿、手势和衣料褶皱有差别。

- 从真实骨轴的多个垂直截面估算宽度，围绕旋转轴做圆弧和短胶囊。沿衣料方向反向延展纹理，再按距离柔化。被挡住的面根据前后关系补在子件或父件上。前臂在上时补上臂后面的肘窝，头部在上时补颈部，裤腿在下时补裤料。此次没有额外运行局部重绘。
- 新版将近侧大腿根也放到短上衣后面。近腿仍在远腿之前，近臂在躯干之前。由后到前的 10 层为 `upper_arm_l → lower_arm_l → calf_l → thigh_l → calf_r → thigh_r → torso → head → upper_arm_r → lower_arm_r`。
- `parts.json` 记录 9 处的估算半径和补面区域。双髋半径约 69.66 / 74.52 px，双膝约 55.08 / 56.70 px。使用单帧纹理推测隐藏面，无法恢复原画未画出的真实褶皱。

## 04　动画与归档

![新版 8 帧分解表](v02_character_rig_3q_v2/04_walk_cycle_sheet.png)

- Spine 4.2 轨道 `walk` 有 8 个独立姿势，0.8 秒处回到首姿，GIF 每帧 100 毫秒。两次接触时脚底等高，近远膝的水平位置交替。手掌随前臂，靴子随小腿，未单独绑定手指或脚踝。接入实际游戏移动速度后仍需检查滑步。
- 真机初跑时，低透明度连接把袖口边缘的 1 个像素分给了躯干。修复后重新执行整张画布。8 帧在 Alpha ≥ 16 时均只有一个八连通前景，未发现脱开的部件。这个检查不保证衣料纹理完全连续。
- 最终任务 `ddcada78-81bf-40ef-9dec-7a6e90c463ee`，服务端起止事件相差 **12.111 秒**，含手部视觉复核与成品导出。该值为单次记录。
- 核验 24 份文件哈希。PSD 以 Pillow 读取 10 个图层的名称和边界，独立解码的每层像素与 PNG 对应。原位叠合可见 RGBA 差为 **0 像素**。独立矩阵复算附件偏移误差低于 0.001 px。重新读取 PNG 与 Spine 数据回放，GIF 字节和两份检视图像素均与导出结果一致。未在 Photoshop、Spine 编辑器或引擎中实际导入。

## 复现与本机位置

本次使用 Windows、ComfyUI 0.46.0、前端 1.59.15 和 GeForce RTX 5090。两张画布都在 `<COMFYUI_ROOT>/user/default/workflows/`。运行中的旧服务需要重启并刷新页面才能识别更新。

1. 打开 `GameAsset_Char_01_从零起稿到2D骨骼拆件.json`。两个视角选项均为 `three_quarter_right`。保留从文本编码器到骨骼节点的 `hand_clip` 连线，它在通过姿态检查后启用本机手检与补面。旧版无此连线的调用仍保留原拆法。画布直接显示合并的拆件与步态预览。
2. 打开 `GameAsset_Char_03_QwenLayered语义拆层.json`。默认输入为 `Mira_Refined_3Q.png`，与本次归档立绘逐字节相同。先用默认 4 层，再把 `layers` 改为 6。若更换角色稿，重新在 LoadImage 里选择新的透明原图，避免误用旧结果。
3. 画布 02 和三视图用正面图未改动，均复核 SHA-256。旧的 3/4 行走成品也保留在独立目录。

| 内容 | 本地相对位置，以 `<COMFYUI_ROOT>/output/GameAsset-Flow/` 为起点 |
| --- | --- |
| 归档清单 | `canvas_character_walk_refined/manifest.json` |
| 角色包 | `canvas_character_walk_refined/characters/SSR/CHAR_MIRA_001/208af3a2da2e4d21/` |
| 原始拆层 | `QwenLayered/`，两组对应关系及校验值见复核目录 |
| 复核目录 | `_validation/v02_character_3q_refined/`，含手检原文、两次拆层验证清单、同稿对照、工作流备份和 `Mira_Refined_3Q.zip` |

### 仅下载的 3 份权重

[Comfy-Org 分层仓库](https://huggingface.co/Comfy-Org/Qwen-Image-Layered) 与 [Comfy-Org 文本编码器仓库](https://huggingface.co/Comfy-Org/Qwen-Image_ComfyUI) 的元数据均标记 Apache-2.0。[上游模型说明](https://huggingface.co/Qwen/Qwen-Image-Layered) 也标记 Apache-2.0。原分层仓库的 `_ComfyUI` 链接已重定向。下列地址锁定实际下载的提交，目标路径均相对于 `<COMFYUI_ROOT>/models/`。

- [`diffusion_models/qwen_image_layered_fp8mixed.safetensors`](https://huggingface.co/Comfy-Org/Qwen-Image-Layered/resolve/02130716aaf54a36f84c9fcfa8a373ab06284e2b/split_files/diffusion_models/qwen_image_layered_fp8mixed.safetensors)，20,533,591,821 字节。SHA-256 为 `e68c406b1bc08c97382a46dce6ed46699bc18a0f50422d97952ee4e8b63ad50a`。
- [`vae/qwen_image_layered_vae.safetensors`](https://huggingface.co/Comfy-Org/Qwen-Image-Layered/resolve/02130716aaf54a36f84c9fcfa8a373ab06284e2b/split_files/vae/qwen_image_layered_vae.safetensors)，253,816,616 字节。SHA-256 为 `c5320595fc61859ccdd0282184208f7b781c983b8ce4c6bc3e7723a807d3d28d`。
- [`text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors`](https://huggingface.co/Comfy-Org/Qwen-Image_ComfyUI/resolve/1f12b17be14c89b026c51a91d67c32f84bb047bc/split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors)，9,384,670,680 字节。SHA-256 为 `cb5636d852a0ea6a9075ab1bef496c0db7aef13c02350571e388aea959c5c0b4`。

总计 30,172,079,117 字节。逐份核对官方 LFS SHA-256 后保存。均在本机模型目录，未加入项目仓库和审查包。

### 回归结果

完整离线测试 **360 / 360**。排除新增的两份测试文件后，原有 **321 / 321** 单独通过。真实 CPU 冒烟测试注册 8 个 V3 节点，4 条既有 API 工作流全部通过校验。

```sh
python -m pytest -q
python -m pytest -q --ignore=tests/test_hand_review.py --ignore=tests/test_joint_caps.py
```

实现见 [角色拆件与归档](../core/character_rig.py)、[圆头与材质补面](../core/joint_caps.py)、[手部取样与结果检查](../core/hand_review.py) 和 [画布节点](../custom_nodes/comfyui_game_asset_nodes/nodes.py)。两组新增用例见 [关节测试](../tests/test_joint_caps.py) 和 [手检测试](../tests/test_hand_review.py)。

本次只做角色修正与语义拆层实测。未改动场景、历史验收报告或 Phase 5 发布包，未训练 LoRA。Git 远端数为 0，未提交、未推送。停在角色视觉复审。
