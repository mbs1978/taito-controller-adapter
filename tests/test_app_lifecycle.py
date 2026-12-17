from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from densha_shinkansen.app_lifecycle import (
    check_for_updates,
    get_app_version,
    install_update_from_release,
    parse_version,
    select_platform_asset_suffix,
)
from generate_app_icon import encode_png, render_studio_icon_rgba, write_ico


class AppLifecycleTests(unittest.TestCase):
    def test_version_parsing_and_platform_asset_selection(self) -> None:
        self.assertGreater(parse_version("v0.3.0"), parse_version("0.2.0"))
        self.assertEqual(parse_version("v0.2.0"), (0, 2, 0))
        self.assertTrue(get_app_version())
        self.assertEqual(select_platform_asset_suffix("Darwin"), "-macos.tar.gz")
        self.assertEqual(select_platform_asset_suffix("Windows"), "-windows.zip")
        self.assertEqual(select_platform_asset_suffix("Linux"), "-linux.tar.gz")

    def test_check_for_updates_and_verified_tar_gz_self_update(self) -> None:
        # Build synthetic release archive containing an updated pyproject.toml & file
        arc_buf = io.BytesIO()
        with tarfile.open(fileobj=arc_buf, mode="w:gz") as tf:
            for rel, content in (
                ("taito-controller-adapter-9.9.9-macos/pyproject.toml", b'[project]\nversion = "9.9.9"\n'),
                ("taito-controller-adapter-9.9.9-macos/src/densha_shinkansen/__init__.py", b'__version__ = "9.9.9"\n'),
            ):
                ti = tarfile.TarInfo(rel)
                ti.size = len(content)
                tf.addfile(ti, io.BytesIO(content))
        archive_bytes = arc_buf.getvalue()
        digest = hashlib.sha256(archive_bytes).hexdigest()

        asset_name = f"taito-controller-adapter-9.9.9{select_platform_asset_suffix()}"
        sums_bytes = f"{digest}  {asset_name}\n".encode("utf-8")
        rel_json = json.dumps(
            {
                "tag_name": "v9.9.9",
                "html_url": "https://github.com/mbs1978/taito-controller-adapter/releases/tag/v9.9.9",
                "assets": [
                    {"name": asset_name, "browser_download_url": "https://example.invalid/bundle"},
                    {"name": "SHA256SUMS.txt", "browser_download_url": "https://example.invalid/SHA256SUMS.txt"},
                ],
            }
        ).encode("utf-8")

        def fake_fetch(url: str, *, timeout: float = 10.0) -> bytes:
            if url.endswith("/releases/latest"):
                return rel_json
            if url.endswith("/bundle"):
                return archive_bytes
            if url.endswith("/SHA256SUMS.txt"):
                return sums_bytes
            raise ValueError(f"Unexpected URL: {url}")

        info = check_for_updates(fetcher=fake_fetch)
        self.assertTrue(info["ok"])
        self.assertTrue(info["update_available"])
        self.assertEqual(info["latest_version"], "9.9.9")

        with tempfile.TemporaryDirectory() as tmpdir:
            dest = Path(tmpdir)
            res = install_update_from_release(target_dir=dest, fetcher=fake_fetch)
            self.assertTrue(res["ok"])
            self.assertEqual(res["installed_version"], "9.9.9")
            self.assertTrue((dest / "src" / "densha_shinkansen" / "__init__.py").is_file())
            self.assertIn("9.9.9", (dest / "pyproject.toml").read_text(encoding="utf-8"))

            # Tampered checksum must fail cleanly
            bad_sums = ("0" * 64 + f"  {asset_name}\n").encode("utf-8")
            res_bad = install_update_from_release(
                target_dir=dest,
                fetcher=lambda url, *, timeout=10.0: bad_sums if url.endswith("SHA256SUMS.txt") else fake_fetch(url, timeout=timeout),
            )
            self.assertFalse(res_bad["ok"])
            self.assertIn("Checksum mismatch", str(res_bad["error"]))

    def test_icon_generator_produces_valid_png_and_ico(self) -> None:
        png64 = encode_png(64, render_studio_icon_rgba(64))
        self.assertTrue(png64.startswith(b"\x89PNG\r\n\x1a\n"))
        with tempfile.TemporaryDirectory() as tmpdir:
            ico_path = Path(tmpdir) / "studio.ico"
            write_ico(ico_path, png64)
            ico_bytes = ico_path.read_bytes()
            self.assertGreater(len(ico_bytes), len(png64))
            self.assertEqual(ico_bytes[:4], b"\x00\x00\x01\x00")


if __name__ == "__main__":
    unittest.main()
