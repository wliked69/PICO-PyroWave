// Exercise the actual driver path table and draw policy without a VR runtime or GPU.
#include "alvr_server/Paths.h"
#include "alvr_server/bindings.h"
#include "platform/win32/PicoDownsample.h"
#include <cassert>
#include <cstdio>
#include <string>
#include <d3dcompiler.h>
#pragma comment(lib, "d3dcompiler.lib")

static unsigned long long intern(const char* path) {
    static std::map<std::string, uint64_t> ids;
    return ids.try_emplace(path, ids.size() + 1).first->second;
}

unsigned long long (*PathStringToHash)(const char*) = intern;

static void testControllerPaths(bool left) {
    const auto& buttons = left ? LEFT_CONTROLLER_BUTTON_MAPPING : RIGHT_CONTROLLER_BUTTON_MAPPING;
    const std::string hand = left ? "/user/hand/left/input/" : "/user/hand/right/input/";
    auto check = [&](const std::string& key, ButtonType type, std::vector<std::string> targets) {
        const auto id = intern((hand + key).c_str());
        assert(buttons.at(id).type == type);
        std::vector<uint64_t> expected;
        for (const auto& target : targets) {
            expected.push_back(intern(("/input/" + target).c_str()));
        }
        assert(ALVR_TO_STEAMVR_PATH_IDS.at(id) == expected);
    };
    using Type = ButtonType;
    for (char button : std::string(left ? "xy" : "ab")) {
        for (const char* suffix : { "/click", "/touch" }) {
            auto key = std::string(1, button) + suffix;
            check(key, Type::Binary, { key });
        }
    }
    for (const char* key : { "system/click", "trigger/click", "trigger/touch", "thumbrest/touch" }) {
        check(key, Type::Binary, { key });
    }
    check("trigger/value", Type::ScalarOneSided, { "trigger/value" });
    check("squeeze/click", Type::Binary, { "grip/click" });
    check("squeeze/value", Type::ScalarOneSided, { "grip/value" });
    for (const std::string suffix : { "/x", "/y", "/click", "/touch" }) {
        auto type = suffix.size() == 2 ? Type::ScalarTwoSided : Type::Binary;
        check("thumbstick" + suffix, type, { "joystick" + suffix, "thumbstick" + suffix });
    }
    if (left) {
        check("menu/click", Type::Binary, { "system/click", "application_menu/click" });
        SystemClickState state;
        auto menu = intern((hand + "menu/click").c_str());
        auto system = intern((hand + "system/click").c_str());
        assert(state.update(menu, true));
        assert(state.update(system, true));
        assert(state.update(menu, false));
        assert(!state.update(system, false));
    }
}

static void testDownsample() {
    struct Bounds { float uMin, vMin, uMax, vMax; };
    struct Texture { unsigned Width, Height; };
    struct Viewport { float Width, Height; };
    const Bounds full{ 0, 0, 1, 1 }, left{ 0, 0, 0.5f, 1 }, flipped{ 1, 1, 0.5f, 0 };
    const Viewport dst{ 5120, 5120 };
    assert(!PicoNeedsDownsample(full, Texture{4096, 4096}, dst));
    assert(!PicoNeedsDownsample(full, Texture{5120, 5120}, dst));
    assert(!PicoNeedsDownsample(left, Texture{8192, 4096}, dst));
    assert(!PicoNeedsDownsample(flipped, Texture{10241, 5120}, dst));
    assert(PicoNeedsDownsample(flipped, Texture{10242, 4096}, dst));
    assert(PicoNeedsDownsample(left, Texture{8192, 5121}, dst));
    assert(PicoNeedsDownsample(full, Texture{6144, 6144}, dst));

    const Viewport canvas{5600, 5176};
    assert(PicoNeedsUpsample(full, Texture{4036, 3732}, canvas));
    assert(PicoNeedsUpsample(left, Texture{8072, 3732}, canvas));
    assert(PicoNeedsUpsample(flipped, Texture{8072, 3732}, canvas));
    assert(PicoNeedsUpsample(full, Texture{5600, 5175}, canvas));
    assert(PicoNeedsUpsample(left, Texture{11198, 5176}, canvas));
    for (unsigned width : {11199u, 11200u, 11201u}) {
        assert(!PicoNeedsUpsample(flipped, Texture{width, 5176}, canvas));
        assert(!PicoNeedsDownsample(flipped, Texture{width, 5176}, canvas));
    }
    assert(!PicoNeedsUpsample(full, Texture{5600, 5176}, canvas));
    assert(!PicoNeedsDownsample(full, Texture{5600, 5176}, canvas));
    for (Texture larger : {Texture{6100, 5800}, Texture{5601, 3732}, Texture{4036, 5177}}) {
        assert(!PicoNeedsUpsample(full, larger, canvas));
        assert(PicoNeedsDownsample(full, larger, canvas));
    }
}

static void testFilterShaders() {
    static constexpr char source[] =
#include "platform/win32/FrameDownsample.hlsl.inc"
        ;
    for (const char* option : {"PICO_UPSAMPLE", "KERNEL_LANCZOS3", ""}) {
        const D3D_SHADER_MACRO macros[] = {{option, "1"}, {nullptr, nullptr}};
        ID3DBlob *code = nullptr, *errors = nullptr;
        HRESULT hr = D3DCompile(source, sizeof(source) - 1, "FrameDownsample",
            *option ? macros : nullptr, nullptr, "main", "ps_5_0",
            D3DCOMPILE_OPTIMIZATION_LEVEL3 | D3DCOMPILE_WARNINGS_ARE_ERRORS, 0, &code, &errors);
        if (errors) {
            fprintf(stderr, "%s\n", static_cast<const char*>(errors->GetBufferPointer()));
            errors->Release();
        }
        assert(SUCCEEDED(hr) && code);
        code->Release();
    }
}

int main() {
    init_paths();
    testControllerPaths(true);
    testControllerPaths(false);
    testDownsample();
    testFilterShaders();
}
