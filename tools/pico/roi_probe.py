"""Host-only PICO regression: synthetic R8 -> actual D3D11/Vulkan encoder -> PWS2 / decoder.

Run the paired build and host Rust tests first. No swapchain, desktop capture, network, XR or adb.
"""
import argparse
import ctypes as C
import json
import os
from pathlib import Path
import shutil
from statistics import median
import struct
import subprocess
import sys
import tempfile
import time

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from tools.pico import build_pico as build
from tools.pico.b0 import pws2_budget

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


def dfe_cases(label, eye, caps):
    # The PWS2 handshake uses a square per-eye canvas. The Light grid saves
    # ceil(eye/15) pixels per axis; both axes align independently.
    valid = eye - (eye + 14) // 15
    coded = (valid + 31) // 32 * 32
    for mbps in caps:
        for mode in ("Off", "XorK4"):
            name = f"{label}-light-{mode.lower()}"
            if mbps != 800:
                name += f"-{mbps}"
            yield dict(name=name, size=[2 * coded, coded], expanded=[eye, eye],
                       protection=mode, cap_mbps=mbps,
                       cap_bytes=pws2_budget(mbps, mode=mode).codec_bytes)


def large_cases():
    cases = []
    for label, eye in [("4k", 3840), ("max", 5504)]:
        for mbps in [800, 2000]:
            cases.append(dict(name=f"{label}-static-{mbps}", size=[2 * eye, eye], expanded=None,
                              cap_bytes=(mbps * 1_000_000 // 720) & ~3))
        cases.extend(dfe_cases(label, eye, (800,)))
    # Also probe the separately requested 7200x3616 as raw SBS. 3600 is not a 32-aligned
    # per-eye width and cannot be a negotiated PWS2 Light canvas.
    cases.append(dict(name="4k-extra-7200x3616", size=[7200, 3616], expanded=None,
                      cap_bytes=(800_000_000 // 720) & ~3))
    return cases


def high_rate_cases():
    return list(dfe_cases("4k", 3840, (800, 1200, 2000)))


def make_large_chart(path, width, height, frames):
    """Public synthetic stereo: large colour/luma features and fine detail in both eyes."""
    eye_width = width // 2
    pixels = range(width)
    with path.open("wb") as f:
        f.write(f"YUV4MPEG2 W{width} H{height} F90:1 Ip A1:1 C444 XCOLORRANGE=FULL\n".encode())
        planes = []
        for c in range(3):
            tiles = []
            for band in range(2):
                for dy in range(16):
                    if c == 0:
                        tile = bytes(50 + (x // 192 + band) % 2 * 80
                                     + (x // 11 + dy // 4) % 2 * 50
                                     + 16 * (x >= eye_width) for x in pixels)
                    else:
                        tile = bytes(86 + (x // (128 + c * 32) + band) % 2 * 68
                                     + (x + dy + c) % 2 * 25
                                     + 16 * ((x >= eye_width) == (c == 1)) for x in pixels)
                    tiles.append(tile)
            planes.append(tiles)
        for _ in range(frames):
            f.write(b"FRAME\n")
            for tiles in planes:
                for y in range(height):
                    f.write(tiles[16 * ((y // 96) % 2) + y % 16])


def frames_from_wave(path, size, cap):
    data = path.read_bytes()
    if len(data) < 52 or data[:8] != b"PYROWAVE" or struct.unpack_from("<ii", data, 8) != tuple(size):
        raise ValueError("invalid .wave container/geometry")
    header = data[:40]
    frames = []
    offset = 40
    while offset < len(data):
        n = struct.unpack_from("<I", data, offset)[0]
        if not (8 <= n <= cap and n % 4 == 0 and offset + 4 + n <= len(data)):
            raise ValueError("invalid frame length from real encoder")
        frames.append(data[offset:offset+4+n])
        offset += 4 + n
    return header, frames


def largest_block(frame, size):
    # Report the largest 24-bit block index actually encoded. No synthetic packet data.
    a, b = struct.unpack_from("<II", frame)
    if ((a & 0x3fff) + 1, ((a >> 14) & 0x3fff) + 1) != tuple(size) or (a >> 31) != 1 or (b >> 24) & 7 != 5:
        raise ValueError("unexpected CDF 5/3 444 sequence")
    offset, indices = 8, set()
    while offset < len(frame):
        a, control = struct.unpack_from("<II", frame, offset)
        n = ((a >> 16) & 0xfff) * 4
        index = control >> 8
        if n < 8 or offset + n > len(frame) or index in indices:
            raise ValueError("invalid encoder packet")
        indices.add(index)
        offset += n
    if len(indices) != b & 0xff_ffff or not indices:
        raise ValueError("invalid encoder block count")
    return max(indices)


def large_probe(args, work, env, run, a, cases, label):
    (work / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
    for case in cases:
        name, size, cap = (case[k] for k in ("name", "size", "cap_bytes"))
        chart = work / f"{size[0]}x{size[1]}.y4m"
        if not chart.exists():
            make_large_chart(chart, *size, args.frames)
        wave = work / (name + ".wave")
        command = [work / "probe.exe", chart, wave, cap, args.frames]
        output = run(command, cwd=work)
        if not any(line.startswith("P4PW_GPU_ADAPTER ") for line in output):
            raise ValueError("did not confirm adapter match")
        samples = [json.loads(line.split(" ", 1)[1]) for line in output if line.startswith("P4PW_GPU_ENCODE ")]
        header, frames = frames_from_wave(wave, size, cap)
        if len(frames) != args.frames or len(samples) != args.frames:
            raise ValueError(f"incomplete encode samples for {name}")
        case["max_block_index"] = max(largest_block(frame[4:], size) for frame in frames)
        case["gpu_ms_p50"] = median(sample["gpu_ms"] for sample in samples[1:])
        case["wall_ms_p50"] = median(sample["wall_ms"] for sample in samples[1:])
        case["codec_bytes_min"], case["codec_bytes_max"] = min(map(len, frames)) - 4, max(map(len, frames)) - 4
        wave.write_bytes(header + frames[-1])
        print("P4PW_LARGE_ENCODE", json.dumps(case), flush=True)
    # The Rust tests run the actual packet planner/assemblers. XOR4 erases shard zero,
    # Off is a negative control. They write the byte-identical recovered frame for decode.
    rust_env = dict(env, P4PW_LARGE_PROBE_DIR=str(work))
    cmd = [Path(env["CARGO_HOME"]) / "bin/cargo.exe", "test", "--locked", "--offline", "-p",
           "alvr_client_core", "--lib", "real_gpu_large_", "--", "--nocapture"]
    rows = run(cmd, cwd=a, env=rust_env)
    for case in cases:
        name, size = case["name"], case["size"]
        chart = work / f"{size[0]}x{size[1]}.y4m"
        recovered = work / (name + ".recovered.wave")
        case["transport"] = next(line for line in rows if f"case={name} " in line)
        decode = run([work / "probe.exe", chart, recovered, "--decode"], cwd=work)
        case["decoded"] = json.loads(next(line.split(" ", 1)[1] for line in decode
                                          if line.startswith("P4PW_GPU_DECODE ")))
    log = args.root / "logs" / time.strftime(f"pico-{label}-probe-%Y%m%dT%H%M%S.json")
    log.parent.mkdir(exist_ok=True)
    log.write_text(json.dumps({"adapter": "AMD Radeon RX 9070 XT", "frames_per_case": args.frames,
                               "cases": cases}, indent=2) + "\n", encoding="utf-8")
    print(f"{label} encode, transport replay and GPU decode: {len(cases)}/{len(cases)}. Report: {log}")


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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--large", action="store_true", help="run 4K and Max GPU/transport acceptance")
    mode.add_argument("--high-rate", action="store_true", help="run 4K Light DFE 800/1200/2000 Mbps, Off and XOR4")
    mode.add_argument("--inset", action="store_true", help="PDF2 900 and paced 2200 Mbps, full and sparse layout 7")
    parser.add_argument("--baseline-dll", type=Path, default=os.getenv("P4PW_BASELINE_DLL"),
                        help="original PICO DLL for inset parity (default: current DLL's ordinary encoder)")
    parser.add_argument("--bench-frames", type=int, help="standalone 90 Hz inset ABBA frames per arm (first 25%% warmup)")
    parser.add_argument("--frames", type=int, default=5, help="frames per large case (first is warmup)")
    args = parser.parse_args()
    if args.bench_frames is not None and (not args.inset or not 40 <= args.bench_frames <= 1200):
        parser.error("--bench-frames needs --inset and 40 to 1200 frames")
    if args.baseline_dll is not None:
        args.baseline_dll = args.baseline_dll.resolve(strict=True)
    if not 2 <= args.frames <= 12:
        parser.error("--frames must be between 2 and 12")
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
                       "alvr/client_core/src/wired_video.rs", "alvr/client_core/src/wired_video/assembler_v2.rs",
                       "alvr/packets/src/lib.rs", "alvr/packets/src/inset.rs",
                       "alvr/packets/src/phase_b_vectors.json"):
            if (paired/source).read_bytes() != (a/source).read_bytes():
                raise SystemExit("probe and tested sources differ")
    pw = args.root / "research/pyrowave"
    release = pw / "build-interop/Release"
    def run(cmd, env=None, **kw):
        res = subprocess.run(list(map(str,cmd)), env=env or probe_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             timeout=300, **kw)
        rows = res.stdout.decode("utf-8",errors="replace").splitlines()
        for line in rows:
            if line.startswith(("P4PW_SCORE ", "P4PW_BITSTREAM ", "P4PW_GPU_", "P4PW_LEGACY ")):
                print(line, flush=True)
        if res.returncode:
            for line in rows:
                if line.startswith(("FAILED ", "error", "test result:", "thread ", "RX 9070", "invalid GPU")):
                    print(line, file=sys.stderr)
            raise SystemExit(f"{Path(cmd[0]).name} failed ({res.returncode})")
        return rows
    probe_env = env
    with tempfile.TemporaryDirectory(prefix="p4pw-synth-", dir=args.root) as tmp:
        work = Path(tmp)
        inset_flags = []
        if args.inset:
            cpp = args.root / "research" / build.ALVR / "alvr/server_openvr/cpp/platform/win32"
            inset_flags = ["/DP4PW_SYNTHETIC_INSET", f"/I{cpp}"]
        run([Path(env["P4PW_MSVC_BIN"]) / "cl.exe", "/nologo", "/EHsc", "/O2", "/MD", "/std:c++17",
             *inset_flags, "/DP4PW_SYNTHETIC_ROI", "/I"+str(pw), "/I"+str(pw/"Granite/third_party/khronos/vulkan-headers/include"),
             REPO/"tools/pyrowave_d3d11/main.cpp", "/Fe:probe.exe", "/link", release/"pyrowave-shared.lib",
             "d3d11.lib", "dxgi.lib", *(["d3dcompiler.lib"] if args.inset else [])], cwd=work)
        shutil.copy2(release/DLL, work/DLL)
        probe_env = {k:v for k,v in env.items() if not k.startswith(("PYROWAVE_", "P4PW_SYNTH_"))}
        probe_env.update(PYROWAVE_3PLANE="1", PYROWAVE_ENCODE_TIMESTAMPS="1",
                         CARGO_TARGET_DIR=str(test_root/"rust-target-phase-b"), CARGO_NET_OFFLINE="true")
        if args.inset:
            from tools.pico import inset_probe
            reference = work / "reference"
            reference.mkdir()
            shutil.copy2(args.baseline_dll or release / DLL, reference / DLL)
            shutil.copy2(work / "probe.exe", reference / "probe.exe")
            if args.bench_frames:
                return inset_probe.benchmark(args, work, probe_env, run)
            return inset_probe.run_probe(args, work, probe_env, run, a)
        if args.large:
            return large_probe(args, work, probe_env, run, a, large_cases(), "large")
        if args.high_rate:
            return large_probe(args, work, probe_env, run, a, high_rate_cases(), "high-rate")
        make_chart(work / "chart.y4m")
        for mode in ("off", "on"):
            if mode == "on":
                probe_env["P4PW_SYNTH_ROI"] = "1"
            run([work/"probe.exe", "chart.y4m", mode+".wave", CAP, "1"], cwd=work)
            data = (work/(mode+".wave")).read_bytes()
            if not (52 <= len(data) <= 44+CAP and data[:8] == b"PYROWAVE"
                    and struct.unpack_from("<I",data,40)[0] == len(data)-44):
                raise ValueError("invalid size from real encoder")
        run([sys.executable, Path(__file__).resolve(), "--score-worker", work], cwd=work)
        probe_env.update(P4PW_SYNTH_PROBE_DIR=str(work))
        run([Path(env["CARGO_HOME"])/"bin/cargo.exe", "test", "--locked", "--offline", "-p", "alvr_client_core",
             "--lib", "real_gpu_bitstream_replay", "--", "--nocapture"], cwd=a)


if __name__ == "__main__":
    main()
