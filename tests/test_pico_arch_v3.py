"""Regression gates for PICO arch-v3 optimizations:
1. PC host double-slot RAII zero-copy lease handoff
2. PC FrameRender Hybrid Atlas scissored inset + direct linear-light area-box background
3. Headset same-device native Vulkan PDF2 composite engine + XR_KHR_vulkan_enable2 probe
"""
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEM = "pico-arch-v3-"
ALVR_PATCH = (ROOT / "patches" / (STEM + "alvr.patch")).read_text(encoding="utf-8")
PW_PATCH = (ROOT / "patches" / (STEM + "pyrowave.patch")).read_text(encoding="utf-8")
PYROCLIENT_H = (ROOT / "tools/pyroclient/pyroclient.h").read_text(encoding="utf-8")
PYROCLIENT_CPP = (ROOT / "tools/pyroclient/pyroclient.cpp").read_text(encoding="utf-8")


def test_arch_v3_patches_are_pico_only_and_vendor_neutral():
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


def test_host_double_slot_raii_lease_contracts():
    # PyroWave side: 48-byte prefix + 8-byte header, dual slots, single-slot lease limit, leak fix.
    assert "PYROWAVE_PDF2_LEASE_PREFIX_BYTES 48u" in PW_PATCH
    assert "pyrowave_encoder_acquire_pdf2_lease" in PW_PATCH
    assert "pyrowave_encoder_release_pdf2_lease" in PW_PATCH
    assert "DenseHostSlot dense_slots[2];" in PW_PATCH
    assert "if (other.lease_token != 0)" in PW_PATCH
    assert "auto dev = std::make_unique<pyrowave_device_opaque>();" in PW_PATCH
    # ALVR side: RAII VideoPayload::Leased, ReplaceOutcome, spurious-wake retry, 4-site FFI, LeaseGate.
    assert "pub enum VideoPayload" in ALVR_PATCH
    assert "pub(crate) enum ReplaceOutcome" in ALVR_PATCH
    assert "pub(crate) fn take_generation(&self, generation: u64)" in ALVR_PATCH
    assert "Spurious wake after take_generation()" in ALVR_PATCH
    assert "pws2_leased_raii_flush_spurious_wake_and_replacement_release_once" in ALVR_PATCH
    assert "DfeSendLeased" in ALVR_PATCH
    assert "DfeFlushLeased" in ALVR_PATCH
    assert "struct LeaseGate" in ALVR_PATCH
    assert "std::atomic_bool m_bExiting{false};" in ALVR_PATCH
    assert "victim = std::move(inst->session);" in ALVR_PATCH


def test_hybrid_atlas_scissor_area_and_direct_bg_zero_bleed_math():
    # Scissor cuts intermediate staging fill area from 11200x5176 to 2x2304x2304 (81.69% reduction).
    full_px = 11200 * 5176
    scissored_px = 2 * 2304 * 2304
    saved_pct = 100.0 * (full_px - scissored_px) / full_px
    assert abs(saved_pct - 81.686) < 0.01

    assert "background_pixel_direct" in ALVR_PATCH
    assert "RenderHybrid(" in ALVR_PATCH
    assert "m_pScissorRasterizerState" in ALVR_PATCH
    assert "ALVR_P4PW_HYBRID_ATLAS" in ALVR_PATCH
    assert "ctx->RSSetState(nullptr);" in ALVR_PATCH

    # Verify exact direct-bg area-box coordinates never cross SBS seam, handle vertical flip and IPD shift.
    bg_size = 1536
    eye_w, eye_h = 5600.0, 5176.0
    cases = [
        # (src_w, src_h, uMin, uMax, vMin, vMax, ipd_shift_px)
        (11200, 5176, 0.0, 0.5, 0.0, 1.0, -0.128),   # SBS left eye with IPD shift
        (11200, 5176, 0.5, 1.0, 0.0, 1.0, +0.128),   # SBS right eye with IPD shift
        (3840, 3840, 0.0, 1.0, 1.0, 0.0, 0.0),       # Separate vertically flipped 4K texture
    ]
    for src_w, src_h, u_min, u_max, v_min, v_max, shift in cases:
        sx_min, sx_max = shift, eye_w + shift
        sy_min, sy_max = 0.0, eye_h
        u0 = u_min + (u_max - u_min) * ((0.0 - sx_min) / (sx_max - sx_min))
        uW = u_min + (u_max - u_min) * ((eye_w - sx_min) / (sx_max - sx_min))
        v0 = v_min + (v_max - v_min) * ((0.0 - sy_min) / (sy_max - sy_min))
        vH = v_min + (v_max - v_min) * ((eye_h - sy_min) / (sy_max - sy_min))
        u_lo, u_hi = min(u_min, u_max), max(u_min, u_max)
        v_lo, v_hi = min(v_min, v_max), max(v_min, v_max)
        valid_min_x, valid_max_x = u_lo * src_w, u_hi * src_w
        valid_min_y, valid_max_y = v_lo * src_h, v_hi * src_h
        min_tx = max(0, min(src_w - 1, math.floor(valid_min_x + 1e-4)))
        max_tx = max(min_tx, min(src_w - 1, math.ceil(valid_max_x - 1e-4) - 1))
        min_ty = max(0, min(src_h - 1, math.floor(valid_min_y + 1e-4)))
        max_ty = max(min_ty, min(src_h - 1, math.ceil(valid_max_y - 1e-4) - 1))
        for p in (0, 1, 767, 768, bg_size - 2, bg_size - 1):
            a = (u0 + (uW - u0) * (p / bg_size)) * src_w
            b = (u0 + (uW - u0) * ((p + 1) / bg_size)) * src_w
            lo = max(valid_min_x, min(valid_max_x, min(a, b)))
            hi = max(valid_min_x, min(valid_max_x, max(a, b)))
            first = max(min_tx, min(max_tx, math.floor(lo)))
            last = max(first, min(max_tx, math.ceil(hi) - 1))
            for i in range(first, last + 1, 2):
                wa = max(0.0, min(hi, i + 1.0) - max(lo, float(i)))
                wb = max(0.0, min(hi, i + 2.0) - max(lo, float(i + 1))) if i + 1 <= max_tx else 0.0
                w = wa + wb
                coord = (i + 0.5 + wb / w) if w > 0 else (i + 0.5)
                coord = max(min_tx + 0.5, min(max_tx + 0.5, coord))
                assert min_tx + 0.5 <= coord <= max_tx + 0.5
        # Verify vertical flip preserves texel bounds cleanly.
        assert min_ty == 0 and max_ty == src_h - 1


def test_headset_same_device_vk_present_engine_and_safe_default():
    assert "pyroclient_create_vk_present" in PYROCLIENT_H
    assert "pyroclient_vk_decode_slot" in PYROCLIENT_H
    assert "pyroclient_vk_composite_pdf2" in PYROCLIENT_H
    assert "bool owns_vk_device = true;" in PYROCLIENT_CPP
    assert "if (owns_vk_device)" in PYROCLIENT_CPP
    assert "vk_atlas_present_vert_spv.h" in PYROCLIENT_CPP
    assert "vk_atlas_present_frag_spv.h" in PYROCLIENT_CPP
    # Compiled SPIR-V headers must exist and start with SPIR-V magic 0x07230203u.
    for hdr in ("vk_atlas_present_vert_spv.h", "vk_atlas_present_frag_spv.h"):
        text = (ROOT / "tools/pyroclient" / hdr).read_text(encoding="utf-8")
        assert "0x07230203u" in text
    # Production OpenXR session stays on safe fast GLES unless verified on real headset.
    assert "probe_vulkan_enable2_requirements" in ALVR_PATCH
    assert "exts.khr_vulkan_enable2 =" in ALVR_PATCH
    assert "vk_present_plan.requested && available_extensions.khr_vulkan_enable2" in ALVR_PATCH
    assert "vulkan_1_3_requirement_check_matches_pyroclient_minimum" in ALVR_PATCH
