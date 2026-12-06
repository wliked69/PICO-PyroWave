import math
import struct
import pytest
from tools.pico.b0 import (
    MAX_FRAME, MAX_PENDING_BYTES, PROTECTION,
    checked_data_shard, crc32c, codec_block, example_codec, pws2_budget, vectors,
)
from tools.quest3.block_occupancy import band_layout

CAPS = [100, 500, 650, 800, 1000, 1500, 2000, 4000]

def test_golden_headers_from_independent_struct_layout():
    v=vectors()
    f=struct.pack("<4sBBHIIQQ4hII",b"PDF1",1,1,48,7,4,0x0102030405060708,99,-2,3,7,-5,16,8)
    assert f.hex()==v["pdf1"] and len(f)==48
    data=f+bytes.fromhex(v["sequence"])
    h=struct.pack("<4sBBHIQIIHHIIHH",b"PWS2",1,0,48,7,0x0102030405060708,56,crc32c(data),1424,56,0,0,0,0)
    assert (h+struct.pack("<I",crc32c(h+data))).hex()==v["pws2"]
    assert crc32c(b"123456789")==0xe3069283
    assert crc32c(data)!=crc32c(data[:-1]+bytes([255]))


def test_ll4_is_three_ranges_not_a_prefix_and_can_cross_shards():
    v=vectors()
    bands=band_layout(3840,1920,True)
    critical={0};offset=56;crossed=False
    for index in v["block_order"]:
        end=offset+len(codec_block(index))
        if any(level==4 and band==0 and first<=index<first+count
               for _,level,band,_,_,first,count,_ in bands):
            critical.update(range(offset//1424,(end-1)//1424+1))
            crossed |= offset//1424 != (end-1)//1424
        offset=end
    assert crossed and sorted(critical)==v["critical"]
    assert len(critical)<math.ceil(offset/1424)


def recover(shards,parity,original_lengths):
    missing=[i for i,v in enumerate(shards) if v is None]
    if len(missing)!=1:
        return None
    value=bytearray(parity)
    for s in shards:
        if s is not None:
            for j,b in enumerate(s): value[j]^=b
    return bytes(value[:original_lengths[missing[0]]])


@pytest.mark.parametrize("k",[4,8])
def test_xor_erasure_and_tail(k):
    f=bytes(48)+example_codec((3840,1920),vectors()["block_order"])
    d=[f[i:i+1424] for i in range(0,len(f),1424)]
    for base in range(0,len(d),k):
        group=d[base:base+k];lengths=list(map(len,group));parity=bytearray(1424)
        for sd in group:
            for i,b in enumerate(sd):parity[i]^=b
        for i,v in enumerate(group):
            partial=group[:];partial[i]=None
            assert recover(partial,parity,lengths)==v
            if len(group)>1:
                partial[(i+1)%len(group)]=None
                assert recover(partial,parity,lengths) is None


@pytest.mark.parametrize("cap", CAPS)
@pytest.mark.parametrize("ipv6", [False, True])
def test_wire_not_codec_budget_and_pending_memory(cap, ipv6):
    for mtu in (1280, 1281, 1499, 1500):
        for mode, (pct, k) in PROTECTION.items():
            b = pws2_budget(cap, ipv6, mtu, mode)
            assert 56 <= b.frame_bytes <= MAX_FRAME and b.codec_bytes % 4 == 0
            n = math.ceil(b.frame_bytes / b.stride)
            actual = b.frame_bytes + n * b.overhead
            assert actual <= b.wire_bytes and actual * 720 + 20 * 10**6 <= cap * 10**6
            # Pin the original formula including odd-MTU alignment.
            if cap in (500, 650, 800):
                slots = b.wire_bytes * 100 // (100 + pct) // mtu
                assert b.codec_bytes == (slots * (mtu - b.overhead) - 48) & ~3
            # The strict bound includes all parity, not just what the sender expects.
            parity = math.ceil(n / k) * (b.stride + 64) if k else 0
            assert 3 * (b.frame_bytes + n + parity) <= b.pending_bytes <= MAX_PENDING_BYTES
            if cap <= 800:
                assert b.pending_bytes == 4 << 20
            if cap >= 1500:
                assert b.pending_bytes > 4 << 20


@pytest.mark.parametrize("cap,off,duplicate,xor4", [
    (500, 632_208, 559_584, 505_472),
    (650, 830_144, 734_736, 663_536),
    (800, 1_028_080, 909_888, 821_600),
    (1000, 1_291_520, 1_143_424, 1_032_352),
    (4000, 5_247_392, 4_643_616, 4_197_904),
])
def test_ipv4_mtu1500_codec_ceiling_goldens(cap, off, duplicate, xor4):
    assert tuple(pws2_budget(cap, mode=mode).codec_bytes for mode in PROTECTION) == (
        off, duplicate, xor4, duplicate,
    )


@pytest.mark.parametrize("cap", [0, 99, 4001, 2**32, 1000.5])
def test_wire_budget_rejects_out_of_range_and_non_integer_caps(cap):
    with pytest.raises(ValueError, match="100–4000"):
        pws2_budget(cap)


@pytest.mark.parametrize("mtu", [1279, 1501])
def test_wire_budget_rejects_out_of_range_mtus(mtu):
    with pytest.raises(ValueError, match="MTU"):
        pws2_budget(1000, mtu=mtu)


@pytest.mark.parametrize("cap", [100, 1000, 1500, 2000, 4000])
def test_data_shard_tail_is_bounded_by_exact_negotiated_cap(cap):
    b = pws2_budget(cap, ipv6=True, mtu=1291)
    last = (b.frame_bytes - 1) // b.stride
    tail = bytes(b.frame_bytes - last * b.stride)
    def wire(total, index, payload):
        h = struct.pack("<4sBBHIQIIHHIIHH", b"PWS2", 1, 0, 48, 7, 9,
                        total, 0, b.stride, len(payload), index, 0, 0, 0)
        return h + struct.pack("<I", crc32c(h + payload)) + payload
    assert checked_data_shard(wire(b.frame_bytes, last, tail), 7, {}, budget=b)
    with pytest.raises(ValueError, match="invalid shard"):
        total = b.frame_bytes + 4
        index = (total - 1) // b.stride
        checked_data_shard(wire(total, index, bytes(total - index * b.stride)), 7, {}, budget=b)


@pytest.mark.parametrize("cap", [100, 1000, 1500, 2000, 4000])
@pytest.mark.parametrize("mode", ["XorK4", "XorK8"])
def test_xor_recovers_last_shard_at_the_new_frame_caps(cap, mode):
    b = pws2_budget(cap, ipv6=True, mtu=1499, mode=mode)
    n = math.ceil(b.frame_bytes / b.stride)
    first = (n - 1) // b.xor_group * b.xor_group
    lengths = [min(b.stride, b.frame_bytes - i * b.stride) for i in range(first, n)]
    shards = [bytes([(i + first) % 253 + 1]) * length for i, length in enumerate(lengths)]
    parity = bytearray(b.stride)
    for shard in shards:
        for j, byte in enumerate(shard):
            parity[j] ^= byte
    assert recover(shards[:-1] + [None], parity, lengths) == shards[-1]
    if len(shards) >= 2:
        assert recover(shards[:-2] + [None, None], parity, lengths) is None

def test_crc_epoch_idempotence_and_valid_crc_conflict():
    v = vectors()
    original = bytes.fromhex(v["pws2"] + v["pdf1"] + v["sequence"])
    seen = {}
    assert checked_data_shard(original, 7, seen)
    assert not checked_data_shard(original, 7, seen)
    with pytest.raises(ValueError, match="invalid shard"):
        checked_data_shard(original, 8, seen)
    changed = bytearray(original)
    changed[-1] ^= 1
    with pytest.raises(ValueError, match="invalid shard"):
        checked_data_shard(changed, 7, seen)
    struct.pack_into("<I", changed, 44, crc32c(changed[:44] + changed[48:]))
    with pytest.raises(ValueError, match="conflict"):
        checked_data_shard(changed, 7, seen)
    assert not checked_data_shard(original, 7, seen)


def test_production_encoder_cdf53_444_subset():
    # Actual packet bodies from the offscreen 4:4:4 chart, not generated by b0.
    d = bytes.fromhex(vectors()["gpu_cdf53_444_packet_subset"])
    a, b = struct.unpack_from("<II", d)
    assert (a & 0x3fff, (a >> 14) & 0x3fff) == (3839, 1919)
    assert b & 0xffffff == 4 and (b >> 24) & 7 == 5
    at, ids = 8, []
    while at < len(d):
        first, second = struct.unpack_from("<II", d, at)
        size = ((first >> 16) & 4095) * 4
        assert 8 < size <= len(d)-at
        at += size
        ids.append(second >> 8)
    assert len(ids) == 4 and ids[0] >= 96
    assert [i // 32 for i in ids[1:]] == [0, 1, 2]
    assert all(i % 32 < 8 for i in ids[1:])
