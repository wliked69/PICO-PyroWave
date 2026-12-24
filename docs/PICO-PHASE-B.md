# PICO Space Pro — Phase B

Use matched PICO client/server builds. Older Phase B clients reject custom caps even though the
wire layout is unchanged. The offline tests exercise packet and geometry contracts, not an
OpenXR runtime, panel, access point or human observer.
The separate [Dual Inset profile](PICO-DUAL-INSET.md) uses PDF2 instead of this single-layer PDF1 path.

## Ringless controllers

New PICO sessions default to **Pico 4 Ultra / Space Pro**. Existing sessions retain
saved choices. For an existing Quest 3 Touch Plus session, select the ringless model
and reset the two controller offsets if the old calibration is still present. The
Windows driver snapshot uses 11 for this model and 10 for the original PICO 4.
SteamVR supplies the vrlink models, status icons and `pico_controller` profile.
The build does not redistribute those assets.

The app creates identity action spaces for OpenXR `grip/pose`. Use the supplied
vrlink handgrip transform from model to grip, with rotation H = Rx(5.037°) and
translation h = (0, 0.003, 0.097) metres in model axes. For a recentered OpenXR
grip (R, p), the desired model pose is M = R H⁻¹ and m = p − M h.
`TrackingManager` multiplies the rotation first and adds the translation in the
**resulting** axes. Enter (−5.037°, 0°, 0°) and (0, −0.003, −0.097) m. Applying
the model handgrip then gives M H = R and m + M h = p. Right-hand mirroring negates
translation X and rotation Y/Z, all zero here. A two-hand test recovers a rotated
synthetic grip within 1e−6 and checks an edited offset. Physical alignment still
depends on the runtime reporting that same grip convention.

Space Pro checks both hands on READY, FOCUSED and profile changes. Stream start sends
both known profiles and queries missing ones. An unresolved hand retries after action
sync and at one-second intervals. The PICO 4 and 4S profiles each have 31 inputs.
The BD Ultra profile has 29, omitting both thumbrest touches. Left menu drives
system and application menu. A separate system press keeps system down when menu
is released. Haptics go to the addressed hand's output action.

## Windows UDP segmentation

Windows PWS2 tries `UDP_SEND_MSG_SIZE` on the video socket. Check `[P4PW_UDP]` for
`gso_enabled` and `gso_segment_size`. At MTU 1500 each UDP payload holds up to
1472 bytes over IPv4 or 1452 over IPv6, including the 48-byte PWS2 header.
One send carries at most 32 datagrams and 64,512 payload bytes. A short shard
ends the send immediately, even when parity or a duplicate follows. The receiver
still sees separate datagrams with their original headers and CRCs.

If setup fails the sender keeps individual sends. Winsock errors 10040, 10022,
10042 and 10045 abort the current frame, reset the option to zero and disable
batching on this socket. Check `gso_fallback=true` and `reset_ok`. The next frame
uses individual sends. The accepted prefix of the dropped frame stays charged.
The Windows host test sends a synthetic 1,856-datagram PDF2 frame in 58 calls
over IPv4 loopback and verifies the receiver's bytes, packet boundaries and CRCs.
Its admission clock is simulated to allow time for per-packet checks in debug builds.

For PDF2 the 90 Hz 4:4:4 quality floor uses the 4928 × 4160 stereo atlas.
Its per-eye equivalent is 2464 × 4160, giving 950 Mbps for any virtual eye size.
With protection Off, IPv4 and MTU 1500 the paced codec limits at 800, 1200, 1600
and 2200 Mbps are 680, 1030, 1379 and 1903 Mbps. Only 800 reports
`quality_target_unmet=true` in this set. Protection can lower those limits.

## Pacing at 90 Hz

The PWS2 IP limit, 20 Mbps reserve, deadline, 32-datagram maximum, queue depth and
wire formats are unchanged. Let C be the hard codec cap from `Budget::new` and W
the integer IP bytes available per 90 Hz frame. The producer sends the following
byte target through `dfe_compose` to PyroWave. The encoder also respects its rate
target. Admission still checks the full frame cap and exact packet plan.

* Off, XOR4 and XOR8 use floor(0.92 C).
* SelectiveDuplicate uses floor(0.92 W / (2 × MTU)) × stride − 48. A 13% estimate
  cannot bound the number of critical spans before encoding. This reserves room
  even for a copy of every shard. It costs detail when few shards are critical.
* Round down to a multiple of four and clamp to [8, C]. At 800 Mbps, IPv4, MTU 1500,
  Off, C = 1,028,080 B and the target is 945,832 B. Adding 48 B of frame metadata
  and 665 × 76 B of headers gives 996,420 B. At 780 Mbps the sum of rounded batch
  intervals is 10.219699 ms. SelectiveDuplicate targets 472,720 codec bytes here.

The host test sweeps 6,896,968 combinations of integer caps (100–4000 Mbps), MTUs
(1280–1500), IPv4/IPv6 and protection. Counting all groups as critical and adding
one ns per batch for rounding gives a maximum bound of 10.370703 ms for individual
sends. Under GSO a short data tail can add one extra batch before protection,
increasing the rounding bound by at most one ns. A simulated
800 µs overshoot fits one period at the 800 Mbps Off target. These are service
times before real scheduler, socket and Wi-Fi delays. Windows requests highest
thread priority for the PWS2 sender only. It spins at ≤250 µs, yields above that
and retains the existing high-resolution timer above 700 µs.

For each layer and eye, the source span is |uMax − uMin| × texture width by
|vMax − vMin| × texture height. The destination viewport is half the stereo
render width by the full height. Bicubic or Lanczos runs only if a span exceeds
its destination by more than 0.5 px. All other draws use the standard bilinear
shader. Mixed-size eyes can select different shaders within one layer.

## Streaming profiles

| Mode (90 Hz requested) | Transport | Gaze / image |
|---|---|---|
| Static 700 / 600 Mbps | Legacy Wi-Fi UDP; target codec rate | No gaze, 4:4:4 / 4:2:0 |
| DFE 100–4000 Mbps fixed; 500 / 650 / 800 shortcuts | PWS2, **IP wire cap** | Full BT.709 4:4:4, CDF 5/3; Light by default, Balanced/Strong optional |

A fresh install still defaults to Static 700. Choose a DFE profile on the PC **or** headset.
Each negotiated PWS2 stream to a private or link-local peer automatically uses gaze with
Android eye permission, including after a cold start. Use a trusted LAN only. A missing
source, denial/revocation or loss of focus leaves video usable without gaze. Android's app
settings can restore permission; reconnecting does not repeat a denied prompt. Apply Off
in VR to stop sharing immediately and return to Static. See the
[Gaze indicator and local diagnostics](PICO-DUAL-INSET.md#check-the-gaze-path).

## Plan B: binocular correction and lower-overhead presentation

On `064bad4`, the owner got video at 3840 per eye / Light / 800 Mbps without PWS2 drops
or fence stops, but reported off-centre double vision. The decoder could be at geometry
ID 2 while both eyes still applied the zero-shift inverse from handshake ID 1. The
client now validates PDF1 against the acknowledged epoch/ID **before** replacing the
AHB lease, then updates both eyes' inverse and the staging uniform from that frame.
The right eye mirrors X once in each direction; GLES inverts Y at the draw. Both paths
keep the coded extent independent of the output swapchain clamp, and only read valid texels.
The packed path uses the same coordinates for bilinear luma and full-resolution nearest
Cb/Cr, with no cross-eye or padding taps. A clamped swapchain needs just one packed draw
per eye instead of repeated scissors with identical filters.

The PC combines IPD and validated, normalized VIEW-space eye rotations into SteamVR's
eye-to-head transforms and keeps the FOVs from the same locate. The Windows compositor
does not reapply cant to a game image already rendered in that eye's basis. With identity
rotations the previous transform remains. No PDF1/PWS2 wire fields were added.

On Space Pro, full-range CDF 5/3 4:4:4 with the supported Adreno capabilities defaults to
Decoder V2 layout 7. The three packed AHBs are 75% of the size of the RGBA8 ring at equal
dimensions, before driver alignment, and the Vulkan RGBA conversion pass is skipped.
If the extent, format usage or actual allocation/import is rejected, the decoder can
use mode 3 plus RGBA8 instead. EGL image caching and GL fence + flush eye copy default
on; decode still waits on its CPU-visible Vulkan fence before publishing. The GL fence
must complete before the next lease is taken; decoder replacement and teardown drain it.
LOW graphics-queue priority is requested and falls back to default if unavailable.
Native `ready_fd` and `release_fd` stay disabled on PICO.

For A/B tests, change one property and reconnect: `debug.q3pw.cdf53v2=0` (generic
decoder), `debug.q3pw.image_cache=0`, `debug.q3pw.async_eye_copy=0`, or
`debug.q3pw.decode_priority=default`. A return from `xrRequestDisplayRefreshRateFB`
is not proof of 90 Hz. The client re-requests a runtime-listed negotiated 90 Hz on
stream start/reconnect and focus return. Use `[P4PW_XR] predictedDisplayPeriod_ns` to
distinguish ~11,111,111 ns (90 Hz) from ~13,888,889 ns (72 Hz).

### Select a DFE profile

Keep **Light** for the default. Select **Settings → Peripheral encoding profile** for
**Balanced** or **Strong**, then restart SteamVR and reconnect. Both axes follow the
gaze grid; a missing sample still falls back to the straight-ahead projection. Presets
continue to select Light. These are coded sizes, not measured image quality or FPS.

| Profile | Nominal centre / edge, both axes | Coded per eye (3840 × 3840 expanded) | Fewer coded pixels |
|---|---|---:|---:|
| Light | 80% / 1.50× | 3584 × 3584 | 12.9% |
| Balanced | 68% / 1.75× | 3328 × 3328 | 24.9% |
| Strong | 60% / 2.00× | 3072 × 3072 | 36.0% |

All coded axes align to 32. Balanced rounds its shift grid up to an even step count so
the valid extent is a whole pixel (three pixels saved per two steps). The D3D11 encoder
and handshake derive the same extents; the client uses that grid without re-snapping.

### Set a custom DFE bitrate

Start with **DFE 500 / 650 / 800** or **PICO 4K DFE (800 Mbps)**. In the Dashboard's
**Settings → DFE wire cap**, select any integer from **100 to 4000 Mbps**. DFE requires
**Constant** bitrate: turn off **Auto bitrate** if it was saved as Adaptive. Editing the cap
reconnects the stream after the slider settles, so both ends start a fresh PWS2 epoch at the
same cap. Bitrate alone does not restart SteamVR; static (non-DFE) bitrate edits still apply
live. A cap is a limit, not a throughput target the Wi-Fi link is guaranteed to sustain.

For IPv4/MTU 1500, the **1000 Mbps** wire cap gives **1,291,520 codec bytes/frame** with Off
or **1,032,352** with XOR4. At **4000 Mbps** those ceilings are **5,247,392** and
**4,197,904** bytes. The 500/650/800 budgets are unchanged.

## What travels

* The action and suggested binding are created **before** attaching the action set; its space is
  created **after** attachment. Eye rays are obtained in VIEW only with valid, tracked orientation.
  A direction is not a point at IPD depth. On the PC it is rotated into each eye, projected with
  that eye's FOV and mirrored in right X exactly once.
* Reliable control carries views/geometry and acknowledgement on configuration changes. Optional
  samples ride tracking; a missing sample holds for up to two 90 Hz periods then returns smoothly
  to the straight-ahead projection by about 100 ms. No forward prediction. Peer eligibility,
  permission, focus and Activity state are checked locally; gaze telemetry contains only
  state, booleans, flags, counts and time buckets.
* A 48-byte LE `PDF1` at the start of a complete codec frame identifies the stream, geometry,
  frame sequence, pose time, two integer shift pairs and codec length. Pose timestamps are **not**
  frame keys. The composition slot and decoded frame lease carry the applied grid; redrawing
  cannot accidentally use a newer frame's grid. Per-eye GL/scissor and WGSL parameters are
  updated without shader recompilation; sampling is clamped to valid texel centres.
* A 48-byte LE `PWS2` header protects each shard with CRC-32C and carries a whole-frame CRC-32C.
  The sender parses actual codec blocks to cover PDF1, the sequence header and all three LL4
  bands, even when physical packet order changes. Default **Off** adds no redundancy;
  **SelectiveDuplicate** staggers critical copies; **XorK4/XorK8** send one parity shard per
  critical group. Two erasures in one group are not correctable. CRCs are integrity checks,
  not authentication or encryption; do not expose this protocol to the Internet.
* A 20 Mbps reserve is subtracted before charging IP, UDP, fragment headers and redundant bytes.
  The word-aligned codec ceiling cannot be overridden by a quality floor. Admission uses the
  actual shard plan; pacing is in batches of at most 32, with at most one enqueued frame in
  addition to the currently transmitted frame. A frame that cannot finish in time is abandoned.
  No claim is made about 802.11 airtime, MAC retries or other stations' traffic.
  The receiver accepts only the negotiated peer (UDP source 9949, destination 9948) and rejects
  late (~22.22 ms), conflicting, malformed or stale data. The frame ceiling includes PDF1 and
  is checked against both the negotiated cap and the 8 MiB hard limit. The pending-byte budget
  fits at most three cap-sized frames including bitmap and XOR parity storage (4 MiB minimum,
  24 MiB hard limit). Nonblocking send-buffer requests are 512 KiB through 800 Mbps and scale
  linearly to 4 MiB at 4000 Mbps (2,129,920 B at 2200 Mbps). The frame queue depth is unchanged.
  Receive buffer requests range from 16 to 32 MiB with the cap. `[P4PW_UDP]` logs both the
  requested and effective sizes; OS grants do not establish available bandwidth.
* The independent **chroma ROI** switch is off by default. Only the outer Cb/Cr **HH at level 0**
  is attenuated, before quantization and rate decisions. The protected/transition area, luma,
  coarser bands, seam and padding are excluded. The old GPU ABI still calls the new one with
  a null ROI; decoder bitstream syntax is unchanged. Do not promote ROI or FEC without comparison.

## Reproduce without a headset

From the repo on the Phase A toolchain (also requires JDK 17 / Android build-tools 35):
```powershell
python -m pytest -q tests
python -m tools.pico.b0
python tools/pico/build_pico.py verify
python tools/pico/build_pico.py test
python tools/pico/build_pico.py build
```
The Rust command reconstructs the pinned PICO sources and runs 14 host packages, including
wire golden vectors, assembler/lease state machines and a four-mode synthetic loss replay.
When the first critical data shard was removed from each of 16 identical-input frames, Off
completed 0/16 (409,344 IP bytes before loss), duplicate 16/16 (553,344), XOR4 16/16 (481,344)
and XOR8 16/16 (457,344). Every delivered codec payload matched its original byte for byte.
This deterministic in-memory test does not model Wi-Fi loss, a GPU or display deadlines.

A separate host GPU check (`python tools/pico/roi_probe.py`, after `build` and `test`) generates a
3840 × 1920 public checkerboard in memory/files, not from a display. D3D11 R8 → Vulkan CDF 5/3
→ the actual packetizer caught a stale synthetic expectation: CDF 5/3 + 4:4:4 sets bits 24–26
of the sequence format to **5**, not 4 (CDF 9/7). A four-block subset of the real output is now a
permanent Python/Rust regression. Full frames with ROI off/on passed pristine **24/24** cap/mode
combinations; dropping the first critical data shard recovered **18/18** protected combinations
and **0/6** Off controls. All recovered bytes and frame metadata matched.

At the same 400,000 B/frame codec ceiling, ROI off/on produced 399,968/399,976 bytes. Decoding
both against the synthetic source gave central Cb/Cr 8-bit mean absolute error 29.9199 → 23.5420,
and outer error 25.3719 → 37.5000. This is a redistribution on one artificial pattern, **not a
byte saving or a headset quality result**; keep pruning off by default.

The build compiles the Android/Windows native products, adds the UI-thread permission bridge and
checks that the signer did not change. It verifies the APK's manifest, DEX, ZIP CRC, **stored**
native entries' actual local-data offsets, ELF program headers, zipalign and apksigner, plus the
server bundle and its CRC. The local build does not deploy or register a driver.

To reproduce the shader with the pinned Granite slangmosh, from reconstructed PyroWave use
`slangmosh shaders/slangmosh.json --namespace PyroWave --output <temporary.hpp> -O --strip`;
compare its bytes with `shaders/slangmosh.hpp` and run `python tools/ci/check_shader_manifest.py <pyrowave-tree>`
from this repo. Never update a manifest merely to silence an unexpected compiler difference.

## 4K and Max resolution controls

**Stream resolution** is the encoded/decoded size. **Game render resolution** is the size
SteamVR recommends to the game, independent of the stream. Both preset lists retain the Quest
percentages and offer these absolute PICO choices per eye:

| Choice | Saved per-eye size |
|---|---:|
| Wi-Fi baseline | 2048 × 2048 |
| 3K | 3072 × 3072 |
| 4K | 3552 × 3840 or 3840 × 3840 |
| 4K+ | 4096 × 4096 |
| 4.5K | 4608 × 4608 |
| 5K | 5120 × 5120 |
| Max | 5500 × 5500 (negotiated as 5504 × 5504) |

For a custom size, open **Settings → Video → Advanced**, choose **Stream resolution (custom)**
or **Game render resolution (custom)**, then **Absolute**. Turn on **Height** to set both
axes (32–8192 pixels in steps of 32); otherwise height follows the headset's recommended
aspect. Keep SteamVR's render scale at a custom 100% if you want games to use the chosen
recommendation. Expect a stream/SteamVR restart for a size change.

The same presets are available in the headset's Stream size / Game render rows. Tagged PICO
sizes use the existing optional integer fields; old Quest percentages keep their meaning.
A custom Dashboard size isn't rewritten by entering the menu or editing another row.
The new **PICO 4K 444** and **PICO 4K DFE** profiles request 3840 × 3840 per eye at 90 Hz and
800 Mbps, not a measured headset frame rate. Static 800 is a codec bitrate target; DFE 800
is an IP wire cap, including protection. Keep the separate render setting at least as high as
the stream if the PC can sustain it. Static 700/600 and DFE 500/650/800 at the baseline size
remain available; static 700 is still the fresh-install default.

### Boundary audit

| Expanded per eye | Static SBS | Light DFE coded SBS |
|---|---:|---:|
| 3840 × 3840 | 7680 × 3840 | 7168 × 3584 |
| 5504 × 5504 | 11008 × 5504 | 10304 × 5152 |

Light saves ceil(size/15) pixels per axis before each coded eye aligns to 32. The 7200 × 3616
SBS test case is a separate raw R8 canvas, not the Light negotiation result: 7200 / 2 = 3600,
which is not divisible by 32. PWS2's Light geometry, bitrate and peer checks still apply; no
size-dependent reduction of the configured wire cap is required to negotiate these modes.

* The OpenXR app logs the recommended and maximum eye extent. It scales both output axes
  together down to the stricter runtime/GLES limit and rounds down to even pixels. It leaves
  the decoded source size and PDF1 grid unchanged; GLES draws/scissors use the output
  viewport, and staging uses the coded eye extent. Valid texel centres exclude padding and
  the other eye. A runtime allocation rejection returns to the lobby.
* On a device with a 16384-pixel Vulkan limit, the packed 4:4:4 output of 11008 × 5504 would be
  16512 × 2752. The bridge checks that extent before AHB allocation and uses mode 3 with
  RGBA8 (11008 × 5504) instead. 7168 × 3584, 7680 × 3840, and 10304 × 5152 use packed
  extents of 10752 × 1792, 11520 × 1920, and 15456 × 2576 respectively if usage/import
  is supported. The checks do not promise enough device memory for every extent.
* 11008 and 10304 fit both D3D11's 2D limit and the 14-bit PyroWave sequence width. The old
  GPU RDO packed a block index into 16 bits; it now derives the full index from its bucket
  slot. The rate-control prefix scan also omitted the stride at 256 groups of four
  buckets; the upper half then forgot earlier savings and could over-quantize a large
  frame. On the same Max / 800 Mbps checkerboard, adding that step changed **8 bytes
  (only a sequence header) to 1,111,092 bytes** against a 1,111,108-byte cap. The 4K
  800/2000 Mbps probe arms kept their codec byte counts. The encoder bounds the pre-RDO
  4:4:4 payload and packed GPU writes; allocation and packetization errors propagate.
  The on-wire 24-bit block index and bitstream syntax are unchanged.
* Static PICO uses the selected codec rate instead of raising it to the Quest pixel-rate
  quality floor. At 2000 Mbps / 90 Hz the aligned frame budget is 2,777,776 bytes. The legacy
  UDP/TCP receivers accept up to 64 MiB per frame, with at most eight pending and 64 MiB total
  retained. Static UDP avoids IP fragmentation at MTU 1500 on both IPv4 and IPv6. The app logs
  the actual receive-buffer grant; an OS limit or Wi-Fi congestion can still reduce throughput.
  PWS2 retains its separate IP budget, deadlines and memory limits.

### D3D11 fences during 4K/Max startup

On the RX 9070 XT, 4096 × 4096 per-eye Light DFE (7680 × 3840 coded 4:4:4) left the
headset at `Waiting for statistics` after both the encoder and decoder reported ready. The host
logged `wait=258` and `removed_reason=00000000`: its old 250 ms deadline stopped the
encoder even though D3D11 did not report device removal. Win32's
[`WAIT_TIMEOUT`](https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-waitforsingleobject#return-value)
describes the wait, not the device state.

The server now checks the fence value and device status after each wake or 250 ms slice.
Each of the first five fenced frames of a new encoder has a 10 s wait budget; later frames
have 3 s. Even a signaled event does not permit Vulkan to read the planes until the current
fence value is reached and D3D11 reports `S_OK`. A
`[P4PW_INTEROP] slow_fence_wait_ms=... frame=... recovered=true` line in `vrserver.txt`
marks a recovered stall, not a stop. A failed signal, event registration or wait, device removal
or `UINT64_MAX`, or a fence still incomplete at the deadline stops that encoder generation.
The stop log includes `wait_ms` (elapsed CPU event wait), the raw wait result and device-removal
reason. Restart the stream after a stop.
This protects the handoff from a false permanent stop; it does not undo missed display deadlines.
No APK, packet-format or adapter-match change is needed. Live confirmation of this fix is separate
from the synthetic host tests.

### PWS2 zero video frames after encoder startup

In the 3840 × 3840 per-eye Light DFE run (7168 × 3584 coded 4:4:4, 800 Mbps, protection Off),
`e8608e3` produced a 670,500-byte first frame without an interop stop. Tracking continued, but
the headset had no decoder input for 49 s. The sender still validated against handshake
geometry ID 1 after the producer acknowledged and stamped ID 2. The strict packet planner
rejected the frame before UDP. The producer now stores the accepted geometry and publishes
its epoch and ID together. The sender snapshots that ID per frame; no active views and
stale queued frames are separate rejections. PDF1/PWS2 and the existing Phase B APK are unchanged.

The old send loop also discarded its next-batch timestamp and aborted at the first transient
socket error. It now waits at each batch boundary, charges actual IP bytes and checks the
22.222 ms deadline from enqueue. On Windows, waits above 700 µs use a thread-local
[high-resolution waitable timer](https://learn.microsoft.com/windows/win32/api/synchapi/nf-synchapi-createwaitabletimerexw)
leaving a 350 µs tail; shorter waits and timer failures still yield/spin. It does not
change global timer resolution. The sender rechecks admission after a late wake instead
of sending a catch-up burst. A full batch at 800 Mbps / IPv4 / MTU 1500 is only ~492 µs
before send work, so this change does not by itself remove the busy tail at that cap.
`WouldBlock` and `Interrupted` retry the same send, including the entire GSO buffer,
only until the deadline. Short writes and other socket errors are counted separately.

An offline Windows A/B/B/A wait-loop probe (1200 waits per arm, no sockets) used about
0.52 million thread cycles per 1.2 ms wait with the timer vs 5.57–5.63 million with
yield/spin. Timer wake overshoot was 322–324 µs at p95; one wait timed out and the
next wait still armed. At 492 µs the timer did not arm and cycle counts were unchanged.
These numbers are not a live sender CPU or packet-pacing measurement.

`[P4PW_PWS2] first_frame_sent=true` fires once per connection after the socket accepts all
datagrams in a frame. It does not prove headset delivery. One-second `[P4PW_FRAME]` reports
include plan rejections, stale/unconfigured geometry, deadline drops, retry and send-error
counts, and the active geometry ID. Repeated drops with no completed send get a warning at
most every two seconds. These logs include no peer addresses or eye/pose samples. The offline
regression covers geometry 1 → 2 → 3, byte-exact CRC-32C reassembly with the original handshake,
and injected pacing, backpressure and failures. Next live check on the paired build:
repeat the 800 Mbps run at Light, check near and far binocular alignment while wearing
the headset and confirm layout 7, display period, genuine fresh presentation, copy/fence
times, GPU clocks/temperature and sender CPU. Compare the kill switches and stronger
profiles separately. A build or short screen cannot establish sustained play or optical latency.

### Reproduce the high-resolution host check

After the ordered offline gates and paired build above, with SteamVR closed:

```powershell
python tools/pico/roi_probe.py --large
python tools/pico/roi_probe.py --high-rate
```

This selects the RX 9070 XT in DXGI and matches it to Vulkan. It runs five synthetic
frames per case (first is warmup), with real D3D11 R8 shared textures. Static exercises
800/2000 Mbps at 4K and Max over the legacy reassembler. Light exercises Off and XOR4 at
800 Mbps using the real PWS2 budget and planner. The replay removes the first critical data
shard and requires byte-for-byte recovery with XOR4, and no recovery with Off. The matched
GPU decodes the reassembled payload to three planes and the probe compares it with the
synthetic chart. Timings come from Vulkan timestamps around encode, separate from CPU
packetization. There is no headset, real network throughput, live SteamVR render, or measured
display refresh in this check.

`--high-rate` compares the 4K Light 800 Mbps baseline to 1200 and 2000 Mbps, each with
Off and XOR4. It uses the same GPU encode → PWS2 replay → GPU decode and verifies that
the Python and Rust wire budgets agree. Neither probe starts or registers SteamVR.

### RX 9070 XT host result (December 5)

Windows display driver 32.0.32029.2010; D3D11 and Vulkan matched on the RX 9070 XT.
CDF 5/3 4:4:4, synthetic SBS chart, five frames per case. Medians discard the first
frame. Wall time starts after the D3D upload/fence and includes GPU completion and CPU
packetization. The last frame of each case is used for transport replay and decode.

| Mode | Encoder SBS | GPU p50 (ms) | Wall p50 (ms) | Codec B/frame / cap | PWS2 IP B/frame |
|---|---:|---:|---:|---:|---:|
| 4K Static 800 | 7680 × 3840 | 2.49 | 3.27 | 1,110,916 / 1,111,108 | — |
| 4K Static 2000 | 7680 × 3840 | 2.51 | 4.32 | 2,777,664 / 2,777,776 | — |
| 4K Light 800, Off | 7168 × 3584 | 2.18 | 3.06 | 1,028,024 / 1,028,080 | 1,082,944 |
| 4K Light 800, XOR4 | 7168 × 3584 | 2.17 | 3.47 | 821,600 / 821,600 | 885,000 |
| Max Static 800 | 11008 × 5504 | 4.95 | 6.31 | 1,111,092 / 1,111,108 | — |
| Max Static 2000 | 11008 × 5504 | 5.05 | 8.89 | 2,777,760 / 2,777,776 | — |
| Max Light 800, Off | 10304 × 5152 | 4.46 | 5.93 | 1,027,952 / 1,028,080 | 1,082,872 |
| Max Light 800, XOR4 | 10304 × 5152 | 4.46 | 6.32 | 821,592 / 821,600 | 899,992 |
| Extra raw SBS 800 | 7200 × 3616 | 2.28 | 3.09 | 1,111,100 / 1,111,108 | — |

All 45 encodes stayed within the word-aligned codec budgets. All nine reassembled frames
decoded on the matched RX 9070 XT and met the chart check. The five legacy cases matched
byte-for-byte under IPv4 UDP, IPv6 UDP and four-slice TCP replay. All four Light cases passed
pristine replay; after erasing the first critical data shard, XOR4 recovered **2/2**
byte-for-byte, while Off recovered **0/2**. All four Light IP totals, including headers and
parity, were below the 1,083,333 B/frame cap after the control reserve. This is a replay with
no live sockets; it does not establish loss rates, GPU time on PICO, perceptual quality or
sustained streaming performance.

The earlier 3840 × 1920 SBS ROI smoke test also reproduced its 399,968 / 399,976
codec bytes, chroma errors, 24/24 pristine cases, and 18/18 protected recoveries.
The host suite passed 218 Python tests (plus 109 subtests) and 235 Rust tests (two
pre-existing skips). Package verification found five stored and 16 KiB-aligned
arm64 libraries, 19 aligned PT_LOAD headers, unchanged signing identity through
APK repackaging and a valid Windows bundle. Neither package was deployed.

### RX 9070 XT 4K Light DFE custom caps (December 6)

`--high-rate` used the same GPU for D3D11 and Vulkan, with CDF 5/3 4:4:4 and a
synthetic 7168 × 3584 coded stereo chart (3840 × 3840 expanded per eye). Each
case encoded five frames; medians omit the warmup. IP bytes are the IPv4/MTU 1500
packet plan for the last frame, including all PWS2 headers and parity.

| Wire cap (Mbps) | Protection | GPU encode p50 (ms) | Wall p50 (ms) | Codec B/frame / budget | PWS2 IP B/frame | First critical shard erased |
|---:|---|---:|---:|---:|---:|---|
| 800 | Off | 1.65 | 2.34 | 1,028,024 / 1,028,080 | 1,082,944 | No recovery (control) |
| 800 | XOR4 | 1.63 | 2.59 | 821,600 / 821,600 | 885,000 | Recovered |
| 1200 | Off | 1.65 | 2.53 | 1,554,756 / 1,554,960 | 1,637,796 | No recovery (control) |
| 1200 | XOR4 | 1.65 | 2.29 | 1,244,392 / 1,244,528 | 1,333,364 | Recovered |
| 2000 | Off | 1.67 | 2.85 | 2,610,144 / 2,610,144 | 2,749,500 | No recovery (control) |
| 2000 | XOR4 | 1.67 | 2.78 | 2,087,488 / 2,087,536 | 2,224,452 | Recovered |

All 30 encodes fit their codec budget. All six last frames reassembled and
decoded on the RX 9070 XT and passed the chart check. In the first-critical-shard
loss replay, all three XOR4 cases recovered byte-for-byte and none of the
three Off controls completed. This was an offscreen host probe and in-memory
transport replay, not a Wi-Fi throughput or headset presentation measurement.

The paired build retained the previous APK signer and package ID, with 19
16 KiB-aligned PT_LOAD headers and five stored libraries with aligned ZIP
data offsets. Zipalign and Windows ZIP verification passed. No deployment.

## Later on-device acceptance (not executed here)

1. Get the wearer's consent and an unused PC/headset. Use an isolated test system with a rollback
   plan; do not change existing SteamVR/PICO Connect driver registrations. Check the exact artifact
   hashes, independent app ID, actual 90 Hz period (~11.11 ms), a **fresh decoded frame** on both eyes,
   controller input, color/range and the 700/600 static references.
2. Test Static, PC-only On, cold start, headset Off, deny, grant, revoke, focus loss, pause and resume;
   no repeat dialogs, no unauthorized uplink and usable fallback. Verify nine-point gaze, head-only and
   eye-only movement, canted FOV, recenter/reconnect and repeated/held frames on both display paths.
   Inspect a synthetic seam/padding chart before using any human gaze. Do not capture raw tracking.
3. Fix scene, resolution, refresh and clocks/thermal condition. At each IP cap compare Off /
   duplicate / XOR4 / XOR8 under the same loss; compare ROI Off/On separately. Use ABBA, 3–5 s
   settle + 10–12 s measurement. Record only aggregate IP bytes (including redundancy), complete
   **fresh actually shown**, queues/expiry/recovery, gaze age, decode/fence/eye-pass percentiles
   and effective panel period. Check central colored text and outer transitions while moving.
4. Follow passing short screens with 20–30 min play. Note thermal/clock changes and drop bursts.
   Do not report optical motion-to-photon from software estimates; measure separately with a
   ≥240 fps camera and ≥50 event pairs if required. Restore initial settings and verify readback.
