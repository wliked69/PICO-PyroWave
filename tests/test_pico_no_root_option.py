"""Ensure the PICO Root option and helper stay removed while non-root PWS2/phase optimizations remain."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / "patches"


def test_no_root_option_or_helper_in_patches():
    assert not (PATCHES / "pico-root-low-latency-alvr.patch").exists()
    pool_patch = (PATCHES / "pico-pws2-pool-phase-alvr.patch").read_text(encoding="utf-8")
    for token in (
        "FramePool",
        "packet_plan_fast_off",
        "pdf2_target",
        'pyrowave.remove("pico_root_low_latency")',
    ):
        assert token in pool_patch

    forbidden = (
        "pico_root_boost",
        "pico_root_helper",
        "PicoRootLowLatency",
        "PICO Root 极限低延迟模式",
        "PICO Root Low-Latency Mode",
        "pub pico_root_low_latency",
        "debug.p4pw.root_low_latency",
    )
    for path in sorted(PATCHES.glob("*.patch")):
        text = path.read_text(encoding="utf-8", errors="ignore")
        for token in forbidden:
            assert token not in text, f"{token} unexpectedly found in {path.name}"
