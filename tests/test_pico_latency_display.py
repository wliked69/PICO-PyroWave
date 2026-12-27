"""Verify display-only latency hides OpenXR vsync_queue without altering pose prediction."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCH = (ROOT / "patches/pico-latency-display-alvr.patch").read_text(encoding="utf-8")


def test_latency_display_patch_is_checked_and_pico_only():
    recipe = (ROOT / "tools/ci/fetch_sources.sh").read_text(encoding="utf-8")
    block = recipe.split('if [ "${P4PW_PICO:-0}" = 1 ]; then')[1].split("\nfi", 1)[0]
    name = "pico-latency-display-alvr.patch"
    assert recipe.count(name) == 2
    assert [line.strip() for line in block.splitlines() if name in line] == [
        f'git -C "$dest/ALVR-20.13.0" apply {flag}--binary --whitespace=error "$repo/patches/{name}"'
        for flag in ("--check ", "")
    ]


def test_latency_display_patch_only_touches_ui_not_prediction_or_protocol():
    files = [
        line.split("+++ b/", 1)[1]
        for line in PATCH.splitlines()
        if line.startswith("+++ b/")
    ]
    assert files == [
        "alvr/client_openxr/src/performance.rs",
        "alvr/dashboard/src/dashboard/components/statistics.rs",
    ]
    assert "fn display_latency_ms(s: &PerformanceSnapshot) -> f32" in PATCH
    assert "fn display_total_latency_s(stats: &GraphStatistics) -> f32" in PATCH
    assert "fn overview_latency_ms(" in PATCH
    assert "头显系统（不计入 ALVR）" in PATCH  # removed in '-' hunk
    assert '-                        "头显系统（不计入 ALVR）",' in PATCH
    assert '-                ui("Render / vsync", "合成 / 垂直同步").into(),' in PATCH
    assert '+                ui("Render", "头显合成").into(),' in PATCH
