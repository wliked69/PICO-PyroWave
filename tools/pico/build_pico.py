"""Build-only PICO entry point; never install an APK, run adb or start/register a VR driver.

verify  reconstruct the recipe using the local pinned Git objects; no downloads
doctor  inspect the local compiler/SDK/tools (no setup and no device enumeration)
test    rebuild the patch tree and run the native and Rust host suites, offline
build   verify, sync an isolated incremental tree, build and verify the selected products
"""
import argparse
from contextlib import contextmanager
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from tools.local import fast_build as fb
from tools.pico import artifacts

LOCK = json.loads((REPO / "sources.lock.json").read_text(encoding="utf-8"))
DEFAULT_ROOT = REPO.parent / "fast"
LOCAL_ROOT = REPO / "ws" / "pico-fast"
DEFAULT_TOOLS = REPO.parent / "tools"
DEFAULT_SOURCES = REPO.parent / "research"
ALVR = fb.TREES[0]
NDKS = ("28.2.13676358", LOCK["android_ndk"])


def check_metadata(path):
    android = tomllib.loads(path.read_text(encoding="utf-8"))["package"]["metadata"]["android"]
    app, queries = android["application"], android["queries"]
    artifacts.require(android["package"] == artifacts.PACKAGE and app["label"] == "PICO PyroWave", "wrong product")
    artifacts.require(android["build_targets"] == ["aarch64-linux-android"], "wrong target ABI")
    activity = app["activity"]
    artifacts.require(app["has_code"] and activity["exported"] and activity["launch_mode"] == "singleTask",
                      "NativeActivity must be an exported singleTask with Java bridge code")
    missing_configs = artifacts.ACTIVITY_CONFIG.keys() - set(activity["config_changes"].split("|"))
    artifacts.require(not missing_configs, "missing NativeActivity config changes: " + ", ".join(sorted(missing_configs)))
    artifacts.require(not any(x in str(android).lower() for x in ("oculus", "com.yvr", "quest3pyrowave")),
                      "Quest/YVR in PICO metadata")
    meta = {m["name"]: m["value"] for m in app["meta_data"]}
    artifacts.require(meta.items() >= artifacts.META.items(), "missing PICO application metadata")
    artifacts.require({"com.picovr.permission.EYE_TRACKING", "android.permission.INTERNET",
                       "org.khronos.openxr.permission.OPENXR", "org.khronos.openxr.permission.OPENXR_SYSTEM"}
                      <= {p["name"] for p in android["uses_permission"]}, "missing permission")
    artifacts.require(any(p["authorities"] == artifacts.BROKERS for p in queries["provider"]) and
                      artifacts.SERVICES <= {a for i in queries["intent"] for a in i["actions"]}, "broker discovery")
    artifacts.require(any("android.intent.action.MAIN" in i["actions"] and
                          {"android.intent.category.LAUNCHER", "org.khronos.openxr.intent.category.IMMERSIVE_HMD"}
                          <= set(i["categories"]) for i in app["activity"]["intent_filter"]), "launcher category")
    for f in android["uses_feature"]:
        artifacts.require(not f.get("required", True) or f.get("name") == "android.hardware.vr.headtracking"
                          or f.get("opengles_version") == [3, 2], "unsupported required feature")


def rev(path):
    return subprocess.check_output(["git", "-C", path, "rev-parse", "HEAD"], text=True).strip()


def recipe(stage, sources):
    # FETCH_HEAD is the locked object, not the working tree. Local edits cannot leak into a build.
    env = dict(os.environ, P4PW_PICO="1", Q3PW_BASE_REPOS=sources.as_posix(), Q3PW_PYROWAVE_ONLY="0",
               ALVR_BASE=LOCK["alvr"]["commit"], PYROWAVE_BASE=LOCK["pyrowave"]["commit"],
               GRANITE_COMMIT=LOCK["granite"]["commit"])
    subprocess.run([fb.git_shell("sh"), "tools/ci/fetch_sources.sh", stage.as_posix()], cwd=REPO, env=env, check=True)
    check_metadata(stage / ALVR / "alvr/client_openxr/Cargo.toml")


def clone_pinned(src, dest, sha):
    """Populate untouched Git dependencies (including nested Granite deps) from local objects."""
    if (dest / ".git").exists():
        artifacts.require(rev(dest) == sha, f"wrong dependency HEAD: {dest}")
        dirty = subprocess.check_output(["git", "-C", dest, "status", "--porcelain", "--untracked-files=no",
                                         "--ignore-submodules=all"], text=True)
        artifacts.require(not dirty, f"modified pinned dependency: {dest}")
    else:
        subprocess.run(["git", "-c", "core.longpaths=true", "clone", "-q", "--no-local", "--no-checkout",
                        "--config", "core.autocrlf=false", "--config", "core.longpaths=true", src, dest], check=True)
        subprocess.run(["git", "-C", dest, "checkout", "-q", "--detach", sha], check=True)
    entries = subprocess.check_output(["git", "-C", dest, "ls-tree", "-rz", sha]).split(b"\0")
    for entry in entries:
        if entry.startswith(b"160000 "):
            meta, path = entry.decode().split("\t", 1)
            clone_pinned(src / path, dest / path, meta.split()[-1])


def check_build_root(root):
    # Allow exactly one explicitly selected, Git-ignored scratch tree in
    # repo-only workspaces. Never sync over a checkout or a redirected ws/.
    if root == LOCAL_ROOT:
        artifacts.require(root.resolve() == LOCAL_ROOT and
                          subprocess.run(["git", "check-ignore", "-q", "ws/pico-fast/"],
                                         cwd=REPO).returncode == 0,
                          "local build root must be an ignored, non-redirected scratch directory")
    else:
        artifacts.require(not root.resolve().is_relative_to(REPO), "build root must be outside the public repo")


def reconstruct(root, sources, build=False):
    check_build_root(root)
    dest = root / "research"
    artifacts.require(root != sources and not root.is_relative_to(sources) and not dest == sources,
                      "never use the input research tree as build root")
    root.mkdir(parents=True, exist_ok=True)
    marker = root / ".p4pw-build-root"
    if build:
        artifacts.require(not dest.exists() or marker.is_file(), "unowned research tree; choose a dedicated build root")
        marker.touch()
    with tempfile.TemporaryDirectory(prefix="p4pw-stage-", dir=root) as tmp:
        stage = Path(tmp)
        recipe(stage, sources)
        if build:
            dest.mkdir(exist_ok=True)
            report = fb.sync_tree(stage, dest, root / "sync-backups" / time.strftime("%Y%m%dT%H%M%S"))
            print("PICO source sync:", {k: len(v) for k, v in report.items()})
            openvr = subprocess.check_output(["git", "-C", stage / ALVR, "rev-parse", "HEAD:openvr"], text=True).strip()
            clone_pinned(sources / ALVR / "openvr", dest / ALVR / "openvr", openvr)
            clone_pinned(sources / "pyrowave/Granite", dest / "pyrowave/Granite", LOCK["granite"]["commit"])
        else:
            # Offline recipe replay normally omits submodules. Materialize just the two
            # pinned Granite blobs needed to check the build-only native patch.
            for file in ("CMakeLists.txt", "vulkan/command_buffer.cpp"):
                target = stage / "pyrowave/Granite" / file
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(subprocess.check_output(
                    ["git", "-C", sources / "pyrowave/Granite", "show", f"{LOCK['granite']['commit']}:{file}"]))
            with native_build_inputs(stage / "pyrowave", {}):
                pass
    print("PICO patch chain and manifest metadata: OK")


@contextmanager
def native_build_inputs(pw, env):
    """Apply the PICO native fixes only to the build copies. Restore the pinned checkout on exit."""
    probe = pw / "surface_probe.cpp"
    artifacts.require(not probe.exists(), "unexpected file in the PyroWave scratch tree")
    cwd = REPO if pw.is_relative_to(REPO) else pw
    prefix = [f"--directory={pw.relative_to(REPO).as_posix()}"] if cwd == REPO else []
    apply = ["git", "-c", "core.autocrlf=false", "-c", "core.eol=lf", "apply",
             *prefix, "--binary", "--whitespace=error"]
    patch = REPO / "patches/pico-native-build.patch"
    try:
        probe.write_text((REPO / "tools/pyroclient/surface_probe.cpp").read_text(encoding="utf-8"),
                         encoding="utf-8", newline="\n")
        subprocess.run([*apply, "--check", patch], cwd=cwd, check=True)
        subprocess.run([*apply, patch], cwd=cwd, check=True)
        try:
            yield dict(env, P4PW_SURFACE_PROBE=probe.as_posix())
        finally:
            subprocess.run([*apply, "--reverse", patch], cwd=cwd, check=True)
    finally:
        probe.unlink(missing_ok=True)


def build_env(args):
    root, tools = args.root, args.tools
    sdk = Path(os.getenv("XRWIRED_ANDROID_SDK") or os.getenv("ANDROID_HOME") or
               Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk")
    vs = Path(os.getenv("P4PW_VS") or tools / "VS2022BuildTools")
    env = dict(os.environ)
    # Import VS include/lib paths into this child environment only. Never echo its contents.
    vcvars = vs / "VC/Auxiliary/Build/vcvars64.bat"
    artifacts.require(vcvars.exists(), f"missing {vcvars}")
    out = subprocess.check_output(f'cmd.exe /d /s /u /c "call "{vcvars}" >nul && set"', encoding="utf-16-le")
    for line in out.splitlines():
        if "=" in line and not line.startswith("="):
            key, value = line.split("=", 1)
            env[key.upper()] = value
    env = {k.upper(): v for k, v in env.items()}
    ndk = next((sdk / "ndk" / n for n in NDKS if (sdk / "ndk" / n / "source.properties").exists()), None)
    artifacts.require(ndk is not None, f"expected one of NDK {NDKS} under {sdk}")
    cargo, rustup = tools / "cargo", tools / "rustup"
    cmake = sdk / "cmake/3.22.1/bin"
    win_cmake = vs / "Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin/cmake.exe"
    if not args.client:
        artifacts.require(win_cmake.is_file(), f"missing Windows CMake: {win_cmake}")
        version = subprocess.check_output([win_cmake, "--version"], text=True)
        match = re.search(r"cmake version (\d+)\.(\d+)", version)
        artifacts.require(match and tuple(map(int, match.groups())) >= (3, 27), "Windows PyroWave requires CMake >= 3.27")
    clang = Path(env.get("LIBCLANG_PATH", vs / "VC/Tools/Llvm/x64/bin"))
    jdk = Path(fb.find_jdk17())
    bt = sdk / "build-tools/35.0.0"
    for path in (cargo / "bin/cargo.exe", rustup, clang / "libclang.dll", cmake / "cmake.exe",
                 cmake / "ninja.exe", jdk / "bin/keytool.exe", sdk / "platforms/android-35/android.jar",
                 bt / "zipalign.exe", bt / "apksigner.bat"):
        artifacts.require(path.exists(), f"missing dependency: {path}")
    # Keep Cargo, Gradle, JVM tools and temporary build files on the build disk.
    temp = root / "tmp"
    temp.mkdir(parents=True, exist_ok=True)
    shim = root / "shim"
    shim.mkdir(exist_ok=True)
    (shim / "python3").write_text(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n', newline="\n")
    sdk_bin = ndk / "toolchains/llvm/prebuilt/windows-x86_64/bin"
    env.update(P4PW_PICO="1", P4PW_WIN_CMAKE_BIN=str(win_cmake.parent), P4PW_LOADER_CACHE=str(tools / "dl"), XRWIRED_INPUTS=str(root),
               XRWIRED_PYROWAVE=str(root / "research/pyrowave"), XRWIRED_ANDROID_SDK=str(sdk),
               XRWIRED_NDK=str(ndk), ANDROID_HOME=str(sdk), ANDROID_NDK_HOME=str(ndk), JAVA_HOME=str(jdk),
               LIBCLANG_PATH=str(clang), RUSTUP_HOME=str(rustup), CARGO_HOME=str(cargo),
               RUSTUP_TOOLCHAIN=LOCK["rust"], TEMP=str(temp), TMP=str(temp),
               GRADLE_USER_HOME=str(root / "gradle"), Q3PW_CMAKE_GENERATOR="Visual Studio 17 2022",
               PATH=os.pathsep.join(map(str, [shim, cargo / "bin", cmake, jdk / "bin", env["PATH"]])))
    # xtask looks up its own target directory. Do not mix debug/release or target flags with Quest.
    for key in ("CARGO_TARGET_DIR", "CARGO_ENCODED_RUSTFLAGS", "RUSTFLAGS", "ANDROID_SDK_ROOT"):
        env.pop(key, None)
    env["CARGO_TARGET_AARCH64_LINUX_ANDROID_RUSTFLAGS"] = "-C link-arg=-Wl,-z,max-page-size=16384"
    # Git Bash puts its POSIX "link.exe" first. Pin the actual host linker for xtask,
    # proc macros and build scripts as well as the outer Windows Cargo invocation.
    msvc_bin = Path(env["VCTOOLSINSTALLDIR"]) / "bin/Hostx64/x64"
    artifacts.require((msvc_bin / "link.exe").is_file(), "x64 MSVC linker missing")
    env["CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_LINKER"] = str(msvc_bin / "link.exe")
    env["P4PW_MSVC_BIN"] = str(msvc_bin)
    for key, tool in (("CC", "aarch64-linux-android26-clang.cmd"), ("CXX", "aarch64-linux-android26-clang++.cmd"),
                      ("AR", "llvm-ar.exe")):
        env[key + "_aarch64_linux_android"] = str(sdk_bin / tool)
    # Never inherit a Quest release identity. An intentional PICO key is supplied separately.
    for suffix in ("KEYSTORE", "KEYSTORE_PASSWORD"):
        env.pop("CARGO_APK_RELEASE_" + suffix, None)
        if value := os.environ.get("P4PW_" + suffix):
            env["CARGO_APK_RELEASE_" + suffix] = value
    installed = json.loads((cargo / ".crates2.json").read_text(encoding="utf-8"))["installs"]
    for name, prefix in (("cargo-apk", "cargo-apk "), ("cbindgen", "cbindgen 0.29.4 "),
                         ("cargo-ndk", "cargo-ndk 4.1.2 ")):
        artifacts.require((cargo / f"bin/{name}.exe").is_file() and
                          any(k.startswith(prefix) and (name != "cargo-apk" or LOCK["cargo_apk"]["commit"] in k)
                              for k in installed), f"missing or unpinned {name}; see docs/PICO-PHASE-A.md")
    targets = subprocess.check_output([cargo / "bin/rustup.exe", "target", "list", "--installed"], text=True, env=env)
    artifacts.require("aarch64-linux-android" in targets.split(), "missing Android Rust target")
    print(f"toolchain OK: Rust {LOCK['rust']}, NDK {ndk.name}, MSVC x64 + libclang, JDK {jdk.name}")
    return env, bt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["verify", "doctor", "test", "build"], nargs="?", default="build")
    parser.add_argument("--root", type=Path,
                        default=LOCAL_ROOT if os.getenv("P4PW_REPO_BUILD") == "1" else DEFAULT_ROOT)
    parser.add_argument("--sources", type=Path, default=DEFAULT_SOURCES)
    parser.add_argument("--tools", type=Path, default=DEFAULT_TOOLS)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--client", action="store_true")
    group.add_argument("--streamer", action="store_true")
    args = parser.parse_args(argv)
    check_build_root(args.root.absolute())
    args.root, args.sources, args.tools = (p.resolve() for p in (args.root, args.sources, args.tools))
    if args.command == "verify":
        return reconstruct(args.root, args.sources)
    artifacts.require(os.name == "nt", "the paired Windows build requires a Windows host")
    if args.command == "build":
        artifacts.require(not fb.running_vr(), "SteamVR is active; build left untouched")
    env, bt = build_env(args)
    if args.command == "doctor":
        return
    root = args.root
    reconstruct(root, args.sources, build=True)
    timer = fb.Timer()
    alvr = root / "research" / ALVR
    log = root / "logs" / time.strftime("pico-%Y%m%dT%H%M%S.log")
    log.parent.mkdir(exist_ok=True)
    if args.command == "test":
        cpp = alvr / "alvr/server_openvr/cpp"
        with tempfile.TemporaryDirectory(prefix="pico-native-", dir=root) as tmp:
            binary = Path(tmp) / "controller-test.exe"
            fb.run([Path(env["P4PW_MSVC_BIN"]) / "cl.exe", "/nologo", "/std:c++17", "/EHsc", "/WX", f"/I{cpp}",
                    cpp / "alvr_server/Paths.cpp",
                    REPO / "tests/pico_controller_pacing_test.cpp", f"/Fe:{binary}"], env, log, cwd=tmp)
            fb.run([binary], env, log, cwd=tmp)
        print("PICO native controller paths and downsample gate: OK")
        crates = ("adb", "client_core", "client_openxr", "common", "dashboard", "filesystem", "graphics",
                  "packets", "server_core", "server_io", "server_openvr", "session", "system_info", "xtask")
        # Rust tests link rlibs. Don't generate unused MSVC DLL import/export
        # sidecars (localized "Creating library" is a rustc linker warning).
        env["_LINK_"] = (env.get("_LINK_", "") + " /NOIMPLIB /NOEXP").strip()
        env.update(CARGO_NET_OFFLINE="true", CARGO_TARGET_DIR=str(root / "rust-target-phase-b"),
                   PATH=os.pathsep.join([str(alvr / "build/alvr_streamer_windows/bin/win64"),
                                         str(alvr / "openvr/bin/win64"), env["PATH"]]))
        env.setdefault("CARGO_BUILD_JOBS", "4")
        cmd = [Path(env["CARGO_HOME"]) / "bin/cargo.exe", "test", "--locked", "--offline", "--no-fail-fast",
               *(arg for crate in crates for arg in ("-p", "alvr_" + crate))]
        fb.run(cmd, env, log, cwd=alvr)
        results = re.findall(r"test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored",
                             log.read_text(encoding="utf-8", errors="replace"))
        artifacts.require(results, "no Rust test result")
        counts = [sum(int(row[i]) for row in results) for i in range(3)]
        print(f"Rust ({len(crates)} packages): {counts[0]} passed, {counts[1]} failed, {counts[2]} ignored. Log: {log}")
        return
    with native_build_inputs(root / "research/pyrowave", env) as native_env:
        build_products(args, native_env, bt, timer, log)


def build_products(args, env, bt, timer, log):
    root = args.root
    alvr = root / "research" / ALVR
    head = rev(REPO)
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=REPO))
    out = root / "out" / (head[:12] + ("-dirty" if dirty else "")) / time.strftime("PICO-%Y%m%dT%H%M%S")
    out.mkdir(parents=True)
    provenance = dict(commit=head, dirty=dirty, rust=LOCK["rust"], ndk=Path(env["XRWIRED_NDK"]).name)
    if not args.streamer:
        sh = fb.git_shell("sh")
        timer.run("PyroWave Android", lambda: fb.run([sh, "tools/build_pyrowave_android.sh"], env, log))
        timer.run("PICO APK", lambda: fb.run([sh, "tools/build_alvr_2013.sh"], env, log))
        apk = alvr / "build/alvr_client_android/alvr_client_android.apk"
        from tools.pico import eye_bridge
        packaged = out / "PICO-PyroWave.apk"
        eye_bridge.package(apk, packaged, alvr / "alvr/client_openxr", bt, env)
        libs, cert = artifacts.verify_apk(packaged, bt, env)
        provenance.update(loader_sha256=artifacts.LOCK["elf_sha256"], load_alignments=libs,
                          stored_lib_offsets=artifacts.check_stored_lib_offsets(packaged))
        (out / "APK-CERTIFICATE.txt").write_text(cert, encoding="utf-8")
    if not args.client:
        # Android uses SDK CMake/Ninja. The Windows DLL uses DLL_NAME_WITH_SOVERSION (3.27+).
        win_env = dict(env, PATH=env["P4PW_WIN_CMAKE_BIN"] + os.pathsep + env["PATH"],
                       CMAKE_GENERATOR=env["Q3PW_CMAKE_GENERATOR"],
                       CMAKE_GENERATOR_INSTANCE=str(Path(os.getenv("P4PW_VS") or args.tools / "VS2022BuildTools")))
        fb.build_streamer(root, win_env, log, timer)
        server = alvr / "build/alvr_streamer_windows"
        fb.run([sys.executable, "tools/ci/package_licenses.py", root / "research", server / "LICENSES"], env, log)
        archive = shutil.make_archive(str(out / "PICO-PyroWave-Windows"), "zip", server)
        artifacts.verify_server_zip(archive)
    (out / "PROVENANCE.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    fb.write_sums(out)
    print(f"{timer.summary()}\nVerified outputs: {out}")


if __name__ == "__main__":
    main()
