// PICO offline GPU gate. Use separate processes for A/B/B/A so even process-wide
// settings (precision, embedded shaders) and different .so builds can be compared.
// AB_CHROMA=444 AB_WAVELET=53 decoder_ab pdf2 frame.wave write|check reference.bin
// Write with the stock library, check with the candidate. AB_FULL=1 selects
// full decoding. AB_INTERLEAVE=1 times full/PDF2/PDF2/full in one process.
// Put the reference outside the repository. Only the four visible rectangles are saved.
#pragma once

namespace {
struct Pdf2Diff {
    uint64_t errors = 0, sse = 0;
    int peak = 0;
    void add(int a, int b) {
        const int d = std::abs(a - b);
        errors += d != 0;
        peak = std::max(peak, d);
        sse += d * d;
    }
    void report(const char *name, size_t samples) const {
        printf("%s samples=%zu differing=%llu max=%d psnr=%.5f\n", name, samples,
               (unsigned long long)errors, peak, sse ? 10 * std::log10(65025. * samples / sse) : INFINITY);
    }
};

// Reference conversion from pico_inset.glsl. The stronger gate compares all
// input bytes directly, before any clipping or output rounding could hide errors.
void pdf2_rgb(const uint8_t *p, int *out) {
    const float y = p[0] / 255.f;
    const float cb = (p[1] / 255.f - 128.f / 255.f) * (255.f / 254.f);
    const float cr = (p[2] / 255.f - 128.f / 255.f) * (255.f / 254.f);
    auto code = [](float f) { return int(std::round(255.f * std::clamp(f, 0.f, 1.f))); };
    out[0] = code(y + 1.5748f * cr);
    out[1] = code(y - 0.187324f * cb - 0.468124f * cr);
    out[2] = code(y + 1.8556f * cb);
}

bool pdf2_pixels(const std::vector<std::vector<uint8_t>> &planes, const char *mode, const char *path) {
    constexpr size_t samples = 15335424 * 3;
    std::vector<uint8_t> data;
    data.reserve(samples);
    int seen[256] = {};
    for (auto &plane : planes) if (plane.size() != 4928 * 4160) return false;
    for (int size : {2304, 1536})
        for (int eye : {0, 1}) {
            const int left = eye * (size + 320), top = size == 2304 ? 0 : 2624;
            for (int y = top; y < top + size; ++y)
                for (int x = left; x < left + size; ++x) {
                    const int i = y * 4928 + x;
                    seen[planes[0][i]] = 1;
                    for (int c = 0; c < 3; ++c) data.push_back(planes[c][i]);
                }
        }
    if (data.size() != samples || std::count(seen, seen + 256, 1) < 64) return false;
    if (!strcmp(mode, "write")) {
        FILE *f = fopen(path, "wb");
        if (!f) return false;
        const auto written = fwrite(data.data(), 1, samples, f);
        return fclose(f) == 0 && written == samples;
    }
    if (strcmp(mode, "check")) return false;
    FILE *f = fopen(path, "rb");
    if (!f) return false;
    std::vector<uint8_t> ref(samples);
    const bool ok = fread(ref.data(), 1, samples, f) == samples && fgetc(f) == EOF && !ferror(f);
    fclose(f);
    if (!ok) return false;
    Pdf2Diff raw, rgb;
    for (size_t i = 0; i < samples; i += 3) {
        int a[3], b[3];
        pdf2_rgb(&data[i], a);
        pdf2_rgb(&ref[i], b);
        for (int j = 0; j < 3; ++j) {
            raw.add(data[i+j], ref[i+j]);
            rgb.add(a[j], b[j]);
        }
    }
    raw.report("YUV444", samples);
    rgb.report("RGB8", samples);
    return !raw.errors && !rgb.errors;
}

int run_pdf2(int argc, char **argv) {
    if (argc != 5 || !ab_chroma444() || ab_wavelet() != PYROWAVE_WAVELET_CDF53) return 2;
    FILE *f = fopen(argv[2], "rb");
    if (!f) return 2;
    uint32_t h[11]{};
    if (fread(h, sizeof(h), 1, f) != 1 || memcmp(h, "PYROWAVE", 8) ||
        h[2] != 4928 || h[3] != 4160 || h[4] != 1 || h[5] != 1 ||
        !h[10] || h[10] > 4 * 1024 * 1024 || h[10] % 4) { fclose(f); return 2; }
    std::vector<std::vector<uint8_t>> packets(1);
    packets.front().resize(h[10]);
    bool complete = fread(packets.front().data(), 1, h[10], f) == h[10] && fgetc(f) == EOF;
    fclose(f);
    if (!complete) return 2;
    Gpu g;
    create_gpu(g, true);
    VkPhysicalDeviceProperties props;
    vkGetPhysicalDeviceProperties(g.physical, &props);
    const double tick = props.limits.timestampPeriod;
    const Arm *m7 = nullptr;
    for (auto &arm : ARMS) if (!strcmp(arm.name, "cdf53v2m7")) m7 = &arm;
    if (!m7) return 2;
    Session s = create_session(g, 4928, 4160, m7);
#ifdef PYROWAVE_PDF2
    s.pdf2 = !getenv("AB_FULL") && strcmp(argv[3], "write") != 0;
#endif
    std::vector<std::vector<uint8_t>> planes;
    decode(g, s, packets, tick, &planes);
    bool exact = pdf2_pixels(planes, argv[3], argv[4]);
    printf("PDF2 mode=7 priority=low bytes=%u gate=%s\n", h[10],
           !exact ? "FAIL" : !strcmp(argv[3], "write") ? "REFERENCE" : "EXACT");
    planes.clear();
    const int frames = getenv("AB_FRAMES") ? atoi(getenv("AB_FRAMES")) : 100;
    const int warm = getenv("AB_WARM") ? atoi(getenv("AB_WARM")) : 30;
    const bool interleave = s.pdf2 && getenv("AB_INTERLEAVE");
    for (int block = 0; exact && frames > 0 && block < (interleave ? 4 : 1); ++block) {
        if (interleave) s.pdf2 = block == 1 || block == 2;
        const bool stages = getenv("AB_STAGES") && !strcmp(getenv("AB_STAGES"), "1");
        PW_CHECK(pyrowave_decoder_set_timestamp_recording(s.decoder, stages));
        for (int i = 0; i < warm; ++i) decode(g, s, packets, tick);
        if (stages) pyrowave_device_report_performance_stats(g.pyro, [](void *, const char *) {}, nullptr, true);
        std::vector<double> gpu, push, rec, wall;
        const auto before = gpu_clock();
        for (int i = 0; i < frames; ++i) {
            CpuTimes cpu{};
            gpu.push_back(decode(g, s, packets, tick, nullptr, &cpu));
            push.push_back(cpu.push);
            rec.push_back(cpu.record);
            wall.push_back(cpu.wall);
        }
        printf("SUMMARY arm=%s frames=%d gpu=%.4f p90=%.4f push=%.4f record=%.4f wall=%.4f clock=%s->%s\n",
               s.pdf2 ? "pdf2" : "full", frames, percentile(gpu, .5), percentile(gpu, .9), percentile(push, .5),
               percentile(rec, .5), percentile(wall, .5), before.c_str(), gpu_clock().c_str());
        if (stages) pyrowave_device_report_performance_stats(g.pyro, [](void *, const char *msg) {
            printf("stage %s\n", msg);
        }, nullptr, true);
    }
    destroy_session(g, s);
    pyrowave_device_destroy(g.pyro);
    vkDestroyCommandPool(g.device, g.pool, nullptr);
    vkDestroyDevice(g.device, nullptr);
    vkDestroyInstance(g.instance, nullptr);
    return exact ? 0 : 1;
}
} // namespace
