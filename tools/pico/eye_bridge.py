"""Add the small UI-thread permission bridge, align and re-sign with the SAME PICO identity."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib
import zipfile


def package(native, output, project, bt, env):
    bt, native = Path(bt), Path(native)
    java = Path(env["JAVA_HOME"]) / "bin"
    sdk = Path(env["ANDROID_HOME"]) / "platforms/android-35/android.jar"
    source = Path(__file__).parent / "java/EyePermissionBridge.java"
    def run(args):
        subprocess.run(list(map(str, args)), env=env, check=True, stdout=subprocess.DEVNULL)
    def signer(apk):
        report = subprocess.check_output([bt/"apksigner.bat", "verify", "--print-certs", apk], env=env, text=True)
        return re.findall(r"certificate SHA-256 digest: ([0-9a-f]+)", report)
    expected = signer(native)
    if len(expected) != 1:
        raise ValueError("expected one original signer")
    android = tomllib.loads((project/"Cargo.toml").read_text(encoding="utf8"))["package"]["metadata"]["android"]
    signing = android["signing"]["release"]
    key = env.get("CARGO_APK_RELEASE_KEYSTORE") or str((project/signing["path"]).resolve())
    env = dict(env, P4PW_BRIDGE_STORE_PASS=env.get("CARGO_APK_RELEASE_KEYSTORE_PASSWORD") or signing["keystore_password"])
    with tempfile.TemporaryDirectory(dir=env["TMP"]) as temp:
        stage = Path(temp)
        run([java/"javac.exe", "--release", "8", "-classpath", sdk, "-d", stage, source])
        run([bt/"d8.bat", "--release", "--min-api", "26", "--lib", sdk, "--output", stage, *stage.rglob("*.class")])
        raw, aligned = stage/"unsigned.apk", stage/"aligned.apk"
        with zipfile.ZipFile(native) as src, zipfile.ZipFile(raw,"w") as dst:
            for item in src.infolist():
                if item.filename.startswith("META-INF/") or item.filename == "classes.dex":
                    continue
                data = src.read(item)
                if item.filename.startswith("lib/") and item.filename.endswith(".so"):
                    item.compress_type = zipfile.ZIP_STORED
                dst.writestr(item, data)
            dst.write(stage/"classes.dex","classes.dex",compress_type=zipfile.ZIP_STORED)
        run([bt/"zipalign.exe","-f","-P","16","4",raw,aligned])
        run([bt/"apksigner.bat","sign","--ks",key,"--ks-pass","env:P4PW_BRIDGE_STORE_PASS",
             "--v4-signing-enabled","false","--out",output,aligned])
    if signer(output) != expected:
        raise ValueError("permission bridge changed APK signer")
