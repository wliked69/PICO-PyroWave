"""Compile the production PICO fence policy with a fake clock/device; no GPU or SteamVR."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest


REPO = Path(__file__).resolve().parents[1]
SERVER = Path("alvr/server_openvr/cpp/platform/win32")
SOURCE = Path(__file__).with_name("pico_fence_wait_test.cpp").resolve()


def compile_command(include, binary, source=SOURCE):
    if os.name == "nt":
        flags = ["cl.exe", "/nologo", "/std:c++17", "/EHsc", "/W4", "/WX",
                 f"/I{include}", str(source), f"/Fe:{binary}"]
        if shutil.which("cl.exe") and os.getenv("VCToolsInstallDir"):
            return flags
        vs = Path(os.getenv("P4PW_VS") or REPO.parent / "tools/VS2022BuildTools")
        vcvars = vs / "VC/Auxiliary/Build/vcvars64.bat"
        if vcvars.is_file():
            return f'cmd.exe /d /s /c "call "{vcvars}" >nul && {subprocess.list2cmdline(flags)}"'
    cxx = shutil.which("c++") or shutil.which("clang++")
    if not cxx:
        pytest.skip("C++17 compiler not available (on Windows, use an MSVC developer prompt)")
    return [cxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", include, source, "-o", binary]


def test_pico_fence_wait_policy(tmp_path):
    binary = tmp_path / ("pico_fence_wait_test.exe" if os.name == "nt" else "pico_fence_wait_test")
    command = compile_command(tmp_path / SERVER, binary)
    # This header is a new file in the tail: materialize only that hunk, with no upstream checkout.
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    header = SERVER / "PyroWaveFenceWait.h"
    subprocess.run(["git", "apply", f"--include={header.as_posix()}", "--whitespace=error",
                    REPO / "patches/pico-space-pro-alvr.patch"], cwd=tmp_path, check=True)
    subprocess.run(command, cwd=tmp_path, check=True, timeout=120)
    subprocess.run([binary], cwd=tmp_path, check=True, timeout=10)
