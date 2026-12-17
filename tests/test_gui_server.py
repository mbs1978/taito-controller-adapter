"""Tests for the Neo-Zen cross-platform Web/PWA GUI server, Tailscale URLs, and CLI wiring."""

from __future__ import annotations

from http import client as http_client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import densha_shinkansen.cli as cli_mod
import densha_shinkansen.gui_server as gui_server
from densha_shinkansen.cli import build_parser
from densha_shinkansen.gui_server import (
    compute_panel_indicators,
    create_gui_server,
    detect_tailscale_status,
    resolve_gui_bind_host,
    run_gui_server,
)


class GuiServerTests(unittest.TestCase):
    def _request(
        self,
        port: int,
        method: str,
        path: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, bytes]:
        conn = http_client.HTTPConnection("127.0.0.1", port, timeout=3.0)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            return resp.status, resp.read()
        finally:
            conn.close()

    def test_cli_gui_subcommand_parses_flags(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "gui",
                "--gui-host",
                "tailscale",
                "--gui-port",
                "9000",
                "--gui-read-only",
                "--no-browser",
                "--profile",
                "pcsx2-shinkansen",
            ]
        )
        self.assertEqual(args.command, "gui")
        self.assertEqual(args.gui_host, "tailscale")
        self.assertEqual(args.gui_port, 9000)
        self.assertTrue(args.gui_read_only)
        self.assertTrue(args.no_browser)
        self.assertEqual(args.profile, "pcsx2-shinkansen")

        led_args = parser.parse_args(["led-test", "--probe-all"])
        self.assertTrue(led_args.probe_all)

        gui_hl = parser.parse_args(["gui", "--headless"])
        self.assertTrue(gui_hl.headless)

        hl_args = parser.parse_args(["headless"])
        self.assertEqual(hl_args.command, "headless")
        self.assertEqual(hl_args.profile, "auto")
        self.assertTrue(hl_args.auto_follow)
        self.assertFalse(hl_args.no_gui)

        hl_nogui = parser.parse_args(["headless", "--no-gui", "--no-auto-follow", "--profile", "pcsx2-shinkansen"])
        self.assertTrue(hl_nogui.no_gui)
        self.assertFalse(hl_nogui.auto_follow)
        self.assertEqual(hl_nogui.profile, "pcsx2-shinkansen")

    def test_headless_modes_skip_browser_and_autostart(self) -> None:
        parser = build_parser()
        hl_args = parser.parse_args(["headless", "--gui-host", "127.0.0.1", "--gui-port", "0"])

        class _FakeServer:
            server_address = ("127.0.0.1", 8765)

            def serve_forever(self) -> None:
                return None

            def shutdown(self) -> None:
                return None

            def server_close(self) -> None:
                return None

        fake_controller = mock.MagicMock()
        with (
            mock.patch.object(gui_server, "create_gui_server", return_value=(_FakeServer(), fake_controller)),
            mock.patch.object(gui_server.webbrowser, "open") as mock_browser,
        ):
            rc = cli_mod.cmd_headless(hl_args)
            self.assertEqual(rc, 0)
            mock_browser.assert_not_called()
            fake_controller.start_bridge.assert_called_once()
            self.assertEqual(fake_controller.start_bridge.call_args.args[0]["profile_id"], "auto")
            self.assertTrue(fake_controller.start_bridge.call_args.args[0]["auto_follow"])

        # Pure headless --no-gui skips HTTP server completely and dispatches cmd_bridge
        nogui_args = parser.parse_args(["headless", "--no-gui", "--no-auto-follow", "--profile", "pcsx2-shinkansen"])
        with mock.patch.object(cli_mod, "cmd_bridge", return_value=0) as mock_bridge:
            rc2 = cli_mod.cmd_headless(nogui_args)
            self.assertEqual(rc2, 0)
            mock_bridge.assert_called_once()

        # Verify run_gui_server with headless=True suppresses browser even when SSH_CONNECTION is unset
        with (
            mock.patch.object(gui_server, "create_gui_server", return_value=(_FakeServer(), fake_controller)),
            mock.patch.object(gui_server.webbrowser, "open") as mock_browser2,
        ):
            rc3 = run_gui_server(parser.parse_args(["gui", "--headless", "--gui-host", "127.0.0.1", "--gui-port", "0"]))
            self.assertEqual(rc3, 0)
            mock_browser2.assert_not_called()

    def test_gui_http_server_suppresses_benign_socket_reset_errors(self) -> None:
        server, controller = create_gui_server(host="127.0.0.1", port=0)
        try:
            with mock.patch("sys.stderr") as mock_stderr:
                try:
                    raise ConnectionResetError(54, "Connection reset by peer")
                except ConnectionResetError:
                    server.handle_error(None, ("127.0.0.1", 12345))
                mock_stderr.write.assert_not_called()
        finally:
            controller.stop_bridge()
            server.server_close()

    def test_compute_panel_indicators_transitions(self) -> None:
        idle = compute_panel_indicators({"running": False, "error": "", "input": {}, "leds": {}})
        self.assertEqual(idle["lamps"]["junbi_miryou"], "blink-amber")
        self.assertEqual(idle["lamps"]["vcb"], "amber")
        self.assertEqual(idle["unit_mode"], "idle")

        power_run = compute_panel_indicators(
            {
                "running": True,
                "error": "",
                "input": {"power_index": 7, "brake_index": 0},
                "leds": {"speedometer": 185, "atc_limit": 210, "limit_approach": 3, "door_lamp": True},
            }
        )
        self.assertEqual(power_run["lamps"]["junbi_miryou"], "off")
        self.assertEqual(power_run["lamps"]["atc"], "green")
        self.assertEqual(power_run["lamps"]["vcb"], "off")
        self.assertEqual(power_run["unit_mode"], "power")
        self.assertGreaterEqual(power_run["lit_cars"], 8)

        low_regen = compute_panel_indicators(
            {
                "running": True,
                "error": "",
                "input": {"power_index": 0, "brake_index": 4},
                "leds": {"speedometer": 8, "atc_limit": 30, "limit_approach": 2, "door_lamp": True},
            }
        )
        self.assertEqual(low_regen["lamps"]["densei_shikkou"], "amber")
        self.assertEqual(low_regen["lit_cars"], 0)

        eb_state = compute_panel_indicators(
            {
                "running": True,
                "error": "",
                "input": {"power_index": 0, "brake_index": 8},
                "leds": {"speedometer": 90, "atc_limit": 75, "limit_approach": 10, "door_lamp": True},
            }
        )
        self.assertEqual(eb_state["lamps"]["kinkyuu_brake"], "blink-red")
        self.assertEqual(eb_state["lamps"]["atc"], "blink-red")
        self.assertEqual(eb_state["lamps"]["vcb"], "amber")
        self.assertEqual(eb_state["lamps"]["densei_shikkou"], "amber")
        self.assertEqual(eb_state["unit_mode"], "eb")
        self.assertEqual(eb_state["lit_cars"], 16)

        test_mode = compute_panel_indicators({"running": False}, lamp_test=True)
        self.assertEqual(test_mode["lit_cars"], 16)
        self.assertEqual(test_mode["diamonds"], [True, True])
        self.assertEqual(test_mode["lamps"]["kinkyuu_brake"], "red")

    def test_detect_tailscale_status_parses_magicdns_ipv4_and_peers(self) -> None:
        sample = json.dumps(
            {
                "BackendState": "Running",
                "Self": {
                    "HostName": "sim-mac",
                    "TailscaleIPs": ["100.88.12.34", "fd7a:115c:a1e0::1"],
                    "DNSName": "sim-mac.tail1234.ts.net.",
                },
                "Peer": {
                    "p1": {
                        "HostName": "linux-rig",
                        "DNSName": "linux-rig.tail1234.ts.net.",
                        "TailscaleIPs": ["100.88.12.55"],
                        "OS": "linux",
                        "Online": False,
                    },
                    "p2": {
                        "HostName": "localhost",
                        "DNSName": "ipad-pro.tail1234.ts.net.",
                        "TailscaleIPs": ["100.88.12.99"],
                        "OS": "iOS",
                        "Online": True,
                    },
                },
            }
        )
        info = detect_tailscale_status(8765, cli_path="tailscale", status_runner=lambda: sample)
        self.assertTrue(info["available"])
        self.assertTrue(info["running"])
        self.assertEqual(info["hostname"], "sim-mac")
        self.assertEqual(info["ip"], "100.88.12.34")
        self.assertEqual(info["dns_name"], "sim-mac.tail1234.ts.net")
        self.assertEqual(
            info["urls"],
            ["http://100.88.12.34:8765", "http://sim-mac.tail1234.ts.net:8765"],
        )
        self.assertEqual(
            info["view_urls"],
            ["http://100.88.12.34:8765/?view=1", "http://sim-mac.tail1234.ts.net:8765/?view=1"],
        )
        self.assertEqual(info["https_url"], "https://sim-mac.tail1234.ts.net")
        self.assertEqual(info["serve_cmd"], "tailscale serve --bg 8765")
        peers = info["peers"]
        self.assertEqual(len(peers), 2)
        self.assertEqual(peers[0]["name"], "ipad-pro")
        self.assertTrue(peers[0]["online"])

        with mock.patch.object(gui_server, "detect_tailscale_status", return_value=info):
            resolved, note = resolve_gui_bind_host("tailscale")
            self.assertEqual(resolved, "100.88.12.34")
            self.assertIn("100.88.12.34", note or "")

    def test_gui_server_serves_pages_state_sse_and_telemetry(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            hosts_file = Path(tmpdir) / "connection_hosts.json"
            with mock.patch.object(gui_server, "CONNECTION_HOSTS_PATH", hosts_file):
                server, controller = create_gui_server(host="127.0.0.1", port=0)
                port = server.server_address[1]
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    status, html_bytes = self._request(port, "GET", "/")
                    self.assertEqual(status, 200)
                    html = html_bytes.decode("utf-8")
                    self.assertIn("Taito Cab Studio", html)
                    self.assertIn("Taito Controller Adapter", html)
                    self.assertIn("manifest.webmanifest", html)
                    self.assertIn("Cockpit View", html)
                    self.assertIn("connectionCard", html)
                    self.assertIn("hostConnSelect", html)
                    self.assertIn("retroarchPreset", html)
                    self.assertIn("peerList", html)
                    for lid in (
                        "lamp-kiki_kaihou",
                        "lamp-junbi_miryou",
                        "lamp-daisha",
                        "lamp-atc",
                        "lamp-vcb",
                        "lamp-denki_kiki",
                        "lamp-densei_shikkou",
                        "lamp-kinkyuu_brake",
                        "unitBar",
                        "btnLampTest",
                        "btnProbeHwBits",
                        "gameSelect",
                        "btnAutoDetect",
                        "chkAutoFollow",
                        "emuPill",
                        "shinkansenDeckWrap",
                        "shinkansenMockSvg",
                        "mockPowerGrip",
                        "mockBrakeGrip",
                        "mockDpadUp",
                        "mockBtnD",
                        "mockBtnA",
                        "mockBtnB",
                        "mockBtnC",
                        "mockBtnSelect",
                        "mockBtnStart",
                        "mockPedal",
                        "cluster-cross",
                        "cluster-diamond",
                        "LAST_STATE",
                        "passengerCard",
                        "routeSelect",
                        "paxCountReadout",
                        "paxLoadBar",
                    ):
                        self.assertIn(lid, html)

                    status, manifest_bytes = self._request(port, "GET", "/manifest.webmanifest")
                    self.assertEqual(status, 200)
                    manifest = json.loads(manifest_bytes.decode("utf-8"))
                    self.assertEqual(manifest["display"], "standalone")

                    status, svg_bytes = self._request(port, "GET", "/icon.svg")
                    self.assertEqual(status, 200)
                    self.assertIn("<svg", svg_bytes.decode("utf-8"))

                    controller._handle_bridge_event(
                        {
                            "type": "status",
                            "running": True,
                            "controller": "shinkansen",
                            "profile_id": "pcsx2-shinkansen",
                            "profile_name": "PS2 PCSX2 Shinkansen",
                            "backend": "ojd",
                        }
                    )
                    controller._handle_bridge_event(
                        {
                            "type": "input",
                            "input": {
                                "power_index": 7,
                                "power_label": "P7",
                                "power_raw": 0x90,
                                "brake_index": 0,
                                "brake_label": "Release",
                                "brake_raw": 0x1C,
                                "pedal_pressed": True,
                                "dpad": ["Up"],
                                "buttons": ["A", "C"],
                            },
                        }
                    )
                    controller._handle_bridge_event(
                        {
                            "type": "leds",
                            "leds": {
                                "speedometer": 185,
                                "atc_limit": 210,
                                "speed_gauge": 14,
                                "limit_approach": 3,
                                "door_lamp": True,
                                "left_rumble": False,
                                "right_rumble": True,
                            },
                        }
                    )
                    controller._handle_bridge_event(
                        {
                            "type": "game",
                            "source": "PCSX2 PINE",
                            "serial": "SLPM-67006",
                            "title": "Train Simulator: Kyushu Shinkansen",
                        }
                    )

                    status, state_bytes = self._request(port, "GET", "/api/state")
                    self.assertEqual(status, 200)
                    payload = json.loads(state_bytes.decode("utf-8"))
                    state = payload["state"]
                    meta = payload["meta"]
                    self.assertTrue(state["running"])
                    self.assertEqual(state["input"]["power_label"], "P7")
                    self.assertEqual(state["input"]["brake_label"], "Release")
                    self.assertTrue(state["input"]["pedal_pressed"])
                    self.assertEqual(state["panel"]["lamps"]["atc"], "green")
                    self.assertEqual(state["panel"]["unit_mode"], "power")
                    self.assertEqual(state["leds"]["speedometer"], 185)
                    self.assertEqual(state["leds"]["atc_limit"], 210)
                    self.assertEqual(state["leds"]["speed_gauge"], 14)
                    self.assertEqual(state["leds"]["limit_approach"], 3)
                    self.assertTrue(state["leds"]["door_lamp"])
                    self.assertEqual(state["game"]["serial"], "SLPM-67006")
                    self.assertFalse(meta["read_only"])
                    self.assertIn("tailscale", meta)
                    self.assertIn("host_options", meta)
                    self.assertIn("retroarch_options", meta)
                    self.assertGreaterEqual(len(meta["games"]), 20)
                    self.assertGreaterEqual(len(meta["all_profiles"]), 18)
                    self.assertTrue(any(f":{port}" in u for u in meta["urls"]))

                    with mock.patch(
                        "densha_shinkansen.gui_server.detect_active_emulator_and_game",
                        return_value={
                            "detected": True,
                            "emulator": "PCSX2",
                            "source": "PCSX2 PINE",
                            "confidence": "ipc",
                            "running_emulators": ["PCSX2"],
                            "game_id": "SLPM-65590",
                            "game_title": "Densha de Go! Final",
                            "matched_game_id": "ps2-final",
                            "matched_game_title": "Densha de Go! Final",
                            "matched_profile_id": "pcsx2-shinkansen",
                            "matched_profile_name": "PS2 PCSX2 (Shinkansen Native + PINE LEDs)",
                            "matched_controller": "shinkansen",
                            "leds_supported": True,
                            "notes": "Native Shinkansen",
                        },
                    ):
                        status, det_bytes = self._request(port, "GET", "/api/detect?controller=auto")
                        self.assertEqual(status, 200)
                        det_payload = json.loads(det_bytes.decode("utf-8"))
                        self.assertTrue(det_payload["ok"])
                        self.assertEqual(det_payload["detection"]["matched_game_id"], "ps2-final")
                        self.assertEqual(det_payload["state"]["detection"]["emulator"], "PCSX2")

                    status, save_bytes = self._request(
                        port,
                        "POST",
                        "/api/connection/save",
                        body=json.dumps({"label": "Remote Mac", "url": "100.126.189.111:8765"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                    )
                    self.assertEqual(status, 200)
                    save_payload = json.loads(save_bytes.decode("utf-8"))
                    self.assertTrue(save_payload["ok"])
                    self.assertTrue(
                        any(
                            o.get("url") == "http://100.126.189.111:8765"
                            for o in save_payload["connection"]["host_options"]
                        )
                    )

                    status, conn_bytes = self._request(port, "GET", "/api/connection")
                    self.assertEqual(status, 200)
                    conn_payload = json.loads(conn_bytes.decode("utf-8"))
                    self.assertEqual(conn_payload["listen_host"], "127.0.0.1")
                    self.assertEqual(conn_payload["listen_port"], port)

                    # Verify Jet de Go! flight input updates cleanly
                    controller._handle_bridge_event(
                        {
                            "type": "status",
                            "running": True,
                            "controller": "jet",
                            "profile_id": "jet-ps1",
                            "profile_name": "Jet de Go! (PS1)",
                            "backend": "ojd",
                        }
                    )
                    controller._handle_bridge_event(
                        {
                            "type": "input",
                            "input": {
                                "roll": -0.35,
                                "pitch": 0.42,
                                "throttle": 0.78,
                                "dpad": [],
                                "buttons": ["Trigger"],
                            },
                        }
                    )
                    snap = controller.snapshot()
                    self.assertEqual(snap["controller"], "jet")
                    self.assertAlmostEqual(float(snap["input"]["roll"]), -0.35, places=2)
                    self.assertAlmostEqual(float(snap["input"]["pitch"]), 0.42, places=2)
                    self.assertAlmostEqual(float(snap["input"]["throttle"]), 0.78, places=2)

                    conn = http_client.HTTPConnection("127.0.0.1", port, timeout=3.0)
                    try:
                        conn.request("GET", "/api/events")
                        sse_resp = conn.getresponse()
                        self.assertEqual(sse_resp.status, 200)
                        line = sse_resp.readline().decode("utf-8").strip()
                        self.assertTrue(line.startswith("data: "))
                        event_payload = json.loads(line[len("data: ") :])
                        self.assertEqual(event_payload["type"], "snapshot")
                        self.assertEqual(event_payload["state"]["leds"]["speedometer"], 185)
                    finally:
                        conn.close()

                    status, stop_bytes = self._request(
                        port,
                        "POST",
                        "/api/stop",
                        body=b"{}",
                        headers={"Content-Type": "application/json"},
                    )
                    self.assertEqual(status, 200)
                    stopped = json.loads(stop_bytes.decode("utf-8"))
                    self.assertTrue(stopped["ok"])
                    self.assertFalse(stopped["state"]["running"])
                finally:
                    controller.stop_bridge()
                    server.shutdown()
                    server.server_close()

    def test_gui_server_read_only_blocks_remote_mutations(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            hosts_file = Path(tmpdir) / "connection_hosts.json"
            with mock.patch.object(gui_server, "CONNECTION_HOSTS_PATH", hosts_file):
                server, controller = create_gui_server(host="127.0.0.1", port=0, read_only=True)
                port = server.server_address[1]
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    status, state_bytes = self._request(port, "GET", "/api/state")
                    self.assertEqual(status, 200)
                    payload = json.loads(state_bytes.decode("utf-8"))
                    self.assertTrue(payload["meta"]["read_only"])

                    for endpoint in (
                        "/api/start",
                        "/api/stop",
                        "/api/led-test",
                        "/api/retroarch-install",
                        "/api/connection/save",
                        "/api/route",
                        "/api/app/update-install",
                        "/api/app/shutdown",
                        "/api/app/launch-agent",
                        "/api/app/open-window",
                    ):
                        status, err_bytes = self._request(
                            port,
                            "POST",
                            endpoint,
                            body=b"{}",
                            headers={"Content-Type": "application/json"},
                        )
                        self.assertEqual(status, 403)
                        self.assertFalse(json.loads(err_bytes.decode("utf-8"))["ok"])
                finally:
                    controller.stop_bridge()
                    server.shutdown()
                    server.server_close()

    def test_run_led_test_pauses_and_resumes_active_bridge(self) -> None:
        controller = gui_server.BridgeController()
        controller._state["running"] = True
        controller._last_start_params = {"profile_id": "pcsx2-shinkansen", "backend": "ojd"}

        called: dict[str, object] = {}

        def fake_cmd_led_test(args, *, on_ready=None):
            called["on_ready"] = on_ready is not None
            if on_ready is not None:
                on_ready()
            return 0

        with (
            mock.patch.object(controller, "stop_bridge") as stop_mock,
            mock.patch.object(controller, "start_bridge") as start_mock,
            mock.patch("densha_shinkansen.cli.cmd_led_test", side_effect=fake_cmd_led_test),
        ):
            res = controller.run_led_test(probe_all=False)

        self.assertTrue(res["ok"])
        self.assertTrue(res["resumed"])
        self.assertTrue(called["on_ready"])
        stop_mock.assert_called_once()
        start_mock.assert_called_once_with({"profile_id": "pcsx2-shinkansen", "backend": "ojd"})

    def test_route_passenger_catalog_api_and_door_cycle_boarding(self) -> None:
        from densha_shinkansen.profiles import GAME_CATALOG, routes_for_game

        for game in GAME_CATALOG:
            routes = routes_for_game(game.id)
            self.assertTrue(routes, f"Missing route definition for {game.id}")
            self.assertTrue(all(r.game_id == game.id for r in routes))

        with tempfile.TemporaryDirectory() as tmpdir:
            hosts_file = Path(tmpdir) / "connection_hosts.json"
            with mock.patch.object(gui_server, "CONNECTION_HOSTS_PATH", hosts_file):
                server, controller = create_gui_server(host="127.0.0.1", port=0)
                port = server.server_address[1]
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    status, state_bytes = self._request(port, "GET", "/api/state")
                    self.assertEqual(status, 200)
                    payload = json.loads(state_bytes.decode("utf-8"))
                    self.assertIn("routes", payload["meta"])
                    self.assertIn("route", payload["state"])

                    # Switch to Yamanote Line and test presets + delta
                    status, r_bytes = self._request(
                        port,
                        "POST",
                        "/api/route",
                        body=json.dumps({"route_id": "final-yamanote", "load_preset": "rush"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                    )
                    self.assertEqual(status, 200)
                    r_state = json.loads(r_bytes.decode("utf-8"))["state"]
                    self.assertEqual(r_state["route"]["route_id"], "final-yamanote")
                    self.assertEqual(r_state["route"]["cars"], 11)
                    rush_pax = r_state["route"]["passengers"]
                    self.assertGreater(rush_pax, r_state["route"]["seated_capacity"])

                    status, d_bytes = self._request(
                        port,
                        "POST",
                        "/api/route",
                        body=json.dumps({"route_id": "final-yamanote", "delta": -25}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                    )
                    self.assertEqual(status, 200)
                    d_state = json.loads(d_bytes.decode("utf-8"))["state"]
                    self.assertEqual(d_state["route"]["passengers"], rush_pax - 25)

                    # Simulate closing doors then opening at 0 km/h -> passenger boarding update
                    controller._handle_bridge_event(
                        {
                            "type": "leds",
                            "leds": {
                                "speedometer": 0,
                                "atc_limit": 45,
                                "speed_gauge": 0,
                                "limit_approach": 0,
                                "door_lamp": True,
                            },
                        }
                    )
                    controller._handle_bridge_event(
                        {
                            "type": "leds",
                            "leds": {
                                "speedometer": 0,
                                "atc_limit": 45,
                                "speed_gauge": 0,
                                "limit_approach": 0,
                                "door_lamp": False,
                            },
                        }
                    )
                    after_pax = controller.snapshot()["route"]["passengers"]
                    self.assertNotEqual(after_pax, rush_pax - 25)

                    # Translation UI elements & endpoints
                    st_html, html_b = self._request(port, "GET", "/")
                    self.assertEqual(st_html, 200)
                    page_html = html_b.decode("utf-8")
                    self.assertIn("translateSelect", page_html)
                    self.assertIn("translationCard", page_html)
                    self.assertIn("btnTranslateNow", page_html)
                    self.assertIn("voiceSelect", page_html)
                    self.assertIn("voiceRateSelect", page_html)
                    self.assertIn("btnTestVoice", page_html)
                    # Duplicate left-panel gauges/lamps/meters already on controller SVG must stay removed
                    for dup_id in ("gaugeArcVal", "doorLampTile", "trainSubPanel", "trainMeters"):
                        self.assertNotIn(dup_id, page_html)

                    # Live Route Map controls, wheel zoom, terrain, cab stop/speed/signal stand HUD
                    for map_tok in (
                        "routeMapCard",
                        "routeMapViewport",
                        "routeMapSvg",
                        "mapLandLayer",
                        "mapStopPointBanner",
                        "mapSpeedAlert",
                        "mapSignalHud",
                        "mapSignalIcon",
                        "mapSignalDist",
                        "standBase",
                        "btnMapZoomIn",
                        "btnMapZoomOut",
                        "btnMapReset",
                        "btnMapFollow",
                        "btnThemeToggle",
                        "watchGoldGrad",
                        "goldengate",
                        "viewBox=\"0 0 640 286\"",
                        "btnCheckUpdates",
                        "btnQuitApp",
                        "mapAheadLegend",
                        "mapGradeHud",
                        "mapCurveHud",
                        "addEventListener(\"wheel\"",
                    ):
                        self.assertIn(map_tok, page_html)

                    # Jumping to station index updates map progress_km & station name
                    status, m_bytes = self._request(
                        port,
                        "POST",
                        "/api/route",
                        body=json.dumps({"route_id": "final-yamanote", "station_index": 2}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                    )
                    self.assertEqual(status, 200)
                    m_state = json.loads(m_bytes.decode("utf-8"))["state"]
                    self.assertEqual(m_state["map"]["current_station"], "Akihabara")
                    self.assertGreater(m_state["map"]["progress_km"], 0.0)
                    map_state = m_state.get("map") or {}
                    self.assertIsInstance(map_state.get("diagram", {}).get("terrain"), dict)
                    self.assertTrue(map_state["diagram"]["terrain"].get("land_polys"))
                    self.assertIsInstance(map_state.get("stop_point"), dict)
                    self.assertIsInstance(map_state.get("speed_limit_ahead"), dict)
                    self.assertIsInstance(map_state.get("signal_ahead"), dict)

                    # Feeding overspeed + ATC/limit_approach LEDs updates map alerts & signal HUD
                    controller._handle_bridge_event(
                        {
                            "type": "leds",
                            "leds": {
                                "speedometer": 85,
                                "atc_limit": 65,
                                "speed_gauge": 85,
                                "limit_approach": 1,
                                "door_lamp": False,
                            },
                        }
                    )
                    live_map = controller.snapshot()["map"]
                    self.assertEqual(live_map["speed_limit_ahead"]["alert_level"], "overspeed")
                    self.assertEqual(live_map["signal_ahead"]["limit_kmh"], 65)
                    self.assertGreater(live_map["signal_ahead"]["distance_m"], 0)
                    self.assertTrue(live_map["signal_ahead"]["distance_label"])

                    with mock.patch.object(
                        gui_server,
                        "capture_emulator_window",
                        return_value=("DuckStation", b"fake-frame"),
                    ), mock.patch.object(
                        gui_server,
                        "translate_image_bytes",
                        return_value={
                            "ok": True,
                            "source": "DuckStation",
                            "mode": "offline",
                            "lines": [{"jp": "出発進行", "en": "Departure Proceed"}],
                            "text": "Departure Proceed",
                            "overlay_png": b"\x89PNG\r\n\x1a\n",
                            "updated_at": 1.0,
                        },
                    ):
                        status, t_bytes = self._request(
                            port,
                            "POST",
                            "/api/translate",
                            body=b"{}",
                            headers={"Content-Type": "application/json"},
                        )
                        self.assertEqual(status, 200)
                        t_json = json.loads(t_bytes.decode("utf-8"))
                        self.assertTrue(t_json["ok"])
                        self.assertEqual(t_json["text"], "Departure Proceed")
                        self.assertEqual(t_json["state"]["translation"]["text"], "Departure Proceed")

                    status, ai_bytes = self._request(
                        port,
                        "POST",
                        "/api/ai-service",
                        body=b"{}",
                        headers={"Content-Type": "application/json"},
                    )
                    self.assertEqual(status, 200)
                    ai_json = json.loads(ai_bytes.decode("utf-8"))
                    self.assertIn("image", ai_json)
                finally:
                    controller.stop_bridge()
                    controller.stop_translation()
                    server.shutdown()
                    server.server_close()


if __name__ == "__main__":
    unittest.main()
