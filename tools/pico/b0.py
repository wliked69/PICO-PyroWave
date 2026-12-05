"""Independent double-precision oracle for synthetic stereo/packet replay. Never opens sockets."""
import json
import math
import struct
from pathlib import Path

VECTORS = Path(__file__).with_name("phase_b_vectors.json")


def grid(size, center, edge, p):
    if not (0 < center <= 1 and math.isfinite(edge) and edge >= 1 and size > 0):
        raise ValueError("invalid geometry")
    n = 0 if edge == 1 else math.ceil((size-center*size)/(2*edge))
    if n == 0:
        return 0, 0, 1.
    aligned = 1 - n*2*edge/size
    if aligned <= 0:
        raise ValueError("no aligned protected extent")
    kmax = min(n*9//10, n-1)
    k = math.ceil(n*max(-.9, min(.9, (p-.5)*2/(1-aligned))))
    return max(-kmax, min(kmax, k)), n, aligned


def project(yaw, pitch, tangents, cant, right):
    x, y, z = math.sin(yaw)*math.cos(pitch), math.sin(pitch), -math.cos(yaw)*math.cos(pitch)
    dx, dz = x*math.cos(cant)-z*math.sin(cant), x*math.sin(cant)+z*math.cos(cant)
    l, r, u, d = tangents
    if dz >= -1e-4 or r <= l or u <= d:
        raise ValueError("ray not projectable")
    p = (dx/-dz-l)/(r-l)
    return (1-p if right else p), (u-y/-dz)/(u-d)


def scissors(size, n, k, center, flip):
    lo = (1-center)*.5*(1+(k/n if n else 0))
    hi = lo + center
    if flip:
        lo, hi = 1-hi, 1-lo
    a,b = [max(0,min(size,math.floor(t*size+.5))) for t in (lo,hi)]
    return [(x,y) for x,y in ((0,a),(a,b),(b,size)) if x < y]


def crc32c(data):
    crc = 0xffffffff
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0x82f63b78 if crc & 1 else 0)
    return crc ^ 0xffffffff


def codec_block(index, planes=8):
    """All 16 subblocks contain all 64 nonzero coefficients; sign bits stored after magnitudes."""
    data = bytes(32) + bytes([planes])*16 + b'\xff'*(128*planes) + bytes(128)
    length = (8+len(data))//4
    return struct.pack("<HHI", 65535, length, index<<8)+data


def example_codec(size, order):
    w,h=size
    seq = struct.pack("<II", (1<<31)|((h-1)<<14)|(w-1),len(order)|(1<<24)|(1<<26))
    return seq+b"".join(codec_block(index) for index in order)


def checked_data_shard(datagram, epoch, seen):
    """Offline oracle for golden data/copy identity. No decoder, sockets or retention of live data."""
    if len(datagram) < 48:
        raise ValueError("short shard")
    magic, version, kind, hlen, stream, seq, total, fcrc, stride, size, index, first, count, reserved, scrc = (
        struct.unpack_from("<4sBBHIQIIHHIIHHI", datagram)
    )
    payload = datagram[48:]
    if ((magic, version, hlen, stream) != (b"PWS2", 1, 48, epoch) or kind not in (0, 1)
            or first or count or reserved or not stride or not seq or index * stride >= total
            or size != len(payload) or size != min(stride, total - index * stride)
            or crc32c(datagram[:44] + payload) != scrc):
        raise ValueError("invalid shard")
    key = stream, seq, index
    identity = total, fcrc, stride, payload
    if key in seen and seen[key] != identity:
        raise ValueError("conflict")
    unseen = key not in seen
    seen[key] = identity
    return unseen


def vectors():
    return json.loads(VECTORS.read_text(encoding="utf8"))


def synthetic_trajectory():
    tangents = [[-1.1,.92,1.12,-.94],[-.92,1.1,1.12,-.94]]
    return [[[grid(2048,.8,1.5,p)[0] for p in
              project(yaw,pitch,tangents[e],(-.016,.016)[e],e==1)] for e in (0,1)]
            for yaw,pitch in [(0.,0.),(.025,-.018),(-.61,.31),(.45,-.36),(0.,0.)]]


if __name__ == "__main__":
    cases = synthetic_trajectory()
    print(json.dumps({"synthetic_frames":len(cases),"geometry_matches":cases==vectors()["trajectory"]}))
