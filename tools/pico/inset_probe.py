"""Offscreen PDF2/RX acceptance. Run via roi_probe.py --inset."""
import json
from pathlib import Path
from statistics import median
import time

from tools.pico.b0 import pws2_budget

INSET, BG, GUARD = 2304, 1536, 320
ATLAS = (2 * INSET + GUARD, INSET + GUARD + BG)
PACKED = (3 * ATLAS[0] // 2, ATLAS[1] // 2)
TILES = (
    (0, 0, INSET, INSET), (INSET + GUARD, 0, INSET, INSET),
    (0, INSET + GUARD, BG, BG), (BG + GUARD, INSET + GUARD, BG, BG),
)


def cases():
    rows = []
    for name, eye, mode, keep in [
        ("inset-5120-off", [5120, 5120], "Off", None),
        ("inset-5600-xork4", [5600, 5176], "XorK4", None),
        ("guard-a", [5120, 5120], "Off", -1),
        ("guard-keep-li", [5120, 5120], "Off", 0),
        ("guard-keep-ri", [5120, 5120], "Off", 1),
        ("guard-keep-lb", [5120, 5120], "Off", 2),
        ("guard-keep-rb", [5120, 5120], "Off", 3),
    ]:
        w, h = eye
        rows.append(dict(name=name, size=list(ATLAS), expanded=eye, protection=mode, cap_mbps=900,
                         cap_bytes=pws2_budget(900, mode=mode).codec_bytes,
                         crops=[[77, 123], [w-INSET, h-INSET-19]], keep_tile=keep))
    return rows


def header():
    return f"YUV4MPEG2 W{ATLAS[0]} H{ATLAS[1]} F90:1 Ip A1:1 C444 XCOLORRANGE=FULL".encode()


def make_guard_chart(path, keep, frames):
    # Change *all* neighbouring tiles with saturated unrelated chroma. Large flat
    # fields make the fixed-cap test sensitive to spatial contamination, not an
    # arbitrary change in the frame-wide RDO budget.
    w, h = ATLAS
    seeds = ((97, 221, 43), (192, 42, 216), (62, 171, 68), (155, 80, 211))
    planes = []
    for plane in range(3):
        rows = [bytearray(w) for _ in range(h)]
        for i, (x, y, tw, th) in enumerate(TILES):
            c = seeds[i][plane]
            if keep >= 0 and i != keep:
                c = 255 - c
            solid = bytes([c]) * tw
            alt = bytes([c + (9 if c < 230 else -9)]) * tw
            for dy in range(th):
                rows[y+dy][x:x+tw] = solid if (dy // 384) % 2 == 0 else alt
        planes.append(b"".join(rows))
    with path.open("wb") as out:
        out.write(header() + b"\n")
        for _ in range(frames):
            out.write(b"FRAME\n")
            out.writelines(planes)


def linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055)**2.4


def srgb(c):
    return 12.92 * c if c <= 0.0031308 else 1.055 * c**(1/2.4) - 0.055


def rgb(x, y, eye):
    f = ((x // 13 + y // 7) & 1) * 54
    b = ((x // 137 + y // 211) & 1) * 42
    return ((44 + f + b + 56 * (eye == 0)) / 255,
            (30 + f + ((x // 63 + y // 97) & 1) * 68) / 255,
            (68 + f + ((x // 89 + y // 29) & 1) * 51 + eye * 48) / 255)


MATRIX = ((.2126, .7152, .0722), (-.114123, -.3839162, .4980392), (.4980392, -.4523718, -.0456674))


def convert(color):
    return [sum(a*b for a,b in zip(color, row)) + (128/255 if i else 0)
            for i, row in enumerate(MATRIX)]


def box_weights(dst, src_size):
    lo, hi = dst * src_size, (dst + 1) * src_size
    return [(i, (min(hi, (i+1)*BG) - max(lo, i*BG)) / src_size)
            for i in range(lo // BG, (hi + BG - 1) // BG)]


def expected_pixel(case, i, dx, dy):
    eye = i % 2
    if i < 2:
        ox, oy = case["crops"][eye]
        def tap(x, y):
            return convert(rgb(ox + max(0, min(INSET-1,x)), oy + max(0, min(INSET-1,y)), eye))
        sample = tap(dx, dy)
        sample[0] += .09 * (4*sample[0] - sum(tap(dx+a, dy+b)[0]
                     for a,b in ((1,0),(-1,0),(0,1),(0,-1))))
    else:
        w, h = case["expanded"]
        box = [0., 0., 0.]
        for x, wx in box_weights(dx, w):
            for y, wy in box_weights(dy, h):
                for c, value in enumerate(rgb(x,y,eye)):
                    box[c] += wx * wy * linear(value)
        sample = convert(tuple(srgb(c) for c in box))
    return [round(255 * max(0, min(1, c))) for c in sample]


def source_planes(path):
    with path.open("rb") as f:
        if f.readline().rstrip() != header() or f.readline() != b"FRAME\n":
            raise ValueError("unexpected atlas chart header")
        n = ATLAS[0] * ATLAS[1] * 3
        data = f.read(n)
        if len(data) != n:
            raise ValueError("incomplete source atlas")
        return data


def verify_source(source, case):
    w, h = ATLAS
    if len(source) != 3*w*h:
        raise ValueError("incorrect source atlas length")
    zero_row = bytes(w)
    for c in range(3):
        for y in range(h):
            valid = [(x, x+tw) for x, ty, tw, th in TILES if ty <= y < ty+th]
            start = 0
            at = (c*h+y)*w
            for lo, hi in valid + [(w,w)]:
                if source[at+start:at+lo] != zero_row[:lo-start]:
                    raise ValueError("codec input gutter is not zero")
                start = hi
    worst = 0
    if case["keep_tile"] is None:
        for i, (x, y, tw, th) in enumerate(TILES):
            for dx in [0, 1, 13, 131, tw//2, tw-2, tw-1]:
                for dy in [0, 1, 7, 39, th//2, th-2, th-1]:
                    target = expected_pixel(case, i, dx, dy)
                    samples = [source[(c*h+y+dy)*w+x+dx] for c in range(3)]
                    worst = max(worst, *(abs(a-b) for a,b in zip(target,samples)))
        if worst > 2:
            raise ValueError(f"production Atlas HLSL crop/color/box/sharpen oracle disagrees: {worst} codes")
    return worst


def boundary_quality(source, decoded):
    w, h = ATLAS
    if len(decoded) != len(source):
        raise ValueError("wrong packed readback size")
    report = []
    for x, y, tw, th in TILES:
        mae, edge_mae = [], []
        for c in range(3):
            pos = c*w*h
            e, ne, interior, ni = 0, 0, 0, 0
            for dy in range(0, th, 7):
                for dx in range(0, tw, 7):
                    at = pos + (y+dy)*w + x+dx
                    delta = abs(source[at] - decoded[at])
                    if min(dx,dy,tw-1-dx,th-1-dy) < 64:
                        e += delta
                        ne += 1
                    else:
                        interior += delta
                        ni += 1
            mae.append(round(interior/ni, 4))
            edge_mae.append(round(e/ne, 4))
        if max(mae+edge_mae) > 40:
            raise ValueError(f"bad decoded atlas tile: {mae}, edge {edge_mae}")
        report.append(dict(interior_mae=mae, edge64_mae=edge_mae))
    return report


def isolation(base, changed, tile):
    w, h = ATLAS
    x, y, tw, th = TILES[tile]
    different, max_delta = 0, 0
    for plane in range(3):
        for dy in range(th):
            at = (plane*h + y+dy)*w + x
            a, b = base[at:at+tw], changed[at:at+tw]
            if a != b:
                different += sum(u != v for u,v in zip(a,b))
                max_delta = max(max_delta, max(abs(u-v) for u,v in zip(a,b)))
    return dict(tile=tile, compared=3*tw*th, changed=different, max_delta=max_delta)


def run_probe(args, work, env, run, alvr):
    from tools.pico.roi_probe import frames_from_wave, largest_block

    rows = cases()
    (work / "cases.json").write_text(json.dumps(rows), encoding="utf-8")
    for case in rows:
        name, cap = case["name"], case["cap_bytes"]
        wave, chart = work / (name + ".wave"), work / (name + ".y4m")
        local = dict(env)
        if case["keep_tile"] is None:
            chart.write_bytes(header() + b"\n") # actual R8 oracle comes from D3D readback
            local["P4PW_SYNTH_INSET_EYE"] = "x".join(map(str,case["expanded"]))
        else:
            make_guard_chart(chart, case["keep_tile"], args.frames)
        output = run([work/"probe.exe", chart, wave, cap, args.frames], env=local, cwd=work)
        if not any(line.startswith("P4PW_GPU_ADAPTER ") for line in output):
            raise ValueError("did not confirm RX/Vulkan adapter match")
        samples = [json.loads(line.split(" ",1)[1]) for line in output if line.startswith("P4PW_GPU_ENCODE ")]
        prefix, frames = frames_from_wave(wave, ATLAS, cap)
        if len(frames) != args.frames or len(samples) != args.frames:
            raise ValueError("incomplete GPU encode samples")
        case.update(codec_min=min(len(f)-4 for f in frames), codec_max=max(len(f)-4 for f in frames),
                    max_block_index=max(largest_block(f[4:], ATLAS) for f in frames),
                    encode_gpu_ms_p50=median(s["gpu_ms"] for s in samples[1:]),
                    encode_wall_ms_p50=median(s["wall_ms"] for s in samples[1:]))
        if case["keep_tile"] is None:
            samples = [json.loads(line.split(" ",1)[1]) for line in output if line.startswith("P4PW_GPU_ATLAS ")]
            if len(samples) != args.frames:
                raise ValueError("incomplete D3D11 atlas samples")
            Path(str(wave)+".y4m").replace(chart)
            case.update(atlas_gpu_ms_p50=median(s["gpu_ms"] for s in samples[1:]),
                        atlas_fence_ms_p50=median(s["fence_ms"] for s in samples[1:]))
        case["source_oracle_max_delta"] = verify_source(source_planes(chart), case)
        wave.write_bytes(prefix + frames[-1])

    rust_env = dict(env, P4PW_LARGE_PROBE_DIR=str(work))
    rust = run([Path(env["CARGO_HOME"])/"bin/cargo.exe", "test", "--locked", "--offline", "-p",
                "alvr_client_core", "--lib", "real_gpu_large_", "--", "--nocapture"], cwd=alvr, env=rust_env)
    base = None
    for case in rows:
        name = case["name"]
        chart = work / (name + ".y4m")
        recovered = work / (name + ".recovered.wave")
        case["pws2"] = next(s for s in rust if f"case={name} " in s)
        output = run([work/"probe.exe", chart, recovered, "--decode-inset"], cwd=work)
        case["decode"] = json.loads(next(s.split(" ",1)[1] for s in output if s.startswith("P4PW_GPU_DECODE ")))
        case["decode_stage_stats"] = [s.split(" ",1)[1] for s in output if s.startswith("P4PW_GPU_DECODE_STAGE ")]
        decoded = Path(str(recovered)+".yuv").read_bytes()
        case["tiles"] = boundary_quality(source_planes(chart), decoded)
        if name == "guard-a":
            base = decoded
        elif case["keep_tile"] is not None:
            case["isolation"] = isolation(base, decoded, case["keep_tile"])
        print("P4PW_GPU_INSET", json.dumps(case), flush=True)

    log = args.root / "logs" / time.strftime("pico-inset-probe-%Y%m%dT%H%M%S.json")
    log.parent.mkdir(exist_ok=True)
    log.write_text(json.dumps(dict(adapter="AMD Radeon RX 9070 XT", atlas=ATLAS, packed=PACKED,
                                   frames_per_case=args.frames, cases=rows), indent=2) + "\n", encoding="utf-8")
    for case in rows:
        if case.get("isolation", {}).get("changed", 0):
            raise SystemExit(f"Guard differential was not identical; see {log}")
    print(f"PDF2 D3D11/Vulkan encode, PWS2 replay, layout 7 decode and guard: {len(rows)}/{len(rows)}. Report: {log}")
