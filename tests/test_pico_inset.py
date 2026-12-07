"""Cross-check PDF2 math, the packed shader's tile addressing and the colour contract."""

import itertools
import math
import struct

import pytest

from tools.pico.inset_probe import ATLAS, BG, GUARD, INSET, PACKED, TILES, box_weights, cases, linear, srgb


PDF2 = struct.Struct("<4sBBHIIQQHHHHII")


def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def yaw(ray, angle):
    x, y, z = ray
    c, s = math.cos(angle), math.sin(angle)
    return c*x + s*z, y, -s*x + c*z


def project(tans, ray):
    l, r, u, d = tans
    x, y, z = ray
    return ((x/-z-l)/(r-l), (u-y/-z)/(u-d))


def crop(uv, size):
    return [max(0, min(s-INSET, math.floor(p*s - INSET/2 + .5))) for p, s in zip(uv, size)]


@pytest.mark.parametrize("size", [(5120,5120), (5504,5504), (5600,5176)])
@pytest.mark.parametrize("fov", [
    ((-.81, .81, .77, -.77),) * 2,
    ((-1.08, .77, .91, -.57), (-.73, 1.08, .88, -.68)),
    ((-1.44, .44, 1.08, -1.23), (-.52, 1.29, 1.19, -1.08)),
])
def test_pdf2_canted_crop_maps_to_same_world_ray(size, fov):
    cant = [-.102, .13]
    tangent = [tuple(math.tan(f32(a)) for a in f) for f in fov]
    for i, t in enumerate(tangent):
        sample = lambda x, y: project(t, yaw((x, y, -1), -cant[i]))
        assert sample(-.7, 0)[0] < sample(.7, 0)[0]
        assert sample(0, .7)[1] < sample(0, -.7)[1]
    for reach in [.65, 4.]:
        for x, y in itertools.product([-reach, 0., reach], repeat=2):
            left, right = [crop(project(t, yaw((x,y,-1), -c)), size) for t, c in zip(tangent, cant)]
            wire = PDF2.pack(b"PDF2", 2, 1, 48, 7, 4, 11, 99, *left, *right, 0, 8)
            meta = PDF2.unpack(wire)
            assert meta[:6] == (b"PDF2", 2, 1, 48, 7, 4)
            assert meta[-2:] == (0, 8)
            for i, (cx, cy) in enumerate([meta[8:10], meta[10:12]]):
                lx, rx, uy, dy = tangent[i]
                w, h = size
                # Emulate XrFovf's actual f32 angle storage.
                trx = lambda px: math.tan(f32(math.atan(lx+(rx-lx)*px/w)))
                try_ = lambda py: math.tan(f32(math.atan(uy+(dy-uy)*py/h)))
                l, r, u, d = trx(cx), trx(cx+INSET), try_(cy), try_(cy+INSET)
                for s, t in itertools.product([0., .5/INSET, .5, 1-.5/INSET, 1.], repeat=2):
                    world = yaw((l+(r-l)*s, u+(d-u)*t, -1), cant[i])
                    ux, vy = project(tangent[i], yaw(world, -cant[i]))
                    assert abs(w*ux - (cx+s*INSET)) < .01
                    assert abs(h*vy - (cy+t*INSET)) < .01
                    assert (cy + t*INSET) / h == pytest.approx(vy, abs=.01/h)


def quant_groups(lo, hi, level, phase):
    """Conservative set of 8-coefficient groups whose analysis can see [lo, hi)."""
    stride = 2**level
    radius = 2*(stride-1)
    # High-band centres are displaced by stride/2 relative to low-band centres.
    first = max(0, math.ceil((lo-radius-phase)/stride))
    last = (hi-1+radius-phase)//stride
    return set(range(first//8, last//8+1))


def test_atlas_keeps_wavelets_and_quant_scale_groups_apart():
    w, h = ATLAS
    assert (w, h) == (4928,4160)
    assert PACKED == (7392,2080)
    assert max(*ATLAS, *PACKED) <= 16384 and h <= 8192
    assert all(v % 32 == 0 for tile in TILES for v in tile)
    assert all(v % 32 == 0 for v in ATLAS)
    for i, a in enumerate(TILES):
        for b in TILES[i+1:]:
            axis = 1 if a[1] != b[1] else 0
            assert b[axis] - (a[axis] + a[axis+2]) == GUARD
            for level in range(1, 6):
                for phase in (0, 2**(level-1)):
                    g = quant_groups(a[axis], a[axis]+a[axis+2], level, phase)
                    n = quant_groups(b[axis], b[axis]+b[axis+2], level, phase)
                    assert not (g & n), (a,b,level,phase)
    # Negative control: a 128px gap protects wavelet support but not LL5's quant group.
    assert quant_groups(0, INSET, 5, 0) & quant_groups(INSET+128, 2*INSET+128, 5, 0)


def test_layout7_integer_sample_never_reads_the_next_tile_or_plane():
    for x, y, w, h in TILES:
        for dst, offset, extent in ((w, x, w), (h, y, h), (w*3//4, x, w), (h*3//4, y, h)):
            for p in range(dst):
                local = min(extent-1, int((p+.5)*extent/dst))
                assert offset//2 <= (offset+local)//2 < (offset+extent)//2
        # GLES is bottom-left: bottom output pixel maps to the last D3D row,
        # top pixel maps to row 0. Both X directions stay unchanged.
        for dst_y, local_y in [(0, h-1), (h-1, 0), (h//2, h//2-1)]:
            assert h - 1 - int(dst_y + .5) == local_y
            for lx in (0, 1, w-2, w-1):
                px, py = x+lx, y+local_y
                qx, qy, lane = px//2, py//2, (px&1) + 2*(py&1)
                for c in range(3):
                    packed_x = c*ATLAS[0]//2 + qx
                    assert c*ATLAS[0]//2 <= packed_x < (c+1)*ATLAS[0]//2
                    assert 0 <= qy < PACKED[1]
                    assert (2*(packed_x-c*ATLAS[0]//2)+(lane&1), 2*qy+(lane>>1)) == (px,py)


def test_linear_premultiplication_round_trips_srgb_attachment():
    def compose(fg, bg, a):
        # Render to sRGB8_ALPHA8: RGB is encoded, alpha is stored unchanged in UNORM8.
        attachment = round(255*srgb(linear(fg)*a))/255
        alpha = round(255*a)/255
        return srgb(linear(attachment) + (1-alpha)*linear(bg))

    for edge in range(65):
        t = edge/64
        a = t*t*(3-2*t)
        for fg, bg in [(1., .7), (.3, .3), (.63, .63), (.1, .5), (.04, .04)]:
            out = compose(fg,bg,a)
            assert abs(out - srgb(linear(fg)*a+(1-a)*linear(bg))) < .005
        if edge in (0,64):
            assert a == float(edge == 64)
    wrong = srgb(linear(.63*.5)+.5*linear(.63))
    assert abs(wrong-.63) > .06


def test_background_box_covers_only_own_eye_and_pdf2_budgets():
    for size in [2304,5120,5600,5176,8192]:
        for p in range(BG):
            weights = box_weights(p,size)
            assert all(0 <= i < size and w > 0 for i,w in weights)
            assert sum(v for _,v in weights) == pytest.approx(1.)
    for row in cases():
        assert row["size"] == list(ATLAS)
        assert row["cap_bytes"] == {"Off": 1_159_088, "XorK4": 926_976}[row["protection"]]
        for eye in row["crops"]:
            assert all(v >= 0 and v+INSET<=n for v,n in zip(eye,row["expanded"]))
