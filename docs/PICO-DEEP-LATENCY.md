# Space Pro PDF2 latency audit

December 25, 2026. Baseline `550b1efd4cf0`. The only product change is the last
PICO ALVR patch. The stream still negotiates 2200 Mbps at 90 Hz, PDF2 CDF 5/3
4:4:4 at 4928 × 4160. No changes to the atlas, guard, quantizer, colour matrix,
resampling, sharpening, controller calibration, Chinese UI or Quest recipe.
The reported PICO Connect difference is perceptual. We have no synchronized
PICO Connect trace, through-lens comparison or optical measurement.

## What the live sample establishes

The owner recorded 68–69 complete sends and 21–22 deadline drops per second,
with almost no queue replacements and no would-block retries. The encoder
delivered about 90 frames per second. Dividing a second by 69 includes time
spent on unsuccessful frames. It does not give the wall time of one good send.
The 192,154,612 IP bytes in 1001 ms are 1535.7 Mbps. The cap and the measured
throughput describe different things.

The previous Windows benchmark used uniform groups. In a single noisy synthetic
chart encoded by the RX 9070 XT, **all 150,569 subblocks had a nonzero width
code**, with 4,323 distinct codes across 10,391 blocks. The old fast path only
handled code zero. The sender walked every group before the first send. The
receiver did the same walk after the last shard, at a point where the next
decode depended on its result.

## Packet checks and ownership

* Both `packet_plan` and `FrameAssemblerV2::push_with_clock` reach
  `alvr/packets/src/pws2.rs::critical`. For base widths 0 and 1 a table maps
  four consecutive groups into four byte lanes per plane. The parser ORs the
  planes and counts occupied coefficients. SSSE3 with POPCNT and AArch64 NEON
  use the same 512 masks. Two checked 16-byte loads stay inside the current
  block. Absent lanes map to zero. For widths through eight, a checked and
  masked little-endian word can replace the per-byte loop. Wider groups, short
  tails, code zero and unsupported CPUs retain scalar handling.
* The parser still requires a nonzero ballot, full subheaders, every magnitude
  plane and exactly the aligned length including packed sign bits. Epoch,
  geometry, crop, codec, dimensions, sequence, duplicate block detection, block
  count, FEC spans and charges, size and deadlines remain enforced. The receiver
  checks shard and whole-frame CRC32C before admitting the frame. There is no
  trusted-encoder shortcut.
* Tests compare the scalar and detected implementations to an independent
  decoder over all 65,536 codes, each shuffle lane, wide groups, truncated
  headers, unaligned tails and excess words. A PDF2 receiver test recomputes
  both CRCs and rejects a short and an oversized mixed-width block. The same
  optimized AArch64 kernel ran under instruction emulation on every real block,
  plus five truncated inputs per block. This checks results only.
* `DfeSend` still copies out of the encoder's borrowed scratch before returning.
  A one-slot reverse channel returns an empty vector after the synchronous UDP
  path and all outstanding worker calls have finished, including failed sends.
  It never carries a queued frame. Empty or full channels cannot block. A new
  connection gets its own channel. The producer rewrites the entire prefix,
  length and payload. Ordered transports do not reuse the allocation.

## Windows measurements

Release-mode Rust, IPv4 loopback, MTU 1500, protection Off, 8 MiB send buffer,
1472-byte segments, 43 per full send, 44 sends per full frame. The single
2,643,620-byte codec output was wrapped in 48 bytes of PDF2 metadata, split
into 1,857 shards and charged as 2,784,800 IP bytes. At exactly 90 Hz this
would be 1903.406 Mbps of codec bytes and 2005.056 Mbps at IP. The existing
20 Mbps reserve and 92% encoder allocation remain unchanged.

Each row below gives the two arms of a mirrored sweep, 128 arrivals per arm
on an absolute 90 Hz grid. The receiver checked CRCs, sequence and unique shard
indices concurrently. Wall p50 / p95 covers successful calls from sender entry
through drain. Partial prefixes of expired frames still cost time and bytes.

| Path | Sent / drops | Wall p50 ms | Wall p95 ms |
| --- | --- | --- | --- |
| Original, adaptive | 102/26 · 103/25 | 12.895 · 12.776 | 13.342 · 13.494 |
| Mixed widths, adaptive | 128/0 · 128/0 | 9.268 · 9.335 | 9.490 · 9.507 |
| Mixed widths, force two workers | 128/0 · 128/0 | 9.340 · 9.307 | 9.516 · 9.491 |
| Mixed widths, force inline | 124/4 · 123/5 | 11.055 · 11.147 | 12.290 · 12.539 |
| Two OVERLAPPED slots, connected WSASend | 111/17 · 128/0 | 11.531 · 11.032 | 12.944 · 12.152 |
| Two OVERLAPPED slots, WSASendTo | 108/20 · 115/13 | 11.539 · 11.268 | 12.788 · 12.502 |

The Windows socket experiments use two owned buffers with completion checks
before reuse. No call returned WSA_IO_PENDING. Worker dispatch to start cost
11.0–11.6 µs p50 and the calls took 265–276 µs p50 in adaptive mode. The first
two inline calls exceeded the 158 µs trigger. This can happen on loopback
without Ethernet PAUSE. The shared socket and wakeups did not erase the gain
from overlapping calls. No tracing here localizes an AFD lock. Windows
[hardware USO excludes loopback](https://learn.microsoft.com/en-us/windows-hardware/drivers/network/udp-segmentation-offload-uso-).
The owner's 1.48 ms raw socket enqueue measurement on the physical path excludes
codec inspection, serialization, pacing and actual delivery.

The isolated plan p50 went from 3.957 / 4.416 ms to 0.503 / 0.524 ms. Time to
the first send fell from 4.335 / 4.215 to 0.742 / 0.807 ms, including about
0.19 ms for the frame CRC. Age at sender entry fell from 5.04 / 5.38 ms to
under one microsecond in the grid replay. These are overlapping intervals.
The release test on the resulting source delivered 237,696 distinct datagrams,
128/128 frames, 9.189 / 9.421 / 11.138 ms p50 / p95 / max. One maximum was
above the 11.111 ms period. The synthetic control passed 32/32.

An independent producer then ran the packing helper and the actual latest
slot with a concurrent sender. Two 240-frame arms per configuration used the
same frame. With scalar validation and fresh allocations, 204 and 206 frames
finished and 36 and 34 expired. Fast validation delivered 240/240 in all four
arms. With fresh allocations, pack through enqueue p50 was 0.532 / 0.465 ms.
Returning the vector cut that to 0.113 / 0.110 ms, with 238 / 239 reuses.
Each reuse arm delivered 445,680 shards with zero queue drops and retries.
Successful sender wall p50 was 9.151 / 9.148 ms, p95 9.358 / 9.305 ms.
Queue age p50 was 11.9 / 12.0 µs. This replay excludes SteamVR and GPU work.

### Producer through receiver under concurrent host load

A separate Windows harness joined the actual packing helper, replacement slot,
adaptive sender, UDP loopback and client FrameAssemblerV2 with tracing omitted.
It compared every completed codec payload with the GPU output and independently
checked shard CRC and uniqueness. A forced scalar, fresh-allocation control and
the new defaults ran in ABBA order. Each arm scheduled 270 warmup frames and
900 measured frames. VR processes were present. Load varied across arms.

| Arm | Sent / sender expired / queue replaced, all 1170 | Sender p50 / p95 ms, all successful | Validated in 10 s window by sequence | Scheduled start to verified p50 / p95 ms | Final push p50 ms |
| --- | --- | --- | --- | --- | --- |
| Scalar A1 | 896 / 272 / 2 | 12.997 / 13.524 | 693 / 900 | 23.508 / 26.523 | 4.559 |
| Fast B1 | 1169 / 0 / 1 | 9.432 / 9.801 | 890 / 900 | 10.580 / 14.873 | 0.878 |
| Fast B2 | 1149 / 0 / 21 | 9.411 / 9.678 | 878 / 900 | 10.509 / 31.185 | 0.866 |
| Scalar A2 | 858 / 259 / 53 | 13.190 / 13.756 | 604 / 900 | 72.323 / 120.773 | 5.972 |

No payload mismatches, invalid shards, conflicts or duplicates. Receiver
expiry counts across all 1170 inputs were 2, 6, 1 and 43. A later completed
sequence can retire incomplete frames too. The grid clock includes a delayed
producer, socket backlog and time waiting for the receiving thread. In B2 a
single pack-to-queue sample took 67.3 ms. Largest grid-to-verified times in
B1 and B2 were 110.2 and 89.2 ms. Sender deadlines start at enqueue, and the
receiver's 22.222 ms limit starts at the first shard processed. Neither bounds
time since the original scheduled start. Keep those outliers in the result.
The controlled short replays isolate the parser better. Even zero send expiry
does not guarantee 90 validated, decoded or displayed frames per second.

### Socket-only control

An independent C++ loopback test sent 96 frames per arm, mirrored the order
and drained all 178,272 datagrams in each arm. It omitted planning and pacing.
Each cell gives frame wall p50 / p95 in ms.

| API | First pass | Reverse pass |
| --- | --- | --- |
| sendto | 12.063 / 13.241 | 10.945 / 12.261 |
| OVERLAPPED WSASendTo | 11.090 / 13.042 | 10.734 / 11.671 |
| Connected OVERLAPPED WSASend | 10.944 / 12.091 | 10.692 / 11.869 |

Both OVERLAPPED variants completed inline throughout. See Microsoft's
[completion rules](https://learn.microsoft.com/en-us/windows/win32/api/winsock2/nf-winsock2-wsasend).
Keep the existing adaptive workers on the strength of the paced results.

### RX 9070 XT interop control

These are the recovered pre-interruption host measurements, reprocessed from
the original samples. Both runs used a synthetic textured 5600 × 5176 source,
the inset atlas, three R8 planes, 2,643,696-byte budget and a 90 Hz grid.
Discard the first 12 of 108 samples. The saved baseline stream matches the
sender input byte for byte. The probe excludes SteamVR composition. Its C++
handoff approximates ownership transfer and excludes the Rust queue.

| Interval, p50 / p95 ms | Event and copy | Experimental direct packetization |
| --- | --- | --- |
| Atlas GPU | 0.6276 / 0.6713 | 0.6474 / 0.6718 |
| Signal to event | 0.6814 / 0.9319 | 0.7216 / 0.9328 |
| Atlas start to event | 0.8066 / 1.0455 | 0.8553 / 1.0871 |
| Vulkan submit | 0.1820 / 0.2010 | 0.1935 / 0.2489 |
| Encode GPU | 1.1654 / 1.5041 | 1.1778 / 1.5035 |
| Wait and packet count | 1.4191 / 1.7540 | 1.4432 / 1.7312 |
| Packetize | 0.4315 / 0.4788 | 0.6687 / 0.7380 |
| Handoff | 0.3176 / 0.3712 | 0.0000 / 0.0001 |
| Packetize through handoff | 0.7513 / 0.8337 | 0.6688 / 0.7380 |
| Atlas through handoff | 3.1820 / 3.6447 | 3.2019 / 3.5743 |

The intervals overlap. Writing directly into a fresh allocation moved work
into packetization and failed to improve the full median. Reject that variant.
The patch keeps the GPU and C++ path unchanged. Its destination
reuse benefit is measured by the Rust producer experiment above.

## Timing and decisions by stage

| Stage | Observation and decision |
| --- | --- |
| Tracking and game | Three polls per period give a nominal 3.704 ms spacing. PICO locates current and future head and grip poses to estimate velocity. The wire timestamp is poll time. The client predicts the head to the capped rolling latency and controllers to the capped latency minus the SteamVR allowance. Invalid pose components may reuse the previous good values. Pose history is a timestamp lookup. There is no extra fixed smoothing queue here. 271 gaze sends/s does not establish controller delivery. |
| Virtual vsync | Direct mode calls `WaitForVSync` from `PostPresent`. Pacing sleeps to the next virtual tick with optional delay, headroom and spin. The earlier [game-stage observation](LATENCY.md#the-game-stage-has-two-modes-in-the-test-scene-october-8) was made at 120/207 Hz. A one-period difference would be 11.111 ms at 90 Hz. It has not been established in this game. Keep pacing and the default offsets. |
| SteamVR texture to encoder | The keyed mutex protects the game's shared input. `WaitForEncode` gates plane reuse. `CopyToStaging` draws the frame, including the inset atlas. The live GPU timestamps were 1.04 ms compose and 0.51 ms conversion. Timestamp reads use DONOTFLUSH. The encoder wakes on the completed CPU handoff. |
| D3D11 → Vulkan | `WaitForPlanes` signals an ID3D11Fence, flushes, registers an [event](https://learn.microsoft.com/en-us/windows/win32/api/d3d11_3/nf-d3d11_3-id3d11fence-seteventoncompletion) and waits. The 250 ms slice is for failure detection. There is no Sleep(1) poll. The live 2.50 ms fence includes outstanding GPU work and scheduling. The 0.95 ms difference of medians cannot isolate synchronization cost. Preserve value, removal and timeout checks plus external queue-family transfers. A GPU semaphore would still depend on render completion. |
| Vulkan and packetization | Live submit 0.16 ms, wait/readback 1.22 ms, packetize 0.32 ms, handoff 0.30 ms. `compute_num_packets` observes the queued fence. Packetization inspects mapped metadata and copies nonempty blocks. Keep the complete-frame and byte-budget checks. Reuse only the Rust destination. |
| Admission and pacing | `send_video_nal` stamps `enqueued` after packetization, copy and metadata checks at latest-slot replacement. Deadline is enqueue + 22.222 ms. `max(now,due,earliest) + remaining service` must fit before and after the wait. Slow calls switch on two workers after two qualifying samples at ¾ of the batch interval. Submit reuses at most two buffers. Drain completes both before return. |
| Link | Service at 2450 Mbps is 9.093 ms, with 210.612 µs per full batch. The half-gap is 105.306 µs and schedule debt is capped at two intervals behind dispatch. Increasing the 1.35 scale hits the existing rate ceiling. Assuming untagged Ethernet and 38 additional bytes per packet, serialization alone is about 9.137 ms at 2.5 Gbps before Wi-Fi. Bursting cannot save 3–6 ms of wire time. Retain the rate and deadline. |
| UDP reception | `recvmmsg` uses up to 64 datagrams with MSG_WAITFORONE. Verified bytes advance past the PDF prefix without a payload shift. Windows ABBA, 96 replays per arm, all packets in memory. Last-shard p50 was 4.373 / 4.207 ms scalar and 0.777 / 0.786 ms optimized. Full assembly took 5.125 / 4.944 and 1.510 / 1.508 ms respectively. ARM timing is open. |
| Decoder preamble | One latest slot wakes one worker. It clears, pushes one complete codec packet, protects output leases and records commands. Native code visits 10,391 blocks here and uploads payload and offsets. Extracted Windows CPU replay with 256 measured frames per arm gave 0.106–0.138 ms p50 for clear and push. A contiguous-copy prototype gave 0.147–0.152 ms. Reject it. A separate host memory copy was about 0.09–0.10 ms. None of these measures Adreno queue submission. |
| GPU decode | The PICO priority override requests LOW, subject to driver support. 1.845 Gpixel/s exceeds the generic 4:4:4 threshold of 1.5 Gpixel/s. No headset comparison isolates contention. Keep LOW and verify actual application with Q3PW_PRIORITY. Both Rust and native gates exclude PICO and 4:4:4 from the Haar prerecord experiment. Layout 7 remains intact. |
| Selection | After xrWaitFrame and xrBeginFrame, an idle decoder gets zero packet grace. An active decoder can consume up to 4 ms. A pending eye copy prevents selection. The new Inset default uses the existing one-worker condition variable with the same deadline, mutex predicate, lease and geometry checks. A notification cannot substitute for GPU completion. PWS2 continues to exclude pre-wait polling. |
| Eye copy and panel | At 15,335,424 output pixels, the reported dual pass was 1.821 ms GPU and 0.159 ms CPU. Cached EGL import and async GL fence plus flush remain. glFinish protects fallback, failure or cleanup. Keep native ready and release descriptors disabled. PDF2 submits runtime predicted display time and the selected frame's pose. A repeat retains the released projection. Compositor scheduling, scanout, thermals and photon time are unmeasured. |

## Interpreting the client

`empty` counts the start of an episode. A publish after that first empty poll
sets the late bit. `late_taken` can increment in the same period or the next.
The late histogram measures empty-to-publication and the margin histogram
measures publication-to-take. Thus 55/70 late takes and 54 empty episodes
neither count missed panel deadlines nor imply 54 four-millisecond waits.
The counters may straddle log windows. A successful acquire, eye draw and
release are still needed after selection.

On Windows, the production slot was published 0.2–3.6 ms into a 4 ms budget,
192 trials per arm. Producer timestamp immediately before publish to consumer
take p50 / p95 was 240/489 and 264/500 µs for 50 µs sleeps, 13/19 and
13/30 µs for the event. All 768 took a frame. Windows timer rounding does
not predict Android timer rounding. Test both modes under game load.

The old client controller was explicitly Quest-only. The new PDF2 path is
**opt-in**. It accepts effective periods 11.00–11.25 ms, requires 30 consecutive
publications spaced 0.5–1.5 periods apart, and requires 24 errors within 1 ms
of the median. Errors wrap relative to the target. Statistics deliver at most
one correction within two periods. The existing server gain of 0.5 and 150 µs
deadband give at most 250 µs movement per window with the new ±500 µs input
limit. The decode gate remains off. In a 90 Hz simulation using the actual
client and server functions with ±140 µs deterministic jitter, +2 and +3 ms
initial offsets came within 150 µs of −1.5 ms in 4.67 and 6.00 seconds,
ending at −1.375 ms. A −4 ms initial offset ended at −1.625 ms.
With a simulated clock slip of +1 or −1 µs per frame, the final phases were
−1.366 and −1.635 ms after 10 s. This assumes a one-to-one response. It cannot
establish a reduction in motion-to-photon time.

## A/B controls and field checks

| Control | Scope |
| --- | --- |
| `ALVR_PWS2_SCALAR=1` | Force the original scalar reductions. Read once per process. |
| `ALVR_PWS2_REUSE=0` | Disable returning empty packet storage on the next connection. |
| `ALVR_PWS2_TIMING=1` | Report mean queue age and plan time for planned frames, mean wall through drain for completed sends, maxima and denominators. The overlap line includes triggering call and threshold. |
| `debug.q3pw.frame_wait_event=0` | Restore polling for PDF2. One forces notification, unset defaults to notification only on Space Pro Inset. Reconnect after changes. |
| `debug.q3pw.phase_lock=1` | Enable the client experiment. Leave the separate server queue heuristic `ALVR_PHASE_LOCK` unset. Target defaults to −1500 µs, clamped to −2000…−1000 via `debug.q3pw.phase_target_us`. |
| `debug.q3pw.decode_priority=default` | Compare normal scheduling with the PICO LOW request separately. |
| `debug.q3pw.frame_trace=1` | Add PWS2 arrival, verification, preamble and actual Inset release markers to the bounded trace. |

The Windows release test `windows_gso_real_pdf2_90hz_2200_mbps` runs explicitly
with `--ignored --nocapture --test-threads=1` in `alvr_server_core`. Set
`P4PW_BENCH_WAVE` to a private one-frame GPU output filling 1,857 shards.
Keep timing runs separate from other builds and tests.

In the trace, F is the first shard and V the shard completing assembly. V.a
reports verification µs and V.b recovered shards. A is validated delivery,
P queue entry, S worker start and L native decode call entry. L.a is command
recording to just before vkQueueSubmit and L.b the native wait in µs.
`L − V + L.a` estimates the preamble with native slot selection outside the
recording timer. D and U retain their original boundaries. Compare U with W
on the same monotonic clock. J and I bracket swapchain acquisition. H has the
fresh pose timestamp only after a successful release and zero for a repeat.
Use N to check end-frame success. Repeated pose timestamps can alias, so keep
order and time when matching records.

Repeat with the same game scene, cap, effective period and radio, alternating
one control at a time. Check queue age, losses, receiver expiry, publication,
selection, releases, frame times and clocks together. If losses persist with
low sender age, sample switch pause counters and AP queueing, retries and
airtime before changing settings. Compare PICO Connect under matched load and
use at least 50 paired optical events at 240 fps or faster.
