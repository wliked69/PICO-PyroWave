# Engineering handoff: Quest3-Pyrowave

Prepared October 4, 2026, with dated updates below. Read [AGENTS.md](../AGENTS.md) first.
Machine-specific state, raw captures, signing material and rollback snapshots stay outside this repo.

## December 27, 2026 — Remove Root low-latency option (pure non-root PICO product)

* Replaced `pico-root-low-latency-alvr.patch` with `pico-pws2-pool-phase-alvr.patch`,
  completely removing the `pico_root_low_latency` Dashboard/VR toggle, `pico_root_boost.rs`,
  `pico_root_helper.sh` (`su`/KernelSU helper), and `tests/test_pico_root_low_latency.py`.
* Preserved all non-root optimizations from that layer: O(1) `packet_plan_fast_off`,
  4-slot `FramePool` in `FrameAssemblerV2`, non-root PDF2 phase-lock foundation, and
  thread naming (`pyrowave_decode` / `pws2-udp-rx`).
* Added backwards-compatible cleanup in `deserialize_session_settings` so existing
  `session.json` files containing a legacy `pico_root_low_latency` key load cleanly
  without error, and kept `decode_real_time_config` tolerant of legacy 2-field packets.

## December 27, 2026 — Cross-GPU PC PDF2 fast encode and timeline interop, based on 453dacfcf299

Only the `P4PW_PICO=1` recipe applies `pico-pc-encode-fast-alvr.patch` and
`pico-pc-encode-fast-pyrowave.patch`. No change to 2200 Mbit/s, 90 Hz,
5600×5176 virtual per eye, 4928×4160 PDF2 layout 1, 320 px guard, full-range
4:4:4, CDF 5/3 mode 7, quantization, color conversion or headset decoder.

### Cross-GPU capability gating (AMD / NVIDIA / Intel)

* Removed the hardcoded `"RX 9070 XT"` model check from
  `VideoEncoderPyroWave::Initialize()` in `pico-pdf2-nonroot-alvr.patch` and
  `pico-pc-encode-fast-alvr.patch`.
* D3D11→Vulkan shared timeline semaphore overlap (`m_planeTimeline`) now probes
  `vkGetPhysicalDeviceExternalSemaphoreProperties` for
  `VK_EXTERNAL_SEMAPHORE_HANDLE_TYPE_D3D12_FENCE_BIT` (`pNext == nullptr` for
  cross-vendor driver compatibility) and validates `VK_EXTERNAL_SEMAPHORE_FEATURE_IMPORTABLE_BIT`,
  falling back cleanly to `cpu_event` when unsupported or disabled via
  `ALVR_P4PW_GPU_SYNC=0`.
* PDF2 fast encode (`m_pdf2Fast`, kill switch `ALVR_P4PW_PC_FAST=0`) runs on
  any GPU for validated `PDF2\x02` layout-1 frames: skips empty gutter
  workgroups (855 / 143 / 42 / 6 / 0 across L0–L4 using strict 5/3 lifting
  support radius `2*s`, preserving L4), selects 32-lane DWT subgroups via
  standard `device->supports_subgroup_size_log2(true, 5, 5)` with automatic
  fallback, keeps Device→CachedHost staging copies for cross-vendor host
  readback performance, and writes a dense single whole-frame buffer via core
  atomics so `pyrowave_encoder_get_pdf2_frame` eliminates CPU `packetize`
  (`0.00 ms`) and hands a borrowed view directly to `DfeSend`.

### Host GPU acceptance and 90 Hz ABBA benchmark

Standalone `roi_probe.py --inset` against the previous production DLL (`453dacfcf299`):

* Regression gate (`--frames 6`): **8/8 PASS** on both default `timeline` and
  fallback `ALVR_P4PW_GPU_SYNC=0` (`event`) paths; full and sparse decoders
  matched on all **15,335,424 active pixels** (46,006,272 samples, 0 changed,
  0 LSB max delta, PSNR +∞).
* 90 Hz ABBA (`--bench-frames 240`, last 180 measured per arm, 2,643,624 bytes/frame,
  both arms on `timeline` sync):

| Metric (p50 / p90, ms) | Baseline A1 | Candidate B1 | Candidate B2 | Baseline A2 | ABBA mean delta |
|---|---:|---:|---:|---:|---:|
| Encode GPU | 1.127 / 1.173 | 1.072 / 1.118 | 1.072 / 1.142 | 1.144 / 1.192 | −0.063 ms (−5.6%) |
| Atlas → Packet | 2.644 / 2.857 | 2.252 / 2.566 | 2.200 / 2.427 | 2.604 / 2.788 | −0.398 ms (−15.2%) |
| Atlas → Transport Copy | 2.745 / 2.970 | 2.381 / 2.692 | 2.311 / 2.554 | 2.698 / 2.881 | −0.375 ms (−13.8%) |

Active parity across all 4 ABBA arms: 4/4, 0 differing samples in 46,006,272
(max 0 LSB, PSNR +∞).

## December 26, 2026 — Space Pro PDF2 without root, based on 23b9c8c2d1aa

This entry supersedes the earlier PDF2 defaults below. Only the `P4PW_PICO=1`
recipe applies `pico-pdf2-nonroot-alvr.patch` and `pico-pdf2-nonroot-pyrowave.patch`.
The existing `pico_root_low_latency` option is unchanged and off. All device work
used an unprivileged shell on an idle B3110/swan. No app install, deployment,
live VR session, system property write or driver change. No change to 2200 Mbit/s,
90 Hz, 5600×5176 virtual per eye, 4928×4160 PDF2, 320 px guard, full-range 4:4:4,
CDF 5/3 mode 7, quantization, color conversion, filtering, sharpening or controllers.

### Decoder gate on the headset

Two distinct, dense, synthetic RX chart frames carried 2,643,620 and 2,643,568
codec bytes. The first carried 10,391 blocks. The benchmark used the same input
each frame within a timing arm. Android arm64 Release, FP32 math enabled, LOW
graphics/compute family 0, headset asleep on AC, battery 100%, 27–28 °C battery
reading, thermal status 0. The driver reports Adreno 840. Neither GPU nor memory
clock was readable from this shell. Timings vary between performance states.
No fixed MHz, in-game throughput or optical latency can be inferred.

Build `decoder_ab` with each library's own headers. Use `AB_CHROMA=444 AB_WAVELET=53
AB_STAGES=1 PYROWAVE_V2_LEVEL_TIMES=2 AB_WARM=350 AB_FRAMES=900` and
`decoder_ab pdf2 frame.wave write reference.bin` on the full decoder, then
`decoder_ab pdf2 frame.wave check reference.bin` on each build. This runs a
separate readback before timing. `AB_INTERLEAVE=1` compares full and PDF2 in
one candidate process. `AB_FULL=1` forces the ordinary path. The stage probe
serializes the per-component dispatches. All tables use milliseconds. GPU, CPU
push, command record and wall are arm medians unless labeled otherwise. Wall
runs from clear through the completed Vulkan fence. Stage intervals are means
and need not sum to the median. The original library lacks an upload interval.

| Build and arm | GPU | GPU p90 | Push | Record | Wall | Upload | Dequant | iDWT | L0 | L1 | L2 | L3 | L4 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Original first screen, 100 | 7.4766 | 7.5208 | 2.2144 | 1.4544 | 12.1298 | — | 2.286 | 4.998 | 3.178 | 1.304 | .336 | .117 | .061 |
| Original A1 | 6.3650 | 6.3803 | 2.1277 | 1.4626 | 10.7097 | — | 2.089 | 4.136 | 2.703 | 1.032 | .272 | .085 | .043 |
| Candidate B1 | 4.1493 | 4.4208 | 1.2409 | .9253 | 7.1969 | .015 | 1.360 | 2.898 | 1.715 | .777 | .273 | .087 | .044 |
| Candidate B2 | 4.2533 | 4.5939 | 1.2541 | .9322 | 7.3869 | .016 | 1.369 | 2.987 | 1.768 | .807 | .278 | .089 | .045 |
| Original A2 | 6.5315 | 6.5515 | 2.1475 | 1.4234 | 10.8616 | — | 2.125 | 4.285 | 2.793 | 1.071 | .282 | .091 | .047 |
| Same binary full A1 | 6.2295 | 6.3355 | 2.1234 | 1.4243 | 10.5970 | .108 | 2.092 | 4.054 | 2.652 | 1.007 | .269 | .084 | .042 |
| Same binary PDF2 B1 | 4.1364 | 4.1450 | 1.2361 | .9434 | 7.0815 | .014 | 1.346 | 2.775 | 1.646 | .737 | .267 | .083 | .041 |
| Same binary PDF2 B2 | 4.1363 | 4.1445 | 1.2472 | .9678 | 7.1440 | .014 | 1.345 | 2.775 | 1.646 | .737 | .267 | .083 | .041 |
| Same binary full A2 | 6.2262 | 6.2359 | 2.1164 | 1.4415 | 10.5505 | .106 | 2.086 | 4.032 | 2.638 | 1.002 | .267 | .083 | .041 |

The independent library ABBA averages of arm medians were 6.44825 → 4.20130 GPU
(−34.85%) and 10.78565 → 7.29190 wall (−32.39%). The paired same-process
result was 6.22785 → 4.13635 GPU (−33.58%), 10.57375 → 7.11275 wall.
With stage recording off, 360 warm + 950 measured per arm in one process,
GPU was 6.1672 / 4.0694 / 4.0694 / 6.1592, wall 10.4284 / 6.8841 / 6.9080 /
10.3479. Another short run on the second chart gave 7.3156 / 4.1779 /
4.1704 / 6.1596 GPU, illustrating why the initial screen is a poor control.

#### What the decoder skips

* The client selects the new push only for swan, mode 7, the matching format
  and validated PDF2 crop metadata. A same-sized non-inset stream stays full.
  One complete frame is indexed in place with sequence, block count, bounds,
  duplicate and length checks. One copy goes to a reusable 4 MiB
  `LinkedDeviceHost` SSBO and the mapping is flushed before submit. The small
  offset/flag table still uses staging. Unsupported features, sizes or mapping
  fall back to ordinary push. Block statistics are optional. Contiguous bands
  batch into 15 dispatches instead of 48. `debug.q3pw.dequant_batch=0`
  overrides this at decoder creation.
* Layout 1 has 2304² tiles at (0,0) and (2624,0) and 1536² tiles at
  (0,2624) and (1856,2624). The 5,165,056 other atlas pixels (25.195%) are
  undefined on output. The renderer clamps to a tile before addressing a
  packed texel. L0 skips 4×4 blocks outside those tiles. In either dimension
  the four reconstructed samples starting at 2i consume LL[i..i+2].
  Only the odd sample on the far edge needs the next LL value. Extend L1
  by one sample right and down, round out to 4×4 and clip at the atlas edge.
  Negative offsets belong to detail bands. There is no left/top LL apron.
* For chroma L0/L1, take the union of present HL/LH/HH 32² blocks, including
  coded zeros. A one-block halo covers every 5/3 detail fetch. Outside it,
  interpolate LL vertically then horizontally with the original half rounding
  points. A second halo retains zero writes available to the outermost full
  synthesis reads. Conservative row wrap can only keep extra work.
* Both frames matched on all **15,335,424 active pixels per frame**. Packed
  Y/Cb/Cr and the CPU RGB8 reference conversion from `pico_inset.glsl` each
  gave 0 differences in 46,006,272 samples, maximum 0 LSB, PSNR +∞. These are
  comparisons to the full decoder. The separate EGL gate below reads AHBs.

#### Isolated experiments

Each row shows A/B/B/A GPU medians with its own setup. Compare within a row.
Short runs screened individual choices and several changed speed tier. The
long runs above decide the combined result.

| A → B | Frames per arm | A1 | B1 | B2 | A2 | Decision |
|---|---:|---:|---:|---:|---:|---|
| Staged separate → batch | 100 | 7.4631 | 6.6640 | 7.4058 | 7.4746 | Record 1.4054 / 1.2919 / 1.2510 / 1.5780 |
| Staged linear → SSBO, batch | 100 | 6.6699 | 7.3660 | 7.3949 | 6.6533 | No global switch |
| Staged linear → texel buffer, batch | 100 | 6.4762 | 7.3619 | 7.3890 | 6.6436 | `NO_LINEAR_TEX` alone selects mode 1 |
| Direct full → L0/L1 tile skip | 160 | 6.1042 | 5.6764 | 5.6876 | 6.3287 | Keep |
| Tile skip staged → mapped bulk | 100 | 6.6708 | 5.5277 | 5.6824 | 6.6702 | Keep, wall 11.0194 / 8.3767 / 8.3666 / 11.1531 |
| Mapped → sparse chroma | 180 | 5.2601 | 4.1974 | 4.1405 | 5.2666 | Keep |
| Sparse → aligned 32-bit payload reads | 180 | 4.1482 | 4.1383 | 4.1385 | 4.1214 | Neutral, reject |
| FP32 → FP16, direct cropped | 130 | 5.6899 | 5.4969 | 5.3435 | 5.5032 | Reject on RGB error |
| 8×8 → 16×8, direct cropped | 160 | 6.4716 | 5.4934 | 5.6667 | 5.3754 | Unstable control, retain 8×8 |
| Sparse LOW family 0 → LOW compute family 1 | 160 | 4.5839 | 4.7061 | 4.7016 | 4.5786 | Slower, LPAC off |
| Sparse mapped mode 1 → mode 0 | 160 | 4.5855 | 4.5871 | 4.5812 | 5.4430 | Comparable, mode 0 avoids texel views |
| Linked → cached host memory | 160 | 4.5830 | 5.4417 | 4.5812 | 5.4240 | Mixed, retain linked |
| Sparse separate → batch | 160 | 5.5085 | 5.4421 | 4.5837 | 4.4656 | Keep for record 1.0387 / .9513 / .8828 / 1.0704 |

The pinned shader set includes FP16. A temporary build permitted precision 0
for mode 7 and timed it even after the parity failure. Y/Cb/Cr differed in
1,158,747 samples, maximum 1, PSNR 64.11909 dB. RGB8 differed in 2,106,493,
maximum **3**, PSNR 58.87146 dB. Production stays FP32.

Vulkan 1.4 reported subgroup min/default/max 64/64/64, 32 KiB shared memory,
FP16 and 8-bit storage. 16×8 is two subgroups. Families 0–3 reported
flags/count/timestamp bits 0x19f/4/48, 0x6/1/48, 0x8/1/48 and 0x400/1/0.
LOW was available on all four. The device listed these `VK_QCOM_` suffixes
in the standalone probe.

```text
render_pass_store_ops render_pass_shader_resolve ycbcr_degamma
fragment_density_map_offset multiview_per_view_viewports tile_shading
filter_cubic_weights rotated_copy_commands tile_memory_heap tile_properties
render_pass_transform multiview_per_view_render_areas image_processing image_processing2
```

### Ready fences, display controls and GLES

`ready_fence_gpu_test a.wave b.wave --pdf2` on this driver exported Vulkan
SYNC_FD, imported it with EGL_ANDROID_native_fence_sync and enqueued
`eglWaitSyncKHR`. All 12 alternating reads were initially unsignaled, had
different prior slot content, and matched the synchronous reference across
the active packed bytes. All 12 duplicate submissions were rejected. Two
protected slots stayed untouched and teardown drained a pending decode.
In the final repeat, open descriptors were 22 (2 sync) at both readback
checkpoints and all four early endpoints, 23 (3 sync) at all four synchronous
endpoints. DMA descriptors fell from 12 to 0 at teardown, leaving 9 total
with the EGL context still alive. No growth observed at equivalent checkpoints.

| Final repeat, synchronous / early / early / synchronous | A1 | B1 | B2 | A2 |
|---|---:|---:|---:|---:|
| Run 1, CPU through return or queued EGL wait | 7.7764 | 1.1032 | 1.1643 | 6.5750 |
| Run 1, verified completion | 7.7769 | 6.4813 | 6.4980 | 6.5755 |
| Run 2, CPU through return or queued EGL wait | 6.1608 | 1.2505 | 1.0219 | 6.1320 |
| Run 2, verified completion | 6.1615 | 6.3697 | 6.0779 | 6.1328 |

Each arm had 20 warm and 80 timed submits, with packet push, rendering and
readback outside this interval. The earlier return allows the consumer to
queue work. The producer still drains before touching the next packet,
command or mapped buffer. Do not subtract these times from live latency.

#### Space Pro PDF2 live follow-up and revised defaults

In the owner's 133 s session on `aeeb292f3241` with `ready_fd` active, the
client held 90.0 FPS at a server shift of −0.25 ms. As phase lock moved
toward +1500 µs, `dir_eye` fell to 77–82 FPS and `superseded` rose to 8–15/s
while decode completions stayed near 90/s. The drop began at `th=0`. By
steady `th=2`, the gap between median `fence` and `gpu_dec` had grown from
0.71 to 2.88 ms (+2.17 ms). Early publication cleared `in_flight` while
the worker still waited on the fence, so a wake could find no pending
frame and return immediately. The new defaults need a live 90 Hz retest.

* Single-worker swan PDF2 now waits for Vulkan completion before publication.
  Set `debug.q3pw.ready_fd=1` at decoder creation to opt into early publication
  with LOW, export support and layout 7. `debug.q3pw.ready_fd_active=0`
  disables it live. Export failure drains synchronously.
  The renderer checks the owned FD before `render_inset` and
  rejects the read on wait failure. Asynchronous eye copy remains enabled.
  Poll the previous GLES copy fence before taking another lease. The producer
  snapshots pending and leased AHBs under one lock and writes neither.
  Hold, release-FD and speculative prerecord paths stay out of this mode.
* Phase feedback stays enabled by default on swan PDF2 and targets **−500 µs**
  (0.5 ms before `xrWaitFrame` returns). `debug.q3pw.phase_lock=0` disables it.
  `debug.q3pw.phase_target_us` accepts −2000…+3000 with the standard 4000 µs
  wait. This leaves ≥1000 µs. Shorter waits keep the earlier 1500 µs reserve
  and clamp the target. The 30 contiguous publications, 90 Hz period check,
  cluster threshold, deadband and 250 µs step limit remain. Sample only after
  verified completion, even if GLES already has the FD.

#### Offscreen dual-eye shader check

An unprivileged EGL pbuffer harness used the real mode-7 AHB, external sampler,
direct-eye vertex and fragment sources, four sRGB8_ALPHA8 FBOs, 1536² background
and 2304² inset per eye, 64 px feather and EXT elapsed-time queries. Each
sample covers four draws, with a finish before the next sample. There is no
XR runtime or concurrent compositor in this test. Its absolute values are
not interchangeable with the owner's live `gles_dual_gpu`.

* A blanket mediump experiment changed 3,560,971 RGB bytes (peak 1, PSNR
  59.24329 dB) and 17,448 alpha bytes. Reject it. A 650-sample/arm screen
  gave 4.16505 / 4.33578 / 4.33333 / 4.67312 GPU.
* Identity coordinates alone gave 4.67260 / 4.16818 / 4.18448 / 4.66990.
  Folding the three fixed color controls as well gave 4.16479 / 4.18245 /
  4.19234 / 4.67401. With drift this large, alternate adjacent draws and
  reverse the order. On the first chart the coordinate-only prototype
  then measured 4.66807 → 4.15854 and 4.66875 → 4.16781. The combined
  prototype measured 4.16521 → 3.35989 and 4.16359 → 3.35828.
* The final packed specialization requires exact 1:1 background size, sRGB
  target and correction, full range, gamma 1.0. Each draw has a zero-origin
  viewport equal to the tile. Truncating the half-integer fragment center
  gives the same in-bounds texel. Keep the Y flip, three plane fetches, matrix,
  transfer, precision, feather and premultiplication. Other paths retain the
  original scaling and uniforms. All required uniforms linked on this driver.

| Final source vs original, 300 warm then 800 per variant per row | Original GPU p50 / p90 | Specialized GPU p50 / p90 |
|---|---:|---:|
| First chart, repeated ABBA | 4.16568 / 4.67479 | 3.35995 / 4.21656 |
| First chart, repeated BAAB | 4.16495 / 4.16594 | 3.35922 / 3.36036 |
| Second chart, repeated ABBA | 4.67276 / 4.68031 | 4.20182 / 4.26339 |
| Second chart, repeated BAAB | 4.16526 / 4.17630 | 3.35953 / 3.66984 |

Readback of the actual GLES outputs for both charts, including the fallback
shader, matched the original on 46,006,272 RGB bytes and 15,335,424 alpha
bytes each, 0 differing, maximum 0, RGB PSNR +∞.

### RX 9070 XT producer fence

The PDF2 path in `FrameRender` draws directly into the three shared R8 planes.
No separate staging copy or second color conversion was available to remove.
The CPU event interval includes earlier queued D3D work, signal, flush and
wakeup. GPU pass durations alone cannot identify the source of the owner's
3.03–3.47 ms live wait. Offscreen testing did not reproduce that load.

For RX 9070 XT, matching 4928×4160 4:4:4 CDF 5/3 and a PDF2 prefix, import a
shared D3D11 fence as a Vulkan D3D12_FENCE_BIT timeline. Put its value only
on acquire. Vulkan recording and submission can overlap the producer. Still
register and check the event, completion value, bounded timeout and device
removal after submit, before readback, including on encode failure. The release
operation never signals this timeline. `ALVR_P4PW_GPU_SYNC=0` or unavailable
interop retains CPU-event ordering. The logged `fence` now ends at signal/flush
in the overlapping path. The residual event wait moves into `gpu`. Compare
wall time, not the change in the first counter alone.

An instrumented offscreen D3D11/Vulkan probe requested high compute priority
on the matched RX. 5600×5176 per eye procedural source, 90 Hz pacing, cap
2,643,696 bytes, 2,643,620 codec bytes. 20 warm + 112 measured each arm.
A = CPU event, B = shared timeline. The final frame in each arm decoded to
the same YUV bytes (SHA-256 prefix `77549338f5287463`). Packet order varied.
Signal → packet includes waiting for both APIs and packetization. Atlas → packet
starts before the D3D draw. Neither includes network send.

| Arm | Atlas GPU | Pre-submit fence | Submit | D3D checked from signal | Post-check wait | Encode GPU | Packet | Signal → packet p50 / p95 | Atlas → packet p50 / p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A1 | .6504 | .7565 | .1753 | .9388 | 1.4506 | 1.1667 | .2755 | 2.6971 / 2.9335 | 2.7972 / 3.0455 |
| B1 | .6412 | .0168 | .1484 | .7650 | 1.4457 | 1.1614 | .2528 | 2.4918 / 2.6829 | 2.5987 / 2.8262 |
| B2 | .6473 | .0168 | .1445 | .7620 | 1.4417 | 1.1629 | .2206 | 2.4364 / 2.8245 | 2.5316 / 2.9256 |
| A2 | .6429 | .7701 | .1778 | .9512 | 1.4485 | 1.1637 | .2963 | 2.7241 / 3.0091 | 2.8190 / 3.1728 |
| B3 | .6488 | .0171 | .1553 | .7681 | 1.4409 | 1.1606 | .2528 | 2.4693 / 2.8780 | 2.5668 / 2.9902 |
| A3 | .6500 | .7656 | .1638 | .9297 | 1.4480 | 1.1651 | .2495 | 2.6608 / 2.9192 | 2.7772 / 3.0203 |
| A4 | .6427 | .7841 | .1584 | .9451 | 1.4288 | 1.1496 | .2463 | 2.6535 / 3.7531 | 2.7508 / 3.8552 |
| B4 | .6395 | .0172 | .1864 | .7672 | 1.4522 | 1.1355 | .3328 | 2.5547 / 3.0262 | 2.6607 / 3.1287 |

| Pooled samples, 448 per mode | CPU event p50 / p95 | Timeline p50 / p95 |
|---|---:|---:|
| Atlas GPU | .64644 / .68320 | .64518 / .68180 |
| Pre-submit fence | .76600 / .99610 | .01700 / .02740 |
| Submit | .17045 / .22450 | .15850 / .24710 |
| Signal through submit and D3D check | .93835 / 1.19160 | .76525 / .98320 |
| Remaining wait through readback | 1.44570 / 1.50770 | 1.44395 / 1.54680 |
| Encode GPU | 1.16374 / 1.20680 | 1.15982 / 1.19576 |
| Packetize | .26925 / .39590 | .28070 / .38890 |
| Signal → packet | 2.68155 / 2.97220 | 2.49960 / 2.84610 |
| Atlas → packet | 2.78480 / 3.12900 | 2.60345 / 2.94250 |

Keep the timeline. The tables use the final rebuilt DLL. Median signal-to-packet
saved .18195 ms (6.79%), with .18135 ms saved from the start of the atlas draw.
An earlier run with the previous DLL and the same encoder code gave signal-to-packet
medians 3.1539 / 2.7051 / 2.6258 / 2.8150 and 2.5826 / 2.8592 / 2.8327 / 2.7003
in the same arm order, pooled 2.90720 → 2.66295 (−.24425 ms). A separate
normal-priority ABBA removing the pre-signal flush gave atlas-to-packet
2.9129 / 2.8984 / 2.9449 / 2.9569 and fence .7709 / .8701 / .8759 / .7717.
No convincing wall benefit. Keep the existing flush points.

### Verification and next measurements

* Regenerated `shaders/slangmosh.hpp` and `shaders/quest3-manifest.json` using
  the pinned Granite slangmosh workflow (`--namespace PyroWave -O --strip`).
  `check_shader_manifest.py` passed on both the benchmark and reconstructed
  PyroWave sources. Both patches pass `git apply --check --binary --whitespace=error`.
  All eight ALVR and nine PyroWave files matched the reconstruction byte for byte.
* Rebuilt the Windows PyroWave DLL. `tools/pico/roi_probe.py --inset --frames 6`
  passed 7/7 on the RX with layout 7, including PWS2 replay. The four isolated
  tiles had 0 changes in 15,925,248 / 15,925,248 / 7,077,888 / 7,077,888
  samples, maximum 0. Repeating with the timeline acquisition in a private
  instrumented probe also passed 7/7 with 0 differences. The normal command
  uses CPU-event ordering. The guard suite includes reduced-rate test vectors.
  The final timing probe DLL matched the rebuilt Release DLL byte for byte.
* `python -m pytest tests -q` passed 318 tests and 126 subtests.
  `build_pico.py verify` passed. `build_pico.py test` passed native controller
  and downsample checks and 380 Rust tests across 14 packages, 0 failures,
  2 existing ignored helpers (`child_handle_probe` and `report_from_a_recorded_cell`).
* Locked offline `cargo check --target aarch64-linux-android -p alvr_client_openxr
  -p alvr_client_core` passed with 0 warnings and 0 errors, including graphics.
  Windows `alvr_server_openvr` check with PyroWave enabled passed. No APK build,
  signing, commit or installation. Removed all 17 temporary device entries and
  verified that the dedicated directory was absent.
* Keep LOW and SUSTAINED_HIGH. An isolated XR BOOST comparison requires an
  active OpenXR session. It was not run. When a deployment and live session
  are authorized, compare ready FD, phase and GPU sync individually. Capture
  `Q3PW_FRESH` taken/superseded/empty, true fence completion, eye GPU time,
  effective period, 30-frame lock rate, clocks and thermals at the unchanged
  profile. Check whether an early lease defers the compositor. The offscreen
  gains do not establish 90/90 fresh display, sustained performance, visual
  quality in the headset, or an optical motion-to-photon reduction.

## December 26, 2026 — PICO Space Pro live Root mode and PWS2 latency

`pico-root-low-latency-alvr.patch` follows streaming verification in the PICO recipe.
The Dashboard and swan menu share `video.pyrowave.pico_root_low_latency` (off by default).
Stream settings and the live control packet carry it without reconnecting or restarting.
The 2200 Mbps, 90 Hz, 5600×5176 per-eye PDF2 profile, 4928×4160 4:4:4 atlas,
controller alignment, LOW decode and SUSTAINED_HIGH settings are unchanged.

* `debug.p4pw.root_low_latency` accepts 1/0 to force on/off. Empty follows the setting.
  The worker probes KernelSU/su for up to 1500 ms. Without root it stays stock.
* Under `debug.p4pw.`, `root_gpu_pwrlevel` selects 3/4/5/6 for 1000/902/826/726 MHz
  (default 3) or `off`. `root_gpu_min_hz` and `root_bus_min_hz` default to 726000000,
  capped by the selected maximum. `root_cpu_boost`, `root_rt_threads` and
  `root_net_boost` default to 1, independently disabled with 0. The two-second
  guardian backs off one GPU level at GPU ≥76 °C or battery ≥46 °C, recovering
  only at ≤68 °C and ≤42 °C respectively. Invalid readings release frequency overrides.
* The helper journals originals before writing, reuses crash originals, and restores
  on disable, stream end or pipe EOF. Failed hardware readback retains the journal.
  FIFO 16–20 uses cores 6–7, named WLAN IRQs use 0–1. System high-temperature
  warnings, shutdown protection, governor, power gates and compositor are untouched.
* Confirmed Root enables PDF2 feedback at +1500 µs after wake. Otherwise
  `debug.q3pw.phase_lock=1` opts in at −1500 µs. Explicit 0 disables feedback.
  `debug.q3pw.phase_target_us` accepts −2000…+3000 µs, reserving 1500 µs inside
  `debug.q3pw.frame_wait_us` (+2500 µs limit with the default 4000 µs wait).

Without root, local protection-Off admission checks metadata, sequence and exact IP
charges in constant time. The receiver still checks shard and frame CRC32C and every
block. Up to four idle buffers return after the final decoder reference. Keep the
D3D11 ordering fence, protected planner, adaptive GSO and 8 MiB Windows send buffer.

Windows release ABBA versus `ee3da67ce43b`, 16 warmups then 128 frames per arm,
same 2,643,620-byte mixed PDF2 payload, IPv4 MTU 1500, 2,784,800 IP bytes.
Median plan time fell from 463/511 µs to ~0.1 µs and receiver assembly from
1.202/1.322 ms to 0.950/0.995 ms. Both new arms reused storage on 128/128
measured frames. This in-memory replay excludes transport, decode and display.

Checked patch replay and metadata passed. Python passed 312 tests and 124 subtests.
The native controller/downsample gate passed. Rust passed 380 across 14 packages
with 0 failures and 2 existing ignores. Android ARM64 checked both client crates
with NDK 28.2.13676358, 0 errors and 0 warnings. The offscreen RX inset probe is
pending a break in foreground gameplay. No deployment or live Root testing.
Next verify permissions, rollback, clocks, thermal response and frame timing on swan.

## December 25 — PICO streaming PWS2 prefix validation and ARM64 popcnt/bitset optimization

Live Space Pro `[Q3PW_TRACE]` (386 frames at 90 Hz, 2200 Mbps PDF2 4:4:4 over
5187 Mbps Wi-Fi 7) showed first-to-last shard arrival `F->V` at 7.13 ms p50,
followed by a 3.90 ms p50 (4.28 ms p95) end-of-frame CPU stall (`V.a`) while
`FrameAssemblerV2` recomputed full-frame CRC32C and scanned all 10,391 blocks
cold from RAM after the final shard. Meanwhile, enabling `decode_priority=default`
with `perf_level=boost` increased OpenXR `vsync_queue` from 23.35 to 27.16 ms
and raised `gpu_decode_ms` under `thermal=2`, confirming LOW decode priority
and `SUSTAINED_HIGH` must remain default.

`patches/pico-streaming-verify-alvr.patch` adds:
- Incremental `crc32c_extend` and `BlockValidator` in `alvr/packets/src/pws2.rs`,
  replacing the 60 KB `Vec<bool>` seen array with a 7.5 KB `Vec<u64>` L1-resident
  bitset on both sender and receiver, and packing 8 group occupancy masks per
  subblock into one `u64::count_ones()` (cutting ARM64 INT<->NEON popcnt domain
  crossings 8x on `base=2..=5` and uniform/scalar paths).
- Streaming prefix validation in `FrameAssemblerV2` (`ALVR_PWS2_STREAM_VERIFY=0`
  restores batch validation for A/B checks), advancing CRC32C and block checks
  in L1 cache as contiguous shards arrive so only the final ~1.4 KB shard
  remains at frame completion while preserving identical zero-trust checks.

Software gates passed (Python 306 + 123 subtests, `build_pico.py verify`,
Rust 365 passed, Android ARM64 `cargo check` clean, Quest 3 683/683 byte-identical).

## December 25 — PICO PDF2 packet validation and publication

The near-cap RX 9070 XT chart exercised mixed widths in all 150,569
subblocks. The previous uniform fixture missed the cost on both ends.
At 2200 Mbps and 90 Hz on Windows loopback the original adaptive sender
completed 102 and 103 of 128 frames. The PICO tail completed 128 twice.
Median first-send preparation fell from 4.22–4.34 to 0.74–0.81 ms.
The Windows receiver's final shard fell from 4.21–4.37 to 0.78–0.79 ms.
Both ends still validate the entire block list. A single returned allocation
cut the producer's pack-to-queue median from 0.47–0.53 to 0.11 ms.

Under varying host load the longer joined producer and receiver replay
validated 693 and 604 of 900 scalar frames versus 890 and 878 of 900 with
the new defaults. Both fast arms had zero sender deadline drops. Producer
stalls, queue replacement and receiver expiry still occurred. This was
Windows loopback with one repeated GPU output, without headset decode.

Keep adaptive overlap, the 2450 Mbps pacing ceiling, two-period deadlines,
LOW decode request, native fence policy and image settings. Inline send and
Winsock OVERLAPPED lost more frames. Direct packetization and a native
contiguous-copy prototype did not improve the measured paths. Inset now uses
bounded publication notifications. Client phase correction remains opt-in.

See the [full audit, controls and measurement boundaries](PICO-DEEP-LATENCY.md).
All 683 Quest files matched. All seven inset probe cases passed on the RX 9070 XT
with zero guard differences (46,006,272 samples). Next measure the receiver,
decode preamble and actual projection releases on Space Pro before drawing
conclusions about phase or photon time.

## December 24 — PICO PDF2 quality and composition

The two PICO quality tails use a 3552-row panel model, 17.939394 cpd for
PDF2, 5.5× coarse amplitude and 0.45 background power on fine bands. Packed
GLES presentation inverts the full-range planar matrix. Windows uses five
Catmull-Rom samples for upscaling and keeps the native bypass and selected
downsampler. See [quality results](PICO-DUAL-INSET.md#december-24-pico-image-quality)
for the charts, original-decoder comparison, shader timings and rejected clamp.

At paced 1350 / 900 Mbps on the RX 9070 XT, inset PSNR-HVS-M rose from
25.854 / 21.190 to 30.249 / 26.273 dB versus `fc050056ace1`. Background Y
lost 0.901 / 1.712 dB and inset ramp Y lost 0.990 / 0.668 dB. Encoder p50
remained near 1.09 ms. Five-tap stereo overhead was 0.113–0.131 ms for
4036×3732 to 5600×5176, sRGB and gamma 1. All seven host probe cases passed
with zero guard differences. All 683 Quest source files matched byte for byte.

Next, check the matched client and server for text, dark ramps, feather
visibility, peripheral motion and fresh 90 Hz under game load. No deployment,
headset comparison, optical latency or live pacing measurement was performed.

## December 24 — PICO Windows PWS2 segmentation and PDF2 quality floor

The owner's 2200 Mbps Inset stream dropped every frame. Windows now requests
`UDP_SEND_MSG_SIZE` on the PWS2 socket. A short shard ends a send before any
following protection. See [Windows UDP segmentation](PICO-PHASE-B.md#windows-udp-segmentation)
for fallback, accounting and diagnostics. The 90 Hz 4:4:4 PDF2 floor is 950 Mbps
at the coded atlas size. The patch changes three server core files. All 683
reconstructed Quest files matched their pre-change bytes.

An optimized Windows loopback probe ran the sender with real pacing, IPv4, MTU
1500, protection Off, cap 2200 Mbps, a 2,129,920 B send buffer and a synthetic
PDF2 frame (2,641,952 B including metadata, 2,783,008 IP bytes). Each ABBA arm
had four warmups and 32 measured frames. The receiver drained and compared each
accepted datagram after each timed send. On the final source, individual sends
finished 0/64 frames by the 22.222 ms deadline. GSO finished 64/64 in 58 calls
per frame for 1,856 datagrams. The two GSO medians were 13.222 and 13.013 ms,
p95 15.630 and 15.456 ms. An earlier pass also gave 0/64 and 64/64.

Those medians exceed the 11.111 ms frame period. The probe isolates frames and
cannot establish sustained 90 Hz, NIC or headset delivery. Next, measure sender
queueing, deadline drops, receiver completion and fresh presentation on the real
link. No deployment or VR session was used for these checks.

## December 22 — PICO ringless input and 90 Hz pacing

The owner's 800 Mbps Inset trace showed 90–91 encodes/s, 74–78 sends/s, 9–13 deadline
drops/s and 2–6 queue drops/s. The RX 9070 XT spent about 5.5 ms composing the stereo
image. With protection Off, IPv4 and MTU 1500, the reported 1,082,964 IP bytes left
3.78 µs per period. The new encoder target allows 996,420 IP bytes and 891.41 µs of
slack at full size. Windows gives the PWS2 sender higher priority and spins for the
last 250 µs. The renderer now skips the adaptive filter for each 4096 → 5120 eye.

New PICO sessions select the ringless vrlink models. Existing sessions keep their
saved mode and calibration. See [controller alignment and pacing](PICO-PHASE-B.md#ringless-controllers)
for the transform, protection tradeoff and checks. The ALVR tail follows gaze diagnostics
in the PICO branch of the recipe. Both Quest source trees matched their previous
reconstruction byte for byte across 683 files.

Offline checks passed for the native path table and draw policy, 298 Python tests
and 116 subtests, plus 325 Rust tests across 14 packages (two ignored). The timing
bounds exclude OS jitter. No headset, SteamVR or live network test
was run. Next, compare hands, haptics, native and supersampled game submissions, sender
drops, composition time, CPU use and fresh displayed frames under the same game load.

## December 17: PICO gaze activation and diagnostics (paired Windows and headset)

The owner's pre-fix Space Pro run submitted both Inset layers successfully but reported
37 seconds of zero valid gaze and 90–91 fallbacks/s with Android permission granted.
The client required a menu acknowledgement retained only in RAM. That gate is gone.
Each private or link-local PWS2 negotiation (DFE or Inset) now arms gaze automatically,
including cold starts and PC-only changes. Reads still require Android eye permission,
a resumed Activity, focused XR and an acknowledged view. Window focus gates the dialog
only. Applying Off or a Static profile in VR revokes sharing before the PC replies.
Public peers, Static and stream teardown disarm it.

The preset, advanced switch and VR menu still select the same plan. On requests 90 Hz
PDF2 and keeps a valid fixed cap. Off clears PDF1, Light and client FFR, preserves game
render size and uses 3840x3840 Static for unsafe stream sizes. Compact and Full show
**Gaze** only during PWS2. Active counts successful local sends, not tracking delivery.
See [Dual Inset](PICO-DUAL-INSET.md#check-the-gaze-path) for the three logcat markers.

Offline: 294 Python tests plus 114 subtests, pinned recipe replay and 318 Rust tests
passed (two ignored). No deployment or live retest. Next: with a matched pair verify
cold start, PC On, VR Off, denial/revocation, focus loss/refocus and both reconnects.
Compare client sent/skipped with PC valid/held/fallback and check visible tracking
before drawing conclusions about the feather.

## December 7: PICO NativeActivity launch and resume (client only)

The old client started OpenXR before `InitWindow`, treated `EXITING` as session recreation,
and joined its worker from the Android destroy path without signalling it. `STOPPING` could
also block on an unlatched network disconnect while retaining the old stream. Normal exits
now join and release everything before the next Activity; Home/return uses the same process
and recreates presentation resources after READY. The APK stays compatible with streamer
`77d807a`. The old manifest omitted `smallestScreenSize` and other configuration bits; that
allows Android recreation, but the supplied trace does not show it caused the failure.
Lobby 10 FPS was not isolated from the trace. Offline: 287 Python tests plus 112 subtests,
pinned patch replay, and 299 Rust tests (two ignored). See
[lifecycle audit and acceptance](PICO-ANDROID-LIFECYCLE.md).

## December 7: PICO Windows SteamVR restart (streamer only)

The old ALVR process kept admitting headsets after a config-triggered restart, and the
Dashboard could discard its own quit request while still starting the 10-second force-kill
timer. The PICO Windows driver now closes admission before dispatching one native SteamVR
restart. Offline Dashboard/Steam launches seed the driver snapshot; teardown never rebuilds
it from preferences. Unsupported OpenVR interface probes no longer start the Windows driver
runtime. The existing `c74c038` APK and PDF1/PDF2/PWS2 are unchanged. Offline: 276 Python
tests plus 111 subtests, pinned patch replay, and 288 Rust tests (two ignored). SteamVR and
the headset were not started. See the
[Windows restart acceptance checklist](PICO-DUAL-INSET.md#december-7-windows-only-steamvr-restart).

## December 7: PICO 5K Dual-Projection Inset (host acceptance only)

An opt-in 900 Mbps 4:4:4 Wi-Fi profile uses one PDF2/PWS2 atlas and two OpenXR projections
per stereo frame: 1536 full-field and 2304 native crop. Static and PDF1 Light/Balanced/Strong
remain available. The 128px guard failed a differential test (11 one-code changes); layout v1
uses 320px, a 4928x4160 canvas and a 7392x2080 layout 7 buffer. The canted FOV test measured
0.002012086 virtual pixels of worst round-trip error. RX 9070 XT verified the actual D3D11
shader, packed decode and byte-identical PWS2 replay; see [Dual Inset](PICO-DUAL-INSET.md).
No driver registration or headset deployment was performed. Next: match the builds and
validate binocular comfort, genuine fresh FPS and Wi-Fi pacing in the headset.

## December 6: PICO Plan B — stereo correction and lighter presentation

The owner reported video at 3840 per eye / Light / 800 Mbps on `064bad4`, but binocular
strain and 22–26 FPS. The renderer now accepts the acknowledged per-frame geometry ID
instead of the fixed handshake ID, keeps stale frames from replacing the current AHB
lease, and applies the warp independently to both eyes. SteamVR receives validated
eye-to-head cant and the same IPD/FOV; Windows composition preserves the submitted eye basis.

The paired build enables layout 7 on capable Space Pro hardware, EGL image caching,
GL fence-backed async copy and LOW Vulkan priority, with separate kill switches. Native
sync FDs remain off. The runtime gets another listed 90 Hz request on stream start and
refocus; effective cadence still comes from `xrWaitFrame`. Light stays the default;
Balanced and Strong code 3328 and 3072 per eye at a 3840 expanded extent. PWS2 parks
Windows pacing waits over 700 µs; at 800 Mbps normal 32-packet intervals are shorter.

Offline: 258 Python tests and 109 subtests, pinned patch replay, 268 Rust tests (two
ignored), and whitespace checks passed. The worst CPU-model warp round trip was 0.068237
pixel. No install, driver registration or live A/B was performed. Next: use the matched
APK and Windows bundle to verify binocular comfort, layout/refresh readback, fresh FPS
and CPU usage. See [Phase B](PICO-PHASE-B.md#plan-b-binocular-correction-and-lower-overhead-presentation).

## December 6: PICO DFE zero video frames (server only)

At 3840 × 3840 per eye, Light DFE/800 Mbps/Off, the encoder produced its first frame on
`e8608e3`, but the headset saw no decoder input for 49 s. The sender used handshake geometry
ID 1 while the producer stamped the newly acknowledged ID 2, so strict packet planning kept
all those frames off the wire. The sender now uses the producer's atomic active epoch/ID and
drops stale frames. It waits between 32-datagram batches, retries transient socket backpressure
until the 22.222 ms enqueue deadline, and requests 512 KiB–2 MiB of UDP send buffer by cap.

Offline: 257 Python tests and 109 subtests passed, pinned patch replay passed, and 256 Rust
tests passed (two ignored). Regressions cover dynamic PDF1 geometry, CRC-32C reassembly,
deadline admission and socket retries. The APK, wire formats and shaders are unchanged.
Next: with the existing APK, repeat the 800 Mbps run and confirm
`[P4PW_PWS2] first_frame_sent=true`, complete decode and fresh presentation. See
[Phase B](PICO-PHASE-B.md#pws2-zero-video-frames-after-encoder-startup).

## December 6: PICO D3D11 fence recovery (server only)

The RX 9070 XT started the 7680 × 3840 4:4:4 encoder for 4096 × 4096 per-eye Light DFE, then
stopped on `wait=258` with no reported device loss. A 250 ms wait is now a polling slice, not
a fatal deadline. Each new encoder gets 10 s per frame for its first five fences, then 3 s.
The event alone does not authorize a Vulkan read; the current fence must complete and D3D11
must still report `S_OK`. Faults and deadline expiry still stop the encoder generation.

Offline: 257 pytest tests and 109 subtests passed, including a synthetic 684 ms recovery,
stale event wake, device loss and both total deadlines. Pinned patch replay passed; the
PyroWave-enabled host suite passed 248 Rust tests (two ignored). The Windows-only ZIP passed
bundle and CRC checks. No APK or driver registration changed. Next: repeat the same SteamVR
start / 4K DFE case and confirm the first fresh frames after a `[P4PW_INTEROP]` recovery.
See [Phase B](PICO-PHASE-B.md#d3d11-fences-during-4kmax-startup).

## December 6: PICO DFE fixed caps (host acceptance only)

PWS2 now negotiates any integer cap from 100 to 4000 Mbps. An Adaptive setting is rejected
with instructions to select Constant. Bitrate-only edits reconnect DFE at a new epoch without
changing the OpenVR config; static edits still apply live. The 500/650/800 presets and their
IP-byte calculations are unchanged. At 90 Hz, IPv4/MTU 1500, 1000 Mbps allows 1,291,520 codec
bytes/frame with protection Off; 4000 Mbps allows 5,247,392 bytes. The receiver keeps at most
three pending frames with a 22.22 ms deadline, a cap-aware memory budget including parity,
and the same peer filter. The client and server log the granted UDP buffer sizes.

Offline: 256 Python tests (109 additional subtests) and 248 Rust tests passed (two pre-existing
skips). The NDK arm64 bridge syntax and Android OpenXR Rust type checks passed too. The Rust
budget test exhausts every integer cap and MTU, both IP families and all four
protection modes. Replays cover frames larger than 4 MiB, three pending frames with early XOR
parity, and recovery after losing a critical shard.

With SteamVR closed, the paired APK/Windows build passed signature continuity and alignment
checks. The RX 9070 XT passed all six 4K Light DFE cells (800/1200/2000 Mbps, Off and XOR4).
GPU encode medians were 1.63–1.67 ms. All three XOR4 replays recovered the first critical shard
byte-for-byte; Off recovered none. Next: headset upgrade and reconnect acceptance, followed by
live Wi-Fi throughput and fresh-frame measurement. No APK was installed and no driver
registration changed. See the [Phase B guide](PICO-PHASE-B.md#rx-9070-xt-4k-light-dfe-custom-caps-december-6).

## December 5: PICO 4K / Max sizing (host acceptance only)

The two PICO tails now expose independent stream and game-render settings up to the
5500 × 5500 per-eye Max preset (5504 × 5504 negotiated). The two 4K 4:4:4 profiles request
90 Hz / 800 Mbps; neither changes the default 2048 × 2048 profile or claims a measured rate.
Max uses 11008 × 5504 SBS in Static or 10304 × 5152 coded SBS in Light DFE. The OpenXR limit
only downsizes the output swapchain. The codec audit fixed 16-bit GPU RDO block-index
aliasing, the incomplete RDO prefix scan found during the Max RX run, and bounds on packed
output and buffer growth. The RX 9070 XT passed all nine encode/reassembly/decode cases:
2.49–2.51 ms GPU encode p50 at 4K Static and 4.95–5.05 ms at Max Static. Both Light XOR4
cases recovered the erased first critical shard; Off recovered neither. See the
[Phase B guide](PICO-PHASE-B.md) for timings and measured bytes. Headset presentation,
Wi-Fi throughput, and sustained pacing remain separate acceptance steps.

## December 5: PICO Space Pro Phase B (host acceptance only)

The separate PICO product now binds one immutable integer gaze grid to each composed, encoded,
decoded and displayed frame. Three opt-in 4:4:4 profiles use an IP-byte cap including UDP, PWS2
and redundancy. The 700/600 Mbps static references are unchanged. The dashboard and headset share
the preset table; see the December 17 entry for the current gaze gate. Both LL4 redundancy and outer
chroma pruning default off. No live or perceptual performance claim follows from these changes.
A real offscreen D3D11→Vulkan encode caught and fixed the CDF 5/3 sequence-code mismatch that
handwritten packets missed. The synthetic checkerboard shifted quality inward at the same budget,
not the total byte count downward. See [Phase B](PICO-PHASE-B.md) for quantitative results,
build gates and next hardware checks.

## December 5: PICO Space Pro Phase A (offline, separate product)

The PICO build has its own package, loader, Windows session and two Wi-Fi profiles. Its default is
90 Hz requested, 4:4:4 at 700 Mbps; the 4:2:0 comparison is 600 Mbps at the same size. Neither is a
headset measurement. The Quest recipe and the historical results below do not include the PICO tail.
See [PICO Phase A](PICO-PHASE-A.md) for the build, artifact checks, safety gates and next hardware
acceptance. No headset was connected, and no SteamVR or streaming driver was started or registered.

## October 9: beta.2, `.135`-`.136`

`.136`: the dashboard's notification bar skips the periodic diagnostics (`[Q3PW_TRACKING_RX]`,
`[Q3PW_POSE_EXTRAPOLATE]`, `[Q3PW_UDP_SEND]`, `[Q3PW_ENCODE_QUEUE]`, `[Q3PW_LATENCY_STAMP]`,
`[VIEWS]`); they stay at error/warning level so `crash_log.txt` and `vrserver.txt` keep them for
`tools/quest3/play_log.py` and the sweeps. A handshake timeout (`TryAgain`) logs at info. A fresh
`.135` install measured 119 client FPS of 120, 1100 Mbit/s, ALVR latency 35 ms; first connection
restarts SteamVR once (openvr_config changes), as upstream does.

A fresh install streams **Quality 120** (`session_settings_default` matches
`beta::QUALITY_PROFILE`: 2270x2429 stream, 3096x3312 render, 120 Hz, 1500 Mbps, CDF 5/3, Compute,
Lanczos, sharpening 30, maximum GPU clock). `RECOMMENDED_PROFILE` is now `QUALITY_PROFILE`;
Starter 72 Hz stays as `STARTER_PROFILE`, a fallback. Sessions saved by older builds keep their
values. No Wi-Fi bitrate ceiling: Wi-Fi users pick a Wi-Fi profile. Release notes:
[RELEASE-beta.2.md](RELEASE-beta.2.md).

## October 9: beta.1, `.131`-`.134`, merged to main

**Released:** v0.1.0-beta.1, built from `.134` on main (PR #23 merged). Release notes:
[RELEASE-beta.1.md](RELEASE-beta.1.md); profile guide: [PROFILES.md](PROFILES.md). The October 7
state below is history.

- **Profiles** (`.131`, `.132`): seven tested product profiles (Quality 120, Godlike 120,
  Godlike 90, Colour 4:4:4 120, Wi-Fi Quality 120, Wi-Fi 90, Competitive 207) plus the
  Starter 72 Hz (the fresh-install settings until `.135`), defined in `alvr/session/src/beta.rs` and pinned by `beta_tests.rs`. The
  dashboard lists them first, then three "(measured)" references and the H.264/HEVC/AV1
  comparisons; the superseded 600-2000 Mbit/s and render-size experiments are gone.
- **Headset menu** (`.131`): hold both thumbsticks for about 0.7 s. Row 1 picks a profile; every
  row has two lines of help; USB-only profiles are refused on Wi-Fi.
- **Godlike wavelets** (`.132`): Godlike 120 uses Haar (116-118 fresh FPS of 120, ALVR latency
  estimate about 43 ms; CDF 5/3 measured 112 and 46 ms because frames queued for the decoder).
  Godlike 90 uses CDF 5/3 (89-90 of 90, 48-54 ms).
- **10 FPS drops** (`.131`-`.134`): `ClientDisconnected` for an old connection arrives after the
  new connection's `ClientConnected` (the old pipeline joins its threads first), so the driver set
  proximity false while the new stream ran and SteamVR idled the headset to 10 Hz about six seconds
  later. The driver now counts connections (`InitializeStreaming`/`DeinitializeStreaming`), blocks
  standby while one streams, and pulses proximity from the headset device's `EnterStandby` while
  streaming. SteamVR never queried `ShouldBlockStandbyMode` or the provider's `EnterStandby` in
  `.133`'s logs; only the device hook fires. Verified: four `.134` cells with no standby while
  streaming, and one logged overlapping reconnect.
- **Not checked:** sustained play, Wi-Fi Quality 120 and Wi-Fi 90 live, optical latency.

## Current goal and state (October 7)

The goal is the one in [AGENTS.md](../AGENTS.md#goal). Where it differs from the October 4
objective below, AGENTS.md wins:

- a 3072x3216 per-eye PC render, streamed at 2080x2208 per eye at 207 Hz
- about 200-207 fresh displayed frames per second, at 1000-1500 Mbit/s
- under 30 ms optical motion-to-photon (the October 4 text says 15-20 ms)
- no visible foveation; 4:2:0 is fine

State:

- **Released:** v0.1.0-alpha.9, built from `.63`. **On main:** `.65` (`.64` plus the opt-in
  Wi-Fi UDP transport), not released.
- **On `claude/frame-budget`:** `.93` (`.92` without the dead encoder-side UDP path). It has:
  - server-predicted head poses;
  - UDP as the Wi-Fi default;
  - Stream resolution up to 125 %;
  - four wired connections;
  - the Sharpening setting;
  - a fast 4:4:4 path;
  - a high-priority encode queue;
  - the opt-in setting "Stream only the game's frames"
    ([below](#october-7-late-night-66-74-on-claudeframe-budget));
  - audio cut-out diagnostics;
  - a refresh-rate probe that no longer runs while the headset sleeps;
  - a fix for the server's display helper, which held the panel at 72 Hz after its client restart
    (the stream was refused until the app was reopened);
  - a client restart with `am start -S -W`, plus a retry if the restarted client has no activity
    ([REFRESH-RATES.md](REFRESH-RATES.md)).
- **October 8, later, `.95`-`.97` on the same branch:**
  - `.95` clears a 72 Hz panel pin the headset left behind ([REFRESH-RATES.md](REFRESH-RATES.md)).
  - `.96` keeps the binocular middle at full density in all three peripheral-encoding profiles
    ([LIGHT-FOVEATION.md](LIGHT-FOVEATION.md#where-the-full-density-band-sits-96)).
  - `.97` makes Meta fixed foveated rendering work for the eye draw (hidden setting, off by
    default) and adds layout diagnostics.
  - Result ([table](LIGHT-FOVEATION.md#above-125--through-foveation-october-8-96-97)): above 125 % is
    not cheap at 120 Hz. Strong 148 % with FFR Medium gets 99.7 fresh FPS against about 109 for
    uniform 125 %. At 90 Hz, 148 % holds 87 of 90.
  - **Harness pitfall:** live A/B arms cannot change resolution or foveation (they need a SteamVR
    restart), so such comparisons need one cell per configuration.
  - Next, per the owner: a Virtual Desktop quality baseline, then cheap quality wins, then 207 Hz
    scheduling.
  - **VD baseline, started.** The same static quality scene (3072x3216 source) was streamed through
    Virtual Desktop at the owner's own settings, which were left unchanged:

    | VD setting | Value |
    |---|---|
    | Quality | Godlike, 106 % (SteamVR target 3072x3264) |
    | Codec | H.264+ at 500 Mbps, automatic bitrate off |
    | Refresh | 144 Hz, held 144/144 |
    | Spacewarp | off |
    | Link | PC on Ethernet, headset on Wi-Fi 6E |
    | Reported latency | about 38 ms (VD's own figure, not motion-to-photon) |

    Pyrowave was captured on the same scene and framing (`.99`, 120 Hz, 2496x2656 at 1000 Mbps):
    its text is clearly crisper, its zone plate keeps more detail but shows moiré, and its colour was
    weaker. That colour gap is fixed in `.103`-`.105` (next bullet). The private screenshots stay
    outside the repo.
- **October 8, late night, `.107`-`.108`: full 3072x3216 stream (no downsample).** The owner asked for
  Virtual Desktop's Godlike resolution streamed at full size. Same 3072x3216 render, 2000 Mbps,
  CDF 5/3 mode 5, 690 MHz GPU clock, SteamVR Home, wired:

  | Panel | Configuration | Fresh FPS | Decode p50 (GPU) |
  |---|---|---|---|
  | 90 Hz | full eye swapchain | **90.1 of 90** | 5.4 ms |
  | 120 Hz | full eye swapchain (`.107`, earlier, owner wearing) | 97.7 | 9.0 ms |
  | 120 Hz | full eye swapchain (`.107` and `.108`, later) | 66-68 | 10.5-11 ms |
  | 120 Hz | eye swapchain at 67 % (`.108`) | 71-77 | 8.3-9.2 ms |

  - **Full resolution holds at 90 Hz, not at 120 Hz.** Decode alone takes about 5.1-5.4 ms when the
    GPU is otherwise idle. At 120 Hz the 3072 eye draw (about 3 ms) and the compositor
    (0.9-1.4 ms) preempt it every 8.3 ms, stretching it to 9-11 ms. To fit 120 Hz, decode must
    drop to about 4 ms together with the smaller eye swapchain.
  - `.107` adds an opt-in phase lock (`debug.q3pw.phase_lock=1`): publish decoded frames just
    before the render loop wakes. It gives nothing once decode exceeds the frame period.
    Decoder mode 6 (two chroma pixels per texel) is faster on the bench but slower live at
    3072 (77.8 FPS).
  - `.108` adds a hidden `debug.q3pw.eye_percent` (50-99, unfoveated only): the eye draw goes
    into a smaller swapchain with a bilinear luma tap. Same `.107`/`.108` numbers in the same
    conditions, so `.108` has no regression.
  - `.108` also fixes two server faults:
    - A missing configured audio device now falls back to the default output instead of
      refusing the handshake.
    - The forced GPU level stops after the headset clears it twice, until the server restarts.
      The `display_override` unit test for this has not been run yet.
  - **Tried for 120 Hz at full size, each in ABBA order (fresh FPS):**

    | Change | Result | Notes |
    |---|---|---|
    | Haar instead of CDF 5/3 | 76.5-77 full eye, 79-82 at 67 % (CDF: 66-68 and 73-77) | Bench: 3.7-4.0 against 5.1 ms |
    | Decode at default queue priority (67 % eye, CDF) | 83-87 fresh, but the app drops to 85-87 of 120 frames: judder | Low stays |
    | Render-loop frame wait 0 instead of 4000 µs (Haar, 67 %) | 75-76 against 79-82 | The wait stays |

    Live decode takes about twice the standalone time while the GPU reports 87-91 % busy.
  - **`.109` decode gate, opt-in, rejected as a default.** `debug.q3pw.decode_gate_us=<start>[,<end>]`
    holds each decode until `start` µs after the render loop's wake. A frame later than `end`
    waits for the next period. Unit tested. Haar, 67 % eye, 120 Hz:

    | Arm | Fresh FPS | App frames/s | Decode p50 |
    |---|---|---|---|
    | off | 80-84 | 120 | 7.1-7.5 ms |
    | start 3000 | 80-84 | 120 | 7.1-7.4 ms |
    | window 2500-4500 | 77-78 | 120 | 6.4-6.7 ms |
    | window 2500-4500, default priority | 80-92 | 114-117 (judder) | 5.0-5.7 ms |

    Even serialized, decode takes 5 ms live against 3.3-4 ms on the bench, so full size does not
    fit 120 Hz on this GPU. For 120 Hz, the clarity work moves to the largest stream that fits
    (125-135 %).
  - **125 % in SteamVR Home is slower than the quality-scene numbers.** Fresh FPS at 120 Hz,
    2000 Mbps, unworn headset:

    | Arm | Fresh FPS |
    |---|---|
    | CDF 5/3, 2608x2752, `.109` | 88-91 (decode 7.3-7.8 ms) |
    | Same, PC sharpening off | 91-92 |
    | Same, Quest colour off | 89 (no effect) |
    | Decoder mode 4 instead of 5 | 61-62 |
    | `.97`'s own pair today | 92 |
    | Haar, 135 % | 83 |

    `.97` measured 108-109 at 125 % with 4.8 ms decode on the 60°/s quality-scene pan, so the gap
    is content, not code. Real game content can decode much slower than the quality scene,
    which matters for every "fits at 120 Hz" claim. Re-measure the profiles on real game content.
  - **Largest stream that holds 120 Hz in SteamVR Home (`.109`, CDF 5/3 mode 5, wired, unworn).**
    Each size had its own SteamVR start. Fresh FPS per 20 s block:

    | Stream per eye | Bitrate | Fresh FPS | GPU decode p50 | ALVR decoder stage |
    |---|---|---|---|---|
    | 2080x2208 (native) | 1500 | 118.4-119.9 | 3.4-6.9 ms | 6.2-12.4 ms |
    | 2304x2432 (111 %) | 1500 | 114.9-115.0 | 5.2-5.3 ms | 10.7-11.0 ms |
    | 2560x2688 (123 %) | 2000 | 90.4-90.5 | 7.3-7.4 ms | 14.3-14.6 ms |
    | 2816x2944 (135 %) | 2000 | 77.3-80.7 | 8.3-8.7 ms | 16.3-16.4 ms |

    In this scene, 120 Hz holds up to about 110 %. Full 3072x3216 holds at 90 Hz. Virtual
    Desktop decodes on the Quest's video hardware, but PyroWave decodes on the same GPU as the
    eye draw and the compositor. That is why VD's Godlike preset runs at high refresh and ours
    does not.
  - **`.110` profiles from these sizes.** **Quality 120 Hz** and **Wi-Fi Quality 120 Hz** now
    stream 110 % (2272x2432), the largest size that held 120 Hz; 120 % and 125 % are marked
    "below 120 Hz". A new **Godlike 90 Hz** profile streams the full 3072x3216 with no downsample
    (CDF 5/3, 2000 Mbps, PC sharpening 30, maximum GPU clock).
  - **Full size at 90 Hz in heavy content (`.108`, SteamVR Home with the Library dashboard open,
    wired, unworn).** The earlier 90.1 of 90 was lighter content. Fresh FPS of 90:

    | Wavelet | Bitrate | Fresh FPS | GPU decode p50 |
    |---|---|---|---|
    | CDF 5/3 | 2000 | 64-66 (69 at 690 MHz) | |
    | CDF 5/3 | 1500 | 69 | |
    | CDF 5/3 | 1000 | 76-78 | |
    | Haar | 2000 | 70-74 | 7.7 ms |
    | Haar | 1500 | 78.5-81 | 6.8-7.3 ms |

    Decode cost follows bytes per frame (bitrate / fps; 2000 Mbps at 90 Hz is 2.78 MB). With the
    GPU otherwise idle (`decoder_ab wavelets 6144 3216 <bytes>`, 690 MHz), CDF 5/3 decodes in
    4.53 / 4.96 / 5.43 / 5.75 ms at 0.6 / 1.39 / 2.08 / 2.78 MB and Haar in 3.56 / 3.83 / 4.01 /
    4.17 ms. Dequant is 1.28-1.94 ms of that standalone but about 4.4 ms live at 2000 Mbps
    (iDWT 3.1-3.5 standalone, 4.8 live): sharing the GPU with the 3072 eye draw inflates it
    about 2.3x.
  - **Neither content nor the eye draw explains that inflation.**
    - Fixed foveated rendering (Static Medium, VrApi `Fov=2`) on the eye draw at 690 MHz:
      CDF 5/3 2000 gave 65.8-66.1 and Haar 1500 gave 79.8-82.8, the same as without it.
    - Bench sources: `decoder_ab` now takes `AB_SOURCE=<I420 file>`. At equal clocks, a stock
      photo and a text-heavy dashboard image cost 15-25 % more dequant than the synthetic source,
      at both 1.39 and 2.78 MB per frame. On the dashboard image, Haar and CDF 5/3 are within
      1 dB in luma PSNR: 43.0 against 42.3 dB at 1.39 MB, and 52.5 against 53.3 dB at 2.78 MB. On the photo,
      CDF 5/3 is 1.5-2.7 dB better.
    - VrApi reports about 7 GPU preemptions per vsync in every configuration, at 90 Hz and at
      120 Hz.
  - **`.111`: Godlike runs at 80 Hz; Skip invisible detail.**
    - Full size holds 80 Hz with Haar at 1500 Mbps in the heavy scene: 79.6-80.1 of 80 (`.108`)
      and 78.5-80.0 of 80 (`.111`). CDF 5/3 at 1500 gave 74-78 of 80. The **Godlike** profile is
      now 80 Hz, Haar, 1500 Mbps (renamed "Quest 3 Godlike 80 Hz").
    - **Skip invisible detail** (`video.pyrowave.skip_invisible_detail`, on by default) adds a
      quality ceiling to the encoder's rate control: every discard in a rate-control bucket
      below 56 is applied even when the frame fits its budget. Buckets are about 1.5 dB apart
      in weighted distortion per byte. The new `patches/pyrowave-quality-floor.patch` adds
      `pyrowave_encoder_set_quality_floor()` plus the shader; `PYROWAVE_RDO_FLOOR=<bucket>`
      overrides it for experiments. The bitstream is unchanged, so the client is unaffected.
    - Calibration, `decoder_ab wavelets 6144 3216 2777778` with `AB_SOURCE`:

      | Floor | Photo bytes (dB, Haar / CDF) | Dashboard bytes (dB) |
      |---|---|---|
      | off | 2.78 MB (59.5 / 62.2) | 2.78 MB (52.5 / 53.3) |
      | 54 | 1.61 / 1.21 MB (56.0 / 56.6) | 2.78 MB (unchanged) |
      | 56 | 0.83 / 0.66 MB (54.6 / 55.1) | 2.52 / 2.39 MB (51.6) |
      | 58 | 0.62 / 0.54 MB (53.4 / 54.0) | 2.01 MB (48.8) |
      | 62 | 0.48 / 0.46 MB (51.6 / 52.4) | 1.39-1.46 MB (43.0 / 42.8) |

      The synthetic source was unchanged at 56. CDF decode of the photo fell from 5.76 to 4.11 ms.
    - Live, in the heavy scene at 2.34 MB per frame, frames still fill the budget with the
      floor at 56 (confirmed in `openvr_config`). That content needs more than the ceiling
      allows, so the setting helps only easier content there.
  - **Decode priority at full size (`.112`-`.115`).** At 90 Hz (Haar 1500, heavy scene, ABBA)
    default priority beat LOW: 84.6 / 83.4 against 79.9 / 79.3 fresh, fence 6.7-7.1 against
    10.7-11.0 ms. `.112` therefore chose default at ≤90 Hz. At 80 Hz (the Godlike profile) LOW won:
    79.2 / 79.3 / 80.2 / 78.9 with no stale frames, against 78.6 / 78.0 / 78.3 with 0-10 stale a
    second, and total latency was no lower. `.115` restores the original rule (LOW for 4:2:0 at
    ≤120 Hz) ([DECODE-PRIORITY.md](DECODE-PRIORITY.md)).
    - In those 90 Hz blocks all 90 frames a second arrive and decode. The 6 lost a second are
      superseded: arrival gaps p10/p90 7.6-8.6 / 13.6-14.3 ms against an 11.1 ms period put two
      frames in one display period. Frame ids (pose timestamps) jump by about ±3.7 ms because
      the client polls tracking 3 times a frame and the server renders from the newest sample.
  - **120 Hz keeps LOW (Quality 120, CDF 5/3, 110 %, 1500 Mbps, `.113`).** LOW: 118.6 / 116.1 /
    117.2 fresh, fence 7.0-7.8 ms, VrApi stale 0-4 a second. Default: 118.3 / 113.8, fence
    4.9-5.0 ms, but stale 11-17 a second (judder). ALVR's decoder stage fell from 8-10 to 6 ms
    while its vsync queue rose from 15.3 to 17-21 ms.
    - **`.113` opt-in `debug.q3pw.gl_priority=high|low`:** the client's own GL work (eye copy,
      staging) runs in a second EGL context, shared with wgpu's and created at that
      `EGL_IMG_context_priority` level. The driver grants HIGH (`[Q3PW_GL_PRIORITY]
      requested=0x3101 granted=0x3101`). With default decode priority it gave 116.5 fresh and
      stale 7-12 a second in the one valid block (the other came up pinned at 72 Hz). That is
      not enough to drop LOW at 120 Hz; it stays opt-in.
  - **`.114` opt-in `debug.q3pw.input_polls_per_frame=1..16`** (default 3, as upstream): the
    client's tracking poll rate. Each sample is predicted for `now + offset`, so the server's
    newest sample is up to one poll interval stale (3.7 ms at 90 Hz). Godlike 80, ABBA: 8 polls
    did apply (frame id gaps fall on multiples of 1.56 ms instead of 4.17 ms), but their spread
    grew to ±6 ms (6.25-18.75 ms against 8.25-16.75 ms). The jitter is the game's pose-fetch
    time or tracking delivery moving by several ms, which 3 polls only rounded. Fresh FPS 75.6 /
    74.3 against 78.1 / 76.4, one 8-poll block with 7-12 stale a second: no gain shown, default
    stays 3. Release logcat drops info-level Rust lines, so `[Q3PW_INPUT_RATE]` is not visible.
  - **`.117`: the direct eye copy is the default (`debug.q3pw.direct_eye_copy=0` restores
    staging).** Play sessions never set the property, so every play test until now (and the
    `.111`-`.115` blocks above) ran ALVR's staging renderer. Staging copies the decoded buffer
    into staging textures, waits with glFinish, then draws them again with wgpu. The `.116` trace
    markers (J/I around the swapchain acquire) put 3.2-3.4 ms p50 of the render loop in that
    draw at 120 Hz. The acquire itself takes 0.01 ms. Staging also ignores headset sharpening;
    the owner's sharpening runs on the PC, so the image doesn't change.
    - Godlike 90 (Haar, 3072x3216 full size, 1500 Mbps, LOW priority), `.116`, same session:
      direct 88.8 / 89.4 fresh of 90.1 against staging 79.7 (79.3-79.9 earlier tonight). ALVR
      latency estimate 50.6-52.1 against 63.4 ms. VrApi stale 0-1 a second in both.
    - Quality 120 (CDF 5/3, 110 %, 1500 Mbps): direct 117.3 against staging 118.7 / 119.3, with
      decode GPU 3.2 against 6.3-7.0 ms, app GPU 4.0 against 5.3-5.6 ms, GPU load 0.61 against
      0.83-0.88 and latency estimate 39.8 against 46-50 ms. VrApi stale 2-4 against 0-1 a
      second. The first direct block caught only 4 s of trace at stream start (73 fresh) and is
      discarded.
    - `.117` with no properties set: Godlike 90 88.9 fresh of 90.1, so the default takes the
      direct path.
    - **Full size at 120 Hz on direct (Haar, 3072x3216, 2000 Mbps, `.117`):** LOW 102.2 fresh
      (17.5 frames a second replaced before decode). Default decode priority 111.1 / 111.8 /
      112.6 / 114.1, but the render loop sees only 115-116 of 120 display periods and VrApi
      stale runs 1-22 a second: the synchronous glFinish after the eye draw waits 7.4-7.7 ms
      behind decode. Staging reached 66-82 here on October 8.
    - **Async eye copy at full size 120 Hz (`debug.q3pw.async_eye_copy=1`, default priority) is
      rejected again:** 91.5 / 83.9 against 112.6 / 114.1 synchronous. Stale is 0, but the copy
      completes 8.4-10.8 ms later behind decode and frames are deferred meanwhile.
    - **A high-priority GL context does not shorten that wait** (`debug.q3pw.gl_priority=high`,
      default decode priority, ABBA): 111.2 / 111.0 against 112.7 / 111.5, eye draw to
      glFinish still 4.9-7.5 ms p50, stale 4-18 a second in both.
    - **`debug.q3pw.release_fd=1` (flush and a fence handed to the decoder instead of glFinish)
      at full size 120 Hz, ABBA:** fresh 112.7 / 112.2 against 112.4 / 112.0. The render loop
      now sees 119.8-120.1 display periods instead of 116.4-116.7, and stale was 0-5 a second
      in one block (4-14 without), 0-22 in the other. Same fresh FPS; it stays opt-in, but it
      is the candidate for full size at 120 Hz once a worn test can judge smoothness.
    - Full size at 120 Hz is now GPU-bound: GPU level 7 (690 MHz), GPU load 0.94, decode 4.8 ms
      GPU and 7.3 ms to its fence. 1500 Mbps instead of 2000 gives the same 112.9 fresh
      (decode 4.6 ms). Only less GPU work per frame moves it (decode cost, or the
      eye copy, see [LIVE-SURFACE-VIDEO.md](LIVE-SURFACE-VIDEO.md)).
    - Where the GPU time goes at full size 120 Hz (`.117`, 1000 Mbps, default priority):
      decode stages iDWT 2.4-2.9 ms and Dequant 1.5-2.1 ms per frame; the eye copy's GL timer
      (`debug.q3pw.eye_gpu_probe=1`) reads 2.5-2.7 ms p50, which includes time the GPU spends
      on decode alongside it.
    - **A smaller eye swapchain does not help full size at 120 Hz** (`debug.q3pw.eye_percent=67`,
      ABBA): 113.2 / 113.7 fresh against 113.5 / 113.6, eye timer 2.4 against 2.55 ms. ALVR's
      latency estimate in the same game-stage mode was 49 against 53-56 ms (decoder queue 0.2
      against 4.2 ms); the other 67 % block was in the low game mode (38 ms) and doesn't count.
      Not followed up. `.118` filters that path with a tent as wide as the downscale (same four
      fetches as the old bilinear tap); untested live.
    - **`.118`: decoder mode 6 (paired chroma) is the default** for Haar and Decoder V2. Full
      size 120 Hz, ABBAAB on `.117`: 115.0 / 115.3 / 116.4 fresh against 111.4 / 112.0 / 110.4,
      GPU decode 3.4-4.1 against 4.5-4.6 ms, fewer stale frames. Quality 120: 120.0 / 120.1
      against 119.0 / 118.5 / 119.6. Same decoded planes. Details:
      [PRESENT-YCBCR.md](PRESENT-YCBCR.md). Earlier runs that seemed to show this didn't apply
      mode 6 (the harness set only `debug.q3pw.cdf53v2`), and identical arms still differed by
      3 FPS, so check the applied mode in the log for every arm.
    - Decode priority on direct, Quality 120: LOW 120.0 against default 119.3 / 119.9 with
      fewer stale frames; the LOW rule at 120 Hz and below stays.
    - **`.118` verified with no properties set (wired, 1000 Mbps, `local118-cea89c8`):**
      - full size 120 Hz: LOW (the default rule) 115.4 / 117.1 fresh, default priority 118.3 /
        115.7 / 118.3; `.117` LOW was 102.2. GPU load 0.88 against 0.94, VrApi app GPU 6.0 ms.
        The LOW/default gap is inside the noise and LOW has fewer stale frames, so the rule stays;
      - Godlike 90 full size: 89.5 / 90.1 of 90.1, stale 0-2 a second;
      - Quality 120: 115.1 / 119.7. In the first block every frame decoded, but 5 a second were
        superseded before display.
    - **`.119` (`local119-32861bd`): automatic decode priority picks LOW only up to 2.0 G decoded
      pixels a second**, so full size at 120 Hz (2.37 G) now gets default priority; Godlike 90,
      full size at 80 Hz and Quality 120 keep LOW (unit-tested, not re-run live). ABBABA at full
      size 120 Hz, GPU level 7 in every block: automatic 118.6 / 114.4 / 116.0 against forced LOW
      117.4 / 115.5 / 117.7. That's noise, and LOW no longer replaced frames before decode (R 0-0.3
      a second), so the change is kept only for the `.118` evidence. See
      [DECODE-PRIORITY.md](DECODE-PRIORITY.md).
    - **Check the GPU level per block.** VrApi's `CPU4/GPU=4/N,.../MHz` changed between blocks
      on October 9: the mode 6 ABBAs ran at level 4 (640 MHz) throughout, but the `.118`
      `release_fd` set mixed level 7 and level 4, and a Quality 120 set mixed 690, 640 and 545
      MHz. Those comparisons are confounded. The private harness now prints the level per block.
    - `release_fd` re-run on `.119` at full size 120 Hz, level 7 in all six blocks: on 118.0 /
      115.2 / 118.9 fresh against off 116.3 / 117.5 / 116.8, a tie (the `.118` "loss" was the
      clock). With it every display period is served (120.2 against 117.5-119.7 a second), and the
      client compositor's 4.9 ms moves into the vsync queue (0.6 and 18-20 against 15.5 ms), so
      ALVR's total is unchanged. Neutral; stays opt-in.
  - **The maximum GPU clock was not applied in these runs.** `quest3_max_gpu_clock=true`, but
    `debug.oculus.gpuLevel` read empty and VrApi showed level 4 (640 MHz). After the helper's
    `GPU_LEVEL_REVERTS` (2) reapplications it stops until the server restarts. Setting the
    property by hand held through every harness client restart. **Fixed in `.121`:** the
    runtime applies the level live (cleared: level 4 within 3 s; 7: 690 MHz within 6 s), so the
    helper now rewrites a cleared level without a wake or client restart, and counts reverts only
    when a display change restarts the client.
    - Eye pass at full size: chroma reads cost about 1.3 ms of its 2.7 ms (probes 3-5, `.120`),
      not write compression; removing them didn't raise fresh FPS at full size 120 Hz. See
      [PRESENT-YCBCR.md](PRESENT-YCBCR.md#eye-pass-cost-at-full-size-october-9-119-120).
    - **`.122` (`local122-c09bca8`): LOW decode priority for 4:4:4 too.** Quality 120 4:4:4
      (CDF 5/3, 1500 Mbps) at default priority gave 109-116 fresh FPS against 4:2:0's 119-120,
      all of it frames superseded after decode. Forced LOW: 118.6 / 119.6 / 119.9 against 115.7 /
      113.6 / 116.2 interleaved; on `.122` automatic 119.6 / 118.1 against forced default 110.9 /
      108.8. Latency within noise. See
      [DECODE-PRIORITY.md](DECODE-PRIORITY.md#444-at-quality-120-october-9-121-122).
    - **`.123` (`local123-0f3c4d8`): 4:4:4 gets LOW only up to 1.5 G pixels a second.** On `.122`
      full-size 4:4:4 at 90 Hz fell under LOW and lost (75.5 against 83.5 fresh at default).
      Full-size 4:4:4 decode (CDF 5/3) takes 8.2-8.9 ms: 83.5 fresh at 90 Hz and 77.5 at 120 Hz at
      best. Godlike with 4:4:4 needs about 80 Hz or a faster 4:4:4 decode.
    - **`.124` (`local124-e3f8d31`): Haar 4:4:4 gets the packed present path** (haar32 mode 7,
      `patches/pyrowave-haar444.patch`). Standalone full size 4.58 ms against 13-18 ms before (CDF
      mode 7: 6.45). Live full size 1500 Mbps: 86-88 fresh at 90 Hz, 90-92 at 120 Hz (4:2:0 on the
      same build 88-90 / 114-118). At 120 Hz the GPU is full (99 %); LOW priority still loses at
      90 Hz. See [HAAR32.md](HAAR32.md#mode-7-444-in-the-present-buffer-124-october-9).
    - **`.125`-`.126` (`local126-32260a4`): Haar 4:4:4 mode 8** (chroma pairs, one eye-pass fetch
      for Cb and Cr) is the 4:4:4 default; `debug.q3pw.haar32` accepts `7` and `8` from `.126`
      (before, the `m7` harness arm silently ran the default). Full size 120 Hz, interleaved and
      verified per block: 91.0 against 90.6 fresh for mode 7, within noise; app time 0.15 ms
      lower. The limit is memory traffic plus the 7 ms live decode, not fetch count. See
      [HAAR32.md](HAAR32.md#mode-8-444-chroma-pairs-125-october-9).
    - **`.127` (`local127-e9c06f5`): `[Q3PW_BLOCK_STATS]` with `debug.q3pw.decode_stages=1`**
      (`patches/pyrowave-block-stats.patch`). At full size 4:2:0, 1500 Mbps, 120 Hz no 32x32 block
      arrives empty; 45 % of the finest luma 8x8 sub-blocks are coded. Skipping empty blocks is
      dropped. See [DECODE-STAGE-PROBE.md](DECODE-STAGE-PROBE.md#block-occupancy-127-october-9).
    - **`.128` (`local128-5323ce6`): `debug.q3pw.dump_frames=N`** writes the next N (at most 16)
      complete codec frames to the app's external files directory. With
      `tools/entropy/pw2qcf.py`, the QR coder saves 15-17% on the real encoder's blocks, worth
      +2.0 dB at 120/1500. See [ENTROPY.md](ENTROPY.md#the-real-encoders-blocks-october-9).
    - **`.129` (`local129-87633bd`): encoder CSF scaled by stream rows / 2208**
      (`patches/pyrowave-csf-panel.patch`, server side). At full size this is +0.5 dB
      PSNR-HVS-M at panel resolution, and it is neutral at 125 %. Live full size 120 Hz: 116-118
      fresh, unchanged. See
      [ENCODER-CSF.md](ENCODER-CSF.md#4-supersampled-streams-scale-by-panel-rows-129-october-9).
    - **`.130` (`local130-15a432f`): coarse-level weight 6x / (rows / 2208) for streams at least
      1.4x the panel's rows** (4.1x at full size; server side, same patch). It matches upstream's
      blocking at full size and scores +0.54 dB PSNR-HVS-M at 1500, +0.66 at 1000. 125 % keeps 6x.
      Live full size 120 Hz: 116.1, 117.2, 114.4 fresh. See
      [ENCODER-CSF.md](ENCODER-CSF.md#5-coarse-level-weight-for-supersampled-streams-130-october-9).
  - **Client phase lock and latency (`debug.q3pw.phase_lock=1`, native, 120 Hz, 1500 Mbps).**
    Two alternating rounds, medians of ALVR's estimate:
    - Fresh FPS: 118.9-119.9 with the lock, against 118.4-119.2 without it.
    - Decoder queue: 1.8 ms with the lock, against 1.6-2.6 ms without it.
    - Total after the game stage: 35.5-38.6 ms with the lock, against 36.8-42.6 ms without it.
    - The vsync queue is 14.5-14.8 ms in every block.
    - The spread comes from the decoder stage (6-12 ms), not the lock. The lock stays opt-in.
    Details are in [LATENCY.md](LATENCY.md#client-phase-lock-at-120-hz-october-8-109).
  - **Harness traps:**
    - A force-stopped client often comes back pinned at 72 Hz.
    - Set `debug.oculus.refreshRate=120` while awake, before `am start`. That made 4 of 4 starts
      clean.
    - Re-assert proximity every 5 s while measuring, or the unworn headset sleeps after about
      15 s and SteamVR drops to 10 frames a second.
    - Sleep, clear `debug.oculus.refreshRate`, then wake helps but adds a compositor layer
      (TW about 1.4 ms).
    - The running server rewrites `session.json` on shutdown. Edit it only after SteamVR exits.
- **October 8, night, `.106`: wired 120 Hz quality is the first choice in the dashboard.** The owner's
  direction is maximum quality and lowest latency at a smooth 120 Hz over USB, set from the PC
  as Virtual Desktop does.
  - **Streaming profile** now lists **Quality 120 Hz** first (marked recommended for wired),
    then Wi-Fi Quality and Competitive 207 Hz. The fresh install is still the 400 Mbps / 72 Hz
    candidate.
  - **Stream resolution** adds 135 % and 150 % (3096x3312, close to VD's 3072-wide Godlike), labelled "below
    120 Hz": the headset decodes 125 % within the frame and larger sizes at about 90-105 FPS.
  - New **Colour** row on Presets: Vivid (Quest gamut, default) or Accurate (Rec. 709).
  - Dashboard and session tests only. Not run on the headset (the client is unchanged apart
    from its version).
- **October 8, night, `.103`-`.105`: colour now matches Virtual Desktop**
  ([CHROMA.md](CHROMA.md#colour-against-virtual-desktop-october-8-103-105)).
  - `.103` fixes a bug: the headset squeezed every PyroWave frame into 16-235 (a MediaCodec
    work-around), lifting blacks and dulling whites and colour.
  - `.105` adds **Quest colour** (on by default): the stream uses the headset's own gamut, as VD
    does, instead of Rec. 709. Saturation and white point now match VD's screenshot.
  - Frame rate unchanged (119 fresh FPS in the same static cell). Not yet seen by the owner.
- **October 8, afternoon, `.98`-`.99`: sharpening moves to the PC**
  ([SHARPENING.md](SHARPENING.md#in-the-streamer-98-option-99-setting)).
  - New setting **Sharpening location**, PC by default: the streamer sharpens luma before
    encoding, so the Quest does no extra work.
  - On the headset at 120 Hz / 1500 / 2080 (static): PC k=0.15 looked crisper than headset 50 at
    the same frame rate.
  - Two new profiles, **Competitive 207 Hz** and **Quality 120 Hz**, fold in CDF 5/3, the better
    downsample kernel and PC sharpening. Quality held about 117 FPS on the headset while panning;
    Competitive has not been run.
- **October 8, evening: Horizon OS build 209 blocks rates above 120 Hz.** The headset updated itself
  (`ro.vros.build.version=209`, built October 6). Virtual Desktop's developer reports the update
  broke high refresh rates. A 207 Hz cell on `.98` had already looped: the client was offered only
  72/80/90/120 Hz.
  - `.100` stops that loop after four display-change restarts in 90 s and pauses forcing for
    5 minutes. `.101` points its message at the OS update instead of Meta Quest Link
    ([REFRESH-RATES.md](REFRESH-RATES.md#restart-loop-with-meta-quest-link-running-october-8-100)).
  - The 207 Hz work (Competitive profile, not forcing native rates) waits for a fixed OS, or for a
    check that forcing over USB still works on build 209. Until then, work at 120 Hz.
- **Headset client (October 8, late night):** `.108` is installed with its pair
  `workspace/runtime-local108-play` (3072x3216 stream, 90 Hz, 2000 Mbps, game audio off).
  `.107` is staged in `workspace/review/local107-27a064f` with `workspace/runtime-local107-play`.
  Earlier: `.105` (pair `workspace/runtime-local105-e3891a0`) and `.106` (staged in
  `workspace/review/local106-c39362c`). The owner's `.92`
  play pair is still staged (`workspace/runtime-local92-play`). Reinstall its APK before playing
  `.92`, or play the `.99` pair. Virtual Desktop's registration is untouched.
- **Best short screens** (10-12 s, 207 Hz, 2080x2208, Haar, 1000 Mbit/s, 690 MHz GPU clock):
  194-197 fresh FPS over USB with the direct eye copy, 189-195 over Wi-Fi 6E.
- **Not established:** sustained gameplay, optical motion-to-photon latency, image quality on par
  with Virtual Desktop.

**Plan from October 7, evening:** [PLAN.md](PLAN.md). The owner played `.65` and set new priorities:
finish the network stack, then sharpness and clarity (bitrate use, colour), then latency.

The per-claim summary is the [scorecard](WHOLE-STACK-SCORECARD.md). The current next steps are
[after the `.64` section](#next-steps-after-64). The dated sections below are a record and stay as
written.

## Objective and acceptance

First achieve **2080 × 2208 per eye, 120 Hz, 4:2:0, no foveated encoding**, with
PyroWave decoded directly on Quest 3 Adreno using Vulkan. Prioritize fresh frames,
frame pacing, image correctness and latency over bitrate or headline refresh.
The current bridge imports Vulkan AHardwareBuffers into GLES/OpenXR eye images;
presentation is not entirely Vulkan.

Later explore higher resolutions and runtime-supported 207/240 Hz. The owner's
aspirational endpoint is 3072 × 3216 per eye at 207 Hz and 15–20 ms
motion-to-photon. Neither that latency nor sustained native 120 fresh FPS has
been established. Runtime acceptance, submitted frames, GPU completions and
fresh displayed frames are different measurements.

The owner permits improving the workflow, test duration and architecture when
supported by evidence. Preserve correctness, rollback and honest measurements;
the previous agent's process is not mandatory. A handoff does not automatically
resume paused hardware work or unattended workers.

## October 7, late night: `.66`-`.74` on `claude/frame-budget`

Builds from branch `claude/frame-budget`, local only:

| Build | Commit | Change |
| --- | --- | --- |
| `.66` | `c9c38c5` | Frame budget from the present rate, on by default |
| `.67` | `cec2857` | `[Q3PW_PRESENT]` counts the compositor presents the driver receives; the scene gains a frame-time cap |
| `.68` | `864ef69` | Server-predicted head poses; UDP becomes the Wi-Fi default |
| `.69` | `c01280a` | Stream resolution up to 125 % |
| `.70` | `71e5ce2` | Four wired video connections by default |
| `.71`-`.73` | `ae7b380`, `8d0fc77`, `e38216f` | Sharpening: debug property, then setting, then centre-only |
| `.74` | `0f3c97a` | Decoder V2 mode 7: 4:4:4 packed into the present buffer |
| `.75` | `a1cc167` | Sharpening uses a linear kernel instead of CAS |
| `.76` | `11dc2e4`, `43daf79`, `375c3ee` | Encoder stage timing, `[Q3PW_ENCODE_TIMING]` and `[Q3PW_RENDER_GPU]` |
| `.77` | `e7e6bec`, `937ba46` | GPU priority experiments (`ALVR_PYROWAVE_QUEUE`, D3D11 thread priority) |
| `.78` | `90788e7` | PyroWave encodes on a high-priority compute queue by default |
| `.79`-`.82` | `8a91b0d`, `6bc5632`, `f3a77db`, `b7cb64b` | The game's frame rate from SteamVR's frame timing (diagnostics, then detection) |
| `.83` | `8137a94` | Setting: Stream only the game's frames (off by default) |
| `.84` | `8b0b764` | Audio diagnostics: the client's `[Q3PW_AUDIO]` statistics; the scene can play silence |
| `.85` | `df7f838` | The refresh-rate probe waits until the app is shown and re-probes an unreliable result (PLAN 1.6) |
| `.86` | `036a648` | The probe no longer reads a refreshRate of 72 as a pin (HorizonOS writes it) |
| `.87` | `cab68b3` | Proximity held through the server's client restart (rejected: not the cause) |
| `.88` | `fe9e231` | 2.5 s pause in the server's client restart (rejected: 3 of 4 restarts stuck) |
| `.89` | `6b20675` | The display helper writes only the values that change (fixes the 72 Hz hold) |
| `.90` | `cab4918` | `.89` without the `.87` hold; 4 of 4 restarts streamed first time |
| `.91` | `7d332d2` | A restarted client with no activity after 10 s is started once more |
| `.92` | `4b760b5` | The client restart uses `am start -S -W` (12 of 12 direct starts, against 14 of 16) |
| `.93` | `3ee2cdc` | The old encoder-side PyroWave UDP path is deleted (PLAN 1.3); no behaviour change |
| `.94` | `b2d3685` | The panel rate is forced only above 207 Hz (rejected, reverted in `62e4abc`) |

**Frame budget:**

- On its own it is neutral in tests. SteamVR presents at the panel rate even when the game is
  slower, because it reprojects into a new present every vsync
  ([BITRATE.md](BITRATE.md#frame-budget-from-the-present-rate-66-67-october-7)).
- `.83` (October 8) finds the game's new frames in SteamVR's frame timing: entries with a
  non-zero client frame interval.
- With the opt-in **Stream only the game's frames**, the driver streams only those frames. At
  207 Hz / 1000 Mbit/s, a game at 121 fps got 1025 KB per frame instead of 604 KB (1.7x), with
  the same 120 new frames a second.
- A game at full rate is unaffected.
- How it looks and feels in the headset is untested
  ([BITRATE.md](BITRATE.md#streaming-only-the-games-frames-79-83-october-8)).

**Audio (`.84`):** the harness found no cut-outs at 207/1000 or 120/1500 wired. Audio arrived at
100 packets/s with gaps of at most 22 ms, and the headset buffer never ran dry while streaming.
The owner's cut-outs need a real game on `.84`; the server log then shows `[Q3PW_AUDIO]`
windows ([PLAN.md 1.5](PLAN.md)).

**Wi-Fi tracking:**

- On `.67`, UDP beat TCP for ALVR's stream socket: 2.85% against 4.2% repeated poses at 120 Hz
  and 1250 Mbps.
- CS7 didn't help, so EF stays.
- On `.68`, the PC extrapolates the head pose when no sample arrives before a vsync, and the
  headset repeats the same extrapolation to reproject. ABBA gave 0.45% repeated poses with it and
  2.25% without.
- Wired was unchanged: about 187 fresh FPS at 207 Hz, on or off.
- The under-2% checkpoint is met in the harness. The owner's worn test for head-movement stutter
  is still needed.
- See [TRANSPORT.md](TRANSPORT.md#late-tracking-on-wi-fi-67-68).

**Defaults in `.68`:**

- The stream socket and PyroWave transport are UDP; USB always uses TCP.
- `headset.extrapolate_late_head_poses` is on; changing it needs a SteamVR restart.

**Harness notes:**

- Session snapshots read every key the plan sets. A new setting therefore has to be added to
  both runtimes' `session.json` before a cell can set it.
- The Wi-Fi setup replaces the runtime's client entry with `q3pw-wifi.client`. Restore the wired
  entry before a USB cell, or the "wired" cell streams over Wi-Fi.
- October 8: three cells failed with "No stream after relaunch". In each, the panel stayed at
  72 Hz, the client then confirmed only 72/80 Hz, and the server refused 207.
  - One case came between arms, after the server's display helper restarted the client
    ("Failed to find resumed state line").
  - What fixed it, with the headset awake:
    1. force-stop the app;
    2. `setprop debug.oculus.refreshRate ''`, then `207`;
    3. restore the previous value.
  - This is PLAN #33, reliable refresh switching.
  - **Cause** (harness only): the server's GPU-level change wakes the headset and then broadcasts
    `automation_disable`. That also drops the harness's proximity hold, and the headset on the
    desk sleeps.
  - The harness then set `debug.oculus.refreshRate` to the value it already held. HorizonOS
    ignores a set that doesn't change the value.
  - **Fix:** `live56.py` now clears the property first whenever the panel is not at the rate.
    The next cell passed both arms with no relaunch.
  - For a worn headset the helper's release is correct.

**Supersampled stream (`.69`):**

- Stream resolution gains 110/120/125 %.
- 125 % (2592x2784) holds 120 Hz wired: 115.5 fresh FPS with a 7.7 ms decode fence.
- At 1500 Mbps, offline, it keeps 1.3 dB more detail than the panel-size stream.
- See [RENDER-ENCODE-RESOLUTION.md](RENDER-ENCODE-RESOLUTION.md#supersampled-stream-at-120-hz-68-october-7).

**Sharpening (`.71`-`.73`):**

- The setting is Video > PyroWave > Sharpening (0-100, off by default).
- It applies CAS to luma in the eye shader, in the centre 60 % of each eye.
- At 50:
  - no frame-rate cost at 120 Hz with stream 100 %;
  - about 5 FPS at 207 Hz;
  - about 8 FPS at 120 Hz with stream 125 %.
- Headset screenshots measure about 40 % more detail.
- See [SHARPENING.md](SHARPENING.md).

**Fast 4:4:4 (`.74`):**

- Full chroma (4:4:4) with CDF 5/3 now uses Decoder V2 mode 7. Luma, Cb and Cr are packed as
  quads into one buffer, and the eye shader converts them, with no conversion pass.
- Wired at 120 Hz: 116 fresh FPS at 1500 Mbps and 109-113 at 2000, against 98-106 on the old path.
  4:2:0 gets 117-119. At 207 Hz/1000: 132 against 103.
- Screenshot colour matches the old path.
- See [DECODER-V2.md](DECODER-V2.md#mode-7-444-packed-into-the-hardware-buffer-74-october-7).

**Clarity budget (PLAN 2.2, [CLARITY-BUDGET.md](CLARITY-BUDGET.md)):**

- Offline, scored at the panel's 25 px/deg. At 120 Hz the largest loss is the compositor's bilinear
  display resampling: 2.6 dB at 2080, against 0.7 dB for quantization at 1500 Mbps.
- At 207 Hz / 1000, quantization dominates (3.1 dB). FP16 costs nothing.
- Sharpening 50 recovers 1.2 of the 2.2 dB that is recoverable at 120 Hz / 2080. A bigger eye
  swapchain recovers almost nothing.
- So, at 120 Hz / 100 %, Sharpening 50 is the measured choice, pending the owner's look.
- `.75` changes the kernel from CAS to linear: +1.69 instead of +1.23 dB offline at 120 Hz / 2080,
  fewer overshooting pixels, and about 10 FPS cheaper than CAS at 207 Hz
  ([SHARPENING.md](SHARPENING.md)).

**Latency, server side (`.76`-`.78`, [LATENCY.md](LATENCY.md)):**

- ALVR's "encoder" stage (3.0-3.6 ms at 120 Hz / 1500, 5.7-6.5 ms under a game-like GPU load) is
  mostly waiting for the game's frame to finish on the GPU. PyroWave's own encode is about 0.3 ms.
- `.78` encodes on a compute queue at high global priority: the encode's GPU wait falls from
  0.63-0.72 to 0.37-0.39 ms (ABBA) and the stage to 2.0-2.8 ms. `ALVR_PYROWAVE_QUEUE=graphics`
  restores the old queue.
- Probes show the streamer's GPU work runs beside a game's, not behind it, so moving the frame
  render from D3D11 to Vulkan would not help. D3D11 GPU thread priority changed nothing.
- On `.78` the estimate is 39.8 ms. The large stages are the vsync queue (13.7 ms, the runtime's
  lead), network (5.7) and decoder (5.4).

**Next:**

1. Owner tests:
   - 4:4:4 (Full chroma), CDF 5/3, 120 Hz at 1500 and 2000 Mbps, on `.74`.
   - `.68`+ over Wi-Fi with head movement.
   - 120 Hz, 1500 Mbps, stream 125 % with game render 150 %, against stream 100 %.
   - At 120 Hz, stream 100 %: Sharpening 50 against 0. Check whether the edge of the centre region
     shows.
2. Owner test of `.83` **Stream only the game's frames**:
   - 207 Hz, 1000 Mbps, a real game that runs below 207 fps;
   - on against off;
   - look for sharper frames, and for judder or rougher head rotation.
   - If clean, make it the default (PLAN 2.1).
   - Play on `.84` or later, so a cut-out shows in the server log as `[Q3PW_AUDIO]` windows
     with `silent_batches` above 0 (PLAN 1.5).
   - Run `python -m tools.quest3.play_log record <dir outside the repo>` during play, then
     `report <dir>` for a per-minute table of fresh FPS, poses, latency, drops and audio
     (PLAN 1.7).
3. (Done in `.70`: four wired connections by default. Network p99 is 2.6 ms shorter and the
   frame rate is unchanged. See
   [BITRATE.md](BITRATE.md#four-wired-connections-69-default-from-70-october-7).)
4. Entropy coding (PLAN 2.4, [ENTROPY.md](ENTROPY.md)):
   - A context coder would save about 25% of the bits, worth +2.0–3.5 dB.
   - A cheap static per-group code saves only 8–10%.
   - Prototyped October 8 (`tools/entropy/`):
     - A per-block rANS coder codes a 120 Hz / 1500 frame 20.5% smaller.
     - The Quest decodes it, exact, in 2.65 ms. That misses the 2 ms target, but it would fit at
       120 Hz.
     - Parked until the owner's 120 Hz tests. See
       [ENTROPY.md](ENTROPY.md#a-real-coder-and-its-decode-on-the-quest-october-8) for what
       building it needs.
5. Engineering next, as of October 8 (`.93`):
   - **The forced 207 Hz churn** (PLAN 1.6): the fix to try and how to measure it are in PLAN.md.
     `.94` (stop forcing native rates) was rejected: a 72 left by the shell pinned the panel and
     refused one stream. Keep the forced rate on at 207 Hz; its 10-15 s of restarts also
     recover from that 72 ([REFRESH-RATES.md](REFRESH-RATES.md)).
   - **4:4:4 decode at 120 Hz / 2000** (PLAN 2.5): the decoder takes 8.0-8.1 ms of the 8.3 ms
     period. The iDWT is about 3 ms at any bitrate, and dequant grows with bitrate (2.1-2.3 ms at
     2000, 1.5-1.6 at 1500). See
     [FRESHNESS.md](FRESHNESS.md#where-120-hz--2000--444-loses-frames-92-october-8).
   - **Latency** (PLAN 3): ALVR's estimate is 42-61 ms in the test scene. Read the game-stage
     bimodality in [LATENCY.md](LATENCY.md) before comparing runs.

## October 7, night: `.65`, transport measured and Wi-Fi UDP video

- **Question:** would replacing adb or TCP raise usable bitrate? See [TRANSPORT.md](TRANSPORT.md).
- **USB:** adb forwarding is not the limit. NCM USB networking reaches the same 2.3-2.6 Gbps burst
  ceiling, so USB stays on adb.
- **Wi-Fi:** `.65` adds PyroWave → Transport → UDP. It sends the wired path's slices as datagrams
  of at most 1472 bytes, because this network dropped every IP fragment. The client receives them
  with `recvmmsg` and assembles them with the wired code. UDP is opt-in, and USB ignores the
  setting.
- **Live:**
  - UDP never did worse than TCP:
    - 1000 Mbps: 189.7 vs 187.6 fresh FPS.
    - 1250 Mbps, ABBA: 177.3 and 180.7 vs 171.0 and 169.2.
    - 1500 Mbps: ALVR's latency estimate was 42.5 ms vs 112.4 ms.
  - At 1250 Mbps and above, fresh FPS is limited by tracking that arrives late over the busy link.
    The server then repeats a pose: 11% of frames at 1250 Mbps, 43% at 1500 Mbps. That limits both
    transports.
- **New diagnostics:** `[Q3PW_TRANSPORT]`, `[Q3PW_UDP_SEND]` and `[Q3PW_TRACKING_RX]`.
- **Checked:**
  - Windows tests (`fast_build.py test`), run on `c909f7f`, before the diagnostics commits.
  - The live cells above.
  - USB on the final build `7e46ef5`: 193.2 fresh FPS at 1000 Mbps; wired assembly completed
    10338 frames and dropped none; colours correct in both eyes.
  - The headset restored to the `.61` hold client, with the properties read back.
- **Not checked:** other networks, sustained play, perceptual quality and optical latency.

## October 7, late: `.64` on main (PR #18 merged with alpha.9)

- **What happened:** two sessions fixed the `.62` review issues in parallel. #19 (`.63`) was
  released as alpha.9. #18 was then rebased on it as `.64`, keeping the stronger parts of each.
- **From #18:**
  - Wired slices carry a frame sequence number (header bytes 28..32).
  - The client assembles by that number and rejects overlapping or mismatched slices.
  - Writers have a 1 s write timeout.
  - The staging path skips packed frames when it has no YCbCr program.
  - The dashboard's Auto floor text is corrected.
  - These replace `.63`'s skip of repeated timestamps.
- **From `.63`:**
  - USB-only wired device choice with network fallback.
  - The Auto floor fix.
  - The Wi-Fi docs.
- **Dropped:** #18's rename of the "(measured)" profiles to "candidate (short screens)". Saved
  presets, docs and the harness use the existing names; the descriptions already say "short
  screens".
- **Compatibility:** older servers send sequence 0 and the client falls back to timestamps. Older
  clients ignore the bytes.
- **Checked:**
  - Local build of `9145530` over Wi-Fi 6E: 207 Hz, 2080x2208, Haar, 1000 Mbit/s.
  - 193.9 (memory clock changed mid-block) and 190.6 fresh FPS; network 6.2 ms p50.
  - Correct colours in both eyes; restore errors [].
  - That matches alpha.9 (190.0 and 196.5).
  - Rust tests: client_core 73 (3 new wired-video tests), server_core 13, packets 7, adb 17,
    session 39. Python: 183.
- **Not checked:** USB parallel wired video, the path the numbering changes. USB adb was offline.

## Next steps after `.64`

Collected from the `.64`, `.63` and October 7 afternoon notes below:

1. **USB on `.64`.** Once USB adb is back, recheck parallel wired video over USB, the path the
   slice numbering changes. Then run the unplug/replug test with two wired connections. Simulate an
   unplug by restarting the PC's adb server, not with `adb reconnect`, which once left adb offline
   until a physical replug.
2. **Auto on Wi-Fi.** Tune Auto towards the link's real capacity. On the tested link it settled
   at about 550 Mbit/s, about half of what the link carried cleanly.
3. **Tracking over a busy Wi-Fi link** (replaces "parallel connections over Wi-Fi"; `.65`'s UDP
   transport covers Wi-Fi video). Above about 1250 Mbps, late tracking makes the server repeat
   poses. A fix would render from a server-predicted pose for each frame's display time and send
   that pose with the frame. Then decide whether UDP becomes the Wi-Fi default.
4. **P2A, selection.** Find lower-latency selection than the 6 ms frame hold, for example a 2.8 ms
   selection wait with release_fd.
5. **P3, offline quality.** Compare CDF 5/3 and Haar at 1000, 1300 and 1500 Mbit/s.
6. **P4, optical latency.** Measure with a camera at 240 fps or more and at least 50 pairs
   ([OPTICAL-LATENCY.md](OPTICAL-LATENCY.md)).
7. **Sustained gameplay** at the "207 Hz (measured)" profile, with thermals at the 690 MHz GPU clock.
8. **Release from `.64`** after in-headset screenshots of that exact build look correct.

## October 7 evening: `.63`, Wi-Fi, alpha.9

Branch `claude/wifi-adb-fixes`, released as alpha.9. USB adb was offline all evening. Every hardware
run used adb over Wi-Fi (the private harness takes `Q3PW_ADB_SERIAL`) and streamed over Wi-Fi.

**Fixes in `.63`:**

- **Wired mode device choice.** Wired mode now uses only an online adb device with a USB serial.
  Before, it took the first non-loopback device: possibly the headset's own Wi-Fi adb address, or an
  offline USB entry. The handshake loop now falls through to manual IPs and discovery when wired
  isn't ready. Before, the wired entry blocked network connections entirely.
- **Auto bitrate.** The quality floor raises Auto's estimate but no longer overrides the
  network-latency and maximum limits.
- **Parallel wired video.** A frame whose timestamp repeats the previous one is skipped, so two
  frames can no longer mix slices.
- **Packed YCbCr fallback.**
  - Packed frames go to the staging path when the eye copy's packed programs fail to build.
  - The staging renderer no longer panics when its packed program fails.

**Wi-Fi results** ([WIRELESS.md](WIRELESS.md)), Wi-Fi 6E at 6 GHz, PC on 2.5 GbE, 207 Hz, 2080x2208,
Haar:

- **1000 Mbit/s:** 189-195 fresh FPS, about the same as USB. ALVR's network stage is about 6.1 ms
  p50, against about 2.7 ms over USB.
- **1250 Mbit/s:** works, with worse network tails (p99 21-49 ms).
- **1500 Mbit/s:** a TCP queue grows to about 380 ms.
- **Auto:** with an 8 ms latency limit it settles at about 550 Mbit/s.

**Not hardware-tested on `.63`:**

- the USB wired path; USB adb was offline, so only unit tests cover the device choice
- the duplicate-timestamp skip
- the packed-fallback paths, since no driver failure was available to trigger them

Next:

- Recheck USB streaming and the unplug/replug test once the cable is reconnected.
- Tune Auto towards the link's real capacity on Wi-Fi.
- Try parallel connections over Wi-Fi.
- Continue P2A (selection), P3 (quality) and P4 (optical latency) from the afternoon list.

## October 7 afternoon: 207 Hz trace and scorecard

Branch `claude/frame-trace` (on top of `claude/wired-parallel-video`, PR #15). Owner target:
2080x2208 per eye at 207 Hz from a 3072x3216 render, 1000-1500 Mbit/s, about 200-207 fresh FPS,
under 30 ms optical latency, no visible foveation. Details: [FRAME-TRACE.md](FRAME-TRACE.md).

| Item | Result |
|---|---|
| best shipped config | Haar, mode 5, 1000 Mbit/s, two wired connections, maximum GPU clock (690 MHz), raw sRGB eye copy |
| fresh FPS (valid blocks, memory clock 2736 MHz) | 194-197; published 203; display periods 195-200 |
| superseded + empty per second | about 9 + 4 (default); 10 + 11 with release_fd |
| Haar GPU decode | 2.67 ms p50, 3.50 ms p90 |
| eye pass | 1.05-1.10 ms (was 1.28 ms) |
| best opt-in | release_fd + frame hold 6 ms: 199.5 fresh, ALVR latency estimate +5.4 ms |
| quality choice | CDF 5/3 looks much smoother but is decode-bound near 180 fresh FPS at 1000 Mbit/s; Haar is the 207 Hz choice |
| optical latency | not yet measured (P4); frame age at display 30.4 ms p50, ALVR estimate about 30-33 ms |
| limits on 207 Hz | publication jitter against the selection point, 0.8 ms eye-pass fill, uncontrolled memory clock |

Pending:

- **Unplug/replug safety for two wired connections (PR #15).**
  - The simulated test (`adb reconnect` mid-stream) left the headset "offline" to adb until a
    physical replug.
  - The client's behaviour after a real replug still needs a check.
- Lower-latency selection than the 6 ms hold, for example a 2.8 ms selection wait with release_fd.
- P4 optical latency with a phone at 240 fps or more.
- P3 offline quality: CDF 5/3 vs Haar at 1000/1300/1500.

## October 7: findings and planned next steps

Branches: `claude/decoder-v2` (PR #14) holds Decoder V2 (CDF 5/3 with packed YCbCr output, modes
5 and 6). `claude/wired-parallel-video` is stacked on it and adds opt-in parallel wired video
connections. Local fast builds only; no release. Owner settings: 207 Hz, 2080x2208 per eye from a
3072x3216 render, maximum GPU clock on (690 MHz), 700 Mbit/s.

Findings, all live ABBA at the owner's settings with a 60 deg/s pan and 12 s windows:

- **CDF 5/3 costs about 2 fresh FPS at 690 MHz** (mean 192.0 vs Haar 193.5). It is much smoother
  than Haar in the headset: Haar shows blocky, soft spheres. Recommendation: Wavelet = CDF 5/3
  with the maximum GPU clock on. Haar stays the shipped default for now
  ([DECODER-V2.md](DECODER-V2.md)).
- **Bitrate with 5/3:** 700 Mbit/s gives 185 fresh FPS, 1000 gives 179 and 1500 gives 164.
  Quality rises about 1.8 dB PSNR-HVS-M from 700 to 1000. At 700 the stream carries about 0.35 bit
  per sample, so the owner's "bitrate starved" impression is plausible. The cost of more bitrate
  is decode time, because 5/3 dequant grows with bitrate ([BITRATE.md](BITRATE.md)).
- **Parallel wired connections** (`video.pyrowave.wired_video_connections`, default 2) cut ALVR's
  network-stage estimate by 0.7 ms at 1000 Mbit/s and 1.8 ms at 1500, where one adb-forwarded
  connection queues frames. Fresh FPS is unchanged: the headset GPU is 97-98 % busy in every cell,
  so decode sets the frame rate.
- **Latency budget** (ALVR's own estimate, not motion-to-photon) at 1000 Mbit/s is about 33 ms in
  total:

  | Stage | Time |
  |---|---|
  | vsync queue | 10.7 ms |
  | decoder stage | 7.3 ms |
  | client compositor | 5.0 ms |
  | network | 2.6-3.8 ms |
  | encoder | 2.2 ms |
  | game | 1-2.6 ms |

- **Standalone V2 mode 5 profile at the 1000 Mbit/s cap** (decoder_ab with
  `PYROWAVE_V2_LEVEL_TIMES=1`; the bench reported a 492 MHz clock because the GPU level was unset):

  | Stage | Time |
  |---|---|
  | total p50 | 2.78-2.88 ms |
  | iDWT, all levels | 2.15 ms |
  | level 0 | 0.59 ms |
  | level 1 | 1.22 ms |
  | level 2 | 0.2 ms |
  | levels 3-4 | 0.1 ms |
  | dequant | 1.25 ms, overlapping the iDWT |

  Level 1 taking twice level 0 points to it waiting on the finest bands' dequant. That is a
  hypothesis and has not been checked.
- **Noise:** the headset memory clock moves between 2092, 2736 and 3196 MHz from session to session
  (VrApi `Mem=`). It is not pinned by the GPU level and causes cell-to-cell spreads of up to 12 FPS.

Planned next steps, in order:

1. **Shorten 5/3 decode, which caps the frame rate.**
   - Attribute level 1's 1.22 ms: dequant overlap or iDWT.
   - Reorder or split dequant so the bands each iDWT level needs finish first.
   - Bring Haar's dequant speedups (bit-plane decode) to 5/3, whose dequant grows with bitrate.
   - Target: 5/3 at 1000 Mbit/s at 2.5 ms or less, which should give about 195+ fresh FPS.
   - Run the bench at GPU level 7 so standalone numbers match the owner's clock.
2. **Haar with two connections at 1500 Mbit/s.** Haar decode barely grows with bitrate, so faster
   arrival may turn into frames there.
3. **Latency.**
   - The vsync queue (about 2.2 frames at 207 Hz) and the decoder stage (7.3 ms) dominate.
   - Check the client's submit timing against the predicted display time.
   - Measure real motion-to-photon with the optical latency stamp ([OPTICAL-LATENCY.md](OPTICAL-LATENCY.md)).
4. **Memory-clock noise.** Look for a way to pin or record it per cell; until then use more
   repetitions.
5. **`wired_video_connections` now defaults to 2** (owner's call, e325386, checked live with a
   session that lacks the key). Still to do: a sustained-play session, a cable unplug/replug, and a
   3-4 connection cell.
6. **In-headset quality suite with motion** (task 6), CDF 9/7, then the in-headset screenshots a
   release needs before publishing.

## October 6 (later): decoder mode 3, 160-180 fresh FPS at 207 Hz native

PR #13 (`claude/haar32`) makes the Haar 4:2:0 decoder default to multilevel Haar with quad-packed
coefficients and a packed luma plane (`debug.q3pw.haar32`, default 3; see
[HAAR32.md](HAAR32.md)). Live at 207 Hz, 2080x2208 per eye, 1000 Mbit/s: 160-180 fresh frames/s
against about 120 before, GPU decode p50 2.8-3.0 ms against 5.55 ms. 207 Hz is the highest rate
with the full native panel (240 Hz drops the panel to 1552x1664 per eye). Mode 3 needs 4:2:0;
4:4:4 falls back to the old decoder.

Next, in order (details in HAAR32.md "Next steps"): faster bit-plane decode in dequant (work in
progress, verified on CPU only), interleaved chroma output, the conversion pass, then queueing.
The client is still GPU-throughput bound (GPU ~96 %).

## October 6: 240 Hz streams, higher resolution and refresh measured

`.56` (`79e38af`, signed CI 37396414259, installed) reports a system-forced 240 Hz display to the
server, so SteamVR runs at 240 Hz; `tools/quest3/refresh_scaling.py` applies and restores the
override reliably. 240 Hz exists only as a 3104x1664 panel mode (1552x1664 per eye). Short screens:
229.7 fresh FPS at 1280x1376 and 222.7 at 1440x1536 per eye; 207 Hz reaches 196 at 1440x1536 but
only 117 at native size; above native size at 120 Hz the decoder sets the rate (89 at 2560x2720,
65 at 3072x3216). GPU level 7 helps 240 Hz slightly; LOW priority above 120 Hz, server phase lock
and PR #8's fused kernel (correct, no speedup) are not adopted. Details and limits:
[HIGH-REFRESH.md](HIGH-REFRESH.md), [REFRESH-RATES.md](REFRESH-RATES.md).

## Current engineering state

This section, "Read these first" and "Highest-value next experiment" describe the October 5 state
at 120 Hz. They are kept as a record. For the current state see
[Current goal and state](#current-goal-and-state-october-7) and the
[scorecard](WHOLE-STACK-SCORECARD.md).

PR #3 integrates diagnostics and safety work while keeping the experiments off.
See the [integration review and excluded Haar candidate](PR-3-REVIEW.md).
The owner's Codex hardware pause remains in effect; merging source does not
resume unattended tests. Installed-build statements below are historical records,
not fresh device readbacks. The [scorecard's October 5 summary](WHOLE-STACK-SCORECARD.md#earlier-scorecard-october-5-120-hz)
records the later `.50`/`.51` screens; the `.51` installation report is in its git history.

**Chip-level levers (October 5, draft PR #7, not run on hardware):** [ADRENO-740.md](ADRENO-740.md)
and [XR2-GEN2-SOC.md](XR2-GEN2-SOC.md) rank GPU, CPU, memory, DSP, USB and power levers. Built
behind default-off flags: `debug.q3pw.lpac`, `debug.q3pw.eye_invalidate` and
`debug.q3pw.thread_hints`. The always-on `[Q3PW_GPU_CAPS]` and `[Q3PW_SOC_CAPS]` logcat lines
say which of them this firmware exposes, so read them first in the next authorized session.

The `.48` prerecord worker is now active and measured, but **not promoted**.
All matching builds passed; actual native activation, preparation and direct-only
eye completions were verified. Same-session ABBA eye completion proxies stayed
116–117/s and p1 near 60; preparation worsened native completion tails to about
12.3 ms p99 versus 8.5–8.6 ms control. Keep sync default and prerecord off.
Estimated latency shifted about one runtime interval, not an optical gain.
See [measurements, hashes and limitations](PRODUCER-PRERECORD.md).

Installed reviewed `.48` is left with the mode off; temporary properties and
both sessions were restored, physical proximity restored, Virtual Desktop-only
driver registration and no VR/client/capture workers verified. Older pairs remain.
Native libraries EXACT `.47` reuse its small/native exact-pixel proofs including
partial-warm rejection. `.47` streaming windows remain excluded for inactive
allocation. Source fixture was native-sized; no supersampling quality claim.

Latest [LOW+release handoff](RELEASE-LOW.md) confirms exact native-size fenced
reuse and active GPU imports. CPU waiting drops ~1 ms and copy deferrals vanish,
but delivery/p1 do not improve. Keep release off; investigate producer resource
lifetime and presentation scheduling before another mechanism.

Latest [LOW+async comparison](ASYNC-LOW.md) verifies actual GPU-fence polling:
CPU eye-render time fell ~1.63→0.59 ms, but eye completions stayed ~117/s and
p1 near 60. Keep synchronous default; no sustained or optical acceptance.

| Item | Evidence / limitation |
| --- | --- |
| Public release | [alpha.7](https://github.com/JMS1717/Quest3-Pyrowave/releases/tag/v0.1.0-alpha.7), matching `.15` APK/server |
| Development pair | Reviewed `.42` (`ef1e8cc`), all matching CI jobs and exact default/three candidate GPU readbacks passed. Dedicated Haar kernels remain off by default after three short comparisons; see [findings](HAAR-PAIRS.md). `.41` static Surface orientation/lifecycle passed; normal video remains on GLES. Older matching pairs retained. Recheck actual installation before hardware work |
| User feedback | Positive manual playtest after overlay/OpenXR repairs; not sustained FPS, optical latency or broad game acceptance |
| Best short native screens | `.33` at 120 Hz / 1000 Mbps / 4:2:0: about 116–118 displayed target FPS (2.4–4.8 lost/s across sessions, `.34` unfiltered arm included) with the default wait and LOW decode priority. Without the priority it was 110–114, and without the wait 107–110 ([fresh-frame loss](FRESHNESS.md), [decode priority](DECODE-PRIORITY.md)). Stationary chart, not sustained gameplay |
| Baseline recommendation | Haar/Compute, full-frame native encode, USB/TCP, 120 Hz request, 1000 Mbps, 4:2:0; experimental fence paths off |
| 4:4:4 | Optional quality mode. Prior matched screens regressed performance; spare bandwidth does not make it free |
| 2000 Mbps | Short idle/Home comparison increased estimated latency about 11 ms versus 1000; not a controlled gameplay/optical measurement |
| High refresh | 144/207 requests accepted on tested OS. Short 144 Hz screens: about 134 displayed FPS at 1000 Mbps / 4:2:0, about 74 at 2000 Mbps / 4:4:4 (decode-bound). No sustained delivery claim. 240 rejected in tested configuration |

See [manual playtest](PLAYTEST-2026-10-02.md), [decode findings](DECODE-PIPELINE.md),
[chroma](CHROMA.md), [bitrate](BITRATE.md) and sanitized JSON under `results/`.
The current local session can differ from this historical baseline. Refresh live
state before testing; the private handoff includes a fresh disk snapshot.

## Read these first

1. [Fresh-frame loss](FRESHNESS.md): measured cause, `.31` default wait, interleaved A/B method.
   [Decode priority](DECODE-PRIORITY.md): `.33` eye copy preempts decode at ≤120 Hz / 4:2:0.
   [Compositor filtering](COMPOSITOR-FILTER.md): `.34` opt-in supersample/sharpen cost.
2. [Ready-fence experiment](READY-FENCE-EXPERIMENT.md): correct on GPU, rejected live; opt-in only.
3. [Nightfall synchronization review](NIGHTFALL-SYNC-REVIEW.md): ownership/lifetime audit.
4. [Independent render/encode resolution](RENDER-ENCODE-RESOLUTION.md): already implemented.
5. [Benchmarking](BENCHMARKING.md), [build](BUILD.md), [unattended safeguards](OVERNIGHT.md).
6. [OpenXR routing](OPENXR.md), [overlay](OVERLAY.md), [light foveation](LIGHT-FOVEATION.md).

## Highest-value next experiment

**207 Hz branch (October 5, no hardware run):** [PATH-TO-207.md](PATH-TO-207.md) adds
Balanced and Strong peripheral profiles (about 24% and 35% fewer encoded pixels,
candidates), an optical latency stamp and a no-decode cadence probe. Fused final
colour is #4's Quest-verified implementation ([FUSE-COLOR.md](FUSE-COLOR.md)): byte-exact,
no live 120 Hz gain, off. #8 adds an experimental fused dequant + level-0 Haar kernel behind
`debug.q3pw.dequant_haar` with a software exact-pixel gate; the client refuses it while fused
colour is active. The hardware plan starts with the Quest `dequant_haar_gate` and the 207 Hz
lobby cadence.

Use the [next overnight plan](NEXT-OVERNIGHT.md) and the
[October 5 scorecard](WHOLE-STACK-SCORECARD.md#earlier-scorecard-october-5-120-hz). The server already submits
about 120 frames/s. About 3 unique targets/s are still missed after the
half-frame wait, and that wait is already at its cap. `.49` passed review with
native libraries identical to `.48` and is not installed.

**October 5 measurement:** `.50` (`d0a77ef`) counted those expiries. In the
steady 25-second window every empty expiry was still decoding (56/56) and none
were idle. Unique targets stayed 117.7/s with 3.9 lost/s. GPU decode was about
5.9 ms and conversion about 0.8 ms, inside an 8.0 ms fence. Do not repeat
prerecord, async copy, release fences, or another wait sweep, and do not build
a presenter to recover these misses. Two concurrent GPU decodes remain unsafe
with current shared scratch/query/upload lifetimes. The open lever is shortening
that 5.9 ms GPU decode. An explicit 6 ms wait was measured on `.51` and is not
the default: unique targets did not move, and compositor stale counts roughly
doubled.

**Haar [3,2] live, October 5:** Reviewed `.52` (`f3a7184`) was measured, then
the branch removed that candidate. See [the format defect](PR-3-REVIEW.md).
Binding 2 is declared `r16f` while the final plane is `R8`. A 12 s off/on/off
at 120 Hz, 1000 Mbps, 4:2:0, 4160×2208 still ran: GPU decode went from 5.91 ms
to 6.37 ms p50, unique targets from about 118/s to 112/s, and lost targets from
about 2.3/s to 7.6/s. The flag was restored off. The standalone −50% result was
a different device, a locked 788 MHz clock, and 4:4:4 with no compositor. On
Quest the GPU sat at 640 MHz and about 87% busy, with roughly 700 preemptions
per second. Drop this port. A corrected shader needs an exact-pixel proof
before another live comparison. Adreno reports a 64-lane compute subgroup and
32 KB of shared memory; that does not explain the 5.9 ms, and retuning this
[3,2] port is not justified.

**Reported fused final color, October 5:** `.53` (`656a81b`) skips the final luma Haar
store when `debug.q3pw.fuse_color=1` and writes RGBA from that wavelet plus the
4:2:0 chroma planes in the existing fragment pass. A 12 s off/on/off at 120 Hz,
1000 Mbps, 4:2:0, 4160×2208: combined GPU decode+convert 6.62 ms to 5.40 ms
p50 (−18%), fence 7.94 ms to 6.89 ms (−13%), lost targets about 3.8/s to 1.7/s.
Unique targets moved only about 117/s to 118/s. These are preliminary reported
short-screen results, not sustained or exact-pixel acceptance. That implementation
is preserved on `experiment/fuse-color-review` and excluded from this integration;
`debug.q3pw.fuse_color` is not implemented by the integrated `.51` decoder. Require
exact-pixel and setting-lifetime checks before proposing it for integration.
Native 120 sustained/optical acceptance remains unmet. The historical evidence
below records earlier hypotheses; completed experiments are not pending work.


**Producer audit, October 5:** [bounded overlap](PRODUCER-OVERLAP.md) found an
existing Granite context-readiness method, but it has locking/recycling side
effects and is absent from the C API. Three AHBs can all be occupied by a lease,
pending output and active decode. Measure packet-arrival/recording/publication
overlap and free-slot availability before implementing a second submission.
A conditional pre-recorded successor with only one GPU submission is a smaller
proposal; no wait has been removed and no new native artifact was built.

**Latest payload screen, October5:** same-session native120/4:2:0/LOW comparison
of1000/800/600/800/1000Mbps used verified live directives and exact frame-byte
caps. Controls agree near118.1 eye completions/s;800 varied118.4→117.5,600 reached
118.7 once. GPU/completion times did not decrease consistently; p1 remains near60.
Keep1000 default and avoid an unchanged sweep. [Metrics and limitations](BITRATE.md#current-native120-payload-isolation-october5).
Next inspect presentation/completion scheduling. Earlier async-copy screens
predated the LOW decode-priority change; audit ownership and the actual prior
configuration before deciding whether that combination is a new useful test.

**Latest CPU scheduling screen, October 5:** `.44` replaced repeated50µs
selection sleeps with a bounded condition-variable notification, off by default.
All matching CI jobs passed, including40 Linux production decoder tests with
nine new race/FD cases. Its native libraries are byte-identical to GPU-verified
`.42`. The candidate executed223/194 real waits with zero fallback, but completed
115.82/116.03 eyes/s versus controls118.28/115.54. No consistent delivery gain;
keep it disabled and avoid an unchanged repeat. Private compositor images retain
correct orientation and eye mapping; sustained/optical acceptance remains unmet.
[Source, matching artifacts, replay tooling and sanitized findings](https://github.com/JMS1717/Quest3-Pyrowave/blob/experiment/publication-event/docs/PUBLICATION-EVENT.md).
Main retains `.42`; `.44` remains a documented experiment. Next isolate payload
versus fixed reconstruction/completion cost with the current native120 path,
or investigate removing the GLES bridge with exact image/pose ownership.

**Latest rejection, October 5:** the reviewed `.43` vector-dequant branch passed
all matching builds and six exact GPU checks (baseline/vector/combined at two
sizes). Stage-enabled medians suggested small headroom, but the diagnostic-off
repeat found no consistent GPU, completion or delivery gain. Keep it disabled;
do not repeat unchanged screens. [Implementation and measured findings](https://github.com/JMS1717/Quest3-Pyrowave/blob/experiment/dequant-vector/docs/DEQUANT-VECTOR.md).
Main retains `.42`; `.43` stays a documented experiment with matching artifacts.
The subsequent publication-notification screen above found no consistent gain;
notification itself does not establish GPU or optical completion.

**Latest kernel screen, October 5:** `.42` row-wise Haar lowered inverse-transform
stage averages to 2.8–3.0 ms versus roughly 3.1–3.6 ms, but delivery still overlaps
115–118 completion events/s with p1 near 60. Candidates ended at599MHz and controls
at640MHz. Diagnostic-off repeats suggest a small benefit, insufficient for default
promotion or sustained120 acceptance. Dequantization remains about2.6–3.0ms.
Read [source, matching build, exact GPU checks and three comparisons](HAAR-PAIRS.md).
Next examine dequant shader work or remove the GLES bridge with exact image/pose
ownership. Avoid repeating the same screens without a new hypothesis.

**Latest update, October 5:** `.40`'s tiny static Surface image
passed one-shot Vulkan enqueue, layer submission, both fences and orderly
STOPPING retirement on Quest 3. A private compositor screenshot exposed a
vertical flip. `.41` corrected rows only for that diagnostic in the existing
GLES-bound session. Matching builds, exact default GPU readbacks, screenshot
orientation and orderly shutdown passed; video/pose identity remains unverified.
Read [the result and remaining gates](SURFACE-CHART.md#quest-3-result-lifecycle-passed-orientation-rejected).
This screen found no speedup and does not establish live decoded-video identity,
color fidelity or pose/content pairing. The normal GLES path is retained.

Awake `.38` stage diagnostics showed dequantization (~2.6–2.8 ms) and inverse
transform (~3.2–3.6 ms) both contribute. Diagnostics remain off. Restarts yield
roughly 115–118 submission/completion events per second with p1 near 60; smooth
sustained native 120 remains unmet. Read
[the stage comparison](DECODE-STAGE-PROBE.md#awake-vr-comparison).
A Surface handle cannot enter the ordinary OpenXR eye acquire/release loop.
Establish exact decoded-image selection and matching pose before replacing that
loop. The following entries document earlier hypotheses.

**Update 2026-10-04 (evening):** removing the convert pass is not possible
this way: Quest 3 gralloc has no R8 AHardwareBuffer, so GLES cannot sample the
decoded planes ([details](DECODE-PIPELINE.md)). `.34` adds opt-in compositor
supersampling/sharpening. `supersample_hq+sharpen_hq` costs about 0.26 ms of
compositor GPU and no measurable FPS at 120 Hz ([details](COMPOSITOR-FILTER.md)).
It needs a headset-on visual comparison before it can become a default.
Larger lead: present through `XR_KHR_android_surface_swapchain` with Vulkan WSI
from the convert pass. That would remove the GLES eye copy (p50 about 1.55 ms
CPU), but pose/content pairing is the risk.

**Update 2026-10-04 (later):** with equal GPU priority, the GLES eye copy
queued behind the Vulkan decode (eye-copy CPU p90 about 7.5 ms). A LOW decode
queue fixes that at 120 Hz (+3–5 displayed FPS, half the lost frames) but costs
about 10 FPS at 144 Hz, where decode is throughput-bound. `.33` applies it only
at ≤120 Hz / 4:2:0. At 144 Hz / 1000 Mbps / 4:2:0 the GPU is close to full:
decode about 5.4 ms, convert 0.75 ms and copy about 0.65 ms in a 6.9 ms frame.
Next: remove the YCbCr→RGBA convert pass by sampling the decoded planes in the
eye copy. [Details](DECODE-PRIORITY.md).

**Update 2026-10-04:** the corrected ready-fence GPU probe passed on Quest 3.
Saved captures show lost frames come from publication landing 1–2 ms before the
post-`xrWaitFrame` selection, not from transfer or decode spikes. Interleaved
live screens on `.30` showed a bounded wait while a frame is decoding raises
displayed target FPS at 120 Hz / 1000 Mbps / 4:2:0 from about 107–108 to
113–116. Ready-FD early publication lowered it. `.31` enables the wait by default
(`debug.q3pw.frame_wait_us=0` disables). The saved 144 Hz / 2000 Mbps / 4:4:4
profile is decode-bound at about 74 displayed FPS. See
[fresh-frame loss](FRESHNESS.md).

Next: the remaining loss is late packet arrival, not decode. Check server send
pacing against the client's selection phase. Measure 144 Hz at 1000 Mbps /
4:2:0, where decode (about 7 ms) is near the 6.9 ms period. Then validate in
gameplay. The original `.29` notes follow.

`.29` adds default-OFF `debug.q3pw.ready_fd=1`: publish the AHardwareBuffer and
Vulkan SYNC_FD early so the renderer can enqueue a checked EGL GPU wait. It
retains one in-flight decode, producer completion checks before codec/resource
reuse, and synchronous completion of both eye copies. It may remove a CPU
handoff delay; it does not yet overlap multiple producer decodes.

The first small GPU probe was **inconclusive**: its post-decode
`pyroclient_is_ready` assertion confused packet readiness with GPU completion.
The first fenced read matched the reference, but that does not prove the full
lifecycle. Commit `e32596f` corrected the probe to use fence completion, GPU
queries and exact readback. Its diagnostic build succeeded, with three native
libraries matched byte-for-byte to the reviewed `.29` APK. **The corrected probe
has not run on-device; the ON/OFF live comparison remains pending.** Preserve
failed evidence instead of overwriting it.

Suggested sequence, adaptable by the next developer:

1. Audit source and corrected probe; establish installed binary hashes and a
   recoverable baseline before touching hardware.
2. Once hardware use is authorized and available, run corrected GPU correctness
   checks under a new output label. Stop on corruption, timeout or lifetime failure.
3. If correct, compare OFF/ON/OFF with identical geometry, chroma, source,
   thermal conditions and overlay state. Count native completions, actual eye
   copies, superseded frames, p1/gaps and estimated latency separately.
4. Keep optional unless a repeatable benefit appears. Do not simultaneously
   increase bitrate, enable 4:4:4 or change foveation.

Future multi-flight work must cover slot-owned commands/fences/queries, shared
YUV/codec/scratch resources, staging, descriptor lifetime, failures and teardown.
**Granite defaults to two frame contexts; the AHardwareBuffer ring has three
slots.** A third output slot does not extend staging lifetime. Do not delete a
completion wait without bounded ownership and cross-submission dependencies.
Nightfall is inspiration, not proof its model can be transplanted unchanged.

## Source layout and reproducibility

This publishable repo contains cumulative patches and canonical helpers. Local
ALVR/PyroWave trees are reconstructed inputs, not additional publishable repos.
[sources.lock.json](../sources.lock.json) pins upstream inputs.

`sh tools/ci/fetch_sources.sh <new-destination>` reconstructs ALVR, PyroWave and
Granite, applying research patches followed by Quest patches. Use a new
destination; never overwrite existing reconstructed trees.

| Change | Canonical location |
| --- | --- |
| Native decode / AHB bridge | `tools/pyroclient/pyroclient.cpp`, `.h`, fence helpers and GPU probes |
| ALVR client, server, settings | `patches/quest3-alvr.patch` |
| PyroWave integration changes | `patches/quest3-pyrowave.patch` |
| Ready-FD helpers | `tools/fences/native_ready.rs`, `ready_wait.rs`, `ready_frames.rs` |
| Light peripheral mapping | `tools/foveation/light.glsl` |
| Benchmark/control tools | `tools/quest3/`, `tests/` |

The fetch script copies the four canonical Rust/GLSL files into ALVR **after**
patching. Edit repo originals and mirror them locally as needed; exclude duplicate
copies when regenerating the cumulative patch.

Local reconstructed trees contain a staged research baseline and unstaged Quest
changes. Preserve both. Diff against the correct research baseline, include new
files deliberately, and use Git's binary patch output to avoid PowerShell
encoding changes. Validate reverse/forward application and fresh reconstruction
before publishing. A change absent from canonical patches/helpers disappears in CI.

Useful reconstructed paths: `alvr/client_core/src/video_decoder/`,
`alvr/graphics/src/{stream,direct_eye}.rs`, `alvr/client_openxr/src/`,
`alvr/server_openvr/cpp/platform/win32/{FrameRender,VideoEncoderPyroWave}.cpp`,
`alvr/server_core/`, `alvr/session/src/`, and PyroWave decoder/Granite resources.

## Settings and presentation traps

- `emulated_headset_view_resolution` sets SteamVR recommended per-eye source
  size (`target_eye_resolution_*`). `transcoding_view_resolution` sets stream
  size (`eye_resolution_*`). Both align up to 32: 3072 × 3216 becomes 3072 × 3232.
  Existing PC composition downsamples; separation needs no codec redesign.
- Global/per-app/game scaling and cached recommendations change actual game
  submission size. Verify textures; settings alone are insufficient.
- Direct-eye compatibility concerns decoded and Quest eye sizes, not equality
  between PC source and encode size.
- Optional `.2` sharpening uses neutral color controls; it cannot recover
  discarded detail and can produce halos.
- Forced `debug.q3pw.overlay_visible=1` overrides controller toggling. Clear for
  manual use. Click both thumbsticks and release both before rearming.
- SteamVR OpenXR fixed a VDXR form-factor failure with ALVR active. Preserve
  Virtual Desktop's service/driver and exact rollback.
- Light foveation stays optional: its screen reduced pixels 11.594% and GPU
  decode time but did not establish sustained/perceptual acceptance.

## Efficient validation and publication

Short screens are 10-12 seconds after a 3-5 second settle, per AGENTS.md and
[BENCHMARKING.md](BENCHMARKING.md). Promising results still need repeated sustained
thermal/gameplay validation. Improve test design rather than rerunning everything.

When nobody is playing VR, iterate with the [local fast build](LOCAL-BUILD.md)
(`python tools/local/fast_build.py build`): about 1-3 minutes per edit for a stable-signed
APK plus the Windows streamer, versus about 20 minutes per CI run. It refuses to start while
SteamVR runs. Releases are local builds of a clean, committed and pushed tree, checked in the
headset first; CI cross-checks every PR push.

Use [CI](../.github/workflows/ci.yml) for heavy builds while the PC may be used:

```text
python -m pytest -q tests
gh workflow run ci.yml --ref main -f tests_only=true
gh workflow run ci.yml --ref main
gh workflow run native-probes.yml --ref main
```

Choose checks appropriate to the change. At `.64` the suite had 183 Python tests,
and the Rust unit tests of the touched crates passed (client_core 73, server_core 13,
packets 7, adb 17, session 39). CI adds portable C++ ownership checks and software
GLES mapping/readback. `tests_only` produces no installable pair; native-probes
produces diagnostics, not a release. Native/protocol/shader edits need matching
reviewed builds; check packaged library/shader hashes, version, certificate and
provenance before deployment.

Start the stereo fixture after the client settles. Use normalized charts with
explicit source sizes; verify scene coverage, FOV, reference hashes, actual
submitted size and current process/session provenance. Under early publication,
generic ALVR decode/queue timings can reorder; use native timing and full-loop
estimates. Optical motion-to-photon remains unmeasured.

Overlay, eye timers, release-FD, frame wait/poll, scheduler, light-foveation and
geometry screens are already documented. Rerun to answer a new question or
resolve uncontrolled evidence, not to retrace history.

Commit/push only to `JMS1717/Quest3-Pyrowave` as JMS1717 with the configured
noreply email. Retain upstream credits/licenses and PayPal support links. Keep
raw captures, sessions, serials, keys and rollback material private. Passing CI
alone does not justify a release or a performance claim.


## October 5 `.55` integration completed

[PR #9](https://github.com/JMS1717/Quest3-Pyrowave/pull/9) merged after the signed
`2b289f8` install and 26 valid short comparison windows. The corrected 207 Hz
no-decode probe reached 206.9 FPS/15s; no 207 streaming or optical proof. Optional
profiles decode less but Strong completion 7.12 ms still misses 4.83 ms. Adaptive
filter tail pacing was weaker, so amended `9da8560` keeps Bilinear fresh/legacy
defaults and explicit Adaptive choices. All five signed CI jobs and matching-pair
review passed; all three native decoder libraries EXACT tested2b. [Report](PR-9-REVIEW.md).

Temporary hardware settings/proximity were restored and VD registration retained.
Tested2b pair remains installed, amended pair available but not deployed. Old
pairs and private evidence are preserved. Sustained native120/gameplay, menu
Apply/restart, perceptual quality and optical latency remain acceptance gates.
PR8's later fused-dequant follow-up533dfc4 remains separate/draft against main;
these integration results do not validate its new kernel.
