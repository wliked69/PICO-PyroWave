// Offscreen RX 9070 XT test. Use the PICO build's cpp include directory.
// cl /std:c++17 /EHsc /O2 /I<cpp> pico_upsample_gpu.cpp d3d11.lib d3dcompiler.lib dxgi.lib
// pico_upsample_gpu.exe <cpp>/alvr_server/shader/FrameRender.fx
#define NOMINMAX
#include <d3d11.h>
#include <d3dcompiler.h>
#include <wrl/client.h>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <vector>

using Microsoft::WRL::ComPtr;
constexpr int srcW = 4036, srcH = 3732, dstW = 5600, dstH = 5176;

static void check(HRESULT hr) {
    if (FAILED(hr)) {
        fprintf(stderr, "D3D error %08lx\n", hr);
        std::exit(1);
    }
}

static ComPtr<ID3DBlob> compile(const char* src, const char* entry, const char* profile,
                                const D3D_SHADER_MACRO* macros = nullptr) {
    ComPtr<ID3DBlob> code, errors;
    HRESULT hr = D3DCompile(src, strlen(src), "probe", macros, nullptr, entry, profile,
        D3DCOMPILE_OPTIMIZATION_LEVEL3, 0, &code, &errors);
    if (errors) fprintf(stderr, "%s %s\n", entry, (char*)errors->GetBufferPointer());
    check(hr);
    return code;
}

int main(int argc, char** argv) {
    if (argc != 2) return 1;
    ComPtr<IDXGIFactory1> factory;
    check(CreateDXGIFactory1(IID_PPV_ARGS(&factory)));
    ComPtr<IDXGIAdapter> adapter;
    for (UINT i = 0; factory->EnumAdapters(i, &adapter) == S_OK; ++i) {
        DXGI_ADAPTER_DESC desc{};
        check(adapter->GetDesc(&desc));
        if (desc.VendorId == 0x1002 && wcsstr(desc.Description, L"Radeon RX 9070 XT")) break;
        adapter.Reset();
    }
    if (!adapter) return 1;
    ComPtr<ID3D11Device> dev;
    ComPtr<ID3D11DeviceContext> ctx;
    check(D3D11CreateDevice(adapter.Get(), D3D_DRIVER_TYPE_UNKNOWN, nullptr, 0, nullptr, 0,
                            D3D11_SDK_VERSION, &dev, nullptr, &ctx));
    static constexpr char vs[] = R"(
        struct Out {float4 pos:SV_POSITION; float2 uv:TEXCOORD; uint view:VIEW;};
        Out main(uint i:SV_VertexID) {
            uint eye = EYE_INDEX;
            float2 xy = float2(i%3==1?2:0,i%3==2?2:0);
            Out o;
            o.pos = float4(xy*float2(2,-2)+float2(-1,1),0,1);
            o.uv = eye ? float2(1-xy.x*0.5,1-xy.y) : xy*float2(0.5,1);
            o.view = eye;
            return o;
        })";
    static constexpr char filter[] =
#include "platform/win32/FrameDownsample.hlsl.inc"
        ;
    ComPtr<ID3D11VertexShader> vertex[2];
    for (int eye : {0, 1}) {
        const D3D_SHADER_MACRO def[] = {{"EYE_INDEX", eye ? "1" : "0"}, {nullptr, nullptr}};
        auto v = compile(vs, "main", "vs_5_0", def);
        check(dev->CreateVertexShader(v->GetBufferPointer(), v->GetBufferSize(), nullptr, &vertex[eye]));
    }
    ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    std::ifstream file(argv[1]);
    std::string original((std::istreambuf_iterator<char>(file)), {});
    const D3D_SHADER_MACRO up[] = {{"PICO_UPSAMPLE", "1"}, {nullptr, nullptr}};
    ComPtr<ID3D11PixelShader> ps[2];
    for (int i : {0,1}) {
        auto code = i ? compile(filter, "main", "ps_5_0", up) : compile(original.c_str(), "PS", "ps_5_0");
        check(dev->CreatePixelShader(code->GetBufferPointer(), code->GetBufferSize(), nullptr, &ps[i]));
    }
    // Eye-specific constant channels expose even one code of leakage. Green
    // alternates every third pixel and also contains a broad, flat midtone.
    std::vector<unsigned> pixels(2*srcW*srcH);
    for (int y = 0; y < srcH; ++y) for (int x = 0; x < 2*srcW; ++x) {
        unsigned g = y < srcH/3 ? 128 : ((x%3 == 0) ? 211 : 80);
        if (y >= 2*srcH/3) g = x%9 < 4 ? 255 : 0;
        pixels[2*srcW*y+x] = 0xff000000u | (x < srcW ? 255u : 255u << 16) | g << 8;
    }
    D3D11_TEXTURE2D_DESC td{};
    td.Width = 2*srcW; td.Height = srcH; td.ArraySize = td.MipLevels = td.SampleDesc.Count = 1;
    td.Format = DXGI_FORMAT_R8G8B8A8_UNORM_SRGB;
    td.BindFlags = D3D11_BIND_SHADER_RESOURCE;
    D3D11_SUBRESOURCE_DATA init{pixels.data(), 8*srcW, 0};
    ComPtr<ID3D11Texture2D> src, dst, read;
    check(dev->CreateTexture2D(&td, &init, &src));
    ComPtr<ID3D11ShaderResourceView> srv;
    check(dev->CreateShaderResourceView(src.Get(), nullptr, &srv));
    ID3D11ShaderResourceView* views[] = {srv.Get(), srv.Get()};
    ctx->PSSetShaderResources(0, 2, views);
    td.Width = 2*dstW; td.Height = dstH; td.BindFlags = D3D11_BIND_RENDER_TARGET;
    check(dev->CreateTexture2D(&td, nullptr, &dst));
    ComPtr<ID3D11RenderTargetView> target;
    check(dev->CreateRenderTargetView(dst.Get(), nullptr, &target));
    ctx->OMSetRenderTargets(1, target.GetAddressOf(), nullptr);
    td.BindFlags = 0; td.Usage = D3D11_USAGE_STAGING; td.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    check(dev->CreateTexture2D(&td, nullptr, &read));
    D3D11_SAMPLER_DESC sd{};
    sd.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR;
    sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
    sd.ComparisonFunc = D3D11_COMPARISON_NEVER;
    sd.MaxLOD = D3D11_FLOAT32_MAX;
    ComPtr<ID3D11SamplerState> sampler;
    check(dev->CreateSamplerState(&sd, &sampler));
    float gamma[] = {1,0,0,0}, bounds[] = {0,0,.5f,1, 1,1,.5f,0};
    ComPtr<ID3D11Buffer> cb[2];
    for (int i : {0,1}) {
        ctx->PSSetSamplers(i, 1, sampler.GetAddressOf());
        D3D11_BUFFER_DESC bd{};
        bd.ByteWidth = i ? sizeof(bounds) : sizeof(gamma);
        bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
        D3D11_SUBRESOURCE_DATA data{i ? bounds : gamma};
        check(dev->CreateBuffer(&bd, &data, &cb[i]));
        ctx->PSSetConstantBuffers(i, 1, cb[i].GetAddressOf());
    }
    auto draw = [&](int arm) {
        ctx->PSSetShader(ps[arm].Get(), nullptr, 0);
        for (int eye : {0, 1}) {
            ctx->VSSetShader(vertex[eye].Get(), nullptr, 0);
            D3D11_VIEWPORT vp{float(dstW*eye),0,float(dstW),float(dstH),0,1};
            ctx->RSSetViewports(1, &vp);
            ctx->Draw(3, 0);
        }
    };

    auto query = [&](D3D11_QUERY kind) {
        ComPtr<ID3D11Query> q;
        D3D11_QUERY_DESC desc{kind, 0};
        check(dev->CreateQuery(&desc, &q));
        return q;
    };
    auto data = [&](ID3D11Query* q, auto& value) {
        HRESULT hr;
        do { hr = ctx->GetData(q, &value, sizeof(value), 0); } while (hr == S_FALSE);
        check(hr);
    };
    constexpr int count = 8;
    auto disjoint = query(D3D11_QUERY_TIMESTAMP_DISJOINT);
    ComPtr<ID3D11Query> stamps[count+1];
    for (auto& stamp : stamps) stamp = query(D3D11_QUERY_TIMESTAMP);
    std::vector<double> times[2];
    for (int rep = -1; rep < 4; ++rep) for (int arm : {0, 1, 1, 0}) {
        ctx->Begin(disjoint.Get());
        ctx->End(stamps[0].Get());
        for (int k = 0; k < count; k++) {
            draw(arm);
            ctx->End(stamps[k+1].Get());
        }
        ctx->End(disjoint.Get());
        D3D11_QUERY_DATA_TIMESTAMP_DISJOINT clock{};
        data(disjoint.Get(), clock);
        if (clock.Disjoint) return 1;
        UINT64 prev = 0;
        for (auto& stamp : stamps) {
            UINT64 t;
            data(stamp.Get(), t);
            if (prev && rep >= 0) times[arm].push_back(1000.0*(t-prev)/clock.Frequency);
            prev = t;
        }
    }
    double contrast[2] = {};
    for (int arm : {0,1}) {
        auto& t = times[arm];
        if (t.size() != 64) return 1;
        std::sort(t.begin(),t.end());
        draw(arm);
        ctx->CopyResource(read.Get(), dst.Get());
        D3D11_MAPPED_SUBRESOURCE map{};
        check(ctx->Map(read.Get(), 0, D3D11_MAP_READ, 0, &map));
        int errors = 0;
        for (int y = 0; y < dstH; ++y) {
            auto* row = (unsigned*)((unsigned char*)map.pData + y*map.RowPitch);
            for (int x = 0; x < 2*dstW; ++x) {
                int green = (row[x] >> 8) & 255;
                unsigned expected = x < dstW ? 0xff0000ffu : 0xffff0000u;
                if ((row[x] & 0xffff00ffu) != expected) ++errors;
                if (x < dstW && y < dstH/3-5 && abs(green-128)>1) return 1;
                if (x > 4 && x < dstW-4 && y == dstH/2)
                    contrast[arm] += abs(green - int((row[x-1] >> 8) & 255));
            }
        }
        ctx->Unmap(read.Get(), 0);
        printf("RX 9070 XT %s n=%zu stereo p50=%.5f p95=%.5f ms, cross-eye/DC errors=%d, edge=%.3f\n",
            arm ? "Catmull-Rom" : "FrameRender", t.size(), (t[31]+t[32])*0.5, t[60],
            errors, contrast[arm]/(dstW-9));
        if (arm && errors) return 1;
    }
    if (contrast[1] <= contrast[0]) return 1;

    // A UNORM target could hide undershoot or a NaN. Read the black/white bars
    // in float before target conversion, at the same texel phases as the full draw.
    td.Width = 128;
    td.Height = 32;
    td.Usage = D3D11_USAGE_DEFAULT;
    td.BindFlags = D3D11_BIND_RENDER_TARGET;
    td.CPUAccessFlags = 0;
    td.Format = DXGI_FORMAT_R32G32B32A32_FLOAT;
    check(dev->CreateTexture2D(&td, nullptr, dst.ReleaseAndGetAddressOf()));
    check(dev->CreateRenderTargetView(dst.Get(), nullptr, target.ReleaseAndGetAddressOf()));
    ctx->OMSetRenderTargets(1, target.GetAddressOf(), nullptr);
    td.Usage = D3D11_USAGE_STAGING;
    td.BindFlags = 0;
    td.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    check(dev->CreateTexture2D(&td, nullptr, read.ReleaseAndGetAddressOf()));
    D3D11_VIEWPORT vp{0,-4000,float(dstW),float(dstH),0,1};
    ctx->RSSetViewports(1, &vp);
    ctx->VSSetShader(vertex[0].Get(), nullptr, 0);
    ctx->PSSetShader(ps[1].Get(), nullptr, 0);
    ctx->Draw(3, 0);
    ctx->CopyResource(read.Get(), dst.Get());
    D3D11_MAPPED_SUBRESOURCE fp{};
    check(ctx->Map(read.Get(), 0, D3D11_MAP_READ, 0, &fp));
    float lo = 1, hi = 0;
    for (UINT y = 0; y < td.Height; ++y) {
        auto row = (float*)((unsigned char*)fp.pData + y*fp.RowPitch);
        for (UINT x = 0; x < td.Width*4; ++x) {
            if (!std::isfinite(row[x]) || row[x] < 0.f) return 1;
            if (x%4 == 1) {
                lo = std::min(lo, row[x]);
                hi = std::max(hi, row[x]);
            }
        }
    }
    ctx->Unmap(read.Get(), 0);
    printf("Linear green on black/white stripes min=%.6f max=%.6f\n", lo, hi);
    return lo < 0.01f && hi > 0.99f ? 0 : 1;
}
