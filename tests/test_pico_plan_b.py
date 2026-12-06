"""Compile the production PICO DFE grid and decoder selection without a device."""

import os
from pathlib import Path
import subprocess

from test_pico_fence_wait import REPO, SERVER, compile_command


def test_pico_dfe_grid_and_decoder_packed_policy(tmp_path):
    binary = tmp_path / ("pico_plan_b_test.exe" if os.name == "nt" else "pico_plan_b_test")
    header = SERVER / "PicoDfeGrid.h"
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "apply", f"--include={header.as_posix()}", "--whitespace=error",
                    REPO / "patches/pico-space-pro-alvr.patch"], cwd=tmp_path, check=True)
    source = Path(__file__).with_name("pico_plan_b_test.cpp").resolve()
    subprocess.run(compile_command(tmp_path / SERVER, binary, source), cwd=tmp_path, check=True, timeout=120)
    subprocess.run([binary], cwd=tmp_path, check=True, timeout=10)
