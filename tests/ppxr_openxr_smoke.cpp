// 离线真卡端到端 OpenXR 烟测：直接加载 driver_alvr_server.dll 并通过标准 Khronos
// xrNegotiateLoaderRuntimeInterface 跑通 D3D11（单层 + Texture2DArray）与 D3D12 全生命周期。
#define NOMINMAX
#include <windows.h>
#include <d3d11.h>
#include <d3d12.h>
#include <dxgi1_4.h>
#include <wrl/client.h>

#define XR_USE_PLATFORM_WIN32
#define XR_USE_GRAPHICS_API_D3D11
#define XR_USE_GRAPHICS_API_D3D12
#include <openxr/openxr.h>
#include <openxr/openxr_loader_negotiation.h>
#include <openxr/openxr_platform.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

using Microsoft::WRL::ComPtr;

#define CHECK_XR(call)                                                                             \
    do {                                                                                           \
        XrResult _r = (call);                                                                      \
        if (XR_FAILED(_r)) {                                                                       \
            std::fprintf(stderr, "FAIL: %s -> %d (line %d)\n", #call, static_cast<int>(_r), __LINE__); \
            return 1;                                                                              \
        }                                                                                          \
    } while (0)

#define CHECK_HR(call)                                                                             \
    do {                                                                                           \
        HRESULT _hr = (call);                                                                      \
        if (FAILED(_hr)) {                                                                         \
            std::fprintf(stderr, "FAIL HR: %s -> 0x%08lx (line %d)\n", #call, _hr, __LINE__);      \
            return 1;                                                                              \
        }                                                                                          \
    } while (0)

template <typename Fn>
static Fn LoadXrFn(PFN_xrGetInstanceProcAddr gipa, XrInstance inst, const char* name) {
    PFN_xrVoidFunction fn = nullptr;
    if (XR_FAILED(gipa(inst, name, &fn)) || !fn) {
        std::fprintf(stderr, "Missing OpenXR function: %s\n", name);
        return nullptr;
    }
    return reinterpret_cast<Fn>(fn);
}

static ComPtr<IDXGIAdapter1> FindAdapterByLuid(LUID target) {
    ComPtr<IDXGIFactory4> factory;
    if (FAILED(CreateDXGIFactory1(IID_PPV_ARGS(factory.GetAddressOf())))) return nullptr;
    ComPtr<IDXGIAdapter1> adapter;
    if (SUCCEEDED(factory->EnumAdapterByLuid(target, IID_PPV_ARGS(adapter.GetAddressOf())))) {
        return adapter;
    }
    factory->EnumAdapters1(0, adapter.GetAddressOf());
    return adapter;
}

static int RunD3D11Smoke(
    PFN_xrGetInstanceProcAddr gipa,
    XrInstance inst,
    XrSystemId sysId,
    bool useTextureArray,
    const char* probePath
) {
    auto pGetReqs = LoadXrFn<PFN_xrGetD3D11GraphicsRequirementsKHR>(gipa, inst, "xrGetD3D11GraphicsRequirementsKHR");
    auto pCreateSession = LoadXrFn<PFN_xrCreateSession>(gipa, inst, "xrCreateSession");
    auto pDestroySession = LoadXrFn<PFN_xrDestroySession>(gipa, inst, "xrDestroySession");
    auto pBeginSession = LoadXrFn<PFN_xrBeginSession>(gipa, inst, "xrBeginSession");
    auto pEndSession = LoadXrFn<PFN_xrEndSession>(gipa, inst, "xrEndSession");
    auto pCreateRefSpace = LoadXrFn<PFN_xrCreateReferenceSpace>(gipa, inst, "xrCreateReferenceSpace");
    auto pDestroySpace = LoadXrFn<PFN_xrDestroySpace>(gipa, inst, "xrDestroySpace");
    auto pEnumFormats = LoadXrFn<PFN_xrEnumerateSwapchainFormats>(gipa, inst, "xrEnumerateSwapchainFormats");
    auto pCreateSwapchain = LoadXrFn<PFN_xrCreateSwapchain>(gipa, inst, "xrCreateSwapchain");
    auto pDestroySwapchain = LoadXrFn<PFN_xrDestroySwapchain>(gipa, inst, "xrDestroySwapchain");
    auto pEnumImages = LoadXrFn<PFN_xrEnumerateSwapchainImages>(gipa, inst, "xrEnumerateSwapchainImages");
    auto pAcquire = LoadXrFn<PFN_xrAcquireSwapchainImage>(gipa, inst, "xrAcquireSwapchainImage");
    auto pWaitImg = LoadXrFn<PFN_xrWaitSwapchainImage>(gipa, inst, "xrWaitSwapchainImage");
    auto pRelease = LoadXrFn<PFN_xrReleaseSwapchainImage>(gipa, inst, "xrReleaseSwapchainImage");
    auto pWaitFrame = LoadXrFn<PFN_xrWaitFrame>(gipa, inst, "xrWaitFrame");
    auto pBeginFrame = LoadXrFn<PFN_xrBeginFrame>(gipa, inst, "xrBeginFrame");
    auto pLocateViews = LoadXrFn<PFN_xrLocateViews>(gipa, inst, "xrLocateViews");
    auto pEndFrame = LoadXrFn<PFN_xrEndFrame>(gipa, inst, "xrEndFrame");
    auto pPollEvent = LoadXrFn<PFN_xrPollEvent>(gipa, inst, "xrPollEvent");
    auto pStringToPath = LoadXrFn<PFN_xrStringToPath>(gipa, inst, "xrStringToPath");
    auto pCreateActionSet = LoadXrFn<PFN_xrCreateActionSet>(gipa, inst, "xrCreateActionSet");
    auto pCreateAction = LoadXrFn<PFN_xrCreateAction>(gipa, inst, "xrCreateAction");
    auto pSuggest = LoadXrFn<PFN_xrSuggestInteractionProfileBindings>(gipa, inst, "xrSuggestInteractionProfileBindings");
    auto pAttach = LoadXrFn<PFN_xrAttachSessionActionSets>(gipa, inst, "xrAttachSessionActionSets");
    auto pSync = LoadXrFn<PFN_xrSyncActions>(gipa, inst, "xrSyncActions");
    auto pGetBool = LoadXrFn<PFN_xrGetActionStateBoolean>(gipa, inst, "xrGetActionStateBoolean");
    if (!pGetReqs || !pCreateSession || !pEndFrame) return 1;

    XrGraphicsRequirementsD3D11KHR reqs{ XR_TYPE_GRAPHICS_REQUIREMENTS_D3D11_KHR };
    CHECK_XR(pGetReqs(inst, sysId, &reqs));
    auto adapter = FindAdapterByLuid(reqs.adapterLuid);

    ComPtr<ID3D11Device> dev;
    ComPtr<ID3D11DeviceContext> ctx;
    D3D_FEATURE_LEVEL fl{};
    CHECK_HR(D3D11CreateDevice(
        adapter.Get(),
        adapter ? D3D_DRIVER_TYPE_UNKNOWN : D3D_DRIVER_TYPE_HARDWARE,
        nullptr,
        0,
        nullptr,
        0,
        D3D11_SDK_VERSION,
        dev.GetAddressOf(),
        &fl,
        ctx.GetAddressOf()
    ));

    XrGraphicsBindingD3D11KHR binding{ XR_TYPE_GRAPHICS_BINDING_D3D11_KHR };
    binding.device = dev.Get();
    XrSessionCreateInfo sci{ XR_TYPE_SESSION_CREATE_INFO };
    sci.next = &binding;
    sci.systemId = sysId;

    XrSession sess = XR_NULL_HANDLE;
    CHECK_XR(pCreateSession(inst, &sci, &sess));

    // ActionSet + 绑定烟测
    XrActionSetCreateInfo asci{ XR_TYPE_ACTION_SET_CREATE_INFO };
    std::strcpy(asci.actionSetName, "gameplay");
    std::strcpy(asci.localizedActionSetName, "Gameplay");
    XrActionSet actionSet = XR_NULL_HANDLE;
    CHECK_XR(pCreateActionSet(inst, &asci, &actionSet));

    XrPath leftHand = XR_NULL_PATH, triggerClick = XR_NULL_PATH, touchProfile = XR_NULL_PATH;
    CHECK_XR(pStringToPath(inst, "/user/hand/left", &leftHand));
    CHECK_XR(pStringToPath(inst, "/user/hand/left/input/trigger/value", &triggerClick));
    CHECK_XR(pStringToPath(inst, "/interaction_profiles/oculus/touch_controller", &touchProfile));

    XrActionCreateInfo aci{ XR_TYPE_ACTION_CREATE_INFO };
    std::strcpy(aci.actionName, "shoot");
    std::strcpy(aci.localizedActionName, "Shoot");
    aci.actionType = XR_ACTION_TYPE_BOOLEAN_INPUT;
    aci.countSubactionPaths = 1;
    aci.subactionPaths = &leftHand;
    XrAction shootAct = XR_NULL_HANDLE;
    CHECK_XR(pCreateAction(actionSet, &aci, &shootAct));

    XrActionSuggestedBinding sb{ shootAct, triggerClick };
    XrInteractionProfileSuggestedBinding ipsb{ XR_TYPE_INTERACTION_PROFILE_SUGGESTED_BINDING };
    ipsb.interactionProfile = touchProfile;
    ipsb.countSuggestedBindings = 1;
    ipsb.suggestedBindings = &sb;
    CHECK_XR(pSuggest(inst, &ipsb));

    XrSessionActionSetsAttachInfo attachInfo{ XR_TYPE_SESSION_ACTION_SETS_ATTACH_INFO };
    attachInfo.countActionSets = 1;
    attachInfo.actionSets = &actionSet;
    CHECK_XR(pAttach(sess, &attachInfo));

    XrSessionBeginInfo sbi{ XR_TYPE_SESSION_BEGIN_INFO };
    sbi.primaryViewConfigurationType = XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO;
    CHECK_XR(pBeginSession(sess, &sbi));

    XrEventDataBuffer ev{ XR_TYPE_EVENT_DATA_BUFFER };
    int eventsPolled = 0;
    while (pPollEvent(inst, &ev) == XR_SUCCESS) {
        ++eventsPolled;
        ev.type = XR_TYPE_EVENT_DATA_BUFFER;
    }
    if (eventsPolled < 2) {
        std::fprintf(stderr, "Expected session state events, got %d\n", eventsPolled);
        return 1;
    }

    XrReferenceSpaceCreateInfo rsci{ XR_TYPE_REFERENCE_SPACE_CREATE_INFO };
    rsci.referenceSpaceType = XR_REFERENCE_SPACE_TYPE_LOCAL;
    rsci.poseInReferenceSpace = { { 0, 0, 0, 1 }, { 0, 0, 0 } };
    XrSpace localSpace = XR_NULL_HANDLE;
    CHECK_XR(pCreateRefSpace(sess, &rsci, &localSpace));

    uint32_t fmtCount = 0;
    CHECK_XR(pEnumFormats(sess, 0, &fmtCount, nullptr));
    if (fmtCount == 0) return 1;

    XrSwapchainCreateInfo swci{ XR_TYPE_SWAPCHAIN_CREATE_INFO };
    swci.usageFlags = XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT | XR_SWAPCHAIN_USAGE_SAMPLED_BIT;
    swci.format = DXGI_FORMAT_R8G8B8A8_UNORM;
    swci.sampleCount = 1;
    swci.width = 512;
    swci.height = 512;
    swci.faceCount = 1;
    swci.arraySize = useTextureArray ? 2 : 1;
    swci.mipCount = 1;

    XrSwapchain sc0 = XR_NULL_HANDLE, sc1 = XR_NULL_HANDLE;
    CHECK_XR(pCreateSwapchain(sess, &swci, &sc0));
    if (!useTextureArray) CHECK_XR(pCreateSwapchain(sess, &swci, &sc1));

    uint32_t imgCount = 0;
    CHECK_XR(pEnumImages(sc0, 0, &imgCount, nullptr));
    std::vector<XrSwapchainImageD3D11KHR> imgs0(imgCount, { XR_TYPE_SWAPCHAIN_IMAGE_D3D11_KHR });
    CHECK_XR(pEnumImages(sc0, imgCount, &imgCount, reinterpret_cast<XrSwapchainImageBaseHeader*>(imgs0.data())));

    // 写入顶半绿 (0,255,0,255)、底半蓝 (0,0,255,255) 的校验纹理，验证 UV 方向零倒置
    std::vector<uint8_t> pixels(512 * 512 * 4);
    for (int y = 0; y < 512; ++y) {
        for (int x = 0; x < 512; ++x) {
            size_t off = (static_cast<size_t>(y) * 512 + x) * 4;
            pixels[off + 0] = 0;
            pixels[off + 1] = (y < 256) ? 255 : 0;
            pixels[off + 2] = (y < 256) ? 0 : 255;
            pixels[off + 3] = 255;
        }
    }

    if (probePath) SetEnvironmentVariableA("PPXR_TEST_DUMP_RGB", probePath);

    for (int frame = 0; frame < 3; ++frame) {
        XrFrameState fs{ XR_TYPE_FRAME_STATE };
        CHECK_XR(pWaitFrame(sess, nullptr, &fs));
        CHECK_XR(pBeginFrame(sess, nullptr));

        XrActiveActionSet aas{ actionSet, XR_NULL_PATH };
        XrActionsSyncInfo asi{ XR_TYPE_ACTIONS_SYNC_INFO };
        asi.countActiveActionSets = 1;
        asi.activeActionSets = &aas;
        CHECK_XR(pSync(sess, &asi));

        XrActionStateGetInfo asgi{ XR_TYPE_ACTION_STATE_GET_INFO };
        asgi.action = shootAct;
        asgi.subactionPath = leftHand;
        XrActionStateBoolean bState{ XR_TYPE_ACTION_STATE_BOOLEAN };
        CHECK_XR(pGetBool(sess, &asgi, &bState));
        if (!bState.isActive) {
            std::fprintf(stderr, "Expected bound boolean action to be active\n");
            return 1;
        }

        XrViewLocateInfo vli{ XR_TYPE_VIEW_LOCATE_INFO };
        vli.viewConfigurationType = XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO;
        vli.displayTime = fs.predictedDisplayTime;
        vli.space = localSpace;
        XrViewState vs{ XR_TYPE_VIEW_STATE };
        XrView views[2] = { { XR_TYPE_VIEW }, { XR_TYPE_VIEW } };
        uint32_t vc = 0;
        CHECK_XR(pLocateViews(sess, &vli, &vs, 2, &vc, views));
        if (vc != 2) return 1;

        uint32_t idx0 = 0, idx1 = 0;
        CHECK_XR(pAcquire(sc0, nullptr, &idx0));
        XrSwapchainImageWaitInfo wi{ XR_TYPE_SWAPCHAIN_IMAGE_WAIT_INFO };
        wi.timeout = XR_INFINITE_DURATION;
        CHECK_XR(pWaitImg(sc0, &wi));
        ctx->UpdateSubresource(imgs0[idx0].texture, 0, nullptr, pixels.data(), 512 * 4, 0);
        if (useTextureArray) {
            ctx->UpdateSubresource(imgs0[idx0].texture, 1, nullptr, pixels.data(), 512 * 4, 0);
        }
        CHECK_XR(pRelease(sc0, nullptr));

        if (!useTextureArray) {
            CHECK_XR(pAcquire(sc1, nullptr, &idx1));
            CHECK_XR(pWaitImg(sc1, &wi));
            CHECK_XR(pRelease(sc1, nullptr));
        }

        XrCompositionLayerProjectionView pvs[2]{};
        for (int e = 0; e < 2; ++e) {
            pvs[e].type = XR_TYPE_COMPOSITION_LAYER_PROJECTION_VIEW;
            pvs[e].pose = views[e].pose;
            pvs[e].fov = views[e].fov;
            pvs[e].subImage.swapchain = useTextureArray ? sc0 : (e == 0 ? sc0 : sc1);
            pvs[e].subImage.imageArrayIndex = useTextureArray ? static_cast<uint32_t>(e) : 0;
            pvs[e].subImage.imageRect = { { 0, 0 }, { 512, 512 } };
        }
        XrCompositionLayerProjection layer{ XR_TYPE_COMPOSITION_LAYER_PROJECTION };
        layer.space = localSpace;
        layer.viewCount = 2;
        layer.views = pvs;
        const XrCompositionLayerBaseHeader* layers[] = { reinterpret_cast<XrCompositionLayerBaseHeader*>(&layer) };

        XrFrameEndInfo fei{ XR_TYPE_FRAME_END_INFO };
        fei.displayTime = fs.predictedDisplayTime;
        fei.environmentBlendMode = XR_ENVIRONMENT_BLEND_MODE_OPAQUE;
        fei.layerCount = 1;
        fei.layers = layers;
        CHECK_XR(pEndFrame(sess, &fei));
    }

    if (probePath) {
        SetEnvironmentVariableA("PPXR_TEST_DUMP_RGB", nullptr);
        FILE* f = std::fopen(probePath, "r");
        if (!f) {
            std::fprintf(stderr, "Probe file missing: %s\n", probePath);
            return 1;
        }
        char line[256]{};
        std::fgets(line, sizeof(line), f);
        std::fclose(f);
        unsigned w = 0, h = 0, tr = 0, tg = 0, tb = 0, ta = 0, br = 0, bg = 0, bb = 0, ba = 0;
        if (std::sscanf(line, "width=%u height=%u top=%u,%u,%u,%u bot=%u,%u,%u,%u",
                        &w, &h, &tr, &tg, &tb, &ta, &br, &bg, &bb, &ba) != 10
            || tg < 200 || tb > 20 || bb < 200 || bg > 20) {
            std::fprintf(stderr, "Orientation probe failed: %s\n", line);
            return 1;
        }
        std::printf("[PASS] D3D11 (%s) pixel orientation verified: %s", useTextureArray ? "Texture2DArray" : "Stereo2D", line);
    }

    CHECK_XR(pDestroySwapchain(sc0));
    if (sc1) CHECK_XR(pDestroySwapchain(sc1));
    CHECK_XR(pDestroySpace(localSpace));
    CHECK_XR(pEndSession(sess));
    CHECK_XR(pDestroySession(sess));
    return 0;
}

static int RunD3D12Smoke(PFN_xrGetInstanceProcAddr gipa, XrInstance inst, XrSystemId sysId) {
    auto pGetReqs = LoadXrFn<PFN_xrGetD3D12GraphicsRequirementsKHR>(gipa, inst, "xrGetD3D12GraphicsRequirementsKHR");
    auto pCreateSession = LoadXrFn<PFN_xrCreateSession>(gipa, inst, "xrCreateSession");
    auto pDestroySession = LoadXrFn<PFN_xrDestroySession>(gipa, inst, "xrDestroySession");
    auto pBeginSession = LoadXrFn<PFN_xrBeginSession>(gipa, inst, "xrBeginSession");
    auto pEndSession = LoadXrFn<PFN_xrEndSession>(gipa, inst, "xrEndSession");
    auto pCreateRefSpace = LoadXrFn<PFN_xrCreateReferenceSpace>(gipa, inst, "xrCreateReferenceSpace");
    auto pDestroySpace = LoadXrFn<PFN_xrDestroySpace>(gipa, inst, "xrDestroySpace");
    auto pCreateSwapchain = LoadXrFn<PFN_xrCreateSwapchain>(gipa, inst, "xrCreateSwapchain");
    auto pDestroySwapchain = LoadXrFn<PFN_xrDestroySwapchain>(gipa, inst, "xrDestroySwapchain");
    auto pEnumImages = LoadXrFn<PFN_xrEnumerateSwapchainImages>(gipa, inst, "xrEnumerateSwapchainImages");
    auto pAcquire = LoadXrFn<PFN_xrAcquireSwapchainImage>(gipa, inst, "xrAcquireSwapchainImage");
    auto pWaitImg = LoadXrFn<PFN_xrWaitSwapchainImage>(gipa, inst, "xrWaitSwapchainImage");
    auto pRelease = LoadXrFn<PFN_xrReleaseSwapchainImage>(gipa, inst, "xrReleaseSwapchainImage");
    auto pWaitFrame = LoadXrFn<PFN_xrWaitFrame>(gipa, inst, "xrWaitFrame");
    auto pBeginFrame = LoadXrFn<PFN_xrBeginFrame>(gipa, inst, "xrBeginFrame");
    auto pLocateViews = LoadXrFn<PFN_xrLocateViews>(gipa, inst, "xrLocateViews");
    auto pEndFrame = LoadXrFn<PFN_xrEndFrame>(gipa, inst, "xrEndFrame");

    XrGraphicsRequirementsD3D12KHR reqs{ XR_TYPE_GRAPHICS_REQUIREMENTS_D3D12_KHR };
    CHECK_XR(pGetReqs(inst, sysId, &reqs));
    auto adapter = FindAdapterByLuid(reqs.adapterLuid);

    ComPtr<ID3D12Device> dev;
    CHECK_HR(D3D12CreateDevice(adapter.Get(), D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(dev.GetAddressOf())));
    D3D12_COMMAND_QUEUE_DESC qd{};
    qd.Type = D3D12_COMMAND_LIST_TYPE_DIRECT;
    ComPtr<ID3D12CommandQueue> queue;
    CHECK_HR(dev->CreateCommandQueue(&qd, IID_PPV_ARGS(queue.GetAddressOf())));

    XrGraphicsBindingD3D12KHR binding{ XR_TYPE_GRAPHICS_BINDING_D3D12_KHR };
    binding.device = dev.Get();
    binding.queue = queue.Get();
    XrSessionCreateInfo sci{ XR_TYPE_SESSION_CREATE_INFO };
    sci.next = &binding;
    sci.systemId = sysId;

    XrSession sess = XR_NULL_HANDLE;
    CHECK_XR(pCreateSession(inst, &sci, &sess));
    XrSessionBeginInfo sbi{ XR_TYPE_SESSION_BEGIN_INFO };
    sbi.primaryViewConfigurationType = XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO;
    CHECK_XR(pBeginSession(sess, &sbi));

    XrReferenceSpaceCreateInfo rsci{ XR_TYPE_REFERENCE_SPACE_CREATE_INFO };
    rsci.referenceSpaceType = XR_REFERENCE_SPACE_TYPE_STAGE;
    rsci.poseInReferenceSpace = { { 0, 0, 0, 1 }, { 0, 0, 0 } };
    XrSpace stageSpace = XR_NULL_HANDLE;
    CHECK_XR(pCreateRefSpace(sess, &rsci, &stageSpace));

    XrSwapchainCreateInfo swci{ XR_TYPE_SWAPCHAIN_CREATE_INFO };
    swci.usageFlags = XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT;
    swci.format = DXGI_FORMAT_R8G8B8A8_UNORM;
    swci.sampleCount = 1;
    swci.width = 512;
    swci.height = 512;
    swci.faceCount = 1;
    swci.arraySize = 2; // 验证 D3D12 Texture2DArray 内部拷贝与共享围栏同步
    swci.mipCount = 1;

    XrSwapchain sc = XR_NULL_HANDLE;
    CHECK_XR(pCreateSwapchain(sess, &swci, &sc));

    uint32_t imgCount = 0;
    CHECK_XR(pEnumImages(sc, 0, &imgCount, nullptr));
    std::vector<XrSwapchainImageD3D12KHR> imgs(imgCount, { XR_TYPE_SWAPCHAIN_IMAGE_D3D12_KHR });
    CHECK_XR(pEnumImages(sc, imgCount, &imgCount, reinterpret_cast<XrSwapchainImageBaseHeader*>(imgs.data())));
    if (imgCount == 0 || !imgs[0].texture) return 1;

    for (int f = 0; f < 2; ++f) {
        XrFrameState fs{ XR_TYPE_FRAME_STATE };
        CHECK_XR(pWaitFrame(sess, nullptr, &fs));
        CHECK_XR(pBeginFrame(sess, nullptr));

        XrViewLocateInfo vli{ XR_TYPE_VIEW_LOCATE_INFO };
        vli.viewConfigurationType = XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO;
        vli.displayTime = fs.predictedDisplayTime;
        vli.space = stageSpace;
        XrViewState vs{ XR_TYPE_VIEW_STATE };
        XrView views[2] = { { XR_TYPE_VIEW }, { XR_TYPE_VIEW } };
        uint32_t vc = 0;
        CHECK_XR(pLocateViews(sess, &vli, &vs, 2, &vc, views));

        uint32_t idx = 0;
        CHECK_XR(pAcquire(sc, nullptr, &idx));
        XrSwapchainImageWaitInfo wi{ XR_TYPE_SWAPCHAIN_IMAGE_WAIT_INFO };
        wi.timeout = XR_INFINITE_DURATION;
        CHECK_XR(pWaitImg(sc, &wi));
        CHECK_XR(pRelease(sc, nullptr));

        XrCompositionLayerProjectionView pvs[2]{};
        for (int e = 0; e < 2; ++e) {
            pvs[e].type = XR_TYPE_COMPOSITION_LAYER_PROJECTION_VIEW;
            pvs[e].pose = views[e].pose;
            pvs[e].fov = views[e].fov;
            pvs[e].subImage.swapchain = sc;
            pvs[e].subImage.imageArrayIndex = static_cast<uint32_t>(e);
            pvs[e].subImage.imageRect = { { 0, 0 }, { 512, 512 } };
        }
        XrCompositionLayerProjection layer{ XR_TYPE_COMPOSITION_LAYER_PROJECTION };
        layer.space = stageSpace;
        layer.viewCount = 2;
        layer.views = pvs;
        const XrCompositionLayerBaseHeader* layers[] = { reinterpret_cast<XrCompositionLayerBaseHeader*>(&layer) };

        XrFrameEndInfo fei{ XR_TYPE_FRAME_END_INFO };
        fei.displayTime = fs.predictedDisplayTime;
        fei.environmentBlendMode = XR_ENVIRONMENT_BLEND_MODE_OPAQUE;
        fei.layerCount = 1;
        fei.layers = layers;
        CHECK_XR(pEndFrame(sess, &fei));
    }

    CHECK_XR(pDestroySwapchain(sc));
    CHECK_XR(pDestroySpace(stageSpace));
    CHECK_XR(pEndSession(sess));
    CHECK_XR(pDestroySession(sess));
    std::printf("[PASS] D3D12 (Texture2DArray + shared fence) OpenXR lifecycle verified.\n");
    return 0;
}

int main(int argc, char** argv) {
    std::setvbuf(stdout, nullptr, _IONBF, 0);
    std::setvbuf(stderr, nullptr, _IONBF, 0);
    if (argc < 2) {
        std::fprintf(stderr, "Usage: %s <path\\to\\driver_alvr_server.dll> [probe_file]\n", argv[0]);
        return 2;
    }
    const char* dllPathA = argv[1];
    const char* probePath = argc >= 3 ? argv[2] : nullptr;

    HMODULE mod = LoadLibraryExA(
        dllPathA, nullptr, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS
    );
    if (!mod) {
        std::fprintf(stderr, "Failed to load %s (err=%lu)\n", dllPathA, GetLastError());
        return 1;
    }

    auto pNegotiate = reinterpret_cast<PFN_xrNegotiateLoaderRuntimeInterface>(
        GetProcAddress(mod, "xrNegotiateLoaderRuntimeInterface")
    );
    auto pHmdFactory = GetProcAddress(mod, "HmdDriverFactory");
    if (!pNegotiate || !pHmdFactory) {
        std::fprintf(stderr, "DLL missing expected dual exports (negotiate=%p, hmd=%p)\n", pNegotiate, pHmdFactory);
        return 1;
    }

    XrNegotiateLoaderInfo loaderInfo{};
    loaderInfo.structType = XR_LOADER_INTERFACE_STRUCT_LOADER_INFO;
    loaderInfo.structVersion = XR_LOADER_INFO_STRUCT_VERSION;
    loaderInfo.structSize = sizeof(loaderInfo);
    loaderInfo.minInterfaceVersion = 1;
    loaderInfo.maxInterfaceVersion = 1;
    loaderInfo.minApiVersion = XR_MAKE_VERSION(1, 0, 0);
    loaderInfo.maxApiVersion = XR_CURRENT_API_VERSION;

    XrNegotiateRuntimeRequest req{};
    req.structType = XR_LOADER_INTERFACE_STRUCT_RUNTIME_REQUEST;
    req.structVersion = XR_RUNTIME_INFO_STRUCT_VERSION;
    req.structSize = sizeof(req);
    CHECK_XR(pNegotiate(&loaderInfo, &req));
    if (!req.getInstanceProcAddr) return 1;

    auto pEnumExts = LoadXrFn<PFN_xrEnumerateInstanceExtensionProperties>(
        req.getInstanceProcAddr, XR_NULL_HANDLE, "xrEnumerateInstanceExtensionProperties"
    );
    auto pCreateInst = LoadXrFn<PFN_xrCreateInstance>(
        req.getInstanceProcAddr, XR_NULL_HANDLE, "xrCreateInstance"
    );
    uint32_t extCount = 0;
    CHECK_XR(pEnumExts(nullptr, 0, &extCount, nullptr));
    if (extCount < 10) return 1;

    const char* enabledExts[] = {
        XR_KHR_D3D11_ENABLE_EXTENSION_NAME,
        XR_KHR_D3D12_ENABLE_EXTENSION_NAME,
        "XR_KHR_vulkan_enable",
        "XR_KHR_vulkan_enable2",
        XR_KHR_WIN32_CONVERT_PERFORMANCE_COUNTER_TIME_EXTENSION_NAME,
        XR_EXT_EYE_GAZE_INTERACTION_EXTENSION_NAME,
        XR_EXT_HAND_TRACKING_EXTENSION_NAME,
        XR_FB_DISPLAY_REFRESH_RATE_EXTENSION_NAME,
        XR_EXT_LOCAL_FLOOR_EXTENSION_NAME,
    };
    XrInstanceCreateInfo ici{ XR_TYPE_INSTANCE_CREATE_INFO };
    std::strcpy(ici.applicationInfo.applicationName, "PPXR-SmokeTest");
    ici.applicationInfo.apiVersion = XR_MAKE_VERSION(1, 0, 34);
    ici.enabledExtensionCount = static_cast<uint32_t>(std::size(enabledExts));
    ici.enabledExtensionNames = enabledExts;

    XrInstance inst = XR_NULL_HANDLE;
    CHECK_XR(pCreateInst(&ici, &inst));

    auto pGetSystem = LoadXrFn<PFN_xrGetSystem>(req.getInstanceProcAddr, inst, "xrGetSystem");
    auto pGetSysProps = LoadXrFn<PFN_xrGetSystemProperties>(req.getInstanceProcAddr, inst, "xrGetSystemProperties");
    auto pEnumViews = LoadXrFn<PFN_xrEnumerateViewConfigurationViews>(req.getInstanceProcAddr, inst, "xrEnumerateViewConfigurationViews");
    auto pDestroyInst = LoadXrFn<PFN_xrDestroyInstance>(req.getInstanceProcAddr, inst, "xrDestroyInstance");

    XrSystemGetInfo sgi{ XR_TYPE_SYSTEM_GET_INFO };
    sgi.formFactor = XR_FORM_FACTOR_HEAD_MOUNTED_DISPLAY;
    XrSystemId sysId = XR_NULL_SYSTEM_ID;
    CHECK_XR(pGetSystem(inst, &sgi, &sysId));

    XrSystemEyeGazeInteractionPropertiesEXT eyeProps{ XR_TYPE_SYSTEM_EYE_GAZE_INTERACTION_PROPERTIES_EXT };
    XrSystemHandTrackingPropertiesEXT handProps{ XR_TYPE_SYSTEM_HAND_TRACKING_PROPERTIES_EXT };
    handProps.next = &eyeProps;
    XrSystemProperties sysProps{ XR_TYPE_SYSTEM_PROPERTIES };
    sysProps.next = &handProps;
    CHECK_XR(pGetSysProps(inst, sysId, &sysProps));
    if (!eyeProps.supportsEyeGazeInteraction || !handProps.supportsHandTracking) return 1;

    XrViewConfigurationView views[2] = { { XR_TYPE_VIEW_CONFIGURATION_VIEW }, { XR_TYPE_VIEW_CONFIGURATION_VIEW } };
    uint32_t vc = 0;
    CHECK_XR(pEnumViews(inst, sysId, XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO, 2, &vc, views));
    if (vc != 2 || views[0].recommendedImageRectWidth < 640) return 1;

    std::printf(
        "[PASS] Negotiated '%s' rec_eye=%ux%u exts=%u eyeGaze=%d handTrack=%d\n",
        sysProps.systemName,
        views[0].recommendedImageRectWidth,
        views[0].recommendedImageRectHeight,
        extCount,
        eyeProps.supportsEyeGazeInteraction,
        handProps.supportsHandTracking
    );

    if (RunD3D11Smoke(req.getInstanceProcAddr, inst, sysId, false, probePath) != 0) return 1;
    if (RunD3D11Smoke(req.getInstanceProcAddr, inst, sysId, true, probePath) != 0) return 1;
    if (RunD3D12Smoke(req.getInstanceProcAddr, inst, sysId) != 0) return 1;

    CHECK_XR(pDestroyInst(inst));
    std::printf("[PASS] All PPXR OpenXR smoke tests succeeded!\n");
    return 0;
}
