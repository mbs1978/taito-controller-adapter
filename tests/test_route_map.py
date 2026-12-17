from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from densha_shinkansen.profiles import ROUTE_CATALOG
from densha_shinkansen.route_diagrams import get_route_diagram, summarize_map_progress


class RouteMapDiagramTests(unittest.TestCase):
    def test_all_train_routes_have_valid_english_diagrams_with_monotonic_km(self) -> None:
        train_routes = [r for r in ROUTE_CATALOG if not r.id.startswith("jet-")]
        self.assertGreater(len(train_routes), 35)
        for route in train_routes:
            diag = get_route_diagram(route.id)
            self.assertIsNotNone(diag, f"Missing diagram for train route {route.id}")
            assert diag is not None
            self.assertGreaterEqual(len(diag.stations), 4, f"Too few stations on {diag.id}")
            prev_km = -1.0
            for st in diag.stations:
                self.assertTrue(st.name.isascii(), f"Station name not English/ASCII: {st.name!r}")
                self.assertGreater(st.km, prev_km, f"Non-monotonic km in {diag.id}: {st.name} ({st.km} <= {prev_km})")
                prev_km = st.km
                self.assertGreaterEqual(st.x, 0.0)
                self.assertLessEqual(st.x, 1000.0)
                self.assertGreaterEqual(st.y, 0.0)
                self.assertLessEqual(st.y, 360.0)

        # Flight routes return None (no train diagram)
        self.assertIsNone(get_route_diagram("jet-777-haneda"))

    def test_linear_and_loop_interpolation_and_track_ahead(self) -> None:
        sanyou = get_route_diagram("sanyou-nozomi-500")
        assert sanyou is not None
        mid = summarize_map_progress(sanyou, 143.4)
        self.assertEqual(mid["current_station"], "Okayama")
        self.assertIn("track_ahead", mid)
        ahead = mid["track_ahead"]
        assert isinstance(ahead, dict)
        self.assertIn(ahead["slope_kind"], ("uphill", "downhill", "level"))
        self.assertIn(ahead["curve_dir"], ("left", "right", "straight"))

        # Yamanote loop wraps past 34.5 km cleanly back near Tokyo
        yamanote = get_route_diagram("final-yamanote")
        assert yamanote is not None
        loop_mid = summarize_map_progress(yamanote, 17.2)
        self.assertGreater(loop_mid["progress_pct"], 45.0)
        ahead_loop = loop_mid["track_ahead"]
        assert isinstance(ahead_loop, dict)
        self.assertEqual(ahead_loop["curve_dir"], "right")

        # Chuo Rapid climbing toward Takao reports uphill inclination
        chuo = get_route_diagram("final-chuo-rapid")
        assert chuo is not None
        climb = summarize_map_progress(chuo, 50.0)
        ahead_climb = climb["track_ahead"]
        assert isinstance(ahead_climb, dict)
        self.assertEqual(ahead_climb["slope_kind"], "uphill")
        self.assertGreater(float(ahead_climb["grade_permille"]), 5.0)

        # Seto-Ohashi descending from Kojima/Bridge into Sakaide reports downhill declination
        seto = get_route_diagram("pro2-seto-ohashi")
        assert seto is not None
        desc = summarize_map_progress(seto, 47.0)
        ahead_desc = desc["track_ahead"]
        assert isinstance(ahead_desc, dict)
        self.assertEqual(ahead_desc["slope_kind"], "downhill")
        self.assertLess(float(ahead_desc["grade_permille"]), -1.0)

    def test_terrain_stop_point_speed_alert_and_signal_ahead(self) -> None:
        sanyou = get_route_diagram("sanyou-nozomi-500")
        seto = get_route_diagram("pro2-seto-ohashi")
        yamanote = get_route_diagram("final-yamanote")
        assert sanyou is not None and seto is not None and yamanote is not None

        for diag in (sanyou, seto, yamanote):
            payload = diag.to_dict()
            terrain = payload.get("terrain")
            self.assertIsInstance(terrain, dict)
            assert isinstance(terrain, dict)
            self.assertTrue(terrain.get("land_polys"))

        self.assertTrue(seto.to_dict()["terrain"].get("sea"))
        self.assertTrue(sanyou.to_dict()["terrain"].get("sea"))
        self.assertTrue(yamanote.to_dict()["terrain"].get("sea"))

        shink_hud = summarize_map_progress(
            sanyou,
            140.0,
            speed_kmh=245,
            atc_limit=210,
            limit_approach=1,
            door_lamp=False,
        )
        stop_pt = shink_hud["stop_point"]
        speed_alert = shink_hud["speed_limit_ahead"]
        sig = shink_hud["signal_ahead"]
        self.assertTrue(stop_pt.get("distance_label"))
        self.assertIn("zone", stop_pt)
        self.assertEqual(speed_alert.get("alert_level"), "overspeed")
        self.assertEqual(speed_alert.get("limit_kmh"), 210)
        self.assertIn("210", str(speed_alert.get("label")))
        self.assertEqual(sig.get("kind"), "atc")
        self.assertEqual(sig.get("name"), "ATC Cab Signal")
        self.assertEqual(sig.get("limit_kmh"), 210)
        self.assertTrue(sig.get("status"))
        self.assertIsInstance(sig.get("distance_m"), int)
        self.assertGreater(int(sig["distance_m"]), 0)
        self.assertTrue(sig.get("distance_label"))

        conv_hud = summarize_map_progress(
            yamanote,
            3.35,
            speed_kmh=42,
            atc_limit=65,
            limit_approach=1,
            door_lamp=False,
        )
        conv_sig = conv_hud["signal_ahead"]
        self.assertEqual(conv_sig.get("kind"), "color_light")
        self.assertIn(conv_sig.get("name"), ("Home Signal", "Block Signal", "Departure Signal"))
        self.assertIn(conv_sig.get("aspect"), ("proceed", "reduced", "caution", "restricted", "stop"))
        self.assertGreater(int(conv_sig.get("distance_m") or 0), 0)
        self.assertTrue(conv_sig.get("distance_label"))


if __name__ == "__main__":
    unittest.main()
