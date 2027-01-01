# 第三方软件与模型许可声明 (Third-Party Licenses & Notices)

本轻量化整合包**不包含、不预打包**任何闭源二进制运行时（`tela.exe` / CUDA DLLs）或第三方预训练模型权重文件。
所有运行时、插件与模型均由用户通过官方上游或公开镜像站自行按需拉取，并各自受其原始协议约束：

## 1. 推理运行时 (Runtime)
- **Sfumato AI — Tela (`sfumato-ai/tela`)**
  - 仓库：https://github.com/sfumato-ai/tela
  - 许可：**Business Source License 1.1 (BSL-1.1)**（2030-12-07 起转为 Apache-2.0）
  - 关键边界：个人非商用、非营利学术科研、以及合并年营收/累计外部融资/年度预算低于 **100 万美元**的个人或机构可免费使用；不得向超过该门槛的第三方提供托管推理或竞争性通用云端推理 API；保留官方包内附带的 `LICENSE`、`LICENSE.LGPL-2.1`（动态链接的 LGPL v2.1 FFmpeg 5.1）与 `THIRD_PARTY_NOTICES.txt`（含 NVIDIA CUDA Toolkit EULA）。

## 2. ComfyUI 插件 (Custom Nodes)
- **ComfyUI-Mie-Tela** — MIT License — https://github.com/MieMieeeee/ComfyUI-Mie-Tela
- **ComfyUI-KJNodes** — GPL-3.0 — https://github.com/kijai/ComfyUI-KJNodes
- **ComfyUI-Impact-Pack** — GPL-3.0 — https://github.com/ltdrdata/ComfyUI-Impact-Pack
- **ComfyUI-Impact-Subpack** — GPL-3.0 — https://github.com/ltdrdata/ComfyUI-Impact-Subpack
- **ComfyUI-VideoHelperSuite** — GPL-3.0 — https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite
- **ComfyUI_essentials** — GPL-3.0 — https://github.com/cubiq/ComfyUI_essentials
- **ComfyUI_LayerStyle** — MIT License — https://github.com/chflame163/ComfyUI_LayerStyle

## 3. 预训练模型权重 (Pretrained Model Weights — 由用户自行拉取)
- **MiniMax-H3 FL2VA / Video VAE / Audio VAE** — **MiniMax H3 Community License Agreement**
  - 上游：https://huggingface.co/Comfy-Org/MiniMax-H3 / https://huggingface.co/sfumato-ai/MiniMax-H3-NVFP4
- **Qwen3-VL-32B Text Encoder** — **Apache License 2.0**
  - 上游：https://huggingface.co/Comfy-Org/MiniMax-H3
- **MiniMax-H3 FL2V Turbo 8-step LoRA** — **Apache License 2.0 / LightX2V**
  - 上游：https://huggingface.co/lightx2v/Minimax-h3-Turbo
- **RelayVSR x2 & Flash VAE** — **Comfy-Org / RelayVSR Upstream License**
  - 上游：https://huggingface.co/Comfy-Org/RelayVSR
- **SeedVR2 3B & EMA VAE** — **Apache License 2.0 (ByteDance-Seed)**
  - 上游：https://huggingface.co/Comfy-Org/SeedVR2
- **RIFE v4.25** — **MIT License**
  - 上游：https://huggingface.co/Comfy-Org/Frame-Interpolation
- **YOLOv8 Face & Person Segmentation (`face_yolov8m.pt`, `person_yolov8m-seg.pt`)** — **AGPL-3.0** (Ultralytics / Bingsu)
  - 上游：https://huggingface.co/Bingsu/adetailer

## 4. 免费开源声明
本整合包永久免费开源分享，**严禁任何个人或机构将其打包收费、倒卖、设群费或用于任何付费捆绑分发**。
