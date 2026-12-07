"""PICO release-input and final-APK gates. All checks run on the host; no adb."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

REPO = Path(__file__).resolve().parents[2]
LOCK = json.loads((REPO / "sources.lock.json").read_text(encoding="utf-8"))["pico_openxr_loader"]
PACKAGE = "io.github.jms1717.p4pw"
LOADER = "libopenxr_loader.so"
BROKERS = "org.khronos.openxr.runtime_broker;org.khronos.openxr.system_runtime_broker"
SERVICES = {"org.khronos.openxr.OpenXRRuntimeService", "org.khronos.openxr.OpenXRApiLayerService"}
META = {"pvr.app.type": "vr", "pvr.sdk.version": "OpenXR", "picovr.software.eye_tracking": "1"}
# ActivityInfo.CONFIG_* bits as emitted in the binary NativeActivity manifest.
ACTIVITY_CONFIG = {
    "mcc": 0x0001, "mnc": 0x0002, "locale": 0x0004, "touchscreen": 0x0008,
    "keyboard": 0x0010, "keyboardHidden": 0x0020, "navigation": 0x0040,
    "orientation": 0x0080, "screenLayout": 0x0100, "uiMode": 0x0200,
    "screenSize": 0x0400, "smallestScreenSize": 0x0800, "density": 0x1000,
    "layoutDirection": 0x2000, "colorMode": 0x4000, "fontScale": 0x40000000,
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load_alignments(data):
    """Read every ELF64 little-endian program header, not readelf's section alignment."""
    require(len(data) >= 64 and data[:6] == b"\x7fELF\x02\x01", "not ELF64 little endian")
    kind, machine = struct.unpack_from("<HH", data, 16)
    require((kind, machine) == (3, 183), "not an AArch64 shared object")
    offset, = struct.unpack_from("<Q", data, 32)
    stride, count = struct.unpack_from("<HH", data, 54)
    require(stride >= 56 and offset + stride * count <= len(data), "invalid program headers")
    loads = []
    for i in range(count):
        typ, _, off, va, _, size, mem, align = struct.unpack_from("<II6Q", data, offset + i * stride)
        if typ == 1:
            require(align >= 0x4000 and not align & (align - 1) and (va - off) % align == 0,
                    f"PT_LOAD[{i}] offset/address/alignment invalid (p_align={align:#x})")
            require(size <= mem and off + size <= len(data), "invalid PT_LOAD size")
            loads.append(align)
    require(loads, "ELF has no PT_LOAD")
    return loads


def stage_loader(cache, dest, offline=False):
    cache, dest = Path(cache), Path(dest)
    cache.mkdir(parents=True, exist_ok=True)
    aar = cache / LOCK["url"].rsplit("/", 1)[1]
    if not aar.is_file():
        require(not offline, f"pinned AAR absent from offline cache: {aar}")
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            download = Path(tmp) / "loader.aar"
            urllib.request.urlretrieve(LOCK["url"], download)
            require(digest(download.read_bytes()) == LOCK["sha256"], "downloaded AAR SHA-256 mismatch")
            os.replace(download, aar)
    require(digest(aar.read_bytes()) == LOCK["sha256"], "cached AAR SHA-256 mismatch")
    with zipfile.ZipFile(aar) as z:
        data = z.read(LOCK["member"])
    require(digest(data) == LOCK["elf_sha256"], "loader ELF SHA-256 mismatch")
    loads = load_alignments(data)
    dest.mkdir(parents=True, exist_ok=True)
    require(not any(p.name != LOADER for p in dest.glob("libopenxr_loader*.so")),
            "vendor/old loader in staging directory; use an isolated PICO root")
    output = dest / LOADER
    if not output.is_file() or output.read_bytes() != data:
        with tempfile.NamedTemporaryFile(dir=dest, delete=False) as f:
            f.write(data)
        os.replace(f.name, output)
    return loads


def check_apk_libs(apk):
    with zipfile.ZipFile(apk) as z:
        names = [n for n in z.namelist() if n.startswith("lib/") and n.endswith(".so")]
        require(len(set(names)) == len(names), "duplicate APK library entries")
        prefix = "lib/arm64-v8a/"
        require(all(n.startswith(prefix) and "/" not in n[len(prefix):] for n in names), "unexpected APK ABI")
        required = {prefix + n for n in (LOADER, "libalvr_client_openxr.so", "libpyroclient.so", "libpyrowave-shared.so")}
        require(required <= set(names), f"missing APK libraries: {required - set(names)}")
        require([n for n in names if "openxr_loader" in n] == [prefix + LOADER], "extra OpenXR loader")
        require(digest(z.read(prefix + LOADER)) == LOCK["elf_sha256"], "APK loader SHA-256 mismatch")
        return {n: load_alignments(z.read(n)) for n in names}


def manifest_tree(dump):
    """Decode the SDK's aapt dump xmltree output, retaining element nesting and typed integers."""
    roots, stack = [], []
    for line in dump.splitlines():
        m = re.match(r"^(\s*)E: (\S+)", line)
        if m:
            indent, elem = len(m[1]), ET.Element(m[2])
            while stack and stack[-1][0] >= indent:
                stack.pop()
            (stack[-1][1] if stack else roots).append(elem)
            stack.append((indent, elem))
        m = re.match(r'\s*A: (?:android:)?([\w.]+)(?:\([^)]*\))?=(.*)', line)
        if m and stack:
            value = re.match(r'"([^"]*)"', m[2])
            typed = re.fullmatch(r'\(type 0x[0-9a-fA-F]+\)(0x[0-9a-fA-F]+)', m[2])
            stack[-1][1].set(m[1], value[1] if value else str(int(typed[1], 16)) if typed else m[2])
    require(len(roots) == 1 and roots[0].tag == "manifest", "unreadable binary manifest")
    return roots[0]


def check_manifest(m):
    require(m.get("package") == PACKAGE, "wrong application ID")
    app = m.find("application")
    require(app is not None and app.get("label") == "PICO PyroWave", "wrong application label")
    require(app.get("hasCode") in ("true", "4294967295", "1"), "permission bridge code disabled")
    require({e.get("name"): e.get("value") for e in app.findall("meta-data")}.items() >= META.items(),
            "missing application-level PICO metadata")
    require(all(not any(v.lower().startswith(("com.oculus.", "oculus.", "com.yvr.")) for v in e.attrib.values())
                for e in m.iter()), "Quest/YVR declaration in PICO APK")
    perms = {p.get("name") for p in m.findall("uses-permission")}
    require({"com.picovr.permission.EYE_TRACKING", "org.khronos.openxr.permission.OPENXR",
             "org.khronos.openxr.permission.OPENXR_SYSTEM", "android.permission.INTERNET"} <= perms, "missing permissions")
    require("android.permission.QUERY_ALL_PACKAGES" not in perms, "unrestricted package visibility")
    require(any(p.get("authorities") == BROKERS for p in m.findall("queries/provider")), "missing broker provider")
    require(SERVICES <= {p.get("name") for p in m.findall("queries/intent/action")}, "missing broker intent")
    act = app.find("activity[@name='android.app.NativeActivity']")
    require(act is not None and act.get("exported") in ("true", "4294967295", "1"), "no exported NativeActivity")
    require(act.get("launchMode") in ("singleTask", "2"), "NativeActivity must be singleTask")
    flags = act.get("configChanges", "")
    if flags.isdecimal():
        included = {name for name, mask in ACTIVITY_CONFIG.items() if int(flags) & mask}
    else:
        included = set(flags.split("|"))
    missing = ACTIVITY_CONFIG.keys() - included
    require(not missing, "NativeActivity missing configChanges: " + ", ".join(sorted(missing)))
    require(act.find("meta-data[@name='android.app.lib_name'][@value='alvr_client_openxr']") is not None,
            "wrong NativeActivity library")
    require(any(f.find("action[@name='android.intent.action.MAIN']") is not None and
                {"android.intent.category.LAUNCHER", "org.khronos.openxr.intent.category.IMMERSIVE_HMD"} <=
                {c.get("name") for c in f.findall("category")} for f in act.findall("intent-filter")),
            "missing immersive launcher")


def verify_server_zip(archive):
    required = {"ALVR Dashboard.exe", "driver.vrdrivermanifest", "bin/win64/driver_alvr_server.dll",
                "bin/win64/libpyrowave-shared-0.dll", "bin/win64/openvr_api.dll", "LICENSES/NOTICE",
                "LICENSES/sources.lock.json"}
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        require(required <= set(names), "incomplete Windows server bundle")
        require(len(names) == len(set(names)), "duplicate server archive entry")
        for n in names:
            p = Path(n)
            require(not p.is_absolute() and ".." not in p.parts, "unsafe server archive path")
            require(p.name.lower() not in {"session.json", "crash_log.txt"} and
                    p.suffix.lower() not in {".keystore", ".jks", ".pfx", ".pem"}, "private file in server bundle")
        require(z.testzip() is None, "server archive CRC mismatch")


def check_stored_lib_offsets(apk):
    """zipalign skips deflated entries. Require actual 16 KiB offsets, not a vacuous pass."""
    offsets = {}
    with Path(apk).open("rb") as f, zipfile.ZipFile(apk) as z:
        for item in z.infolist():
            if item.filename.endswith(".so"):
                require(item.compress_type == zipfile.ZIP_STORED, "compressed native library")
                f.seek(item.header_offset)
                local = f.read(30)
                require(local[:4] == bytes.fromhex("504b0304"), "bad ZIP local header")
                n, extra = struct.unpack_from("<HH", local, 26)
                offset = item.header_offset + 30 + n + extra
                require(offset % 16384 == 0, "unaligned native library in ZIP")
                offsets[item.filename] = offset
    require(len(offsets) == 5, "expected exactly five arm64 libraries")
    return offsets


def verify_apk(apk, build_tools, env=None):
    check_stored_lib_offsets(apk)
    with zipfile.ZipFile(apk) as archive:
        require(archive.namelist().count("classes.dex") == 1, "missing or duplicate classes.dex")
        dex = archive.read("classes.dex")
        require(dex.startswith(b"dex\n") and b"Lio/github/jms1717/p4pw/EyePermissionBridge;" in dex,
                "PICO permission bridge absent from signed APK")
        require(archive.testzip() is None, "APK ZIP CRC mismatch")
    libs = check_apk_libs(apk)
    apk, bt = str(Path(apk).resolve()), Path(build_tools)
    exe = ".exe" if os.name == "nt" else ""
    check_manifest(manifest_tree(subprocess.check_output(
        [bt / ("aapt" + exe), "dump", "xmltree", apk, "AndroidManifest.xml"], encoding="utf-8", env=env)))
    subprocess.run([bt / ("zipalign" + exe), "-c", "-P", "16", "4", apk], env=env, check=True)
    cert = subprocess.check_output([bt / ("apksigner.bat" if exe else "apksigner"), "verify", "--verbose",
                                    "--print-certs", apk], env=env, encoding="utf-8")
    return libs, cert


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--dest", required=True, type=Path)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    print("Verified loader:", [hex(n) for n in stage_loader(args.cache, args.dest, args.offline)])
