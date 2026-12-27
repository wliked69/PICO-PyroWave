"""Regression checks for standalone PPXR OpenXR, modern dark UI, and lobby passthrough."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCH_LOBBY = ROOT / "patches/pico-lobby-passthrough-alvr.patch"
PATCH_PPXR = ROOT / "patches/pico-ppxr-openxr-alvr.patch"
PATCH_UI = ROOT / "patches/pico-modern-ui-alvr.patch"


def postimage(patch_path: Path, rel_path: str) -> str:
    body = patch_path.read_text(encoding="utf-8").split(f"+++ b/{rel_path}\n", 1)[1]
    return "\n".join(
        line[1:]
        for line in body.split("diff --git ", 1)[0].splitlines()
        if line.startswith((" ", "+"))
    )


def test_lobby_passthrough_enables_alpha_blend_and_frosted_hud():
    client = postimage(PATCH_LOBBY, "alvr/client_openxr/src/lib.rs")
    assert "fn frame_environment_blend_mode(" in client
    assert "showing_lobby || stream_uses_passthrough" in client
    assert "xr::EnvironmentBlendMode::ALPHA_BLEND" in client
    assert "exts.fb_passthrough = available_extensions.fb_passthrough;" in client
    assert "lobby_uses_alpha_blend_when_supported_and_switches_to_opaque_for_vr_stream" in client

    wgsl = postimage(PATCH_LOBBY, "alvr/graphics/resources/lobby_quad.wgsl")
    assert "card_mask" in wgsl
    assert "border_mask" in wgsl
    assert "hud.a + card_alpha * (1.0 - hud.a)" in wgsl


def test_ppxr_exports_openxr_loader_interface_and_manifest():
    bridge = postimage(PATCH_PPXR, "alvr/server_openvr/src/openxr_bridge.rs")
    assert "pub unsafe extern \"system\" fn xrNegotiateLoaderRuntimeInterface(" in bridge
    assert "ppxr_core_start" in bridge
    assert "ppxr_core_wait_vsync" in bridge
    assert "ppxr_core_get_snapshot" in bridge
    assert "resolve_driver_root_from_module" in bridge

    runtime_cpp = postimage(PATCH_PPXR, "alvr/server_openvr/cpp/platform/win32/OpenXRRuntime.cpp")
    for required in (
        "XR_KHR_D3D11_ENABLE_EXTENSION_NAME",
        "XR_KHR_D3D12_ENABLE_EXTENSION_NAME",
        "XR_KHR_VULKAN_ENABLE_EXTENSION_NAME",
        "XR_KHR_VULKAN_ENABLE2_EXTENSION_NAME",
        "XR_KHR_WIN32_CONVERT_PERFORMANCE_COUNTER_TIME_EXTENSION_NAME",
        "XR_EXT_EYE_GAZE_INTERACTION_EXTENSION_NAME",
        "XR_EXT_HAND_TRACKING_EXTENSION_NAME",
        "XR_FB_DISPLAY_REFRESH_RATE_EXTENSION_NAME",
        "XR_BD_CONTROLLER_INTERACTION_EXTENSION_NAME",
        "PpxrNegotiateLoaderRuntimeInterface",
        "PpxrLocateSpaces",
        "CopyToStaging",
        "NewFrameReady",
    ):
        assert required in runtime_cpp, f"missing {required} in OpenXRRuntime.cpp"

    xtask = postimage(PATCH_PPXR, "alvr/xtask/src/build.rs")
    assert "ppxr_openxr.json" in xtask
    assert "PICO-PyroWave OpenXR" in xtask

    recipe = (ROOT / "tools/ci/fetch_sources.sh").read_text(encoding="utf-8")
    assert 'runtime/third_party/openxr/include/openxr' in recipe


def test_modern_dark_ui_and_openxr_switcher():
    theme = postimage(PATCH_UI, "alvr/gui_common/src/theme.rs")
    for symbol in ("pub fn card_frame()", "pub fn subcard_frame()", "pub fn status_pill(", "pub fn primary_button("):
        assert symbol in theme

    openxr_mgr = postimage(PATCH_UI, "alvr/dashboard/src/openxr_runtime.rs")
    assert "SOFTWARE\\\\Khronos\\\\OpenXR\\\\1" in openxr_mgr
    assert "ActiveRuntime" in openxr_mgr
    assert "previous_openxr_runtime.txt" in openxr_mgr
    assert "activate_ppxr" in openxr_mgr
    assert "restore_previous" in openxr_mgr
    assert "activate_steamvr" in openxr_mgr
    assert "steamvr.vrsettings" not in openxr_mgr

    devices = postimage(PATCH_UI, "alvr/dashboard/src/dashboard/components/devices.rs")
    assert "独立 OpenXR 运行时 (PPXR)" in devices
    assert "启用 PPXR（免 SteamVR）" in devices
    assert "切回 SteamVR OpenXR" in devices
    assert "兼容性提示" in devices
    assert "反作弊" in devices

    installation = postimage(PATCH_UI, "alvr/dashboard/src/dashboard/components/installation.rs")
    assert "兼容性提示" in installation
    assert "steamvr.vrsettings" in installation

    about = postimage(PATCH_UI, "alvr/dashboard/src/dashboard/components/about.rs")
    assert "https://github.com/wliked69/PICO-PyroWave" in about
