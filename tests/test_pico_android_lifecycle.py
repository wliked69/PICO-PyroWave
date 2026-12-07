"""Cross-check the Android glue, source patch and actual APK manifest contract."""

import re
import xml.etree.ElementTree as ET

import pytest

from tools.pico import artifacts


def postimages():
    path = artifacts.REPO / "patches/pico-android-lifecycle-alvr.patch"
    result = {}
    for diff in path.read_text(encoding="utf-8").split("diff --git ")[1:]:
        header, *lines = diff.splitlines()
        filename = header.split(" b/", 1)[1]
        result[filename] = "\n".join(
            line[1:] for line in lines if line[:1] in (" ", "+") and not line.startswith("+++")
        )
    return result


def fixture_manifest(flags, *, has_code="4294967295", launch_mode="2"):
    return ET.fromstring(
        f"""
        <manifest package="{artifacts.PACKAGE}">
          <uses-permission name="com.picovr.permission.EYE_TRACKING"/>
          <uses-permission name="org.khronos.openxr.permission.OPENXR"/>
          <uses-permission name="org.khronos.openxr.permission.OPENXR_SYSTEM"/>
          <uses-permission name="android.permission.INTERNET"/>
          <queries>
            <provider authorities="{artifacts.BROKERS}"/>
            <intent><action name="org.khronos.openxr.OpenXRRuntimeService"/></intent>
            <intent><action name="org.khronos.openxr.OpenXRApiLayerService"/></intent>
          </queries>
          <application label="PICO PyroWave" hasCode="{has_code}">
            <meta-data name="pvr.app.type" value="vr"/>
            <meta-data name="pvr.sdk.version" value="OpenXR"/>
            <meta-data name="picovr.software.eye_tracking" value="1"/>
            <activity name="android.app.NativeActivity" exported="4294967295"
                      configChanges="{flags}" launchMode="{launch_mode}">
              <meta-data name="android.app.lib_name" value="alvr_client_openxr"/>
              <intent-filter>
                <action name="android.intent.action.MAIN"/>
                <category name="android.intent.category.LAUNCHER"/>
                <category name="org.khronos.openxr.intent.category.IMMERSIVE_HMD"/>
              </intent-filter>
            </activity>
          </application>
        </manifest>
        """
    )


@pytest.mark.parametrize("missing", ["smallestScreenSize", "layoutDirection", "fontScale", "touchscreen", "mcc", "mnc"])
def test_final_binary_manifest_requires_each_important_configuration_change(missing):
    complete = sum(artifacts.ACTIVITY_CONFIG.values())
    assert complete == 0x40007FFF
    artifacts.check_manifest(fixture_manifest(str(complete)))
    with pytest.raises(ValueError, match=missing):
        artifacts.check_manifest(fixture_manifest(str(complete & ~artifacts.ACTIVITY_CONFIG[missing])))


def test_pre_lifecycle_apk_mask_is_not_accepted_for_the_new_client():
    with pytest.raises(ValueError, match="smallestScreenSize"):
        artifacts.check_manifest(fixture_manifest(str(0x17F0)))
    flags = "|".join(artifacts.ACTIVITY_CONFIG)
    with pytest.raises(ValueError, match="bridge"):
        artifacts.check_manifest(fixture_manifest(flags, has_code="false"))
    with pytest.raises(ValueError, match="singleTask"):
        artifacts.check_manifest(fixture_manifest(flags, launch_mode="0"))


def test_pico_native_worker_only_starts_with_the_window_and_does_not_join_in_the_callback():
    src = postimages()["alvr/client_openxr/src/android_lifecycle.rs"]
    assert "MainEvent::InitWindow { .. }) if app.native_window().is_some()" in src
    assert "MainEvent::TerminateWindow" in src and "MainEvent::Stop" in src
    callback = src.split("app.poll_events(", 1)[1].split("let current = signals.snapshot();", 2)[0]
    assert "MainEvent::Destroy" in callback and ".join()" not in callback
    assert src.index("if worker.is_none() && current.ready()") < src.index("crate::run_openxr")
    assert src.index("thread::JoinHandle::is_finished") < src.index(".join()")
    assert "ANDROID_DESTROY_GRACE" in src and "libc::_exit(1)" in src


def test_runtime_exit_is_terminal_and_native_stop_does_not_wait_for_stream_stopped_event():
    src = postimages()["alvr/client_openxr/src/lib.rs"]
    assert "SessionEvent::Exit => break 'session_loop" in src
    assert "SessionEvent::Loss if swan => break 'session_loop" in src
    assert re.search(r"if swan \{\s+stop_pico_presentation!\(\);", src)
    stop = src.split("macro_rules! stop_pico_presentation", 1)[1].split("macro_rules! pico_frame_error", 1)[0]
    assert "suspend_pico_openxr()" in stop and "stream_context = None" in stop
    assert "pico_refresh.arm(0)" in stop and "lobby = None" in stop
    assert "ShutdownAction::Destroy => break 'session_loop" in src


def test_lobby_tracks_actual_wait_and_does_not_repeat_a_failed_end_frame_on_pico():
    src = postimages()["alvr/client_openxr/src/lib.rs"]
    assert "(loop_probe || lobby_sample).then(Instant::now)" in src
    assert "pico_lobby_timing.waited" in src and "pico_lobby_timing.draw" in src
    assert "pico_refresh.observe(should_render && xr_state.visible, period_ns)" in src
    pico_end = src.split("// A failed xrEndFrame may already have consumed this frame.", 1)[1]
    assert ".end(" not in pico_end.split("} else if let Err(err) = res", 1)[0]


def test_permission_requests_revalidate_the_activity_on_the_ui_thread_and_no_wire_edit():
    bridge = (artifacts.REPO / "tools/pico/java/EyePermissionBridge.java").read_text(encoding="utf-8")
    assert "runOnUiThread" in bridge and "foreground(generation, eye)" in bridge
    assert "isFinishing()" in bridge and "isDestroyed()" in bridge and "hasWindowFocus()" in bridge
    assert all(name.startswith((
        "alvr/client_openxr/", "alvr/client_core/", "alvr/graphics/", "alvr/system_info/",
    )) for name in postimages())
