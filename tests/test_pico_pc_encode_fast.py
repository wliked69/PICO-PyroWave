"""Host PDF2 contracts. The RX probe is the separate pixel and timing gate."""
from pathlib import Path

import pytest

from tools.pico import inset_probe as probe


ROOT = Path(__file__).resolve().parents[1]
STEM = "pico-pc-encode-fast-"
SERVER = (ROOT / "patches" / (STEM + "alvr.patch")).read_text(encoding="utf-8")
CODEC = (ROOT / "patches" / (STEM + "pyrowave.patch")).read_text(encoding="utf-8")


def test_pico_only_recipe_and_explicit_layout():
    recipe = (ROOT / "tools/ci/fetch_sources.sh").read_text(encoding="utf-8")
    sections = recipe.split('if [ "${P4PW_PICO:-0}" = 1 ]; then')
    for i, (product, tree) in enumerate([("alvr", "ALVR-20.13.0"), ("pyrowave", "pyrowave")], 1):
        name = STEM + product + ".patch"
        block = sections[i].split("\nfi", 1)[0]
        assert recipe.count(name) == 2
        assert [line.strip() for line in block.splitlines() if name in line] == [
            f'git -C "$dest/{tree}" apply {flag}--binary --whitespace=error "$repo/patches/{name}"'
            for flag in ("--check ", "")
        ]
    assert "pdf2Format && Settings::Instance().m_picoInset" in SERVER
    assert "RX 9070 XT" not in SERVER and "RX 9070 XT" not in CODEC
    assert "pdf2_fast=%d" in SERVER
    assert "supports_subgroup_size_log2(true, 5, 5)" in CODEC
    assert "m_pdf2Fast && m_frameContext.cap && !m_frameContext.roi" in SERVER
    assert r'"PDF2\x02", 5' in SERVER and "ALVR_P4PW_PC_FAST" in SERVER
    assert "submit_encode(encoder, acquire, release, buffers, rate_control, roi, false)" in CODEC
    assert "encoder->width != 4928 || encoder->height != 4160 || !encoder->cdf53" in CODEC
    assert "+++ b/shaders/slangmosh.hpp" in CODEC and "+++ b/shaders/quest3-manifest.json" in CODEC
    assert "+++ b/pyrowave_decoder" not in CODEC


def test_shared_skip_covers_the_forward_lifting_support():
    # Each 2x2 set of analysis/quant groups shares one packing decision.
    assert CODEC.count("pdf2_gutter(ivec2(gl_WorkGroupID.xy / 2u), registers.pdf2_step)") == 2
    assert "pdf2_gutter(ivec2(gl_WorkGroupID.xy), registers.pdf2_step)" in CODEC
    assert "step == 0 || step >= 32" in CODEC
    assert "group * (64 * step) - 2 * step" in CODEC
    assert "(group + 1) * (64 * step) + 2 * step" in CODEC
    w, h = probe.ATLAS
    skipped = []
    radius = 0
    for step in (2, 4, 8, 16, 32):
        # Update sees both predictions, extending the previous LL by
        # two input spacings on either side.
        radius += 2 * (step // 2)
        assert radius == 2 * (step - 1)
        count = 0
        for y in range(0, h // step, 32):
            for x in range(0, w // step, 32):
                group = x // 64, y // 64
                left, top = ((64 * k - 2) * step for k in group)
                right, bottom = ((64 * k + 66) * step for k in group)
                inset = top < 2304 and (left < 2304 or right > 2624)
                bg = bottom > 2624 and (left < 1536 or (right > 1856 and left < 3392))
                if step == 32 or inset or bg:
                    continue
                count += 1
                # Independently test every detail phase, including the
                # clipped last group, against all four source rectangles.
                for dx, dy in ((0, 1), (1, 0), (1, 1)):
                    x0 = x * step + dx * (step // 2) - radius
                    y0 = y * step + dy * (step // 2) - radius
                    x1 = (min(x+32, w//step)-1) * step + dx * (step // 2) + radius
                    y1 = (min(y+32, h//step)-1) * step + dy * (step // 2) + radius
                    for tx, ty, tw, th in probe.TILES:
                        assert x1 < tx or x0 >= tx+tw or y1 < ty or y0 >= ty+th
        skipped.append(count)
    assert skipped == [855, 143, 42, 6, 0]


def test_whole_frame_is_bounded_and_only_borrowed_until_send():
    assert "atomicOr(bitstream_meta.packets[0].num_words, 0x80000000u)" in CODEC
    assert "atomicAdd(bitstream_meta.packets[0].num_words, payload_total_words)" in CODEC
    assert "cmd.fill_buffer(*buffers.meta.buffer, 0)" in CODEC
    assert "cmd.fill_buffer(*buffers.bitstream.buffer, 0)" in CODEC
    getter = CODEC.split("pyrowave_result pyrowave_encoder_get_pdf2_frame(", 1)[1]
    assert getter.index("queued_fence->wait()") < getter.index("map_host_buffer(")
    for condition in ("words & 0x80000000u", "count > blocks", "words < 2 * count", "bytes > capacity"):
        assert getter.index(condition) < getter.index("memcpy(frame, &header")
    assert SERVER.index("bytes > rateControl.maximum_bitstream_size") < SERVER.index("DfeSend(&m_frameContext")
    case = probe.paced_case()
    assert (case["expanded"], case["cap_mbps"], case["encoder_bytes"]) == ([5600, 5176], 2200, 2643696)


def test_probe_rejects_wrong_path_and_one_lsb_at_tile_edge(monkeypatch):
    pytest.importorskip("numpy")
    lines = ["P4PW_GPU_ADAPTER AMD Radeon RX 9070 XT", "P4PW_GPU_SYNC timeline priority=1",
             "P4PW_GPU_PACKET pdf2"]
    assert probe.check_path(lines, {}, True) == "timeline"
    with pytest.raises(ValueError):
        probe.check_path(lines, {"ALVR_P4PW_GPU_SYNC": "0"}, True)
    with pytest.raises(ValueError):
        probe.check_path(lines, {}, False)
    monkeypatch.setattr(probe, "ATLAS", (5, 2))
    monkeypatch.setattr(probe, "TILES", ((0, 0, 2, 2), (3, 0, 2, 2)))
    src = bytes(30)
    data = bytearray(src)
    data[27] = 255  # gutter
    assert probe.parity(src, src, src, data)["samples"] == 24
    data[29] = 1  # final Cr sample
    with pytest.raises(ValueError, match="1 differing samples"):
        probe.parity(src, src, src, data)
    with pytest.raises(ValueError, match="1 differing samples"):
        probe.parity(src, data, src, src)
