"""Host-side checks for the inputs and bounds of the optional RX 9070 XT probe."""
import struct

import pytest

from tools.pico.roi_probe import frames_from_wave, large_cases, largest_block


def test_probe_sizes_and_caps_are_explicit():
    cases = {case["name"]: case for case in large_cases()}
    assert len(cases) == 9
    assert {tuple(c["size"]) for c in cases.values()} == {
        (7680, 3840), (7168, 3584), (7200, 3616), (11008, 5504), (10304, 5152),
    }
    assert cases["4k-extra-7200x3616"]["expanded"] is None
    assert cases["4k-light-off"]["size"] == [7168, 3584]
    assert cases["max-light-xork4"]["size"] == [10304, 5152]
    assert cases["max-static-2000"]["cap_bytes"] == 2_777_776
    for case in cases.values():
        assert case["cap_bytes"] % 4 == 0
        if case["expanded"] is not None:
            w, h = case["size"]
            assert w % 64 == h % 32 == 0
            assert case["cap_bytes"] < 780_000_000 // 720


def test_probe_reads_high_24bit_block_index_and_rejects_oversize(tmp_path):
    # Construct just the container and headers; the actual codec/transport correctness is
    # exercised independently by the Rust packet tests and the real GPU probe.
    w, h, index = 11008, 5504, 0x2AAAA
    payload = struct.pack("<IIII", (1 << 31) | ((h - 1) << 14) | (w - 1),
                          (5 << 24) | 1, (2 << 16) | 1, index << 8)
    header = b"PYROWAVE" + struct.pack("<8i", w, h, 1, 1, 1, 90, 1, 0)
    path = tmp_path / "fixture.wave"
    path.write_bytes(header + struct.pack("<I", len(payload)) + payload)
    preamble, frames = frames_from_wave(path, (w, h), len(payload))
    assert preamble == header and len(frames) == 1
    assert largest_block(frames[0][4:], (w, h)) == index
    with pytest.raises(ValueError, match="frame length"):
        frames_from_wave(path, (w, h), len(payload) - 4)
