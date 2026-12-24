"""Offline guardrails for the localized PICO tail.

The Rust rendering and session tests run with build_pico.py test. To check
two clean P4PW_PICO=0 reconstructions made with Q3PW_BASE_REPOS, run
python tests/test_pico_zh_cn_ui.py BEFORE AFTER.
"""
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "patches/pico-zh-cn-ui-alvr.patch"


def test_zh_cn_is_a_checked_pico_alvr_tail_only():
    recipe = (ROOT / "tools/ci/fetch_sources.sh").read_text(encoding="utf-8")
    pico = recipe.split('if [ "${P4PW_PICO:-0}" = 1 ]; then', 1)[1].split("\nfi", 1)[0]
    assert recipe.count(PATCH.name) == 2
    assert [line.strip() for line in pico.splitlines() if " apply " in line][-2:] == [
        f'git -C "$dest/ALVR-20.13.0" apply {flag}--binary --whitespace=error "$repo/patches/{PATCH.name}"'
        for flag in ("--check ", "")
    ]
    text = PATCH.read_text(encoding="utf-8")
    paths = set(re.findall(r"^\+\+\+ b/(.+)$", text, re.M))
    assert {
        "alvr/dashboard/src/dashboard/zh_cn.rs",
        "alvr/gui_common/src/theme.rs",
        "alvr/graphics/src/fonts.rs",
        "alvr/graphics/src/panel.rs",
        "alvr/graphics/src/lobby.rs",
        "alvr/client_core/src/performance.rs",
        "alvr/client_openxr/src/performance.rs",
    } <= paths
    for path in paths - {"Cargo.lock", "alvr/gui_common/Cargo.toml"}:
        assert re.fullmatch(r"alvr/(dashboard|gui_common|graphics|client_core|client_openxr)/src/.+\.rs", path)
    assert "GIT binary patch" not in text


def test_zh_cn_keeps_machine_tags_and_session_paths():
    text = PATCH.read_text(encoding="utf-8")
    # A moved line is fine. Never translate a wire path or change a log marker.
    for pattern in [r"\[(?:P4PW|Q3PW|ALVR)[A-Z_0-9]*\]", r'"session_settings\.[^"]+"']:
        def values(prefix):
            return sorted(match for line in text.splitlines() if line.startswith(prefix)
                          for match in re.findall(pattern, line))
        assert values("-") == values("+")


def compare_quest_sources(before, after):
    def files(root):
        return {p.relative_to(root): p for p in root.rglob("*")
                if p.is_file() and ".git" not in p.relative_to(root).parts}

    left, right = files(before), files(after)
    assert len(left) == 683, "expected the pinned ALVR and PyroWave trees without submodules"
    assert left.keys() == right.keys(), left.keys() ^ right.keys()
    for path in left:
        assert left[path].read_bytes() == right[path].read_bytes(), path
    print(f"Quest sources identical across {len(left)} files")


if __name__ == "__main__":
    compare_quest_sources(*map(Path, sys.argv[1:]))
