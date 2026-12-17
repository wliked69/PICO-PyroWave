# PICO Space Pro NativeActivity lifecycle — December 7, 2026

Changes here are client-side only. No Android deployment, SteamVR process, or device
validation was run. The deployed `77d807a` Windows streamer, packet schema and
PDF1/PDF2/PWS2 geometry are unchanged.

## Findings in the c74c038 baseline

| Site in reconstructed ALVR | Confirmed from code or APK, not inferred from timing |
| --- | --- |
| `client_openxr/src/lib.rs:251–258,358–369,1263–1294` | The worker could initialize the Android loader, EGL and OpenXR before window creation. `Destroy` did not tell it to stop, then waited on it. |
| `client_openxr/src/lib.rs:674–710` | `STOPPING` joined network work synchronously and left the stream alive. `EXITING` and `LOSS_PENDING` broke only the inner loop and immediately attempted to create another session. |
| `client_core/src/lib.rs:184–197`, `client_core/src/connection.rs:722–752` | The network waits released one lock before parking on an unrelated mutex without a latched predicate. An early disconnect could be lost. The audio-device constructors could also return after network threads had already been spawned. |
| `graphics/src/lib.rs:352–364,426–445`, `system_info/src/android.rs:146–194` | The app-owned EGL pbuffer and optional shared context had no matching cleanup. Wi-Fi teardown created and released a new lock, not the acquired lock. |
| `client_openxr/src/lib.rs:927–933,1082–1094,1221–1232`, `lobby.rs:94–102,182–214`, `performance.rs:512–520`, `stream.rs:943–951` | Runtime state errors could panic, a failed frame submission could be tried again within one PICO frame, and image waits were unbounded. |
| `client_openxr/Cargo.toml:89–100` and old binary manifest | The old mask was **0x17f0**: `smallestScreenSize`, `layoutDirection`, `fontScale`, `touchscreen`, `mcc` and `mnc` (among others) were missing. NativeActivity, `singleTask`, the native library name, `hasCode=true`, immersive intent and PICO metadata were already correct. The new mask is **0x40007fff**. |

The observed `NO_SURFACE`, session pause and zram cache show a background transition,
not a confirmed Android `Destroy`, Activity recreation or app zombie. Cached processes
are normal. The old failures are possible on the paths above; the supplied trace does
not prove which path caused a particular failed icon tap.

## Changes and guarantees

- Android starts the PICO worker only with both `Resume` and a live `InitWindow`.
  Window callbacks signal state and return; no GPU or network joins inside callbacks.
  A short Pause (including a permission overlay) does not itself destroy a stream.
  A real Stop, window generation change or OpenXR STOPPING cancels networking and
  joins/releases the old stream, overlay and lobby. New READY re-arms refresh
  observation. Network resumes only after the old workers acknowledge their stop;
  late decoder/config/Haptics events from the old stream cannot start the new one.
- `EXITING`, PICO session loss and instance loss are terminal. On Android Destroy,
  a running worker requests XR exit once and waits up to 350 ms for STOPPING;
  xrEndSession is called only for STOPPING. Otherwise the owner thread destroys
  the session (which OpenXR permits in any session state). An idle worker wakes
  immediately. No new xrWaitFrame is started while the Activity is retiring.
- Clean same-process re-entry uses the packaged Khronos 1.1.54 loader with a
  process-stable **Application** JNI reference; instance creation still gets the
  current **Activity** reference. `android-activity 0.6.0` releases `ndk_context`
  after `android_main` returns, so the XR, input, decoder, overlay and network
  workers are gone first. The network worker also releases the actual Wi-Fi lock on
  suspend. EGL unbinds and destroys the app-owned resources; wgpu
  still owns the primary context/display. Private or link-local PWS2 streams arm gaze
  automatically. Eye reads require Android permission, a resumed Activity and XR focus.
  Only the dialog also requires Android window focus. Queued dialogs verify the Activity
  generation on the UI thread; there is at most one eye prompt per Activity.
  The microphone prompt is deferred until a focused submitted frame.
- Retry transient loader/session startup failures boundedly. Do not detach a hung
  vendor call and return an invalid Activity context to Android. A 4 s Destroy
  watchdog or an 8 s no-progress watchdog after the initial/renewed foreground
  window resets **only this app process** as a last resort. A loader still reporting
  an active instance after a prior Activity can also request one clean-process
  retry on the user's next tap. Normal Home, Stop or Destroy does not kill the
  process. Recovery never launches a new copy automatically.
- PICO eye and overlay buffers have a 2 ms image wait per swapchain. The pinned
  openxrs wrapper hides positive `XR_TIMEOUT_EXPIRED`; the bounded path checks it
  explicitly, then retries the same acquired image without writing or releasing
  it until it is ready. The stream may reuse only previously released images with
  matching poses; the optional inset remains separately degradable. Each PICO
  frame has at most one xrEndFrame attempt.

## Lobby cadence and acceptance

The old 100 ms sleep was reached only when the session wasn't running. It could
delay READY handling, but there was no active-lobby 10 FPS limiter. The 500 ms
overlay update timer sets text redraw frequency, not XR submission frequency.
`FPS=10/90` alone does not distinguish runtime pacing, skipped frames and stalls in
image acquisition/submission. New `[P4PW_LIFE] lobby` lines report wait/submit
FPS, empty frames, image timeouts, predicted period, and wait, image, lobby,
overlay and end timings. Track them alongside PxrMetric and the Android/XR state.
The lobby waits at most 12 ms between inactive PICO event polls, with no extra
sleep between active frames. Only presentable samples with plausible display
periods can advertise a refresh rate; a 100 ms background slot is not a 10 Hz mode.

On the Space Pro, repeat cold launch, Home → icon, taking off and putting on the
headset, explicit system exit, and same-process relaunch. Include quick successive
window replacements, denial and grant of gaze permission, Static, PDF1 and PDF2
with the current streamer, and microphone denial. Check for STOPPING → READY,
one worker per Activity, fresh image submission after resume, no stale gaze prompt,
and no watchdog during normal use. A watchdog reset or low submit FPS still
requires matching Android, XR and per-stage telemetry to locate the failing call.
