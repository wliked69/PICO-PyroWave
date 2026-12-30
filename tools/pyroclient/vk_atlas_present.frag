#version 450
precision highp float;

// Same-device Vulkan PDF2 mode-7 atlas compositor.
// Reads packed 2x2 quad Y/Cb/Cr from a local RGBA8_UNORM image (3/2 W x H/2)
// without AHardwareBuffer, EGLImage, FOREIGN queue transfers, or GLES roundtrips.
// Matches alvr/graphics/resources/pico_inset.glsl + direct_eye_fragment.glsl bit-for-bit,
// using Vulkan's top-left framebuffer origin directly (no Y flip needed).

layout(binding = 0) uniform sampler2D atlas_tex;

layout(push_constant) uniform PushConstants {
    ivec4 tile;        // xy = atlas top-left origin in pixel coords, zw = tile size
    vec2 target_size;  // destination render area size in pixels
    float feather;     // edge feather width in pixels (0 = opaque background, 64 = inset)
    int plane_half_w;  // coded_width >> 1 (e.g. 4928 >> 1 = 2464)
    int srgb_output;   // 1 = VK_FORMAT_*_SRGB attachment (linear output), 0 = UNORM attachment
    int pad0;
    int pad1;
    int pad2;
} pc;

layout(location = 0) out vec4 out_color;

vec3 sample_mode7_srgb(ivec2 p) {
    ivec2 q = p >> 1;
    vec4 yy = texelFetch(atlas_tex, q, 0);
    vec4 cb = texelFetch(atlas_tex, q + ivec2(pc.plane_half_w, 0), 0);
    vec4 cr = texelFetch(atlas_tex, q + ivec2(2 * pc.plane_half_w, 0), 0);
    bool hx = (p.x & 1) != 0;
    bool hy = (p.y & 1) != 0;
    vec2 y_row = hy ? yy.zw : yy.xy;
    vec2 cb_row = hy ? cb.zw : cb.xy;
    vec2 cr_row = hy ? cr.zw : cr.xy;
    float y_val = hx ? y_row.y : y_row.x;
    float cb_val = hx ? cb_row.y : cb_row.x;
    float cr_val = hx ? cr_row.y : cr_row.x;
    // Matches PicoInsetAtlas.h: neutral chroma at code 128, +/-127 range, full-range BT.709.
    const float kChromaZero = 128.0 / 255.0;
    const float kChromaScale = 255.0 / 254.0;
    vec3 yuv = vec3(y_val,
                    (cb_val - kChromaZero) * kChromaScale,
                    (cr_val - kChromaZero) * kChromaScale);
    return clamp(vec3(yuv.x + 1.5748 * yuv.z,
                      yuv.x - 0.187324 * yuv.y - 0.468124 * yuv.z,
                      yuv.x + 1.8556 * yuv.y), 0.0, 1.0);
}

vec3 srgb_to_linear(vec3 c) {
    vec3 low = c / 12.92;
    vec3 high = pow((c + vec3(0.055)) / 1.055, vec3(2.4));
    return mix(high, low, lessThan(c, vec3(0.04045)));
}

vec3 linear_to_srgb(vec3 c) {
    c = clamp(c, 0.0, 1.0);
    vec3 low = 12.92 * c;
    vec3 high = 1.055 * pow(c, vec3(1.0 / 2.4)) - vec3(0.055);
    return mix(high, low, lessThan(c, vec3(0.0031308)));
}

void main() {
    vec2 dst = gl_FragCoord.xy;
    ivec2 size = pc.tile.zw;
    ivec2 p = clamp(ivec2(dst * vec2(size) / pc.target_size), ivec2(0), size - 1);
    vec3 srgb = sample_mode7_srgb(pc.tile.xy + p);

    vec2 edge = min(dst, pc.target_size - dst) - 0.5;
    float alpha = pc.feather > 0.0 ? smoothstep(0.0, pc.feather, min(edge.x, edge.y)) : 1.0;

    if (pc.srgb_output != 0) {
        // sRGB attachment hardware-encodes RGB on store; keep alpha UNORM and premultiply in linear light.
        vec3 linear = srgb_to_linear(srgb);
        out_color = vec4(linear * alpha, alpha);
    } else if (alpha < 1.0) {
        vec3 linear = srgb_to_linear(srgb) * alpha;
        out_color = vec4(linear_to_srgb(linear), alpha);
    } else {
        out_color = vec4(srgb, 1.0);
    }
}
