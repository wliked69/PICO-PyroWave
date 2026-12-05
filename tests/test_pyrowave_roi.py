"""Independent, conservative level-0 HH mask: protect the full coded footprint, not its centre."""
from pathlib import Path
import pytest
from tools.pico.b0 import grid

ROOT=Path(__file__).resolve().parents[1]


def keep(x0,y0,component,level,band,strength,right=False):
    c=grid(2048,.8,1.5,.5)[2];r=1.5;valid=2048*(c+(1-c)/r);width=1920
    if component==0 or level!=0 or band!=3 or not strength:return 1.
    x,y=x0-4,y0-4;X,Y=x0+20,y0+20
    if right:x,X=2*width-X,2*width-x
    if x<=0 or y<=0 or X>=valid or Y>=valid:return 1.
    c0=(1-c)*.5;c2=(r-1)*c+1
    def expand(p):
        p/=valid;central=p*c2/r+(r-1)*c0/r;lo=c0/c2;hi=1-lo
        if p<lo:return p/lo*central+(1-p/lo)*p*c2
        if p>hi:return (1-p)/(1-hi)*central+(1-(1-p)/(1-hi))*((p-1)*c2+1)
        return central
    t=max(0.,min(1.,max((max(expand(x)-.5,.5-expand(X))-.28)/.12,
                           (max(expand(y)-.5,.5-expand(Y))-.25)/.12)))
    return 1-strength*t*t*(3-2*t)


def test_lossy_only_cbcr_hh0_and_preserves_guard_band():
    for component in (0,1,2):
        for level in range(5):
            for band in range(4):
                value=keep(64,64,component,level,band,.85)
                assert (value<1)==(component!=0 and level==0 and band==3)
                assert keep(940,940,component,level,band,.85)==1
                assert keep(64,64,component,level,band,0)==1


@pytest.mark.parametrize("x",[0,1904,1920])
def test_seam_or_padding_footprints_remain_untouched(x):
    assert keep(x,96,1,0,3,.85,x>=1920)==1


def test_mirror_and_progressive_transition():
    values=[keep(x,952,1,0,3,.85) for x in range(32,960,16)]
    assert all(a<=b for a,b in zip(values,values[1:])) and any(.2<v<.9 for v in values)
    for x in range(32,960,16):
        assert keep(x,952,2,0,3,.85)==pytest.approx(keep(3840-x-16,952,2,0,3,.85,True))
    patch=(ROOT/"patches/pico-space-pro-pyrowave.patch").read_text(encoding="utf8")
    assert "pyrowave_encoder_encode_gpu_roi_v1" in patch and "GIT binary patch" in patch
