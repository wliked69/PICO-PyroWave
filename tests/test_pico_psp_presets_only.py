"""Regression guards for the pure PICO Space Pro 1300 Mbps presets and streamlined Windows UI."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "patches/pico-psp-presets-only-alvr.patch"


def postimage(rel_path: str) -> str:
    marker = f"+++ b/{rel_path}\n"
    text = PATCH.read_text(encoding="utf-8")
    assert marker in text, f"{rel_path} missing from {PATCH.name}"
    body = text.split(marker, 1)[1].split("\ndiff --git ", 1)[0]
    return "\n".join(line[1:] for line in body.splitlines() if line.startswith((" ", "+")))


def test_psp_presets_only_tail_patch_is_wired_for_pico_only():
    recipe = (ROOT / "tools/ci/fetch_sources.sh").read_text(encoding="utf-8")
    pico = recipe.split('if [ "${P4PW_PICO:-0}" = 1 ]; then', 1)[1].split("\nfi", 1)[0]
    assert recipe.count(PATCH.name) == 2
    assert pico.count(PATCH.name) == 2


def test_presets_are_pure_psp_1300_mbps_and_non_psp_ui_removed():
    beta = postimage("alvr/session/src/beta.rs")
    assert "pub const PICO_DEFAULT_BITRATE_MBPS: u64 = 1300;" in beta
    assert "pub const RECOMMENDED_PROFILE: &str = PICO_WIFI_INSET;" in beta
    assert "Quest 3 Quality" not in beta
    assert "Quest 3 Godlike" not in beta

    schema = postimage("alvr/dashboard/src/dashboard/components/settings_controls/presets/builtin_schema.rs")
    assert "quest_colour_schema" not in schema
    assert "2064x2208" not in schema
    assert "quest3_240hz_display_scaling" not in schema
    assert "[72, 90]" in schema

    settings_ui = postimage("alvr/dashboard/src/dashboard/components/settings.rs")
    assert "quest_colour_preset" not in settings_ui
    assert "hand_tracking_interaction_preset" not in settings_ui

    devices_ui = postimage("alvr/dashboard/src/dashboard/components/devices.rs")
    assert "wired_client_section" not in devices_ui

    settings_rs = postimage("alvr/session/src/settings.rs")
    for hidden_field in (
        "pub quest3_240hz_display_scaling: bool",
        "pub quest3_max_gpu_clock: bool",
        "pub quest_color_space: bool",
        "pub wired_video_connections: u32",
        "pub wired_client_type: ClientFlavor",
        "pub wired_client_autolaunch: bool",
        "pub eye_tracking_fb: bool",
        "pub body_tracking_fb: Switch<BodyTrackingFBConfig>",
    ):
        assert hidden_field in settings_rs
    assert "ConstantMbps: crate::beta::PICO_DEFAULT_BITRATE_MBPS" in settings_rs
