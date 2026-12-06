#include "PicoDfeGrid.h"
#include "../tools/pyroclient/present_policy.h"
#include <cassert>

int main() {
    using pico_dfe::Profile;
    constexpr uint32_t sizes[] = {2048, 3072, 3552, 3840, 4096, 4608, 5120, 5504};
    constexpr Profile profiles[] = {Profile::Light, Profile::Balanced, Profile::Strong};
    constexpr float twice_edge[] = {3.0f, 3.5f, 4.0f};
    // Step count, valid and coded extent (same vectors as packets/tests/phase_b.rs).
    constexpr uint32_t values[][3][3] = {
        {{137, 1911, 1920}, {188, 1766, 1792}, {205, 1638, 1664}},
        {{205, 2867, 2880}, {282, 2649, 2656}, {308, 2456, 2464}},
        {{237, 3315, 3328}, {326, 3063, 3072}, {356, 2840, 2848}},
        {{256, 3584, 3584}, {352, 3312, 3328}, {384, 3072, 3072}},
        {{274, 3822, 3840}, {376, 3532, 3552}, {410, 3276, 3296}},
        {{308, 4300, 4320}, {422, 3975, 4000}, {461, 3686, 3712}},
        {{342, 4778, 4800}, {470, 4415, 4416}, {512, 4096, 4096}},
        {{367, 5137, 5152}, {504, 4748, 4768}, {551, 4402, 4416}},
    };
    for (unsigned size = 0; size < 8; ++size) {
        for (unsigned profile = 0; profile < 3; ++profile) {
            const auto axis = pico_dfe::Grid(sizes[size], profiles[profile]);
            const auto& want = values[size][profile];
            assert(axis.steps == want[0] && axis.valid == want[1] && axis.coded == want[2]);
            assert(axis.center == 1.0f - twice_edge[profile] * float(want[0]) / float(sizes[size]));
        }
    }

    using namespace q3pw;
    static_assert(cdf53v2_request(-1, true, true) == 7);
    static_assert(cdf53v2_request(0, true, true) == 0);
    static_assert(cdf53v2_request(-1, true, false) == 0);
    static_assert(cdf53v2_request(-1, false, false) == 6);
    static_assert(packed_width(7168, true, false) == 10752);
    static_assert(packed_width(7680, true, false) == 11520);
    static_assert(packed_width(10304, true, false) == 15456);
    static_assert(packed_width(11008, true, false) == 16512);
    static_assert(cdf53v2_mode_limit(7, true, true, 0, 7168, 3584, 16384) == 7);
    static_assert(cdf53v2_mode_limit(7, true, true, 0, 7680, 3840, 16384) == 7);
    static_assert(cdf53v2_mode_limit(7, true, true, 0, 10304, 5152, 16384) == 7);
    static_assert(cdf53v2_mode_limit(7, true, true, 0, 11008, 5504, 16384) == 3);
    static_assert(cdf53v2_mode_limit(7, true, false, 0, 7168, 3584, 16384) == 3);
    static_assert(cdf53v2_mode_limit(7, true, true, 1, 7168, 3584, 16384) == 3);
    static_assert(cdf53v2_mode_limit(7, true, true, 0, 7168, 3585, 16384) == 3);
    static_assert(cdf53v2_mode_limit(0, true, true, 0, 7168, 3584, 16384) == 0);
}
