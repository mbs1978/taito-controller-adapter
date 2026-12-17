"""Application lifecycle, app-mode window launcher, tray/LaunchAgent helpers, and GitHub self-updater."""

from __future__ import annotations

from importlib import metadata
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib
import urllib.error
import urllib.request
import webbrowser
import zipfile

APP_NAME = "Taito Cab Studio"
APP_SLUG = "taito-controller-adapter"
APP_BUNDLE_ID = "com.taito.controlleradapter"
GITHUB_REPO = "mbs1978/taito-controller-adapter"
GITHUB_RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
FALLBACK_VERSION = "0.2.0"


def detect_repo_root(start: Path | None = None) -> Path | None:
    """Locate source checkout root containing pyproject.toml and src/densha_shinkansen."""
    anchor = (start or Path(__file__).resolve()).resolve()
    for parent in (anchor, *anchor.parents):
        if (parent / "pyproject.toml").is_file() and (parent / "src" / "densha_shinkansen").is_dir():
            return parent
    return None


def get_app_version() -> str:
    """Return current installed version from pyproject.toml or package metadata."""
    root = detect_repo_root()
    if root is not None:
        try:
            data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
            ver = str((data.get("project") or {}).get("version") or "").strip()
            if ver:
                return ver
        except (OSError, ValueError):
            pass
    try:
        return metadata.version(APP_SLUG)
    except metadata.PackageNotFoundError:
        return FALLBACK_VERSION


def parse_version(raw: str) -> tuple[int, ...]:
    """Parse version/tag string like 'v0.2.1' into comparable integer tuple."""
    nums = [int(part) for part in re.findall(r"\d+", str(raw or ""))]
    return tuple(nums) if nums else (0,)


def default_log_dir() -> Path:
    """Return standard per-OS log directory for background/applet runs."""
    sys_name = platform.system()
    if sys_name == "Darwin":
        return Path.home() / "Library" / "Logs" / "TaitoControllerAdapter"
    if sys_name == "Windows":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "TaitoControllerAdapter" / "Logs"
    return Path.home() / ".local" / "state" / "taito-controller-adapter"


def default_log_path() -> Path:
    """Return full path to the applet log file."""
    return default_log_dir() / "studio.log"


def find_chromium_app_browser() -> list[str] | None:
    """Find a Chromium/Chrome/Edge binary supporting --app=URL frameless windows."""
    sys_name = platform.system()
    if sys_name == "Darwin":
        candidates = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Vivaldi.app/Contents/MacOS/Vivaldi",
        ]
        for exe in candidates:
            if Path(exe).is_file():
                return [exe]
        return None
    if sys_name == "Windows":
        prog_files = [
            os.environ.get("PROGRAMFILES", r"C:\Program Files"),
            os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        rel_bins = [
            r"Microsoft\Edge\Application\msedge.exe",
            r"Google\Chrome\Application\chrome.exe",
            r"BraveSoftware\Brave-Browser\Application\brave.exe",
        ]
        for base in prog_files:
            if not base:
                continue
            for rel in rel_bins:
                p = Path(base) / rel
                if p.is_file():
                    return [str(p)]
        return None
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"):
        found = shutil.which(name)
        if found:
            return [found]
    return None


def open_studio_window(url: str) -> str:
    """Open Taito Cab Studio in a frameless app window when available, else default browser."""
    cmd_base = find_chromium_app_browser()
    if cmd_base:
        try:
            subprocess.Popen(
                [*cmd_base, f"--app={url}"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return "app-window"
        except OSError:
            pass
    webbrowser.open(url)
    return "browser"


def select_platform_asset_suffix(sys_name: str | None = None) -> str:
    """Return expected release asset filename suffix for the current OS."""
    name = sys_name or platform.system()
    if name == "Darwin":
        return "-macos.tar.gz"
    if name == "Windows":
        return "-windows.zip"
    if name == "Linux":
        if os.environ.get("TERMUX_VERSION") or "ANDROID_ROOT" in os.environ:
            return "-android-termux.tar.gz"
        return "-linux.tar.gz"
    return "-macos.tar.gz"


def _fetch_bytes(url: str, *, timeout: float = 10.0) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"{APP_SLUG}/{get_app_version()}",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def check_for_updates(
    *,
    timeout: float = 6.0,
    fetcher=None,
) -> dict[str, object]:
    """Query GitHub Releases for newer Taito Controller Adapter versions."""
    current = get_app_version()
    fetch_fn = fetcher or _fetch_bytes
    try:
        raw = fetch_fn(GITHUB_RELEASES_API, timeout=timeout)
        payload = json.loads(raw.decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return {
            "ok": False,
            "current_version": current,
            "latest_version": current,
            "update_available": False,
            "error": f"Update check failed: {exc}",
        }

    tag = str(payload.get("tag_name") or "").strip()
    latest = tag.lstrip("vV") or current
    suffix = select_platform_asset_suffix()
    assets = payload.get("assets") if isinstance(payload.get("assets"), list) else []
    asset_name = ""
    asset_url = ""
    checksums_url = ""
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        aname = str(asset.get("name") or "")
        aurl = str(asset.get("browser_download_url") or "")
        if aname.endswith(suffix):
            asset_name = aname
            asset_url = aurl
        elif aname == "SHA256SUMS.txt":
            checksums_url = aurl

    update_available = parse_version(latest) > parse_version(current)
    notes = str(payload.get("body") or "").strip()
    return {
        "ok": True,
        "current_version": current,
        "latest_version": latest,
        "tag": tag or f"v{latest}",
        "update_available": update_available,
        "release_url": str(payload.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases"),
        "release_notes": notes[:1200],
        "asset_name": asset_name,
        "asset_url": asset_url,
        "checksums_url": checksums_url,
        "can_self_update": bool(detect_repo_root() and asset_url),
        "error": "",
    }


def _verify_sha256_if_present(archive_bytes: bytes, asset_name: str, checksums_url: str, *, fetch_fn, timeout: float) -> None:
    if not checksums_url or not asset_name:
        return
    raw_sums = fetch_fn(checksums_url, timeout=timeout).decode("utf-8", errors="replace")
    expected = ""
    for line in raw_sums.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == asset_name:
            expected = parts[0].lower()
            break
    if expected:
        actual = hashlib.sha256(archive_bytes).hexdigest().lower()
        if actual != expected:
            raise ValueError(f"Checksum mismatch for {asset_name}: expected {expected}, got {actual}")


def _safe_extract_archive(archive_bytes: bytes, asset_name: str, target_dir: Path) -> list[str]:
    """Safely extract release archive stripping the top folder into target_dir."""
    root_resolved = target_dir.resolve()
    updated_files: list[str] = []

    def _clean_rel(member_name: str) -> Path | None:
        norm = member_name.replace("\\", "/").lstrip("/")
        parts = [p for p in norm.split("/") if p and p != "."]
        if len(parts) <= 1:
            return None
        rel_parts = parts[1:]
        if any(p == ".." for p in rel_parts):
            raise ValueError(f"Unsafe archive path: {member_name}")
        dest = (root_resolved / Path(*rel_parts)).resolve()
        if not str(dest).startswith(str(root_resolved) + os.sep) and dest != root_resolved:
            raise ValueError(f"Archive path escapes destination: {member_name}")
        return dest

    if asset_name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(archive_bytes), "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                dest = _clean_rel(info.filename)
                if dest is None:
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(info.filename))
                if dest.suffix in {".sh", ".command"}:
                    dest.chmod(0o755)
                updated_files.append(str(dest.relative_to(root_resolved)))
    else:
        with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                dest = _clean_rel(member.name)
                if dest is None:
                    continue
                extracted = tf.extractfile(member)
                if extracted is None:
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(extracted.read())
                if member.mode & 0o111 or dest.suffix in {".sh", ".command"}:
                    dest.chmod(0o755)
                updated_files.append(str(dest.relative_to(root_resolved)))
    return updated_files


def install_update_from_release(
    *,
    target_dir: Path | None = None,
    timeout: float = 30.0,
    fetcher=None,
) -> dict[str, object]:
    """Download verified release archive from GitHub and update local app files in-place."""
    fetch_fn = fetcher or _fetch_bytes
    info = check_for_updates(timeout=min(timeout, 10.0), fetcher=fetch_fn)
    if not info.get("ok"):
        return info
    if not info.get("asset_url"):
        return {
            **info,
            "ok": False,
            "error": "No matching platform bundle found in latest GitHub release.",
        }

    dest_dir = target_dir or detect_repo_root()
    if dest_dir is None:
        return {
            **info,
            "ok": False,
            "error": "Self-update only applies when running from an extracted bundle or source directory.",
        }

    asset_name = str(info["asset_name"])
    asset_url = str(info["asset_url"])
    checksums_url = str(info.get("checksums_url") or "")
    try:
        archive_bytes = fetch_fn(asset_url, timeout=timeout)
        _verify_sha256_if_present(archive_bytes, asset_name, checksums_url, fetch_fn=fetch_fn, timeout=timeout)
        updated = _safe_extract_archive(archive_bytes, asset_name, dest_dir)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as exc:
        return {
            **info,
            "ok": False,
            "error": f"Install update failed: {exc}",
        }

    return {
        "ok": True,
        "installed_version": info.get("latest_version"),
        "updated_count": len(updated),
        "target_dir": str(dest_dir),
        "restart_required": True,
        "message": f"Updated {len(updated)} files to v{info.get('latest_version')}. Restarting app...",
    }


def restart_current_process() -> None:
    """Re-exec the current Python process with original arguments after an in-place update."""
    os.execv(sys.executable, [sys.executable, *sys.argv])


def macos_launch_agent_path() -> Path:
    """Return user LaunchAgent plist path for macOS background login auto-start."""
    return Path.home() / "Library" / "LaunchAgents" / f"{APP_BUNDLE_ID}.plist"


def is_launch_agent_enabled() -> bool:
    """Check whether background login LaunchAgent exists on macOS."""
    if platform.system() != "Darwin":
        return False
    return macos_launch_agent_path().is_file()


def set_launch_agent_enabled(
    enabled: bool,
    *,
    project_dir: Path | None = None,
    python_bin: str | None = None,
    gui_port: int = 8765,
) -> dict[str, object]:
    """Install/load or unload/remove the macOS LaunchAgent for headless background operation."""
    if platform.system() != "Darwin":
        return {"ok": False, "enabled": False, "error": "LaunchAgent is macOS-only."}

    plist_path = macos_launch_agent_path()
    uid = os.getuid()
    if not enabled:
        subprocess.run(
            ["launchctl", "bootout", f"gui/{uid}/{APP_BUNDLE_ID}"],
            capture_output=True,
            check=False,
        )
        try:
            plist_path.unlink(missing_ok=True)
        except OSError as exc:
            return {"ok": False, "enabled": plist_path.is_file(), "error": str(exc)}
        return {"ok": True, "enabled": False, "path": str(plist_path)}

    root = project_dir or detect_repo_root()
    if root is None:
        return {"ok": False, "enabled": False, "error": "Could not locate project directory."}

    py = python_bin or sys.executable
    log_path = default_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    plist_path.parent.mkdir(parents=True, exist_ok=True)

    plist_data = {
        "Label": APP_BUNDLE_ID,
        "ProgramArguments": [py, "-m", "densha_shinkansen", "headless", "--gui-port", str(int(gui_port))],
        "WorkingDirectory": str(root),
        "EnvironmentVariables": {
            "PYTHONPATH": str(root / "src"),
            "PYTHONUNBUFFERED": "1",
        },
        "RunAtLoad": True,
        "KeepAlive": False,
        "StandardOutPath": str(log_path),
        "StandardErrorPath": str(log_path),
    }
    plist_path.write_bytes(plistlib.dumps(plist_data))
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{APP_BUNDLE_ID}"], capture_output=True, check=False)
    res = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(plist_path)], capture_output=True, text=True)
    return {
        "ok": True,
        "enabled": True,
        "path": str(plist_path),
        "launchctl_rc": res.returncode,
    }
