"""Check Windows restart integration without touching SteamVR or the installed APK."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "patches/pico-windows-restart-alvr.patch"


def postimages():
    """Extract context and added lines; Rust tests exercise the actual behavior."""
    result = {}
    for part in PATCH.read_text(encoding="utf-8").split("diff --git ")[1:]:
        first, *lines = part.splitlines()
        path = first.split(" b/", 1)[1]
        result[path] = "\n".join(
            line[1:] for line in lines if line[:1] in {" ", "+"} and not line.startswith("+++")
        )
    return result


def test_restart_patch_is_pico_only_and_does_not_change_wire_packets_or_apk():
    recipe = (ROOT / "tools/ci/fetch_sources.sh").read_text(encoding="utf-8")
    marker = 'if [ "$' + '{P4PW_PICO:-0}" = 1 ]; then'
    pico_arm = recipe.split(marker, 1)[1].split("\nfi", 1)[0]
    assert pico_arm.index("pico-dual-inset-alvr.patch") < pico_arm.index(PATCH.name)
    assert recipe.count(PATCH.name) == 1
    for path in postimages():
        assert path.startswith((
            "alvr/dashboard/", "alvr/server_core/", "alvr/server_openvr/", "alvr/server_io/",
        )) or path == "alvr/sockets/src/control_socket.rs"


def test_watchdog_probe_precedes_initialization_and_cleanup_joins_before_device_release():
    source = postimages()
    rust = source["alvr/server_openvr/src/lib.rs"]
    assert rust.index("let provider = unsafe { CppOpenvrEntryPoint") < rust.index("ONCE.call_once")
    assert rust.index("if provider.is_null()") < rust.index("ONCE.call_once")
    assert rust.index("prepare_pico_openvr_startup()") < rust.index("CppInit(snapshot")
    snippet = rust[rust.index("fn shutdown_driver()"):]
    assert snippet.index("let context = SERVER_CORE_CONTEXT.write().take()") < snippet.index("worker.join()")
    assert snippet.index("worker.join()") < snippet.index("drop(context)")

    cpp = source["alvr/server_openvr/cpp/alvr_server/alvr_server.cpp"]
    cleanup = cpp[cpp.index("void Cleanup()"):cpp.index("void RunFrame()")]
    assert cleanup.index("ShutdownRuntime()") < cleanup.index("left_hand_tracker.reset()")
    assert "if (!picoOpenvrSnapshot) HookCrashHandler()" in cpp


def test_pico_exit_uses_native_requests_without_dashboard_kill_or_relaunch():
    source = postimages()
    cpp = source["alvr/server_openvr/cpp/alvr_server/alvr_server.cpp"]
    assert "RequestRestart(" in cpp and "nullptr, nullptr, nullptr" in cpp
    assert "QueryFullProcessImageNameW" in cpp and "PostMessageW(window, WM_CLOSE" in cpp
    assert "TerminateProcess" not in cpp and "taskkill" not in cpp
    dashboard = source["alvr/dashboard/src/dashboard/mod.rs"]
    assert re.search(r"request_pico_steamvr_exit\(ServerRequest::RestartSteamvr\);\s*return;", dashboard)
    assert re.search(
        r"request_pico_steamvr_exit\(ServerRequest::ShutdownSteamvr\);\s*}\s*return;", dashboard
    )
    data = source["alvr/dashboard/src/data_sources.rs"]
    request = data[data.index("fn request_pico_steamvr_exit"):data.index("pub fn poll_event")]
    assert request.count(".send_json(") == 1
    assert "timeout_global(" in request and "launch_steamvr" not in request


def test_pico_handshake_checks_admission_after_dial_and_before_using_stream_ready():
    source = postimages()["alvr/server_core/src/connection.rs"]
    dial_start = source.index('dbg_connection!("try_connect: Finding client')
    loop = source[source.index("fn handshake_loop"):dial_start]
    assert "while ctx.accepting_connections()" in loop
    dial = source[dial_start:source.index("fn begin_control_stream")]
    assert dial.index("if !ctx.accepting_connections()") < dial.index("ProtoControlSocket::connect_to")
    assert dial.index("ProtoControlSocket::connect_to") < dial.rindex("if !ctx.accepting_connections()")
    assert re.search(
        r"control_receiver.recv\(HANDSHAKE_ACTION_TIMEOUT\)\?;\s+if !ctx.accepting_connections\(\)",
        source,
    )


def test_offline_launch_syncs_and_pico_cleanup_keeps_the_negotiated_snapshot():
    source = postimages()
    launcher = source["alvr/dashboard/src/steamvr_launcher/mod.rs"]
    assert launcher.index("if pico_runtime_present()") < launcher.index("sync_pico_openvr_startup()")
    rust = source["alvr/server_openvr/src/lib.rs"]
    assert rust.index("prepare_pico_openvr_startup()") < rust.index("CppInit(snapshot")
    core = source["alvr/server_core/src/lib.rs"]
    assert re.search(
        r"if pico.is_none\(\) \{[^}]+openvr_config\s*=.*?\}\s*else\s*\{[^}]+finish_disconnecting_clients",
        core,
        re.S,
    )
