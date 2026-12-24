# PICO Dual-Projection Inset (4:4:4)

**Optional profile.** Use the matched Windows ZIP and PICO APK. No Quad Views
extension is required in a game. The two standard stereo projection layers give the **selected
crop** the sample density of the virtual full eye. They do not turn the entire panel into a 5K
panel, and do not guarantee an optical PPD, a fresh FPS rate, or a perceptual result.

## Switch modes

1. **Dashboard → Presets → Dual-layer foveated inset** is between Streaming profile and
   Stream resolution. **Video → PyroWave → PICO Dual-Projection Inset (4:4:4)** uses the
   same setting and transaction. Save the game first: mode or size changes reconnect the
   stream and can restart SteamVR.
2. **Space Pro:** hold both thumbsticks, select **Dual-layer inset** below Profile, push
   **right for On** or **left for Off**, then A/X to jump to Apply and A/X again to confirm.
   Apply the mode separately from a profile or individual edits. **Either switch is enough.**
   Allow eye tracking in Android when prompted. With permission already granted, a cold
   start or PC-side On needs no second Apply in VR.
3. **On** selects PyroWave CDF 5/3 Compute, 8-bit SDR/full-range 4:4:4, PWS2/UDP, 90 Hz
   requested and no single-layer warp. It retains an active fixed 100–4000 Mbps cap (even
   off-step); Adaptive or an invalid rate becomes 900 Mbps. The virtual eye stays exactly
   **5600x5176** or **5120x5120**; any other setting becomes **5120x5120**.
4. **Off** selects pure single layer, including from a legacy DFE profile. Applying Off
   in VR stops gaze sharing immediately, before the PC replies. It clears Inset,
   PDF1 DFE, Light peripheral encoding, generic foveated encoding and client FFR. Bitrate,
   refresh, chroma and Game render resolution stay as configured. See the size rule below.
   Choosing a **DFE** profile separately still requests the older warped single layer.

The **PICO 5K Dual-Projection Inset (900 Mbps 4:4:4)** profile (**PICO 5K Inset** in VR)
remains a full preset, including 900 Mbps, protection Off and 5120x5120. Neither switch
changes **Game render resolution**. Set it separately to **5K** or **5.6K Inset** to match,
and check the game's actual render size at SteamVR global/per-app 100%. Upsampling a smaller
render on the PC before cropping cannot supply missing detail.

The optional JSON `pico_inset` field still means **no change** when absent. At each video
start, **Inset and DFE automatically share gaze with the connected private or link-local
PC** after Android grants `com.picovr.permission.EYE_TRACKING`. This includes a different
eligible PC on a later connection. Use a trusted LAN only; the transport is not encrypted.
Static, public peers and disconnected sessions never share gaze. Selecting a Static
profile in VR also stops sharing immediately. Off does not revoke Android permission.

Reads require a live, resumed Activity, a focused OpenXR session, an acknowledged view
and valid tracking. Android window focus is required to **post a dialog**, not to read
with permission in a focused XR container. At most one request is posted per Activity;
after denial or revocation use Android app permissions. Without usable input, video
continues and the crop settles at head-forward (about 22 ms hold, fallback by 100 ms).

### Check the gaze path

Compact and Full show **Gaze** only on PWS2, even while waiting for PC statistics:
**Active** means the client sent a valid sample, **No perm** means a permission or
bridge block, **No track** means a missing or unusable tracking source, and **Center**
means another fallback such as focus loss or a pending view acknowledgement.
Active does not prove arrival, server selection or visible crop motion.

- Android logcat: `[P4PW_GAZE_INIT]` records extension, system support, action,
  binding suggestion and space creation once per interaction setup. `[P4PW_PERM]`
  records permission transitions.
- Tag `q3pw_copy`: `[P4PW_GAZE_CLIENT]` reports the first poll and at most one line
  per second thereafter. The overlay state changes on each transition; fast transitions
  coalesce to the latest state in the log. `sent` and `skipped` count input polls since
  the last line, **not frames**. Flags are zero and booleans false for stages not reached.
  `window_focus=false` can coexist with `Active`.
- Compare the PC's `[P4PW_GAZE]` valid/held/fallback counts. If the client is Active
  but the PC stays in fallback, check transport, geometry acknowledgements and freshness
  before changing the feather. Keep only state, flags and counts, never eye data.

### Single-layer resolution on Off

Keep an Absolute stream size only when **both axes are explicit, each 32–4096 inclusive
and divisible by 32**. Scale, implicit height, unaligned sizes and larger virtual canvases
fall back to **3840x3840 per eye** (the existing 4K Static preset). This conservative
transition rule is not a universal panel limit or a ban on other manual size selections.

- Static encodes SBS, not the PDF2 atlas. The fallback is 7680x3840 coded and 11520x1920
  packed 4:4:4. Even the retained 4096-square case is 8192x4096 coded and 12288x2048
  packed, inside the 16384 D3D11/PyroWave extent and the 16384 layout-7 example in
  [Phase B](PICO-PHASE-B.md#boundary-audit). XR still fits the output to the smaller
  of both eyes' reported maxima and the GLES limit; the coded source is separate.
- With both PICO modes false, `uses_pws2()` is false. The matched Wi-Fi pair returns to
  legacy PyroWave UDP slices, not PDF1 or PDF2. The 64 MiB limit applies to a compressed
  frame, not its texture. A fixed IP cap becomes the same numeric **codec** target.
  Allocation, actual reconnect and gaze steering still require headset acceptance.

The PC luma **Sharpening** control (location PC) sharpens the Inset only, using a clamped cross
kernel. Background uses an area box in linear light. It shares the BT.709 matrix and uses the
same sRGB transfer as Inset. The older general colour-correction shader (which has no tile
bounds), passthrough, output upscaling, and client-side FFR are not used in this profile.
This does not change the corresponding single-layer paths.

## What is coded and what is displayed

Atlas v1 rectangles are `[x, y, width, height]`, with half-open D3D11 top-left bounds.

| Tile | Rectangle | OpenXR swapchain per eye |
|---|---:|---:|
| Inset L | 0, 0, 2304, 2304 | 2304x2304 |
| Inset R | 2624, 0, 2304, 2304 | 2304x2304 |
| Background L | 0, 2624, 1536, 1536 | 1536x1536 |
| Background R | 1856, 2624, 1536, 1536 | 1536x1536 |

**One 4928x4160 4:4:4 coded canvas; one 7392x2080 RGBA8 layout 7 buffer.** Both fit
16384 texture/codec limits, and all tile edges and atlas axes align to 32. The packed
extent is never submitted as an XR swapchain. There are 15,335,424 valid pixels and
20,500,480 total coded samples per plane; blank guards are easy to encode but the
decoder still processes the full extent. Do not infer decode cost from valid area alone.

The unused texels are **zero in all three input planes**. A 32px tile boundary is not an
independent CDF 5/3 boundary: the fifth analysis level reaches up to
`2*(2^5 - 1) = 62` source pixels on each axis, and adaptive quantization uses 8x8
coefficient groups (256x256 source-pixel steps at that level). A 128px gap separates
analysis supports but can still share a quant scale group. RX differential testing
found 11 one-code changes in the unchanged left Inset with that geometry. The v1
layout starts the next tile **320 px** after the previous one: the previous tile
ends on a 256px boundary, its influence stays in the following quant group, and the
next tile starts a further 64 px into the subsequent group. The guard also covers
inverse filter support. A common whole-frame bitrate allocator can still shift
quantization between regions under pressure; this is distinct from chroma sampling
or wavelet bleed across tiles.

## Frame contract

- Reliable **ViewsConfigV2** supplies both FOVs and normalized eye-to-head cants. The server
  publishes those through the existing driver path. The Windows composition slot checks
  its optics match both the stream epoch and the frame's geometry ID before rendering.
  It reads the crop from the same immutable frame prefix that later goes on the wire.
- **PDF2** capability and atlas v1 are negotiated explicitly. PDF1, PWS2 shard format,
  MTU and CRCs are unchanged. PDF2 is 48 bytes LE: **0..4** magic, **4** version 2,
  **5** gaze state, **6..8** header size, **8..12** stream epoch, **12..16** geometry
  ID, **16..24** frame sequence, **24..32** pose timestamp, **32..40** left and right
  `[x,y]` origins (four u16), **40..44** reserved zero, **44..48** codec length.
  The crop's extent is fixed by the negotiated atlas layout. Mode, bounds, sequence,
  active ID, size and whole-frame CRC are checked before decode. Each decoded AHB lease
  carries that metadata, even for equal pose times or reused AHB handles.
- Let `x0,y0` be the integer origin, `W,H` the virtual eye, and `l,r,u,d` the
  tangents of the full FOV. The crop's X tangent at local pixel `p` is
  `l + (r-l)*(x0+p)/W`; its Y tangent at `q` is `u + (d-u)*(y0+q)/H`. Take atan
  at the four edges to form the child XrFovf. Inverting the full-eye projection gives
  exactly `x0+p,y0+q` in real arithmetic. The client uses f64 through atan and
  declines child angles whose f32 storage loses 0.005 pixels at either edge. By
  linearity this bounds the entire crop. Rust measured **0.002012086 virtual pixels**
  worst case over the canted, asymmetric, edge and extreme test grid.
- The composition source's X grows right in **both** eyes; the old right-eye mirror
  exists only in the PDF1 FFR coordinates. Top-left source `v=0` is +Y/up;
  GLES flips the output Y once. An integer eye-local texel maps to its atlas texel,
  then to its layout 7 plane and RGBA quad component. Neither GPU interpolates the
  Inset, and no draw reads a gutter or the other eye. At 5120 the crop covers 45%
  of the tangent span; angles depend on FOV and gaze. For the same ray the density
  ratio versus Background is 5120/1536 in each axis, not a measured panel ratio.
- Submit **Background then Inset**, same two XrPosef values and stage space, different
  FOVs. Use `GL_SRGB8_ALPHA8` on both projections, source-alpha blending on Inset
  only; the 64px feather writes `linear_rgb * alpha` then the sRGB attachment encodes
  RGB on write. The compositor reads linear, premultiplied RGB and linear alpha.
  This follows the [OpenXR composition contract](https://registry.khronos.org/OpenXR/specs/1.0-khr/html/xrspec.html).
  Do not repeat the sRGB gamma shortcut on this path.
- The usual Space Pro CDF 5/3 V2 layout 7 capability/size check and RGBA fallback
  are retained. A single AHB import, EGL image cache and GLsync fence cover the
  four eye draws. The lease is not taken by another frame until the copy completes.
  LOW Vulkan priority is requested as before. PICO native fence FDs stay off.
- Query and log `maxLayerCount`. If there are fewer than two layers, no sRGB
  alpha format, an Inset swapchain error, or dual xrEndFrame fails, keep Background.
  An end-frame failure disables Inset for the rest of the stream and uses Background
  on the next begun frame; do not call xrEndFrame a second time for the failed
  frame. If the settings overlay needs a layer on a constrained runtime, it takes
  precedence over Inset. Diagnostics do not include eye rays or crop coordinates.

## December 24 PICO image quality

The PICO tails change encoder priorities, Windows composition and packed GLES
presentation. The wire format and wavelet decoder stay the same. The comparison below
uses the original `fc050056ace1` decoder on **both** streams.

### Encoder choices

- The single-layer model uses `0.5 * rows / 99 * max(1, rows / 3552)` cpd.
  PDF2's 2304-row crop samples a 5120- or 5176-row virtual eye. Both exceed
  the panel row count. Use the panel-limited target `3552 / (2 * 99) = 17.939394`
  cycles/degree for this crop. The 99-degree vertical span is the existing
  nominal model. Actual local optical density varies with projection and lens
  position. The old stacked-height calculation gave 39.584248 cpd.
- Only 4928×4160 4:4:4 selects PDF2. The level 3–4 amplitude multiplier
  changes from 3.184615 to 5.5. The background multiplier is 1 on those
  levels. On levels 0–2 the encoder multiplies both plane and discard
  distortion by 0.45 in **power**, through their common inverse quantizer
  squared. Coefficients, quantizer and decoder inputs retain their formats.
- A rate decision covers 32×32 coefficients. With `s = level + 1`, the
  first eligible group starts at or beyond `(2624 >> s) + 2` in the top-down
  band. Its horizontal footprint must also fit the left or right background.
  Two coefficient rows/columns cover the CDF 5/3 radius of `2 * (2^s - 1)`
  source pixels. The first weighted groups start at source rows 2688,
  2688 and 2816.
  Groups overlapping guards retain full weight. The common frame cap can
  still move bits among otherwise independent tiles.
- `PYROWAVE_ATLAS_BG_RDO_WEIGHT` accepts a finite power factor in (0, 1].
  Set 1 to disable spatial weighting. Existing `PYROWAVE_CPD_NYQUIST`,
  `PYROWAVE_LF_BOOST` and 4:2:0 `PYROWAVE_CHROMA_CSF` semantics are preserved.
  Start a fresh process per setting. Setting the first two to `39.58424828`
  and `3,3.1846154` with background 1 reproduced the old decoded hashes on
  the seed 5 chart at both paced caps.
- A separate 1,250,000-byte 4:4:4 check used 3840×1920, 4864×4160,
  4928×4096, 7680×3552 and 7680×3840 coded frames. For each size the
  default, 0.20 and 1.00 background factors gave identical payload lengths
  and decoded plane hashes. The old encoder with the corrected single-layer
  frequency and 6× coarse boost matched these outputs too. This compares
  decoded samples because repeated encodes can differ in packed bytes.

### RX 9070 XT measurements

`tests/pico_quality_bench.py` constructs two 5600×5176 stereo charts (seeds
5 and 11) with fine text, single-pixel grids, colored lines, dark ramps and
multiscale texture. It models the crop, 0.09 luma sharpen, linear-light area
box and BT.709 conversion on the CPU, then feeds real D3D11 R8 textures to the
Vulkan CDF 5/3 encoder. Each arm uses the original packed layout 7 GPU decoder.
Scoring compares decoded samples to the uncompressed chart. Both eyes contribute
at native tile dimensions. The scores exclude gutters, upscaling and RGB display
conversion.

Each chart and budget ran in ABBA order with 12 frames per arm. GPU p50 pools
40 timestamps per version and budget after dropping the first two per arm.
Quality is the mean of final-frame scores across arms and charts. HVS is
luma PSNR-HVS-M at 3552/99 pixels per degree. Detail is the decoded luma
Laplacian projected onto the reference Laplacian over the text, grid and
texture region, as a percentage of reference energy. Ramp scores cover the
interior rows of the dark gradient. All PSNR values are in dB.

| 90 Hz budget (Mbps) | Version | Inset HVS | Inset Y / Cb / Cr | Detail | Inset ramp Y / CbCr | Background Y / Cb / Cr | Background ramp Y | Encode GPU p50 ms |
|---|---|---:|---|---:|---|---|---:|---:|
| Codec 1350 | before | 26.687 | 25.545 / 29.919 / 30.949 | 71.915% | 56.816 / 48.663 | 30.332 / 39.597 / 38.879 | 59.043 | 1.08295 |
| Codec 1350 | after | 32.303 | 31.974 / 33.790 / 32.418 | 94.909% | 56.141 / 51.537 | 29.316 / 39.335 / 37.933 | 58.830 | 1.09750 |
| Codec 900 | before | 23.860 | 23.611 / 29.357 / 29.963 | 58.823% | 56.030 / 47.907 | 28.809 / 38.601 / 37.879 | 57.593 | 1.08650 |
| Codec 900 | after | 27.565 | 28.515 / 30.805 / 30.241 | 90.978% | 54.489 / 47.248 | 27.653 / 37.894 / 37.092 | 57.586 | 1.08050 |
| Paced 1350 | before | 25.854 | 25.079 / 29.674 / 30.609 | 69.595% | 56.578 / 48.467 | 29.760 / 39.262 / 38.297 | 58.170 | 1.08890 |
| Paced 1350 | after | 30.249 | 30.660 / 32.323 / 31.457 | 93.645% | 55.588 / 49.398 | 28.859 / 39.177 / 37.295 | 58.286 | 1.08490 |
| Paced 900 | before | 21.190 | 21.268 / 29.206 / 29.642 | 33.368% | 54.125 / 47.427 | 28.471 / 38.306 / 37.603 | 57.527 | 1.08245 |
| Paced 900 | after | 26.273 | 27.473 / 29.974 / 29.483 | 86.108% | 53.457 / 47.146 | 26.759 / 37.810 / 36.369 | 57.527 | 1.08460 |

Codec caps are 1,875,000 and 1,250,000 bytes/frame. Paced caps use the
streamer's IPv4, MTU 1500, protection Off budget including the 92% pace
target, 1,612,664 and 1,066,360 bytes/frame. The lower paced cap falls below
the 950 Mbps PDF2 quality floor. This change leaves transport policy intact.

The sweep sampled 60 distinct combinations, including controls, across
14–39.58 cpd, 3–8× coarse gain and 0.20–1.00 background power. The choices
balance competing scores. On seed 5 at the two paced rates (1350 / 900) the
following differences mattered.

- With 6× coarse gain and 0.50 background power, 16 cpd retained 93.84% /
  89.76% detail but gave 55.75 / 52.69 dB inset ramp Y. At 17.94 cpd these
  were 93.65% / 85.14% and 55.75 / 53.59 dB. At 24 cpd detail fell to
  91.19% / 80.42%. The panel target kept strong detail at both rates.
- At 17.94 cpd and 0.50 background power, 4× coarse gain gave 57.46 / 55.91
  dB background ramp Y. At 5.5× it reached 58.37 / 57.46. Going to 8×
  improved the ramp to 59.14 / 57.73 at the cost of inset HVS and color.
- At 17.94 cpd and 5.5×, flat allocation gave inset HVS 29.60 / 25.97.
  The 0.45 setting raised it to 30.13 / 26.25. At 900 it also retained
  0.14 dB more inset Cr than 0.50. Reducing to 0.20 gave 30.62 / 26.31
  but cost another 1.53 / 1.10 dB of background Y relative to 0.45.
- Overall, the inset gains cost background detail and some dark-ramp Y
  accuracy. At paced 900 the inset Cr score also fell slightly. The static
  test cannot establish shimmer, sustained frame pacing or DP parity.

To reproduce, save the baseline build's `libpyrowave-shared-0.dll` outside
the build tree, rebuild the PICO streamer and run the following with NumPy
and OpenCV. Repeat with seed 11. The sweep option accepts space-separated
`cpd,coarse_gain,background_power` triples.

```powershell
python tests/pico_quality_bench.py --baseline $oldDll --seed 5 --raw
python tests/pico_quality_bench.py --baseline $oldDll --seed 5
python tests/pico_quality_bench.py --baseline $oldDll --seed 5 --sweep 17.939394,5.5,1 17.939394,5.5,0.45
```

### Composition and color checks

- Per eye, a shrinking axis over 0.5 px retains the selected downsampler
  (Lanczos-3 for the profile), even in a mixed resize. Equal-size draws
  bypass both filters and skip the bounds upload. A growing axis over 0.5 px
  with no shrinking axis uses five linear samples. Catmull-Rom combines
  the inner positive pair on each axis, omits the four corners, and divides
  by the retained weight. Each coordinate is clamped half a texel inside
  sorted eye bounds. The sRGB view supplies linear light. Negative values
  are clamped before transfer. Only identity gamma with no color adjustment
  skips the power operations.
- `tests/pico_upsample_gpu.cpp` ran the original FrameRender PS and the new
  PS on 4036×3732 per eye into 5600×5176 with an sRGB SBS texture, flipped
  right eye, gamma 1 and no correction. Four ABBA runs of 64 timed stereo
  draws per shader gave median-of-run p50s of 0.37782 / 0.49907 ms. The
  paired overhead ranged from 0.11320 to 0.13050 ms. Sentinel failures fell
  from 10,352 to zero. Mean absolute green step on the stripe row rose from
  55.356 to 82.403 codes. Float output on black/white bars was finite,
  0–1.083808 before SDR target clipping. A five-sample min/max clamp removed
  the overshoot but reduced the step to 56.853 codes and cost up to 0.206 ms
  over the original. The five-tap path keeps the negative clamp.
- Packed PDF2 and single-layer presentation now subtract 128/255, multiply
  by 255/254 and invert BT.709 using 1.5748, −0.187324, −0.468124 and
  1.8556. All 256 neutral codes round-trip exactly. Primaries and the dark
  blue check stay within one code after 8-bit quantization. The shared native
  RGBA fallback is unchanged. Run `python tests/test_pico_quality.py <ALVR>`
  alongside the standard GLES checker for atlas and DFE variants.
- The unmodified six-frame inset probe passed 7/7 including the production
  atlas shader (one code maximum oracle error), PWS2 replay and all four
  320 px guards. Zero of 46,006,272 compared components changed. The Windows
  host test also compiles both downsamplers and the upsampler with warnings
  treated as errors. These are host results only.

## Offscreen RX 9070 XT results

Six encodes per arm (first excluded for p50); five warm layout 7 decode samples.
The actual D3D11 Atlas shader generated the first two public charts. The test
compared GPU reads with an independent CPU crop/box/sharpen oracle (worst **1**
8-bit code), checked all gutters, and used the production Rust planner and assembler
on a matched adapter. D3D11 created three R8 shared inputs; Vulkan encoded CDF 5/3
and decoded the reassembled byte-identical frame into a shared, packed RGBA8 image.
Decode fence time includes GPU submission and completion, not readback. These tests do
not run a live socket, SteamVR game renderer, or Android compositor.

| Virtual eye / 900 Mbps protection | Atlas GPU p50 | Encode GPU / wall p50 | Layout 7 submit-to-fence p50 | Codec bytes | IP bytes/frame |
|---|---:|---:|---:|---:|---:|
| 5120x5120 / Off | 0.763 ms | 1.440 / 2.121 ms | 0.846 ms | 1,158,928 | 1,220,840 |
| 5600x5176 / XOR4 | 0.819 ms | 1.489 / 2.207 ms | 0.864 ms | 926,932 | 997,456 |

The 90 Hz IPv4/MTU 1500 codec ceilings are 1,159,088 B/frame (Off) and 926,976
(XOR4) after the prior 20 Mbps reserve and accounting for headers/protection.
Erasing the first shard did not complete in Off and recovered byte-for-byte in
XOR4. The probe passed **7/7** arms. At the 320px guard, changing the other
three tiles independently left each held-out tile bit-identical after decode:
**46,006,272** compared samples (Y/Cb/Cr across all four targets), **0** changed.
This distinguishes cross-tile bleed from the normal quantization error of the textured
chart. An IP cap is not measured Wi-Fi payload or airtime.

Run from the repo with SteamVR not running. By default `build_pico.py` uses the
sibling `fast/`. To isolate its working tree and outputs **inside** the checkout,
set `$env:P4PW_REPO_BUILD = '1'` for the build commands. Only Git-ignored
`ws/pico-fast/` is eligible; toolchain and pinned input locations are unchanged.

```powershell
python -m pytest -q tests
python tools/pico/build_pico.py verify
python tools/pico/build_pico.py test
python tools/pico/build_pico.py build
python tools/pico/roi_probe.py --inset --frames 6
```

## Commander headset acceptance (not done by the build)

- Install only the exact matched, independently verified build. Compare Static / Light /
  Balanced / Strong against Inset at the same scene; capture the true render size and
  verify both left/right markers and upper/lower detail. Test looking straight and to
  the eight edges/corners, gaze denial, stale input, a reconnect, and 5600x5176.
- Verify `[P4PW_INSET]` actual dual-layer success, both swapchain sizes vs reported limit,
  layout7 import/cache, measured CPU and GLES GPU timings and no extra stalls. Force
  `debug.p4pw.inset_background_only=1` and reconnect for a same-bitstream fallback
  A/B; restore the property afterward. Retest the Phase B cache/async/priority A/B
  switches separately if needed.
- Measure fresh displayed frames, superseded/empty selections, decode/fence and
  eye passes, clock residency, effective display period and PWS2 loss/pacing under
  the actual Wi-Fi link. Validate binocular comfort, no visible feather halo, text,
  saturation and peripheral clarity. Neither RX results nor xrEndFrame success
  establish sustained headset performance or optical latency.

## December 7: Windows-only SteamVR restart

The user observed two post-connect restarts on `c74c038`: a stale 5120 to 4096 game render
size and a change to SteamVR Input 2.0. The old handshake sent `Restarting` and then
`StartStream`, and discovery admitted another connection to the same driver. The Dashboard
could discard its quit request on its early restart-screen return while still starting a
10-second timer that force-killed vrmonitor first. The old pending handlers also dropped
the core before asking SteamVR to exit: worker removal and the HTTP handler took two locks
in opposite order, and a stale connection state or a missed disconnect signal could stall
teardown. The old shutdown call used `VendorSpecificEvent` for quit event **704**; the
reported event **111** matches ALVR's separate property-change event, not proof that
SteamVR rejected 704. The application crash log identifies the unloaded DLL, not the
faulting function. The old Windows factory could start Tokio and install an exception
filter before rejecting Steam's watchdog-interface probe; neither is safe after DLL unload.

- A negotiated restart saves the config and client capability hints atomically, sends
  the existing `Restarting` packet and ends the handshake without `StartStream`. The
  old process rejects new or in-flight admissions. One OpenVR `RequestRestart` is
  dispatched from `RunFrame` before joins. Explicit Dashboard shutdown uses a
  cooperative close of a visible vrmonitor from the same install. After 3 seconds
  without exit, the driver logs a warning, keeps admission closed and never force-kills
  or starts a second runtime. If SteamVR does not act, confirm its restart prompt or
  use its Exit command and relaunch. The Dashboard must be updated with the driver.
- One startup/negotiation calculation covers preferences and encoder fallbacks. Explicit
  per-eye dimensions align up to 32 in Static/PDF1 and stay exact in PDF2 Inset (e.g.
  5600x5176). Scale retains the last negotiated axes at launch; an unknown headset aspect,
  new capabilities or a changed Scale may still need one negotiation restart. The
  last PICO capabilities are stored in `session.json` on the host only. The running
  native snapshot is immutable and no SteamVR render slider is read into it.
- Cleanup joins the Rust driver event worker before freeing native devices, keeps the
  driver registered through a SteamVR-owned restart, and does not keep a detached
  standby pulse or an exception callback into an unloaded DLL. Linux and the Quest
  recipe do not use the PICO Windows restart path.

**Acceptance on SteamVR 2.18.4 (not run here):** with the existing `c74c038` APK, set both
size fields and toggle Input 2.0 offline, then launch once from the Dashboard and once
from Steam. Confirm the first headset connection streams without a restart. While
streaming, change a driver-backed setting and confirm exactly one
`[P4PW_RESTART] Requesting native SteamVR restart`, no second connection to the old
process, no pairing error or force-kill, and no new Steam Application Event Log crash.
Check a manual Dashboard restart, Dashboard-linked Exit and a SteamVR-only render
resolution change. For an IP-cap-only change in PDF1/PDF2, expect a PWS2 reconnect
without a SteamVR restart. Validate those paths with SteamVR logs; the offline suite
cannot measure shutdown time or monitor-window behavior.
