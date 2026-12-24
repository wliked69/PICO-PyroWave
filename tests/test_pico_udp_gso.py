"""PICO-only sender boundary and an independent PDF2 bitrate calculation."""

from math import ceil
from pathlib import Path

from tools.pico.b0 import pws2_budget
from tools.pico.inset_probe import ATLAS


PATCH = Path(__file__).resolve().parents[1] / "patches/pico-udp-gso-alvr.patch"


def test_gso_patch_only_changes_the_server_core_and_enables_winsock():
    text = PATCH.read_text(encoding="utf-8")
    paths = {line[6:] for line in text.splitlines() if line.startswith("+++ b/")}
    assert paths == {
        "alvr/server_core/Cargo.toml",
        "alvr/server_core/src/connection.rs",
        "alvr/server_core/src/pws2_send.rs",
    }
    assert '"Win32_Networking_WinSock"' in text
    assert "budget.stride + alvr_packets::pws2::HEADER" in text
    assert "set_udp_send_msg_size(socket, 0)" in text
    assert "sender.disable_gso()" in text


def test_pdf2_quality_floor_and_paced_off_targets_at_90_hz():
    text = PATCH.read_text(encoding="utf-8")
    assert "s.geometry.inset().is_some()" in text
    assert "[ATLAS[0] / 2, ATLAS[1]]" in text
    assert "alvr_session::beta::quality_floor_mbps(width, height, fps, full_chroma)" in text
    assert "paced_quality_floor(quality_floor_mbps, paced)" in text
    width, height = ATLAS
    assert width * height == 20_500_480
    floor = 50 * ceil(width * height * 90 * 0.25 * 2 / 50_000_000)
    assert floor == 950
    for cap, unmet in [(800, True), (1200, False), (1600, False), (2200, False)]:
        paced = (pws2_budget(cap).codec_bytes * 92 // 100) & ~3
        assert (floor > paced * 90 * 8 // 1_000_000) is unmet
