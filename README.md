<div align="center">

# PICO-PyroWave

**面向 PICO Space Pro（PSP）的纯免 Root、90 Hz、5.6K 4:4:4 注视点无线 PCVR 串流方案**

基于 PyroWave 帧内小波编解码 + Vulkan GPU 编解码 + ALVR SteamVR 串流架构，<br/>
支持跨显卡（AMD / NVIDIA / Intel）PC 快速编码、头显端 Adreno 免 Root 深度加速与完整简体中文界面。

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
| 🚀 **头显端纯免 Root 深度加速** | 无需 Root、无需 KernelSU。Adreno 840 Vulkan 解码支持 PDF2 瓦片死区跳过 + 稀疏色度合成 + 批量反量化 + `LinkedDeviceHost` 单次直拷；GLES `P4PW_ATLAS_NATIVE` 原生特化渲染；默认免 Root 自动相位锁定（`-500 µs`）稳满 **90.0 FPS**。 |
| 🖥️ **跨显卡通用 PC 端快速编码** | 无显卡型号白名单，面向 **AMD / NVIDIA / Intel** 全系显卡：通过标准 Vulkan 1.1 能力探测自动启用 D3D11→Vulkan 共享 Timeline 信号量异步重叠（不支持自动回退 `cpu_event`）；跳过 25.2% 空白死区 workgroup，GPU 原子直出单一密排整帧缓冲并借用视图直传发送，将 CPU `packetize` 降至 **`0.00 ms`**。 |
| 📡 **高带宽低延迟传输（PWS2）** | UDP 帧级 pacing + Windows UDP 分段批量发送（GSO）+ O(1) `Protection::Off` 快速通道 + 4 槽接收端帧缓冲池；固定码率可调 **100–4000 Mbps**，实测在 Wi-Fi 7 6 GHz 320 MHz 下稳定跑满 **2200 Mbps**。 |
| 🇨🇳 **完整简体中文与原生体验** | 电脑端控制台与头显端 VR 设置菜单/性能浮窗全简体中文；完整适配 PICO 无环手柄与眼动追踪（`EYE_TRACKING`）；延迟显示口径与主流串流软件对齐（仅 UI 隐藏 OpenXR 预测提前量，底层姿态预测保持不变）。 |

### 端到端数据链路

```mermaid
flowchart LR
    subgraph PC["🖥️ Windows PC (AMD / NVIDIA / Intel)"]
        A[SteamVR 渲染帧] --> B[D3D11 PDF2 Atlas<br/>3×R8 YCbCr 4:4:4] --> C[PyroWave Vulkan 快速编码<br/>Timeline 重叠 + 死区跳过 + 原子直出]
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
| 🖥️ [**PICO-PyroWave-Windows.zip**](https://github.com/wliked69/PICO-PyroWave/releases/latest/download/PICO-PyroWave-Windows.zip) | Windows 服务端控制台（`ALVR Dashboard.exe`）、SteamVR 驱动与 PyroWave 编码库 |
| 🥽 [**PICO-PyroWave.apk**](https://github.com/wliked69/PICO-PyroWave/releases/latest/download/PICO-PyroWave.apk) | PICO Space Pro 头显端（`io.github.jms1717.p4pw`，`arm64-v8a`，16 KiB 页对齐） |
| 🔐 [**SHA256SUMS.txt**](https://github.com/wliked69/PICO-PyroWave/releases/latest/download/SHA256SUMS.txt) | 发行包 SHA-256 校验值 |
| 📄 [**PROVENANCE.json**](https://github.com/wliked69/PICO-PyroWave/releases/latest/download/PROVENANCE.json) | 对应源码 commit、工具链与 `.so` 16 KiB 对齐记录 |

---

## 🎛️ 内置串流预设与分辨率

以下预设直接对应客户端与电脑端控制台（**设置 → 预设 → 串流预设** / 头显内长按双摇杆打开设置菜单）中的内置配置：

| 串流预设（中文控制台） | 头显菜单简称 | 单眼分辨率 | 刷新率 / 编码 / 色度 | 预设码率（可调 100–4000 Mbps） | 说明 |
| --- | --- | --- | --- | ---: | --- |
| **PICO 5K 双层注视点渲染 (900 Mbps 4:4:4)**（推荐） | `PICO 5K Inset` | 虚拟 **5120×5120**（可切 **5600×5176**），中心高清区 **2304×2304** + 背景 **1536×1536** | 90 Hz · CDF 5/3 · 4:4:4 · 全范围 BT.709 | 900 Mbps IP 上限（Wi-Fi 7 可拉至 **2200 Mbps**） | 双投影 PDF2 方案，获眼动权限后在私有局域网自动跟随视线；游戏渲染建议设同尺寸或按显卡能力调整（4K / 5K / 5.6K） |
| **PICO Space Pro Wi-Fi 90 Hz · 4K 4:4:4 DFE (800 Mbps)** | `PICO 4K DFE` | 展开 **3840×3840**（轻度周边压缩） | 90 Hz · CDF 5/3 · 4:4:4 · UDP | 800 Mbps IP 上限 | 单层眼动注视点渲染，较静态 4K 省约 13% 编码像素 |
| **PICO 4K DFE 均衡 (800 Mbps 4:4:4)** | `4K DFE Balanced` | 展开 **3840×3840**（68% 中心区） | 90 Hz · CDF 5/3 · 4:4:4 · UDP | 800 Mbps IP 上限 | 单层眼动注视点渲染，约省 25% 编码像素 |
| **PICO 4K DFE 强 (800 Mbps 4:4:4)** | `4K DFE Strong` | 展开 **3840×3840**（60% 中心区） | 90 Hz · CDF 5/3 · 4:4:4 · UDP | 800 Mbps IP 上限 | 单层眼动注视点渲染，约省 36% 编码像素 |
| **PICO Space Pro Wi-Fi 90 Hz · 4K 4:4:4 (800 Mbps)** | `PICO 4K 444` | 固定 **3840×3840**（纯单层） | 90 Hz · CDF 5/3 · 4:4:4 · UDP | 800 Mbps | 不开启眼动与注视点压缩的纯单层 4K 基准 |
| **PICO Space Pro Wi-Fi 90 Hz · 4:4:4 DFE (500 / 650 / 800 Mbps)** | `DFE 500` / `650` / `800` | 展开 **2048×2048**（轻度 DFE） | 90 Hz · CDF 5/3 · 4:4:4 · UDP | 500 / 650 / 800 Mbps | 常规 Wi-Fi 6 / 5 GHz 链路下的眼动注视点低带宽档位 |
| **PICO Space Pro Wi-Fi 90 Hz (4:4:4 · 700 Mbps)** | `PICO Wi-Fi 444` | 固定 **2048×2048** | 90 Hz · CDF 5/3 · 4:4:4 · UDP | 700 Mbps | 初次安装默认基准配置，无眼动与注视点压缩 |
| **PICO Space Pro Wi-Fi 90 Hz (4:2:0 · 600 Mbps)** | `PICO Wi-Fi 420` | 固定 **2048×2048** | 90 Hz · CDF 5/3 · 4:2:0 · UDP | 600 Mbps | 4:2:0 排障与对比基准 |

### 内置单眼分辨率档位

控制台与头显菜单同步提供 9 档单眼分辨率（可按显卡性能独立设定“串流分辨率”与“游戏渲染分辨率”）：

`Wi-Fi 基准 (2048×2048)` · `3K (3072×3072)` · `4K (3552×3840)` · `4K (3840×3840)` · `4K+ (4096×4096)` · `4.5K (4608×4608)` · `5K (5120×5120)` · `最高 (5500×5500)` · `5.6K 双层 (5600×5176)`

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

基于标准 Vulkan 能力探测，对所有 AMD / NVIDIA / Intel 显卡自动生效；在独立旧/新编码库 90 Hz ABBA 对比中（每组后 180 帧计入，满载 `2,643,624` 字节/帧，双组均已开启 Timeline 同步）：

| 指标（p50 均值） | 优化前（仅开 Timeline） | 优化后（跨显卡 PDF2 快速编码） | 变化 |
| --- | ---: | ---: | --- |
| **Vulkan 编码 GPU 耗时** | `1.136 ms` | **`1.072 ms`** | **−5.6%**（Analyze `−14.7%`，Packing `−28.2%`） |
| **CPU `packetize` 打包拷贝** | `0.21–0.34 ms` | **`0.000 ms`** | **完全消除**（GPU 原子直出单一密排整帧 + 借用视图直传） |
| **Atlas 渲染 → 整帧出包** | `2.624 ms` | **`2.226 ms`** | **−15.2%（−0.40 ms）** |
| **含传输层拷贝总耗时** | `2.721 ms` | **`2.346 ms`** | **−13.8%（−0.38 ms）** |
| **双同步路径像素零差异门禁** | Timeline & `cpu_event` | **8/8 PASS + 4/4 ABBA** | 全部 **46,006,272 样本 0 LSB 差异，PSNR +∞** |

> 完整实验记录与复现命令见 [docs/HANDOFF.md](docs/HANDOFF.md)、[docs/PICO-DUAL-INSET.md](docs/PICO-DUAL-INSET.md) 与 [docs/PICO-PHASE-B.md](docs/PICO-PHASE-B.md)。

---

## 🚀 快速上手

### 环境要求
- **头显**：PICO Space Pro（PICO OS 6），无需 Root。
- **电脑**：Windows 10/11，支持 D3D11–Vulkan 互操作的独立显卡（AMD / NVIDIA / Intel 均可，SteamVR 与编码器需在同一张显卡上），已安装 SteamVR。
- **网络**：建议电脑使用 2.5 Gbps / 千兆有线连接路由器，头显连接近距离 **Wi-Fi 7（6 GHz 320 MHz）** 或 **Wi-Fi 6E（6 GHz）** 私有局域网。

### 安装与连接步骤
1. **关闭 SteamVR**，将 `PICO-PyroWave-Windows.zip` 解压到独立目录（不要覆盖旧版目录以便回退）。
2. 运行目录中的 **`ALVR Dashboard.exe`**，进入 **安装** 页点击 **注册 ALVR 驱动**（如有冲突的旧 ALVR 驱动请先移除）。
3. 通过 ADB 或头显文件管理器安装 **`PICO-PyroWave.apk`**（包名 `io.github.jms1717.p4pw`）。
4. 在头显中打开 **PICO PyroWave**，首次启动请授予 **眼动追踪** 权限；在电脑端控制台 **设备** 页面点击 **信任** 头显。
5. 在控制台 **设置 → 预设 → 串流预设** 中按网络带宽选择预设（有 6 GHz 高带宽推荐直接选 **PICO 5K 双层注视点渲染** 并按路由带宽调高固定码率；Wi-Fi 6 可从 `PICO 4K DFE` 或 `DFE 650/800` 起步）。
6. **头显内快捷操作**：
   - **同时轻按左右摇杆**：切换性能浮窗（精简 → 完整 → 隐藏）。
   - **同时长按左右摇杆约 0.7 秒**：打开头显内设置菜单，可直接切换预设、双层注视点开关、刷新率、码率、分辨率与浮窗模式。

### 可选环境变量（排障开关）

| 环境变量（Windows 服务端） | 作用 |
| --- | --- |
| `ALVR_P4PW_GPU_SYNC=0` | 强制关闭 D3D11→Vulkan Timeline 异步重叠，回退至 `cpu_event` 同步 |
| `ALVR_P4PW_PC_FAST=0` | 强制关闭 PC 端 PDF2 死区跳过与 GPU 原子直出零拷贝路径，回退至标准编码打包 |

---

## 🧰 常见问题与排障

| 现象 | 排查方式 |
| --- | --- |
| **高码率下画面卡顿或延迟累积** | 说明固定码率超过当前无线链路有效吞吐。将固定码率下调至实际测速的 70–85%，或开启抗丢包（如 `XOR 冗余（每 8 包）`）。 |
| **显卡跑不动 5.6K 渲染** | 在控制台将 **游戏渲染分辨率** 调至 `4K (3840×3840)` 或 `3K`，同时可保留双层注视点串流以保持清晰锐度。 |
| **眼动注视点未随视线移动** | 确认头显已授予 `com.picovr.permission.EYE_TRACKING` 权限，且电脑与头显位于同一私有局域网内。 |
| **覆盖安装 APK 失败** | 仅同一签名证书构建的 APK 可直接覆盖安装；请核对 `APK-CERTIFICATE.txt` 中的 SHA-256 指纹，或先备份设置后卸载重装。 |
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
