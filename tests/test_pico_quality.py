"""PICO quality patch tests. Pass a reconstructed ALVR path for extra GLES checks."""
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / "patches"


def postimage(name, path):
    patch = (PATCHES / name).read_text(encoding="utf-8")
    section = patch.split(f"/{path}\n@@", 1)[1].split("diff --git ", 1)[0]
    return "\n".join(line[1:] for line in section.splitlines() if line.startswith(("+", " ")))


def test_pico_only_tails_and_scope():
    recipe = (ROOT / "tools/ci/fetch_sources.sh").read_text(encoding="utf-8")
    arms = recipe.split('if [ "${P4PW_PICO:-0}" = 1 ]; then')[1:]
    for tree, product, files in [
        ("ALVR-20.13.0", "alvr", {"pico_inset.glsl", "present_ycbcr.glsl", "FrameRender.cpp",
                                  "FrameRender.h", "FrameDownsample.hlsl.inc", "PicoDownsample.h"}),
        ("pyrowave", "pyrowave", {"pyrowave_encoder.cpp", "wavelet_quant.comp",
                                  "slangmosh.hpp", "quest3-manifest.json"}),
    ]:
        patch = f"pico-quality-{product}.patch"
        assert recipe.count(patch) == 2
        commands = [f'git -C "$dest/{tree}" apply {flag}--binary --whitespace=error "$repo/patches/{patch}"'
                    for flag in ("--check ", "")]
        assert any([line.strip() for line in arm.split("\nfi", 1)[0].splitlines()
                    if patch in line] == commands for arm in arms)
        text = (PATCHES / patch).read_text(encoding="utf-8")
        assert {Path(line[6:]).name for line in text.splitlines() if line.startswith("+++ b/")} == files


def test_rgb_codes_through_production_matrices():
    forward = postimage("pico-dual-inset-alvr.patch", "PicoInsetAtlas.h")
    inset = postimage("pico-quality-alvr.patch", "pico_inset.glsl")
    single = postimage("pico-quality-alvr.patch", "present_ycbcr.glsl")
    assert "o.y = dot(Luma, rgb)" in forward
    assert forward.count("128.0/255.0 + dot(float3(") == 2
    matrix = [tuple(map(float, row.split(","))) for row in
              re.findall(r"(?:Luma = |dot\()float3\(([-0-9., ]+)\)", forward)]
    assert len(matrix) == 3
    for shader in (inset, single):
        assert "kChromaZero = 128.0 / 255.0;" in shader
        assert "kChromaScale = 255.0 / 254.0;" in shader
    for c in ("cb", "cr"):
        assert f"({c}[i] - kChromaZero) * kChromaScale" in inset
    assert "chroma = (chroma - kChromaZero) * kChromaScale;" in single
    assert not re.search(r"chroma = .* - 0\.5;", single)
    factors = re.findall(r"([0-9]+\.[0-9]+) \* yuv\.[yz]", inset)
    assert factors == re.findall(r"([0-9]+\.[0-9]+) \* chroma\.[xy]", single)
    red, green_cb, green_cr, blue = map(float, factors)
    assert "yuv.x + 1.5748 * yuv.z" in inset
    assert "yuv.x - 0.187324 * yuv.y - 0.468124 * yuv.z" in inset
    assert "yuv.x + 1.8556 * yuv.y" in inset
    colors = [(3, 19, 63), (255, 0, 0), (0, 255, 0), (0, 0, 255)]
    for rgb in colors + [(i, i, i) for i in range(256)]:
        y, cb, cr = (round(sum(a*b for a, b in zip(rgb, row)) + (128 if i else 0))
                     for i, row in enumerate(matrix))
        u, v = (cb - 128) * 255/254, (cr - 128) * 255/254
        decoded = (y + red*v, y - green_cb*u - green_cr*v, y + blue*u)
        result = tuple(round(min(255, max(0, c))) for c in decoded)
        assert max(abs(a-b) for a, b in zip(rgb, result)) <= 1
        if len(set(rgb)) == 1:
            assert (cb, cr) == (128, 128)
            assert result == rgb


def test_background_support_and_coarse_bypass():
    cpp = postimage("pico-quality-pyrowave.patch", "pyrowave_encoder.cpp")
    shader = postimage("pico-quality-pyrowave.patch", "wavelet_quant.comp")
    assert "width == 4928 && height == 4160 && chroma == ChromaSubsampling::Chroma444" in cpp
    assert "if (is_pdf2() && level < 3 && atlas_bg_weight < 1.0f)" in cpp
    assert "push.atlas_shift = level + 1;" in cpp and "if (shift == 0)" in shader
    assert "inv_quant * inv_quant * atlas_weight()" in shader
    assert "origin.y >= (2624 >> shift) + 2" in shader
    assert "origin.x + 32 <= (1536 >> shift) - 2" in shader
    assert "origin.x >= (1856 >> shift) + 2 && origin.x + 32 <= (3392 >> shift) - 2" in shader
    for shift in (1, 2, 3):
        radius = 2*((1 << shift) - 1)
        count = [0, 0]
        for y in range(0, 4160 >> shift, 32):
            for x in range(0, 4928 >> shift, 32):
                left = x+32 <= (1536 >> shift)-2
                right = x >= (1856 >> shift)+2 and x+32 <= (3392 >> shift)-2
                if y >= (2624 >> shift)+2 and (left or right):
                    assert (y << shift)-radius >= 2624
                    lo, hi = (0, 1536) if left else (1856, 3392)
                    assert max(0, (x << shift)-radius) >= lo
                    assert ((x+32) << shift)+radius <= hi
                    count[int(right)] += 1
        assert min(count) > 0


def test_five_tap_bounds_and_dc():
    shader = postimage("pico-quality-alvr.patch", "FrameDownsample.hlsl.inc")
    kernel = shader.split("float4 UpsampleEye(", 1)[1].split("#else", 1)[0]
    assert kernel.count("tex.SampleLevel(") == 5
    assert kernel.count("* inv, lo, hi)") == 3
    assert "min(bounds.xy, bounds.zw) + 0.5 * inv" in kernel
    assert "max(bounds.xy, bounds.zw) - 0.5 * inv" in kernel
    assert "sum / (1.0 - k.x * k.y)" in kernel
    assert "color = max(color, 0.0)" in shader
    # Half-texel inset in texel space. Check both sides and reversed UVs.
    for lo, hi in [(0, 4036), (4036, 8072), (8072, 4036), (3732, 0)]:
        for i in (-1, 0, 1, 137, 2799, 5598, 5599, 5600):
            p = lo + (i+.5)*(hi-lo)/5600 - .5
            f = p - math.floor(p)
            k = .5*f*(1-f)
            for x in (-1, f*(.5+f*(2-1.5*f))/(1+k), 2):
                tap = max(min(lo, hi)+.5, min(max(lo, hi)-.5, math.floor(p)+.5+x))
                assert min(lo, hi) <= math.floor(tap-.5) <= math.ceil(tap-.5) < max(lo, hi)
            for j in range(33):
                g = j/32
                ky = .5*g*(1-g)
                total = (1+k)*(1+ky) - k*(1+ky) - ky*(1+k)
                assert math.isclose(total/(1-k*ky), 1.0)


def compile_pico_variants(alvr):
    """Supplement check_alvr_shaders.py with direct_eye.rs's atlas and DFE defines."""
    res = alvr / "alvr/graphics/resources"
    base = (res / "direct_eye_fragment.glsl").read_text(encoding="utf-8")
    atlas = base.replace("// P4PW_ATLAS_FUNCTION", (res / "pico_inset.glsl").read_text(encoding="utf-8"))
    dfe = (base.replace("// Q3PW_PRESENT_FUNCTION", (res / "present_ycbcr.glsl").read_text(encoding="utf-8"))
           .replace("// Q3PW_FOVEATION_FUNCTION", (res / "light_foveation.glsl").read_text(encoding="utf-8")))
    variants = [(atlas, ["P4PW_ATLAS"]), (atlas, ["P4PW_ATLAS", "P4PW_ATLAS_YCBCR"])]
    for mask in range(4):
        flags = ["Q3PW_PRESENT_YCBCR", "Q3PW_FFE", "P4PW_VALID_RECT", "P4PW_DFE_GRID"]
        variants.append((dfe, flags + [f"Q3PW_FFE_FILTER_{axis}" for i, axis in enumerate("XY") if mask & (1 << i)]))
    with tempfile.TemporaryDirectory() as tmp:
        for i, (src, flags) in enumerate(variants):
            path = Path(tmp) / f"pico{i}.frag"
            defines = "".join(f"#define {flag}\n" for flag in flags)
            path.write_text(src.replace("#version 300 es\n", "#version 300 es\n"+defines, 1), encoding="utf-8")
            subprocess.run(["glslangValidator", path], check=True)
            print("OK", *flags)


if __name__ == "__main__":
    compile_pico_variants(Path(sys.argv[1]))
