"""Regression gates for PICO PC-side lossless performance v2 optimizations."""
import math
from pathlib import Path

from tools.pico import inset_probe as probe

ROOT = Path(__file__).resolve().parents[1]
STEM = "pico-pc-perf-v2-"
ALVR_PATCH = (ROOT / "patches" / (STEM + "alvr.patch")).read_text(encoding="utf-8")
PW_PATCH = (ROOT / "patches" / (STEM + "pyrowave.patch")).read_text(encoding="utf-8")


def test_pc_perf_v2_patches_are_pico_only_and_vendor_neutral():
    recipe = (ROOT / "tools/ci/fetch_sources.sh").read_text(encoding="utf-8")
    sections = recipe.split('if [ "${P4PW_PICO:-0}" = 1 ]; then')
    for idx, (product, tree) in enumerate([("alvr", "ALVR-20.13.0"), ("pyrowave", "pyrowave")], 1):
        name = STEM + product + ".patch"
        block = sections[idx].split("\nfi", 1)[0]
        assert recipe.count(name) == 2
        assert [line.strip() for line in block.splitlines() if name in line] == [
            f'git -C "$dest/{tree}" apply {flag}--binary --whitespace=error "$repo/patches/{name}"'
            for flag in ("--check ", "")
        ]
    for token in ("RX 9070 XT", "RTX 4090", "RTX 5090", "Adreno"):
        assert token not in ALVR_PATCH and token not in PW_PATCH


def test_rdo_generation_and_dense_zero_clear_contracts():
    # Single-step saving for a 32x32 block (16 x 8x8 blocks) is bounded by 78 words << 4095 (12 bits).
    max_single_step_words = (16 * (64 + 64 + 24) + 64) // 32
    assert max_single_step_words == 78 and max_single_step_words < (1 << 12)
    assert "(registers.rdo_generation << 16) | ((saving & 0xfffu) << 4) | gl_SubgroupInvocationID" in PW_PATCH
    assert "if ((raw_op >> 16) == registers.rdo_generation)" in PW_PATCH
    assert "if (!gen_env || rdo_generation == 0u || rdo_generation >= 0xffffu)" in PW_PATCH
    assert "RDOBucketOffset + NumRDOBuckets * BlockSpaceSubdivision * sizeof(uint32_t)" in PW_PATCH
    # Dense bitstream clear removed; alignment padding + tail sign mask handled in block_packing.comp.
    assert "-	\tcmd.fill_buffer(*buffers.bitstream.buffer, 0);" in PW_PATCH or \
           "-\t\tcmd.fill_buffer(*buffers.bitstream.buffer, 0);" in PW_PATCH
    assert "cmd.fill_buffer(*buffers.meta.buffer, 0, 0, sizeof(BitstreamPacket));" in PW_PATCH
    assert "sign_word &= sign_tail_mask;" in PW_PATCH
    assert "if (registers.pdf2_step != 0 && writes_header && payload_total_words != 0)" in PW_PATCH
    assert "bitstream_data_8b.data[p] = uint8_t(0);" in PW_PATCH


def test_quant_integer_reconstruction_matches_ldexp_bit_for_bit():
    # Exhaustively verify integer bitmask reconstruction vs original floor/trunc(ldexp)
    # across critical boundaries and fractional neighbors for Q1..Q13.
    test_vals = []
    for base in [0, 1, 2, 3, 4, 7, 8, 15, 16, 31, 32, 63, 64, 127, 128, 255, 256,
                 511, 512, 1023, 1024, 2047, 2048, 4095, 4096, 8191, 8192, 16382, 16383]:
        for frac in (0.0, 0.25, 0.5, 0.75, 0.999):
            v = min(16383.0, base + frac)
            test_vals.append(v)
    for q in range(1, 14):
        mask = ~((1 << q) - 1) & 0xffffffff
        half_bit = 1 << (q - 1)
        for v in test_vals:
            # Original formula from wavelet_quant.comp
            iv = math.floor(math.ldexp(v, -q))
            orig_nz = iv != 0.0
            if orig_nz:
                iv = math.trunc(math.ldexp(iv + 0.5, q))
            # Integer bitmask formula
            a = int(v)
            m = a & mask
            new_nz = m != 0
            recon = float(m | half_bit) if new_nz else 0.0
            assert new_nz == orig_nz
            assert recon == iv
            assert (v - recon) == (v - iv)
    assert "compute_quant0_stats(a0, a1, msb, block4x2_max)" in PW_PATCH
    assert "compute_quant_stats(av0, av1, a0, a1, self_err, q" in PW_PATCH
    assert "uint local_late = (uint(max(result.encode_cost_early - 1, 0)) << 3) + local_sig;" in PW_PATCH


def test_dwt_narrow_apron_and_pdf2_32x32_and_dwt_gutters_are_exact():
    assert "DWT_APRON_NARROW" in PW_PATCH
    assert "forward_transform4x2(local_index < uint(8 * APRON), BLOCK_SIZE_HALF);" in PW_PATCH
    assert "pdf2_dwt_gutter(ivec2(gl_WorkGroupID.xy), pdf2_dwt_step)" in PW_PATCH
    assert "pdf2_gutter32(ivec2(gl_WorkGroupID.xy), registers.pdf2_step)" in PW_PATCH
    assert "bool active_32x32 = in_range_32x32 && !pdf2_gutter32(block32x32_index, registers.pdf2_step);" in PW_PATCH
    assert "VK_PIPELINE_STAGE_2_ALL_COMMANDS_BIT" in PW_PATCH
    assert "VK_ACCESS_2_SHADER_SAMPLED_READ_BIT" in PW_PATCH

    # Verify exact geometric isolation for both DWT (16*step) and Quant/Analyze (32*step).
    w, h = probe.ATLAS
    dwt_skipped = []
    q32_skipped = []
    for level, step in enumerate((2, 4, 8, 16)):
        radius = 2 * (step - 1)
        # DWT output grid has resolution (w // step, h // step), workgroup outputs 16x16 coefficients.
        d_count = 0
        for gy in range(((h // step) + 15) // 16):
            for gx in range(((w // step) + 15) // 16):
                lo_x, lo_y = gx * 16 * step - 2 * step, gy * 16 * step - 2 * step
                hi_x, hi_y = (gx + 1) * 16 * step + 2 * step, (gy + 1) * 16 * step + 2 * step
                inset = lo_y < 2304 and (lo_x < 2304 or hi_x > 2624)
                bg = hi_y > 2624 and (lo_x < 1536 or (hi_x > 1856 and lo_x < 3392))
                if inset or bg:
                    continue
                d_count += 1
                # Check full input footprint of this DWT workgroup against all 4 active tiles.
                x0 = gx * 16 * step - radius
                y0 = gy * 16 * step - radius
                x1 = (min((gx + 1) * 16, w // step) - 1) * step + (step // 2) + radius
                y1 = (min((gy + 1) * 16, h // step) - 1) * step + (step // 2) + radius
                for tx, ty, tw, th in probe.TILES:
                    assert x1 < tx or x0 >= tx + tw or y1 < ty or y0 >= ty + th
        dwt_skipped.append(d_count)

        q_count = 0
        for by in range(((h // step) + 31) // 32):
            for bx in range(((w // step) + 31) // 32):
                lo_x, lo_y = bx * 32 * step - 2 * step, by * 32 * step - 2 * step
                hi_x, hi_y = (bx + 1) * 32 * step + 2 * step, (by + 1) * 32 * step + 2 * step
                inset = lo_y < 2304 and (lo_x < 2304 or hi_x > 2624)
                bg = hi_y > 2624 and (lo_x < 1536 or (hi_x > 1856 and lo_x < 3392))
                if inset or bg:
                    continue
                q_count += 1
                x0 = bx * 32 * step - radius
                y0 = by * 32 * step - radius
                x1 = (min((bx + 1) * 32, w // step) - 1) * step + (step // 2) + radius
                y1 = (min((by + 1) * 32, h // step) - 1) * step + (step // 2) + radius
                for tx, ty, tw, th in probe.TILES:
                    assert x1 < tx or x0 >= tx + tw or y1 < ty or y0 >= ty + th
        q32_skipped.append(q_count)
    assert dwt_skipped == [4511, 992, 227, 42]
    assert q32_skipped == [992, 227, 42, 12]


def test_alvr_directmode_safety_and_srv_cache():
    assert "ComPtr<ID3D11ShaderResourceView> srvs[3];" in ALVR_PATCH
    assert "const bool composed = CopyTexture(layerCount);" in ALVR_PATCH
    assert "m_pEncoder->ReleaseEncodeSlot();" in ALVR_PATCH
    assert "std::lock_guard<std::mutex> lock(m_presentMutex);" in ALVR_PATCH
    assert "ID3D11ShaderResourceView* pCachedSrvs[][2]" in ALVR_PATCH
    assert "ID3D11ShaderResourceView* clearSrvs[2] = { nullptr, nullptr };" in ALVR_PATCH
    assert "ctx->PSSetShaderResources(0, 2, none);" in ALVR_PATCH
    assert "const CRC_PAR_LANE: usize = 192;" in ALVR_PATCH
    assert "parallel_crc32c_matches_scalar_oracle_across_lengths_and_splits" in ALVR_PATCH
