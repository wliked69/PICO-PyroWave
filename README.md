<div align="center">

# PICO-PyroWave

**面向 PICO Space Pro（PSP）的纯免 Root、90 Hz、5.6K 4:4:4 注视点无线 PCVR 串流方案**

基于 PyroWave 帧内小波编解码 + Vulkan GPU 编解码 + 独立 OpenXR 运行时（PPXR 免 SteamVR）/ ALVR 串流架构，<br/>
支持跨显卡（AMD / NVIDIA / Intel）PC 快速编码、头显端 Adreno 免 Root 深度加速、待机透视大厅与现代深色极简中文控制台。

[![Latest Release](https://img.shields.io/github/v/release/wliked69/PICO-PyroWave?label=Release&color=0070BA)](https://github.com/wliked69/PICO-PyroWave/releases/latest)
[![License](https://img.shields.io/badge/license-MIT-3B8C6E)](LICENSE)

[**下载安装**](#-下载安装) ·
[**内置预设**](#-内置串流预设与分辨率) ·
[**PSP 实测数据**](#-pico-space-pro-实测数据) ·
[**快速上手**](#-快速上手) ·
[**常见问题**](#-常见问题与排障) ·
[**从源码构建**](#-从源码构建)

</div>

---

## ✨ 核心特性（专为 PICO Space Pro 打造）

| 模块 | 核心能力 |
| --- | --- |
| 🥽 **5.6K 双投影注视点渲染（PDF2）** | 支持单眼虚拟 **5120×5120 / 5600×5176**，由中心 **2304×2304** 原生密度高清裁切区 + **1536×1536** 背景双投影组合，打包为 **4928×4160 4:4:4 全色域 CDF 5/3（mode 7）**，获眼动权限后在私有局域网自动跟随视线移动高清区。 |
| 🚀 **头显端纯免 Root 深度加速** | 无需 Root、无需 KernelSU。Adreno 840 Vulkan 解码支持 **4 槽 `LinkedDeviceHost` 零拷贝直写上传**（UDP 接收流式校验并预建块偏移表，免整帧 `memcpy` 与二次扫描）+ **PDF2 模式 7 命令预录制（Producer Prerecord）** + 瓦片死区跳过 + 稀疏色度合成 + 批量反量化；GLES `P4PW_ATLAS_FAST_OPAQUE` 利用 `GL_EXT_sRGB_write_control` 对 **92.5% 不透明合成像素**跳过 `sRGB→Linear→sRGB` 三次 `pow(2.4)` 往返并消除动态向量索引；内置同设备原生 Vulkan PDF2 合成引擎（`pyroclient_create_vk_present` / `vk_atlas_present` SPIR-V，无 AHB/GLES，默认保持安全极速 GLES，支持 `debug.p4pw.vk_present=1` 实机 `XR_KHR_vulkan_enable2` 探针）；默认免 Root 自动相位锁定（`-500 µs`）稳满 **90.0 FPS**。 |
| 🖥️ **跨显卡通用 PC 端深度编码与渲染提速** | 无显卡型号白名单，面向 **AMD / NVIDIA / Intel** 全系显卡：**FrameRender 混合裁剪（Hybrid Atlas）**利用精确 Scissor 仅渲染 2 个 `2304×2304` 中心高清区（砍掉 **81.69%** 11200×5176 中间绘制面积与 ~189 MB/帧写带宽，中心 0 LSB），外围 `1536×1536` 背景直接在线性光下按精确投影顶点面积盒滤采样原始游戏纹理（零串眼、支持翻转/SBS/独立双眼）；**Host 双槽 RAII 零拷贝交接**（`pyrowave_encoder_acquire_pdf2_lease` + `VideoPayload::Leased`）消灭每帧 2.64 MB 同步 `pack_dfe` `memcpy`；跳过每帧 293 MB 无谓 D3D11 清屏 + 绑定纹理所有者的 D3D11 SRV 缓存 + 无锐化零分支着色器；Vulkan 编码器采用 **16-bit RDO 代际标记**与精确尾字节补零（消灭每帧 **36.2 MB** 无效显存清零）、**CDF 5/3 窄外框（`APRON=2`）+ PDF2 L0–L3 DWT 护边跳过**、**Quant 整数位掩码重建 + 合并子组归约**、**32×32 细粒度死区跳过**、Vulkan `ImageView` 缓存与固定 CSF 权重预计算；传输层 **3 路并行硬件 CRC32C**；控制台最小化/失焦后台零重绘零轮询。 |
| 📡 **高带宽低延迟传输（PWS2）** | UDP 帧级 pacing + Windows UDP 分段批量发送（GSO）+ O(1) `Protection::Off` 快速通道 + 4 槽接收端帧缓冲池；固定码率可调 **100–4000 Mbps**，实测在 Wi-Fi 7 6 GHz 320 MHz 下稳定跑满 **2200 Mbps**。 |
| 🔌 **SteamVR 默认推荐 + 可选独立 OpenXR（PPXR）** | 默认推荐通过 **SteamVR OpenXR** 游玩（兼容性最佳，覆盖全部 SteamVR / OpenVR 与 OpenXR 游戏）；同时内置独立 PC 端 OpenXR 运行时 **PPXR**（`driver_alvr_server.dll` 导出 `xrNegotiateLoaderRuntimeInterface` + `ppxr_openxr.json`），支持 **D3D11 / D3D12 / Vulkan** 原生 OpenXR 游戏免 SteamVR 直连 PyroWave 90 Hz / 5.6K 4:4:4 管线，控制台支持可靠提权、回读核验与一键切回 SteamVR / 恢复原运行时。 |
| 🪟 **待机透视大厅（Passthrough Lobby）** | 未进入 VR 串流时，头显端自动启用 OpenXR `ALPHA_BLEND` 真实环境透视（无 `ALPHA_BLEND` 时自动回退独立透视层）+ 悬浮深色毛玻璃中文提示卡片，彻底告别待机黑屏；进入 VR 游戏串流后无缝切回不透明低延迟画面。 |
| 🎨 **现代深空石墨中文控制台** | 全新深空石墨圆角卡片设计系统 + 纯矢量线性图标与品牌徽标 + 分段胶囊设置导航 + 开关拨片 + 带顶部微光条的 4 项实时监控 KPI 卡片与网格曲线图；电脑端与头显端 VR 菜单/性能浮窗全简体中文；完整适配 PICO 无环手柄与眼动追踪（`EYE_TRACKING`）。 |

### 端到端数据链路

```mermaid
flowchart LR
    subgraph PC["🖥️ Windows PC (AMD / NVIDIA / Intel)"]
        A[PPXR OpenXR 免 SteamVR / SteamVR 渲染帧] --> B[D3D11 PDF2 Atlas<br/>3×R8 YCbCr 4:4:4] --> C[PyroWave Vulkan 快速编码<br/>Timeline 重叠 + 死区跳过 + 原子直出]
    end
    subgraph Link["📡 私有局域网 (Wi-Fi 6E / Wi-Fi 7)"]
        D[PWS2 UDP 整帧 pacing<br/>100–4000 Mbps]
    end
    subgraph PSP["🥽 PICO Space Pro (免 Root)"]
        E[4 槽 FramePool 组帧] --> F[Adreno Vulkan 稀疏解码<br/>mode 7 · LinkedDeviceHost] --> G[AHardwareBuffer] --> H[GLES 原生特化合成<br/>P4PW_ATLAS_NATIVE] --> I[OpenXR 双投影上屏]
    end
    C --> D --> E
```

---

## 📦 下载安装

请始终从同一次 [Release](https://github.com/wliked69/PICO-PyroWave/releases/latest) 配对下载电脑端与头显端，避免混用不同版本：

| 文件 | 说明 |
| --- | --- |
| 🖥️ [**PICO-PyroWave-Windows.zip**](https://github.com/wliked69/PICO-PyroWave/releases/latest/download/PICO-PyroWave-Windows.zip) | Windows 服务端控制台（`ALVR Dashboard.exe`）、独立 OpenXR 运行时（`ppxr_openxr.json`）、SteamVR 驱动与 PyroWave 编码库 |
| 🥽 [**PICO-PyroWave.apk**](https://github.com/wliked69/PICO-PyroWave/releases/latest/download/PICO-PyroWave.apk) | PICO Space Pro 头显端（`io.github.jms1717.p4pw`，`arm64-v8a`，16 KiB 页对齐） |
| 🔐 [**SHA256SUMS.txt**](https://github.com/wliked69/PICO-PyroWave/releases/latest/download/SHA256SUMS.txt) | 发行包 SHA-256 校验值 |
| 📄 [**PROVENANCE.json**](https://github.com/wliked69/PICO-PyroWave/releases/latest/download/PROVENANCE.json) | 对应源码 commit、工具链与 `.so` 16 KiB 对齐记录 |

---

## 🎛️ 内置串流预设与分辨率

Windows 端控制台已移除全部非 PICO Space Pro 的串流选项与有线连接入口，仅保留 4 档专注 PICO Space Pro 的 **90 Hz / 1300 Mbps / 4:4:4** 预设（**设置 → 预设 → 串流预设** / 头显内长按双摇杆打开设置菜单）：

| 串流预设（中文控制台） | 头显菜单简称 | 单眼分辨率 | 刷新率 / 编码 / 色度 | 预设码率（可调 100–4000 Mbps） | 说明 |
| --- | --- | --- | --- | ---: | --- |
| **PICO Space Pro 5.6K 双层注视点 (1300 Mbps 4:4:4)**（默认推荐） | `5.6K 双层 1300` | 虚拟 **5600×5176**（1.08:1 原生比例），中心高清区 **2304×2304** + 背景 **1536×1536** | 90 Hz · CDF 5/3 · 4:4:4 · 全范围 BT.709 | **1300 Mbps** IP 上限（Wi-Fi 7 可拉至 2200 Mbps） | 默认开箱配置，获眼动权限后在私有局域网自动跟随视线；默认游戏渲染 4K（可按显卡自由调整） |
| **PICO Space Pro 5K 双层注视点 (1300 Mbps 4:4:4)** | `5K 双层 1300` | 虚拟 **5120×5120**，中心高清区 **2304×2304** + 背景 **1536×1536** | 90 Hz · CDF 5/3 · 4:4:4 · 全范围 BT.709 | **1300 Mbps** IP 上限 | 方形 5K 双层注视点档位 |
| **PICO Space Pro 4K 眼动 DFE (1300 Mbps 4:4:4)** | `4K 眼动 1300` | 展开 **3840×3840**（轻度周边压缩） | 90 Hz · CDF 5/3 · 4:4:4 · UDP | **1300 Mbps** IP 上限 | 单层眼动注视点渲染，较静态 4K 省约 13% 编码像素 |
| **PICO Space Pro 4K 纯单层 (1300 Mbps 4:4:4)** | `4K 单层 1300` | 固定 **3840×3840**（纯单层） | 90 Hz · CDF 5/3 · 4:4:4 · UDP | **1300 Mbps** | 不启用眼动与注视点压缩的纯单层 4K 档位 |

### 内置单眼分辨率与刷新率

- **单眼分辨率（5 档精简）**：`3K (3072×3072)` · `4K (3840×3840)`（游戏渲染默认） · `4.5K (4608×4608)` · `5K (5120×5120)` · `5.6K 双层 (5600×5176)`（串流默认）
- **刷新率**：`72 Hz` · `90 Hz`（默认）
- **界面精简**：一般用不到的编码器/网络/追踪底层参数已折叠至对应标签页的 **「高级设置与实验选项」**，所有 Quest 3 专属选项与有线连接页面已隐藏（完全兼容既有 `session.json`）。

> [!TIP]
> 更改串流分辨率请直接在控制台（或头显菜单）中调整，保持 SteamVR 渲染比例为 **100%**；修改双层注视点、刷新率、小波或抗丢包模式后约 2 秒会自动应用并按需重连/重启 SteamVR。

---

## 📊 PICO Space Pro 实测数据

以下全部数据均在 **PICO Space Pro（B3110 / Adreno 840，PICO OS 6，100% 免 Root）** 与 **Windows 11 独显主机** 上，以 **90 Hz · 5600×5176 虚拟单眼（PDF2 4928×4160 4:4:4 CDF 5/3 mode 7）· 2200 Mbps（单帧 2.64 MB）** 实测获得。

### 1. 头显端免 Root 解码与合成性能（Adreno 840）

独立编解码库 ABBA 实测（每组 350 帧预热 + 900 帧测量，单帧 2,643,620 字节 / 10,391 块；非 Root 普通 Shell）：

| 指标 | 优化前基线（完整解码） | 优化后（免 Root PDF2 稀疏解码） | 提升 |
| --- | ---: | ---: | --- |
| **Vulkan 解码 GPU 耗时（中位数）** | `6.45 ms` | **`4.20 ms`** | **−34.85%**（同进程配对 `6.23 → 4.14 ms`，无统计 `6.16 → 4.07 ms`） |
| **解码总墙钟耗时（Push + Record + GPU + Fence）** | `10.79 ms` | **`7.29 ms`** | **−32.39%**（Push `2.14 → 1.25 ms`，Record `1.44 → 0.93 ms`） |
| **GLES 眼图合成 GPU 耗时（实机串流）** | `~2.33 ms` | **`1.89 ms` p50**（max `1.97 ms`） | **−19%**（`P4PW_ATLAS_NATIVE` 原生特化着色器） |
| **实机串流帧率（90 Hz · 2200 Mbps · Wi-Fi 7 6 GHz）** | 存在 77–82 FPS 波动 | **稳满 90.0 FPS** | `selected = 90–91 /s`，`superseded = 0–1 /s`（默认免 Root 锁相 `-500 µs`） |
| **有效像素一致性（完整 vs 稀疏解码）** | 参考基准 | **0 差异 / 0 LSB** | 全部 **15,335,424 有效像素（46,006,272 样本）**，**PSNR +∞** |

### 2. PC 端跨显卡通用编码性能（90 Hz ABBA 240 帧）

基于标准 Vulkan 能力探测，对所有 AMD / NVIDIA / Intel 显卡自动生效；在独立旧/新编码库 90 Hz ABBA 对比中（每组后 180 帧计入，满载 `2,643,624` 字节/帧，双组均开启 Timeline 同步）：

| 指标（p50 均值） | 初始基线（仅开 Timeline） | 上一版（`f07a03d`） | 当前版本（PC 端深度优化 v2） | 累计变化 |
| --- | ---: | ---: | ---: | --- |
| **Vulkan 编码 GPU 耗时（p50 / p90）** | `1.136 ms` | `1.080 / 1.112 ms` | **`0.943 / 0.973 ms`** | **−17.0%**（较 `f07a03d` 再降 **−12.7%**；DWT `−17.8%`，Quant `−12.2%`） |
| **CPU `packetize` 打包拷贝** | `0.21–0.34 ms` | `0.000 ms` | **`0.000 ms`** | **完全消除**（GPU 原子直出密排整帧 + 借用视图直传） |
| **每帧无效显存清零** | `~330 MB/帧` | `36.2 MB/帧` | **`~0.25 MB/帧`** | 消灭 293 MB D3D11 清屏 + 36.2 MB Vulkan 清零 |
| **Atlas 渲染 → 整帧出包（p50 / p90）** | `2.624 ms` | `2.163 / 2.441 ms` | **`2.019 / 2.235 ms`** | **−23.1%（−0.61 ms）**（较 `f07a03d` 再降 **−0.14 ms / p90 −0.21 ms**） |
| **含传输层拷贝总耗时（p50 / p90）** | `2.721 ms` | `2.297 / 2.562 ms` | **`2.148 / 2.363 ms`** | **−21.1%（−0.57 ms）**（另附 3 路并行硬件 CRC32C 加速发包与收包） |
| **Host 双槽 RAII 零拷贝交接（2.64 MB / 90 Hz ABBA）** | `133.0 / 237.0 µs`（同步 `memcpy`） | `133.0 / 237.0 µs` | **`6.1 / 8.7 µs`** | **−95.4%（−126.9 µs）**；全编码+交接 `1.865 → 1.702 ms`（**−0.163 ms**），0 字节差异 |
| **D3D11 合成 + Atlas 构建（Hybrid Scissor ABBA）** | `0.956 ms`（5.6K 1:1）<br/>`1.210 ms`（4K 5-tap 升采样） | 同左 | **`0.626 ms`**（5.6K 1:1）<br/>**`0.442 ms`**（4K 5-tap 升采样） | **−34.5%（−0.330 ms）** / **−63.5%（−0.768 ms）**；中心 `2×2304×2304` **0 LSB**，SBS **0 串眼** |
| **像素零差异门禁** | Timeline & `cpu_event` | 8/8 PASS + 4/4 ABBA | **8/8 PASS + 4/4 ABBA + SPIR-V 验证** | 全部 **46,006,272 样本 0 LSB 差异，PSNR +∞** |

> 完整实验记录与复现命令见 [docs/HANDOFF.md](docs/HANDOFF.md)、[docs/PICO-DUAL-INSET.md](docs/PICO-DUAL-INSET.md) 与 [docs/PICO-PHASE-B.md](docs/PICO-PHASE-B.md)。

---

## 🚀 快速上手

### 环境要求
- **头显**：PICO Space Pro（PICO OS 6），无需 Root。
- **电脑**：Windows 10/11，支持 D3D11–Vulkan 互操作的独立显卡（AMD / NVIDIA / Intel 均可）；游玩 OpenXR 游戏可直接启用内置 **PPXR（免 SteamVR）**，游玩 OpenVR 游戏需安装 SteamVR。
- **网络**：建议电脑使用 2.5 Gbps / 千兆有线连接路由器，头显连接近距离 **Wi-Fi 7（6 GHz 320 MHz）** 或 **Wi-Fi 6E（6 GHz）** 私有局域网。

### 安装与连接步骤
1. **关闭 SteamVR**，将 `PICO-PyroWave-Windows.zip` 解压到独立目录（不要覆盖旧版目录以便回退）。
2. 运行目录中的 **`ALVR Dashboard.exe`**：
   - **默认推荐（SteamVR 模式）**：在 **安装** 页点击 **注册 ALVR 驱动**（如有冲突的旧 ALVR 驱动请先移除），在侧边栏或 **设备** 页点击 **启动 SteamVR**，即可获得覆盖全部 SteamVR / OpenVR 与 OpenXR 游戏的最佳兼容性。
   - **可选实验（PPXR 独立 OpenXR，免 SteamVR）**：如需免启动 SteamVR 直连原生 OpenXR 游戏，可在 **设备** 或 **安装** 页的 **OpenXR 运行时** 卡片点击 **切换至 PPXR（免 SteamVR）**（确认管理员授权后自动备份原 OpenXR 运行时并回读核验），之后直接启动原生 OpenXR 游戏即可直连串流。
     > [!WARNING]
     > **PPXR OpenXR 兼容性提示**：
     > 1. 仅适用于**原生 OpenXR 游戏**；基于旧版 OpenVR / SteamVR API 的游戏仍需启动 SteamVR。
     > 2. 部分强依赖 SteamVR / Meta 专有 OpenXR 扩展、特殊多通道提交或严格反作弊校验的游戏，可能出现无法启动、画面异常、闪退或手柄按键映射不完整等兼容问题。
     > 3. 遇到任何不兼容均可随时在控制台一键点击 **「切回 SteamVR（默认）」** 或 **「恢复备份」** 无损还原（绝不改动 `steamvr.vrsettings`）。
3. 通过 ADB 或头显文件管理器安装 **`PICO-PyroWave.apk`**（包名 `io.github.jms1717.p4pw`）。
4. 在头显中打开 **PICO PyroWave**（待机时以真实环境透视大厅 + 毛玻璃卡片呈现），首次启动请授予 **眼动追踪** 权限；在电脑端控制台 **设备** 页面点击 **信任设备**。
5. 在控制台 **设置 → 预设 → 串流预设** 中按网络带宽选择预设（默认已配置为 **PICO Space Pro 5.6K 双层注视点 (1300 Mbps 4:4:4)** + **4K 游戏渲染分辨率**，Wi-Fi 7 高带宽可将码率进一步上调至 2200 Mbps）。
6. **头显内快捷操作**：
   - **同时轻按左右摇杆**：切换性能浮窗（精简 → 完整 → 隐藏）。
   - **同时长按左右摇杆约 0.7 秒**：打开头显内设置菜单，可直接切换预设、双层注视点开关、刷新率、码率、分辨率与浮窗模式。

### 可选环境变量与头显排障开关

| 开关（Windows 服务端环境变量 / 头显 `setprop`） | 作用 |
| --- | --- |
| `ALVR_P4PW_GPU_SYNC=0` | 强制关闭 PC 端 D3D11→Vulkan Timeline 异步重叠，回退至 `cpu_event` 同步 |
| `ALVR_P4PW_PC_FAST=0` | 强制关闭 PC 端 PDF2/4K GPU 原子直出零拷贝路径，回退至标准编码打包 |
| `ALVR_P4PW_SKIP_CLEAR=0` | 强制恢复 PC 端每帧 D3D11 RTV 冗余清屏 |
| `PYROWAVE_RDO_GENERATION=0` | 强制恢复 PC 端 Vulkan 编码器每帧 33.56 MB `bucket_buffer` 全量清零 |
| `PYROWAVE_DWT_NARROW_APRON=0` | 强制回退 CDF 5/3 前向 DWT 外框至默认 `APRON=4` |
| `PYROWAVE_DWT_SKIP_GUTTERS=0` | 关闭 PDF2 前向 DWT L0–L3 护边死区跳过 |
| `debug.p4pw.zero_copy_upload=0` | 关闭头显端 4 槽 `LinkedDeviceHost` 零拷贝直写上传，回退至主机 RAM 组装 |
| `debug.p4pw.pdf2_prerecord=0` | 关闭头显端 PDF2 模式 7 命令预录制（Producer Prerecord） |
| `debug.p4pw.fast_srgb_bypass=0` | 关闭头显端 92.5% 合成像素 sRGB `pow(2.4)` 跳过路径 |
| `debug.p4pw.vk_present=1` | 实验性探针：启用头显端原生 OpenXR Vulkan 呈现能力握手诊断（未验证环境自动安全回退极速 GLES） |

---

## 🧰 常见问题与排障

| 现象 | 排查方式 |
| --- | --- |
| **高码率下画面卡顿或延迟累积** | 说明固定码率超过当前无线链路有效吞吐。将固定码率下调至实际测速的 70–85%，或开启抗丢包（如 `XOR 冗余（每 8 包）`）。 |
| **显卡跑不动 5.6K 渲染** | 在控制台将 **游戏渲染分辨率** 调至 `4K (3840×3840)` 或 `3K`，同时可保留双层注视点串流以保持清晰锐度。 |
| **眼动注视点未随视线移动** | 确认头显已授予 `com.picovr.permission.EYE_TRACKING` 权限，且电脑与头显位于同一私有局域网内。 |
| **覆盖安装 APK 失败** | 仅同一签名证书构建的 APK 可直接覆盖安装；请核对 `APK-CERTIFICATE.txt` 中的 SHA-256 指纹，或先备份设置后卸载重装。 |
| **启用 PPXR 后个别游戏闪退、黑屏或按键异常** | PPXR 为实验性独立 OpenXR 运行时，部分依赖 SteamVR / Meta 专有扩展、OpenVR 接口或严格反作弊的游戏可能不兼容；请在控制台 **设备 / 安装** 页一键点击 **切回 SteamVR OpenXR** 或 **恢复备份运行时** 后改用 SteamVR 启动该游戏。 |
| **切回其他串流软件** | 关闭 SteamVR，在 SteamVR **管理加载项** 中停用 ALVR 即可，不会修改 `steamvr.vrsettings` 以外的其他串流驱动。 |

---

## 🧪 从源码构建

本仓库采用锁定上游 commit（[`sources.lock.json`](sources.lock.json)）+ 补丁链（`patches/`）构建，完整重建纯 PICO 产物：

```powershell
# 1. 校验补丁链与着色器清单
python -m pytest tests -q
python tools/pico/build_pico.py verify

# 2. 运行 Native + Rust 单元测试
python tools/pico/build_pico.py test

# 3. 构建配对的 PICO APK 与 Windows 服务端 ZIP
python tools/pico/build_pico.py build
```

详细工具链与签名配置请见 [docs/PICO-PHASE-A.md](docs/PICO-PHASE-A.md) 与 [docs/LOCAL-BUILD.md](docs/LOCAL-BUILD.md)。

---

## 🙏 致谢与许可

本项目基于 [ALVR](https://github.com/alvr-org/ALVR)、[PyroWave](https://github.com/Themaister/pyrowave) / [Granite](https://github.com/Themaister/Granite) 以及上游开源仓库 [JMS1717/Quest3-Pyrowave](https://github.com/JMS1717/Quest3-Pyrowave) 二次开发并专注于 PICO Space Pro 适配。

本仓库改动遵循 **MIT License**（见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)），上游依赖保留各自开源协议（已随 Windows 发行包打包于 `LICENSES/` 目录）。
