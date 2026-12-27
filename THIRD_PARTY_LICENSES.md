# Third-Party Licenses & Notices

`GameAsset-Flow` original source code and documentation are licensed under the [MIT License](LICENSE).
This file lists bundled third-party components and external models/tools referenced by the workflows.

---

## 1. Bundled Frontend Libraries

### Three.js (r170)
Located in `custom_nodes/comfyui_game_asset_nodes/web/vendor/` (`three.module.min.js`, `OrbitControls.js`, `GLTFLoader.js`, `RoomEnvironment.js`, `BufferGeometryUtils.js`).

```text
The MIT License

Copyright © 2010-2024 three.js authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

---

## 2. External Models & Tools (Not Bundled / Not Redistributed)

This repository **does not bundle or redistribute** any model weights, Blender binaries, or Hunyuan3D source code. Users must obtain them independently from their official upstream repositories and comply with their respective license terms:

- **Tencent Hunyuan3D-2.1**:
  - Notice: *"Tencent Hunyuan 3D 2.1 is licensed under the Tencent Hunyuan 3D 2.1 Community License Agreement, Copyright © 2025 Tencent. All Rights Reserved. The trademark rights of 'Tencent Hunyuan' are owned by Tencent or its affiliate."*
  - Upstream License: https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1/blob/main/LICENSE
  - Key terms to review before use: 1,000,000 MAU commercial threshold, prohibition on using weights or outputs to train/improve other AI models, and territorial exclusion of the European Union (EU), United Kingdom (UK), and South Korea.
  - **Non-Affiliation Disclaimer**: `GameAsset-Flow` is an independent open-source project and is **not affiliated with, associated with, sponsoring, or endorsed by Tencent**.
- **Krea 2 Turbo**: Krea 2 Community License (https://huggingface.co/krea/Krea-2-Turbo)
- **Qwen3-VL / Qwen3.5 / Qwen-Image-VAE**: Apache-2.0 (https://huggingface.co/Qwen)
- **SAM 2.1** & **DINOv2**: Apache-2.0 (Meta)
- **BiRefNet**: MIT License (https://huggingface.co/ZhengPeng7/BiRefNet)
- **RTMPose / MMPose**: Apache-2.0 (https://github.com/open-mmlab/mmpose)
- **Blender**: GNU GPL v3 (invoked out-of-process as a user-installed CLI executable; not bundled)
- **ComfyUI**: GNU GPL v3 (host application)
