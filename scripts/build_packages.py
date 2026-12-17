#!/usr/bin/env python3
"""Build self-contained per-platform release packages for Taito Controller Adapter."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
from pathlib import Path
import tarfile
import tomllib
import zipfile


EXEC_MODE = 0o755
FILE_MODE = 0o644
DEFAULT_MTIME = 1735689600  # 2025-01-01T00:00:00Z for reproducible archives


@dataclass(frozen=True)
class FileMapping:
    """Single source-to-archive file mapping with POSIX permission mode."""

    src: str
    dst: str
    mode: int = FILE_MODE


@dataclass(frozen=True)
class PlatformSpec:
    """Declarative specification for one platform distribution bundle."""

    name: str
    archive_format: str  # "tar.gz" or "zip"
    include_src: bool
    files: tuple[FileMapping, ...]


PLATFORM_SPECS: dict[str, PlatformSpec] = {
    "macos": PlatformSpec(
        name="macos",
        archive_format="tar.gz",
        include_src=True,
        files=(
            FileMapping("docs/INSTALL-macOS.md", "INSTALL.md"),
            FileMapping("README.md", "README.md"),
            FileMapping("LICENSE", "LICENSE"),
            FileMapping("pyproject.toml", "pyproject.toml"),
            FileMapping(
                "Start Taito Controller Adapter.command",
                "Start Taito Controller Adapter.command",
                EXEC_MODE,
            ),
            FileMapping("scripts/generate_app_icon.py", "scripts/generate_app_icon.py", EXEC_MODE),
            FileMapping("scripts/TaitoCabMenu.swift", "scripts/TaitoCabMenu.swift"),
            FileMapping("scripts/install-macos-app.sh", "scripts/install-macos-app.sh", EXEC_MODE),
            FileMapping("scripts/tailscale-serve.sh", "scripts/tailscale-serve.sh", EXEC_MODE),
        ),
    ),
    "windows": PlatformSpec(
        name="windows",
        archive_format="zip",
        include_src=True,
        files=(
            FileMapping("docs/INSTALL-Windows.md", "INSTALL.md"),
            FileMapping("README.md", "README.md"),
            FileMapping("LICENSE", "LICENSE"),
            FileMapping("pyproject.toml", "pyproject.toml"),
            FileMapping(
                "scripts/Start-Taito-Controller-Adapter.bat",
                "scripts/Start-Taito-Controller-Adapter.bat",
            ),
            FileMapping("scripts/generate_app_icon.py", "scripts/generate_app_icon.py"),
            FileMapping("scripts/Taito-Cab-Studio-Tray.ps1", "scripts/Taito-Cab-Studio-Tray.ps1"),
            FileMapping("scripts/install-windows.ps1", "scripts/install-windows.ps1"),
        ),
    ),
    "linux": PlatformSpec(
        name="linux",
        archive_format="tar.gz",
        include_src=True,
        files=(
            FileMapping("docs/INSTALL-Linux.md", "INSTALL.md"),
            FileMapping("README.md", "README.md"),
            FileMapping("LICENSE", "LICENSE"),
            FileMapping("pyproject.toml", "pyproject.toml"),
            FileMapping("udev/99-taito-shinkansen.rules", "udev/99-taito-shinkansen.rules"),
            FileMapping("scripts/generate_app_icon.py", "scripts/generate_app_icon.py", EXEC_MODE),
            FileMapping("scripts/taito-cab-tray.py", "scripts/taito-cab-tray.py", EXEC_MODE),
            FileMapping("scripts/install-linux.sh", "scripts/install-linux.sh", EXEC_MODE),
            FileMapping("scripts/run-linux.sh", "scripts/run-linux.sh", EXEC_MODE),
            FileMapping("scripts/tailscale-serve.sh", "scripts/tailscale-serve.sh", EXEC_MODE),
        ),
    ),
    "android-termux": PlatformSpec(
        name="android-termux",
        archive_format="tar.gz",
        include_src=True,
        files=(
            FileMapping("docs/INSTALL-Android.md", "INSTALL.md"),
            FileMapping("README.md", "README.md"),
            FileMapping("LICENSE", "LICENSE"),
            FileMapping("pyproject.toml", "pyproject.toml"),
            FileMapping("scripts/termux-shinkansen.sh", "scripts/termux-shinkansen.sh", EXEC_MODE),
        ),
    ),
    "ios-ipados-pwa": PlatformSpec(
        name="ios-ipados-pwa",
        archive_format="zip",
        include_src=False,
        files=(
            FileMapping("docs/INSTALL-iOS-iPadOS.md", "INSTALL.md"),
            FileMapping("README.md", "README.md"),
            FileMapping("LICENSE", "LICENSE"),
        ),
    ),
}


def read_project_version(project_root: Path) -> str:
    """Read package version from pyproject.toml."""
    data = tomllib.loads((project_root / "pyproject.toml").read_text(encoding="utf-8"))
    version = str((data.get("project") or {}).get("version") or "").strip()
    if not version:
        raise ValueError("Missing [project].version in pyproject.toml")
    return version


def _collect_entries(project_root: Path, spec: PlatformSpec) -> list[tuple[Path, str, int]]:
    """Collect sorted (source_path, archive_relative_path, mode) entries for a spec."""
    entries: dict[str, tuple[Path, int]] = {}
    for mapping in spec.files:
        src_path = project_root / mapping.src
        if not src_path.is_file():
            raise FileNotFoundError(f"Missing required package asset: {src_path}")
        entries[mapping.dst] = (src_path, mapping.mode)

    if spec.include_src:
        pkg_root = project_root / "src" / "densha_shinkansen"
        if not pkg_root.is_dir():
            raise FileNotFoundError(f"Missing Python package directory: {pkg_root}")
        for path in sorted(pkg_root.rglob("*")):
            if not path.is_file():
                continue
            if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo", ".dll"}:
                continue
            if path.name == ".DS_Store":
                continue
            rel_dst = path.relative_to(project_root).as_posix()
            entries[rel_dst] = (path, FILE_MODE)

    return [(src_path, dst, mode) for dst, (src_path, mode) in sorted(entries.items())]


def _write_tar_gz(
    archive_path: Path,
    root_folder: str,
    entries: list[tuple[Path, str, int]],
) -> None:
    """Create a deterministic .tar.gz archive preserving POSIX permissions."""
    with tarfile.open(archive_path, "w:gz") as tf:
        for src_path, rel_dst, mode in entries:
            arcname = f"{root_folder}/{rel_dst}"
            info = tf.gettarinfo(str(src_path), arcname=arcname)
            info.mode = mode
            info.uid = 0
            info.gid = 0
            info.uname = "root"
            info.gname = "root"
            info.mtime = DEFAULT_MTIME
            with src_path.open("rb") as fh:
                tf.addfile(info, fh)


def _write_zip(
    archive_path: Path,
    root_folder: str,
    entries: list[tuple[Path, str, int]],
) -> None:
    """Create a deterministic .zip archive with Unix mode bits in external_attr."""
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for src_path, rel_dst, mode in entries:
            info = zipfile.ZipInfo(
                filename=f"{root_folder}/{rel_dst}",
                date_time=(2025, 1, 1, 0, 0, 0),
            )
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3  # Unix permissions preserved when unzipped on POSIX
            info.external_attr = (0o100000 | mode) << 16
            zf.writestr(info, src_path.read_bytes())


def build_platform_package(
    project_root: Path,
    output_dir: Path,
    spec: PlatformSpec,
    version: str,
) -> Path:
    """Build one platform archive and return its path."""
    root_folder = f"taito-controller-adapter-{version}-{spec.name}"
    entries = _collect_entries(project_root, spec)
    output_dir.mkdir(parents=True, exist_ok=True)
    archive_path = output_dir / f"{root_folder}.{spec.archive_format}"
    if spec.archive_format == "tar.gz":
        _write_tar_gz(archive_path, root_folder, entries)
    elif spec.archive_format == "zip":
        _write_zip(archive_path, root_folder, entries)
    else:
        raise ValueError(f"Unsupported archive format: {spec.archive_format}")
    return archive_path


def write_checksums(output_dir: Path, archive_paths: list[Path]) -> Path:
    """Write SHA256SUMS.txt for all generated archives."""
    lines: list[str] = []
    for path in sorted(archive_paths, key=lambda p: p.name):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.name}")
    checksum_file = output_dir / "SHA256SUMS.txt"
    checksum_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return checksum_file


def build_all(
    project_root: Path,
    output_dir: Path,
    platforms: list[str] | None = None,
) -> tuple[list[Path], Path]:
    """Build requested (or all) platform packages and SHA256SUMS.txt."""
    version = read_project_version(project_root)
    selected = platforms or list(PLATFORM_SPECS.keys())
    archives: list[Path] = []
    for name in selected:
        if name not in PLATFORM_SPECS:
            raise KeyError(f"Unknown platform '{name}'. Choices: {', '.join(PLATFORM_SPECS)}")
        archives.append(build_platform_package(project_root, output_dir, PLATFORM_SPECS[name], version))
    checksums = write_checksums(output_dir, archives)
    return archives, checksums


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build per-platform release archives for Taito Controller Adapter.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "dist",
        help="Directory to write generated archives (default: ./dist)",
    )
    parser.add_argument(
        "--platforms",
        nargs="+",
        choices=list(PLATFORM_SPECS.keys()),
        help="Specific platform bundles to build (default: all)",
    )
    args = parser.parse_args(argv)
    project_root = Path(__file__).resolve().parent.parent
    archives, checksums = build_all(project_root, args.output_dir, args.platforms)
    for archive in archives:
        size_kb = archive.stat().st_size / 1024
        print(f"Built {archive} ({size_kb:.1f} KiB)")
    print(f"Checksums: {checksums}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
