import math
import pytest
from tools.pico.b0 import grid, project, scissors, synthetic_trajectory, vectors


def test_canted_asymmetric_fov_cross_language_trajectory():
    assert synthetic_trajectory() == vectors()["trajectory"]
    left = project(.04, 0, [-1, 1, 1, -1], 0, False)
    right = project(.04, 0, [-1, 1, 1, -1], 0, True)
    assert left[0] > .5 > right[0] and sum((left[0], right[0])) == 1
    assert project(0, 0, [-1, .8, 1, -.9], 0, False) != (.5, .5)


def test_negative_ceil_identity_and_both_saturations():
    assert grid(200, .5, 2, .484) == (-1, 25, .5)
    assert [grid(200, .5, 2, p)[0] for p in (-1, 2)] == [-22, 22]
    assert grid(2048, 1, 1.5, .92) == (0, 0, 1)
    assert grid(2048, .7, 1, .03) == (0, 0, 1)
    with pytest.raises(ValueError):
        grid(2048, float("nan"), 2, .7)
    with pytest.raises(ValueError):
        project(math.pi, 0, [-1, 1, 1, -1], 0, False)


@pytest.mark.parametrize("mirror,flip", [(0,0),(0,1),(1,0),(1,1)])
def test_regions_exactly_tile_and_padding_stays_outside_taps(mirror, flip):
    size = 2048
    for p in [-.1,.413,.5,.54,1.1]:
        k,n,c = grid(size,.8,1.5,p)
        xs = scissors(size,n,k,c,mirror); ys = scissors(size,n,-k,c,flip)
        assert xs[0][0] == ys[0][0] == 0 and xs[-1][1] == ys[-1][1] == size
        for ranges in (xs,ys):
            assert all(a[1] == b[0] for a,b in zip(ranges,ranges[1:]))
        assert len(xs)*len(ys) <= 9
        assert sum((x1-x0)*(y1-y0) for x0,x1 in xs for y0,y1 in ys)==size**2
        valid = math.floor((c+(1-c)/1.5)*size)
        coded = math.ceil(valid/32)*32
        lo,hi = (2*coded-valid,2*coded) if mirror else (0,valid)
        for q in (lo-.01,lo+.5,hi-.5,hi+.01):
            pos = min(hi-.5,max(lo+.5,q))
            a = min(hi-1,max(lo,math.floor(pos-.5)))
            b = min(hi-1,max(lo,math.floor(pos-.5)+1))
            assert lo <= a <= b < hi
            assert a//coded == b//coded == mirror
