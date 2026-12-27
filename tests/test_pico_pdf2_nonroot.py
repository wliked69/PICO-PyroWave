"""PDF2 tail invariants. Pixel parity is a separate device gate."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALVR = (ROOT / "patches/pico-pdf2-nonroot-alvr.patch").read_text(encoding="utf-8")
PW = (ROOT / "patches/pico-pdf2-nonroot-pyrowave.patch").read_text(encoding="utf-8")
TILES = ((0, 0, 2304), (2624, 0, 2304), (0, 2624, 1536), (1856, 2624, 1536))


def patched(diff, path):
    hunk = diff.split(f"+++ b/{path}\n", 1)[1].split("diff --git ", 1)[0]
    return "\n".join(line[1:] for line in hunk.splitlines() if line.startswith((" ", "+")))


def test_pdf2_patches_are_checked_and_pico_only():
    recipe = (ROOT / "tools/ci/fetch_sources.sh").read_text(encoding="utf-8")
    for tree, suffix in (("ALVR-20.13.0", "alvr"), ("pyrowave", "pyrowave")):
        patch = f"pico-pdf2-nonroot-{suffix}.patch"
        block = recipe.split('if [ "${P4PW_PICO:-0}" = 1 ]; then')[1 if suffix == "alvr" else 2].split("\nfi", 1)[0]
        assert recipe.count(patch) == 2
        assert [line.strip() for line in block.splitlines() if patch in line] == [
            f'git -C "$dest/{tree}" apply {flag}--binary --whitespace=error "$repo/patches/{patch}"'
            for flag in ("--check ", "")
        ]
    assert "+++ b/shaders/quest3-manifest.json" in PW and "+++ b/shaders/slangmosh.hpp" in PW
    assert "+++ b/pyrowave_encoder.cpp" not in PW
    assert "+++ b/alvr/client_core/src/pico_root" not in ALVR


def test_pdf2_lifting_support_and_exact_active_count():
    shader = patched(PW, "shaders/idwt_cdf53v2.comp")
    assert "int apron = shift;" in shader
    assert "2304 >> shift" in shader and "1536 >> shift" in shader
    assert "2624 >> shift" in shader and "1856 >> shift" in shader
    assert sum(size**2 for _, _, size in TILES) == 15_335_424
    # Cartesian products cover every output block. Odd samples consume
    # low[i+1], even samples only low[i]. The far edge mirrors in place.
    for x, y, side in TILES:
        for start, extent in ((x, 4928), (y, 4160)):
            assert start % 8 == side % 8 == 0
            end = start + side
            assert end <= extent
            ll_blocks = set(range(start // 2, min(end // 2 + 1, extent // 2), 4))
            needed = set()
            for i in range(start, end):
                for low in (i // 2, (i + 1) // 2):
                    needed.add(min(low, extent // 2 - 1) & ~3)
            assert ll_blocks == needed
            if end != extent:
                assert end // 2 in needed


def test_chroma_detail_halo_covers_every_read_including_edges():
    decoder = patched(PW, "pyrowave_decoder.cpp")
    assert "bit <= 2" in decoder and "flags[j] |= 2 * bit" in decoder
    assert "flags[detail_mask + index] & 2u" in patched(PW, "shaders/idwt_cdf53v2.comp")
    assert "registers.detail_mask + i] & 4u" in patched(PW, "shaders/wavelet_dequant.comp")
    # A single occupied block is sufficient by union. Simulate the two
    # in-place bit dilations. Row wrap is conservative and can add work.
    for width, height in ((77, 65), (39, 33)):
        count = width * height
        for active in (0, width - 1, width, count // 2, count - width, count - 1):
            flags = [0] * count
            flags[active] = 1
            for bit in (1, 2):
                for i in range(count):
                    if flags[i] & bit:
                        for row in (i - width, i, i + width):
                            for j in range(row - 1, row + 2):
                                if 0 <= j < count:
                                    flags[j] |= 2 * bit
            for i in range(count):
                neighbours = [
                    yy * width + xx
                    for yy in range(max(i // width - 1, 0), min(i // width + 2, height))
                    for xx in range(max(i % width - 1, 0), min(i % width + 2, width))
                ]
                if flags[i] & 2:
                    assert all(flags[j] & 4 for j in neighbours)
                else:
                    assert active not in neighbours


def test_fast_push_and_queued_handoff_are_bound_to_pdf2():
    client = patched(ALVR, "alvr/client_core/src/video_decoder/pyrowave.rs")
    assert "let pdf2 = swan && atlas && layout == 7" in client
    assert "FrameRegion::Crop" in client and "ready_active && (!swan || pdf2)" in client
    decoder = patched(PW, "pyrowave_decoder.cpp")
    for check in ("header.sequence != last_seq", "n > size - pos", "offset != UINT32_MAX",
                  "decoded_blocks != total_blocks_in_sequence", "size > capacity - 16"):
        assert check in decoder
    assert decoder.index("decoded_blocks != total_blocks_in_sequence") < decoder.index("map_host_buffer(")
    assert "BufferDomain::LinkedDeviceHost" in decoder
    assert "if (!pdf2 && !upload_payload(cmd))" in decoder


def test_pdf2_ready_fd_is_opt_in_for_rust_and_vulkan():
    decoder = patched(ALVR, "alvr/client_core/src/video_decoder/mod.rs")
    client = patched(ALVR, "alvr/client_core/src/video_decoder/pyrowave.rs")
    native = (ROOT / "tools/pyroclient/pyroclient.cpp").read_text(encoding="utf-8")
    assert 'swan && atlas && property.trim() == "1"' in decoder
    assert "let swan_ready = super::pdf2_ready_enabled(swan, atlas, ready_property)" in client
    assert 'if swan_ready && layout == 7 { "pdf2_ready_fd" } else { "cpu" }' in client
    assert 'ready_requested = (pico_baseline ? pdf2_ready : true) && !strcmp(ready_prop, "1")' in native


def test_pdf2_phase_lock_defaults_to_500_us_before_wake():
    phase = patched(ALVR, "alvr/client_core/src/phase_lock.rs")
    assert "let desired = target.trim().parse().unwrap_or(-500)" in phase
    assert '(enable.trim() != "0", pdf2_target(desired, wait_us))' in phase


def test_rx_timeline_wait_is_acquire_only_and_keeps_event_health_check():
    server = patched(ALVR, "alvr/server_openvr/cpp/platform/win32/VideoEncoderPyroWave.cpp")
    assert "RX 9070 XT" not in server
    assert "vkGetPhysicalDeviceExternalSemaphoreProperties" in server
    assert "VK_EXTERNAL_SEMAPHORE_HANDLE_TYPE_D3D12_FENCE_BIT" in server
    assert "VK_EXTERNAL_SEMAPHORE_FEATURE_IMPORTABLE_BIT" in server
    assert 'std::getenv("ALVR_P4PW_GPU_SYNC")' in server
    assert 'std::memcmp(m_frameContext.prefix, "PDF2", 4)' in server
    assert server.index("release = acquire;") < server.index("acquire.sync.value = m_fenceValue")
    assert "(!overlap && !WaitForPlanes())" in server
    assert server.index("pyrowave_encoder_encode_gpu_roi_v1") < server.index("if (overlap && !WaitForPlanes())")
    assert "pyrowave_sync_object_destroy(m_planeTimeline)" in server


def test_native_atlas_shader_requires_identity_scale_and_matching_color():
    eye = patched(ALVR, "alvr/graphics/src/direct_eye.rs")
    shader = patched(ALVR, "alvr/graphics/resources/direct_eye_fragment.glsl")
    assert "present && native_atlas" in eye
    assert "atlas && config.resolution == UVec2::splat(alvr_packets::inset::BG)" in eye
    assert "config.srgb_target && config.srgb_correction && !config.fix_limited_range" in eye
    assert "config.encoding_gamma == 1.0" in eye
    assert "const int srgb_correction = 1;" in shader
    assert "const int fix_limited_range = 0;" in shader
    assert "const float encoding_gamma = 1.0;" in shader
    assert "highp ivec2 p = ivec2(dst);" in shader
    assert "clamp(ivec2(dst * vec2(size) / p4pw_target_size)" in shader
    # In a zero-origin viewport at 1:1 scale, each pixel center and its
    # product with the tile size are exactly representable in binary32.
    for side in (1536, 2304):
        for i in range(side):
            center = i + 0.5
            assert center * side < 2**23
            assert int(center) == min(side - 1, max(0, int(center * side / side)))
