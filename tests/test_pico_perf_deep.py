"""Contracts for all 5 deep end-to-end PICO Space Pro performance optimizations:
1. Headset zero-copy multi-slot LinkedDeviceHost upload + pre-built block offsets
2. PC-side render/encode/transport optimizations (skip redundant clears, dense encode for 4K/DFE,
   Vulkan dense buffer reuse, pack_dfe reserve, no-sharpen shader)
3. Headset PDF2 mode-7 Producer Prerecord (multi-slot ping-pong, no contention)
4. Headset GPU composite optimization (92.5% sRGB pow(2.4) bypass + branchless quad select +
   opt-in native Vulkan OpenXR presentation probe)
5. PC Dashboard zero idle overhead when minimized/unfocused
"""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ALVR_PATCH = (ROOT / "patches" / "pico-perf-deep-alvr.patch").read_text(encoding="utf-8")
PYRO_PATCH = (ROOT / "patches" / "pico-perf-deep-pyrowave.patch").read_text(encoding="utf-8")
PYROCLIENT_H = (ROOT / "tools" / "pyroclient" / "pyroclient.h").read_text(encoding="utf-8")
PYROCLIENT_CPP = (ROOT / "tools" / "pyroclient" / "pyroclient.cpp").read_text(encoding="utf-8")
PRERECORD_RS = (ROOT / "tools" / "quest3" / "producer_prerecord.rs").read_text(encoding="utf-8")


def test_fetch_sources_mounts_deep_perf_patches_under_pico_only():
    recipe = (ROOT / "tools/ci/fetch_sources.sh").read_text(encoding="utf-8")
    sections = recipe.split('if [ "${P4PW_PICO:-0}" = 1 ]; then')
    for i, (product, tree) in enumerate([("alvr", "ALVR-20.13.0"), ("pyrowave", "pyrowave")], 1):
        name = f"pico-perf-deep-{product}.patch"
        block = sections[i].split("\nfi", 1)[0]
        assert recipe.count(name) == 2
        assert [line.strip() for line in block.splitlines() if name in line] == [
            f'git -C "$dest/{tree}" apply {flag}--binary --whitespace=error "$repo/patches/{name}"'
            for flag in ("--check ", "")
        ]


def test_no_gpu_vendor_or_model_allowlist_and_no_root():
    for text in (ALVR_PATCH, PYRO_PATCH, PYROCLIENT_CPP):
        assert "RX 9070" not in text
        assert "RTX 4090" not in text
        assert "su -c" not in text


def test_item5_dashboard_skips_idle_repaint_and_polling():
    assert "was_minimized" in ALVR_PATCH
    assert "was_focused" in ALVR_PATCH
    assert "if minimized && !*self.server_restarting.lock()" in ALVR_PATCH
    assert "let active_window = ui" in ALVR_PATCH
    assert "if snapshot.busy || active_window" in ALVR_PATCH
    assert "if active_window {" in ALVR_PATCH


def test_item2_pc_render_encode_transport_optimizations():
    # Skip redundant D3D11 RTV clears (with kill switch ALVR_P4PW_SKIP_CLEAR=0) + zero-branch no-sharpen shader
    assert "ALVR_P4PW_SKIP_CLEAR" in ALVR_PATCH
    assert "gutters_cleared_" in ALVR_PATCH
    assert "NO_SHARPEN" in ALVR_PATCH
    assert "inset_plain_" in ALVR_PATCH
    assert "skip_clear" in ALVR_PATCH
    # Generic 4K / 4K DFE GPU dense encode + 3xR8 timeline generalization
    assert "m_denseFast" in ALVR_PATCH
    assert "pyrowave_encoder_encode_gpu_dense" in ALVR_PATCH
    assert "pyrowave_encoder_encode_gpu_dense" in PYRO_PATCH
    assert "buffers.dense_frame" in PYRO_PATCH
    assert "buffers.pdf2_skip_gutters" in PYRO_PATCH
    # Reuse Vulkan dense staging/device buffers across frames and cleanly unmap on destroy
    assert "dense_meta_gpu" in PYRO_PATCH
    assert "dense_bitstream_gpu" in PYRO_PATCH
    assert "dense_frame_host" in PYRO_PATCH
    assert "dense_host_mapped" in PYRO_PATCH
    # Eliminate pack_dfe repeated realloc
    assert "let reserve_target = needed.max(frame.prefix.len() + frame.cap as usize);" in ALVR_PATCH


def test_item1_headset_zero_copy_multi_slot_and_prebuilt_offsets():
    # Multi-slot LinkedDeviceHost pool in pyrowave decoder
    assert "PYROWAVE_PDF2_ZERO_COPY" in PYRO_PATCH
    assert "NumPdf2Slots = 4" in PYRO_PATCH
    assert "pyrowave_decoder_acquire_pdf2_slot" in PYRO_PATCH
    assert "pyrowave_decoder_release_pdf2_slot" in PYRO_PATCH
    assert "pyrowave_decoder_push_pdf2_slot" in PYRO_PATCH
    assert "pyrowave_decoder_push_pdf2_indexed" in PYRO_PATCH
    assert "pdf2_slots[active_pdf2_slot]" in PYRO_PATCH
    # pyroclient C API exports
    for sym in (
        "pyroclient_acquire_pdf2_slot",
        "pyroclient_release_pdf2_slot",
        "pyroclient_push_pdf2_slot",
        "pyroclient_push_pdf2_indexed",
    ):
        assert sym in PYROCLIENT_H
        assert sym in PYROCLIENT_CPP
    # Rust BlockValidator chunked L1 validation + pre-built offsets + zero WC readback
    assert "pub fn new_indexed(" in ALVR_PATCH
    assert "pub fn advance_chunk(" in ALVR_PATCH
    assert "pub fn finish_chunked(" in ALVR_PATCH
    assert "pub fn take_block_offsets(" in ALVR_PATCH
    assert "pub fn frame_meta_header(" in ALVR_PATCH
    assert "DirectSlotLease" in ALVR_PATCH
    assert "DirectUploadHub" in ALVR_PATCH
    assert "debug.p4pw.zero_copy_upload" in ALVR_PATCH


def test_item3_headset_pdf2_producer_prerecord():
    assert "pub fn pdf2_allowed(" in PRERECORD_RS
    assert "debug.p4pw.pdf2_prerecord" in ALVR_PATCH
    assert "pyroclient_prerecord_start_pdf2" in PYROCLIENT_H
    assert "pyroclient_prerecord_prepare_pdf2" in PYROCLIENT_H
    assert "pyroclient_prerecord_start_pdf2" in PYROCLIENT_CPP
    assert "pyroclient_prerecord_prepare_pdf2" in PYROCLIENT_CPP
    assert "[P4PW_PRERECORD_SETUP]" in PYROCLIENT_CPP
    assert "active_pdf2_slot" in PYROCLIENT_CPP
    assert "prepared_pdf2_slot" in PYROCLIENT_CPP
    assert "active_slot_lease" in ALVR_PATCH
    assert "prepared_slot_lease" in ALVR_PATCH


def test_item4_headset_fast_srgb_bypass_and_opt_in_vk_present():
    # 92.5% pixel sRGB pow(2.4) bypass + branchless scalar quad selection
    assert "P4PW_ATLAS_FAST_OPAQUE" in ALVR_PATCH
    assert "debug.p4pw.fast_srgb_bypass" in ALVR_PATCH
    assert "inset_split_regions" in ALVR_PATCH
    assert "[P4PW_FAST_SRGB]" in ALVR_PATCH
    assert "bool hx = (p.x & 1) != 0;" in ALVR_PATCH
    assert "bool hy = (p.y & 1) != 0;" in ALVR_PATCH
    # Opt-in Vulkan presentation module stays off by default for zero black-screen risk
    assert "+++ b/alvr/client_openxr/src/vk_present.rs" in ALVR_PATCH
    assert "debug.p4pw.vk_present" in ALVR_PATCH
    assert "[P4PW_VK_PRESENT]" in ALVR_PATCH
    assert "pyroclient_vk_present_capabilities" in PYROCLIENT_H
    assert "pyroclient_vk_present_capabilities" in PYROCLIENT_CPP
