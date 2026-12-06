#pragma once

#include <cstdint>

namespace q3pw {

// Source dimensions are bounded by the 14-bit sequence header.
constexpr uint32_t packed_width(uint32_t width, bool full, bool pairs) {
    return full ? width / 2 * 3 : pairs ? width / 4 * 3 : width;
}

constexpr bool fits_image(uint32_t width, uint32_t height, uint32_t limit) {
    return width && height && width <= limit && height <= limit;
}

constexpr int cdf53v2_request(int override_mode, bool pico_vendor, bool swan_fast_path) {
    if (override_mode >= 0 && override_mode <= 7) return override_mode;
    return pico_vendor ? (swan_fast_path ? 7 : 0) : 6;
}

constexpr int cdf53v2_mode_limit(int requested, bool chroma444, bool full_range,
                                int chroma_filter, uint32_t width, uint32_t height, uint32_t limit) {
    if (requested < 5) return requested;
    const int rgba = chroma444 ? 3 : 4;
    // Packing cannot represent an incomplete quad. The decoder may reject
    // other modes as well, independently of the Vulkan image limit.
    if (!full_range || chroma_filter || (width & 1) || (height & 1)) return rgba;
    int mode = chroma444 ? 7 : requested == 7 ? 6 : requested;
    if (mode == 6 && width % 4 != 0) mode = 5;
    return fits_image(packed_width(width, chroma444, mode == 6), height / 2, limit) ? mode : rgba;
}

}
