"""Offline PDF2 quality study. Run after the PICO streamer build, from the repo root.

Supply the original Windows DLL. Both arms use the original decoder. Requires
NumPy and OpenCV. No display, capture, sockets, XR or installed streamer.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
import tempfile

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.pico import build_pico as build
from tools.pico.b0 import pws2_budget
from tools.pico.inset_probe import ATLAS, BG, INSET, MATRIX, TILES, header
from tools.pico.roi_probe import DLL, frames_from_wave, largest_block
from tools.quest3.quality_score import psnr, psnr_hvs_m


def chart(seed):
    """Two related views, central native UI, dark ramps and linear-light area backgrounds."""
    w, h = 5600, 5176
    atlas = np.zeros((3, ATLAS[1], ATLAS[0]), np.uint8)
    rng = np.random.default_rng(seed)
    matrix = np.float32(MATRIX)
    lut = np.arange(256, dtype=np.float32) / 255
    lut = np.where(lut < .04045, lut / 12.92, ((lut + .055) / 1.055)**2.4)
    # Multiscale detail across the entire field, including outside the crop.
    world = np.full((h, w, 3), [74, 103, 119], np.float32)
    for scale, sigma in [(410, 29), (67, 19), (11, 13), (3, 7), (1, 3)]:
        field = rng.normal(0, sigma, (h // scale, w // scale)).astype(np.float32)
        world += cv2.resize(field, (w, h), interpolation=cv2.INTER_CUBIC)[:, :, None]
    world = np.clip(world, 0, 255).astype(np.uint8)
    for y in range(100, h, 123):
        cv2.line(world, (0, y), (w-1, y + 160), (32, 46, 70), 3, cv2.LINE_AA)
    for eye in range(2):
        view = np.roll(world, 19 * eye, axis=1)
        x0, y0 = (w - INSET) // 2, (h - INSET) // 2
        tile = view[y0:y0+INSET, x0:x0+INSET]
        x = np.linspace(0, 1, INSET, dtype=np.float32)
        y = np.linspace(0, 1, 448, dtype=np.float32)[:, None]
        tile[:448] = np.rint((x + y)[..., None] * [16, 23, 38] + [3, 9, 22])
        for i in range(16):
            color = tuple(int(v) for v in rng.integers(12, 245, 3))
            cv2.rectangle(tile, (144*i, 448), (144*i+143, 666), color, -1)
            for j in range(0, 132, 6):
                cv2.line(tile, (144*i+j, 563), (144*i+j+9, 665), color[::-1], 1)
        # Single-pixel lines with changing phases, pitches and polarity.
        for i, pitch in enumerate([2, 3, 5, 8, 12, 19]):
            grid = tile[680:1080, i*384:(i+1)*384]
            grid[:] = (30, 39, 51)
            grid[:, (eye+seed) % pitch::pitch] = (188, 213, 231)
            grid[(i+seed) % pitch::pitch] = (224, 176, 112)
        for i in range(30):
            color = [(242, 247, 255), (255, 140, 56), (69, 212, 240)][i % 3]
            cv2.putText(tile, f"Altitude {321+i:04d} m    Speed 126.5    AaBb 01 Il / "
                        "Signal 90 Hz    0123456789    RGB", (20+eye, 1110+i*38),
                        cv2.FONT_HERSHEY_SIMPLEX, .47 + .17*(i % 6), color, 1, cv2.LINE_AA)
        bg = cv2.resize(cv2.LUT(view, lut), (BG, BG), interpolation=cv2.INTER_AREA)
        bg = 255 * np.where(bg < .0031308, 12.92*bg, 1.055*bg**(1/2.4) - .055)
        for index, rgb in [(eye, tile), (2+eye, bg)]:
            tx, ty, size, _ = TILES[index]
            yuv = cv2.transform(rgb.astype(np.float32), matrix)
            yuv[:, :, 1:] += 128
            if index < 2:
                yuv[:, :, 0] -= .09 * cv2.Laplacian(yuv[:, :, 0], cv2.CV_32F,
                                                     borderType=cv2.BORDER_REPLICATE)
            atlas[:, ty:ty+size, tx:tx+size] = np.rint(yuv.clip(0, 255)).transpose(2, 0, 1)
    return atlas


def score(src, dst):
    def stereo(image, layer):
        return np.concatenate([image[:, y:y+h, x:x+w] for x, y, w, h in TILES[layer:layer+2]], axis=2)

    metrics = {}
    for idx, prefix in [(0, "inset"), (2, "bg")]:
        a, b = stereo(src, idx), stereo(dst, idx)
        for name, u, v in zip(("Y", "Cb", "Cr"), a, b):
            metrics[f"{prefix}_{name}"] = psnr(u, v)
        if idx == 0:
            metrics["hvs"] = psnr_hvs_m(a[0], b[0], 3552 / 99)
            # Project onto the reference Laplacian so uncorrelated noise does not score as detail.
            def laplacian(image):
                return np.concatenate([cv2.Laplacian(eye, cv2.CV_32F)[681:-1, 1:-1]
                                       for eye in np.hsplit(image[0], 2)])
            ref, out = laplacian(a), laplacian(b)
            metrics["lap_pct"] = 100 * float(np.sum(ref*out, dtype=np.float64) /
                                             np.sum(ref*ref, dtype=np.float64))
            metrics["gradient_Y"] = psnr(a[0, 32:416, :], b[0, 32:416, :])
            metrics["gradient_C"] = psnr(a[1:, 32:416, :], b[1:, 32:416, :])
        else:
            # Interior of the same ramp in the full-field layer, away from its edges.
            metrics["bg_gradient_Y"] = psnr(a[0, 442:535, :].reshape(93, 2, BG)[:, :, 470:1066],
                                            b[0, 442:535, :].reshape(93, 2, BG)[:, :, 470:1066])
    return metrics


def probes(args, work):
    env, _ = build.build_env(args)
    pw = args.root / "research/pyrowave"
    release = pw / "build-interop/Release"
    cpp = args.root / "research" / build.ALVR / "alvr/server_openvr/cpp/platform/win32"
    subprocess.run([Path(env["P4PW_MSVC_BIN"]) / "cl.exe", "/nologo", "/EHsc", "/O2", "/MD", "/std:c++17",
                    "/DP4PW_SYNTHETIC_INSET", "/DP4PW_SYNTHETIC_ROI", f"/I{cpp}", f"/I{pw}",
                    f"/I{pw}/Granite/third_party/khronos/vulkan-headers/include",
                    ROOT / "tools/pyrowave_d3d11/main.cpp", "/Fe:probe.exe", "/link",
                    release / "pyrowave-shared.lib", "d3d11.lib", "dxgi.lib", "d3dcompiler.lib"],
                   cwd=work, env=env, check=True)
    for name, dll in [("before", args.baseline), ("after", release / DLL)]:
        folder = work / name
        folder.mkdir()
        shutil.copy2(dll, folder / DLL)
        shutil.copy2(work / "probe.exe", folder)
    env = {k: v for k, v in env.items() if not k.startswith(("PYROWAVE_", "P4PW_SYNTH_"))}
    env.update(PYROWAVE_3PLANE="1", PYROWAVE_ENCODE_TIMESTAMPS="1")
    return env


def measure(work, env, source, cap, frames, name, knobs):
    wave = work / "frame.wave"

    def run(arm, *params):
        cmd = [work / arm / "probe.exe", work / "chart.y4m", wave, *map(str, params)]
        result = subprocess.run(cmd, cwd=work / arm, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, check=True, timeout=90)
        lines = result.stdout.decode(errors="replace").splitlines()
        if not any(s.startswith("P4PW_GPU_ADAPTER AMD Radeon RX 9070 XT") for s in lines):
            raise RuntimeError("unmatched adapter")
        return [json.loads(s.split(" ", 1)[1]) for s in lines if s.startswith("P4PW_GPU_ENCODE ")]

    if knobs:
        cpd, lf, weight = knobs
        env = dict(env, PYROWAVE_CPD_NYQUIST=str(cpd), PYROWAVE_LF_BOOST=f"3,{lf}",
                   PYROWAVE_ATLAS_BG_RDO_WEIGHT=str(weight))
    samples = run(name, cap, frames)
    prefix, encoded = frames_from_wave(wave, ATLAS, cap)
    if len(encoded) != frames or len(samples) != frames:
        raise RuntimeError("incomplete GPU run")
    last = encoded[-1]
    largest_block(last[4:], ATLAS)
    wave.write_bytes(prefix + last)
    decoded = wave.with_suffix(".wave.yuv")
    decoded.unlink(missing_ok=True)
    run("before", "--decode-inset")
    image = np.fromfile(decoded, np.uint8).reshape(source.shape)
    return dict(arm=name, knobs=knobs, cap=cap, size=len(last)-4,
                decoded_sha256=hashlib.sha256(image).hexdigest(),
                gpu_ms=[s["gpu_ms"] for s in samples[2:]], **score(source, image))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=build.DEFAULT_ROOT)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=5)
    parser.add_argument("--sweep", nargs="+", help="cpd,coarse_amplitude,background_power triples")
    parser.add_argument("--raw", action="store_true", help="codec-only Mbps, without PWS2 pacing reserve")
    args = parser.parse_args()
    args.root, args.tools, args.client = args.root.resolve(), build.DEFAULT_TOOLS, False
    if build.fb.running_vr():
        raise SystemExit("VR active")
    if args.sweep:
        arms = [("before", None)] + [("after", list(map(float, v.split(",")))) for v in args.sweep]
        n = 3
    else:
        arms = [(name, None) for name in ("before", "after", "after", "before")]
        n = 12
    with tempfile.TemporaryDirectory(prefix="pdf2-quality-", dir=args.root) as tmp:
        work = Path(tmp)
        env = probes(args, work)
        src = chart(args.seed)
        with (work / "chart.y4m").open("wb") as f:
            f.write(header() + b"\n")
            for _ in range(n):
                f.write(b"FRAME\n")
                src.tofile(f)
        for rate in (1350, 900):
            target = rate * 1_000_000 // 720 if args.raw else pws2_budget(rate).codec_bytes * 92 // 100
            for name, knobs in arms:
                row = measure(work, env, src, target & ~3, n, name, knobs)
                row.update(seed=args.seed, mbps=rate, raw=args.raw, gpu_p50=median(row["gpu_ms"]))
                print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
