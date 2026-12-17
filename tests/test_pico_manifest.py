"""Offline product contract. No external checkout, network, headset or Android SDK required."""
import hashlib
from pathlib import Path
import struct
import tempfile
import tomllib
import unittest
from unittest.mock import patch
import zipfile

from tools.pico import artifacts as art
from tools.pico import build_pico as build


def manifest_postimage():
    # The manifest hunk in the tail patch deliberately retains the entire file as context.
    # Check the real new TOML, not a duplicate manifest stored just for tests.
    name = "alvr/client_openxr/Cargo.toml"
    patch_text = (art.REPO / "patches/pico-space-pro-alvr.patch").read_text(encoding="utf-8")
    body = patch_text.split(f"+++ b/{name}\n", 1)[1].split("\ndiff --git ", 1)[0]
    header, *lines = body.splitlines()
    assert header.startswith("@@ -1,") and " +1," in header
    result = "\n".join(line[1:] for line in lines if not line or line.startswith((" ", "+"))) + "\n"
    # Check each context/added line, including empty context lines suppressed by Git.
    data = result.encode()
    header = f"blob {len(data)}\0".encode()
    expected = patch_text.split(f"diff --git a/{name} b/{name}\nindex ", 1)[1].split("..", 1)[1][:40]
    assert hashlib.sha1(header + data).hexdigest() == expected
    return result


def elf(*alignments):
    data = bytearray(64 + len(alignments) * 56)
    data[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<HH", data, 16, 3, 183)
    struct.pack_into("<Q", data, 32, 64)
    struct.pack_into("<HH", data, 54, 56, len(alignments))
    for i, align in enumerate(alignments):
        struct.pack_into("<II6Q", data, 64 + 56*i, 1, 5, 0, 0, 0, 0, 0, align)
    return bytes(data)


class PicoManifestTests(unittest.TestCase):
    def test_only_the_dedicated_ignored_local_build_root_is_eligible(self):
        for path in (build.REPO, build.REPO / "ws", build.REPO / "ws/edit", build.REPO / "patches"):
            with self.assertRaisesRegex(ValueError, "build root"):
                build.check_build_root(path)
        with patch("subprocess.run") as git:
            git.return_value.returncode = 0
            build.check_build_root(build.LOCAL_ROOT)
            git.return_value.returncode = 1
            with self.assertRaisesRegex(ValueError, "ignored"):
                build.check_build_root(build.LOCAL_ROOT)

    def test_product_metadata_and_permission_boundaries(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "Cargo.toml"
            path.write_text(manifest_postimage(), encoding="utf-8")
            build.check_metadata(path)
            meta = tomllib.loads(path.read_text(encoding="utf-8"))["package"]["metadata"]["android"]
        perms = {p["name"] for p in meta["uses_permission"]}
        self.assertEqual(perms & {"com.picovr.permission.EYE_TRACKING", "com.picovr.permission.FACE_TRACKING",
                                  "android.permission.EYE_TRACKING_FINE", "android.permission.QUERY_ALL_PACKAGES"},
                         {"com.picovr.permission.EYE_TRACKING"})
        self.assertTrue(meta["application"]["activity"]["exported"])
        self.assertEqual(meta["application"]["activity"]["orientation"], "landscape")

    def test_pins(self):
        self.assertEqual(art.LOCK["version"], "1.1.54")
        self.assertTrue(art.LOCK["url"].endswith("release-1.1.54/openxr_loader_for_android-1.1.54.aar"))
        self.assertEqual(art.LOCK["sha256"], "66702fc24475d7a5362688e77444670124c2fa119745d14c2524bcf3eb584834")
        self.assertEqual(art.LOCK["elf_sha256"], "12b10b0d6f3a93c52f9aaf8b0d2452771eeff6e6d0852fe0ecc16412c6b9c311")

    def test_every_load_segment_must_fit_16k(self):
        self.assertEqual(art.load_alignments(elf(0x4000, 0x10000)), [16384, 65536])
        for bad in [elf(), elf(0x4000, 0x1000), elf(0x4100), elf(0x4000)[:-1], b"bad"]:
            with self.assertRaises(ValueError):
                art.load_alignments(bad)

    def test_zip_alignment_checks_stored_data_not_just_the_entry_name(self):
        with tempfile.TemporaryDirectory() as td:
            apk = Path(td) / "test.apk"
            for mode in ("aligned", "compressed", "misaligned"):
                with zipfile.ZipFile(apk, "w") as z:
                    for i in range(5):
                        name = f"lib/arm64-v8a/lib{i}.so"
                        item = zipfile.ZipInfo(name)
                        offset = z.fp.tell() + 30 + len(name)
                        padding = (-offset) % 16384 + (mode == "misaligned")
                        item.extra = struct.pack("<HH", 0xffff, padding - 4) + bytes(padding - 4)
                        item.compress_type = zipfile.ZIP_DEFLATED if mode == "compressed" else zipfile.ZIP_STORED
                        z.writestr(item, elf(0x4000))
                if mode == "aligned":
                    self.assertEqual(list(art.check_stored_lib_offsets(apk).values()),
                                     [16384 * i for i in range(1, 6)])
                else:
                    with self.assertRaises(ValueError):
                        art.check_stored_lib_offsets(apk)

    def test_loader_staging_fails_closed_and_replaces_stale_generic(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            aar = base / "test.aar"
            data = elf(0x4000)
            with zipfile.ZipFile(aar, "w") as z:
                z.writestr(art.LOCK["member"], data)
                z.writestr("jni/x86/libopenxr_loader.so", b"never stage this")
            pins = dict(art.LOCK, url=aar.as_uri(), sha256=art.digest(aar.read_bytes()), elf_sha256=art.digest(data))
            dest = base / "libs"
            dest.mkdir()
            (dest / art.LOADER).write_bytes(b"stale")
            with patch.object(art, "LOCK", pins):
                art.stage_loader(base, dest, offline=True)
                self.assertEqual([p.name for p in dest.iterdir()], [art.LOADER])
                self.assertEqual((dest / art.LOADER).read_bytes(), data)
                with patch.dict(pins, elf_sha256="0" * 64), self.assertRaisesRegex(ValueError, "ELF SHA"):
                    art.stage_loader(base, dest, offline=True)
                with patch.dict(pins, sha256="0" * 64), self.assertRaisesRegex(ValueError, "AAR SHA"):
                    art.stage_loader(base, dest, offline=True)
                (dest / "libopenxr_loader_pico_old.so").touch()
                with self.assertRaisesRegex(ValueError, "old loader"):
                    art.stage_loader(base, dest, offline=True)

    def test_server_bundle_requires_both_interop_dlls_and_excludes_private_state(self):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "streamer.zip"
            with zipfile.ZipFile(bundle, "w") as z:
                for name in ("ALVR Dashboard.exe", "driver.vrdrivermanifest", "bin/win64/openvr_api.dll",
                             "bin/win64/driver_alvr_server.dll", "LICENSES/NOTICE", "LICENSES/sources.lock.json"):
                    z.writestr(name, b"fixture")
            with self.assertRaisesRegex(ValueError, "incomplete"):
                art.verify_server_zip(bundle)
            with zipfile.ZipFile(bundle, "a") as z:
                z.writestr("bin/win64/libpyrowave-shared-0.dll", b"fixture")
            art.verify_server_zip(bundle)
            with zipfile.ZipFile(bundle, "a") as z:
                z.writestr("p4pw/session.json", b"fixture")
            with self.assertRaisesRegex(ValueError, "private"):
                art.verify_server_zip(bundle)

    def test_final_apk_checks_all_libraries_not_just_loader(self):
        with tempfile.TemporaryDirectory() as td:
            apk = Path(td) / "fixture.apk"
            data = elf(0x4000)
            with zipfile.ZipFile(apk, "w") as z:
                for name in (art.LOADER, "libpyroclient.so", "libalvr_client_openxr.so", "libpyrowave-shared.so"):
                    z.writestr("lib/arm64-v8a/" + name, data)
            with patch.dict(art.LOCK, elf_sha256=hashlib.sha256(data).hexdigest()):
                self.assertEqual(len(art.check_apk_libs(apk)), 4)
                with zipfile.ZipFile(apk, "a") as z:
                    z.writestr("lib/arm64-v8a/libc++_shared.so", elf(4096))
                with self.assertRaisesRegex(ValueError, "PT_LOAD"):
                    art.check_apk_libs(apk)


if __name__ == "__main__":
    unittest.main()
