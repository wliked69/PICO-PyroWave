"""Check the PICO-only recipe and UI wiring. Rust tests exercise the actual plans and wire."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "patches/pico-inset-toggle-alvr.patch"
GAZE = ROOT / "patches/pico-gaze-auto-diag-alvr.patch"


def postimage(path, patch=PATCH):
    diff = patch.read_text(encoding="utf-8").split(f"+++ b/alvr/{path}\n", 1)[1]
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


def test_space_pro_menu_still_sends_projection_edits_and_receives_acks():
    overlay = postimage("client_openxr/src/performance.rs")
    assert "s.geometry.inset().is_some()" in overlay
    assert "if self.swan" in overlay and "menu.with_pico_inset(stream.pico_inset)" in overlay
    core = postimage("client_core/src/lib.rs")
    assert "self.connection_context.menu_request(&request)" in core
    assert "self.connection_context.dfe_consent()" in core
    connection = postimage("client_core/src/connection.rs")
    assert ".or(request.pico_inset)" in connection
    assert "ctx.begin_video(server_ip, pws2)" in connection
    assert "*ctx.settings_ack.lock() = Some(ack)" in postimage("client_core/src/connection.rs", GAZE)


def test_gaze_tail_only_changes_pico_and_follows_the_toggle():
    recipe = (ROOT / "tools/ci/fetch_sources.sh").read_text(encoding="utf-8")
    arm = recipe.split('if [ "${P4PW_PICO:-0}" = 1 ]; then', 1)[1].split("\nfi", 1)[0]
    assert recipe.count(GAZE.name) == 1
    assert arm.index(PATCH.name) < arm.index(f'apply --binary --whitespace=error "$repo/patches/{GAZE.name}"')
    paths = [line[6:] for line in GAZE.read_text(encoding="utf-8").splitlines() if line.startswith("+++ b/")]
    assert paths and all(p.startswith("alvr/") and p.endswith(".rs") and "/packets/" not in p for p in paths)


def test_gaze_uses_negotiated_stream_not_a_menu_round_trip():
    connection = postimage("client_core/src/connection.rs", GAZE)
    assert "approved_peer" not in connection and "pending_request" not in connection
    assert "v.is_private() || v.is_link_local()" in connection
    assert "v.is_unique_local() || v.is_unicast_link_local()" in connection
    assert "private && stream.is_some()" in connection
    assert "share == Some(false)" in connection
    assert connection.count("gaze_active.store(false") == 2
    stream = postimage("client_openxr/src/stream.rs", GAZE)
    assert "pico_eye::allowed(core.dfe_consent())" in stream
    assert "GazeDelivery::Sent => Self::Active" in stream
    gate = postimage("client_openxr/src/pico_eye.rs", GAZE)
    assert 'post_permission(env, &activity, "request")' in gate
    assert 'alvr_common::error!("[P4PW_PERM]' in gate
    bridge = (ROOT / "tools/pico/java/EyePermissionBridge.java").read_text(encoding="utf-8")
    assert 'post(activity, generation, true, "com.picovr.permission.EYE_TRACKING"' in bridge


def test_gaze_diagnostics_only_expose_the_reviewed_fields():
    added = [s[1:].strip() for s in GAZE.read_text(encoding="utf-8").splitlines() if s.startswith("+")]
    assert [s for s in added if '"[P4PW_GAZE_INIT]' in s] == [
        '"[P4PW_GAZE_INIT] ext_enabled={ext_enabled} supports_prop={supports_prop} '
        'action_created={action_created} profile_suggested={profile_suggested} space_created={space_created}"'
    ]
    assert [s for s in added if s.startswith('"[P4PW_GAZE_CLIENT] state={')] == [
        '"[P4PW_GAZE_CLIENT] state={state:?} sent={sent} skipped={skipped} window_focus={window_focus} '
        'action_active={action_active} locate_flags=0x{locate_flags:x}"'
    ]
    stream = postimage("client_openxr/src/stream.rs", GAZE)
    assert "alvr_graphics::log_quest_experiment(line)" in stream
    assert "static GAZE_SUMMARY: AtomicU8" in stream
    overlay = postimage("client_openxr/src/performance.rs", GAZE)
    assert "self.pws2_cap_mbps.is_some() || self.pico_inset" in overlay
    assert overlay.count("and_then(StreamInfo::gaze_tile)") == 2
