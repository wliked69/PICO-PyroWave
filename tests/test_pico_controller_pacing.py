"""PICO recipe and integration checks. build_pico.py test exercises the Rust and C++ policies."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "patches/pico-controller-pacing-alvr.patch"


def postimage(path):
    body = PATCH.read_text(encoding="utf-8").split(f"+++ b/alvr/{path}\n", 1)[1]
    return "\n".join(line[1:] for line in body.split("diff --git ", 1)[0].splitlines()
                     if line.startswith((" ", "+")))


def test_checked_controller_gso_quality_ui_and_latency_patches_finish_the_pico_alvr_chain():
    recipe = (ROOT / "tools/ci/fetch_sources.sh").read_text(encoding="utf-8")
    arm = recipe.split('if [ "${P4PW_PICO:-0}" = 1 ]; then', 1)[1].split("\nfi", 1)[0]
    applies = [line.strip() for line in arm.splitlines() if " apply " in line]
    tails = (PATCH.name, "pico-udp-gso-alvr.patch", "pico-quality-alvr.patch",
             "pico-zh-cn-ui-alvr.patch", "pico-low-latency-alvr.patch", "pico-deep-latency-alvr.patch",
             "pico-streaming-verify-alvr.patch", "pico-pws2-pool-phase-alvr.patch",
             "pico-pdf2-nonroot-alvr.patch", "pico-latency-display-alvr.patch",
             "pico-pc-encode-fast-alvr.patch", "pico-psp-presets-only-alvr.patch",
             "pico-lobby-passthrough-alvr.patch", "pico-ppxr-openxr-alvr.patch",
             "pico-modern-ui-alvr.patch", "pico-perf-deep-alvr.patch",
             "pico-pc-perf-v2-alvr.patch", "pico-arch-v3-alvr.patch")
    assert applies[-2 * len(tails) - 1].endswith('/pico-gaze-auto-diag-alvr.patch"')
    assert applies[-2 * len(tails):] == [
        f'git -C "$dest/ALVR-20.13.0" apply {flag}--binary --whitespace=error "$repo/patches/{name}"'
        for name in tails
        for flag in ("--check ", "")
    ]
    assert all(recipe.count(name) == 2 for name in tails)
    paths = [line[6:] for line in PATCH.read_text(encoding="utf-8").splitlines() if line.startswith("+++ b/")]
    assert paths and all(path.startswith("alvr/") for path in paths)
    assert "alvr/packets/tests/phase_b.rs" not in paths
    assert "alvr/server_core/src/lib.rs" not in paths


def test_ringless_default_and_vrlink_assets_are_paired():
    settings = postimage("session/src/settings.rs")
    assert 'display_name = "Pico 4 Ultra / Space Pro"' in settings
    assert "variant: ControllersEmulationModeDefaultVariant::Pico4Ultra" in settings
    props = postimage("server_openvr/src/props.rs")
    assert 'set_prop(TrackingSystemNameString, "vrlink")' in props
    assert 'set_prop(ManufacturerNameString, "ByteDance")' in props
    for side in ("left", "right"):
        assert f'PICO 4 Ultra ({side.title()} Controller)' in props
        assert f'{{vrlink}}/rendermodels/pico_4_ultra_controller_{side}"' in props
        assert f'set_icons("{{vrlink}}/icons/{side}_pico4u")' in props


def test_profile_refresh_on_state_event_and_stream_start():
    client = postimage("client_openxr/src/lib.rs")
    assert "xr::SessionState::READY | xr::SessionState::FOCUSED" in client
    assert "xr::Event::InteractionProfileChanged(_) if swan" in client
    assert "session.current_interaction_profile(" in client
    assert "core.send_active_interaction_profile(device, *id)" in client
    stream = postimage("client_openxr/src/stream.rs")
    assert stream.index("crate::refresh_pico_profiles(") < stream.index("core_ctx.send_active_interaction_profile")
    assert "controllers_profile_id == 0" in stream


def test_eyes_select_their_own_shader_and_share_one_bounds_upload():
    draw = postimage("server_openvr/cpp/platform/win32/FrameRender.cpp")
    assert "PicoNeedsDownsample(bound[0], srcDesc, m_viewportL)" in draw
    assert "PicoNeedsDownsample(bound[1], rightDesc, m_viewportR)" in draw
    assert "textures[1]->GetDesc(&rightDesc)" in draw
    assert draw.count("if (filterLeft || filterRight)") == 2
    assert "filter ? m_pDownsamplePixelShader.Get() : m_pPixelShader.Get()" in draw
    assert "m_pDownsamplePixelShader ? m_pSamplerClamp.Get() : m_pSamplerLinear.Get()" in draw
    assert draw.index("bindEyeShader(filterLeft)") < draw.index("bindEyeShader(filterRight)")
