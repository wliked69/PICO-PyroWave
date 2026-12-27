// Included by the synthetic Windows probe only. No display capture, XR, or VR driver.
using Microsoft::WRL::ComPtr;
using ProbeClock = std::chrono::steady_clock;
static double probe_ms(ProbeClock::time_point start) {
    return std::chrono::duration<double, std::milli>(ProbeClock::now() - start).count();
}

struct InsetCharts {
    pico_inset::Atlas atlas;
    pico_inset::Crops crops{};
    ComPtr<ID3D11Query> disjoint, start, end;
    int width = 0, height = 0;

    int Initialize(ID3D11Device* device, ID3D11Texture2D* const planes[3]) {
        const char* value = getenv("P4PW_SYNTH_INSET_EYE");
        if (!value || sscanf_s(value, "%dx%d", &width, &height) != 2
            || width < 2304 || width > 6000 || height < 2304 || height > 6000) return 1;
        crops = {{{77, 123}, {uint16_t(width - 2304), uint16_t(height - 2304 - 19)}}};
        // Public asymmetric synthetic sRGB: slanted coarse features, high-frequency detail,
        // distinguishable top/bottom and opposite chroma biases in the two eyes.
        std::vector<uint32_t> pixels(size_t(2 * width) * height);
        for (int y = 0; y < height; ++y)
            for (int eye = 0; eye < 2; ++eye)
                for (int x = 0; x < width; ++x) {
                    const int fine = ((x / 13 + y / 7) & 1) * 54;
                    const int band = ((x / 137 + y / 211) & 1) * 42;
                    const uint32_t r = 44 + fine + band + (eye ? 0 : 56);
                    const uint32_t g = 30 + fine + ((x / 63 + y / 97) & 1) * 68;
                    const uint32_t b = 68 + fine + ((x / 89 + y / 29) & 1) * 51 + eye * 48;
                    pixels[size_t(y) * (2 * width) + eye * width + x] =
                        r | (g << 8) | (b << 16) | 0xff000000u;
                }
        D3D11_TEXTURE2D_DESC desc{};
        desc.Width = 2 * width;
        desc.Height = height;
        desc.MipLevels = desc.ArraySize = desc.SampleDesc.Count = 1;
        desc.Format = DXGI_FORMAT_R8G8B8A8_UNORM_SRGB;
        desc.Usage = D3D11_USAGE_IMMUTABLE;
        desc.BindFlags = D3D11_BIND_SHADER_RESOURCE;
        const D3D11_SUBRESOURCE_DATA data{pixels.data(), UINT(2 * width * 4), 0};
        ComPtr<ID3D11Texture2D> source;
        HR(device->CreateTexture2D(&desc, &data, source.GetAddressOf()));
        ComPtr<ID3DBlob> errors;
        const HRESULT result = atlas.Initialize(device, source.Get(), planes, 0.09f, errors.GetAddressOf());
        if (FAILED(result) && errors)
            fprintf(stderr, "FAILED Inset HLSL: %s\n", static_cast<const char*>(errors->GetBufferPointer()));
        HR(result);
        D3D11_QUERY_DESC q{};
        q.Query = D3D11_QUERY_TIMESTAMP_DISJOINT;
        HR(device->CreateQuery(&q, disjoint.GetAddressOf()));
        q.Query = D3D11_QUERY_TIMESTAMP;
        HR(device->CreateQuery(&q, start.GetAddressOf()));
        HR(device->CreateQuery(&q, end.GetAddressOf()));
        return 0;
    }

    bool Render(ID3D11DeviceContext* ctx) {
        ctx->Begin(disjoint.Get());
        ctx->End(start.Get());
        const bool ok = atlas.Render(ctx, crops);
        ctx->End(end.Get());
        ctx->End(disjoint.Get());
        return ok;
    }

    double GpuMilliseconds(ID3D11DeviceContext* ctx) {
        D3D11_QUERY_DATA_TIMESTAMP_DISJOINT rate{};
        uint64_t a = 0, b = 0;
        if (ctx->GetData(disjoint.Get(), &rate, sizeof(rate), 0) != S_OK || rate.Disjoint || !rate.Frequency
            || ctx->GetData(start.Get(), &a, sizeof(a), 0) != S_OK
            || ctx->GetData(end.Get(), &b, sizeof(b), 0) != S_OK || b <= a) return -1;
        return double(b - a) * 1000.0 / double(rate.Frequency);
    }
};

static int save_planes(ID3D11Device* device, ID3D11DeviceContext* ctx,
                       ID3D11Texture2D* const planes[3], const std::string& path) {
    D3D11_TEXTURE2D_DESC desc;
    planes[0]->GetDesc(&desc);
    desc.Usage = D3D11_USAGE_STAGING;
    desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    desc.BindFlags = desc.MiscFlags = 0;
    ComPtr<ID3D11Texture2D> readback;
    HR(device->CreateTexture2D(&desc, nullptr, readback.GetAddressOf()));
    FILE* file = fopen(path.c_str(), "wb");
    if (!file) return 1;
    fprintf(file, "YUV4MPEG2 W%u H%u F90:1 Ip A1:1 C444 XCOLORRANGE=FULL\nFRAME\n", desc.Width, desc.Height);
    for (int c = 0; c < 3; ++c) {
        ctx->CopyResource(readback.Get(), planes[c]);
        D3D11_MAPPED_SUBRESOURCE m{};
        HR(ctx->Map(readback.Get(), 0, D3D11_MAP_READ, 0, &m));
        for (UINT y = 0; y < desc.Height; ++y)
            if (fwrite(static_cast<uint8_t*>(m.pData) + size_t(y)*m.RowPitch, 1, desc.Width, file) != desc.Width)
                return 1;
        ctx->Unmap(readback.Get(), 0);
    }
    return fclose(file) != 0;
}

static int decode_inset(pyrowave_device pyro, ID3D11Device5* device, ID3D11DeviceContext* ctx,
                        Y4M& chart, const char* recovered) {
    constexpr uint32_t width = pico_inset::Width, height = pico_inset::Height;
    constexpr uint32_t packed_w = 3 * width / 2, packed_h = height / 2;
    if (chart.width != width || chart.height != height || !chart.chroma444) return 1;
    FILE* f = fopen(recovered, "rb");
    if (!f) return 1;
    char magic[8];
    uint32_t header[8], n = 0;
    if (fread(magic, sizeof(magic), 1, f) != 1 || memcmp(magic, "PYROWAVE", 8)
        || fread(header, sizeof(header), 1, f) != 1 || header[0] != width || header[1] != height
        || fread(&n, sizeof(n), 1, f) != 1 || n < 8 || n > 8u * 1024 * 1024) return 1;
    std::vector<uint8_t> bitstream(n);
    const bool valid = fread(bitstream.data(), 1, n, f) == n && fgetc(f) == EOF;
    fclose(f);
    if (!valid) return 1;

    // Layout 7 writes all three planes into the SAME device-local RGBA8
    // image. This verifies the packed GPU ABI, not an Android EGL/AHB import.
    D3D11_TEXTURE2D_DESC desc{};
    desc.Width = packed_w;
    desc.Height = packed_h;
    desc.MipLevels = desc.ArraySize = desc.SampleDesc.Count = 1;
    desc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    desc.Usage = D3D11_USAGE_DEFAULT;
    desc.BindFlags = D3D11_BIND_SHADER_RESOURCE | D3D11_BIND_UNORDERED_ACCESS;
    desc.MiscFlags = D3D11_RESOURCE_MISC_SHARED | D3D11_RESOURCE_MISC_SHARED_NTHANDLE;
    ComPtr<ID3D11Texture2D> shared;
    HR(device->CreateTexture2D(&desc, nullptr, shared.GetAddressOf()));
    ComPtr<IDXGIResource1> resource;
    HR(shared.As(&resource));
    HANDLE tex = nullptr;
    HR(resource->CreateSharedHandle(nullptr, GENERIC_ALL, nullptr, &tex));
    VkImageCreateInfo vk{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO};
    vk.imageType = VK_IMAGE_TYPE_2D;
    vk.format = VK_FORMAT_R8G8B8A8_UNORM;
    vk.extent = {packed_w, packed_h, 1};
    vk.mipLevels = vk.arrayLayers = 1;
    vk.samples = VK_SAMPLE_COUNT_1_BIT;
    vk.tiling = VK_IMAGE_TILING_OPTIMAL;
    vk.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
    vk.usage = VK_IMAGE_USAGE_STORAGE_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT | VK_IMAGE_USAGE_SAMPLED_BIT;
    pyrowave_image_create_info imported{pyro, reinterpret_cast<pyrowave_os_handle>(tex),
        VK_EXTERNAL_MEMORY_HANDLE_TYPE_D3D11_TEXTURE_BIT, &vk};
    pyrowave_image image = nullptr;
    PW(pyrowave_image_create(&imported, &image));
    pyrowave_gpu_buffers buffers{};
    for (auto& plane : buffers.planes) {
        plane.image = pyrowave_image_get_handle(image);
        plane.width = packed_w; plane.height = packed_h;
        plane.image_format = plane.view_format = vk.format;
        plane.aspect = VK_IMAGE_ASPECT_COLOR_BIT;
        plane.swizzle = VK_COMPONENT_SWIZZLE_IDENTITY;
        plane.layout = VK_IMAGE_LAYOUT_GENERAL;
    }
    ComPtr<ID3D11Fence> fence;
    HR(device->CreateFence(0, D3D11_FENCE_FLAG_SHARED, __uuidof(ID3D11Fence),
                          reinterpret_cast<void**>(fence.GetAddressOf())));
    HANDLE sem_handle = nullptr;
    HR(fence->CreateSharedHandle(nullptr, GENERIC_ALL, nullptr, &sem_handle));
    pyrowave_sync_object_create_info semaphore{pyro, reinterpret_cast<pyrowave_os_handle>(sem_handle),
        VK_EXTERNAL_SEMAPHORE_HANDLE_TYPE_D3D12_FENCE_BIT, VK_SEMAPHORE_TYPE_TIMELINE, 0};
    pyrowave_sync_object sync = nullptr;
    PW(pyrowave_sync_object_create(&semaphore, &sync));

    pyrowave_decoder_create_info info{pyro, int(width), int(height),
        PYROWAVE_CHROMA_SUBSAMPLING_444, false, PYROWAVE_WAVELET_CDF53};
    pyrowave_decoder decoder = nullptr;
    PW(pyrowave_decoder_create(&info, &decoder));
    PW(pyrowave_decoder_set_cdf53v2(decoder, 7));
    PW(pyrowave_decoder_set_timestamp_recording(decoder, 1));
    pyrowave_gpu_external_reference reference{image, VK_QUEUE_FAMILY_EXTERNAL};
    pyrowave_gpu_sync_operation acquire{&reference, 1, {}};
    pyrowave_gpu_sync_operation release{&reference, 1, {pyrowave_sync_object_get_semaphore(sync), 0}};
    constexpr int runs = 6; // First pass includes pipeline/storage setup.
    double times[runs]{};
    for (int i = 0; i < runs; ++i) {
        // First pass is the original recovered bitstream. For repeated GPU samples
        // change only the 3-bit codec sequence to the following frame number.
        if (i) {
            for (size_t at = 0; at < n;) {
                uint32_t a;
                memcpy(&a, bitstream.data() + at, 4);
                bitstream[at + 3] = uint8_t((bitstream[at + 3] & 0x8f) |
                    (((((a >> 28) & 7) + 1) & 7) << 4));
                at += a >> 31 ? 8 : 4 * ((a >> 16) & 0xfff);
            }
        }
        if (getenv("P4PW_SYNTH_SPARSE")) {
            pyrowave_decoder_clear(decoder);
            PW(pyrowave_decoder_push_pdf2(decoder, bitstream.data(), n, 0));
        } else {
            PW(pyrowave_decoder_push_packet(decoder, bitstream.data(), n));
        }
        if (!pyrowave_decoder_decode_is_ready(decoder, false)) return 1;
        release.sync.value = uint64_t(i + 1);
        const auto start = ProbeClock::now();
        PW(pyrowave_decoder_decode_gpu_buffer(decoder, &acquire, &release, &buffers));
        PW(pyrowave_sync_object_cpu_wait(sync, release.sync.value, 10'000'000'000ull));
        times[i] = probe_ms(start);
    }
    pyrowave_decoder_destroy(decoder);
    pyrowave_device_report_performance_stats(pyro, [](void*, const char* msg) {
        if (strstr(msg, " ms per frame")) printf("P4PW_GPU_DECODE_STAGE %s\n", msg);
    }, nullptr, false);
    std::sort(times+1, times+runs);

    desc.Usage = D3D11_USAGE_STAGING;
    desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    desc.MiscFlags = desc.BindFlags = 0;
    ComPtr<ID3D11Texture2D> staging;
    HR(device->CreateTexture2D(&desc, nullptr, staging.GetAddressOf()));
    ctx->CopyResource(staging.Get(), shared.Get());
    D3D11_MAPPED_SUBRESOURCE m{};
    HR(ctx->Map(staging.Get(), 0, D3D11_MAP_READ, 0, &m));
    std::vector<uint8_t> out(size_t(width) * height * 3);
    for (uint32_t plane = 0; plane < 3; ++plane)
        for (uint32_t y = 0; y < height; ++y)
            for (uint32_t x = 0; x < width; ++x) {
                const uint8_t* row = static_cast<const uint8_t*>(m.pData) + size_t(y/2)*m.RowPitch;
                out[(size_t(plane) * height + y) * width + x] =
                    row[4 * (plane * (width / 2) + x/2) + (x & 1) + 2*(y & 1)];
            }
    ctx->Unmap(staging.Get(), 0);
    pyrowave_image_destroy(image);
    pyrowave_sync_object_destroy(sync);
    f = fopen((std::string(recovered) + ".yuv").c_str(), "wb");
    if (!f || fwrite(out.data(), 1, out.size(), f) != out.size() || fclose(f)) return 1;
    printf("P4PW_GPU_DECODE {\"layout\":7,\"packed_width\":%u,\"packed_height\":%u,"
           "\"bytes\":%u,\"decode_fence_ms_p50\":%.4f,\"warm_samples\":%d}\n",
           packed_w, packed_h, n, times[3], runs-1);
    return 0;
}
