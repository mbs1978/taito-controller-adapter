"""Unit tests for the per-platform package builder."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import tarfile
import tempfile
import unittest
import zipfile


PROJECT_ROOT = Path(__file__).resolve().parent.parent
BUILD_SCRIPT = PROJECT_ROOT / "scripts" / "build_packages.py"


def _load_builder():
    spec = importlib.util.spec_from_file_location("build_packages", BUILD_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    import sys
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class PackagingTests(unittest.TestCase):
    def test_build_all_platforms_produces_valid_archives_and_checksums(self) -> None:
        builder = _load_builder()
        version = builder.read_project_version(PROJECT_ROOT)
        self.assertTrue(version)

        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir)
            archives, checksum_file = builder.build_all(PROJECT_ROOT, out_dir)
            self.assertEqual(len(archives), 5)
            self.assertTrue(checksum_file.is_file())

            by_name = {p.name: p for p in archives}
            expected = {
                f"taito-controller-adapter-{version}-macos.tar.gz": (
                    "tar",
                    True,
                    [
                        "INSTALL.md",
                        "Start Taito Controller Adapter.command",
                        "scripts/tailscale-serve.sh",
                    ],
                    ["Start Taito Controller Adapter.command", "scripts/tailscale-serve.sh"],
                ),
                f"taito-controller-adapter-{version}-windows.zip": (
                    "zip",
                    True,
                    [
                        "INSTALL.md",
                        "scripts/Start-Taito-Controller-Adapter.bat",
                        "scripts/install-windows.ps1",
                    ],
                    [],
                ),
                f"taito-controller-adapter-{version}-linux.tar.gz": (
                    "tar",
                    True,
                    [
                        "INSTALL.md",
                        "udev/99-taito-shinkansen.rules",
                        "scripts/install-linux.sh",
                        "scripts/run-linux.sh",
                        "scripts/tailscale-serve.sh",
                    ],
                    ["scripts/install-linux.sh", "scripts/run-linux.sh", "scripts/tailscale-serve.sh"],
                ),
                f"taito-controller-adapter-{version}-android-termux.tar.gz": (
                    "tar",
                    True,
                    ["INSTALL.md", "scripts/termux-shinkansen.sh"],
                    ["scripts/termux-shinkansen.sh"],
                ),
                f"taito-controller-adapter-{version}-ios-ipados-pwa.zip": (
                    "zip",
                    False,
                    ["INSTALL.md", "README.md", "LICENSE"],
                    [],
                ),
            }
            self.assertEqual(set(by_name.keys()), set(expected.keys()))

            for archive_name, (fmt, has_src, req_paths, exec_paths) in expected.items():
                path = by_name[archive_name]
                root = archive_name.removesuffix(".tar.gz").removesuffix(".zip")
                if fmt == "tar":
                    with tarfile.open(path, "r:gz") as tf:
                        members = {m.name: m for m in tf.getmembers()}
                        for rel in req_paths:
                            self.assertIn(f"{root}/{rel}", members)
                        for rel in exec_paths:
                            self.assertEqual(members[f"{root}/{rel}"].mode & 0o777, 0o755)
                        self.assertFalse(any("__pycache__" in name for name in members))
                        if has_src:
                            self.assertIn(f"{root}/src/densha_shinkansen/gui_server.py", members)
                        else:
                            self.assertFalse(any(name.startswith(f"{root}/src/") for name in members))
                else:
                    with zipfile.ZipFile(path, "r") as zf:
                        names = set(zf.namelist())
                        for rel in req_paths:
                            self.assertIn(f"{root}/{rel}", names)
                        self.assertFalse(any("__pycache__" in name for name in names))
                        if has_src:
                            self.assertIn(f"{root}/src/densha_shinkansen/gui_server.py", names)
                        else:
                            self.assertFalse(any(name.startswith(f"{root}/src/") for name in names))

            # Verify SHA256SUMS.txt matches every generated archive
            checksum_lines = [
                line.strip().split("  ")
                for line in checksum_file.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            self.assertEqual(len(checksum_lines), 5)
            for digest, filename in checksum_lines:
                actual = hashlib.sha256(by_name[filename].read_bytes()).hexdigest()
                self.assertEqual(digest, actual)


if __name__ == "__main__":
    unittest.main()
