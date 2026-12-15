from __future__ import annotations

import base64
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from densha_shinkansen.cli import build_parser
from densha_shinkansen.profiles import match_game_entry, resolve_game_entry, routes_for_game
from densha_shinkansen.retroarch_config import configure_retroarch_ai_service, inspect_retroarch_setup
from densha_shinkansen.screen_translator import (
    OcrLine,
    contains_japanese,
    glossary_translate,
    process_ai_service_request,
    render_translation_overlay_png,
    translate_image_bytes,
    translate_japanese_to_english,
)


class TranslatorAndCatalogTests(unittest.TestCase):
    def test_contains_japanese_and_glossary_terms(self) -> None:
        self.assertTrue(contains_japanese("出発進行 東京駅"))
        self.assertFalse(contains_japanese("Speed 120 km/h"))
        self.assertEqual(glossary_translate("出発進行"), ("Departure Signal: Clear", True))
        text_eb, exact_eb = glossary_translate("非常ブレーキ")
        self.assertIn("Emergency Brake", text_eb)
        self.assertTrue(exact_eb)
        self.assertEqual(
            translate_japanese_to_english("新幹線", mode="offline"),
            "Shinkansen",
        )
        # Mixed glossary + unmapped kana gracefully translates known phrases in offline mode
        self.assertEqual(
            translate_japanese_to_english("テスト停車位置", mode="offline"),
            "テスト Stop Position",
        )

    def test_translate_image_bytes_and_ai_service_overlay(self) -> None:
        fake_ocr = lambda _img: (
            640,
            480,
            [
                OcrLine("発車時刻 10:25", 0.1, 0.2, 0.5, 0.08),
                OcrLine("SCORE 100", 0.1, 0.4, 0.2, 0.06),  # non-Japanese skipped when only_japanese=True
            ],
        )
        res = translate_image_bytes(
            b"fake-img",
            mode="offline",
            source_name="DuckStation",
            ocr_fn=fake_ocr,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["source"], "DuckStation")
        lines = res["lines"]
        self.assertEqual(len(lines), 1)
        self.assertIn("Departure Time", str(lines[0]["en"]))
        png_bytes = res["overlay_png"]
        self.assertTrue(bytes(png_bytes).startswith(b"\x89PNG\r\n\x1a\n"))  # type: ignore[arg-type]

        ai_resp = process_ai_service_request(
            {"image": base64.b64encode(b"fake-img").decode("ascii")},
            mode="offline",
            ocr_fn=fake_ocr,
        )
        self.assertIn("Departure Time", str(ai_resp["text"]))
        decoded_out = base64.b64decode(str(ai_resp["image"]))
        self.assertTrue(decoded_out.startswith(b"\x89PNG\r\n\x1a\n"))

        # Render overlay directly returns valid PNG bytes
        rendered = render_translation_overlay_png(640, 480, [(OcrLine("東京", 0.1, 0.1, 0.2, 0.1), "Tokyo")])
        self.assertTrue(rendered.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_configure_retroarch_ai_service_upserts_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ra_home = Path(tmpdir)
            cfg_dir = ra_home / "config"
            cfg_dir.mkdir(parents=True, exist_ok=True)
            cfg_path = cfg_dir / "retroarch.cfg"
            cfg_path.write_text('input_joypad_driver = "hid"\nai_service_mode = "1"\n', encoding="utf-8")

            out_path = configure_retroarch_ai_service(
                ra_home,
                url="http://localhost:4404/",
                enable=True,
                mode="0",
            )
            self.assertEqual(out_path, cfg_path)
            info = inspect_retroarch_setup(ra_home)
            self.assertEqual(info["joypad_driver"], "hid")
            self.assertEqual(info["ai_service_enable"], "true")
            self.assertEqual(info["ai_service_mode"], "0")
            self.assertEqual(info["ai_service_url"], "http://localhost:4404/")

    def test_newly_cataloged_ps2_and_psp_train_flight_roms(self) -> None:
        self.assertEqual(resolve_game_entry("ps2-keikyu").profile_id, "pcsx2-type2")
        self.assertEqual(resolve_game_entry("ps2-keisei-asakusa").serials, ("SLPM-66130",))
        self.assertEqual(resolve_game_entry("ps2-simple2000-untenshi").serials, ("SLPM-62285",))
        self.assertEqual(resolve_game_entry("ps2-a-ressha-trainkit").serials, ("SLPM-65088",))
        self.assertEqual(resolve_game_entry("psp-mobile-ts-keisei").profile_id, "retroarch-psp")
        self.assertEqual(resolve_game_entry("psp-mobile-ts-tokyu").serials, ("ULJM-05012",))
        self.assertEqual(resolve_game_entry("psp-airport-hero").controller, "jet")

        matched_ah = match_game_entry("Boku wa Koukuu Kanseikan - Airport Hero Haneda", serial="ULJM-05060")
        self.assertIsNotNone(matched_ah)
        assert matched_ah is not None
        self.assertEqual(matched_ah.id, "psp-airport-hero")
        self.assertGreaterEqual(len(routes_for_game(game_id="psp-airport-hero")), 1)
        self.assertGreaterEqual(len(routes_for_game(game_id="ps2-keikyu")), 1)

    def test_cli_parser_translation_flags_and_subcommand(self) -> None:
        parser = build_parser()
        gui_args = parser.parse_args(["gui", "--translate", "live", "--translate-engine", "offline"])
        self.assertEqual(gui_args.translate, "live")
        self.assertEqual(gui_args.translate_engine, "offline")

        hl_args = parser.parse_args(["headless", "--translate", "ondemand"])
        self.assertEqual(hl_args.translate, "ondemand")

        ts_args = parser.parse_args(["translate-server", "--port", "4410", "--engine", "offline", "--configure-retroarch"])
        self.assertEqual(ts_args.port, 4410)
        self.assertEqual(ts_args.engine, "offline")
        self.assertTrue(ts_args.configure_retroarch)


if __name__ == "__main__":
    unittest.main()
