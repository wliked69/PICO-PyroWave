# PICO Space Pro — Phase B

This is a matched PICO client/server pair; do not mix A and B binaries. The offline tests exercise
the code and packet/geometry contracts, not an OpenXR runtime, panel, access point or human observer.

| Mode (90 Hz requested) | Transport | Gaze / image |
|---|---|---|
| Static 700 / 600 Mbps | Legacy Wi-Fi UDP; target codec rate | No gaze, 4:4:4 / 4:2:0 |
| DFE 500 / **650** / 800 Mbps | PWS2, **IP wire cap** | Full BT.709 4:4:4, CDF 5/3, Light, 2048 × 2048 expanded per eye |

A fresh install still defaults to static 700. On the same trusted private LAN, pair the two ends
and explicitly apply a DFE profile in the **headset** settings menu. Choosing the server preset
alone is not consent to gaze transmission. No eye extension, unsupported hardware, permission
denial/revocation or a background session must not prevent video. Reselecting a preset never
loops the permission dialog. After denial, permission can be granted in Android's app settings.

## What travels

* The action and suggested binding are created **before** attaching the action set; its space is
  created **after** attachment. Eye rays are obtained in VIEW only with valid, tracked orientation.
  A direction is not a point at IPD depth. On the PC it is rotated into each eye, projected with
  that eye's FOV and mirrored in right X exactly once.
* Reliable control carries views/geometry and acknowledgement on configuration changes. Optional
  samples ride tracking; a missing sample holds for up to two 90 Hz periods then returns smoothly
  to the straight-ahead projection by about 100 ms. No forward prediction. Permission, focus and
  consent are checked locally; telemetry contains only state, counts and time buckets.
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
  The receiver accepts only the negotiated peer (UDP source 9949, destination 9948), retains at
  most 3 pending frames / 4 MiB and rejects late (~22.22 ms), conflicting, malformed or stale data.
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
The Rust command reconstructs the two pinned PICO tails and runs 14 host packages, including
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

## Later on-device acceptance (not executed here)

1. Get the wearer's consent and an unused PC/headset. Use an isolated test system with a rollback
   plan; do not change existing SteamVR/PICO Connect driver registrations. Check the exact artifact
   hashes, independent app ID, actual 90 Hz period (~11.11 ms), a **fresh decoded frame** on both eyes,
   controller input, color/range and the 700/600 static references.
2. Test no consent, deny, grant, revoke, focus loss, pause and resume; no repeat dialogs, no gaze
   uplink while unauthorized, and usable static fallback. Verify nine-point gaze, head-only and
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
