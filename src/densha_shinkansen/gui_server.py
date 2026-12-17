"""Cross-platform Neo-Zen Web/PWA GUI server for Taito Controller Adapter."""

from __future__ import annotations

import argparse
import contextlib
import errno
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import ipaddress
import json
import os
from pathlib import Path
import queue
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser

from .app_lifecycle import (
    check_for_updates,
    default_log_path,
    get_app_version,
    install_update_from_release,
    is_launch_agent_enabled,
    open_studio_window,
    restart_current_process,
    set_launch_agent_enabled,
)
from .emulator_detect import detect_active_emulator_and_game
from .gamepad_backend import detect_default_backend, is_android
from .pine_client import PINE_DEFAULT_SLOT, read_pcsx2_pine_setting, resolve_pine_socket_path
from .profiles import (
    ALL_PROFILES,
    GAME_CATALOG,
    GAME_CATALOG_MAP,
    JET_PROFILES,
    ROUTE_CATALOG,
    TRAIN_PROFILES,
    passenger_occupancy_summary,
    resolve_profile,
    resolve_route_profile,
    routes_for_game,
)
from .retroarch_config import (
    configure_retroarch_ai_service,
    default_retroarch_home,
    generate_retroarch_files,
    inspect_retroarch_setup,
)
from .route_diagrams import get_route_diagram, summarize_map_progress
from .screen_translator import (
    DEFAULT_AI_SERVICE_PORT,
    capture_emulator_window,
    make_ai_service_server,
    process_ai_service_request,
    translate_image_bytes,
)

DEFAULT_GUI_HOST = "0.0.0.0"
DEFAULT_GUI_PORT = 8765


def detect_lan_urls(port: int) -> list[str]:
    """Return local and LAN HTTP URLs usable from desktop, Android, iPadOS, and iOS browsers."""
    urls = [f"http://127.0.0.1:{port}"]
    ips: set[str] = set()
    for target in (("10.255.255.255", 1), ("8.8.8.8", 80)):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(0.15)
            try:
                sock.connect(target)
                ip = sock.getsockname()[0]
                if ip and not ip.startswith("127.") and ip != "0.0.0.0":
                    ips.add(ip)
            finally:
                sock.close()
        except OSError:
            pass
    for ip in sorted(ips):
        urls.append(f"http://{ip}:{port}")
    return urls


def _is_tailscale_ipv4(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip) in ipaddress.ip_network("100.64.0.0/10")
    except ValueError:
        return False


def _find_tailscale_cli() -> str | None:
    found = shutil.which("tailscale")
    if found:
        return found
    for candidate in (
        "/Applications/Tailscale.app/Contents/MacOS/Tailscale",
        r"C:\Program Files\Tailscale\tailscale.exe",
    ):
        if os.path.exists(candidate):
            return candidate
    return None


def detect_tailscale_status(
    port: int,
    *,
    cli_path: str | None = None,
    status_runner=None,
) -> dict[str, object]:
    """Detect local Tailscale IPv4, MagicDNS, and tailnet peers without blocking."""
    ts_ip: str | None = None
    dns_name: str | None = None
    host_name: str | None = None
    backend_state = "NotDetected"
    available = False
    peers: list[dict[str, object]] = []

    bin_path = cli_path or _find_tailscale_cli()
    if bin_path is not None or status_runner is not None:
        available = True
        try:
            if status_runner is not None:
                raw_json = status_runner()
            else:
                proc = subprocess.run(
                    [bin_path, "status", "--json"],  # type: ignore[list-item]
                    capture_output=True,
                    text=True,
                    timeout=0.8,
                    check=False,
                )
                raw_json = proc.stdout if proc.returncode == 0 else ""
            if raw_json:
                data = json.loads(raw_json)
                backend_state = str(data.get("BackendState") or "Unknown")
                self_node = data.get("Self") or {}
                for ip in self_node.get("TailscaleIPs") or []:
                    if isinstance(ip, str) and "." in ip and _is_tailscale_ipv4(ip):
                        ts_ip = ip
                        break
                raw_dns = str(self_node.get("DNSName") or "").strip().rstrip(".")
                if raw_dns:
                    dns_name = raw_dns
                raw_host = str(self_node.get("HostName") or "").strip()
                if raw_host:
                    host_name = raw_host

                peer_map = data.get("Peer") or {}
                if isinstance(peer_map, dict):
                    for node in peer_map.values():
                        if not isinstance(node, dict):
                            continue
                        p_ip = None
                        for ip in node.get("TailscaleIPs") or []:
                            if isinstance(ip, str) and "." in ip and _is_tailscale_ipv4(ip):
                                p_ip = ip
                                break
                        if not p_ip:
                            continue
                        p_dns = str(node.get("DNSName") or "").strip().rstrip(".")
                        p_name = str(node.get("HostName") or "").strip()
                        if not p_name or p_name.lower() == "localhost":
                            p_name = p_dns.split(".", 1)[0] if p_dns else p_ip
                        peers.append(
                            {
                                "name": p_name,
                                "ip": p_ip,
                                "dns_name": p_dns or None,
                                "os": str(node.get("OS") or ""),
                                "online": bool(node.get("Online", False)),
                            }
                        )
                    peers.sort(key=lambda p: (not bool(p["online"]), str(p["name"]).lower()))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass

    if ts_ip is None:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(0.15)
            try:
                sock.connect(("100.100.100.100", 80))
                cand = sock.getsockname()[0]
                if cand and _is_tailscale_ipv4(cand):
                    ts_ip = cand
                    available = True
                    if backend_state == "NotDetected":
                        backend_state = "Running"
            finally:
                sock.close()
        except OSError:
            pass

    running = backend_state == "Running" or ts_ip is not None
    urls: list[str] = []
    if ts_ip:
        urls.append(f"http://{ts_ip}:{port}")
    if dns_name:
        urls.append(f"http://{dns_name}:{port}")
    view_urls = [f"{u}/?view=1" for u in urls]
    return {
        "available": available,
        "running": running,
        "backend_state": backend_state,
        "hostname": host_name,
        "ip": ts_ip,
        "dns_name": dns_name,
        "peers": peers,
        "urls": urls,
        "view_urls": view_urls,
        "https_url": f"https://{dns_name}" if dns_name else None,
        "serve_cmd": f"tailscale serve --bg {port}",
    }


def resolve_gui_bind_host(host_arg: str) -> tuple[str, str | None]:
    """Resolve CLI/GUI listen host; 'tailscale' resolves to the local Tailscale IPv4 address."""
    cleaned = host_arg.strip()
    if cleaned.lower() != "tailscale":
        return cleaned, None
    ts = detect_tailscale_status(DEFAULT_GUI_PORT)
    ts_ip = ts.get("ip")
    if isinstance(ts_ip, str) and ts_ip:
        return ts_ip, f"Resolved --gui-host=tailscale -> {ts_ip}"
    return DEFAULT_GUI_HOST, "Tailscale IP not detected; falling back to 0.0.0.0"


CONNECTION_HOSTS_PATH = Path.home() / ".config" / "taito-shinkansen" / "connection_hosts.json"


def _profile_to_dict(p) -> dict[str, object]:
    return {
        "id": p.id,
        "controller": p.controller,
        "name": p.name,
        "system": p.system,
        "emulators": p.emulators,
        "games": p.games,
        "mode": p.mode,
        "enable_pine": p.enable_pine,
        "enable_retroarch_leds": p.enable_retroarch_leds,
        "notes": p.notes,
    }


def _game_to_dict(g) -> dict[str, object]:
    return {
        "id": g.id,
        "title": g.title,
        "system": g.system,
        "emulator": g.emulator,
        "profile_id": g.profile_id,
        "controller": g.controller,
        "leds_supported": g.leds_supported,
        "serials": list(g.serials),
        "notes": g.notes,
    }


def _route_to_dict(r) -> dict[str, object]:
    return {
        "id": r.id,
        "game_id": r.game_id,
        "route_name": r.route_name,
        "corridor": r.corridor,
        "cars": r.cars,
        "seated_capacity": r.seated_capacity,
        "max_capacity": r.max_capacity,
        "default_passengers": r.default_passengers,
    }


def compute_panel_indicators(state: dict[str, object], *, lamp_test: bool = False) -> dict[str, object]:
    """Compute the 8 Shinkansen lower indicator lamps and 16-car unit bar states."""
    running = bool(state.get("running"))
    error = bool(state.get("error"))
    inp = state.get("input") or {}
    leds = state.get("leds") or {}

    if not isinstance(inp, dict):
        inp = {}
    if not isinstance(leds, dict):
        leds = {}

    power_idx = int(inp.get("power_index") or 0)
    brake_idx = int(inp.get("brake_index") or 0)
    speed = int(leds.get("speedometer") or 0)
    atc = int(leds.get("atc_limit") or 0)
    appr = int(leds.get("limit_approach") or 0)
    door_closed = bool(leds.get("door_lamp"))

    overspeed = atc > 0 and speed > atc
    severe_overspeed = atc > 0 and speed > atc + 10
    eb_active = brake_idx >= 8

    if lamp_test:
        lamps = {
            "kiki_kaihou": "amber",
            "junbi_miryou": "amber",
            "daisha": "amber",
            "atc": "green",
            "vcb": "amber",
            "denki_kiki": "amber",
            "densei_shikkou": "amber",
            "kinkyuu_brake": "red",
        }
        unit_mode = "power"
        lit_cars = 16
        diamonds = [True, True]
    else:
        lamps = {
            "kiki_kaihou": "amber" if error else "off",
            "junbi_miryou": "blink-amber"
            if (not running) or (running and not door_closed and speed == 0)
            else "off",
            "daisha": "amber" if (atc > 0 and speed > atc + 5) else "off",
            "atc": (
                "blink-red"
                if (atc > 0 and (overspeed or appr >= 8))
                else ("green" if atc > 0 else "off")
            ),
            "vcb": "amber" if (not running or eb_active) else "off",
            "denki_kiki": "amber" if (error or (power_idx > 0 and brake_idx > 0)) else "off",
            "densei_shikkou": "amber"
            if (eb_active or (1 <= brake_idx <= 7 and 0 < speed < 15))
            else "off",
            "kinkyuu_brake": "blink-red" if (eb_active or severe_overspeed) else "off",
        }

        if eb_active or severe_overspeed:
            unit_mode = "eb"
            lit_cars = 16
        elif power_idx > 0:
            unit_mode = "power"
            lit_cars = max(1, min(16, round(power_idx * 16 / 13)))
        elif brake_idx > 0:
            unit_mode = "brake"
            # Dynamic electric brake tapers off below 15 km/h
            if 0 < speed < 15:
                lit_cars = 0
            else:
                lit_cars = max(1, min(16, round(brake_idx * 16 / 7)))
        else:
            unit_mode = "idle"
            lit_cars = 0
        diamonds = [running and not eb_active, running and not eb_active]

    units: list[str] = []
    for u_idx in range(4):
        start_car = u_idx * 4 + 1
        units.append(unit_mode if lit_cars >= start_car and unit_mode != "idle" else "off")

    return {
        "lamp_test": lamp_test,
        "lamps": lamps,
        "unit_mode": unit_mode,
        "lit_cars": lit_cars,
        "units": units,
        "diamonds": diamonds,
    }


class BridgeController:
    """Thread-safe lifecycle and live SSE telemetry hub for the GUI."""

    def __init__(
        self,
        base_args: argparse.Namespace | None = None,
        *,
        read_only: bool = False,
        listen_host: str = DEFAULT_GUI_HOST,
    ) -> None:
        from .cli import _load_last_profile

        self._lock = threading.Lock()
        self._led_test_lock = threading.Lock()
        self._subscribers: set[queue.Queue[str]] = set()
        self._thread: threading.Thread | None = None
        self._stop_event: threading.Event | None = None
        self._ai_server: ThreadingHTTPServer | None = None
        self._ai_thread: threading.Thread | None = None
        self._live_trans_thread: threading.Thread | None = None
        self._live_trans_stop: threading.Event | None = None
        self._trans_lock = threading.Lock()
        self._last_start_params: dict[str, object] | None = None
        self._last_door_closed: bool | None = None
        self._door_station_stops: int = 0
        self._map_progress_km: float = 0.0
        self._last_map_ts: float = time.monotonic()
        self._base_args = base_args or argparse.Namespace()
        self._read_only = read_only
        self._listen_host = listen_host

        last_id = _load_last_profile()
        try:
            default_prof = resolve_profile(last_id)
        except ValueError:
            default_prof = TRAIN_PROFILES[0]
        default_route = resolve_route_profile(None, profile_id=default_prof.id)

        self._state: dict[str, object] = {
            "running": False,
            "controller": default_prof.controller,
            "profile_id": default_prof.id,
            "profile_name": default_prof.name,
            "game_id": "",
            "auto_follow": False,
            "backend": getattr(self._base_args, "backend", "auto"),
            "backend_desc": "",
            "error": "",
            "detection": {
                "detected": False,
                "emulator": "",
                "source": "",
                "confidence": "none",
                "running_emulators": [],
                "game_id": "",
                "game_title": "",
                "matched_game_id": None,
                "matched_game_title": None,
                "matched_profile_id": None,
                "matched_profile_name": None,
                "matched_controller": None,
                "leds_supported": False,
                "notes": "Scanning for active emulator...",
            },
            "game": {"source": "", "serial": "", "title": ""},
            "leds": {
                "speedometer": 0,
                "atc_limit": 0,
                "speed_gauge": 0,
                "limit_approach": 0,
                "door_lamp": False,
                "left_rumble": False,
                "right_rumble": False,
            },
            "input": {
                "controller": default_prof.controller,
                "power_index": 0,
                "power_label": "N",
                "power_raw": 0x12,
                "brake_index": 0,
                "brake_label": "Release",
                "brake_raw": 0x1C,
                "pedal_pressed": False,
                "dpad": [],
                "buttons": [],
                "roll": 0.0,
                "pitch": 0.0,
                "throttle": 0.0,
            },
            "updated_at": time.time(),
            "route": passenger_occupancy_summary(default_route),
            "map": self._build_map_state(default_route.id, 0.0),
            "translation": {
                "mode": "off",
                "engine": "auto",
                "active": False,
                "translating": False,
                "source": "",
                "text": "",
                "lines": [],
                "error": "",
                "updated_at": 0.0,
                "ai_service_port": DEFAULT_AI_SERVICE_PORT,
                "ai_service_running": False,
            },
        }
        self._state["panel"] = compute_panel_indicators(self._state)

    def _build_map_state(
        self,
        route_id: str,
        progress_km: float,
        *,
        speed_kmh: int = 0,
        source: str = "standby",
        atc_limit: int | None = None,
        limit_approach: int | None = None,
        door_lamp: bool | None = None,
    ) -> dict[str, object] | None:
        diag = get_route_diagram(route_id)
        if diag is None:
            return None
        leds = self._state.get("leds") if hasattr(self, "_state") else None
        leds_d = leds if isinstance(leds, dict) else {}
        eff_atc = int(leds_d.get("atc_limit") or 0) if atc_limit is None else atc_limit
        eff_appr = int(leds_d.get("limit_approach") or 0) if limit_approach is None else limit_approach
        eff_door = bool(leds_d.get("door_lamp", True)) if door_lamp is None else door_lamp
        summary = summarize_map_progress(
            diag,
            progress_km,
            speed_kmh=speed_kmh,
            atc_limit=eff_atc,
            limit_approach=eff_appr,
            door_lamp=eff_door,
        )
        summary["route_id"] = route_id
        summary["speed_kmh"] = speed_kmh
        summary["position_source"] = source
        return summary

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return json.loads(json.dumps(self._state))

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=64)
        with self._lock:
            self._subscribers.add(q)
            initial = json.dumps({"type": "snapshot", "state": self._state})
        q.put(initial)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def _broadcast(self, payload: dict[str, object]) -> None:
        encoded = json.dumps(payload)
        dead: list[queue.Queue[str]] = []
        with self._lock:
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait(encoded)
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait(encoded)
                except Exception:
                    dead.append(q)
        if dead:
            with self._lock:
                for q in dead:
                    self._subscribers.discard(q)

    def _handle_bridge_event(self, ev: dict[str, object]) -> None:
        kind = ev.get("type")
        with self._lock:
            self._state["updated_at"] = time.time()
            if kind == "status":
                self._state["running"] = bool(ev.get("running", True))
                self._state["controller"] = ev.get("controller", self._state["controller"])
                self._state["profile_id"] = ev.get("profile_id", self._state["profile_id"])
                self._state["profile_name"] = ev.get("profile_name", self._state["profile_name"])
                self._state["backend_desc"] = ev.get("backend", "")
                self._state["error"] = ""
            elif kind == "input":
                inp = ev.get("input")
                if isinstance(inp, dict):
                    cur_inp = dict(self._state["input"])  # type: ignore[arg-type]
                    cur_inp.update(inp)
                    self._state["input"] = cur_inp
                    now_m = time.monotonic()
                    dt = max(0.0, min(1.5, now_m - self._last_map_ts))
                    self._last_map_ts = now_m
                    leds_cur = self._state.get("leds") or {}
                    live_spd = int(leds_cur.get("speedometer") or 0) if isinstance(leds_cur, dict) else 0
                    det_cur = self._state.get("detection") or {}
                    leds_on = bool(det_cur.get("leds_supported")) if isinstance(det_cur, dict) else False
                    if live_spd == 0 and not leds_on and self._state.get("controller") == "shinkansen":
                        p_idx = int(cur_inp.get("power_index") or 0)
                        b_idx = int(cur_inp.get("brake_index") or 0)
                        est_spd = min(130, p_idx * 14) if (p_idx > 0 and b_idx == 0) else 0
                        if est_spd > 0 and dt > 0:
                            self._map_progress_km += (est_spd / 3600.0) * dt
                            cur_r = self._state.get("route") or {}
                            cur_rid = str(cur_r.get("route_id") or "") if isinstance(cur_r, dict) else ""
                            self._state["map"] = self._build_map_state(
                                cur_rid,
                                self._map_progress_km,
                                speed_kmh=est_spd,
                                source="estimated",
                            )
            elif kind == "leds":
                leds = ev.get("leds")
                if isinstance(leds, dict):
                    self._state["leds"] = leds
                    door_closed = bool(leds.get("door_lamp"))
                    spd = int(leds.get("speedometer") or 0)
                    now_m = time.monotonic()
                    dt = max(0.0, min(2.0, now_m - self._last_map_ts))
                    self._last_map_ts = now_m
                    cur_route_state = self._state.get("route") or {}
                    cur_rid = str(cur_route_state.get("route_id") or "") if isinstance(cur_route_state, dict) else ""
                    if spd > 0 and dt > 0:
                        self._map_progress_km += (spd / 3600.0) * dt
                    if self._last_door_closed is True and not door_closed and spd == 0:
                        self._door_station_stops += 1
                        cur_route = resolve_route_profile(
                            cur_rid or None,
                            game_id=str(self._state.get("game_id") or ""),
                            profile_id=str(self._state.get("profile_id") or ""),
                        )
                        cur_pax = int(cur_route_state.get("passengers") or cur_route.default_passengers) if isinstance(cur_route_state, dict) else cur_route.default_passengers
                        step = max(4, round(cur_route.seated_capacity * 0.06))
                        swing = step if (self._door_station_stops % 3 != 0) else -step
                        min_pax = max(8, int(cur_route.seated_capacity * 0.22))
                        next_pax = max(min_pax, min(cur_route.max_capacity, cur_pax + swing))
                        self._state["route"] = passenger_occupancy_summary(cur_route, next_pax)
                        cur_rid = cur_route.id
                    if cur_rid:
                        self._state["map"] = self._build_map_state(
                            cur_rid,
                            self._map_progress_km,
                            speed_kmh=spd,
                            source="telemetry",
                            atc_limit=int(leds.get("atc_limit") or 0),
                            limit_approach=int(leds.get("limit_approach") or 0),
                            door_lamp=door_closed,
                        )
                    self._last_door_closed = door_closed
            elif kind == "game":
                self._state["game"] = {
                    "source": ev.get("source", ""),
                    "serial": ev.get("serial", ""),
                    "title": ev.get("title", ""),
                }
            elif kind == "error":
                self._state["error"] = str(ev.get("error", "Unknown error"))
                self._state["running"] = False
            self._state["panel"] = compute_panel_indicators(self._state)
            snap = json.loads(json.dumps(self._state))
        self._broadcast({"type": "snapshot", "state": snap})

    def stop_bridge(self) -> dict[str, object]:
        with self._lock:
            thread = self._thread
            stop_ev = self._stop_event
        if stop_ev is not None:
            stop_ev.set()
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.5)
        with self._lock:
            self._thread = None
            self._stop_event = None
            self._state["running"] = False
            self._state["backend_desc"] = ""
            self._state["game"] = {"source": "", "serial": "", "title": ""}
            self._state["leds"] = {
                "speedometer": 0,
                "atc_limit": 0,
                "speed_gauge": 0,
                "limit_approach": 0,
                "door_lamp": False,
                "left_rumble": False,
                "right_rumble": False,
            }
            self._state["panel"] = compute_panel_indicators(self._state)
            snap = json.loads(json.dumps(self._state))
        self._broadcast({"type": "snapshot", "state": snap})
        return snap

    def detect_now(
        self,
        *,
        controller: str | None = None,
        retroarch_cmd_host: str | None = None,
        pine_socket: str | None = None,
    ) -> dict[str, object]:
        ctrl = controller or "auto"
        cmd_host = retroarch_cmd_host or getattr(self._base_args, "retroarch_cmd_host", "127.0.0.1")
        cmd_port = int(getattr(self._base_args, "retroarch_cmd_port", 55355))
        pine_slot = int(getattr(self._base_args, "pine_slot", PINE_DEFAULT_SLOT))
        p_sock = pine_socket if pine_socket is not None else getattr(self._base_args, "pine_socket", None)
        detected = detect_active_emulator_and_game(
            controller=ctrl,
            pine_slot=pine_slot,
            pine_socket=p_sock,
            retroarch_cmd_host=str(cmd_host),
            retroarch_cmd_port=cmd_port,
        )
        with self._lock:
            changed = self._state.get("detection") != detected
            self._state["detection"] = detected
            matched_gid = str(detected.get("matched_game_id") or "")
            matched_pid = str(detected.get("matched_profile_id") or "")
            if not self._state.get("running") and (matched_gid or matched_pid):
                cur_route_obj = self._state.get("route") or {}
                cur_rid = str(cur_route_obj.get("route_id") or "") if isinstance(cur_route_obj, dict) else ""
                valid = routes_for_game(game_id=matched_gid, profile_id=matched_pid)
                if not any(r.id == cur_rid for r in valid):
                    self._state["route"] = passenger_occupancy_summary(valid[0])
                    self._map_progress_km = 0.0
                    self._state["map"] = self._build_map_state(valid[0].id, 0.0)
                    changed = True
            snap = json.loads(json.dumps(self._state)) if changed else None
        if snap is not None:
            self._broadcast({"type": "snapshot", "state": snap})
        return detected

    def start_bridge(self, params: dict[str, object]) -> dict[str, object]:
        from .cli import cmd_bridge, replace_bridge_args

        self.stop_bridge()

        controller_sel = str(params.get("controller") or "auto")
        if controller_sel not in ("auto", "shinkansen", "jet"):
            controller_sel = "auto"

        auto_follow = bool(params.get("auto_follow", False))
        if "translate_mode" in params or "translate_engine" in params:
            self.configure_translation(
                {
                    "mode": params.get("translate_mode", self._state["translation"]["mode"]),  # type: ignore[index]
                    "engine": params.get("translate_engine", self._state["translation"]["engine"]),  # type: ignore[index]
                }
            )
        raw_game_id = str(params.get("game_id") or "").strip().lower()
        raw_profile_id = str(params.get("profile_id") or self._state["profile_id"]).strip().lower()

        if raw_game_id in GAME_CATALOG_MAP and raw_profile_id in ("", "auto"):
            raw_profile_id = GAME_CATALOG_MAP[raw_game_id].profile_id

        if raw_profile_id == "auto" or raw_game_id == "__auto__":
            auto_follow = True
            det = self.detect_now(
                controller=controller_sel,
                retroarch_cmd_host=str(params.get("retroarch_cmd_host") or "127.0.0.1"),
            )
            matched_prof = det.get("matched_profile_id")
            if isinstance(matched_prof, str) and matched_prof:
                raw_profile_id = matched_prof
            else:
                raw_profile_id = str(self._state["profile_id"] or "pcsx2-shinkansen")
            if isinstance(det.get("matched_game_id"), str):
                raw_game_id = str(det["matched_game_id"])

        profile = resolve_profile(raw_profile_id)
        backend = str(params.get("backend") or "auto")
        if backend not in ("auto", "ojd", "uinput", "vigem", "retroarch-udp"):
            backend = "auto"

        debounce_raw = params.get("debounce_ms")
        bounce_raw = params.get("bounce_ms")
        overrides: dict[str, object] = {
            "profile": profile.id,
            "controller": controller_sel,
            "backend": backend,
            "retroarch_host": str(params.get("retroarch_host") or "127.0.0.1"),
            "retroarch_port": int(params.get("retroarch_port") or 55400),
            "retroarch_cmd_host": str(params.get("retroarch_cmd_host") or "127.0.0.1"),
            "retroarch_cmd_port": int(params.get("retroarch_cmd_port") or 55355),
            "leds": bool(params.get("leds", True)),
            "no_rumble": not bool(params.get("rumble", True)),
            "no_pedal_c": not bool(params.get("pedal_as_c", True)),
            "pulse_ms": float(params.get("pulse_ms") or 70.0),
            "gap_ms": float(params.get("gap_ms") or 65.0),
            "debounce_ms": float(debounce_raw) if debounce_raw not in (None, "") else None,
            "bounce_ms": float(bounce_raw) if bounce_raw not in (None, "") else None,
            "usb_fd": getattr(self._base_args, "usb_fd", None),
            "verbose": bool(getattr(self._base_args, "verbose", False)),
        }
        b_args = replace_bridge_args(self._base_args, **overrides)
        stop_ev = threading.Event()
        active_controller = profile.controller if controller_sel == "auto" else controller_sel

        with self._lock:
            self._last_start_params = dict(params)
            self._stop_event = stop_ev
            self._state["running"] = True
            self._state["controller"] = active_controller
            self._state["profile_id"] = profile.id
            self._state["profile_name"] = profile.name
            self._state["game_id"] = raw_game_id if raw_game_id in GAME_CATALOG_MAP else ""
            cur_route_obj = self._state.get("route") or {}
            cur_rid = str(cur_route_obj.get("route_id") or "") if isinstance(cur_route_obj, dict) else ""
            valid_routes = routes_for_game(game_id=self._state["game_id"], profile_id=profile.id)  # type: ignore[arg-type]
            chosen_route_id = str(params.get("route_id") or "")
            if chosen_route_id and any(r.id == chosen_route_id for r in valid_routes):
                target_route = resolve_route_profile(chosen_route_id)
                self._state["route"] = passenger_occupancy_summary(target_route)
                if target_route.id != cur_rid:
                    self._map_progress_km = 0.0
                self._state["map"] = self._build_map_state(target_route.id, self._map_progress_km)
            elif not any(r.id == cur_rid for r in valid_routes):
                target_route = valid_routes[0]
                self._state["route"] = passenger_occupancy_summary(target_route)
                self._map_progress_km = 0.0
                self._state["map"] = self._build_map_state(target_route.id, 0.0)
            self._state["auto_follow"] = auto_follow
            self._state["backend"] = backend
            self._state["error"] = ""
            self._state["panel"] = compute_panel_indicators(self._state)
            snap = json.loads(json.dumps(self._state))
        self._broadcast({"type": "snapshot", "state": snap})

        def _worker() -> None:
            try:
                rc = cmd_bridge(b_args, stop_event=stop_ev, on_event=self._handle_bridge_event)
            except Exception as exc:
                rc = 1
                with self._lock:
                    if self._stop_event is stop_ev:
                        self._state["error"] = str(exc)
            with self._lock:
                if self._stop_event is stop_ev:
                    self._state["running"] = False
                    if rc != 0 and not self._state.get("error"):
                        self._state["error"] = f"Bridge exited with status {rc}"
                self._state["panel"] = compute_panel_indicators(self._state)
                final_snap = json.loads(json.dumps(self._state))
            self._broadcast({"type": "snapshot", "state": final_snap})

        def _auto_follow_loop() -> None:
            while not stop_ev.wait(2.5):
                try:
                    det = self.detect_now(
                        controller=controller_sel,
                        retroarch_cmd_host=str(overrides["retroarch_cmd_host"]),
                    )
                except Exception:
                    continue
                if det.get("confidence") not in ("ipc", "retroarch_udp"):
                    continue
                new_prof = det.get("matched_profile_id")
                if not isinstance(new_prof, str) or not new_prof or new_prof == profile.id:
                    continue
                with self._lock:
                    if self._stop_event is not stop_ev or not self._state.get("running"):
                        return
                next_params = dict(params)
                next_params["profile_id"] = new_prof
                next_params["game_id"] = det.get("matched_game_id") or ""
                next_params["auto_follow"] = True
                threading.Thread(target=self.start_bridge, args=(next_params,), daemon=True).start()
                return

        thread = threading.Thread(target=_worker, daemon=True)
        with self._lock:
            self._thread = thread
        thread.start()
        if auto_follow:
            threading.Thread(target=_auto_follow_loop, daemon=True).start()
        return snap

    def run_led_test(self, *, probe_all: bool = False) -> dict[str, object]:
        from .cli import cmd_led_test

        with self._led_test_lock:
            with self._lock:
                was_running = bool(self._state["running"])
                resume_params: dict[str, object] | None = (
                    dict(self._last_start_params)
                    if self._last_start_params is not None
                    else {
                        "profile_id": self._state.get("profile_id") or "pcsx2-shinkansen",
                        "controller": self._state.get("controller") or "auto",
                        "auto_follow": bool(self._state.get("auto_follow", False)),
                        "game_id": self._state.get("game_id") or "",
                        "backend": self._state.get("backend") or "auto",
                    }
                )
            if was_running:
                self.stop_bridge()
                time.sleep(0.06)

            with self._lock:
                test_snap = json.loads(json.dumps(self._state))
                test_snap["leds"] = {
                    "speedometer": 300,
                    "atc_limit": 270,
                    "speed_gauge": 22,
                    "limit_approach": 10,
                    "door_lamp": True,
                    "left_rumble": not probe_all,
                    "right_rumble": not probe_all,
                }
                test_snap["panel"] = compute_panel_indicators(test_snap, lamp_test=True)

            def _broadcast_ready() -> None:
                self._broadcast({"type": "snapshot", "state": test_snap})

            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                    rc = cmd_led_test(
                        argparse.Namespace(
                            rumble=not probe_all,
                            probe_all=probe_all,
                            step_delay=0.05,
                            usb_fd=getattr(self._base_args, "usb_fd", None),
                        ),
                        on_ready=_broadcast_ready,
                    )
            finally:
                with self._lock:
                    self._state["panel"] = compute_panel_indicators(self._state)
                    restored_snap = json.loads(json.dumps(self._state))
                self._broadcast({"type": "snapshot", "state": restored_snap})
                if was_running and resume_params is not None:
                    self.start_bridge(resume_params)

            msg = buf.getvalue().strip() or ("LED sweep completed." if rc == 0 else "LED test failed.")
            if was_running and rc == 0:
                msg = f"{msg} (Bridge paused and resumed automatically.)"
            return {"ok": rc == 0, "message": msg, "resumed": was_running}

    def run_setup_check(self) -> dict[str, object]:
        from .cli import cmd_setup_check

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = cmd_setup_check(argparse.Namespace(usb_fd=getattr(self._base_args, "usb_fd", None)))
        return {"ok": rc == 0, "output": buf.getvalue().strip()}

    def set_route(self, params: dict[str, object]) -> dict[str, object]:
        with self._lock:
            game_id = str(params.get("game_id") or self._state.get("game_id") or "")
            profile_id = str(params.get("profile_id") or self._state.get("profile_id") or "")
            req_route_id = str(params.get("route_id") or "")
            route = resolve_route_profile(
                req_route_id or None,
                game_id=game_id,
                profile_id=profile_id,
            )
            cur_route_obj = self._state.get("route") or {}
            cur_rid = str(cur_route_obj.get("route_id") or "") if isinstance(cur_route_obj, dict) else ""
            if cur_rid == route.id and isinstance(cur_route_obj, dict):
                cur_pax = int(cur_route_obj.get("passengers") or route.default_passengers)
            else:
                cur_pax = route.default_passengers

            preset = str(params.get("load_preset") or "").strip().lower()
            if preset == "offpeak":
                target_pax = max(8, round(route.seated_capacity * 0.45))
            elif preset == "regular":
                target_pax = route.default_passengers
            elif preset == "rush":
                target_pax = min(route.max_capacity, max(route.seated_capacity, round(route.seated_capacity * 1.18)))
            elif "passengers" in params and params["passengers"] is not None:
                target_pax = int(params["passengers"])  # type: ignore[arg-type]
            elif "delta" in params and params["delta"] is not None:
                target_pax = cur_pax + int(params["delta"])  # type: ignore[arg-type]
            else:
                target_pax = cur_pax

            self._state["route"] = passenger_occupancy_summary(route, target_pax)
            if cur_rid != route.id:
                self._map_progress_km = 0.0
            if "station_index" in params and params["station_index"] is not None:
                diag = get_route_diagram(route.id)
                if diag is not None and diag.stations:
                    idx = max(0, min(len(diag.stations) - 1, int(params["station_index"])))  # type: ignore[arg-type]
                    self._map_progress_km = diag.stations[idx].km
            elif "progress_km" in params and params["progress_km"] is not None:
                self._map_progress_km = max(0.0, float(params["progress_km"]))  # type: ignore[arg-type]
            self._state["map"] = self._build_map_state(route.id, self._map_progress_km)
            snap = json.loads(json.dumps(self._state))
        self._broadcast({"type": "snapshot", "state": snap})
        return snap

    def install_retroarch_configs(self) -> dict[str, object]:
        home = default_retroarch_home()
        created = generate_retroarch_files(home)
        return {"ok": True, "count": len(created), "path": str(home), "files": [str(p) for p in created]}

    def _stop_live_translation_loop(self) -> None:
        with self._lock:
            stop_ev = self._live_trans_stop
            thread = self._live_trans_thread
            self._live_trans_stop = None
            self._live_trans_thread = None
        if stop_ev is not None:
            stop_ev.set()
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)

    def _ensure_ai_server(self) -> tuple[bool, str]:
        with self._lock:
            if self._ai_server is not None:
                return True, ""
            engine_getter = lambda: str(self._state["translation"].get("engine", "auto"))  # type: ignore[attr-defined]
        try:
            ai_srv = make_ai_service_server(
                host="127.0.0.1",
                port=DEFAULT_AI_SERVICE_PORT,
                get_mode=engine_getter,
                on_result=self._record_translation_result,
            )
        except OSError as exc:
            # Port 4404 may already be bound by a standalone `translate-server`.
            return False, f"AI Service port {DEFAULT_AI_SERVICE_PORT} unavailable: {exc}"

        ai_thread = threading.Thread(target=ai_srv.serve_forever, daemon=True, name="taito-ai-service")
        ai_thread.start()
        with self._lock:
            self._ai_server = ai_srv
            self._ai_thread = ai_thread
        return True, ""

    def _stop_ai_server(self) -> None:
        with self._lock:
            srv = self._ai_server
            thread = self._ai_thread
            self._ai_server = None
            self._ai_thread = None
        if srv is not None:
            with contextlib.suppress(Exception):
                srv.shutdown()
            with contextlib.suppress(Exception):
                srv.server_close()
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.5)

    def stop_translation(self) -> None:
        """Stop live screen translation and the local RetroArch AI Service server."""
        self._stop_live_translation_loop()
        self._stop_ai_server()
        with self._lock:
            tr = dict(self._state["translation"])  # type: ignore[arg-type]
            tr["mode"] = "off"
            tr["active"] = False
            tr["translating"] = False
            tr["ai_service_running"] = False
            self._state["translation"] = tr

    def _record_translation_result(self, result: dict[str, object]) -> None:
        with self._lock:
            tr = dict(self._state["translation"])  # type: ignore[arg-type]
            tr["translating"] = False
            tr["source"] = str(result.get("source") or "")
            tr["text"] = str(result.get("text") or "")
            tr["lines"] = list(result.get("lines") or [])
            tr["error"] = str(result.get("error") or "")
            tr["updated_at"] = float(result.get("updated_at") or time.time())
            self._state["translation"] = tr
            snap = json.loads(json.dumps(self._state))
        self._broadcast({"type": "snapshot", "state": snap})

    def configure_translation(self, params: dict[str, object]) -> dict[str, object]:
        mode = str(params.get("mode") or "off").strip().lower()
        if mode not in ("off", "ondemand", "live"):
            mode = "off"
        engine = str(params.get("engine") or "auto").strip().lower()
        if engine not in ("auto", "offline"):
            engine = "auto"

        if mode == "off":
            self._stop_live_translation_loop()
            self._stop_ai_server()
            with self._lock:
                tr = dict(self._state["translation"])  # type: ignore[arg-type]
                tr["mode"] = "off"
                tr["engine"] = engine
                tr["active"] = False
                tr["translating"] = False
                tr["ai_service_running"] = False
                tr["error"] = ""
                self._state["translation"] = tr
                snap = json.loads(json.dumps(self._state))
            self._broadcast({"type": "snapshot", "state": snap})
            return snap

        ai_ok, ai_err = self._ensure_ai_server()
        with self._lock:
            tr = dict(self._state["translation"])  # type: ignore[arg-type]
            tr["mode"] = mode
            tr["engine"] = engine
            tr["active"] = True
            tr["ai_service_running"] = ai_ok
            tr["error"] = ai_err if not ai_ok else ""
            self._state["translation"] = tr
            snap = json.loads(json.dumps(self._state))

        if mode == "live":
            self._start_live_translation_loop()
        else:
            self._stop_live_translation_loop()

        self._broadcast({"type": "snapshot", "state": snap})
        return snap

    def _start_live_translation_loop(self) -> None:
        self._stop_live_translation_loop()
        stop_ev = threading.Event()

        def _loop() -> None:
            last_text = ""
            while not stop_ev.is_set():
                try:
                    res = self.translate_now(silent_on_same=last_text)
                    last_text = str(res.get("text") or "")
                except Exception as exc:
                    with self._lock:
                        tr = dict(self._state["translation"])  # type: ignore[arg-type]
                        tr["translating"] = False
                        tr["error"] = str(exc)
                        self._state["translation"] = tr
                        snap = json.loads(json.dumps(self._state))
                    self._broadcast({"type": "snapshot", "state": snap})
                stop_ev.wait(timeout=1.8)

        thread = threading.Thread(target=_loop, daemon=True, name="taito-live-translator")
        with self._lock:
            self._live_trans_stop = stop_ev
            self._live_trans_thread = thread
        thread.start()

    def translate_now(
        self,
        *,
        preferred_emulator: str | None = None,
        silent_on_same: str | None = None,
    ) -> dict[str, object]:
        with self._trans_lock:
            with self._lock:
                det = self._state.get("detection") or {}
                emu_hint = preferred_emulator or (str(det.get("emulator") or "") if isinstance(det, dict) else "")
                tr = dict(self._state["translation"])  # type: ignore[arg-type]
                engine = str(tr.get("engine") or "auto")
                tr["translating"] = True
                self._state["translation"] = tr
            try:
                win_name, png_bytes = capture_emulator_window(emu_hint or None)
                result = translate_image_bytes(
                    png_bytes,
                    mode=engine,
                    source_name=win_name,
                    only_japanese=True,
                )
            except Exception as exc:
                with self._lock:
                    tr = dict(self._state["translation"])  # type: ignore[arg-type]
                    tr["translating"] = False
                    tr["error"] = str(exc)
                    tr["updated_at"] = time.time()
                    self._state["translation"] = tr
                    snap = json.loads(json.dumps(self._state))
                self._broadcast({"type": "snapshot", "state": snap})
                return {"ok": False, "error": str(exc), "state": snap}

            text = str(result.get("text") or "")
            if silent_on_same is not None and text == silent_on_same:
                with self._lock:
                    tr = dict(self._state["translation"])  # type: ignore[arg-type]
                    tr["translating"] = False
                    tr["error"] = ""
                    self._state["translation"] = tr
                return {"ok": True, **result, "unchanged": True}

            self._record_translation_result(result)
            clean_res = {k: v for k, v in result.items() if k != "overlay_png"}
            return {"ok": True, **clean_res, "state": self.snapshot()}

    def enable_retroarch_ai_service(self, *, mode: str = "0") -> dict[str, object]:
        url = f"http://localhost:{DEFAULT_AI_SERVICE_PORT}/"
        cfg_path = configure_retroarch_ai_service(url=url, enable=True, mode=mode)
        ai_ok, ai_err = self._ensure_ai_server()
        with self._lock:
            tr = dict(self._state["translation"])  # type: ignore[arg-type]
            if tr.get("mode") == "off":
                tr["mode"] = "ondemand"
            tr["active"] = True
            tr["ai_service_running"] = ai_ok
            if not ai_ok:
                tr["error"] = ai_err
            self._state["translation"] = tr
            snap = json.loads(json.dumps(self._state))
        self._broadcast({"type": "snapshot", "state": snap})
        return {
            "ok": True,
            "path": str(cfg_path),
            "url": url,
            "mode": mode,
            "ai_service_running": ai_ok,
            "state": snap,
        }

    def _load_saved_hosts(self) -> list[dict[str, str]]:
        try:
            if CONNECTION_HOSTS_PATH.exists():
                raw = json.loads(CONNECTION_HOSTS_PATH.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    return [item for item in raw if isinstance(item, dict) and item.get("url")]
        except (OSError, ValueError):
            pass
        return []

    def save_custom_host(self, label: str, url: str) -> list[dict[str, str]]:
        clean_url = url.strip().rstrip("/")
        if not clean_url:
            raise ValueError("Host URL cannot be empty.")
        if not clean_url.startswith(("http://", "https://")):
            clean_url = f"http://{clean_url}"
        clean_label = label.strip() or clean_url
        saved = [item for item in self._load_saved_hosts() if item.get("url") != clean_url]
        saved.insert(0, {"label": clean_label, "url": clean_url})
        saved = saved[:12]
        try:
            CONNECTION_HOSTS_PATH.parent.mkdir(parents=True, exist_ok=True)
            CONNECTION_HOSTS_PATH.write_text(json.dumps(saved, indent=2), encoding="utf-8")
        except OSError:
            pass
        return saved

    def connection_summary(self, port: int) -> dict[str, object]:
        lan_urls = detect_lan_urls(port)
        ts = detect_tailscale_status(port)
        ts_urls = list(ts.get("urls") or [])
        ts_ip = ts.get("ip")
        ts_dns = ts.get("dns_name")
        ts_host = ts.get("hostname") or "This Host"

        # Seed saved Tailscale host record on default port so it stays listed even if Tailscale idles
        if port == DEFAULT_GUI_PORT and isinstance(ts_ip, str) and ts_ip:
            saved = self._load_saved_hosts()
            ts_url = f"http://{ts_ip}:{port}"
            if not any(item.get("url") == ts_url for item in saved):
                self.save_custom_host(f"{ts_host} (Tailscale)", ts_url)

        combined_urls: list[str] = []
        for u in [*lan_urls, *ts_urls]:
            if u not in combined_urls:
                combined_urls.append(u)

        host_options: list[dict[str, object]] = [
            {
                "id": "this-origin",
                "label": f"This Browser Origin (:{port})",
                "host": self._listen_host,
                "url": "",
                "kind": "local",
            }
        ]
        if isinstance(ts_ip, str) and ts_ip:
            host_options.append(
                {
                    "id": "host-tailscale-ip",
                    "label": f"{ts_host} Tailscale ({ts_ip}:{port})",
                    "host": ts_ip,
                    "url": f"http://{ts_ip}:{port}",
                    "view_url": f"http://{ts_ip}:{port}/?view=1",
                    "kind": "tailscale",
                }
            )
        if isinstance(ts_dns, str) and ts_dns:
            host_options.append(
                {
                    "id": "host-tailscale-dns",
                    "label": f"Tailscale MagicDNS ({ts_dns}:{port})",
                    "host": ts_dns,
                    "url": f"http://{ts_dns}:{port}",
                    "view_url": f"http://{ts_dns}:{port}/?view=1",
                    "kind": "tailscale",
                }
            )
        for lu in lan_urls:
            kind = "local" if "127.0.0.1" in lu else "lan"
            tag = "Local Loopback" if kind == "local" else "Host LAN Wi-Fi"
            host_options.append(
                {
                    "id": f"lan-{lu}",
                    "label": f"{tag} ({lu.removeprefix('http://')})",
                    "host": lu.removeprefix("http://").split(":", 1)[0],
                    "url": lu,
                    "view_url": f"{lu}/?view=1",
                    "kind": kind,
                }
            )
        for item in self._load_saved_hosts():
            u = str(item.get("url") or "")
            if u and not any(opt.get("url") == u for opt in host_options):
                host_options.append(
                    {
                        "id": f"saved-{u}",
                        "label": f"{item.get('label', u)} ({u.removeprefix('http://')})",
                        "host": u.removeprefix("http://").removeprefix("https://").split(":", 1)[0],
                        "url": u,
                        "view_url": f"{u}/?view=1",
                        "kind": "saved",
                    }
                )

        retroarch_options: list[dict[str, str]] = [
            {"label": "This Machine (127.0.0.1)", "host": "127.0.0.1"},
        ]
        if isinstance(ts_ip, str) and ts_ip:
            retroarch_options.append({"label": f"This Host Tailscale ({ts_ip})", "host": ts_ip})
        for lu in lan_urls[1:]:
            ip_only = lu.removeprefix("http://").split(":", 1)[0]
            retroarch_options.append({"label": f"This Host LAN ({ip_only})", "host": ip_only})
        for peer in ts.get("peers") or []:
            if isinstance(peer, dict) and peer.get("ip"):
                status_tag = "Online" if peer.get("online") else "Offline"
                retroarch_options.append(
                    {
                        "label": f"Tailscale: {peer.get('name')} ({peer.get('ip')} · {status_tag})",
                        "host": str(peer["ip"]),
                    }
                )

        with self._lock:
            viewers = len(self._subscribers)

        return {
            "listen_host": self._listen_host,
            "listen_port": port,
            "viewer_count": viewers,
            "urls": combined_urls,
            "lan_urls": lan_urls,
            "tailscale": ts,
            "host_options": host_options,
            "retroarch_options": retroarch_options,
        }

    def metadata(self, port: int) -> dict[str, object]:
        pine_enabled, pine_slot = read_pcsx2_pine_setting()
        pine_sock = resolve_pine_socket_path(slot=pine_slot)
        ra = dict(inspect_retroarch_setup())
        ra["home"] = str(ra.get("home", ""))
        conn = self.connection_summary(port)
        return {
            "platform": sys.platform,
            "is_android": is_android(),
            "read_only": self._read_only,
            "default_backend": detect_default_backend(),
            "app": {
                "name": "Taito Cab Studio",
                "version": get_app_version(),
                "log_path": str(default_log_path()),
                "launch_agent_enabled": is_launch_agent_enabled(),
            },
            **conn,
            "games": [_game_to_dict(g) for g in GAME_CATALOG],
            "routes": [_route_to_dict(r) for r in ROUTE_CATALOG],
            "train_profiles": [_profile_to_dict(p) for p in TRAIN_PROFILES],
            "jet_profiles": [_profile_to_dict(p) for p in JET_PROFILES],
            "all_profiles": [_profile_to_dict(p) for p in ALL_PROFILES],
            "pine": {
                "enabled": pine_enabled,
                "slot": pine_slot,
                "socket_exists": pine_sock.exists(),
            },
            "retroarch": ra,
        }


_MANIFEST_JSON = json.dumps(
    {
        "name": "Taito Cab Studio",
        "short_name": "Taito Cab",
        "description": "Taito Controller Adapter — Taito Cab Studio Neo-Zen dashboard, live gauges, and telemetry bridge",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0b1015",
        "theme_color": "#0b1015",
        "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"}],
    },
    indent=2,
)

_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
  <defs>
    <linearGradient id="g" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#13222b"/>
      <stop offset="100%" stop-color="#0b1015"/>
    </linearGradient>
    <linearGradient id="a" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#6cc7aa"/>
      <stop offset="100%" stop-color="#66b3e6"/>
    </linearGradient>
  </defs>
  <rect width="128" height="128" rx="28" fill="url(#g)"/>
  <circle cx="64" cy="64" r="42" fill="none" stroke="rgba(255,255,255,0.12)" stroke-width="8"/>
  <path d="M 32 88 A 42 42 0 1 1 96 88" fill="none" stroke="url(#a)" stroke-width="8" stroke-linecap="round"/>
  <circle cx="64" cy="64" r="7" fill="#d9ece5"/>
  <line x1="64" y1="64" x2="88" y2="42" stroke="#6cc7aa" stroke-width="5" stroke-linecap="round"/>
</svg>
"""

_INDEX_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
  <meta name="theme-color" content="#0b1015" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
  <meta name="apple-mobile-web-app-title" content="Taito Cab" />
  <link rel="manifest" href="/manifest.webmanifest" />
  <link rel="icon" type="image/svg+xml" href="/icon.svg" />
  <link rel="apple-touch-icon" href="/icon.svg" />
  <title>Taito Cab Studio — Taito Controller Adapter</title>
  <style>
    :root {
      --bg-0: #080d13;
      --bg-1: #0f1822;
      --card: rgba(20, 29, 40, 0.56);
      --card-border: rgba(255, 255, 255, 0.16);
      --glass-specular: rgba(255, 255, 255, 0.24);
      --sub-surface: rgba(10, 15, 22, 0.54);
      --bubble-bg: rgba(255, 255, 255, 0.085);
      --text: #eef5f3;
      --muted: #98aea9;
      --accent: #68c5a8;
      --accent-2: #64b2df;
      --glow: rgba(104, 197, 168, 0.24);
      --amber: #e6ac56;
      --red: #e36e65;
      --radius: 22px;
      --ease: cubic-bezier(0.22, 1, 0.36, 1);
    }

    body[data-theme="goldengate"] {
      --bg-0: #0b0e14;
      --bg-1: #161820;
      --card: rgba(28, 26, 32, 0.58);
      --card-border: rgba(255, 206, 146, 0.24);
      --glass-specular: rgba(255, 222, 174, 0.30);
      --sub-surface: rgba(14, 14, 19, 0.58);
      --bubble-bg: rgba(246, 184, 108, 0.12);
    }

    body[data-mood="coast"] {
      --accent: #68c5a8;
      --accent-2: #64b2df;
      --glow: rgba(104, 197, 168, 0.24);
    }
    body[data-mood="power"] {
      --accent: #5cd6b5;
      --accent-2: #58b8e8;
      --glow: rgba(92, 214, 181, 0.28);
    }
    body[data-mood="brake"] {
      --accent: #e6ac56;
      --accent-2: #d68b54;
      --glow: rgba(230, 172, 86, 0.24);
    }
    body[data-mood="alert"] {
      --accent: #e36e65;
      --accent-2: #e6955a;
      --glow: rgba(227, 110, 101, 0.30);
    }
    body[data-mood="flight"] {
      --accent: #69b8eb;
      --accent-2: #8a96eb;
      --glow: rgba(105, 184, 235, 0.25);
    }

    * { box-sizing: border-box; }
    html, body {
      margin: 0;
      padding: 0;
      min-height: 100%;
      overflow-x: hidden;
      background: var(--bg-0);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Segoe UI", Roboto, "Noto Sans", sans-serif;
      -webkit-font-smoothing: antialiased;
    }

    body::before, body::after {
      content: "";
      position: fixed;
      inset: 0;
      pointer-events: none;
      transition: opacity 0.9s var(--ease), background 0.9s var(--ease);
      z-index: 0;
    }
    body::before {
      background:
        radial-gradient(60vw 48vh at 14% 10%, var(--glow), transparent 65%),
        radial-gradient(54vw 46vh at 86% 18%, rgba(100, 178, 223, 0.16), transparent 65%),
        radial-gradient(50vw 42vh at 75% 88%, rgba(230, 172, 86, 0.10), transparent 65%),
        linear-gradient(160deg, var(--bg-0) 0%, var(--bg-1) 100%);
    }
    body[data-theme="goldengate"]::before {
      background:
        radial-gradient(58vw 46vh at 14% 8%, rgba(242, 146, 78, 0.24), transparent 62%),
        radial-gradient(56vw 46vh at 86% 16%, rgba(72, 166, 186, 0.20), transparent 62%),
        radial-gradient(54vw 44vh at 50% 92%, var(--glow), transparent 65%),
        linear-gradient(160deg, var(--bg-0) 0%, var(--bg-1) 100%);
    }

    .app {
      position: relative;
      z-index: 1;
      max-width: 1380px;
      margin: 0 auto;
      padding: max(10px, env(safe-area-inset-top)) max(14px, env(safe-area-inset-right)) max(18px, env(safe-area-inset-bottom)) max(14px, env(safe-area-inset-left));
      display: grid;
      gap: 10px;
    }

    .topbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 10px 16px;
      border-radius: var(--radius);
      background: var(--card);
      border: 1px solid var(--card-border);
      backdrop-filter: blur(26px) saturate(175%);
      -webkit-backdrop-filter: blur(26px) saturate(175%);
      transition: border-color 0.6s var(--ease), box-shadow 0.6s var(--ease), background 0.6s var(--ease);
      box-shadow: inset 0 1px 0 var(--glass-specular), 0 16px 38px rgba(0, 0, 0, 0.34);
    }

    .brand {
      display: flex;
      align-items: center;
      gap: 12px;
    }
    .brand-dot {
      width: 12px;
      height: 12px;
      border-radius: 999px;
      background: var(--accent);
      box-shadow: 0 0 14px var(--accent);
      transition: background 0.55s var(--ease), box-shadow 0.55s var(--ease);
    }
    .brand h1 {
      margin: 0;
      font-size: 1.02rem;
      font-weight: 700;
      letter-spacing: -0.01em;
    }
    .brand-sub {
      font-size: 0.78rem;
      color: var(--muted);
    }

    .status-strip {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 7px;
    }
    .pill {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 5px 11px;
      border-radius: 999px;
      font-size: 0.74rem;
      font-weight: 600;
      letter-spacing: 0.02em;
      background: rgba(255, 255, 255, 0.075);
      border: 1px solid rgba(255, 255, 255, 0.16);
      box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.22);
      color: var(--muted);
      transition: all 0.35s var(--ease);
      white-space: nowrap;
    }
    .pill.on {
      color: var(--text);
      border-color: var(--accent);
      background: linear-gradient(180deg, rgba(104, 197, 168, 0.24), rgba(64, 152, 126, 0.16));
      box-shadow: inset 0 1px 0 rgba(210, 255, 240, 0.32), 0 0 16px var(--glow);
    }
    .pill.warn {
      color: #ffe0dc;
      border-color: var(--red);
      background: linear-gradient(180deg, rgba(227, 110, 101, 0.32), rgba(164, 52, 48, 0.22));
      box-shadow: inset 0 1px 0 rgba(255, 200, 196, 0.26);
    }
    body[data-theme="goldengate"] .pill.on {
      border-color: rgba(255, 202, 126, 0.65);
      background: linear-gradient(180deg, rgba(235, 168, 86, 0.26), rgba(176, 112, 42, 0.16));
      color: #ffefd6;
    }

    .grid {
      display: grid;
      grid-template-columns: 1.24fr 0.76fr;
      gap: 12px;
      align-items: start;
    }
    @media (max-width: 960px), (orientation: portrait) and (max-width: 1120px) {
      .grid { grid-template-columns: 1fr; }
    }

    .card {
      background: var(--card);
      border: 1px solid var(--card-border);
      border-radius: var(--radius);
      padding: 13px 15px;
      backdrop-filter: blur(26px) saturate(175%);
      -webkit-backdrop-filter: blur(26px) saturate(175%);
      box-shadow: inset 0 1px 0 var(--glass-specular), 0 14px 36px rgba(0, 0, 0, 0.32);
      transition: border-color 0.6s var(--ease), box-shadow 0.6s var(--ease), background 0.6s var(--ease);
    }

    .card-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 10px;
    }
    .card-title {
      font-size: 0.78rem;
      text-transform: uppercase;
      letter-spacing: 0.14em;
      color: var(--muted);
    }

    /* Gauges */
    .gauges-wrap {
      display: grid;
      grid-template-columns: minmax(220px, 280px) 1fr;
      gap: 18px;
      align-items: center;
    }
    @media (max-width: 640px) {
      .gauges-wrap { grid-template-columns: 1fr; justify-items: center; }
    }

    .dial-box {
      position: relative;
      width: 256px;
      height: 230px;
      display: grid;
      place-items: center;
    }
    .dial-center {
      position: absolute;
      text-align: center;
      margin-top: 20px;
    }
    .speed-num {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 3.1rem;
      font-weight: 700;
      line-height: 1;
      letter-spacing: -0.02em;
      transition: color 0.45s var(--ease);
    }
    .speed-unit {
      font-size: 0.75rem;
      letter-spacing: 0.18em;
      color: var(--muted);
      margin-top: 4px;
    }
    .notch-badge {
      display: inline-block;
      margin-top: 10px;
      padding: 4px 12px;
      border-radius: 999px;
      font-family: ui-monospace, monospace;
      font-size: 0.85rem;
      font-weight: 600;
      background: rgba(255, 255, 255, 0.06);
      border: 1px solid var(--accent);
      color: var(--accent);
      transition: all 0.4s var(--ease);
    }

    .cab-telemetry {
      display: grid;
      gap: 14px;
      width: 100%;
    }
    .atc-row {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 12px;
    }
    .stat-tile {
      padding: 12px 14px;
      border-radius: 14px;
      background: rgba(8, 12, 17, 0.55);
      border: 1px solid rgba(255, 255, 255, 0.07);
    }
    .stat-label {
      font-size: 0.72rem;
      letter-spacing: 0.1em;
      text-transform: uppercase;
      color: var(--muted);
    }
    .stat-val {
      font-family: ui-monospace, monospace;
      font-size: 1.75rem;
      font-weight: 700;
      margin-top: 4px;
      color: var(--accent-2);
      transition: color 0.45s var(--ease);
    }

    .door-lamp {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 12px 14px;
      border-radius: 14px;
      background: rgba(8, 12, 17, 0.55);
      border: 1px solid rgba(255, 255, 255, 0.07);
      transition: all 0.45s var(--ease);
    }
    .door-lamp.closed {
      border-color: rgba(104, 197, 168, 0.55);
      background: rgba(104, 197, 168, 0.12);
      box-shadow: 0 0 22px rgba(104, 197, 168, 0.16);
    }
    .door-bulb {
      width: 14px;
      height: 14px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.12);
      transition: all 0.45s var(--ease);
    }
    .door-lamp.closed .door-bulb {
      background: #77e0be;
      box-shadow: 0 0 14px #77e0be;
    }

    .approach-bar {
      display: grid;
      grid-template-columns: repeat(10, 1fr);
      gap: 6px;
      margin-top: 8px;
    }
    .appr-seg {
      height: 12px;
      border-radius: 4px;
      background: rgba(255, 255, 255, 0.07);
      transition: background 0.28s var(--ease), box-shadow 0.28s var(--ease);
    }
    .appr-seg.lit-low { background: #6cc7aa; box-shadow: 0 0 8px rgba(108, 199, 170, 0.45); }
    .appr-seg.lit-mid { background: #e6ac56; box-shadow: 0 0 8px rgba(230, 172, 86, 0.45); }
    .appr-seg.lit-hi  { background: #e36e65; box-shadow: 0 0 10px rgba(227, 110, 101, 0.55); }

    /* Handle meters */
    .meters-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 14px;
      margin-top: 16px;
    }
    @media (max-width: 600px) {
      .meters-grid { grid-template-columns: 1fr; }
    }
    .meter-box {
      padding: 14px;
      border-radius: 14px;
      background: rgba(8, 12, 17, 0.55);
      border: 1px solid rgba(255, 255, 255, 0.07);
    }
    .meter-head {
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      margin-bottom: 10px;
    }
    .meter-name { font-size: 0.78rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.08em; }
    .meter-val { font-family: ui-monospace, monospace; font-size: 1rem; font-weight: 600; color: var(--text); }
    .seg-row {
      display: flex;
      gap: 4px;
    }
    .seg {
      flex: 1;
      height: 20px;
      border-radius: 4px;
      background: rgba(255, 255, 255, 0.06);
      transition: background 0.2s var(--ease), transform 0.2s var(--ease);
    }
    .seg.on-power { background: #64d2b4; }
    .seg.on-brake { background: #e6ac56; }
    .seg.on-eb    { background: #e36e65; }

    .btn-matrix {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 14px;
    }
    .keycap {
      padding: 6px 11px;
      border-radius: 9px;
      font-family: ui-monospace, monospace;
      font-size: 0.78rem;
      background: rgba(255, 255, 255, 0.04);
      border: 1px solid rgba(255, 255, 255, 0.08);
      color: var(--muted);
      transition: all 0.2s var(--ease);
    }
    .keycap.active {
      color: #091216;
      font-weight: 700;
      background: var(--accent);
      border-color: var(--accent);
      box-shadow: 0 0 14px var(--glow);
    }

    /* Flight reticle */
    .flight-wrap {
      display: none;
      grid-template-columns: 180px 1fr;
      gap: 16px;
      align-items: center;
      margin-top: 14px;
    }
    .flight-wrap.visible { display: grid; }
    .reticle {
      width: 170px;
      height: 170px;
      border-radius: 16px;
      background: rgba(8, 12, 17, 0.65);
      border: 1px solid rgba(255, 255, 255, 0.09);
      position: relative;
    }
    .reticle-dot {
      position: absolute;
      width: 14px;
      height: 14px;
      border-radius: 999px;
      background: var(--accent);
      box-shadow: 0 0 12px var(--accent);
      transform: translate(-50%, -50%);
      transition: left 0.06s linear, top 0.06s linear;
    }

    /* Controls panel */
    .ctrl-group {
      display: grid;
      gap: 9px;
    }
    label.field-label {
      display: block;
      font-size: 0.72rem;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--muted);
      margin-bottom: 4px;
    }
    .seg-tabs {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 4px;
      padding: 3px;
      border-radius: 999px;
      background: var(--sub-surface);
      border: 1px solid rgba(255, 255, 255, 0.12);
      box-shadow: inset 0 1px 2px rgba(0, 0, 0, 0.35);
    }
    .seg-tab {
      border: 0;
      border-radius: 999px;
      padding: 7px 10px;
      background: transparent;
      color: var(--muted);
      font-size: 0.82rem;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.28s var(--ease);
    }
    .seg-tab.active {
      background: rgba(255, 255, 255, 0.16);
      color: #ffffff;
      box-shadow: inset 0 1px 0 var(--glass-specular), 0 2px 10px rgba(0, 0, 0, 0.28);
    }

    select, input[type="text"], input[type="number"] {
      width: 100%;
      padding: 8px 11px;
      border-radius: 13px;
      border: 1px solid rgba(255, 255, 255, 0.14);
      background: var(--sub-surface);
      box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08);
      color: var(--text);
      font-size: 0.86rem;
      outline: none;
      transition: border-color 0.35s var(--ease);
    }
    select:focus, input:focus { border-color: var(--accent); }

    .two-col {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
    }
    @media (max-width: 520px) {
      .two-col { grid-template-columns: 1fr; }
    }
    .profile-meta {
      padding: 9px 12px;
      border-radius: 14px;
      background: var(--bubble-bg);
      border: 1px solid rgba(255, 255, 255, 0.12);
      box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.14);
      font-size: 0.8rem;
      line-height: 1.4;
      color: var(--muted);
    }
    .profile-meta strong { color: var(--text); font-weight: 600; }

    .toggles {
      display: flex;
      flex-wrap: wrap;
      gap: 11px;
      font-size: 0.82rem;
      color: var(--text);
    }
    .toggles label { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }

    .actions {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 2px;
    }
    .btn {
      border: 1px solid rgba(255, 255, 255, 0.20);
      border-radius: 999px;
      padding: 8px 15px;
      font-size: 0.84rem;
      font-weight: 600;
      cursor: pointer;
      color: var(--text);
      background: linear-gradient(180deg, rgba(255, 255, 255, 0.14), rgba(255, 255, 255, 0.05));
      box-shadow: inset 0 1px 0 var(--glass-specular), 0 4px 14px rgba(0, 0, 0, 0.24);
      transition: all 0.28s var(--ease);
    }
    .btn:hover { transform: translateY(-1px); border-color: rgba(255, 255, 255, 0.34); }
    .btn.primary {
      background: linear-gradient(180deg, #7ee5c4, #49b795);
      color: #051d17;
      border-color: rgba(210, 255, 240, 0.65);
      box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.52), 0 8px 22px var(--glow);
    }
    body[data-theme="goldengate"] .btn.primary {
      background: linear-gradient(180deg, #ffbe6e, #d9832f);
      color: #1f1103;
      border-color: rgba(255, 232, 188, 0.7);
    }
    .btn.danger {
      background: linear-gradient(180deg, rgba(235, 114, 106, 0.34), rgba(182, 56, 52, 0.24));
      border-color: rgba(255, 152, 145, 0.5);
      color: #ffe3e0;
    }

    details.drawer {
      border-radius: 12px;
      background: rgba(8, 12, 17, 0.45);
      border: 1px solid rgba(255, 255, 255, 0.07);
      padding: 10px 12px;
    }
    details.drawer summary {
      cursor: pointer;
      font-size: 0.8rem;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      color: var(--muted);
    }
    .diag-log {
      margin-top: 10px;
      font-family: ui-monospace, monospace;
      font-size: 0.76rem;
      white-space: pre-wrap;
      color: #b7cdca;
      max-height: 180px;
      overflow-y: auto;
    }
    .lan-strip {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
      font-size: 0.78rem;
      color: var(--muted);
      margin-top: 6px;
    }
    code.url-chip {
      padding: 4px 9px;
      border-radius: 7px;
      background: rgba(255, 255, 255, 0.06);
      border: 1px solid rgba(255, 255, 255, 0.09);
      color: var(--accent-2);
      font-family: ui-monospace, monospace;
      cursor: pointer;
      transition: all 0.2s var(--ease);
    }
    code.url-chip:hover {
      background: rgba(100, 178, 223, 0.14);
      border-color: var(--accent-2);
    }
    code.url-chip.ts {
      color: var(--accent);
      border-color: rgba(104, 197, 168, 0.25);
    }
    .pill-btn {
      cursor: pointer;
      font-family: inherit;
    }
    .conn-card {
      display: grid;
      gap: 14px;
    }
    .conn-grid {
      display: grid;
      grid-template-columns: 1.05fr 0.95fr;
      gap: 16px;
    }
    @media (max-width: 960px) {
      .conn-grid { grid-template-columns: 1fr; }
    }
    .conn-inline {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }
    .conn-inline > input, .conn-inline > select {
      flex: 1 1 200px;
    }
    .btn.sm {
      padding: 6px 11px;
      font-size: 0.75rem;
      border-radius: 999px;
    }
    .peer-list {
      display: grid;
      gap: 8px;
      max-height: 220px;
      overflow-y: auto;
    }
    .peer-item {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 10px 12px;
      border-radius: 12px;
      background: rgba(8, 12, 17, 0.56);
      border: 1px solid rgba(255, 255, 255, 0.08);
      font-size: 0.82rem;
    }
    .peer-meta {
      display: flex;
      align-items: center;
      gap: 9px;
      min-width: 180px;
    }
    .peer-dot {
      width: 9px;
      height: 9px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.25);
      flex: 0 0 auto;
    }
    .peer-dot.online {
      background: var(--accent);
      box-shadow: 0 0 10px var(--accent);
    }
    .conn-status {
      font-family: ui-monospace, monospace;
      font-size: 0.76rem;
      color: var(--muted);
    }
    .app.view-only .grid { grid-template-columns: 1fr; }
    .app.view-only .ctrl-card,
    .app.view-only .conn-card { display: none; }

    /* Shinkansen lower indicator panel (matching TCPP-20011 panel layout) */
    .subpanel {
      margin-top: 14px;
      padding: 12px;
      border-radius: 14px;
      background: rgba(8, 12, 17, 0.72);
      border: 1px solid rgba(255, 255, 255, 0.08);
      display: grid;
      gap: 10px;
    }
    .subpanel-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .lamp-strip {
      display: grid;
      grid-template-columns: repeat(8, minmax(0, 1fr));
      gap: 6px;
    }
    @media (max-width: 640px) {
      .lamp-strip { grid-template-columns: repeat(4, minmax(0, 1fr)); }
    }
    .lamp-tile {
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      text-align: center;
      min-height: 54px;
      padding: 6px 4px;
      border-radius: 8px;
      background: rgba(255, 255, 255, 0.05);
      border: 1px solid rgba(255, 255, 255, 0.12);
      color: #6b7d80;
      transition: all 0.28s var(--ease);
    }
    .lamp-kanji {
      font-size: 0.74rem;
      font-weight: 700;
      line-height: 1.15;
      letter-spacing: 0.02em;
    }
    .lamp-sub {
      font-size: 0.58rem;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      margin-top: 3px;
      opacity: 0.8;
    }
    .lamp-tile.lit-amber {
      background: rgba(230, 172, 86, 0.24);
      border-color: var(--amber);
      color: #ffe2ad;
      box-shadow: 0 0 14px rgba(230, 172, 86, 0.34);
    }
    .lamp-tile.lit-green {
      background: rgba(104, 197, 168, 0.22);
      border-color: var(--accent);
      color: #ccfaea;
      box-shadow: 0 0 14px rgba(104, 197, 168, 0.32);
    }
    .lamp-tile.lit-red {
      background: rgba(227, 110, 101, 0.28);
      border-color: var(--red);
      color: #ffd5d2;
      box-shadow: 0 0 16px rgba(227, 110, 101, 0.44);
    }
    @keyframes lampPulse {
      0%, 100% { opacity: 1; }
      50% { opacity: 0.42; }
    }
    .lamp-tile.blink-amber {
      background: rgba(230, 172, 86, 0.24);
      border-color: var(--amber);
      color: #ffe2ad;
      box-shadow: 0 0 14px rgba(230, 172, 86, 0.34);
      animation: lampPulse 1.15s ease-in-out infinite;
    }
    .lamp-tile.blink-red {
      background: rgba(227, 110, 101, 0.30);
      border-color: var(--red);
      color: #ffd5d2;
      box-shadow: 0 0 18px rgba(227, 110, 101, 0.5);
      animation: lampPulse 0.72s ease-in-out infinite;
    }
    .unit-bar {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 6px;
      padding: 8px 10px;
      border-radius: 10px;
      background: rgba(14, 21, 28, 0.85);
      border: 1px solid rgba(255, 255, 255, 0.08);
      position: relative;
    }
    .unit-group {
      display: grid;
      gap: 4px;
      position: relative;
    }
    .unit-hdr {
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 0.66rem;
      font-family: ui-monospace, monospace;
      color: var(--muted);
    }
    .unit-badge {
      padding: 1px 5px;
      border-radius: 4px;
      background: rgba(255, 255, 255, 0.08);
      color: var(--text);
      font-weight: 700;
    }
    .car-cells {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 3px;
    }
    .car-cell {
      height: 16px;
      border-radius: 4px;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 0.6rem;
      font-family: ui-monospace, monospace;
      background: rgba(255, 255, 255, 0.06);
      color: #6b7d80;
      border: 1px solid rgba(255, 255, 255, 0.08);
      transition: all 0.2s var(--ease);
    }
    .car-cell.on-power {
      background: rgba(100, 210, 180, 0.85);
      border-color: #7ee3c7;
      color: #091317;
      font-weight: 700;
      box-shadow: 0 0 8px rgba(100, 210, 180, 0.35);
    }
    .car-cell.on-brake {
      background: rgba(230, 172, 86, 0.85);
      border-color: #f3c478;
      color: #161006;
      font-weight: 700;
      box-shadow: 0 0 8px rgba(230, 172, 86, 0.35);
    }
    .car-cell.on-eb {
      background: rgba(227, 110, 101, 0.92);
      border-color: #ff9891;
      color: #1c0807;
      font-weight: 700;
      box-shadow: 0 0 10px rgba(227, 110, 101, 0.5);
    }
    .diamond-row {
      display: flex;
      justify-content: space-around;
      font-size: 0.68rem;
      color: #4f6064;
      letter-spacing: 0.14em;
    }
    .diamond-dot.lit {
      color: var(--accent);
      text-shadow: 0 0 8px var(--glow);
    }

    /* Interactive Controller Mock Deck (Compact Realistic TCPP-20011) */
    .deck-wrap {
      margin-top: 6px;
      padding: 9px 11px;
      border-radius: 18px;
      background: var(--sub-surface);
      border: 1px solid rgba(255, 255, 255, 0.12);
      box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.14);
    }
    .deck-svg {
      display: block;
      width: 100%;
      max-width: 550px;
      max-height: 238px;
      height: auto;
      margin: 4px auto 0;
      user-select: none;
      filter: drop-shadow(0 10px 22px rgba(0, 0, 0, 0.44));
    }
    @media (max-width: 640px), (orientation: portrait) {
      .deck-svg { max-width: 100%; max-height: 260px; }
    }
    .deck-handle { transition: transform 0.11s ease-out; }
    .deck-key rect, .deck-key polygon, .deck-key circle {
      transition: fill 0.12s ease, stroke 0.12s ease, filter 0.12s ease;
    }
    .deck-key text {
      transition: fill 0.12s ease;
      pointer-events: none;
    }
    .deck-key.active rect,
    .deck-key.active polygon,
    .deck-key.active circle {
      fill: var(--accent);
      stroke: #e6fff8;
      filter: drop-shadow(0 0 6px rgba(104, 197, 168, 0.75));
    }
    .deck-key.active text {
      fill: #071317;
      font-weight: 800;
    }
    .deck-pedal { transition: transform 0.1s ease, filter 0.12s ease; }
    .deck-pedal.active {
      transform: translateY(3px);
      filter: drop-shadow(0 0 8px rgba(104, 197, 168, 0.75));
    }
    .deck-pedal.active rect.pedal-face {
      fill: var(--accent);
      stroke: #e6fff8;
    }
    .svg-lamp rect { transition: fill 0.2s, stroke 0.2s; }
    .svg-lamp text { pointer-events: none; transition: fill 0.2s; }
    .svg-lamp.lit-amber rect { fill: rgba(230, 172, 86, 0.34); stroke: #e6ac56; }
    .svg-lamp.lit-amber text { fill: #ffe2ad; font-weight: 700; }
    .svg-lamp.lit-green rect { fill: rgba(104, 197, 168, 0.32); stroke: #68c5a8; }
    .svg-lamp.lit-green text { fill: #ccfaea; font-weight: 700; }
    .svg-lamp.lit-red rect { fill: rgba(227, 110, 101, 0.38); stroke: #e36e65; }
    .svg-lamp.lit-red text { fill: #ffd5d2; font-weight: 700; }
    .svg-lamp.blink-amber { animation: lampPulse 1.15s ease-in-out infinite; }
    .svg-lamp.blink-amber rect { fill: rgba(230, 172, 86, 0.34); stroke: #e6ac56; }
    .svg-lamp.blink-amber text { fill: #ffe2ad; font-weight: 700; }
    .svg-lamp.blink-red { animation: lampPulse 0.72s ease-in-out infinite; }
    .svg-lamp.blink-red rect { fill: rgba(227, 110, 101, 0.42); stroke: #e36e65; }
    .svg-lamp.blink-red text { fill: #ffd5d2; font-weight: 700; }
    .svg-dia { fill: #4f6064; font-size: 6px; font-family: ui-monospace, monospace; }
    .svg-dia.lit { fill: var(--accent); }

    /* Spatial button clusters matching controller layout */
    .btn-spatial {
      display: grid;
      grid-template-columns: auto auto auto;
      justify-content: center;
      align-items: center;
      gap: 20px;
      margin-top: 14px;
      padding: 10px 12px;
      border-radius: 12px;
      background: rgba(8, 12, 17, 0.45);
      border: 1px solid rgba(255, 255, 255, 0.06);
    }
    @media (max-width: 600px) {
      .btn-spatial { grid-template-columns: 1fr; justify-items: center; gap: 12px; }
    }
    .cluster-cross {
      display: grid;
      grid-template-columns: repeat(3, 40px);
      grid-template-rows: repeat(3, 30px);
      gap: 4px;
      align-items: center;
      justify-items: center;
    }
    .cluster-cross .pos-up    { grid-column: 2; grid-row: 1; }
    .cluster-cross .pos-left  { grid-column: 1; grid-row: 2; }
    .cluster-cross .pos-ctr   { grid-column: 2; grid-row: 2; width: 10px; height: 10px; border-radius: 50%; background: rgba(255,255,255,0.12); }
    .cluster-cross .pos-right { grid-column: 3; grid-row: 2; }
    .cluster-cross .pos-down  { grid-column: 2; grid-row: 3; }
    .cluster-sys {
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 8px;
    }
    .cluster-sys-row {
      display: flex;
      gap: 8px;
    }
    .cluster-diamond {
      display: grid;
      grid-template-columns: repeat(3, 38px);
      grid-template-rows: repeat(3, 30px);
      gap: 4px;
      align-items: center;
      justify-items: center;
    }
    .cluster-diamond .pos-d { grid-column: 2; grid-row: 1; }
    .cluster-diamond .pos-a { grid-column: 1; grid-row: 2; }
    .cluster-diamond .pos-c { grid-column: 3; grid-row: 2; }
    .cluster-diamond .pos-b { grid-column: 2; grid-row: 3; }

    /* Per-Route Passenger Occupancy Indicator */
    .pax-card {
      margin-top: 12px;
      padding: 12px 14px;
      border-radius: 14px;
      background: rgba(8, 12, 17, 0.62);
      border: 1px solid rgba(255, 255, 255, 0.08);
      display: grid;
      gap: 9px;
    }
    .pax-top {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }
    .pax-route-row {
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 10px;
      align-items: center;
    }
    @media (max-width: 600px) {
      .pax-route-row { grid-template-columns: 1fr; }
    }
    .pax-count {
      font-family: ui-monospace, monospace;
      font-size: 1.05rem;
      font-weight: 700;
      color: var(--text);
    }
    .pax-bar {
      display: grid;
      grid-template-columns: repeat(10, 1fr);
      gap: 4px;
    }
    .pax-seg {
      height: 10px;
      border-radius: 3px;
      background: rgba(255, 255, 255, 0.07);
      transition: background 0.25s var(--ease);
    }
    .pax-seg.light    { background: #64d2b4; }
    .pax-seg.moderate { background: #66b3e6; }
    .pax-seg.busy     { background: #e6ac56; }
    .pax-seg.crush    { background: #e36e65; }
    .pax-actions {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      font-size: 0.76rem;
      color: var(--muted);
    }
    .pax-btns {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }
    .view-only .pax-controls { display: none; }

    /* Live English Translation Panel (macOS Frosted Speech Bubbles) */
    .trans-card {
      margin-top: 10px;
      padding: 10px 12px;
      border-radius: 18px;
      background: var(--sub-surface);
      border: 1px solid var(--card-border);
      box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.14);
      display: grid;
      gap: 7px;
    }
    .trans-output {
      min-height: 46px;
      max-height: 136px;
      overflow-y: auto;
      padding: 9px 12px;
      border-radius: 16px 16px 16px 5px;
      background: var(--bubble-bg);
      border: 1px solid rgba(255, 255, 255, 0.15);
      box-shadow: inset 0 1px 0 var(--glass-specular);
      font-size: 0.88rem;
      line-height: 1.4;
      color: #f1faf8;
    }
    .trans-line {
      padding: 3px 0;
      border-bottom: 1px dashed rgba(255, 255, 255, 0.08);
    }
    .trans-line:last-child { border-bottom: none; }
    .trans-en { font-weight: 600; color: #f6fcfb; }
    .trans-jp { font-size: 0.72rem; color: var(--muted); font-family: ui-monospace, monospace; margin-top: 1px; }
    .view-only .trans-controls { display: none; }

    /* Interactive Route Diagram & Live Map */
    .map-card {
      margin-top: 10px;
      padding: 10px 12px;
      border-radius: 18px;
      background: var(--sub-surface);
      border: 1px solid var(--card-border);
      box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.14);
      display: grid;
      gap: 7px;
    }
    .map-toolbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
    }
    .map-zoom-controls {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      flex-wrap: wrap;
    }
    .map-viewport {
      position: relative;
      height: 248px;
      border-radius: 15px;
      background: radial-gradient(circle at 50% 45%, rgba(22, 34, 46, 0.92), rgba(7, 11, 16, 0.98));
      border: 1px solid rgba(255, 255, 255, 0.14);
      overflow: hidden;
      cursor: grab;
      touch-action: none;
      user-select: none;
    }
    @media (max-width: 960px), (orientation: portrait) {
      .map-viewport { height: clamp(235px, 34vh, 360px); }
    }
    .map-viewport.dragging { cursor: grabbing; }
    .map-svg {
      display: block;
      width: 100%;
      height: 100%;
    }
    .map-station { cursor: pointer; }
    .map-station circle { transition: r 0.16s ease, fill 0.16s ease; }
    .map-station:hover circle { filter: drop-shadow(0 0 5px rgba(255,255,255,0.65)); }
    @keyframes trainPing {
      0%, 100% { r: 10; opacity: 0.55; }
      50% { r: 17; opacity: 0.12; }
    }
    .map-train-pulse { animation: trainPing 1.6s ease-in-out infinite; }
    .map-foot {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      font-size: 0.76rem;
      color: var(--muted);
    }
    .map-ahead-legend {
      position: absolute;
      left: 8px;
      right: 8px;
      bottom: 8px;
      display: flex;
      justify-content: space-between;
      align-items: flex-end;
      gap: 8px;
      flex-wrap: wrap;
      pointer-events: none;
    }
    .map-top-legend {
      position: absolute;
      left: 8px;
      right: 8px;
      top: 8px;
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 8px;
      flex-wrap: wrap;
      pointer-events: none;
    }
    .map-hud-pill {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 5px 10px;
      border-radius: 14px;
      background: rgba(16, 24, 34, 0.72);
      border: 1px solid rgba(255, 255, 255, 0.18);
      box-shadow: inset 0 1px 0 var(--glass-specular), 0 6px 18px rgba(0, 0, 0, 0.35);
      backdrop-filter: blur(18px) saturate(165%);
      -webkit-backdrop-filter: blur(18px) saturate(165%);
      font-family: ui-monospace, monospace;
      font-size: 0.71rem;
      font-weight: 700;
      color: #e6f2ef;
      letter-spacing: 0.02em;
    }
    .map-hud-pill.uphill   { border-color: rgba(230, 172, 86, 0.65); color: #ffe2ad; }
    .map-hud-pill.downhill { border-color: rgba(102, 179, 230, 0.65); color: #c7ebff; }
    .map-hud-pill.curve    { border-color: rgba(104, 197, 168, 0.55); color: #ccf7ea; }
    .map-hud-pill.approach { border-color: rgba(230, 172, 86, 0.72); color: #ffe2ad; }
    .map-hud-pill.overspeed {
      border-color: rgba(227, 110, 101, 0.9);
      background: rgba(65, 16, 14, 0.9);
      color: #ffd5d2;
      animation: lampPulse 0.75s ease-in-out infinite;
    }
    .map-hud-sub {
      font-size: 0.62rem;
      font-weight: 600;
      color: var(--muted);
      text-transform: uppercase;
      display: block;
      line-height: 1.05;
    }
  </style>
</head>
<body data-mood="coast">
  <div class="app">
    <header class="topbar">
      <div class="brand">
        <div class="brand-dot" id="statusDot"></div>
        <div>
          <h1>Taito Cab Studio <span style="font-size:0.74rem;font-weight:500;color:var(--muted);letter-spacing:0.06em">· Taito Controller Adapter</span></h1>
          <div class="brand-sub" id="gameBanner">Standby — Select controller &amp; game profile</div>
        </div>
      </div>
      <div class="status-strip">
        <span class="pill" id="bridgePill">Bridge Idle</span>
        <span class="pill" id="emuPill">Emulator: Scanning</span>
        <span class="pill" id="backendPill">Backend: auto</span>
        <span class="pill" id="pinePill">PCSX2 PINE: —</span>
        <span class="pill" id="tailscalePill">Tailscale: Checking</span>
        <button class="pill pill-btn" id="btnThemeToggle" type="button" title="Toggle between macOS Liquid Glass and Golden Gate themes">Theme: Liquid Glass</button>
        <button class="pill pill-btn" id="btnCheckUpdates" type="button" title="Check GitHub Releases for app updates">Updates</button>
        <button class="pill pill-btn" id="btnViewMode" type="button" title="Toggle full-width cockpit viewer">Cockpit View</button>
        <button class="pill pill-btn warn" id="btnQuitApp" type="button" title="Cleanly stop controller bridge and shut down app">Quit App</button>
      </div>
    </header>

    <div class="grid">
      <!-- Left: Unified Controller Deck, Route Load & Live Translator -->
      <section class="card">
        <div class="card-head">
          <span class="card-title">Cab Console &amp; Telemetry</span>
          <span class="pill" id="controllerPill">Shinkansen TCPP-20011</span>
        </div>

        <!-- Interactive Physical Shinkansen Controller (Single Source of Truth for Gauges, Lamps, Handles & Buttons) -->
        <div class="deck-wrap" id="shinkansenDeckWrap" style="margin-top:0">
          <div class="subpanel-head" style="flex-wrap:wrap;gap:8px">
            <span class="stat-label" id="masterNotchBadge">N (0x12) · Rel (0x1c)</span>
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <span class="pill" id="rumbleLeftPill" title="Left Handle Rumble">Rumble L</span>
              <span class="pill" id="rumbleRightPill" title="Right Handle Rumble">Rumble R</span>
              <button class="pill pill-btn" id="btnLampTest" type="button" title="Preview all controller indicators">Lamp Test</button>
            </div>
          </div>
          <svg class="deck-svg" id="shinkansenMockSvg" viewBox="0 0 640 286" aria-label="Taito Shinkansen Controller Physical Layout">
            <defs>
              <linearGradient id="deckBodyGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#6b8ec6" />
                <stop offset="52%" stop-color="#4e70a8" />
                <stop offset="100%" stop-color="#385485" />
              </linearGradient>
              <linearGradient id="deckLipGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#334c7d" />
                <stop offset="100%" stop-color="#1e2f52" />
              </linearGradient>
              <linearGradient id="bezelGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#2c313a" />
                <stop offset="100%" stop-color="#181c23" />
              </linearGradient>
              <radialGradient id="watchGoldGrad" cx="42%" cy="35%" r="60%">
                <stop offset="0%" stop-color="#f7df94" />
                <stop offset="55%" stop-color="#cfa247" />
                <stop offset="100%" stop-color="#7c5b1e" />
              </radialGradient>
              <linearGradient id="gripRubberGrad" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#363c46" />
                <stop offset="48%" stop-color="#1c2026" />
                <stop offset="100%" stop-color="#0d1014" />
              </linearGradient>
            </defs>

            <!-- Horn Foot Pedal (tucked neatly beneath left brake gate) -->
            <g class="deck-pedal" id="mockPedal" transform="translate(0, -88)">
              <rect x="46" y="330" width="76" height="32" rx="7" fill="#2c446c" stroke="#5c7fb8" stroke-width="1.3" />
              <rect class="pedal-face" x="54" y="335" width="60" height="21" rx="4.5" fill="#4669a3" stroke="#85a7de" stroke-width="1" />
              <line x1="60" y1="341" x2="108" y2="341" stroke="rgba(255,255,255,0.22)" stroke-width="1.4" />
              <line x1="60" y1="346" x2="108" y2="346" stroke="rgba(255,255,255,0.22)" stroke-width="1.4" />
              <line x1="60" y1="351" x2="108" y2="351" stroke="rgba(255,255,255,0.22)" stroke-width="1.4" />
              <text x="84" y="368" text-anchor="middle" font-size="7.5" fill="#9fb2ae" font-family="ui-monospace, monospace">HORN PEDAL</text>
            </g>

            <!-- Upper Molded Blue Rim & Charcoal Telemetry Hood -->
            <rect x="34" y="4" width="572" height="106" rx="16" fill="url(#deckBodyGrad)" stroke="#8ab0e6" stroke-width="1.3" />
            <rect x="42" y="9" width="556" height="96" rx="12" fill="url(#bezelGrad)" stroke="#12151b" stroke-width="1.5" />

            <!-- Brass Shinkansen Pocket Watch Well (Upper Left) -->
            <g transform="translate(96, 57)">
              <circle cx="0" cy="0" r="34" fill="#0d1016" stroke="#363e4b" stroke-width="2" />
              <circle cx="0" cy="0" r="24" fill="url(#watchGoldGrad)" stroke="#f6dfa0" stroke-width="1.2" />
              <circle cx="0" cy="0" r="19" fill="none" stroke="rgba(60,40,10,0.45)" stroke-width="1" />
              <rect x="-4" y="-29" width="8" height="6" rx="2" fill="#cfa247" stroke="#f7df94" stroke-width="0.7" />
              <text x="0" y="2.5" text-anchor="middle" font-size="6" font-weight="800" fill="#3a280a" font-family="serif">SHINKANSEN</text>
            </g>

            <!-- Glossy Smoked Glass Telemetry Display -->
            <rect x="142" y="13" width="358" height="88" rx="7" fill="#06090d" stroke="#3b4657" stroke-width="1.4" />
            <path d="M 156 44 Q 208 24 272 22 L 486 22" fill="none" stroke="rgba(255,255,255,0.16)" stroke-width="1" />
            <g id="mockSpeedBars"></g>
            <!-- ATC Ring + Value -->
            <circle cx="198" cy="52" r="15.5" fill="#0b1117" stroke="#2c3a47" stroke-width="2.2" id="mockAtcRing" />
            <text x="198" y="55.5" text-anchor="middle" font-size="10.5" font-weight="800" fill="#68c5a8" font-family="ui-monospace, monospace" id="mockAtcTxt">---</text>
            <text x="172" y="55" text-anchor="middle" font-size="6.5" fill="#8ea19d" font-family="ui-monospace, monospace">ATC</text>
            <!-- 10-LED Limit Approach Bar -->
            <g id="mockApprBars"></g>
            <!-- Speed Digital Readout -->
            <text x="366" y="61" text-anchor="end" font-size="22" font-weight="800" fill="#e36e65" font-family="ui-monospace, monospace" id="mockSpdTxt">000</text>
            <text x="372" y="61" text-anchor="start" font-size="8.5" fill="#9fb2ae" font-family="ui-monospace, monospace">km/h</text>

            <!-- 8 Fault & Cab Indicator Lamps (Compact Console Strip) -->
            <g id="mockMiniLamps">
              <g class="svg-lamp" id="lamp-kiki_kaihou"><rect x="150" y="68" width="41" height="14" rx="2.2" fill="rgba(255,255,255,0.06)" stroke="rgba(255,255,255,0.16)" stroke-width="0.7" /><text x="170.5" y="74.5" text-anchor="middle" font-size="5.6" fill="#9fb2ae" font-family="sans-serif">機器開放</text><text x="170.5" y="80" text-anchor="middle" font-size="4.4" fill="#708480" font-family="ui-monospace, monospace">CUTOUT</text></g>
              <g class="svg-lamp" id="lamp-junbi_miryou"><rect x="193" y="68" width="41" height="14" rx="2.2" fill="rgba(255,255,255,0.06)" stroke="rgba(255,255,255,0.16)" stroke-width="0.7" /><text x="213.5" y="74.5" text-anchor="middle" font-size="5.6" fill="#9fb2ae" font-family="sans-serif">準備未了</text><text x="213.5" y="80" text-anchor="middle" font-size="4.4" fill="#708480" font-family="ui-monospace, monospace">NOT RDY</text></g>
              <g class="svg-lamp" id="lamp-daisha"><rect x="236" y="68" width="41" height="14" rx="2.2" fill="rgba(255,255,255,0.06)" stroke="rgba(255,255,255,0.16)" stroke-width="0.7" /><text x="256.5" y="74.5" text-anchor="middle" font-size="5.6" fill="#9fb2ae" font-family="sans-serif">台車</text><text x="256.5" y="80" text-anchor="middle" font-size="4.4" fill="#708480" font-family="ui-monospace, monospace">BOGIE</text></g>
              <g class="svg-lamp" id="lamp-atc"><rect x="279" y="68" width="41" height="14" rx="2.2" fill="rgba(255,255,255,0.06)" stroke="rgba(255,255,255,0.16)" stroke-width="0.7" /><text x="299.5" y="74.5" text-anchor="middle" font-size="5.6" fill="#9fb2ae" font-family="ui-monospace, monospace">ATC</text><text x="299.5" y="80" text-anchor="middle" font-size="4.4" fill="#708480" font-family="ui-monospace, monospace">SIGNAL</text></g>
              <g class="svg-lamp" id="lamp-vcb"><rect x="322" y="68" width="41" height="14" rx="2.2" fill="rgba(255,255,255,0.06)" stroke="rgba(255,255,255,0.16)" stroke-width="0.7" /><text x="342.5" y="74.5" text-anchor="middle" font-size="5.6" fill="#9fb2ae" font-family="ui-monospace, monospace">VCB</text><text x="342.5" y="80" text-anchor="middle" font-size="4.4" fill="#708480" font-family="ui-monospace, monospace">BREAKER</text></g>
              <g class="svg-lamp" id="lamp-denki_kiki"><rect x="365" y="68" width="41" height="14" rx="2.2" fill="rgba(255,255,255,0.06)" stroke="rgba(255,255,255,0.16)" stroke-width="0.7" /><text x="385.5" y="74.5" text-anchor="middle" font-size="5.6" fill="#9fb2ae" font-family="sans-serif">電気機器</text><text x="385.5" y="80" text-anchor="middle" font-size="4.4" fill="#708480" font-family="ui-monospace, monospace">ELEC EQ</text></g>
              <g class="svg-lamp" id="lamp-densei_shikkou"><rect x="408" y="68" width="41" height="14" rx="2.2" fill="rgba(255,255,255,0.06)" stroke="rgba(255,255,255,0.16)" stroke-width="0.7" /><text x="428.5" y="74.5" text-anchor="middle" font-size="5.6" fill="#9fb2ae" font-family="sans-serif">電制失効</text><text x="428.5" y="80" text-anchor="middle" font-size="4.4" fill="#708480" font-family="ui-monospace, monospace">REGEN</text></g>
              <g class="svg-lamp" id="lamp-kinkyuu_brake"><rect x="451" y="68" width="41" height="14" rx="2.2" fill="rgba(255,255,255,0.06)" stroke="rgba(255,255,255,0.16)" stroke-width="0.7" /><text x="471.5" y="74.5" text-anchor="middle" font-size="5.4" fill="#9fb2ae" font-family="sans-serif">緊急ブレーキ</text><text x="471.5" y="80" text-anchor="middle" font-size="4.4" fill="#708480" font-family="ui-monospace, monospace">EMERG</text></g>
            </g>

            <!-- 16-Car Formation Bar (1U-4U) & Diamonds -->
            <g id="unitBar"></g>
            <text class="svg-dia" id="dia-0" x="234" y="99" text-anchor="middle">◆ 1U–2U</text>
            <text class="svg-dia" id="dia-1" x="408" y="99" text-anchor="middle">◆ 3U–4U</text>

            <!-- Door Interlock Plaque & Frosted Dome Lamp (戸じめ) -->
            <rect x="520" y="25" width="54" height="19" rx="4" fill="#10151b" stroke="#475569" stroke-width="1" />
            <text x="547" y="38" text-anchor="middle" font-size="10" font-weight="700" fill="#d9e3e0" font-family="sans-serif">戸じめ</text>
            <circle cx="547" cy="70" r="16.5" fill="#1b222c" stroke="#626f82" stroke-width="2" id="mockDoorOrb" />

            <!-- Lower Blue Shinkansen Control Deck + Sculpted Navy Front Palm Lip -->
            <path d="M 26 110 L 614 110 L 614 242 Q 614 256 596 256 L 478 256 Q 454 238 422 238 L 218 238 Q 186 238 162 256 L 44 256 Q 26 256 26 242 Z" fill="url(#deckBodyGrad)" stroke="#8ab0e6" stroke-width="1.3" />
            <path d="M 27 232 Q 162 232 184 219 L 456 219 Q 478 232 613 232 L 613 242 Q 613 256 596 256 L 478 256 Q 454 238 422 238 L 218 238 Q 186 238 162 256 L 44 256 Q 27 256 27 242 Z" fill="url(#deckLipGrad)" />
            <text x="128" y="218" font-size="11" font-weight="900" letter-spacing="1.5" fill="rgba(240,246,255,0.85)" font-family="sans-serif">TAITO</text>
            <text x="462" y="130" font-size="9.5" font-weight="800" fill="rgba(240,246,255,0.88)" font-family="sans-serif">電車でGO! 新幹線</text>

            <!-- Left Slot: Brake Handle (EB at Top .. Release at Bottom) -->
            <rect x="60" y="122" width="22" height="100" rx="5" fill="#131c2e" stroke="#2c446c" stroke-width="1.3" />
            <rect x="66" y="127" width="10" height="90" rx="3" fill="#06090f" />
            <rect x="66" y="127" width="10" height="11" rx="2" fill="rgba(227,110,101,0.65)" />
            <text x="71" y="119" text-anchor="middle" font-size="7.5" font-weight="700" fill="#fca5a5" font-family="ui-monospace, monospace">EB</text>
            <text x="89" y="216" text-anchor="start" font-size="7" font-weight="700" fill="#cbd5e1" font-family="ui-monospace, monospace">切/Rel</text>
            <text x="71" y="233" text-anchor="middle" font-size="8" font-weight="700" fill="#e6ac56" font-family="ui-monospace, monospace" id="mockBrakeBadge">Rel</text>
            <g class="deck-handle" id="mockBrakeGrip">
              <path d="M 68 131 L 52 131 Q 44 131 44 135 L 68 135 Z" fill="#14181f" />
              <rect x="16" y="124" width="46" height="19" rx="6.5" fill="url(#gripRubberGrad)" stroke="#626d7f" stroke-width="1.2" />
              <rect x="22" y="128" width="22" height="4" rx="2" fill="rgba(255,255,255,0.13)" />
            </g>

            <!-- Left-Center: Physical Cross D-Pad -->
            <g transform="translate(182, 174)">
              <circle cx="0" cy="0" r="31" fill="rgba(13,20,33,0.30)" />
              <circle cx="0" cy="0" r="6" fill="#3a4c6e" />
              <g class="deck-key" id="mockDpadUp">
                <polygon points="0,-26 -10,-10 10,-10" fill="#5b687d" stroke="#aab7cc" stroke-width="0.9" />
                <text x="0" y="-13" text-anchor="middle" font-size="7" fill="#eef4ff">▲</text>
              </g>
              <g class="deck-key" id="mockDpadDown">
                <polygon points="0,26 -10,10 10,10" fill="#5b687d" stroke="#aab7cc" stroke-width="0.9" />
                <text x="0" y="19" text-anchor="middle" font-size="7" fill="#eef4ff">▼</text>
              </g>
              <g class="deck-key" id="mockDpadLeft">
                <polygon points="-26,0 -10,-10 -10,10" fill="#5b687d" stroke="#aab7cc" stroke-width="0.9" />
                <text x="-16" y="2.5" text-anchor="middle" font-size="7" fill="#eef4ff">◀</text>
              </g>
              <g class="deck-key" id="mockDpadRight">
                <polygon points="26,0 10,-10 10,10" fill="#5b687d" stroke="#aab7cc" stroke-width="0.9" />
                <text x="16" y="2.5" text-anchor="middle" font-size="7" fill="#eef4ff">▶</text>
              </g>
            </g>

            <!-- Upper-Center: SELECT & START -->
            <g class="deck-key" id="mockBtnSelect">
              <rect x="256" y="138" width="42" height="13" rx="6" fill="#5b687d" stroke="#b2bfd4" stroke-width="0.9" />
              <text x="277" y="132" text-anchor="middle" font-size="7.2" font-weight="700" fill="#dce8ff" font-family="ui-monospace, monospace">SELECT</text>
            </g>
            <g class="deck-key" id="mockBtnStart">
              <rect x="330" y="138" width="42" height="13" rx="6" fill="#5b687d" stroke="#b2bfd4" stroke-width="0.9" />
              <text x="351" y="132" text-anchor="middle" font-size="7.2" font-weight="700" fill="#dce8ff" font-family="ui-monospace, monospace">START</text>
            </g>

            <!-- Right-Center: Physical D / A / B / C Diamond -->
            <g transform="translate(420, 174)">
              <circle cx="0" cy="0" r="42" fill="rgba(13,20,33,0.26)" />
              <g class="deck-key" id="mockBtnD">
                <circle cx="0" cy="-25" r="12" fill="#5e6b7f" stroke="#b9c6db" stroke-width="1.2" />
                <text x="0" y="-21" text-anchor="middle" font-size="10.5" font-weight="800" fill="#ffffff" font-family="ui-monospace, monospace">D</text>
              </g>
              <g class="deck-key" id="mockBtnA">
                <circle cx="-27" cy="0" r="12" fill="#5e6b7f" stroke="#b9c6db" stroke-width="1.2" />
                <text x="-27" y="4" text-anchor="middle" font-size="10.5" font-weight="800" fill="#ffffff" font-family="ui-monospace, monospace">A</text>
              </g>
              <g class="deck-key" id="mockBtnC">
                <circle cx="27" cy="0" r="12" fill="#5e6b7f" stroke="#b9c6db" stroke-width="1.2" />
                <text x="27" y="4" text-anchor="middle" font-size="10.5" font-weight="800" fill="#ffffff" font-family="ui-monospace, monospace">C</text>
              </g>
              <g class="deck-key" id="mockBtnB">
                <circle cx="0" cy="25" r="12" fill="#5e6b7f" stroke="#b9c6db" stroke-width="1.2" />
                <text x="0" y="29" text-anchor="middle" font-size="10.5" font-weight="800" fill="#ffffff" font-family="ui-monospace, monospace">B</text>
              </g>
            </g>

            <!-- Right Slot: Power Handle (Neutral N at Top .. P13 Full Power at Bottom) -->
            <rect x="558" y="122" width="22" height="100" rx="5" fill="#131c2e" stroke="#2c446c" stroke-width="1.3" />
            <rect x="564" y="127" width="10" height="90" rx="3" fill="#06090f" />
            <text x="569" y="119" text-anchor="middle" font-size="7.5" font-weight="700" fill="#dce8ff" font-family="ui-monospace, monospace">N/切</text>
            <text x="549" y="216" text-anchor="end" font-size="7" font-weight="700" fill="#94f0d6" font-family="ui-monospace, monospace">P13</text>
            <text x="569" y="233" text-anchor="middle" font-size="8" font-weight="700" fill="#64d2b4" font-family="ui-monospace, monospace" id="mockPowerBadge">N</text>
            <g class="deck-handle" id="mockPowerGrip">
              <path d="M 568 131 L 584 131 Q 592 131 592 135 L 568 135 Z" fill="#14181f" />
              <rect x="572" y="124" width="48" height="19" rx="6.5" fill="url(#gripRubberGrad)" stroke="#626d7f" stroke-width="1.2" />
              <rect x="590" y="128" width="22" height="4" rx="2" fill="rgba(255,255,255,0.13)" />
            </g>
          </svg>
        </div>

        <!-- Flight Yoke & Throttle (shown only in Jet de Go! mode) -->
        <div class="flight-wrap" id="flightMeters">
          <div class="reticle">
            <div style="position:absolute;left:50%;top:0;bottom:0;width:1px;background:rgba(255,255,255,0.08)"></div>
            <div style="position:absolute;top:50%;left:0;right:0;height:1px;background:rgba(255,255,255,0.08)"></div>
            <div class="reticle-dot" id="yokeDot" style="left:50%;top:50%"></div>
          </div>
          <div class="meter-box">
            <div class="meter-head">
              <span class="meter-name">Thrust Lever</span>
              <span class="meter-val" id="thrustLabel">0%</span>
            </div>
            <div class="seg-row" id="thrustMeter"></div>
            <div style="margin-top:10px;font-size:0.82rem;color:var(--muted)" id="yokeCoords">Roll: 0.00 | Pitch: 0.00</div>
          </div>
        </div>
        <div class="btn-spatial" id="buttonMatrix" style="display:none"></div>

        <!-- Interactive Live Railway Route Diagram & Position Map -->
        <div class="map-card" id="routeMapCard">
          <div class="map-toolbar">
            <div>
              <div class="stat-label" id="mapTitle">Route Diagram &amp; Live Location</div>
              <div style="font-size:0.84rem;font-weight:600;margin-top:2px" id="mapStatusText">Standby · Select a train route</div>
            </div>
            <div class="map-zoom-controls">
              <span class="pill" id="mapLineBadge">—</span>
              <button class="btn sm" type="button" id="btnMapZoomOut" title="Zoom Out (-)">−</button>
              <span class="pill" id="mapZoomLabel">1.0x</span>
              <button class="btn sm" type="button" id="btnMapZoomIn" title="Zoom In (+)">+</button>
              <button class="btn sm" type="button" id="btnMapReset" title="Reset to broad full-route view">Fit Map</button>
              <button class="btn sm on" type="button" id="btnMapFollow" title="Follow active train when zoomed in">Follow</button>
            </div>
          </div>
          <div class="map-viewport" id="routeMapViewport">
            <svg class="map-svg" id="routeMapSvg" viewBox="0 0 1000 360" preserveAspectRatio="xMidYMid meet" aria-label="Live Railway Route Diagram">
              <defs>
                <pattern id="mapGrid" width="50" height="50" patternUnits="userSpaceOnUse">
                  <path d="M 50 0 L 0 0 0 50" fill="none" stroke="rgba(255,255,255,0.035)" stroke-width="1" />
                </pattern>
              </defs>
              <rect x="-500" y="-500" width="2000" height="1400" fill="url(#mapGrid)" />
              <g id="mapLandLayer"></g>
              <g id="mapLandmarks"></g>
              <g id="mapTrackLayer"></g>
              <g id="mapStationsLayer"></g>
              <g id="mapTrainMarker" style="display:none">
                <circle class="map-train-pulse" cx="0" cy="0" r="11" fill="rgba(104, 197, 168, 0.35)" />
                <circle cx="0" cy="0" r="6.5" fill="#68c5a8" stroke="#f1f8f6" stroke-width="2" />
                <rect x="-36" y="-27" width="72" height="16" rx="4" fill="rgba(7,12,18,0.9)" stroke="#68c5a8" stroke-width="1" />
                <text id="mapTrainTag" x="0" y="-16" text-anchor="middle" font-size="8.5" font-weight="700" fill="#e6fff8" font-family="ui-monospace, monospace">0 km/h</text>
              </g>
            </svg>
            <!-- Top Corner HUD: Constant Station Stop Point Distance & Speed Limit Alert -->
            <div class="map-top-legend" id="mapTopLegend">
              <div class="map-hud-pill" id="mapStopPointBanner">
                <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
                  <rect x="2" y="2" width="16" height="16" rx="3" fill="rgba(227,110,101,0.22)" stroke="#e36e65" stroke-width="1.4" />
                  <text x="10" y="13.5" text-anchor="middle" font-size="10" font-weight="700" fill="#ffd5d2" font-family="sans-serif">停</text>
                </svg>
                <div>
                  <span class="map-hud-sub">Stop Point Distance</span>
                  <span id="mapStopPointText">— · 0.00 km</span>
                </div>
              </div>
              <div class="map-hud-pill" id="mapSpeedAlert">
                <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
                  <circle cx="10" cy="10" r="8" fill="#10151c" stroke="#e36e65" stroke-width="2" />
                  <text id="mapLimitBadgeNum" x="10" y="12.8" text-anchor="middle" font-size="6.8" font-weight="800" fill="#f1f5f9" font-family="ui-monospace, monospace">LIM</text>
                </svg>
                <div>
                  <span class="map-hud-sub">Speed Limit Ahead</span>
                  <span id="mapSpeedAlertText">Max Line Speed</span>
                </div>
              </div>
            </div>
            <!-- Bottom Corner HUD Legend: Grade, Curvature & Approaching Signal Aspect -->
            <div class="map-ahead-legend" id="mapAheadLegend">
              <div style="display:flex;gap:6px;flex-wrap:wrap">
                <div class="map-hud-pill" id="mapGradeHud">
                  <svg id="mapGradeIcon" width="26" height="18" viewBox="0 0 26 18" aria-hidden="true"></svg>
                  <div>
                    <span class="map-hud-sub">Grade Ahead</span>
                    <span id="mapGradeText">Level 0.0‰</span>
                  </div>
                </div>
                <div class="map-hud-pill" id="mapCurveHud">
                  <svg id="mapCurveIcon" width="22" height="18" viewBox="0 0 22 18" aria-hidden="true"></svg>
                  <div>
                    <span class="map-hud-sub">Track Ahead</span>
                    <span id="mapCurveText">Straight</span>
                  </div>
                </div>
              </div>
              <div class="map-hud-pill" id="mapSignalHud" style="align-items:center;padding:5px 10px 5px 7px">
                <svg id="mapSignalIcon" width="34" height="58" viewBox="0 0 34 58" style="flex-shrink:0" aria-hidden="true"></svg>
                <div style="display:flex;flex-direction:column;gap:2px">
                  <div style="display:flex;align-items:center;justify-content:space-between;gap:8px">
                    <span class="map-hud-sub" id="mapSignalName">Signal Ahead</span>
                    <span id="mapSignalDist" style="font-size:0.74rem;font-weight:800;padding:1px 6px;border-radius:5px;background:rgba(255,255,255,0.11);color:#f3faf8">— m</span>
                  </div>
                  <span id="mapSignalStatus">Green (Proceed) · Clear</span>
                </div>
              </div>
            </div>
          </div>
          <div class="map-foot">
            <span id="mapProgressMeta">0.0 / 0.0 km</span>
            <span>Mouse wheel over map to zoom · Drag to pan · Click station to sync location</span>
          </div>
        </div>

        <!-- Per-Route Passenger Occupancy Indicator -->
        <div class="pax-card" id="passengerCard">
          <div class="pax-top">
            <div>
              <div class="stat-label">Route Passenger Load (Station Boarding Estimate)</div>
              <div style="font-size:0.86rem;font-weight:600;margin-top:2px" id="paxRouteTitle">—</div>
            </div>
            <div style="display:flex;align-items:center;gap:8px">
              <span class="pax-count" id="paxCountReadout">0 / 0 pax</span>
              <span class="pill" id="paxBadge">0% · —</span>
            </div>
          </div>
          <div class="pax-route-row pax-controls">
            <select id="routeSelect" aria-label="Active Route"></select>
            <div class="pax-btns">
              <button class="btn sm" type="button" data-pax-preset="offpeak">Off-Peak</button>
              <button class="btn sm" type="button" data-pax-preset="regular">Regular</button>
              <button class="btn sm" type="button" data-pax-preset="rush">Rush Hour</button>
              <button class="btn sm" type="button" id="btnPaxMinus">-25</button>
              <button class="btn sm" type="button" id="btnPaxPlus">+25</button>
            </div>
          </div>
          <div class="pax-bar" id="paxLoadBar"></div>
          <div class="pax-actions">
            <span id="paxRouteMeta">Consist: —</span>
            <span>Doors open at 0 km/h simulates station boarding/alighting</span>
          </div>
        </div>

        <!-- Live Japanese -> English Translation Reader & Overlay Status -->
        <div class="trans-card" id="translationCard">
          <div class="pax-top">
            <div>
              <div class="stat-label">English Translation · Screen OCR &amp; RetroArch AI</div>
              <div style="font-size:0.78rem;color:var(--muted)" id="transSourceLabel">Standby · Select pre-launch mode in Setup</div>
            </div>
            <span class="pill" id="transStatusPill">Off</span>
          </div>
          <div class="trans-output" id="transOutput">
            <span style="color:var(--muted)">No Japanese screen text translated yet.</span>
          </div>
          <div class="pax-actions" style="row-gap:8px">
            <div class="pax-btns trans-controls">
              <button class="btn sm" type="button" id="btnTranslateNow">Translate Screen Now</button>
              <button class="btn sm" type="button" id="btnEnableRaAi" title="Configure retroarch.cfg for AI Service Image Overlay on :4404">Enable RetroArch AI Overlay</button>
            </div>
            <div style="display:flex;flex-wrap:wrap;align-items:center;gap:6px">
              <label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer;font-size:0.78rem;color:var(--text)">
                <input type="checkbox" id="chkSpeakTrans" /> Speak Aloud
              </label>
              <select id="voiceSelect" aria-label="Speech Voice" style="width:auto;min-width:155px;max-width:220px;padding:5px 8px;font-size:0.78rem">
                <option value="">OS Default (en-US)</option>
              </select>
              <select id="voiceRateSelect" aria-label="Speech Speed" style="width:auto;padding:5px 8px;font-size:0.78rem">
                <option value="0.85">0.85x Slow</option>
                <option value="1.0" selected>1.0x Normal</option>
                <option value="1.15">1.15x Brisk</option>
                <option value="1.3">1.3x Fast</option>
              </select>
              <button class="btn sm" type="button" id="btnTestVoice">Test Voice</button>
            </div>
          </div>
        </div>
      </section>

      <!-- Right: Controller, Game Selection & Tools -->
      <section class="card ctrl-group ctrl-card">
        <div class="card-head" style="margin-bottom:2px">
          <span class="card-title">Controller &amp; Game Selection</span>
          <span class="pill" id="platformBadge">—</span>
        </div>

        <div>
          <label class="field-label">Controller Hardware</label>
          <div class="seg-tabs" id="controllerTabs">
            <button class="seg-tab active" data-ctrl="auto">Auto</button>
            <button class="seg-tab" data-ctrl="shinkansen">Shinkansen</button>
            <button class="seg-tab" data-ctrl="jet">Jet de Go!</button>
          </div>
        </div>

        <div class="profile-meta" id="detectBanner" style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px">
          <div id="detectSummary">Scanning for running emulator or game...</div>
          <button class="btn sm" id="btnAutoDetect" type="button">Detect Running Game</button>
        </div>

        <div>
          <label class="field-label" for="gameSelect">Select By Game Title</label>
          <select id="gameSelect"></select>
        </div>

        <div>
          <label class="field-label" for="profileSelect">Emulator / Mapping Profile</label>
          <select id="profileSelect"></select>
        </div>

        <div class="toggles" style="margin-top:-4px">
          <label><input type="checkbox" id="chkAutoFollow" checked /> Auto-Detect &amp; Follow Running Emulator / Game</label>
        </div>

        <div class="profile-meta" id="profileMeta">Loading profiles...</div>

        <div class="two-col">
          <div>
            <label class="field-label" for="backendSelect">Gamepad Backend</label>
            <select id="backendSelect">
              <option value="auto">Auto (OS Default)</option>
              <option value="ojd">OJD Virtual Pad (macOS)</option>
              <option value="uinput">Linux /dev/uinput</option>
              <option value="vigem">Windows ViGEmBus</option>
              <option value="retroarch-udp">RetroArch UDP 55400 (Android/LAN)</option>
            </select>
          </div>
          <div>
            <label class="field-label" for="retroarchPreset">RetroArch Target Host</label>
            <select id="retroarchPreset" style="margin-bottom:6px"></select>
            <input type="text" id="retroarchHost" value="127.0.0.1" placeholder="127.0.0.1 or Tailscale IP" />
          </div>
        </div>

        <div class="toggles">
          <label><input type="checkbox" id="chkLeds" checked /> Live LED &amp; Gauge Sync</label>
          <label><input type="checkbox" id="chkRumble" checked /> Handle Rumble</label>
          <label><input type="checkbox" id="chkPedal" checked /> Pedal = Horn (C)</label>
        </div>

        <div class="two-col">
          <div>
            <label class="field-label" for="translateSelect">English Translation (Pre-Launch)</label>
            <select id="translateSelect">
              <option value="off">Off (Original Japanese)</option>
              <option value="ondemand">On-Demand + RetroArch AI (4404)</option>
              <option value="live">Live Auto-Translate (All Emulators)</option>
            </select>
          </div>
          <div>
            <label class="field-label" for="translateEngine">Translation Engine</label>
            <select id="translateEngine">
              <option value="auto">Auto (Rail/Air Glossary + Online)</option>
              <option value="offline">Offline Rail/Air Glossary Only</option>
            </select>
          </div>
        </div>

        <div class="actions">
          <button class="btn primary" id="btnStart">Start Bridge</button>
          <button class="btn danger" id="btnStop" disabled>Stop</button>
          <button class="btn" id="btnLedTest">Test LEDs</button>
          <button class="btn" id="btnRaInstall">Install RetroArch Configs</button>
        </div>

        <details class="drawer">
          <summary>Advanced Timings &amp; Platform Diagnostics</summary>
          <div class="two-col" style="margin-top:10px">
            <div>
              <label class="field-label" for="pulseMs">Step Pulse (ms)</label>
              <input type="number" id="pulseMs" value="70" min="15" max="250" />
            </div>
            <div>
              <label class="field-label" for="gapMs">Step Gap (ms)</label>
              <input type="number" id="gapMs" value="65" min="15" max="250" />
            </div>
          </div>
          <div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap">
            <button class="btn" id="btnSetupCheck" style="padding:8px 12px;font-size:0.8rem">Run Setup Check</button>
            <button class="btn" id="btnProbeHwBits" style="padding:8px 12px;font-size:0.8rem" title="Assert all non-rumble output bits on USB controller to check hardware LEDs">Probe HW LED Bits</button>
          </div>
          <div class="diag-log" id="diagLog">Ready.</div>
        </details>

        <div class="lan-strip" id="lanStrip"></div>
      </section>
    </div>

    <!-- Bottom: Connection & Tailscale Interface -->
    <section class="card conn-card" id="connectionCard">
      <div class="card-head" style="margin-bottom:0">
        <span class="card-title">Connection &amp; Tailscale Interface</span>
        <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center">
          <span class="pill" id="listenBadge">Listen: 0.0.0.0:8765</span>
          <span class="pill" id="viewerBadge">Viewers: 1</span>
          <span class="pill" id="linkLatencyPill">SSE Connected</span>
        </div>
      </div>

      <div class="conn-grid">
        <div class="ctrl-group">
          <div>
            <label class="field-label" for="hostConnSelect">Controller Host Options (This Machine / Tailscale / LAN)</label>
            <select id="hostConnSelect"></select>
          </div>
          <div>
            <label class="field-label" for="hostConnInput">Active Host URL (View or Control Any Machine Running This GUI)</label>
            <div class="conn-inline">
              <input type="text" id="hostConnInput" value="" placeholder="http://100.x.y.z:8765 or leave blank for this browser origin" />
              <button class="btn sm primary" id="btnConnectHost" type="button">Connect</button>
              <button class="btn sm" id="btnTestConn" type="button">Test</button>
              <button class="btn sm" id="btnSaveHost" type="button">Save</button>
              <button class="btn sm" id="btnRefreshConn" type="button">Refresh Net</button>
            </div>
          </div>
          <div class="conn-status" id="connStatusText">Connected to local browser origin.</div>
        </div>

        <div>
          <div class="card-head" style="margin-bottom:8px">
            <span class="field-label" style="margin:0">Tailnet Devices (Set RetroArch Target or Connect Host)</span>
          </div>
          <div class="peer-list" id="peerList">
            <div class="profile-meta">Probing Tailscale network...</div>
          </div>
        </div>
      </div>
    </section>
  </div>

  <script>
    const $ = (id) => document.getElementById(id);
    const CX = 120, CY = 124, R = 92;
    const START_DEG = 140, SWEEP_DEG = 260;

    function polar(cx, cy, r, deg) {
      const rad = (deg - 90) * Math.PI / 180;
      return [cx + r * Math.cos(rad), cy + r * Math.sin(rad)];
    }

    function arcPath(cx, cy, r, a0, a1) {
      const [x0, y0] = polar(cx, cy, r, a0);
      const [x1, y1] = polar(cx, cy, r, a1);
      const large = (a1 - a0) > 180 ? 1 : 0;
      return `M ${x0.toFixed(1)} ${y0.toFixed(1)} A ${r} ${r} 0 ${large} 1 ${x1.toFixed(1)} ${y1.toFixed(1)}`;
    }

    function initGaugeSvg() {
      $("paxLoadBar").innerHTML = Array.from({ length: 10 }, (_, i) => `<div class="pax-seg" id="paxSeg-${i}"></div>`).join("");
      $("thrustMeter").innerHTML = Array.from({ length: 10 }, (_, i) => `<div class="seg" id="thr-${i}"></div>`).join("");

      const sb = [];
      for (let i = 1; i <= 22; i++) {
        const bx = 158 + (i - 1) * 14.5;
        // Authentic upward sweeping curve across left third (0 -> 150 km/h), flat crown across top
        const curveT = Math.max(0, 1 - (i - 1) / 8.0);
        const by = 18 + Math.round(curveT * curveT * 14);
        const rot = -Math.round(curveT * 14);
        sb.push(`<rect id="mockBar-${i}" x="${bx.toFixed(1)}" y="${by}" width="10" height="4.5" rx="1.2" transform="rotate(${rot} ${(bx + 5).toFixed(1)} ${by + 2})" fill="rgba(255,255,255,0.10)" />`);
      }
      $("mockSpeedBars").innerHTML = sb.join("");

      const ab = [];
      for (let i = 0; i < 10; i++) {
        const ax = 248 + i * 14.5;
        ab.push(`<rect id="mockAppr-${i}" x="${ax.toFixed(1)}" y="34" width="11" height="4.5" rx="1" fill="rgba(255,255,255,0.10)" />`);
      }
      $("mockApprBars").innerHTML = ab.join("");

      const mc = [];
      for (let u = 1; u <= 4; u++) {
        const ux = 150 + (u - 1) * 86;
        mc.push(`<text x="${ux + 3}" y="91" font-size="5" font-weight="700" fill="#8ea19d" font-family="ui-monospace, monospace">${u}U</text>`);
      }
      for (let c = 1; c <= 16; c++) {
        const grp = Math.floor((c - 1) / 4);
        const cx = 162 + (c - 1) * 18.8 + grp * 10;
        mc.push(`<rect id="mockMiniCar-${c}" x="${cx.toFixed(1)}" y="85" width="15.5" height="7.5" rx="1.4" fill="rgba(255,255,255,0.09)" />`);
        mc.push(`<text x="${(cx + 7.75).toFixed(1)}" y="90.8" text-anchor="middle" font-size="5" font-weight="700" fill="#9fb2ae" font-family="ui-monospace, monospace" pointer-events="none">${c}</text>`);
      }
      $("unitBar").innerHTML = mc.join("");
    }

    let UI_LAMP_TEST = false;
    let LAST_STATE = null;

    let META = null;
    let selectedController = "auto";

    function renderGameOptions(currentGameId) {
      if (!META) return;
      const sel = $("gameSelect");
      const allGames = META.games || [];
      const filtered = allGames.filter((g) => selectedController === "auto" || g.controller === selectedController);
      const ledTrains = filtered.filter((g) => g.controller === "shinkansen" && g.leds_supported);
      const otherTrains = filtered.filter((g) => g.controller === "shinkansen" && !g.leds_supported);
      const flights = filtered.filter((g) => g.controller === "jet");

      let html = `<option value="__auto__">Auto-Detect Running Game / Emulator</option>`;
      if (ledTrains.length) {
        html += `<optgroup label="Train Titles — Live Controller LEDs Supported">${ledTrains.map((g) => `<option value="${g.id}">${g.title} (${g.system} · ${g.emulator})</option>`).join("")}</optgroup>`;
      }
      if (otherTrains.length) {
        html += `<optgroup label="Train Titles — Controls Only (No Hardware LEDs)">${otherTrains.map((g) => `<option value="${g.id}">${g.title} (${g.system})</option>`).join("")}</optgroup>`;
      }
      if (flights.length) {
        html += `<optgroup label="Jet de Go! &amp; Flight Titles">${flights.map((g) => `<option value="${g.id}">${g.title} (${g.system})</option>`).join("")}</optgroup>`;
      }
      html += `<option value="__custom__">Custom / Manual Profile Selection</option>`;
      sel.innerHTML = html;
      if (currentGameId && [...sel.options].some((o) => o.value === currentGameId)) {
        sel.value = currentGameId;
      } else {
        sel.value = "__custom__";
      }
    }

    function syncGameFromProfile(profileId) {
      if (!META) return;
      const gSel = $("gameSelect");
      if (gSel.value === "__auto__" && profileId === "auto") return;
      const currentGame = (META.games || []).find((g) => g.id === gSel.value);
      if (currentGame && currentGame.profile_id === profileId) return;
      const firstMatch = (META.games || []).find((g) => g.profile_id === profileId && (selectedController === "auto" || g.controller === selectedController));
      gSel.value = firstMatch ? firstMatch.id : "__custom__";
    }

    function renderProfileOptions(currentId) {
      if (!META) return;
      const sel = $("profileSelect");
      const groups = [
        { label: "Train Simulators (Shinkansen TCPP-20011)", items: META.train_profiles },
        { label: "Flight Simulators (Jet de Go! TCPP-20005)", items: META.jet_profiles },
      ];
      sel.innerHTML = `<option value="auto">Auto-Detect from Running Emulator / Game [auto]</option>` + groups
        .filter((g) => selectedController === "auto" || (selectedController === "shinkansen" && g.items[0].controller === "shinkansen") || (selectedController === "jet" && g.items[0].controller === "jet"))
        .map((g) => `<optgroup label="${g.label}">${g.items.map((p) => `<option value="${p.id}">${p.name} [${p.id}]</option>`).join("")}</optgroup>`)
        .join("");
      if ([...sel.options].some((o) => o.value === currentId)) {
        sel.value = currentId;
      }
      syncGameFromProfile(sel.value);
      updateProfileMeta();
    }

    function updateProfileMeta() {
      if (!META) return;
      const gSel = $("gameSelect");
      const gEntry = (META.games || []).find((x) => x.id === gSel.value);
      const id = $("profileSelect").value;
      if (id === "auto") {
        $("profileMeta").innerHTML = `<strong>Auto-Detect Mode</strong> · Probes PCSX2 PINE, RetroArch UDP 55355, DuckStation, Dolphin, PPSSPP, RPCS3 &amp; Ryujinx automatically.`;
        return;
      }
      const p = META.all_profiles.find((x) => x.id === id);
      if (!p) return;
      const ledBadge = (gEntry ? gEntry.leds_supported : (p.enable_pine || p.enable_retroarch_leds))
        ? `<span style="color:var(--accent)">● Hardware LEDs Supported</span>`
        : `<span style="color:var(--muted)">○ Controls Only (No Hardware LEDs)</span>`;
      const titleLine = gEntry ? `<strong>${gEntry.title}</strong> · ${ledBadge}<br/>` : `${ledBadge}<br/>`;
      const noteText = gEntry && gEntry.notes ? gEntry.notes : p.notes;
      $("profileMeta").innerHTML = `${titleLine}<strong>${p.system}</strong> · ${p.emulators}<br/><span style="color:var(--accent)">${noteText}</span>`;
    }

    let LAST_DETECT_KEY = "";

    function applyDetectionBanner(det, running, forceSync = false) {
      if (!det) return;
      const emuPill = $("emuPill");
      if (det.detected) {
        emuPill.textContent = `Emulator: ${det.emulator}`;
        emuPill.className = "pill on";
        const gLabel = det.matched_game_title || det.game_title || det.matched_profile_id || "Ready";
        const ledTag = det.leds_supported ? "HW LEDs ON" : "Controls Only";
        $("detectSummary").innerHTML = `<strong>${det.emulator}</strong> (${det.source}) · ${gLabel}<br/><span style="color:var(--accent)">${ledTag}</span> · Profile: <code>${det.matched_profile_id || "—"}</code>`;
        const detKey = `${det.emulator}|${det.game_id}|${det.matched_profile_id}`;
        const changed = detKey !== LAST_DETECT_KEY;
        LAST_DETECT_KEY = detKey;
        if ((forceSync || changed) && $("chkAutoFollow") && $("chkAutoFollow").checked && !running && det.matched_profile_id) {
          const pSel = $("profileSelect");
          if ([...pSel.options].some((o) => o.value === det.matched_profile_id) && pSel.value !== "auto") {
            pSel.value = det.matched_profile_id;
          }
          if (det.matched_game_id && [...$("gameSelect").options].some((o) => o.value === det.matched_game_id)) {
            $("gameSelect").value = det.matched_game_id;
          } else if (det.matched_profile_id) {
            syncGameFromProfile(det.matched_profile_id);
          }
          updateProfileMeta();
        }
      } else {
        LAST_DETECT_KEY = "";
        emuPill.textContent = "Emulator: None";
        emuPill.className = "pill";
        $("detectSummary").textContent = det.notes || "No emulator detected running.";
      }
    }

    function updateUI(st) {
      if (!st) return;
      LAST_STATE = st;
      const running = Boolean(st.running);
      const isJet = st.controller === "jet";
      const leds = st.leds || {};
      const inp = st.input || {};
      const game = st.game || {};
      const lampTestActive = UI_LAMP_TEST && !isJet;

      $("bridgePill").textContent = running ? "Bridge Active" : "Bridge Idle";
      $("bridgePill").className = running ? "pill on" : (st.error ? "pill warn" : "pill");
      $("backendPill").textContent = st.backend_desc ? st.backend_desc : `Backend: ${st.backend}`;
      if (st.detection) applyDetectionBanner(st.detection, running);
      $("controllerPill").textContent = isJet ? "Jet de Go! TCPP-20005" : "Shinkansen TCPP-20011";
      $("btnStart").disabled = false;
      $("btnStart").textContent = running ? "Restart / Apply" : "Start Bridge";
      $("btnStop").disabled = !running;

      if (st.error) {
        $("gameBanner").textContent = `Error: ${st.error}`;
      } else if (game.title) {
        $("gameBanner").textContent = `${game.serial} · ${game.title}`;
      } else if (running) {
        $("gameBanner").textContent = `Bridging ${st.profile_name || st.profile_id}`;
      } else {
        $("gameBanner").textContent = "Standby — Select controller & game profile";
      }

      // Mood palette
      let mood = "coast";
      if (isJet) mood = "flight";
      else if ((inp.brake_index || 0) >= 8 || (leds.limit_approach || 0) >= 10) mood = "alert";
      else if ((inp.brake_index || 0) > 0) mood = "brake";
      else if ((inp.power_index || 0) > 0) mood = "power";
      document.body.setAttribute("data-mood", mood);

      // Console telemetry (single source of truth inside Shinkansen controller deck)
      const dispSpeed = lampTestActive ? 300 : Number(leds.speedometer || 0);
      const gaugeSteps = lampTestActive ? 22 : Math.max(0, Math.min(22, Number(leds.speed_gauge || 0)));
      for (let i = 1; i <= 22; i++) {
        const mel = $(`mockBar-${i}`);
        if (mel) mel.setAttribute("fill", i <= gaugeSteps ? (i >= 18 ? "#e36e65" : (i >= 12 ? "#e6ac56" : "#64d2b4")) : "rgba(255,255,255,0.10)");
      }

      const atc = lampTestActive ? 270 : Number(leds.atc_limit || 0);
      const appr = lampTestActive ? 10 : Math.max(0, Math.min(10, Number(leds.limit_approach || 0)));
      for (let i = 0; i < 10; i++) {
        const ma = $(`mockAppr-${i}`);
        if (ma) ma.setAttribute("fill", i < appr ? (i >= 8 ? "#e36e65" : (i >= 5 ? "#e6ac56" : "#64d2b4")) : "rgba(255,255,255,0.10)");
      }

      const closed = lampTestActive ? true : Boolean(leds.door_lamp);
      $("rumbleLeftPill").className = (lampTestActive || leds.left_rumble) ? "pill on" : "pill";
      $("rumbleRightPill").className = (lampTestActive || leds.right_rumble) ? "pill on" : "pill";

      $("shinkansenDeckWrap").style.display = isJet ? "none" : "block";
      $("flightMeters").className = isJet ? "flight-wrap visible" : "flight-wrap";
      $("buttonMatrix").style.display = isJet ? "grid" : "none";

      const activeBtns = new Set([...(inp.buttons || []), ...(inp.dpad || []), ...(inp.pedal_pressed ? ["Pedal"] : [])]);

      if (!isJet) {
        const pIdx = Number(inp.power_index || 0);
        const bIdx = Number(inp.brake_index || 0);
        const pHex = `0x${Number(inp.power_raw || 0x12).toString(16).padStart(2, "0")}`;
        const bHex = `0x${Number(inp.brake_raw || 0x1c).toString(16).padStart(2, "0")}`;
        $("masterNotchBadge").textContent = `${inp.power_label || "N"} (${pHex}) · ${inp.brake_label || "Rel"} (${bHex})`;

        const panel = st.panel || {};
        const lamps = lampTestActive ? {
          kiki_kaihou: "amber",
          junbi_miryou: "amber",
          daisha: "amber",
          atc: "green",
          vcb: "amber",
          denki_kiki: "amber",
          densei_shikkou: "amber",
          kinkyuu_brake: "red",
        } : (panel.lamps || {});
        for (const [key, val] of Object.entries(lamps)) {
          const el = $(`lamp-${key}`);
          if (el) {
            let cls = "svg-lamp";
            if (val === "amber") cls += " lit-amber";
            else if (val === "green") cls += " lit-green";
            else if (val === "red") cls += " lit-red";
            else if (val === "blink-amber") cls += " blink-amber";
            else if (val === "blink-red") cls += " blink-red";
            el.setAttribute("class", cls);
          }
        }
        const unitMode = lampTestActive ? "power" : (panel.unit_mode || "idle");
        const litCars = lampTestActive ? 16 : Number(panel.lit_cars || 0);
        for (let c = 1; c <= 16; c++) {
          const mCar = $(`mockMiniCar-${c}`);
          if (mCar) {
            let mcFill = "rgba(255,255,255,0.09)";
            if (c <= litCars && unitMode !== "idle") {
              if (unitMode === "eb") mcFill = "#e36e65";
              else if (unitMode === "brake") mcFill = "#e6ac56";
              else mcFill = "#64d2b4";
            }
            mCar.setAttribute("fill", mcFill);
          }
        }
        const dias = lampTestActive ? [true, true] : (panel.diamonds || [false, false]);
        for (let d = 0; d < 2; d++) {
          const del = $(`dia-${d}`);
          if (del) del.setAttribute("class", dias[d] ? "svg-dia lit" : "svg-dia");
        }

        // Update physical mock Shinkansen controller deck SVG
        $("mockSpdTxt").textContent = String(Math.round(dispSpeed)).padStart(3, "0");
        $("mockAtcTxt").textContent = atc > 0 ? String(atc).padStart(3, "0") : "---";
        $("mockAtcRing").setAttribute("stroke", atc > 0 ? (dispSpeed > atc ? "#e36e65" : "#68c5a8") : "#2c3a47");
        $("mockDoorOrb").setAttribute("fill", closed ? "#dcfce7" : "#1b222c");
        $("mockDoorOrb").setAttribute("stroke", closed ? "#68c5a8" : "#4b5563");
        const brakeY = ((8 - Math.max(0, Math.min(8, bIdx))) / 8) * 74;
        const powerY = (Math.max(0, Math.min(13, pIdx)) / 13) * 74;
        $("mockBrakeGrip").style.transform = `translateY(${brakeY.toFixed(1)}px)`;
        $("mockBrakeBadge").textContent = inp.brake_label || "Rel";
        $("mockBrakeBadge").setAttribute("fill", bIdx >= 8 ? "#e36e65" : "#e6ac56");
        $("mockPowerGrip").style.transform = `translateY(${powerY.toFixed(1)}px)`;
        $("mockPowerBadge").textContent = inp.power_label || "N";

        const mockMap = [
          ["mockDpadUp", "DpadUp"],
          ["mockDpadDown", "DpadDown"],
          ["mockDpadLeft", "DpadLeft"],
          ["mockDpadRight", "DpadRight"],
          ["mockBtnSelect", "Select"],
          ["mockBtnStart", "Start"],
          ["mockBtnD", "D"],
          ["mockBtnA", "A"],
          ["mockBtnB", "B"],
          ["mockBtnC", "C"],
        ];
        for (const [elemId, keyName] of mockMap) {
          const mel = $(elemId);
          if (mel) mel.classList.toggle("active", activeBtns.has(keyName));
        }
        const pedalEl = $("mockPedal");
        if (pedalEl) pedalEl.classList.toggle("active", activeBtns.has("Pedal"));
      } else {
        const roll = Number(inp.roll || 0), pitch = Number(inp.pitch || 0), thr = Number(inp.throttle || 0);
        $("yokeDot").style.left = `${50 + roll * 42}%`;
        $("yokeDot").style.top = `${50 - pitch * 42}%`;
        $("thrustLabel").textContent = `${Math.round(thr * 100)}%`;
        $("yokeCoords").textContent = `Roll: ${roll.toFixed(2)} | Pitch: ${pitch.toFixed(2)}`;
        const thrLit = Math.round(thr * 10);
        for (let i = 0; i < 10; i++) $(`thr-${i}`).className = i < thrLit ? "seg on-power" : "seg";

        const cap = (key, label = key, extra = "") =>
          `<span class="keycap ${extra} ${activeBtns.has(key) ? "active" : ""}">${label}</span>`;
        const crossHtml = `<div class="cluster-cross" aria-label="Directional Pad">${cap("DpadUp", "▲ Up", "pos-up")}${cap("DpadLeft", "◀ Left", "pos-left")}<span class="pos-ctr"></span>${cap("DpadRight", "▶ Right", "pos-right")}${cap("DpadDown", "▼ Down", "pos-down")}</div>`;
        const sysHtml = `<div class="cluster-sys"><div class="cluster-sys-row">${cap("Select", "SELECT")}${cap("Start", "START")}</div></div>`;
        const diamondHtml = `<div class="cluster-diamond" aria-label="Letter Buttons">${cap("D", "D", "pos-d")}${cap("A", "A", "pos-a")}${cap("C", "C", "pos-c")}${cap("B", "B", "pos-b")}</div>`;
        $("buttonMatrix").innerHTML = `${crossHtml}${sysHtml}${diamondHtml}`;
      }

      const rt = st.route || {};
      renderRouteOptions(rt.route_id || "");
      if (rt.route_name) {
        $("paxRouteTitle").textContent = `${rt.route_name} · ${rt.corridor || ""}`;
        const curP = Number(rt.passengers || 0);
        const capSeated = Number(rt.seated_capacity || 1);
        const capMax = Number(rt.max_capacity || capSeated);
        const pct = Number(rt.occupancy_pct || 0);
        const lvl = rt.level || "moderate";
        $("paxCountReadout").textContent = `${curP.toLocaleString()} / ${capSeated.toLocaleString()} pax`;
        $("paxBadge").textContent = `${pct}% · ${rt.level_label || ""}`;
        $("paxBadge").className = (lvl === "crush" || lvl === "busy") ? "pill warn" : "pill on";
        $("paxRouteMeta").textContent = `${rt.cars || 1}-Car Consist · Seated ${capSeated.toLocaleString()} · Crush Max ${capMax.toLocaleString()}`;
        const litSegs = Math.max(0, Math.min(10, Math.round(Number(rt.fill_ratio || 0) * 10)));
        for (let i = 0; i < 10; i++) {
          const ps = $(`paxSeg-${i}`);
          if (ps) ps.className = i < litSegs ? `pax-seg ${lvl}` : "pax-seg";
        }
      }

      updateRouteMap(st.map || null);

      const tr = st.translation || {};
      const trMode = tr.mode || "off";
      const trEngine = tr.engine || "auto";
      if (document.activeElement !== $("translateSelect")) $("translateSelect").value = trMode;
      if (document.activeElement !== $("translateEngine")) $("translateEngine").value = trEngine;
      const trPill = $("transStatusPill");
      if (tr.translating) {
        trPill.textContent = "Translating...";
        trPill.className = "pill on";
      } else if (trMode === "live") {
        trPill.textContent = tr.ai_service_running ? "Live + AI :4404" : "Live Auto";
        trPill.className = "pill on";
      } else if (trMode === "ondemand") {
        trPill.textContent = tr.ai_service_running ? "Standby + AI :4404" : "On-Demand";
        trPill.className = "pill on";
      } else {
        trPill.textContent = "Off";
        trPill.className = "pill";
      }
      if (tr.error) {
        $("transSourceLabel").textContent = `Translator: ${tr.error}`;
      } else if (tr.source) {
        $("transSourceLabel").textContent = `Source: ${tr.source} · Engine: ${trEngine === "offline" ? "Glossary" : "Glossary + Online"}`;
      } else if (trMode !== "off") {
        $("transSourceLabel").textContent = `Ready · Engine: ${trEngine === "offline" ? "Offline Glossary" : "Auto (Glossary + Online)"}`;
      } else {
        $("transSourceLabel").textContent = "Standby · Select pre-launch mode in Setup";
      }
      const trLines = Array.isArray(tr.lines) ? tr.lines : [];
      if (trLines.length > 0) {
        const esc = (s) => String(s || "").replace(/[&<>]/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));
        $("transOutput").innerHTML = trLines
          .map((ln) => `<div class="trans-line"><div class="trans-en">${esc(ln.en || ln.english)}</div><div class="trans-jp">${esc(ln.jp || ln.japanese)}</div></div>`)
          .join("");
        const fullTxt = tr.text || "";
        if ($("chkSpeakTrans").checked && fullTxt && fullTxt !== LAST_TRANS_SPOKEN) {
          LAST_TRANS_SPOKEN = fullTxt;
          speakTranslatedText(fullTxt);
        }
      } else if (tr.text) {
        $("transOutput").textContent = tr.text;
      } else {
        $("transOutput").innerHTML = `<span style="color:var(--muted)">No Japanese screen text translated yet.</span>`;
      }
    }

    function renderRouteOptions(activeRouteId) {
      if (!META || !META.routes) return;
      const sel = $("routeSelect");
      const gSel = $("gameSelect");
      const gid = gSel ? gSel.value : "";
      const pId = $("profileSelect") ? $("profileSelect").value : "";
      const allRoutes = META.routes || [];
      let matching = [];
      if (gid && gid !== "__auto__" && gid !== "__custom__") {
        matching = allRoutes.filter((r) => r.game_id === gid);
      } else if (pId && pId !== "auto") {
        const gIds = new Set((META.games || []).filter((g) => g.profile_id === pId).map((g) => g.id));
        matching = allRoutes.filter((r) => gIds.has(r.game_id));
      }
      const others = allRoutes.filter((r) => !matching.some((m) => m.id === r.id));
      const fmt = (r) => `<option value="${r.id}">${r.route_name} (${r.cars}-Car · ${r.corridor})</option>`;
      let html = "";
      if (matching.length) {
        html += `<optgroup label="Routes for Active Game / Profile">${matching.map(fmt).join("")}</optgroup>`;
      }
      if (others.length) {
        html += `<optgroup label="All Supported Routes">${others.map(fmt).join("")}</optgroup>`;
      }
      if (sel.dataset.lastHtml !== html) {
        sel.innerHTML = html;
        sel.dataset.lastHtml = html;
      }
      if (activeRouteId && [...sel.options].some((o) => o.value === activeRouteId)) {
        sel.value = activeRouteId;
      } else if (matching.length) {
        sel.value = matching[0].id;
      }
    }

    function speakTranslatedText(text) {
      if (!text || !("speechSynthesis" in window)) return;
      try {
        window.speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(text);
        const wantedUri = $("voiceSelect") ? $("voiceSelect").value : "";
        if (wantedUri) {
          const match = (window.speechSynthesis.getVoices() || []).find((v) => v.voiceURI === wantedUri);
          if (match) {
            u.voice = match;
            if (match.lang) u.lang = match.lang;
          }
        }
        if (!u.lang) u.lang = "en-US";
        const rate = Number($("voiceRateSelect") ? $("voiceRateSelect").value : 1.0);
        if (Number.isFinite(rate) && rate >= 0.5 && rate <= 2.0) u.rate = rate;
        window.speechSynthesis.speak(u);
      } catch (_e) {}
    }

    function populateSpeechVoices() {
      const sel = $("voiceSelect");
      if (!sel || !("speechSynthesis" in window)) return;
      const voices = window.speechSynthesis.getVoices() || [];
      let savedUri = "";
      try { savedUri = localStorage.getItem("taito_cab_voice_uri") || ""; } catch (_e) {}
      const prev = sel.value || savedUri;
      const enVoices = voices.filter((v) => String(v.lang || "").toLowerCase().startsWith("en"));
      const otherVoices = voices.filter((v) => !String(v.lang || "").toLowerCase().startsWith("en"));
      const escOpt = (s) => String(s || "").replace(/[&<>"]/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
      const fmtVoice = (v) => `<option value="${escOpt(v.voiceURI)}">${escOpt(v.name)} (${escOpt(v.lang)}${v.default ? " · Default" : ""})</option>`;
      let html = `<option value="">OS Default (en-US)</option>`;
      if (enVoices.length) {
        html += `<optgroup label="English Voices">${enVoices.map(fmtVoice).join("")}</optgroup>`;
      }
      if (otherVoices.length) {
        html += `<optgroup label="Other Voices">${otherVoices.map(fmtVoice).join("")}</optgroup>`;
      }
      sel.innerHTML = html;
      if (prev && [...sel.options].some((o) => o.value === prev)) {
        sel.value = prev;
      }
    }

    let API_BASE = "";
    let EVENT_SOURCE = null;
    let LAST_TRANS_SPOKEN = "";

    let MAP_ZOOM = 1.0;
    let MAP_PAN_X = 0.0;
    let MAP_PAN_Y = 0.0;
    let MAP_FOLLOW = true;
    let LAST_MAP_DATA = null;
    let LAST_MAP_DIAG_KEY = "";
    const MAP_W = 1000.0;
    const MAP_H = 360.0;

    function clampMapView() {
      MAP_ZOOM = Math.max(1.0, Math.min(6.0, MAP_ZOOM));
      const vw = MAP_W / MAP_ZOOM;
      const vh = MAP_H / MAP_ZOOM;
      if (MAP_ZOOM <= 1.01) {
        MAP_ZOOM = 1.0;
        MAP_PAN_X = 0.0;
        MAP_PAN_Y = 0.0;
      } else {
        MAP_PAN_X = Math.max(-40, Math.min(MAP_W - vw + 40, MAP_PAN_X));
        MAP_PAN_Y = Math.max(-30, Math.min(MAP_H - vh + 30, MAP_PAN_Y));
      }
      const svg = $("routeMapSvg");
      if (svg) svg.setAttribute("viewBox", `${MAP_PAN_X.toFixed(1)} ${MAP_PAN_Y.toFixed(1)} ${(MAP_W / MAP_ZOOM).toFixed(1)} ${(MAP_H / MAP_ZOOM).toFixed(1)}`);
      if ($("mapZoomLabel")) $("mapZoomLabel").textContent = `${MAP_ZOOM.toFixed(1)}x`;
      refreshMapLabelDetail();
    }

    function zoomMapAt(nextZoom, normX = 0.5, normY = 0.5) {
      const clamped = Math.max(1.0, Math.min(6.0, nextZoom));
      const oldW = MAP_W / MAP_ZOOM;
      const oldH = MAP_H / MAP_ZOOM;
      const newW = MAP_W / clamped;
      const newH = MAP_H / clamped;
      const anchorX = MAP_PAN_X + normX * oldW;
      const anchorY = MAP_PAN_Y + normY * oldH;
      MAP_ZOOM = clamped;
      MAP_PAN_X = anchorX - normX * newW;
      MAP_PAN_Y = anchorY - normY * newH;
      clampMapView();
    }

    function refreshMapLabelDetail() {
      const layer = $("mapStationsLayer");
      if (!layer) return;
      const showMinor = MAP_ZOOM >= 1.45;
      const inv = 1.0 / Math.pow(MAP_ZOOM, 0.55);
      layer.querySelectorAll(".map-st-label").forEach((el) => {
        const isMinor = el.dataset.minor === "1";
        const isActive = el.dataset.active === "1";
        el.style.display = (!isMinor || showMinor || isActive) ? "block" : "none";
        el.style.fontSize = `${(isActive ? 10.5 : (el.dataset.major === "1" ? 9.5 : 8.2)) * inv}px`;
      });
      layer.querySelectorAll(".map-st-km").forEach((el) => {
        const isActive = el.dataset.active === "1";
        el.style.display = (MAP_ZOOM >= 1.75 || isActive) ? "block" : "none";
        el.style.fontSize = `${7.2 * inv}px`;
      });
      layer.querySelectorAll(".map-st-dot").forEach((el) => {
        const baseR = el.dataset.active === "1" ? 6.2 : (el.dataset.major === "1" ? 5.0 : 3.4);
        el.setAttribute("r", (baseR * inv).toFixed(2));
      });
      const marker = $("mapTrainMarker");
      if (marker && LAST_MAP_DATA) {
        marker.setAttribute("transform", `translate(${LAST_MAP_DATA.x}, ${LAST_MAP_DATA.y}) scale(${inv.toFixed(3)})`);
      }
    }

    function updateRouteMap(mapData) {
      const card = $("routeMapCard");
      if (!card) return;
      if (!mapData || !mapData.diagram) {
        card.style.display = "none";
        LAST_MAP_DATA = null;
        return;
      }
      card.style.display = "grid";
      LAST_MAP_DATA = mapData;
      const diag = mapData.diagram;
      const stations = diag.stations || [];
      const curIdx = Number(mapData.current_station_index || 0);
      const diagKey = `${diag.id}:${stations.length}:${curIdx}:${mapData.next_station || ""}`;

      $("mapLineBadge").textContent = `${diag.line_code || "JR"} · ${diag.line_name}`;
      const spd = Number(mapData.speed_kmh || 0);
      const distNext = Number(mapData.distance_to_next_km || 0);
      $("mapStatusText").textContent = `${mapData.current_station || "Start"} → Next: ${mapData.next_station || "—"} (${distNext.toFixed(1)} km)`;
      $("mapProgressMeta").textContent = `${Number(mapData.progress_km || 0).toFixed(1)} / ${Number(diag.total_km || 0).toFixed(1)} km (${Number(mapData.progress_pct || 0).toFixed(0)}%) · ${spd} km/h (${mapData.position_source || "standby"})`;

      if (diagKey !== LAST_MAP_DIAG_KEY) {
        LAST_MAP_DIAG_KEY = diagKey;
        const landLayer = $("mapLandLayer");
        if (landLayer) {
          const terr = diag.terrain || {};
          const parts = [];
          if (terr.sea) {
            parts.push(`<rect x="-500" y="-500" width="2000" height="1400" fill="#091b28" />`);
          } else {
            parts.push(`<rect x="-500" y="-500" width="2000" height="1400" fill="#13221c" />`);
          }
          for (const poly of (terr.land_polys || [])) {
            parts.push(`<polygon points="${poly}" fill="#1d3228" stroke="#386454" stroke-width="2.2" stroke-linejoin="round" />`);
          }
          for (const ridge of (terr.ridge_polys || [])) {
            parts.push(`<polygon points="${ridge}" fill="rgba(42, 68, 54, 0.55)" stroke="rgba(96, 138, 112, 0.25)" stroke-width="1" />`);
          }
          for (const riv of (terr.rivers || [])) {
            parts.push(`<polyline points="${riv}" fill="none" stroke="rgba(26, 84, 122, 0.72)" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" />`);
          }
          for (const br of (terr.bridges || [])) {
            parts.push(`<polyline points="${br}" fill="none" stroke="rgba(168, 190, 204, 0.55)" stroke-width="7" stroke-dasharray="4 3" />`);
          }
          landLayer.innerHTML = parts.join("");
        }
        const lmLayer = $("mapLandmarks");
        lmLayer.innerHTML = (diag.landmarks || [])
          .map((lm) => `<text x="${lm.x}" y="${lm.y}" text-anchor="middle" font-size="10" font-style="italic" fill="rgba(148,175,180,0.34)" font-family="sans-serif">${lm.label}</text>`)
          .join("");

        const pts = stations.map((s) => `${s.x},${s.y}`);
        if (diag.is_loop && stations.length > 1) pts.push(`${stations[0].x},${stations[0].y}`);
        const ptsAttr = pts.join(" ");
        $("mapTrackLayer").innerHTML =
          `<polyline points="${ptsAttr}" fill="none" stroke="rgba(255,255,255,0.12)" stroke-width="8" stroke-linecap="round" stroke-linejoin="round" />` +
          `<polyline points="${ptsAttr}" fill="none" stroke="${diag.color || "#64d2b4"}" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round" />`;

        const esc = (s) => String(s || "").replace(/[&<>]/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));
        $("mapStationsLayer").innerHTML = stations.map((st, idx) => {
          const isCur = idx === curIdx;
          const isNext = st.name === mapData.next_station;
          const isActive = isCur || isNext;
          const isMajor = Boolean(st.major) || idx === 0 || idx === stations.length - 1;
          const dy = diag.is_loop
            ? (st.y < 182 ? -11 : 17)
            : (idx % 2 === 0 ? -12 : 17);
          const kmDy = dy < 0 ? dy - 10 : dy + 10;
          const fill = isCur ? "#68c5a8" : (isNext ? "#e6ac56" : (isMajor ? "#e2e8f0" : "#94a3b8"));
          const labelFill = isCur ? "#9cf5d8" : (isNext ? "#ffd694" : (isMajor ? "#e5efed" : "#9cb0ad"));
          return `<g class="map-station" data-st-idx="${idx}"><title>${esc(st.name)} (${Number(st.km).toFixed(1)} km)${st.note ? " — " + esc(st.note) : ""}</title>` +
            `<circle class="map-st-dot" data-major="${isMajor ? 1 : 0}" data-active="${isActive ? 1 : 0}" cx="${st.x}" cy="${st.y}" r="${isActive ? 6.2 : (isMajor ? 5 : 3.4)}" fill="${fill}" stroke="#0b1015" stroke-width="1.5" />` +
            `<text class="map-st-label" data-minor="${isMajor ? 0 : 1}" data-major="${isMajor ? 1 : 0}" data-active="${isActive ? 1 : 0}" x="${st.x}" y="${st.y + dy}" text-anchor="middle" fill="${labelFill}" font-weight="${isActive || isMajor ? 700 : 500}" font-family="sans-serif">${esc(st.name)}</text>` +
            `<text class="map-st-km" data-active="${isActive ? 1 : 0}" x="${st.x}" y="${st.y + kmDy}" text-anchor="middle" fill="rgba(162,185,182,0.75)" font-family="ui-monospace, monospace">${Number(st.km).toFixed(1)} km</text>` +
            `</g>`;
        }).join("");
      }

      const marker = $("mapTrainMarker");
      marker.style.display = "block";
      $("mapTrainTag").textContent = spd > 0 ? `${spd} km/h` : (mapData.current_station || "Stop");

      if (MAP_FOLLOW && MAP_ZOOM > 1.05) {
        const vw = MAP_W / MAP_ZOOM;
        const vh = MAP_H / MAP_ZOOM;
        MAP_PAN_X = Number(mapData.x) - vw * 0.5;
        MAP_PAN_Y = Number(mapData.y) - vh * 0.5;
      }

      const ahead = mapData.track_ahead || {};
      const stopPt = mapData.stop_point || {};
      if ($("mapStopPointText")) {
        const stopName = mapData.next_station || mapData.current_station || "Station";
        $("mapStopPointText").textContent = `${stopName} · ${stopPt.distance_label || "0.00 km"}`;
        const sb = $("mapStopPointBanner");
        const z = stopPt.zone || "cruising";
        sb.className = (z === "stopping" || z === "stopped") ? "map-hud-pill approach" : "map-hud-pill";
      }

      const spdAl = mapData.speed_limit_ahead || {};
      if ($("mapSpeedAlertText")) {
        $("mapSpeedAlertText").textContent = spdAl.label || "Max Line Speed";
        $("mapLimitBadgeNum").textContent = spdAl.limit_kmh ? String(spdAl.limit_kmh) : "LIM";
        const sa = $("mapSpeedAlert");
        const alLvl = spdAl.alert_level || "normal";
        sa.className = alLvl === "overspeed" ? "map-hud-pill overspeed" : (alLvl === "approach" ? "map-hud-pill approach" : "map-hud-pill");
      }

      const sig = mapData.signal_ahead || {};
      if ($("mapSignalHud") && $("mapSignalIcon")) {
        const aspect = sig.aspect || "proceed";
        $("mapSignalName").textContent = sig.name || "Signal Ahead";
        if ($("mapSignalDist")) {
          $("mapSignalDist").textContent = sig.distance_label ? `${sig.distance_label} ahead` : "—";
        }
        $("mapSignalStatus").textContent = sig.status || "Proceed (Green) · Clear";
        const sHud = $("mapSignalHud");
        sHud.className = aspect === "stop"
          ? "map-hud-pill overspeed"
          : ((aspect === "caution" || aspect === "restricted" || aspect === "reduced") ? "map-hud-pill approach" : "map-hud-pill curve");

        // Render signal light stand (concrete plinth, striped mast, housing & lit color lamp(s))
        const standBase =
          `<ellipse cx="17" cy="55.5" rx="9" ry="1.8" fill="rgba(0,0,0,0.55)" />` +
          `<rect x="10.5" y="51.5" width="13" height="4" rx="1.2" fill="#4e5d6c" stroke="#8596a8" stroke-width="0.7" />` +
          `<rect x="15.2" y="31" width="3.6" height="21" fill="#d8e1e8" stroke="#3c4856" stroke-width="0.6" />` +
          `<rect x="15.2" y="35" width="3.6" height="3.2" fill="#1b222a" />` +
          `<rect x="15.2" y="41.5" width="3.6" height="3.2" fill="#1b222a" />` +
          `<rect x="15.2" y="48" width="3.6" height="3.2" fill="#1b222a" />` +
          `<rect x="11" y="33" width="12" height="1.6" rx="0.6" fill="#6b7b8d" />`;

        const lampSvg = (cy, on, color, glowCol) => {
          const hood = `<path d="M 13 ${cy - 0.5} A 4 3.5 0 0 1 21 ${cy - 0.5}" fill="none" stroke="#6d7c8e" stroke-width="1.1" />`;
          if (on) {
            return (
              `<circle cx="17" cy="${cy}" r="6.2" fill="${glowCol}" />` +
              `<circle cx="17" cy="${cy}" r="3.1" fill="${color}" stroke="#ffffff" stroke-width="0.55" />` +
              `<circle cx="16.1" cy="${cy - 0.9}" r="0.9" fill="rgba(255,255,255,0.85)" />` +
              hood
            );
          }
          return `<circle cx="17" cy="${cy}" r="2.7" fill="#1b222b" stroke="#2d3846" stroke-width="0.6" />` + hood;
        };

        if (sig.kind === "atc") {
          const lightCol = aspect === "stop" ? "#ff5252" : (aspect === "proceed" ? "#3ef098" : "#ffca3a");
          const glowCol = aspect === "stop" ? "rgba(255,82,82,0.42)" : (aspect === "proceed" ? "rgba(62,240,152,0.42)" : "rgba(255,202,58,0.42)");
          $("mapSignalIcon").innerHTML =
            standBase +
            `<rect x="7.5" y="2.5" width="19" height="30.5" rx="7.5" fill="#0d131a" stroke="#7d8ea1" stroke-width="1.2" />` +
            lampSvg(10.5, true, lightCol, glowCol) +
            `<rect x="9.5" y="17.5" width="15" height="11.5" rx="2.5" fill="#141e28" stroke="${lightCol}" stroke-width="1.1" />` +
            `<text x="17" y="22.1" text-anchor="middle" font-size="4.4" font-weight="700" fill="#9eb2c2" font-family="ui-monospace, monospace">ATC</text>` +
            `<text x="17" y="27.2" text-anchor="middle" font-size="6.2" font-weight="800" fill="${lightCol}" font-family="ui-monospace, monospace">${sig.limit_kmh || 0}</text>`;
        } else {
          const gOn = aspect === "proceed" || aspect === "reduced";
          const y1On = aspect === "reduced" || aspect === "caution" || aspect === "restricted";
          const y2On = aspect === "restricted";
          const rOn = aspect === "stop";
          $("mapSignalIcon").innerHTML =
            standBase +
            `<rect x="8.5" y="1.5" width="17" height="32.5" rx="8.5" fill="#0d131a" stroke="#7d8ea1" stroke-width="1.2" />` +
            lampSvg(7.2, y1On, "#ffca3a", "rgba(255,202,58,0.42)") +
            lampSvg(14.0, rOn, "#ff5252", "rgba(255,82,82,0.45)") +
            lampSvg(20.8, gOn, "#3ef098", "rgba(62,240,152,0.42)") +
            lampSvg(27.6, y2On, "#ffca3a", "rgba(255,202,58,0.42)");
        }
      }

      const gHud = $("mapGradeHud");
      const gIcon = $("mapGradeIcon");
      const gTxt = $("mapGradeText");
      if (gHud && gIcon && gTxt) {
        const kind = ahead.slope_kind || "level";
        gHud.className = kind === "uphill" ? "map-hud-pill uphill" : (kind === "downhill" ? "map-hud-pill downhill" : "map-hud-pill");
        gTxt.textContent = ahead.slope_label || "Level 0.0‰";
        if (kind === "uphill") {
          gIcon.innerHTML = `<polygon points="3,15 23,15 23,5" fill="rgba(230,172,86,0.22)" /><line x1="3" y1="15" x2="23" y2="5" stroke="#e6ac56" stroke-width="2.2" stroke-linecap="round" /><polyline points="17,4 23,5 21,11" fill="none" stroke="#e6ac56" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />`;
        } else if (kind === "downhill") {
          gIcon.innerHTML = `<polygon points="3,5 3,15 23,15" fill="rgba(102,179,230,0.22)" /><line x1="3" y1="5" x2="23" y2="15" stroke="#66b3e6" stroke-width="2.2" stroke-linecap="round" /><polyline points="17,15 23,15 21,9" fill="none" stroke="#66b3e6" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />`;
        } else {
          gIcon.innerHTML = `<line x1="2" y1="11" x2="24" y2="11" stroke="#9fb2ae" stroke-width="2.2" stroke-linecap="round" /><line x1="6" y1="14" x2="20" y2="14" stroke="rgba(159,178,174,0.4)" stroke-width="1.2" />`;
        }
      }
      const cHud = $("mapCurveHud");
      const cIcon = $("mapCurveIcon");
      const cTxt = $("mapCurveText");
      if (cHud && cIcon && cTxt) {
        const dir = ahead.curve_dir || "straight";
        cHud.className = dir !== "straight" ? "map-hud-pill curve" : "map-hud-pill";
        cTxt.textContent = ahead.curve_label || "Straight Ahead";
        if (dir === "left") {
          cIcon.innerHTML = `<path d="M 14 16 Q 14 8 5 4" fill="none" stroke="#68c5a8" stroke-width="2" stroke-linecap="round" /><path d="M 18 16 Q 18 6 8 2" fill="none" stroke="rgba(104,197,168,0.45)" stroke-width="1.4" stroke-linecap="round" /><polyline points="5,9 4,3.5 10,3" fill="none" stroke="#68c5a8" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />`;
        } else if (dir === "right") {
          cIcon.innerHTML = `<path d="M 8 16 Q 8 8 17 4" fill="none" stroke="#68c5a8" stroke-width="2" stroke-linecap="round" /><path d="M 4 16 Q 4 6 14 2" fill="none" stroke="rgba(104,197,168,0.45)" stroke-width="1.4" stroke-linecap="round" /><polyline points="12,3 18,3.5 17,9" fill="none" stroke="#68c5a8" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />`;
        } else {
          cIcon.innerHTML = `<line x1="8" y1="16" x2="8" y2="3" stroke="#9fb2ae" stroke-width="2" stroke-linecap="round" /><line x1="14" y1="16" x2="14" y2="3" stroke="#9fb2ae" stroke-width="2" stroke-linecap="round" /><polyline points="5,6 11,1.5 17,6" fill="none" stroke="#9fb2ae" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />`;
        }
      }

      clampMapView();
    }

    function apiUrl(path) {
      return API_BASE ? `${API_BASE}${path}` : path;
    }

    async function api(path, body = null, baseOverride = null) {
      const target = baseOverride !== null ? `${baseOverride}${path}` : apiUrl(path);
      const opts = body === null
        ? { method: "GET" }
        : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
      const res = await fetch(target, opts);
      return await res.json();
    }

    function copyChip(el, text) {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).catch(() => {});
      }
      const prev = el.textContent;
      el.textContent = "Copied!";
      setTimeout(() => { el.textContent = prev; }, 1100);
    }

    function setViewOnly(enabled) {
      const app = document.querySelector(".app");
      app.classList.toggle("view-only", enabled);
      $("btnViewMode").textContent = enabled ? "Show Controls" : "Cockpit View";
      $("btnViewMode").className = enabled ? "pill pill-btn on" : "pill pill-btn";
    }

    function applyConnectionMeta(meta) {
      if (!meta) return;
      const appMeta = meta.app || {};
      if ($("btnCheckUpdates") && appMeta.version && !$("btnCheckUpdates").dataset.checked) {
        $("btnCheckUpdates").textContent = `v${appMeta.version}`;
      }
      if (meta.read_only) {
        if ($("btnQuitApp")) $("btnQuitApp").style.display = "none";
      }
      const ts = meta.tailscale || {};
      if (ts.running && (ts.ip || ts.dns_name)) {
        $("tailscalePill").textContent = `Tailscale: ${ts.ip || ts.dns_name}`;
        $("tailscalePill").className = "pill on";
      } else if (ts.available) {
        $("tailscalePill").textContent = "Tailscale: Idle";
        $("tailscalePill").className = "pill";
      } else {
        $("tailscalePill").textContent = "Tailscale: LAN Ready";
        $("tailscalePill").className = "pill";
      }

      $("listenBadge").textContent = `Listen: ${meta.listen_host || "0.0.0.0"}:${meta.listen_port || 8765}`;
      const vc = Number(meta.viewer_count || 0);
      $("viewerBadge").textContent = `Viewers: ${vc}`;
      $("viewerBadge").className = vc > 1 ? "pill on" : "pill";

      // Populate RetroArch host presets including this machine's Tailscale IP and peers
      const raSel = $("retroarchPreset");
      const currentRa = $("retroarchHost").value.trim() || "127.0.0.1";
      const raOpts = meta.retroarch_options || [{ label: "This Machine (127.0.0.1)", host: "127.0.0.1" }];
      raSel.innerHTML = raOpts.map((o) => `<option value="${o.host}">${o.label}</option>`).join("") + `<option value="__custom__">Custom IP / Hostname...</option>`;
      raSel.value = raOpts.some((o) => o.host === currentRa) ? currentRa : "__custom__";

      // Populate Host Connection Options (This host's Tailscale IP, MagicDNS, LAN, saved hosts)
      const hostSel = $("hostConnSelect");
      const hOpts = meta.host_options || [];
      hostSel.innerHTML = hOpts.map((o) => `<option value="${o.url || ""}">${o.label}</option>`).join("");
      hostSel.value = API_BASE;

      // Render Share URL chips
      const strip = $("lanStrip");
      const chips = [];
      for (const u of (meta.lan_urls || meta.urls || [])) {
        chips.push(`<code class="url-chip" data-copy="${u}" title="Copy LAN / Local URL">${u}</code>`);
      }
      for (const u of (ts.urls || [])) {
        chips.push(`<code class="url-chip ts" data-copy="${u}" title="Copy Tailscale Remote URL">Tailscale: ${u}</code>`);
      }
      for (const vu of (ts.view_urls || [])) {
        chips.push(`<code class="url-chip ts" data-copy="${vu}" title="Copy Tailscale Cockpit View URL">Cockpit: ${vu}</code>`);
        break;
      }
      const serveHint = ts.serve_cmd ? `<div style="width:100%;font-size:0.74rem;color:var(--muted)">HTTPS PWA over Tailscale: <code style="color:var(--text)">${ts.serve_cmd}</code></div>` : "";
      strip.innerHTML = `<span>Share / Open on Another Device (click to copy):</span>${chips.join("")}${serveHint}`;
      strip.querySelectorAll("[data-copy]").forEach((el) => {
        el.addEventListener("click", () => copyChip(el, el.dataset.copy));
      });

      // Render Tailscale Peers
      const peerList = $("peerList");
      const peers = ts.peers || [];
      if (!peers.length) {
        const selfSummary = ts.ip ? `This host is active on Tailscale at <strong>${ts.ip}</strong>${ts.dns_name ? ` (${ts.dns_name})` : ""}. No other peers returned.` : "No Tailscale peers detected. Ensure Tailscale is signed in on both machines.";
        peerList.innerHTML = `<div class="profile-meta">${selfSummary}</div>`;
      } else {
        peerList.innerHTML = peers.map((p) => `
          <div class="peer-item">
            <div class="peer-meta">
              <span class="peer-dot ${p.online ? "online" : ""}"></span>
              <div>
                <div style="font-weight:600;color:var(--text)">${p.name}</div>
                <div style="font-size:0.75rem;color:var(--muted)">${p.ip}${p.os ? " · " + p.os : ""}${p.online ? " · Online" : " · Offline"}</div>
              </div>
            </div>
            <div style="display:flex;gap:6px">
              <button class="btn sm" type="button" data-ra-ip="${p.ip}">RetroArch Target</button>
              <button class="btn sm" type="button" data-host-url="http://${p.ip}:${meta.listen_port || 8765}">Connect UI</button>
            </div>
          </div>
        `).join("");
        peerList.querySelectorAll("[data-ra-ip]").forEach((btn) => {
          btn.addEventListener("click", () => {
            $("retroarchHost").value = btn.dataset.raIp;
            raSel.value = raOpts.some((o) => o.host === btn.dataset.raIp) ? btn.dataset.raIp : "__custom__";
            $("connStatusText").textContent = `RetroArch Target IP set to ${btn.dataset.raIp}`;
          });
        });
        peerList.querySelectorAll("[data-host-url]").forEach((btn) => {
          btn.addEventListener("click", () => {
            $("hostConnInput").value = btn.dataset.hostUrl;
            connectToHost(btn.dataset.hostUrl);
          });
        });
      }
    }

    function connectEvents() {
      if (EVENT_SOURCE) {
        EVENT_SOURCE.close();
        EVENT_SOURCE = null;
      }
      const es = new EventSource(apiUrl("/api/events"));
      EVENT_SOURCE = es;
      es.onopen = () => {
        $("linkLatencyPill").textContent = API_BASE ? `Live: ${API_BASE.replace(/^https?:\/\//, "")}` : "SSE Connected";
        $("linkLatencyPill").className = "pill on";
        api("/api/state").then((d) => {
          if (d && d.meta) { META = d.meta; applyConnectionMeta(META); }
          if (d && d.state) updateUI(d.state);
        }).catch(() => {});
      };
      es.onerror = () => {
        $("linkLatencyPill").textContent = "Reconnecting...";
        $("linkLatencyPill").className = "pill warn";
      };
      es.onmessage = (e) => {
        try {
          const msg = JSON.parse(e.data);
          if (msg.type === "snapshot" && msg.state) updateUI(msg.state);
        } catch (_err) {}
      };
    }

    async function connectToHost(rawUrl) {
      let clean = (rawUrl || "").trim().replace(/\/+$/, "");
      if (clean && !/^https?:\/\//i.test(clean)) clean = `http://${clean}`;
      const t0 = performance.now();
      $("connStatusText").textContent = `Connecting to ${clean || window.location.origin}...`;
      try {
        const data = await api("/api/state", null, clean);
        const ms = Math.round(performance.now() - t0);
        API_BASE = clean;
        META = data.meta;
        renderProfileOptions(data.state.profile_id);
        applyConnectionMeta(META);
        updateUI(data.state);
        connectEvents();
        $("connStatusText").textContent = `Connected to ${clean || window.location.origin} (${ms} ms)`;
      } catch (err) {
        $("connStatusText").textContent = `Connection failed for ${clean || "local origin"}: ${err.message || err}`;
      }
    }

    async function boot() {
      initGaugeSvg();
      const qs = new URLSearchParams(window.location.search);
      const urlViewOnly = qs.get("view") === "1" || qs.get("readonly") === "1";
      const qsHost = (qs.get("host") || "").trim().replace(/\/+$/, "");
      if (qsHost) {
        API_BASE = /^https?:\/\//i.test(qsHost) ? qsHost : `http://${qsHost}`;
        $("hostConnInput").value = API_BASE;
      }

      const data = await api("/api/state");
      META = data.meta;
      $("platformBadge").textContent = `${META.platform} · ${META.default_backend}`;
      if (META.pine && META.pine.enabled === true) {
        $("pinePill").textContent = META.pine.socket_exists ? "PCSX2 PINE: Ready" : "PCSX2 PINE: Enabled";
        $("pinePill").className = META.pine.socket_exists ? "pill on" : "pill";
      } else {
        $("pinePill").textContent = "PCSX2 PINE: Off";
      }

      const lockControls = Boolean(META.read_only);
      setViewOnly(urlViewOnly || lockControls);
      if (lockControls) {
        $("btnViewMode").style.display = "none";
      } else {
        $("btnViewMode").addEventListener("click", () => {
          const isView = document.querySelector(".app").classList.contains("view-only");
          setViewOnly(!isView);
        });
      }

      selectedController = "auto";
      renderGameOptions(data.state.game_id || "");
      renderProfileOptions(data.state.profile_id);
      applyConnectionMeta(META);
      updateUI(data.state);

      async function runDetect(silent = false) {
        if (!silent) $("detectSummary").textContent = "Probing PCSX2, RetroArch & emulator processes...";
        try {
          const res = await api(`/api/detect?controller=${encodeURIComponent(selectedController)}`);
          if (res && res.detection) applyDetectionBanner(res.detection, Boolean(res.state && res.state.running), !silent);
        } catch (_err) {}
      }
      $("btnAutoDetect").addEventListener("click", () => runDetect(false));
      runDetect(true);
      setInterval(() => {
        if ($("chkAutoFollow").checked) runDetect(true);
      }, 3000);

      $("retroarchPreset").addEventListener("change", (e) => {
        if (e.target.value && e.target.value !== "__custom__") {
          $("retroarchHost").value = e.target.value;
        }
      });
      $("retroarchHost").addEventListener("input", () => {
        const val = $("retroarchHost").value.trim();
        const raSel = $("retroarchPreset");
        raSel.value = [...raSel.options].some((o) => o.value === val) ? val : "__custom__";
      });

      $("hostConnSelect").addEventListener("change", (e) => {
        $("hostConnInput").value = e.target.value;
      });
      $("btnConnectHost").addEventListener("click", () => connectToHost($("hostConnInput").value));
      $("btnTestConn").addEventListener("click", async () => {
        let clean = ($("hostConnInput").value || "").trim().replace(/\/+$/, "");
        if (clean && !/^https?:\/\//i.test(clean)) clean = `http://${clean}`;
        const t0 = performance.now();
        try {
          const info = await api("/api/connection", null, clean);
          const ms = Math.round(performance.now() - t0);
          $("connStatusText").textContent = `Reachable: ${clean || window.location.origin} (${ms} ms · ${info.viewer_count || 0} viewer(s))`;
        } catch (err) {
          $("connStatusText").textContent = `Unreachable (${clean || "local"}): ${err.message || err}`;
        }
      });
      $("btnSaveHost").addEventListener("click", async () => {
        const url = $("hostConnInput").value.trim();
        if (!url) return;
        const res = await api("/api/connection/save", { label: url.replace(/^https?:\/\//, ""), url });
        if (res.connection && META) {
          Object.assign(META, res.connection);
          applyConnectionMeta(META);
          $("connStatusText").textContent = `Saved host ${url}`;
        }
      });
      $("btnRefreshConn").addEventListener("click", async () => {
        const conn = await api("/api/connection");
        if (META) {
          Object.assign(META, conn);
          applyConnectionMeta(META);
          $("connStatusText").textContent = "Refreshed network interfaces & Tailscale peers.";
        }
      });

      document.querySelectorAll("#controllerTabs .seg-tab").forEach((btn) => {
        btn.addEventListener("click", () => {
          document.querySelectorAll("#controllerTabs .seg-tab").forEach((b) => b.classList.remove("active"));
          btn.classList.add("active");
          selectedController = btn.dataset.ctrl;
          renderGameOptions($("gameSelect").value);
          renderProfileOptions($("profileSelect").value);
        });
      });

      $("gameSelect").addEventListener("change", () => {
        const gid = $("gameSelect").value;
        if (gid === "__auto__") {
          $("profileSelect").value = "auto";
          runDetect(false);
        } else {
          const g = (META.games || []).find((x) => x.id === gid);
          if (g && [...$("profileSelect").options].some((o) => o.value === g.profile_id)) {
            $("profileSelect").value = g.profile_id;
          }
        }
        updateProfileMeta();
        if (gid !== "__auto__") {
          api("/api/route", { game_id: gid, profile_id: $("profileSelect").value }).then((r) => { if (r && r.state) updateUI(r.state); }).catch(() => {});
        } else {
          renderRouteOptions("");
        }
      });

      $("profileSelect").addEventListener("change", () => {
        syncGameFromProfile($("profileSelect").value);
        updateProfileMeta();
        api("/api/route", {
          game_id: $("gameSelect").value === "__auto__" || $("gameSelect").value === "__custom__" ? "" : $("gameSelect").value,
          profile_id: $("profileSelect").value,
        }).then((r) => { if (r && r.state) updateUI(r.state); }).catch(() => {});
      });

      $("routeSelect").addEventListener("change", async () => {
        const res = await api("/api/route", { route_id: $("routeSelect").value });
        if (res.state) updateUI(res.state);
      });
      document.querySelectorAll("[data-pax-preset]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const res = await api("/api/route", { route_id: $("routeSelect").value, load_preset: btn.dataset.paxPreset });
          if (res.state) updateUI(res.state);
        });
      });
      $("btnPaxMinus").addEventListener("click", async () => {
        const res = await api("/api/route", { route_id: $("routeSelect").value, delta: -25 });
        if (res.state) updateUI(res.state);
      });
      $("btnPaxPlus").addEventListener("click", async () => {
        const res = await api("/api/route", { route_id: $("routeSelect").value, delta: 25 });
        if (res.state) updateUI(res.state);
      });

      const mapVp = $("routeMapViewport");
      if (mapVp) {
        mapVp.addEventListener("wheel", (e) => {
          e.preventDefault();
          const rect = mapVp.getBoundingClientRect();
          const fx = rect.width > 0 ? Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width)) : 0.5;
          const fy = rect.height > 0 ? Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height)) : 0.5;
          const factor = e.deltaY < 0 ? 1.22 : (1 / 1.22);
          zoomMapAt(MAP_ZOOM * factor, fx, fy);
        }, { passive: false });

        let dragging = false;
        let movedPx = 0;
        let lastX = 0;
        let lastY = 0;
        mapVp.addEventListener("pointerdown", (e) => {
          dragging = true;
          movedPx = 0;
          lastX = e.clientX;
          lastY = e.clientY;
          mapVp.classList.add("dragging");
          if (mapVp.setPointerCapture) mapVp.setPointerCapture(e.pointerId);
        });
        mapVp.addEventListener("pointermove", (e) => {
          if (!dragging || MAP_ZOOM <= 1.0) return;
          const rect = mapVp.getBoundingClientRect();
          if (rect.width <= 0 || rect.height <= 0) return;
          const dx = e.clientX - lastX;
          const dy = e.clientY - lastY;
          lastX = e.clientX;
          lastY = e.clientY;
          movedPx += Math.hypot(dx, dy);
          MAP_PAN_X -= dx * (MAP_W / MAP_ZOOM) / rect.width;
          MAP_PAN_Y -= dy * (MAP_H / MAP_ZOOM) / rect.height;
          if (movedPx > 6 && MAP_FOLLOW) {
            MAP_FOLLOW = false;
            $("btnMapFollow").classList.remove("on");
          }
          clampMapView();
        });
        const stopDrag = (e) => {
          dragging = false;
          mapVp.classList.remove("dragging");
          if (mapVp.releasePointerCapture && e.pointerId !== undefined) {
            try { mapVp.releasePointerCapture(e.pointerId); } catch (_err) {}
          }
        };
        mapVp.addEventListener("pointerup", stopDrag);
        mapVp.addEventListener("pointercancel", stopDrag);

        $("mapStationsLayer").addEventListener("click", async (e) => {
          if (movedPx > 6) return;
          const g = e.target.closest ? e.target.closest(".map-station") : null;
          if (!g) return;
          const idx = Number(g.dataset.stIdx);
          if (!Number.isFinite(idx)) return;
          const res = await api("/api/route", { route_id: $("routeSelect").value, station_index: idx });
          if (res.state) updateUI(res.state);
        });
      }
      $("btnMapZoomIn").addEventListener("click", () => {
        if (MAP_FOLLOW && LAST_MAP_DATA) {
          MAP_ZOOM = Math.min(6.0, MAP_ZOOM * 1.35);
          const vw = MAP_W / MAP_ZOOM;
          const vh = MAP_H / MAP_ZOOM;
          MAP_PAN_X = Number(LAST_MAP_DATA.x) - vw * 0.5;
          MAP_PAN_Y = Number(LAST_MAP_DATA.y) - vh * 0.5;
          clampMapView();
        } else {
          zoomMapAt(MAP_ZOOM * 1.35, 0.5, 0.5);
        }
      });
      $("btnMapZoomOut").addEventListener("click", () => zoomMapAt(MAP_ZOOM / 1.35, 0.5, 0.5));
      $("btnMapReset").addEventListener("click", () => {
        MAP_ZOOM = 1.0;
        MAP_PAN_X = 0.0;
        MAP_PAN_Y = 0.0;
        clampMapView();
      });
      $("btnMapFollow").addEventListener("click", () => {
        MAP_FOLLOW = !MAP_FOLLOW;
        $("btnMapFollow").classList.toggle("on", MAP_FOLLOW);
        if (MAP_FOLLOW && LAST_MAP_DATA && MAP_ZOOM > 1.05) {
          const vw = MAP_W / MAP_ZOOM;
          const vh = MAP_H / MAP_ZOOM;
          MAP_PAN_X = Number(LAST_MAP_DATA.x) - vw * 0.5;
          MAP_PAN_Y = Number(LAST_MAP_DATA.y) - vh * 0.5;
          clampMapView();
        }
      });

      $("btnStart").addEventListener("click", async () => {
        const res = await api("/api/start", {
          profile_id: $("profileSelect").value,
          game_id: $("gameSelect").value,
          route_id: $("routeSelect").value,
          auto_follow: $("chkAutoFollow").checked,
          controller: selectedController,
          backend: $("backendSelect").value,
          retroarch_host: $("retroarchHost").value.trim() || "127.0.0.1",
          leds: $("chkLeds").checked,
          rumble: $("chkRumble").checked,
          pedal_as_c: $("chkPedal").checked,
          pulse_ms: Number($("pulseMs").value || 70),
          gap_ms: Number($("gapMs").value || 65),
          translate_mode: $("translateSelect").value,
          translate_engine: $("translateEngine").value,
        });
        if (res.state) updateUI(res.state);
      });

      async function pushTranslationConfig() {
        const res = await api("/api/translate/config", {
          mode: $("translateSelect").value,
          engine: $("translateEngine").value,
        });
        if (res.state) updateUI(res.state);
      }
      $("translateSelect").addEventListener("change", pushTranslationConfig);
      $("translateEngine").addEventListener("change", pushTranslationConfig);
      $("btnTranslateNow").addEventListener("click", async () => {
        $("transSourceLabel").textContent = "Capturing emulator screen & translating...";
        const res = await api("/api/translate", {});
        if (res.state) updateUI(res.state);
      });
      $("btnEnableRaAi").addEventListener("click", async () => {
        const res = await api("/api/retroarch-ai-enable", { mode: "0" });
        if (res.state) updateUI(res.state);
        $("diagLog").textContent = res.ok
          ? `RetroArch AI Service Image Overlay enabled in:\n${res.path}\nURL: ${res.url} (mode=${res.mode})`
          : `Failed: ${res.error || "Unknown error"}`;
      });

      populateSpeechVoices();
      if ("speechSynthesis" in window && "onvoiceschanged" in window.speechSynthesis) {
        window.speechSynthesis.onvoiceschanged = populateSpeechVoices;
      }
      try {
        const savedRate = localStorage.getItem("taito_cab_voice_rate");
        if (savedRate && [...$("voiceRateSelect").options].some((o) => o.value === savedRate)) {
          $("voiceRateSelect").value = savedRate;
        }
        if (localStorage.getItem("taito_cab_speak_aloud") === "1") {
          $("chkSpeakTrans").checked = true;
        }
      } catch (_e) {}
      $("voiceSelect").addEventListener("change", () => {
        try { localStorage.setItem("taito_cab_voice_uri", $("voiceSelect").value); } catch (_e) {}
      });
      $("voiceRateSelect").addEventListener("change", () => {
        try { localStorage.setItem("taito_cab_voice_rate", $("voiceRateSelect").value); } catch (_e) {}
      });
      $("chkSpeakTrans").addEventListener("change", () => {
        try { localStorage.setItem("taito_cab_speak_aloud", $("chkSpeakTrans").checked ? "1" : "0"); } catch (_e) {}
      });
      $("btnTestVoice").addEventListener("click", () => {
        const cur = LAST_STATE && LAST_STATE.translation && LAST_STATE.translation.text;
        speakTranslatedText(cur || "Departure signal clear. All clear to depart.");
      });

      $("btnStop").addEventListener("click", async () => {
        const res = await api("/api/stop", {});
        if (res.state) updateUI(res.state);
      });

      $("btnLampTest").addEventListener("click", () => {
        UI_LAMP_TEST = !UI_LAMP_TEST;
        $("btnLampTest").textContent = UI_LAMP_TEST ? "Exit Lamp Test" : "Lamp Test";
        $("btnLampTest").className = UI_LAMP_TEST ? "pill pill-btn on" : "pill pill-btn";
        if (LAST_STATE) {
          updateUI(LAST_STATE);
        } else {
          api("/api/state").then((d) => { if (d && d.state) updateUI(d.state); }).catch(() => {});
        }
      });

      async function triggerHardwareTest(probeAll) {
        const b1 = $("btnLedTest"), b2 = $("btnProbeHwBits");
        b1.disabled = true;
        b2.disabled = true;
        const startMsg = probeAll
          ? "Probing all non-rumble output bits on hardware for 2.5s..."
          : "Running hardware LED & rumble sweep...";
        $("diagLog").textContent = startMsg;
        $("gameBanner").textContent = startMsg;
        try {
          const res = await api("/api/led-test", probeAll ? { probe_all: true } : {});
          const outMsg = res.message || res.error || JSON.stringify(res);
          $("diagLog").textContent = outMsg;
          if (!res.ok) {
            $("gameBanner").textContent = `LED Test: ${outMsg}`;
          } else if (LAST_STATE) {
            updateUI(LAST_STATE);
          }
        } catch (err) {
          const errMsg = `LED Test request failed: ${err.message || err}`;
          $("diagLog").textContent = errMsg;
          $("gameBanner").textContent = errMsg;
        } finally {
          b1.disabled = false;
          b2.disabled = false;
        }
      }

      $("btnLedTest").addEventListener("click", () => triggerHardwareTest(false));
      $("btnProbeHwBits").addEventListener("click", () => triggerHardwareTest(true));

      $("btnRaInstall").addEventListener("click", async () => {
        const res = await api("/api/retroarch-install", {});
        $("diagLog").textContent = `Installed ${res.count} RetroArch config files into:\n${res.path}`;
      });

      $("btnSetupCheck").addEventListener("click", async () => {
        $("diagLog").textContent = "Checking platform drivers, USB, and emulators...";
        const res = await api("/api/setup-check", {});
        $("diagLog").textContent = res.output || "Done.";
      });

      if ($("btnCheckUpdates")) {
        let pendingUpdate = null;
        $("btnCheckUpdates").addEventListener("click", async () => {
          const btn = $("btnCheckUpdates");
          if (pendingUpdate && pendingUpdate.update_available && pendingUpdate.can_self_update) {
            if (!window.confirm(`Install Taito Controller Adapter v${pendingUpdate.latest_version} from GitHub and restart?`)) {
              return;
            }
            btn.disabled = true;
            btn.textContent = "Updating...";
            $("diagLog").textContent = `Downloading v${pendingUpdate.latest_version} from GitHub...`;
            try {
              const res = await api("/api/app/update-install", {});
              $("diagLog").textContent = res.message || res.error || JSON.stringify(res);
              $("gameBanner").textContent = res.ok ? `Updated to v${res.installed_version} — restarting...` : `Update failed: ${res.error}`;
              if (res.ok) {
                setTimeout(() => window.location.reload(), 2600);
              }
            } catch (err) {
              $("diagLog").textContent = `Update failed: ${err.message || err}`;
            } finally {
              btn.disabled = false;
            }
            return;
          }

          btn.disabled = true;
          btn.textContent = "Checking...";
          try {
            const info = await api("/api/app/update-check");
            btn.dataset.checked = "1";
            if (!info.ok) {
              btn.textContent = "Update Check Failed";
              $("diagLog").textContent = info.error || "Could not reach GitHub Releases.";
            } else if (info.update_available) {
              pendingUpdate = info;
              btn.className = "pill pill-btn on";
              btn.textContent = info.can_self_update ? `Update → v${info.latest_version}` : `New: v${info.latest_version}`;
              $("diagLog").textContent = `Update available: v${info.current_version} → v${info.latest_version}\n${info.release_url}\n` +
                (info.can_self_update ? "Click the green Update button again to install & restart." : "Download latest installer from GitHub Releases.");
            } else {
              btn.className = "pill pill-btn";
              btn.textContent = `Up to date (v${info.current_version})`;
              $("diagLog").textContent = `Taito Cab Studio v${info.current_version} is up to date (${info.release_url}).`;
            }
          } catch (err) {
            btn.textContent = "Updates";
            $("diagLog").textContent = `Update check error: ${err.message || err}`;
          } finally {
            btn.disabled = false;
          }
        });
      }

      if ($("btnThemeToggle")) {
        const applyUiTheme = (themeName) => {
          const t = themeName === "goldengate" ? "goldengate" : "liquid";
          document.body.dataset.theme = t;
          $("btnThemeToggle").textContent = t === "goldengate" ? "Theme: Golden Gate" : "Theme: Liquid Glass";
          $("btnThemeToggle").className = t === "goldengate" ? "pill pill-btn on" : "pill pill-btn";
          try { localStorage.setItem("taito_cab_ui_theme", t); } catch (_e) {}
        };
        try {
          applyUiTheme(localStorage.getItem("taito_cab_ui_theme") || "liquid");
        } catch (_e) {
          applyUiTheme("liquid");
        }
        $("btnThemeToggle").addEventListener("click", () => {
          const next = document.body.dataset.theme === "goldengate" ? "liquid" : "goldengate";
          applyUiTheme(next);
        });
      }

      if ($("btnQuitApp")) {
        $("btnQuitApp").addEventListener("click", async () => {
          $("btnQuitApp").disabled = true;
          $("gameBanner").textContent = "Stopping controller bridge and closing Taito Cab Studio...";
          try {
            await api("/api/app/shutdown", {});
          } catch (_e) {}
          $("bridgePill").textContent = "Stopped";
          $("bridgePill").className = "pill";
          $("gameBanner").textContent = "Taito Cab Studio stopped cleanly. You may close this window.";
          setTimeout(() => { try { window.close(); } catch (_e) {} }, 250);
        });
      }

      connectEvents();
    }

    boot();
  </script>
</body>
</html>
"""


def make_gui_handler(controller: BridgeController, port: int):
    class GuiRequestHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def _send_bytes(self, status: int, content_type: str, data: bytes) -> None:
            try:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                return

        def do_OPTIONS(self) -> None:
            try:
                self.send_response(HTTPStatus.NO_CONTENT)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.end_headers()
            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                return

        def _send_json(self, status: int, payload: object) -> None:
            self._send_bytes(status, "application/json; charset=utf-8", json.dumps(payload, default=str).encode("utf-8"))

        def _read_json(self) -> dict[str, object]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            if not raw:
                return {}
            parsed = json.loads(raw.decode("utf-8"))
            return parsed if isinstance(parsed, dict) else {}

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", _INDEX_HTML.encode("utf-8"))
                return
            if path == "/manifest.webmanifest":
                self._send_bytes(HTTPStatus.OK, "application/manifest+json; charset=utf-8", _MANIFEST_JSON.encode("utf-8"))
                return
            if path == "/icon.svg":
                self._send_bytes(HTTPStatus.OK, "image/svg+xml; charset=utf-8", _ICON_SVG.encode("utf-8"))
                return
            if path == "/api/state":
                actual_port = port or int(self.server.server_address[1])
                self._send_json(
                    HTTPStatus.OK,
                    {"state": controller.snapshot(), "meta": controller.metadata(actual_port)},
                )
                return
            if path == "/api/connection":
                actual_port = port or int(self.server.server_address[1])
                self._send_json(HTTPStatus.OK, controller.connection_summary(actual_port))
                return
            if path == "/api/detect":
                from urllib.parse import parse_qs

                qs = parse_qs(self.path.split("?", 1)[1]) if "?" in self.path else {}
                ctrl = (qs.get("controller") or ["auto"])[0]
                det = controller.detect_now(controller=ctrl)
                self._send_json(HTTPStatus.OK, {"ok": True, "detection": det, "state": controller.snapshot()})
                return
            if path == "/api/setup-check":
                self._send_json(HTTPStatus.OK, controller.run_setup_check())
                return
            if path == "/api/app/info":
                actual_port = port or int(self.server.server_address[1])
                self._send_json(HTTPStatus.OK, controller.metadata(actual_port).get("app", {}))
                return
            if path == "/api/app/update-check":
                self._send_json(HTTPStatus.OK, check_for_updates())
                return
            if path == "/api/events":
                q = None
                idle_ticks = 0
                try:
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    q = controller.subscribe()
                    while True:
                        try:
                            msg = q.get(timeout=1.0)
                            idle_ticks = 0
                            self.wfile.write(f"data: {msg}\n\n".encode("utf-8"))
                            self.wfile.flush()
                        except queue.Empty:
                            idle_ticks += 1
                            if idle_ticks >= 10:
                                idle_ticks = 0
                                self.wfile.write(b": keepalive\n\n")
                                self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                    pass
                finally:
                    if q is not None:
                        controller.unsubscribe(q)
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown path: {path}"})

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            try:
                body = self._read_json()
                if controller._read_only and path in (
                    "/api/start",
                    "/api/stop",
                    "/api/led-test",
                    "/api/retroarch-install",
                    "/api/translate",
                    "/api/translate/config",
                    "/api/retroarch-ai-enable",
                    "/api/app/update-install",
                    "/api/app/shutdown",
                    "/api/app/launch-agent",
                    "/api/app/open-window",
                ):
                    self._send_json(
                        HTTPStatus.FORBIDDEN,
                        {"ok": False, "error": "GUI server is locked in view-only mode (--gui-read-only)."},
                    )
                    return
                if path == "/api/app/open-window":
                    actual_port = port or int(self.server.server_address[1])
                    mode = open_studio_window(f"http://127.0.0.1:{actual_port}/")
                    self._send_json(HTTPStatus.OK, {"ok": True, "mode": mode})
                    return
                if path == "/api/app/launch-agent":
                    actual_port = port or int(self.server.server_address[1])
                    enabled = bool(body.get("enabled", True))
                    res = set_launch_agent_enabled(enabled, gui_port=actual_port)
                    self._send_json(HTTPStatus.OK, res)
                    return
                if path == "/api/app/update-install":
                    res = install_update_from_release()
                    self._send_json(HTTPStatus.OK, res)
                    if res.get("ok") and res.get("restart_required"):
                        def _delayed_restart() -> None:
                            time.sleep(0.45)
                            try:
                                controller.stop_bridge()
                                controller.stop_translation()
                                self.server.shutdown()
                                self.server.server_close()
                            except OSError:
                                pass
                            restart_current_process()

                        threading.Thread(target=_delayed_restart, daemon=True).start()
                    return
                if path == "/api/app/shutdown":
                    self._send_json(HTTPStatus.OK, {"ok": True, "message": "Shutting down Taito Cab Studio..."})

                    def _delayed_shutdown() -> None:
                        time.sleep(0.15)
                        controller.stop_bridge()
                        controller.stop_translation()
                        self.server.shutdown()

                    threading.Thread(target=_delayed_shutdown, daemon=True).start()
                    return
                if path == "/api/start":
                    self._send_json(HTTPStatus.OK, {"ok": True, "state": controller.start_bridge(body)})
                    return
                if path == "/api/stop":
                    self._send_json(HTTPStatus.OK, {"ok": True, "state": controller.stop_bridge()})
                    return
                if path == "/api/led-test":
                    self._send_json(
                        HTTPStatus.OK,
                        controller.run_led_test(probe_all=bool(body.get("probe_all", False))),
                    )
                    return
                if path == "/api/retroarch-install":
                    self._send_json(HTTPStatus.OK, controller.install_retroarch_configs())
                    return
                if path == "/api/connection/save":
                    if controller._read_only:
                        self._send_json(
                            HTTPStatus.FORBIDDEN,
                            {"ok": False, "error": "GUI server is locked in view-only mode (--gui-read-only)."},
                        )
                        return
                    actual_port = port or int(self.server.server_address[1])
                    controller.save_custom_host(
                        str(body.get("label") or ""),
                        str(body.get("url") or ""),
                    )
                    self._send_json(HTTPStatus.OK, {"ok": True, "connection": controller.connection_summary(actual_port)})
                    return
                if path == "/api/detect":
                    det = controller.detect_now(
                        controller=str(body.get("controller") or "auto"),
                        retroarch_cmd_host=body.get("retroarch_cmd_host"),  # type: ignore[arg-type]
                    )
                    self._send_json(HTTPStatus.OK, {"ok": True, "detection": det, "state": controller.snapshot()})
                    return
                if path == "/api/setup-check":
                    self._send_json(HTTPStatus.OK, controller.run_setup_check())
                    return
                if path == "/api/route":
                    if controller._read_only:
                        self._send_json(
                            HTTPStatus.FORBIDDEN,
                            {"ok": False, "error": "GUI server is locked in view-only mode (--gui-read-only)."},
                        )
                        return
                    self._send_json(HTTPStatus.OK, {"ok": True, "state": controller.set_route(body)})
                    return
                if path == "/api/translate/config":
                    self._send_json(HTTPStatus.OK, {"ok": True, "state": controller.configure_translation(body)})
                    return
                if path == "/api/translate":
                    pref = str(body.get("emulator") or "") or None
                    res = controller.translate_now(preferred_emulator=pref)
                    self._send_json(HTTPStatus.OK, res)
                    return
                if path == "/api/retroarch-ai-enable":
                    mode = str(body.get("mode") or "0")
                    self._send_json(HTTPStatus.OK, controller.enable_retroarch_ai_service(mode=mode))
                    return
                if path == "/api/ai-service":
                    engine = str(controller.snapshot().get("translation", {}).get("engine", "auto"))  # type: ignore[union-attr]
                    ai_res = process_ai_service_request(body, mode=engine)
                    controller._record_translation_result(
                        {
                            "source": "RetroArch AI Service",
                            "text": ai_res.get("text", ""),
                            "lines": ai_res.get("lines", []),
                            "error": ai_res.get("error", ""),
                        }
                    )
                    self._send_json(HTTPStatus.OK, ai_res)
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})
            except (ValueError, KeyError, OSError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})

    return GuiRequestHandler


class _GuiHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer that suppresses noisy tracebacks on benign client socket resets."""

    def handle_error(self, request: object, client_address: object) -> None:
        exc = sys.exc_info()[1]
        benign_errnos = {
            errno.EPIPE,
            errno.ECONNRESET,
            getattr(errno, "ECONNABORTED", errno.ECONNRESET),
            errno.ETIMEDOUT,
        }
        if isinstance(exc, (BrokenPipeError, ConnectionResetError, TimeoutError, EOFError)):
            return
        if isinstance(exc, OSError) and exc.errno in benign_errnos:
            return
        super().handle_error(request, client_address)


def create_gui_server(
    host: str = DEFAULT_GUI_HOST,
    port: int = DEFAULT_GUI_PORT,
    base_args: argparse.Namespace | None = None,
    *,
    read_only: bool = False,
) -> tuple[ThreadingHTTPServer, BridgeController]:
    """Create the Neo-Zen Web/PWA GUI HTTP server and controller."""
    controller = BridgeController(base_args=base_args, read_only=read_only, listen_host=host)
    server = _GuiHTTPServer((host, port), make_gui_handler(controller, port))
    server.daemon_threads = True
    return server, controller


def run_gui_server(args: argparse.Namespace) -> int:
    """Start the Neo-Zen Web/PWA GUI server (or headless daemon) and optionally open the browser."""
    raw_host = str(getattr(args, "gui_host", DEFAULT_GUI_HOST))
    host, host_note = resolve_gui_bind_host(raw_host)
    port = int(getattr(args, "gui_port", DEFAULT_GUI_PORT))
    read_only = bool(getattr(args, "gui_read_only", False))
    headless = bool(getattr(args, "headless", False))
    auto_start = headless or bool(getattr(args, "auto_start", False))
    auto_follow = headless or bool(getattr(args, "auto_follow", False))
    open_browser = not (headless or bool(getattr(args, "no_browser", False)))

    server, controller = create_gui_server(host=host, port=port, base_args=args, read_only=read_only)
    actual_port = server.server_address[1]
    urls = detect_lan_urls(actual_port)
    ts = detect_tailscale_status(actual_port)
    ts_urls = list(ts.get("urls") or [])

    if auto_start:
        controller.start_bridge(
            {
                "profile_id": getattr(args, "profile", "auto"),
                "controller": getattr(args, "controller", "auto"),
                "backend": getattr(args, "backend", "auto"),
                "retroarch_host": getattr(args, "retroarch_host", "127.0.0.1"),
                "retroarch_port": getattr(args, "retroarch_port", 55400),
                "retroarch_cmd_host": getattr(args, "retroarch_cmd_host", "127.0.0.1"),
                "retroarch_cmd_port": getattr(args, "retroarch_cmd_port", 55355),
                "leds": getattr(args, "leds", True),
                "rumble": not bool(getattr(args, "no_rumble", False)),
                "pedal_as_c": not bool(getattr(args, "no_pedal_c", False)),
                "pulse_ms": getattr(args, "pulse_ms", 70.0),
                "gap_ms": getattr(args, "gap_ms", 65.0),
                "debounce_ms": getattr(args, "debounce_ms", None),
                "bounce_ms": getattr(args, "bounce_ms", None),
                "auto_follow": auto_follow,
                "translate_mode": getattr(args, "translate", "off"),
                "translate_engine": getattr(args, "translate_engine", "auto"),
            }
        )
    elif getattr(args, "translate", "off") != "off":
        controller.configure_translation(
            {
                "mode": getattr(args, "translate", "off"),
                "engine": getattr(args, "translate_engine", "auto"),
            }
        )

    print("============================================================")
    print("  Taito Cab Studio — Taito Controller Adapter (Neo-Zen GUI)")
    if headless:
        print("  Run Mode:        Headless (no browser; remote dashboard active)")
    if host_note:
        print(f"  Bind Note:       {host_note}")
    print(f"  Listening On:    {host}:{actual_port}")
    print(f"  Local URL:       {urls[0]}")
    for lan in urls[1:]:
        print(f"  LAN / Mobile:    {lan}  (Android / iPadOS / iOS)")
    if ts_urls:
        for tsu in ts_urls:
            print(f"  Tailscale URL:   {tsu}")
        print(f"  Tailscale View:  {ts_urls[0]}/?view=1  (Telemetry cockpit)")
        print(f"  Tailscale HTTPS: {ts.get('serve_cmd')}  (optional PWA HTTPS)")
    else:
        print("  Tailscale:       Bind 0.0.0.0 ready (enable Tailscale for 100.x / *.ts.net)")
    if read_only:
        print("  Access Mode:     View-only (--gui-read-only; remote edits disabled)")
    print("  Press Ctrl+C to stop.")
    print("============================================================", flush=True)

    prev_sigterm = None
    if hasattr(signal, "SIGTERM") and threading.current_thread() is threading.main_thread():
        def _on_sigterm(_signum: int, _frame: object) -> None:
            threading.Thread(target=server.shutdown, daemon=True).start()

        prev_sigterm = signal.signal(signal.SIGTERM, _on_sigterm)

    if open_browser and os.environ.get("SSH_CONNECTION") is None:
        threading.Timer(0.25, lambda: open_studio_window(urls[0])).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping GUI...")
    finally:
        if prev_sigterm is not None and hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, prev_sigterm)
        controller.stop_bridge()
        controller.stop_translation()
        server.server_close()
    return 0
