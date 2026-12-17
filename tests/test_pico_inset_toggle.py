"""Check the PICO-only recipe and UI wiring. Rust tests exercise the actual plans and wire."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "patches/pico-inset-toggle-alvr.patch"


def postimage(path):
    diff = PATCH.read_text(encoding="utf-8").split(f"+++ b/alvr/{path}\n", 1)[1]
    lines = diff.split("diff --git ", 1)[0].splitlines()
    return "\n".join(line[1:] for line in lines if line[:1] in {" ", "+"})


def test_inset_toggle_is_a_pico_only_tail_patch():
    recipe = (ROOT / "tools/ci/fetch_sources.sh").read_text(encoding="utf-8")
    arm = recipe.split('if [ "${P4PW_PICO:-0}" = 1 ]; then', 1)[1].split("\nfi", 1)[0]
    assert recipe.count(PATCH.name) == 1
    assert arm.index("pico-android-lifecycle-alvr.patch") < arm.index(PATCH.name)
    assert f'apply --binary --whitespace=error "$repo/patches/{PATCH.name}"' in arm
    targets = [line[6:] for line in PATCH.read_text(encoding="utf-8").splitlines()
               if line.startswith("+++ b/")]
    assert targets and all(path.startswith("alvr/") and path.endswith(".rs") for path in targets)


def test_presets_and_advanced_use_one_transaction_not_a_profile():
    dashboard = postimage("dashboard/src/dashboard/components/settings.rs")
    assert dashboard.index("streaming_profile_preset.ui") < dashboard.index("pico_inset_row(ui,")
    assert dashboard.index("pico_inset_row(ui,") < dashboard.index("stream_resolution_preset.ui")
    assert "path_value_pairs = inset_edits(session, on)" in dashboard
    assert "path_value_pairs = advanced_edit(session, response)" in dashboard
    assert "return inset_edits(session, edit.value == true)" in dashboard
    assert "beta::pico_inset_assignments(" in dashboard
    assert "beta::pico_inset_assignments(" in postimage("session/src/headset_settings.rs")


def test_space_pro_menu_drives_existing_foreground_eye_permission_bridge():
    overlay = postimage("client_openxr/src/performance.rs")
    assert "s.geometry.inset().is_some()" in overlay
    assert "if self.swan" in overlay and "menu.with_pico_inset(stream.pico_inset)" in overlay
    core = postimage("client_core/src/lib.rs")
    assert "self.connection_context.menu_request(&request)" in core
    assert "self.connection_context.dfe_consent()" in core
    connection = postimage("client_core/src/connection.rs")
    assert ".or(request.pico_inset)" in connection
    assert "ctx.menu_ack(server_ip, ack)" in connection
    assert "ctx.begin_video(server_ip, pws2)" in connection
    base = (PATCH.parent / "pico-space-pro-alvr.patch").read_text(encoding="utf-8")
    lifecycle = (PATCH.parent / "pico-android-lifecycle-alvr.patch").read_text(encoding="utf-8")
    assert "pico_eye::allowed(core_ctx.dfe_consent())" in base
    assert 'post_permission(env, &activity, "request")' in lifecycle
    bridge = (ROOT / "tools/pico/java/EyePermissionBridge.java").read_text(encoding="utf-8")
    assert 'post(activity, generation, true, "com.picovr.permission.EYE_TRACKING"' in bridge
