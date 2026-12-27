// D3D11 -> PyroWave encode harness.
//
// This is the core of the planned VideoEncoderPyroWave, developed standalone because a mistake
// here costs a 10 s rebuild rather than a 15 min ALVR streamer rebuild. The flow mirrors what
// ALVR's encoder will do exactly: take a D3D11 NV12 texture, hand it to PyroWave as an imported
// external image, encode, packetize. The only thing the harness adds is reading the frame from a
// y4m and writing a .wave, so the result can be decoded by pyrowave-decode and scored.
//
// ALVR's own textures are NOT created shared, so -- like VideoEncoderNVENC, which copies into its
// own NVENC input texture -- we own a shared NV12 texture and CopyResource into it.
//
// Usage: pyrowave_d3d11 <in.y4m> <out.wave> <max_bytes_per_frame> [frame_count]

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d11_4.h>
#include <dxgi1_2.h>
#include <vulkan/vulkan.h>
#include "pyrowave.h"
#ifdef P4PW_SYNTHETIC_INSET
#include "PicoInsetAtlas.h"
#endif

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cwchar>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#define HR(x) do { HRESULT _hr = (x); if (FAILED(_hr)) { \
    fprintf(stderr, "FAILED %s -> 0x%08lx (line %d)\n", #x, (unsigned long)_hr, __LINE__); \
    return 1; } } while (0)

#define PW(x) do { pyrowave_result _r = (x); if (_r != PYROWAVE_SUCCESS) { \
    fprintf(stderr, "FAILED %s -> %d (line %d)\n", #x, (int)_r, __LINE__); \
    return 1; } } while (0)

namespace {

// Minimal y4m reader: 8-bit I420 only, which is what our capture pipeline produces.
struct Y4M {
    FILE *f = nullptr;
    int width = 0, height = 0, fps_num = 30, fps_den = 1;
    bool full_range = false;
    bool chroma444 = false;

    int chroma_width() const { return chroma444 ? width : width / 2; }
    int chroma_height() const { return chroma444 ? height : height / 2; }

    bool open(const char *path) {
        f = fopen(path, "rb");
        if (!f) { fprintf(stderr, "cannot open %s\n", path); return false; }
        std::string header;
        for (int c; (c = fgetc(f)) != EOF && c != '\n'; ) header.push_back(char(c));
        if (header.rfind("YUV4MPEG2", 0) != 0) { fprintf(stderr, "not a y4m\n"); return false; }
        size_t pos = 0;
        while ((pos = header.find(' ', pos)) != std::string::npos) {
            ++pos;
            if (pos >= header.size()) break;
            char tag = header[pos];
            const char *v = header.c_str() + pos + 1;
            if (tag == 'W') width = atoi(v);
            else if (tag == 'H') height = atoi(v);
            else if (tag == 'F') { fps_num = atoi(v); const char *c = strchr(v, ':'); if (c) fps_den = atoi(c + 1); }
            else if (tag == 'C') {
                if (strncmp(v, "444", 3) == 0) chroma444 = true;
                else if (strncmp(v, "420", 3) != 0) {
                    fprintf(stderr, "only 8-bit 420 or 444 supported, got C%s\n", v);
                    return false;
                }
            }
        }
        if (width <= 0 || height <= 0 || width > D3D11_REQ_TEXTURE2D_U_OR_V_DIMENSION ||
            height > D3D11_REQ_TEXTURE2D_U_OR_V_DIMENSION || (!chroma444 && ((width | height) & 1))) {
            fprintf(stderr, "bad D3D11 dimensions\n");
            return false;
        }
        return true;
    }

    // Reads one frame's three planes at their native size. 4:4:4 chroma is full resolution,
    // which is the case the NV12 path below cannot represent at all.
    bool read_planes(std::vector<uint8_t> &y, std::vector<uint8_t> &cb, std::vector<uint8_t> &cr) {
        std::string marker;
        for (int c; (c = fgetc(f)) != EOF && c != '\n'; ) marker.push_back(char(c));
        if (marker.rfind("FRAME", 0) != 0) return false;
        const size_t luma = size_t(width) * height;
        const size_t chroma = size_t(chroma_width()) * chroma_height();
        y.resize(luma); cb.resize(chroma); cr.resize(chroma);
        if (fread(y.data(), 1, luma, f) != luma) return false;
        if (fread(cb.data(), 1, chroma, f) != chroma) return false;
        if (fread(cr.data(), 1, chroma, f) != chroma) return false;
        return true;
    }

    // Reads one frame as I420 and interleaves chroma into NV12 layout.
    bool read_nv12(std::vector<uint8_t> &y, std::vector<uint8_t> &uv) {
        std::string marker;
        for (int c; (c = fgetc(f)) != EOF && c != '\n'; ) marker.push_back(char(c));
        if (marker.rfind("FRAME", 0) != 0) return false;
        const size_t luma = size_t(width) * height;
        const size_t chroma = luma / 4;
        y.resize(luma);
        std::vector<uint8_t> u(chroma), v(chroma);
        if (fread(y.data(), 1, luma, f) != luma) return false;
        if (fread(u.data(), 1, chroma, f) != chroma) return false;
        if (fread(v.data(), 1, chroma, f) != chroma) return false;
        uv.resize(chroma * 2);
        for (size_t i = 0; i < chroma; i++) { uv[2 * i] = u[i]; uv[2 * i + 1] = v[i]; }
        return true;
    }
};

#ifdef P4PW_SYNTHETIC_ROI
int decode_chart(pyrowave_device device, Y4M &y4m, const char *path) {
    // Decode the exact frame recovered by the Rust transport replay, on the same RX adapter.
    std::vector<uint8_t> src[3], dst[3];
    if (!y4m.chroma444 || !y4m.read_planes(src[0], src[1], src[2])) return 1;
    FILE *wave = fopen(path, "rb");
    if (!wave) return 1;
    uint8_t magic[8];
    int32_t params[8];
    uint32_t len = 0;
    if (fread(magic, 1, sizeof(magic), wave) != sizeof(magic) || memcmp(magic, "PYROWAVE", 8) ||
        fread(params, sizeof(params), 1, wave) != 1 || params[0] != y4m.width || params[1] != y4m.height ||
        fread(&len, sizeof(len), 1, wave) != 1 || len < 8 || len > (64u << 20)) {
        fclose(wave);
        return 1;
    }
    std::vector<uint8_t> codec(len);
    const bool valid = fread(codec.data(), 1, len, wave) == len && fgetc(wave) == EOF;
    fclose(wave);
    if (!valid) return 1;
    pyrowave_decoder_create_info info{};
    info.device = device;
    info.width = y4m.width; info.height = y4m.height;
    info.chroma = PYROWAVE_CHROMA_SUBSAMPLING_444;
    info.wavelet = PYROWAVE_WAVELET_CDF53;
    pyrowave_decoder dec = nullptr;
    PW(pyrowave_decoder_create(&info, &dec));
    PW(pyrowave_decoder_push_packet(dec, codec.data(), codec.size()));
    if (!pyrowave_decoder_decode_is_ready(dec, false)) {
        fprintf(stderr, "recovered frame was not ready for decode\n");
        return 1;
    }
    pyrowave_cpu_buffer buffer{};
    buffer.width = y4m.width; buffer.height = y4m.height;
    buffer.format = PYROWAVE_CPU_BUFFER_FORMAT_YUV444P;
    for (int c = 0; c < 3; c++) {
        // A recognizable sentinel also catches unwritten planes (each starts full-sized).
        dst[c].resize(src[c].size(), 255);
        buffer.data[c] = dst[c].data();
        buffer.row_stride_in_bytes[c] = size_t(y4m.width);
        buffer.plane_size_in_bytes[c] = dst[c].size();
    }
    PW(pyrowave_decoder_decode_cpu_buffer_synchronous(dec, &buffer));
    pyrowave_decoder_destroy(dec);
    double mae[3]{};
    for (int c = 0; c < 3; c++) {
        uint64_t samples = 0, error = 0;
        for (int eye = 0; eye < 2; ++eye) {
            int min_v = 255, max_v = 0;
            for (int y = 3; y < y4m.height; y += 7) {
                for (int x = 5; x < y4m.width / 2; x += 11) {
                    size_t offset = size_t(y) * y4m.width + eye * (y4m.width / 2) + x;
                    int v = dst[c][offset];
                    min_v = (std::min)(min_v, v);
                    max_v = (std::max)(max_v, v);
                    error += std::abs(v - src[c][offset]);
                    samples++;
                }
            }
            if (max_v - min_v < 16) {
                fprintf(stderr, "constant/missing decoded plane %d in eye %d\n", c, eye);
                return 1;
            }
        }
        mae[c] = double(error) / samples;
        if (mae[c] > 65.) {
            fprintf(stderr, "decoded plane %d too far from the synthetic chart\n", c);
            return 1;
        }
    }
    printf("P4PW_GPU_DECODE {\"width\":%d,\"height\":%d,\"bytes\":%u,\"mae\":[%.4f,%.4f,%.4f]}\n",
        y4m.width, y4m.height, len, mae[0], mae[1], mae[2]);
    return 0;
}
#endif

#ifdef P4PW_SYNTHETIC_INSET
#include "inset_probe.h"
#endif

} // namespace

int main(int argc, char **argv) {
    if (argc < 4) {
        fprintf(stderr, "usage: %s <in.y4m> <out.wave> <max_bytes_per_frame> [frame_count]\n", argv[0]);
        return 1;
    }
    const char *in_path = argv[1];
    const char *out_path = argv[2];
    const size_t max_bytes = strtoull(argv[3], nullptr, 0);
#ifdef P4PW_SYNTHETIC_ROI
    const bool decode_only = !strcmp(argv[3], "--decode");
#ifdef P4PW_SYNTHETIC_INSET
    const bool decode_atlas = !strcmp(argv[3], "--decode-inset");
    if (!decode_atlas)
#endif
    if (!decode_only && (!max_bytes || max_bytes > (64u << 20))) return 1;
#endif
    const int frame_limit = argc > 4 ? atoi(argv[4]) : 0;
    // PYROWAVE_CPU_PATH=1 encodes the identical NV12 bytes through the CPU entry point instead of
    // the imported D3D11 image. Same data, different pyrowave path -- bisects "is my NV12 wrong"
    // from "is the 2-plane GPU view path wrong".
    const bool cpu_path = [] {
        const char *e = getenv("PYROWAVE_CPU_PATH");
        return e && *e && *e != '0';
    }();
    printf("encode path: %s\n", cpu_path ? "CPU (NV12 buffers)" : "GPU (imported D3D11 image)");

    Y4M y4m;
    if (!y4m.open(in_path)) return 1;
    const int width = y4m.width, height = y4m.height;
    printf("input %dx%d  %d/%d fps  budget %zu bytes/frame\n",
           width, height, y4m.fps_num, y4m.fps_den, max_bytes);

    // --- D3D11, on the same adapter PyroWave will be matched to by LUID.
    IDXGIFactory1 *factory = nullptr;
    IDXGIAdapter *adapter = nullptr;
    HR(CreateDXGIFactory1(__uuidof(IDXGIFactory1), (void **)&factory));
    DXGI_ADAPTER_DESC adapter_desc{};
#ifdef P4PW_SYNTHETIC_ROI
    // Do not silently run on the iGPU or Microsoft software adapter.
    for (UINT i = 0; factory->EnumAdapters(i, &adapter) == S_OK; ++i) {
        HR(adapter->GetDesc(&adapter_desc));
        if (adapter_desc.VendorId == 0x1002 &&
            wcsstr(adapter_desc.Description, L"Radeon RX 9070 XT")) break;
        adapter->Release();
        adapter = nullptr;
    }
    if (!adapter) { fprintf(stderr, "RX 9070 XT not available to DXGI\n"); return 1; }
#else
    HR(factory->EnumAdapters(0, &adapter));
    HR(adapter->GetDesc(&adapter_desc));
#endif
    printf("adapter: %ls\n", adapter_desc.Description);

    ID3D11Device *device = nullptr;
    ID3D11DeviceContext *context = nullptr;
    HR(D3D11CreateDevice(adapter, D3D_DRIVER_TYPE_UNKNOWN, nullptr, 0, nullptr, 0,
                         D3D11_SDK_VERSION, &device, nullptr, &context));
    ID3D11Device5 *device5 = nullptr;
    ID3D11DeviceContext4 *context4 = nullptr;
    HR(device->QueryInterface(__uuidof(ID3D11Device5), (void **)&device5));
    HR(context->QueryInterface(__uuidof(ID3D11DeviceContext4), (void **)&context4));

    static_assert(sizeof(LUID) == sizeof(pyrowave_luid), "LUID size mismatch");
    pyrowave_device pyro = nullptr;
    pyrowave_luid expected{};
    memcpy(expected.luid, &adapter_desc.AdapterLuid, sizeof(expected.luid));
#ifdef P4PW_SYNTHETIC_INSET
    PW(pyrowave_create_device_by_compat_with_priority(
        adapter_desc.VendorId, adapter_desc.DeviceId, nullptr, nullptr, &expected, 1, &pyro));
#else
    PW(pyrowave_create_device_by_compat(
        adapter_desc.VendorId, adapter_desc.DeviceId, nullptr, nullptr, &expected, &pyro));
#endif
    printf("pyrowave device created (LUID-matched)\n");
#ifdef P4PW_SYNTHETIC_ROI
    printf("P4PW_GPU_ADAPTER AMD Radeon RX 9070 XT (DXGI/Vulkan matched)\n");
#ifdef P4PW_SYNTHETIC_INSET
    if (decode_atlas) {
        const int result = decode_inset(pyro, device5, context, y4m, out_path);
        pyrowave_device_destroy(pyro);
        return result;
    }
#endif
    if (decode_only) {
        const int result = decode_chart(pyro, y4m, out_path);
        pyrowave_device_destroy(pyro);
        return result;
    }
    PW(pyrowave_device_set_queue_type(pyro, VK_QUEUE_COMPUTE_BIT));
#endif

    // --- The shared NV12 texture PyroWave reads, and a staging texture to fill it from.
    D3D11_TEXTURE2D_DESC desc = {};
    desc.Width = width;
    desc.Height = height;
    desc.MipLevels = 1;
    desc.ArraySize = 1;
    desc.Format = DXGI_FORMAT_NV12;
    desc.SampleDesc.Count = 1;
    desc.Usage = D3D11_USAGE_DEFAULT;
    desc.BindFlags = D3D11_BIND_SHADER_RESOURCE;
    desc.MiscFlags = D3D11_RESOURCE_MISC_SHARED | D3D11_RESOURCE_MISC_SHARED_NTHANDLE;
    ID3D11Texture2D *shared_tex = nullptr;
    if (!y4m.chroma444) HR(device5->CreateTexture2D(&desc, nullptr, &shared_tex));

    D3D11_TEXTURE2D_DESC staging_desc = desc;
    staging_desc.Usage = D3D11_USAGE_STAGING;
    staging_desc.BindFlags = 0;
    staging_desc.MiscFlags = 0;
    staging_desc.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
    ID3D11Texture2D *staging_tex = nullptr;
    if (!y4m.chroma444) HR(device5->CreateTexture2D(&staging_desc, nullptr, &staging_tex));

    // PYROWAVE_READBACK=1 copies the shared texture back and dumps it as a y4m, to prove whether
    // the texture PyroWave reads actually holds the frame. Attributes chroma faults to the upload
    // rather than to the codec.
    const bool readback_mode = [] {
        const char *e = getenv("PYROWAVE_READBACK");
        return e && *e && *e != '0';
    }();
    D3D11_TEXTURE2D_DESC rb_desc = staging_desc;
    rb_desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    ID3D11Texture2D *readback_tex = nullptr;
    if (readback_mode)
        HR(device5->CreateTexture2D(&rb_desc, nullptr, &readback_tex));
    FILE *rb_out = nullptr;
    if (readback_mode) {
        rb_out = fopen("readback.y4m", "wb");
        if (!rb_out) { fprintf(stderr, "cannot open readback.y4m\n"); return 1; }
        fprintf(rb_out, "YUV4MPEG2 W%d H%d F%d:%d Ip A1:1 C420mpeg2\n",
                width, height, y4m.fps_num, y4m.fps_den);
    }

    // --- Import the shared texture as a PyroWave external image.
    VkImageCreateInfo ici = { VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO };
    ici.imageType = VK_IMAGE_TYPE_2D;
    ici.extent = { uint32_t(width), uint32_t(height), 1u };
    ici.mipLevels = 1;
    ici.arrayLayers = 1;
    // MUTABLE is required to take per-plane views of a planar format.
    ici.flags = VK_IMAGE_CREATE_MUTABLE_FORMAT_BIT;
    ici.usage = VK_IMAGE_USAGE_SAMPLED_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT
              | VK_IMAGE_USAGE_TRANSFER_DST_BIT;
    ici.format = VK_FORMAT_G8_B8R8_2PLANE_420_UNORM; // matches DXGI_FORMAT_NV12
    ici.samples = VK_SAMPLE_COUNT_1_BIT;
    ici.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
    ici.tiling = VK_IMAGE_TILING_OPTIMAL;

    pyrowave_image pyro_img = nullptr;
    pyrowave_gpu_buffers buffers = {};
    if (!y4m.chroma444) {
        HANDLE shared_handle = nullptr;
        IDXGIResource1 *res1 = nullptr;
        HR(shared_tex->QueryInterface(__uuidof(IDXGIResource1), (void **)&res1));
        HR(res1->CreateSharedHandle(nullptr, GENERIC_ALL, nullptr, &shared_handle));
        pyrowave_image_create_info img_info = {};
        img_info.device = pyro;
        img_info.external_handle = (pyrowave_os_handle)shared_handle;
        img_info.handle_type = VK_EXTERNAL_MEMORY_HANDLE_TYPE_D3D11_TEXTURE_BIT;
        img_info.image_create_info = &ici;
        PW(pyrowave_image_create(&img_info, &pyro_img));
        printf("imported D3D11 NV12 texture as pyrowave_image\n");

        // NV12 is 2-plane; the helper synthesises the third plane with a component swizzle.
        const VkImageAspectFlagBits aspects[3] = {
            VK_IMAGE_ASPECT_PLANE_0_BIT, VK_IMAGE_ASPECT_PLANE_1_BIT, VK_IMAGE_ASPECT_PLANE_2_BIT
        };
        for (int i = 0; i < 3; i++)
            PW(pyrowave_image_get_image_view(pyro_img, aspects[i], VK_IMAGE_USAGE_SAMPLED_BIT,
                                             &buffers.planes[i]));
        // PYROWAVE_NV12_HALF=1 rewrites the NV12 chroma views to the chroma plane's own extent.
        // The helper reports the luma extent for these, which is what the docs specify for a plane
        // view -- but native extents are what the separate-image path needs, so this tests whether
        // the helper's value is right for 2-plane chroma.
        if (getenv("PYROWAVE_NV12_HALF")) {
            for (int i = 1; i < 3; i++) {
                buffers.planes[i].width = uint32_t(width / 2);
                buffers.planes[i].height = uint32_t(height / 2);
            }
            printf("NV12 chroma views overridden to %dx%d\n", width / 2, height / 2);
        }
        for (int i = 0; i < 3; i++) {
            const pyrowave_image_view &v = buffers.planes[i];
            printf("plane[%d]: %ux%u img_fmt=%d view_fmt=%d aspect=0x%x swizzle=%d layout=%d mip=%u layer=%u\n",
                   i, v.width, v.height, (int)v.image_format, (int)v.view_format,
                   (unsigned)v.aspect, (int)v.swizzle, (int)v.layout, v.mip_level, v.layer);
        }
        res1->Release();
    }

    // PYROWAVE_3PLANE=1 imports three separate single-component textures (Y full-res, Cb and Cr
    // at half-res) instead of one NV12 texture. This is the layout the working CLI uses, so it
    // distinguishes "imported images are broken" from "2-plane chroma views are broken".
    const bool three_plane = [] {
        const char *e = getenv("PYROWAVE_3PLANE");
        return e && *e && *e != '0';
    }();
    pyrowave_image plane_images[3] = {};
    ID3D11Texture2D *plane_tex[3] = {};
    ID3D11Texture2D *plane_staging[3] = {};
    if (three_plane) {
        for (int i = 0; i < 3; i++) {
            D3D11_TEXTURE2D_DESC pd = desc;
            pd.Format = DXGI_FORMAT_R8_UNORM;
#ifdef P4PW_SYNTHETIC_INSET
            if (getenv("P4PW_SYNTH_INSET_EYE")) pd.BindFlags |= D3D11_BIND_RENDER_TARGET;
#endif
            pd.Width = i == 0 ? width : y4m.chroma_width();
            pd.Height = i == 0 ? height : y4m.chroma_height();
            HR(device5->CreateTexture2D(&pd, nullptr, &plane_tex[i]));
            D3D11_TEXTURE2D_DESC sd = pd;
            sd.Usage = D3D11_USAGE_STAGING;
            sd.BindFlags = 0;
            sd.MiscFlags = 0;
            sd.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
            HR(device5->CreateTexture2D(&sd, nullptr, &plane_staging[i]));
        }
        for (int i = 0; i < 3; i++) {
            HANDLE h = nullptr;
            IDXGIResource1 *r1 = nullptr;
            HR(plane_tex[i]->QueryInterface(__uuidof(IDXGIResource1), (void **)&r1));
            HR(r1->CreateSharedHandle(nullptr, GENERIC_ALL, nullptr, &h));
            VkImageCreateInfo pi = ici;
            pi.format = VK_FORMAT_R8_UNORM;
            pi.flags = 0;
            pi.extent = { uint32_t(i == 0 ? width : y4m.chroma_width()),
                          uint32_t(i == 0 ? height : y4m.chroma_height()), 1u };
            pyrowave_image_create_info pinfo = {};
            pinfo.device = pyro;
            pinfo.external_handle = (pyrowave_os_handle)h;
            pinfo.handle_type = VK_EXTERNAL_MEMORY_HANDLE_TYPE_D3D11_TEXTURE_BIT;
            pinfo.image_create_info = &pi;
            pyrowave_image &pimg = plane_images[i];
            PW(pyrowave_image_create(&pinfo, &pimg));
            r1->Release();
            PW(pyrowave_image_get_image_view(pimg, VK_IMAGE_ASPECT_PLANE_0_BIT,
                                             VK_IMAGE_USAGE_SAMPLED_BIT, &buffers.planes[i]));
            // PYROWAVE_LUMA_EXTENT=1 forces the chroma views to report the luma extent. The
            // docs specify that for a plane view of a planar image; for three separate images
            // the natural reading is each image's own extent. Which one pyrowave wants is the
            // thing under test.
            if (getenv("PYROWAVE_LUMA_EXTENT")) {
                buffers.planes[i].width = uint32_t(width);
                buffers.planes[i].height = uint32_t(height);
            }
            printf("3plane[%d]: %ux%u view_fmt=%d aspect=0x%x swz=%d layout=%d\n", i,
                   buffers.planes[i].width, buffers.planes[i].height,
                   (int)buffers.planes[i].view_format, (unsigned)buffers.planes[i].aspect,
                   (int)buffers.planes[i].swizzle, (int)buffers.planes[i].layout);
        }
    }

    pyrowave_encoder_create_info enc_info = {};
    enc_info.device = pyro;
#ifdef P4PW_SYNTHETIC_ROI
    // PICO regression: real R8 import only; no source from a headset or desktop.
    if (!y4m.chroma444 || !three_plane || (width | height) % 32) return 1;
    if (getenv("P4PW_SYNTH_ROI") && (width != 3840 || height != 1920)) return 1;
    enc_info.wavelet = PYROWAVE_WAVELET_CDF53;
#endif
    enc_info.width = width;
    enc_info.height = height;
    enc_info.chroma = y4m.chroma444 ? PYROWAVE_CHROMA_SUBSAMPLING_444
                                    : PYROWAVE_CHROMA_SUBSAMPLING_420;
    printf("encoder chroma: %s\n", y4m.chroma444 ? "4:4:4" : "4:2:0");
    if (y4m.chroma444 && (cpu_path || readback_mode)) {
        // Both of those paths go through NV12, which cannot represent full-resolution chroma.
        // Failing loudly beats quietly measuring the wrong thing.
        fprintf(stderr, "PYROWAVE_CPU_PATH and PYROWAVE_READBACK are 4:2:0 only\n");
        return 1;
    }
    if (y4m.chroma444 && !three_plane) {
        fprintf(stderr, "4:4:4 needs PYROWAVE_3PLANE=1; NV12 cannot carry it\n");
        return 1;
    }
    pyrowave_encoder enc = nullptr;
    PW(pyrowave_encoder_create(&enc_info, &enc));

    // Match the PDF2 producer. Leave other probes on CPU event ordering.
    ID3D11Fence *fence = nullptr;
    pyrowave_sync_object timeline = nullptr;
#ifdef P4PW_SYNTHETIC_INSET
    // Resolve the additive exports at runtime so the same probe can
    // decode and benchmark the original DLL from before this change.
    auto module = GetModuleHandleW(L"libpyrowave-shared-0.dll");
    auto submit_pdf2 = reinterpret_cast<decltype(&pyrowave_encoder_encode_gpu_pdf2)>(
        GetProcAddress(module, "pyrowave_encoder_encode_gpu_pdf2"));
    auto get_pdf2 = reinterpret_cast<decltype(&pyrowave_encoder_get_pdf2_frame)>(
        GetProcAddress(module, "pyrowave_encoder_get_pdf2_frame"));
    const bool pdf2 = submit_pdf2 && get_pdf2 && !getenv("P4PW_SYNTH_LEGACY") &&
                      (getenv("P4PW_SYNTH_INSET_EYE") || getenv("P4PW_SYNTH_PDF2"));
    printf("P4PW_GPU_PACKET %s\n", pdf2 ? "pdf2" : "legacy");
    const char* sync = getenv("ALVR_P4PW_GPU_SYNC");
    const bool overlap = !sync || strcmp(sync, "0") != 0;
    const bool bench = getenv("P4PW_SYNTH_BENCH") != nullptr;
    const bool profile = getenv("PYROWAVE_ENCODE_STAGES") != nullptr;
    HR(device5->CreateFence(0, overlap ? D3D11_FENCE_FLAG_SHARED : D3D11_FENCE_FLAG_NONE,
                            __uuidof(ID3D11Fence), (void **)&fence));
    if (overlap) {
        HANDLE handle = nullptr;
        HR(fence->CreateSharedHandle(nullptr, GENERIC_ALL, nullptr, &handle));
        pyrowave_sync_object_create_info info{pyro, reinterpret_cast<pyrowave_os_handle>(handle),
            VK_EXTERNAL_SEMAPHORE_HANDLE_TYPE_D3D12_FENCE_BIT, VK_SEMAPHORE_TYPE_TIMELINE, 0};
        PW(pyrowave_sync_object_create(&info, &timeline));
    }
    printf("P4PW_GPU_SYNC %s priority=%d\n", timeline ? "timeline" : "event",
           pyrowave_device_get_queue_priority(pyro));
#else
    constexpr bool bench = false;
    HR(device5->CreateFence(0, D3D11_FENCE_FLAG_NONE, __uuidof(ID3D11Fence), (void **)&fence));
#endif
    HANDLE fence_event = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    uint64_t fence_value = 0;

    if (!fence_event) return 1;
    const auto completed = [&]() {
        return WaitForSingleObject(fence_event, 10'000) == WAIT_OBJECT_0 &&
               fence->GetCompletedValue() == fence_value && device->GetDeviceRemovedReason() == S_OK;
    };

    FILE *out = fopen(out_path, "wb");
    if (!out) { fprintf(stderr, "cannot open %s\n", out_path); return 1; }
    fwrite("PYROWAVE", 1, 8, out);
    const int32_t params[8] = {
        width, height,
        y4m.chroma444 ? 1 : 0, // YUV4MPEGFile::Format: YUV444P / YUV420P
        y4m.chroma444 ? 1 : 0, // ChromaSubsampling: Chroma444 / Chroma420
        y4m.full_range ? 1 : 0,
        y4m.fps_num, y4m.fps_den, 0
    };
    fwrite(params, sizeof(params), 1, out);

    std::vector<uint8_t> bitstream(max_bytes * 2 + (1u << 20));
    std::vector<uint8_t> y, uv;
    int frames = 0;
    size_t total_bytes = 0;

    std::vector<uint8_t> cb, cr;
    bool draws_inset = false;
#ifdef P4PW_SYNTHETIC_INSET
    InsetCharts inset;
    std::vector<uint8_t> transport(bench ? max_bytes + 48 : 0);
    HANDLE timer = nullptr;
    if (bench && getenv("P4PW_SYNTH_90HZ")) {
        timer = CreateWaitableTimerExW(nullptr, nullptr, CREATE_WAITABLE_TIMER_HIGH_RESOLUTION, TIMER_ALL_ACCESS);
        if (!timer) return 1;
    }
    auto next_start = ProbeClock::now();
    draws_inset = getenv("P4PW_SYNTH_INSET_EYE") != nullptr;
    if (draws_inset && (width != pico_inset::Width || height != pico_inset::Height
        || !three_plane || !y4m.chroma444 || frame_limit < 2 || inset.Initialize(device, plane_tex))) return 1;
#endif
    while (draws_inset ? frames < frame_limit : y4m.read_planes(y, cb, cr)) {
        // NV12 can only carry 4:2:0, so build it from the planes and only upload it when the
        // source is subsampled. The 3-plane path handles both.
        if (!y4m.chroma444) {
            uv.resize(cb.size() * 2);
            for (size_t i = 0; i < cb.size(); i++) { uv[2 * i] = cb[i]; uv[2 * i + 1] = cr[i]; }
        }

        D3D11_MAPPED_SUBRESOURCE mapped;
        if (!y4m.chroma444) {
        HR(context->Map(staging_tex, 0, D3D11_MAP_WRITE, 0, &mapped));
        uint8_t *dst = static_cast<uint8_t *>(mapped.pData);
        for (int r = 0; r < height; r++)
            memcpy(dst + size_t(r) * mapped.RowPitch, y.data() + size_t(r) * width, width);
        uint8_t *dst_uv = dst + size_t(mapped.RowPitch) * height;
        for (int r = 0; r < height / 2; r++)
            memcpy(dst_uv + size_t(r) * mapped.RowPitch, uv.data() + size_t(r) * width, width);
        if (frames == 0) {
            // The UV plane offset is the one thing about the NV12 staging layout that is not
            // guaranteed; print it rather than trust it.
            printf("staging: RowPitch=%u DepthPitch=%u  expected_uv_offset=%zu  "
                   "depth_if_tight=%zu\n",
                   mapped.RowPitch, mapped.DepthPitch,
                   size_t(mapped.RowPitch) * height,
                   size_t(mapped.RowPitch) * height * 3 / 2);
        }
        context->Unmap(staging_tex, 0);
        }

#ifdef P4PW_SYNTHETIC_INSET
        if (timer) {
            const auto now = ProbeClock::now();
            if (next_start > now) {
                LARGE_INTEGER due{};
                due.QuadPart = -1 - std::chrono::duration_cast<std::chrono::nanoseconds>(next_start - now).count() / 100;
                if (!SetWaitableTimer(timer, &due, 0, nullptr, nullptr, FALSE) ||
                    WaitForSingleObject(timer, 1000) != WAIT_OBJECT_0) return 1;
            }
            next_start = (now > next_start ? now : next_start) + std::chrono::nanoseconds(1'000'000'000 / 90);
        }
        const auto atlas_started = ProbeClock::now();
        if (draws_inset && !inset.Render(context)) return 1;
#endif
        if (three_plane && !draws_inset) {
            const int chroma_w = y4m.chroma_width(), chroma_h = y4m.chroma_height();
            const uint8_t *srcs[3] = { y.data(), cb.data(), cr.data() };
            for (int i = 0; i < 3; i++) {
                const int pw = i == 0 ? width : chroma_w;
                const int ph = i == 0 ? height : chroma_h;
                D3D11_MAPPED_SUBRESOURCE pm;
                HR(context->Map(plane_staging[i], 0, D3D11_MAP_WRITE, 0, &pm));
                for (int r = 0; r < ph; r++)
                    memcpy(static_cast<uint8_t *>(pm.pData) + size_t(r) * pm.RowPitch,
                           srcs[i] + size_t(r) * pw, pw);
                context->Unmap(plane_staging[i], 0);
                context->CopyResource(plane_tex[i], plane_staging[i]);
            }
        }
        if (!y4m.chroma444) context->CopyResource(shared_tex, staging_tex);
        HR(context4->Signal(fence, ++fence_value));
        context->Flush();
        HR(fence->SetEventOnCompletion(fence_value, fence_event));
        if (!timeline && !completed()) return 1;
#ifdef P4PW_SYNTHETIC_INSET
        auto checked = ProbeClock::now();
#endif

        if (readback_mode) {
            context->CopyResource(readback_tex, shared_tex);
            context->Flush();
            D3D11_MAPPED_SUBRESOURCE rb;
            HR(context->Map(readback_tex, 0, D3D11_MAP_READ, 0, &rb));
            const uint8_t *src = static_cast<const uint8_t *>(rb.pData);
            fprintf(rb_out, "FRAME\n");
            for (int r = 0; r < height; r++)
                fwrite(src + size_t(r) * rb.RowPitch, 1, width, rb_out);
            // De-interleave NV12 chroma back to I420 so it can be compared against the source.
            const uint8_t *src_uv = src + size_t(rb.RowPitch) * height;
            std::vector<uint8_t> cb(size_t(width / 2) * (height / 2));
            std::vector<uint8_t> cr(cb.size());
            for (int r = 0; r < height / 2; r++)
                for (int c = 0; c < width / 2; c++) {
                    cb[size_t(r) * (width / 2) + c] = src_uv[size_t(r) * rb.RowPitch + 2 * c];
                    cr[size_t(r) * (width / 2) + c] = src_uv[size_t(r) * rb.RowPitch + 2 * c + 1];
                }
            fwrite(cb.data(), 1, cb.size(), rb_out);
            fwrite(cr.data(), 1, cr.size(), rb_out);
            context->Unmap(readback_tex, 0);
        }

#ifdef P4PW_SYNTHETIC_ROI
        const auto encode_started = std::chrono::steady_clock::now();
#endif
        pyrowave_rate_control rc = {};
        rc.maximum_bitstream_size = max_bytes;
        if (cpu_path) {
            pyrowave_cpu_buffer cpu = {};
            cpu.data[0] = y.data();
            cpu.data[1] = uv.data();
            cpu.row_stride_in_bytes[0] = size_t(width);
            cpu.row_stride_in_bytes[1] = size_t(width);
            cpu.plane_size_in_bytes[0] = size_t(width) * height;
            cpu.plane_size_in_bytes[1] = size_t(width) * height / 2;
            cpu.width = width;
            cpu.height = height;
            cpu.format = PYROWAVE_CPU_BUFFER_FORMAT_NV12;
            PW(pyrowave_encoder_encode_cpu_synchronous(enc, &cpu, &rc));
        } else {
            // An imported image needs an explicit ownership acquire/release: pyrowave performs no
            // layout transitions of its own in the GPU paths, and the views declare GENERAL.
            // Without this, luma survives but chroma is read wrong -- planes carry different
            // compression metadata, so the layout mismatch shows up on chroma first.
            pyrowave_gpu_external_reference refs[3] = {};
            pyrowave_gpu_sync_operation acquire = {};
            acquire.num_images = three_plane ? 3 : 1;
            for (unsigned i = 0; i < acquire.num_images; ++i)
                refs[i] = { three_plane ? plane_images[i] : pyro_img, VK_QUEUE_FAMILY_EXTERNAL };
            acquire.images = refs;
            pyrowave_gpu_sync_operation release = acquire;
#ifdef P4PW_SYNTHETIC_INSET
            if (timeline) acquire.sync = {pyrowave_sync_object_get_semaphore(timeline), fence_value};
#endif
#ifdef P4PW_SYNTHETIC_ROI
            pyrowave_frame_roi_v1 roi{};
            roi.struct_size = sizeof(roi);
            roi.version = roi.geometry_id = roi.frame_seq = 1;
            for (unsigned i = 0; i < 2; ++i) {
                roi.grid[i] = 137;
                roi.eye_coded[i] = 1920;
                roi.aligned_center[i] = 1.f - 411.f / 2048.f;
                roi.edge_ratio[i] = 1.5f;
                roi.valid_extent[i] = (roi.aligned_center[i] + (1.f - roi.aligned_center[i]) / 1.5f) * 2048.f;
                roi.protected_radius_xy[i] = i ? .25f : .28f;
                roi.transition_xy[i] = .12f;
            }
            roi.chroma_hf_strength = .85f;
#ifdef P4PW_SYNTHETIC_INSET
            if (pdf2)
                PW(submit_pdf2(enc, &acquire, &release, &buffers, &rc));
            else
#endif
                PW(pyrowave_encoder_encode_gpu_roi_v1(enc, &acquire, &release, &buffers, &rc,
                    getenv("P4PW_SYNTH_ROI") ? &roi : nullptr));
#else
            PW(pyrowave_encoder_encode_gpu_synchronous(enc, &acquire, &release, &buffers, &rc));
#endif
        }

#ifdef P4PW_SYNTHETIC_INSET
        if (timeline) {
            if (!completed()) return 1;
            checked = ProbeClock::now();
        }
        // Only the stage probe separates the GPU wait from the CPU metadata scan.
        if (!pdf2 && profile) {
            const void *stream, *meta;
            size_t bytes, meta_bytes;
            PW(pyrowave_encoder_get_mapped_raw_bitstream(enc, &stream, &bytes, &meta, &meta_bytes));
        }
        const auto count_start = ProbeClock::now();
#endif
        const void* packet = nullptr;
        size_t packet_bytes = 0;
#ifdef P4PW_SYNTHETIC_INSET
        auto packet_start = count_start;
        if (pdf2) {
            PW(get_pdf2(enc, &packet, &packet_bytes));
            packet_start = ProbeClock::now();
        } else
#endif
        {
            size_t num_packets = 0;
            PW(pyrowave_encoder_compute_num_packets(enc, bitstream.size(), &num_packets));
#ifdef P4PW_SYNTHETIC_INSET
            packet_start = ProbeClock::now();
#endif
            std::vector<pyrowave_packet> packets(num_packets ? num_packets : 1);
            size_t out_packets = 0;
            PW(pyrowave_encoder_packetize(enc, packets.data(), bitstream.size(), &out_packets,
                                          bitstream.data(), bitstream.size()));
            if (out_packets != 1) {
                fprintf(stderr, "expected a single whole-frame packet, got %zu\n", out_packets);
                return 1;
            }
            packet = bitstream.data() + packets[0].offset;
            packet_bytes = packets[0].size;
        }
#ifdef P4PW_SYNTHETIC_ROI
        const auto done = std::chrono::steady_clock::now();
        const double wall_ms = std::chrono::duration<double, std::milli>(done - encode_started).count();
#ifdef P4PW_SYNTHETIC_INSET
        const auto ms = [](auto t) { return std::chrono::duration<double, std::milli>(t).count(); };
        if (packet_bytes > max_bytes || !packet) return 1;
        // Model the remaining synchronous codec copy in pack_dfe. Keep it
        // separate from packetization and outside file I/O and query reads.
        if (bench) memcpy(transport.data() + 48, packet, packet_bytes);
        const auto copied = ProbeClock::now();
        if (bench) packet = transport.data() + 48;
        if (draws_inset) {
            const auto gpu_ms = inset.GpuMilliseconds(context);
            if (gpu_ms <= 0) return 1;
            printf("P4PW_GPU_ATLAS {\"frame\":%d,\"gpu_ms\":%.5f,\"fence_ms\":%.5f,"
                   "\"count_ms\":%.5f,\"packet_ms\":%.5f,\"total_ms\":%.5f,\"with_copy_ms\":%.5f}\n",
                   frames, gpu_ms, ms(checked - atlas_started), ms(packet_start - count_start),
                   ms(done - packet_start), ms(done - atlas_started), ms(copied - atlas_started));
            if (frames + 1 == frame_limit &&
                save_planes(device, context, plane_tex, std::string(out_path) + ".y4m")) return 1;
        }
        if (bench && frames == frame_limit / 4)
            pyrowave_device_report_performance_stats(pyro, [](void*, const char*) {}, nullptr, true);
#endif
        double gpu_ms = 0;
        PW(pyrowave_encoder_get_gpu_encode_ms(enc, &gpu_ms));
        if (!std::isfinite(gpu_ms) || gpu_ms <= 0 || packet_bytes > max_bytes) {
            fprintf(stderr, "invalid GPU timer or encoder budget: %zu > %zu\n", packet_bytes, max_bytes);
            return 1;
        }
        printf("P4PW_GPU_ENCODE {\"frame\":%d,\"width\":%d,\"height\":%d,\"cap_bytes\":%zu,"
               "\"bytes\":%zu,\"gpu_ms\":%.4f,\"wall_ms\":%.4f}\n", frames,
               width, height, max_bytes, packet_bytes, gpu_ms, wall_ms);
#endif
        const uint32_t size32 = uint32_t(packet_bytes);
        if (!bench || frames + 1 == frame_limit) {
            fwrite(&size32, sizeof(size32), 1, out);
            fwrite(packet, 1, packet_bytes, out);
        }
        total_bytes += packet_bytes;
        frames++;
        if (frame_limit && frames >= frame_limit) break;
    }

    fclose(out);
    if (rb_out) { fclose(rb_out); printf("wrote readback.y4m\n"); }
    printf("encoded %d frame(s), %zu bytes total, %.1f bytes/frame avg\n",
           frames, total_bytes, frames ? double(total_bytes) / frames : 0.0);
    if (frames) {
        const double mbps = double(total_bytes) / frames * 8.0
                          * (double(y4m.fps_num) / y4m.fps_den) / 1e6;
        printf("=> %.1f Mbps at %d/%d fps\n", mbps, y4m.fps_num, y4m.fps_den);
    }

#ifdef P4PW_SYNTHETIC_INSET
    if (bench) pyrowave_device_report_performance_stats(pyro, [](void*, const char* msg) {
        if (strstr(msg, " ms per frame")) printf("P4PW_GPU_STAGE %s\n", msg);
    }, nullptr, false);
    if (timeline) pyrowave_sync_object_destroy(timeline);
    if (timer) CloseHandle(timer);
#endif
    pyrowave_encoder_destroy(enc);
    for (auto img : plane_images) if (img) pyrowave_image_destroy(img);
    if (pyro_img) pyrowave_image_destroy(pyro_img);
    pyrowave_device_destroy(pyro);
    return frames > 0 ? 0 : 1;
}
