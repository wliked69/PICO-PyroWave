"""Host-only PICO regression: synthetic R8 -> actual D3D11/Vulkan encoder -> PWS2 / decoder.

Run the paired build and host Rust tests first. No swapchain, desktop capture, network, XR or adb.
"""
import argparse
import ctypes as C
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from tools.pico import build_pico as build

W, H, CAP = 3840, 1920, 400000
DLL = "libpyrowave-shared-0.dll"


def make_chart(path):
    with path.open("wb") as f:
        f.write(b"YUV4MPEG2 W3840 H1920 F90:1 Ip A1:1 C444 XCOLORRANGE=FULL\nFRAME\n")
        for plane in range(3):
            rows = []
            for y in range(32):
                if plane == 0:
                    row = bytes(70 + ((x // 11 + y // 8) % 2) * 85 for x in range(W))
                else:
                    row = bytes(122 + plane*4 + (5 if (x//96)%2 else -7)
                                + (45 if (x//48)%2 else 30) * (-1 if (x+y+plane)&1 else 1)
                                for x in range(W))
                rows.append(row)
            for y in range(H):
                f.write(rows[y % 32])


def score(folder):
    """Decode the two streams, score Cb/Cr against the known uncompressed input."""
    lib = C.CDLL(str(folder / DLL))
    class Info(C.Structure):
        _fields_ = [("device", C.c_void_p), ("width", C.c_int), ("height", C.c_int),
                    ("chroma", C.c_int), ("fragment", C.c_bool), ("wavelet", C.c_int)]
    class Cpu(C.Structure):
        _fields_ = [("planes", C.c_void_p*3), ("row", C.c_size_t*3), ("size", C.c_size_t*3),
                    ("width", C.c_int), ("height", C.c_int), ("fmt", C.c_int)]
    def checked(name, *args):
        if getattr(lib, "pyrowave_" + name)(*args):
            raise RuntimeError("PyroWave probe failed: " + name)
    device = C.c_void_p()
    checked("create_default_device", C.byref(device))
    info = Info(device, W, H, 1, False, 1)
    src = (folder / "chart.y4m").read_bytes().split(b"FRAME\n", 1)[1]
    assert len(src) == 3*W*H
    try:
        for mode in ("off", "on"):
            dec = C.c_void_p()
            checked("decoder_create", C.byref(info), C.byref(dec))
            try:
                frame = (folder / (mode + ".wave")).read_bytes()[44:]
                checked("decoder_push_packet", dec, C.create_string_buffer(frame), C.c_size_t(len(frame)))
                if not lib.pyrowave_decoder_decode_is_ready(dec, C.c_bool(False)):
                    raise ValueError("incomplete GPU frame")
                dst = (C.c_ubyte * (3*W*H))()
                planes = (C.c_void_p*3)(*(C.addressof(dst) + i*W*H for i in range(3)))
                buf = Cpu(planes, (C.c_size_t*3)(W,W,W), (C.c_size_t*3)(W*H,W*H,W*H), W,H,2)
                checked("decoder_decode_cpu_buffer_synchronous", dec, C.byref(buf))
                out = bytes(dst)
                result = {"roi": mode, "codec_bytes": len(frame)}
                for name, lo, hi in [("center",832,1088), ("outer",64,224)]:
                    total = 0
                    for eye in range(2):
                        for plane in (1,2):
                            for y in range(lo,hi):
                                pos = (plane*H+y)*W + (W//2)*eye + lo
                                end = pos + hi-lo
                                total += sum(abs(a-b) for a,b in zip(src[pos:end],out[pos:end]))
                    result[name + "_chroma_mae"] = round(total/(4*(hi-lo)**2),4)
                print("P4PW_SCORE", json.dumps(result))
            finally:
                lib.pyrowave_decoder_destroy(dec)
    finally:
        lib.pyrowave_device_destroy(device)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--score-worker":
        return score(Path(sys.argv[2]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=build.DEFAULT_ROOT, help="paired build root")
    parser.add_argument("--rust-test-root", type=Path, help="already tested identical PICO source tree")
    args = parser.parse_args()
    args.root = args.root.resolve()
    args.tools, args.client = build.DEFAULT_TOOLS, False
    if build.fb.running_vr():
        raise SystemExit("Active VR session: synthetic GPU probe not run")
    env, _ = build.build_env(args)
    test_root = (args.rust_test_root or args.root).resolve()
    a = test_root / "research" / build.ALVR
    if test_root != args.root:
        # Never replay with a packet parser or assembler from an older build.
        paired = args.root / "research" / build.ALVR
        for source in ("alvr/packets/src/pws2.rs", "alvr/packets/src/dfe.rs",
                       "alvr/client_core/src/wired_video/assembler_v2.rs", "alvr/packets/src/phase_b_vectors.json"):
            if (paired/source).read_bytes() != (a/source).read_bytes():
                raise SystemExit("probe and tested sources differ")
    pw = args.root / "research/pyrowave"
    release = pw / "build-interop/Release"
    def run(cmd, **kw):
        # The old standalone sample reports adapter details. Only forward aggregate probe records.
        res = subprocess.run(list(map(str,cmd)), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             timeout=300, **kw)
        for line in res.stdout.decode("utf-8",errors="replace").splitlines():
            if line.startswith(("P4PW_SCORE ", "P4PW_BITSTREAM ")):
                print(line)
        if res.returncode:
            raise SystemExit(f"{Path(cmd[0]).name} failed ({res.returncode})")
    with tempfile.TemporaryDirectory(prefix="p4pw-synth-", dir=args.root) as tmp:
        work = Path(tmp)
        make_chart(work / "chart.y4m")
        run([Path(env["P4PW_MSVC_BIN"]) / "cl.exe", "/nologo", "/EHsc", "/O2", "/MD", "/std:c++17",
             "/DP4PW_SYNTHETIC_ROI", "/I"+str(pw), "/I"+str(pw/"Granite/third_party/khronos/vulkan-headers/include"),
             REPO/"tools/pyrowave_d3d11/main.cpp", "/Fe:probe.exe", "/link", release/"pyrowave-shared.lib",
             "d3d11.lib", "dxgi.lib"], cwd=work)
        shutil.copy2(release/DLL, work/DLL)
        env = {k:v for k,v in env.items() if not k.startswith("PYROWAVE_") and k != "P4PW_SYNTH_ROI"}
        env["PYROWAVE_3PLANE"] = "1"
        for mode in ("off", "on"):
            if mode == "on":
                env["P4PW_SYNTH_ROI"] = "1"
            run([work/"probe.exe", "chart.y4m", mode+".wave", CAP, "1"], cwd=work)
            data = (work/(mode+".wave")).read_bytes()
            if not (52 <= len(data) <= 44+CAP and data[:8] == b"PYROWAVE"
                    and struct.unpack_from("<I",data,40)[0] == len(data)-44):
                raise ValueError("invalid size from real encoder")
        run([sys.executable, Path(__file__).resolve(), "--score-worker", work], cwd=work)
        env.update(P4PW_SYNTH_PROBE_DIR=str(work), CARGO_TARGET_DIR=str(test_root/"rust-target-phase-b"),
                   CARGO_NET_OFFLINE="true")
        run([Path(env["CARGO_HOME"])/"bin/cargo.exe", "test", "--locked", "--offline", "-p", "alvr_client_core",
             "--lib", "real_gpu_bitstream_replay", "--", "--nocapture"], cwd=a)


if __name__ == "__main__":
    main()
