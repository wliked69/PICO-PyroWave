# PICO Space Pro — Phase A

**Status:** the Windows streamer and the signed arm64 APK build on the host. No headset or VR
runtime was used for this milestone. A lobby, a build, a requested 90 Hz, and a newly decoded
frame actually shown to both eyes are four different things. The last one is not verified yet.

## Profiles and isolation

| Fresh PICO install | Per-eye stream | Transport | Requested refresh | Target bitrate |
| --- | --- | --- | --- | --- |
| PICO Space Pro Wi-Fi 90 Hz (4:4:4 · 700 Mbps), default | 2048 × 2048 | Wi-Fi / UDP | 90 Hz | 700 Mbit/s |
| PICO Space Pro Wi-Fi 90 Hz (4:2:0 · 600 Mbps), reference | 2048 × 2048 | Wi-Fi / UDP | 90 Hz | 600 Mbit/s |

Both use PyroWave CDF 5/3 compute, SDR full-range BT.709, no foveation and no gaze. These are
configured targets, not measured link rates or panel specifications. PC render size is independent
(the default setting is 3096 × 3312 per eye); the effective geometry and transport are logged.
There is no dependency on a Quest colour-space extension or GPU clock override. The Windows bundle
keeps its session in its own `p4pw/session.json`. Existing Quest installs/settings are not migrated.

## Build on Windows (no deployment)

Run from the repository, with Python 3.11+ and Git for Windows. The default directories are
siblings of the repo: `research/` contains the pinned source clones, `tools/` the build tools,
and `fast/` the isolated, incremental build. Never point the writable build root at a source clone.

```powershell
python tools/pico/build_pico.py verify  # offline replay of the complete pinned patch chain
python tools/pico/build_pico.py doctor  # compilers/SDK only; no adb or driver calls
python tools/pico/build_pico.py build   # both APK and streamer ZIP; --client or --streamer for one
```

- `tools/ci/fetch_sources.sh` applies the PICO chain only with `P4PW_PICO=1`. After
  `pico-gaze-auto-diag-alvr.patch` it checks and applies `pico-controller-pacing-alvr.patch`
  and then `pico-udp-gso-alvr.patch`. The last patch touches only ALVR server core.
  The Windows host test compiles the controller path table and downsample predicate
  before running the Rust suites, including a [Winsock loopback test](PICO-PHASE-B.md#windows-udp-segmentation).
  During a PICO build, `pico-native-build.patch` fixes compiler and CMake diagnostics on
  isolated PyroWave, Granite and bridge copies. The build reverses it on exit. The standard
  Quest path skips all PICO patches. Updates to the PICO manifest retain full-file diff context for the
  offline metadata and blob-identity test.
- Local toolchain exercised: Rust 1.97.1 (MSVC host and `aarch64-linux-android`), pinned cargo-apk
  fork from `sources.lock.json`, cargo-ndk 4.1.2, cbindgen 0.29.4, VS 2022 x64 C++ and libclang,
  Windows SDK with fxc, Windows CMake ≥3.27, JDK 17, Android platform/build-tools 35, NDK
  28.2.13676358, SDK CMake 3.22.1 and Ninja. The entry point also accepts NDK 27.2.12479018;
  this milestone was not built with 27. A cold build needs dependencies and the pinned AAR;
  the local recipe replay and the unit tests work offline with their stated inputs cached.
- The [Khronos loader release](https://github.com/KhronosGroup/OpenXR-SDK-Source/releases/tag/release-1.1.54)
  is pinned twice: AAR SHA-256 `66702fc24475d7a5362688e77444670124c2fa119745d14c2524bcf3eb584834`;
  arm64 prefab ELF SHA-256 `12b10b0d6f3a93c52f9aaf8b0d2452771eeff6e6d0852fe0ecc16412c6b9c311`.
  Only `libopenxr_loader.so` is staged. The APK gate reads the **binary** manifest, verifies the
  signer and ZIP alignment, checks the loader bytes, and walks every arm64 ELF program header.
  Every PT_LOAD must have a valid power-of-two alignment of at least 0x4000 and congruent offset
  and virtual address. The ZIP gate checks the dashboard, driver, PyroWave/OpenVR DLLs, licenses,
  CRCs, and absence of session settings or key files.
- Results land in `fast/out/<commit>[-dirty]/PICO-<time>/`: APK, server ZIP, SHA256SUMS,
  APK-CERTIFICATE and PROVENANCE. Local builds can use a development certificate. For distribution,
  supply an independently managed PICO signing key and inspect the certificate; no Quest key,
  private settings or binaries belong in Git. This command never installs, starts or registers either product.

## What the logs establish (on a future device run)

- **P4PW_XR**: Swan is recognized by PICO manufacturer and an exact swan/B3110 product, model or
  device value (case-insensitive). It loads the generic Khronos loader and does not enable Meta,
  Galaxy or eye-tracking extensions. The manifest reserves the PICO eye permission for Phase B;
  no Phase A tracking prompt or gaze collection occurs. The Ultra controller extension is optional;
  legacy BD and Khronos simple bindings are suggested when available. Report the runtime-selected
  profile per hand, not merely successful suggestions.
- **Refresh:** request 90 Hz only if XR_FB_display_refresh_rate and that mode are advertised. On
  absence or rejection, keep the runtime cadence. Handshake uses observed predictedDisplayPeriod,
  including after a successful request; the periodic log reports subsequent changes. Neither the
  requested mode nor this period measures fresh FPS.
- **P4PW_FRAME**: record negotiated transport/size, decoder geometry/chroma/layout, selected
  frames and direct-eye path. Mode 7 and 8 can have the same AHB dimensions; the selected lease
  carries the layout through holds, repeats and decoder reconfiguration, including reference
  staging. Start with the completed producer fence and three buffers. LPAC, early-ready,
  release-fd, prerecord and Quest-only 32-lane transforms are not enabled on Swan.
- **P4PW_INTEROP**: require the Vulkan device actually used by PyroWave to match the D3D11
  adapter LUID and primary node. Query the production R8 NT-texture usage, then import all three
  planes. The CPU-fence tier does not require an unused imported timeline semaphore. The log gives
  match, GPU model, driver, import and sync mode, never the LUID. A 250 ms event timeout only
  triggers another check while D3D11 is healthy. The CPU waits up to 10 s on each of the first
  five fenced frames of a new encoder, then up to 3 s per frame. Vulkan cannot read the planes
  before the fence reaches the current frame's value. Successful slow waits log
  `slow_fence_wait_ms` with `recovered=true`.
  A failed signal/event setup/wait, device removal (`GetDeviceRemovedReason() != S_OK` or
  `UINT64_MAX`), or a fence still incomplete after the full budget logs `stopped` and `wait_ms`.
  After that no planar write or Vulkan read is accepted until stream teardown. Do not treat a
  missing GPU log as a match.

## Acceptance boundary and next run

Offline coverage includes profile defaults and colour, Swan identification and negative cases,
refresh refusal/observed cadence, controller mappings, per-lease 4:4:4 reconfiguration, full
patch hunk counts and local tool pins. The native fence-policy test uses a fake clock and device
to exercise slow completion, device loss and the wait budgets without SteamVR. Host Rust unit
tests use the streamer's shipped OpenVR DLL on PATH to load the test binary, not to start SteamVR.
APK metadata, ELF segments and packaging are checked on the actual output rather than inferred
from build flags.

Local offline run (December 5): 192 pytest tests plus 108 subtests passed. Across 14 Rust
library/binary test targets, 210 passed and none failed; the two ignored entries are the Windows
child-process helper (exercised by its parent test) and a dashboard test that requires a private
recorded session. The Android-target cargo check also passed. The packaged APK contained 5 arm64
libraries with 19 PT_LOAD headers, all aligned to 0x4000.

Hardware acceptance is deliberately pending: capture a numbered stereo chart over real Wi-Fi
with no gaze/FFE, first at low load in 4:2:0, then at identical geometry in 4:4:4. Check all three
planes on the selected GPU, left/right identity, coloured single-pixel detail, full-range grey ramp,
controller input, first fresh frame, period, fresh/empty/superseded counts, and decode/fence/eye
pacing. Then test the two target presets. A short screen is not sustained play or optical latency.
