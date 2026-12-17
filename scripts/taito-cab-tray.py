#!/usr/bin/env python3
"""Cross-desktop Linux tray/background companion for Taito Cab Studio (no terminal window)."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR / "src"))

from densha_shinkansen.app_lifecycle import default_log_path, open_studio_window  # noqa: E402


def _http_json(url: str, body: dict | None = None, timeout: float = 2.0) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _server_alive(base_url: str) -> bool:
    try:
        _http_json(f"{base_url}/api/app/info", timeout=0.8)
        return True
    except (urllib.error.URLError, OSError, ValueError):
        return False


def _ensure_backend(port: int) -> subprocess.Popen[bytes] | None:
    base_url = f"http://127.0.0.1:{port}"
    if _server_alive(base_url):
        return None
    log_path = default_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["PYTHONPATH"] = f"{PROJECT_DIR / 'src'}:{env.get('PYTHONPATH', '')}".rstrip(":")
    env["PYTHONUNBUFFERED"] = "1"
    log_f = log_path.open("ab")
    proc = subprocess.Popen(
        [sys.executable, "-m", "densha_shinkansen", "headless", "--gui-port", str(port)],
        cwd=str(PROJECT_DIR),
        env=env,
        stdout=log_f,
        stderr=log_f,
        start_new_session=True,
    )
    for _ in range(25):
        if _server_alive(base_url):
            break
        time.sleep(0.2)
    return proc


def main() -> int:
    ap = argparse.ArgumentParser(description="Taito Cab Studio Linux launcher/tray")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    base_url = f"http://127.0.0.1:{args.port}"
    already_up = _server_alive(base_url)
    proc = _ensure_backend(args.port)
    open_studio_window(f"{base_url}/")
    if already_up:
        return 0

    # Optional GTK / AyatanaAppIndicator3 tray icon if installed on this desktop
    try:
        import gi  # type: ignore[import-not-found]

        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk  # type: ignore[import-not-found]

        indicator_cls = None
        for mod_name in ("AyatanaAppIndicator3", "AppIndicator3"):
            try:
                gi.require_version(mod_name, "0.1")
                mod = __import__(f"gi.repository.{mod_name}", fromlist=[mod_name])
                indicator_cls = getattr(mod, "Indicator", None)
                if indicator_cls is not None:
                    break
            except (ValueError, ImportError):
                continue

        if indicator_cls is not None:
            ind = indicator_cls.new("taito-cab-studio", "input-gaming", 2)
            ind.set_status(1)
            menu = Gtk.Menu()

            it_open = Gtk.MenuItem(label="Open Taito Cab Studio Window")
            it_open.connect("activate", lambda *_: open_studio_window(f"{base_url}/"))
            menu.append(it_open)

            it_quit = Gtk.MenuItem(label="Quit Taito Cab Studio")

            def _on_quit(*_: object) -> None:
                try:
                    _http_json(f"{base_url}/api/app/shutdown", body={}, timeout=1.5)
                except (urllib.error.URLError, OSError, ValueError):
                    if proc and proc.poll() is None:
                        proc.terminate()
                Gtk.main_quit()

            it_quit.connect("activate", _on_quit)
            menu.append(it_quit)
            menu.show_all()
            ind.set_menu(menu)
            GLib.timeout_add_seconds(
                3,
                lambda: True if _server_alive(base_url) else (Gtk.main_quit() or False),
            )
            Gtk.main()
            return 0
    except Exception:
        pass

    # Fallback: background daemon stays running silently until closed via GUI "Quit App"
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
