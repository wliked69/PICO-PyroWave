#!/bin/sh
# Builds the OpenXR APK from the reconstructed ALVR 20.13.0 product tree. The clone is an external input and lives beside this repo, not in it --
# see README "Building from source". Pass --print-dir to resolve the clone path
# without building.
set -eu
workspace_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
. "$workspace_dir/tools/lib/xrwired_env.sh"
alvr_dir="$inputs_dir/research/ALVR-20.13.0"

if [ "${1:-}" = "--print-dir" ]; then printf '%s\n' "$alvr_dir"; exit 0; fi

# Identity comes from the applied recipe, not a stale deps directory or the signing environment.
bridge="$workspace_dir/tools/pyroclient/libpyroclient.so"
if grep -q '^package = "io.github.jms1717.p4pw"' "$alvr_dir/alvr/client_openxr/Cargo.toml"; then
    [ "${P4PW_PICO:-0}" = 1 ] || { echo "PICO tree: use tools/pico/build_pico.py" >&2; exit 1; }
    bridge="$inputs_dir/build/pyroclient/libpyroclient.so"
    if [ -n "${P4PW_MSVC_BIN:-}" ]; then
        PATH="$(cygpath -u "$P4PW_MSVC_BIN"):$PATH"; export PATH
    fi
    python3 "$workspace_dir/tools/pico/artifacts.py" --cache "${P4PW_LOADER_CACHE:-$inputs_dir/toolchain/dl}" \
        --dest "$alvr_dir/deps/android_openxr/arm64-v8a"
elif [ "${P4PW_PICO:-0}" = 1 ]; then
    echo "Missing PICO tail patch" >&2; exit 1
fi

# The PyroWave decoder rides into the APK as two prebuilt .so files in cargo-apk's runtime_libs
# dir (which is gitignored in the clone): our libpyroclient.so and PyroWave's own library.
# client_core/build.rs links against the same dir.
"$workspace_dir/tools/pyroclient/build.sh" >/dev/null
cp "$bridge" "$pyrowave_dir/build-android/libpyrowave-shared.so" \
    "$alvr_dir/deps/android_openxr/arm64-v8a/"

cd "$alvr_dir"
env -u ANDROID_SDK_ROOT ANDROID_HOME="$android_sdk" \
    ANDROID_NDK_HOME="$android_ndk" ANDROID_NDK_ROOT="$android_ndk" \
    JAVA_HOME="$java_home" cargo +1.97.1 xtask build-client --release

printf '%s\n' "$alvr_dir/build/alvr_client_android/alvr_client_android.apk"
