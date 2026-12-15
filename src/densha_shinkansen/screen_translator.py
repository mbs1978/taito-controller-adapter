"""Live Japanese-to-English screen OCR, rail/flight glossary translation, and RetroArch AI Service."""

from __future__ import annotations

from collections import OrderedDict
import ctypes
from ctypes import CFUNCTYPE, byref, c_bool, c_char_p, c_double, c_long, c_uint32, c_uint64, c_void_p
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import base64
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from typing import Callable
import urllib.error
import urllib.parse
import urllib.request
import zlib


DEFAULT_AI_SERVICE_PORT = 4404

_JP_CHAR_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uff01-\uff5e]")

EMULATOR_WINDOW_OWNERS: tuple[str, ...] = (
    "PCSX2",
    "pcsx2-qt",
    "DuckStation",
    "RetroArch",
    "PPSSPP",
    "PPSSPPSDL",
    "Dolphin",
    "Flycast",
    "RPCS3",
    "Ryujinx",
    "Eden",
    "MAME",
    "OpenBVE",
)

# Curated rail, steam locomotive, flight sim, and PS1/PS2/PSP UI dictionary for instant offline translation.
_RAIL_AIR_GLOSSARY: tuple[tuple[str, str], ...] = (
    # Game menu & system prompts
    ("ゲームスタート", "Start Game"),
    ("スタート", "Start"),
    ("アーケードモード", "Arcade Mode"),
    ("入門モード", "Beginner Mode"),
    ("初心者モード", "Beginner Mode"),
    ("ナビゲート", "Guided Mode"),
    ("ダイヤ選択", "Select Timetable / Route"),
    ("路線選択", "Select Route"),
    ("車両選択", "Select Train / Aircraft"),
    ("ステージ選択", "Select Stage"),
    ("難易度選択", "Select Difficulty"),
    ("ミッション選択", "Select Mission"),
    ("モード選択", "Select Mode"),
    ("最初から", "New Game"),
    ("続きから", "Continue"),
    ("つづきから", "Continue"),
    ("ロードする", "Load"),
    ("セーブする", "Save"),
    ("ロード", "Load"),
    ("セーブ", "Save"),
    ("メモリーカード", "Memory Card"),
    ("オプション", "Options"),
    ("キーコンフィグ", "Key Config"),
    ("コントローラ設定", "Controller Settings"),
    ("コントローラ", "Controller"),
    ("操作説明", "Controls Guide"),
    ("操作方法", "How to Play"),
    ("設定が重なっています", "Overlapping key bindings"),
    ("ゲームに戻る", "Return to Game"),
    ("タイトルに戻る", "Return to Title"),
    ("やり直す", "Retry"),
    ("終了", "Exit"),
    ("決定", "Confirm"),
    ("キャンセル", "Cancel"),
    ("戻る", "Back"),
    ("もどる", "Back"),
    ("はい", "Yes"),
    ("いいえ", "No"),
    ("ビギナー", "Beginner"),
    ("ノーマル", "Normal"),
    ("プロフェッショナル", "Professional"),
    ("エキスパート", "Expert"),
    ("マニアック", "Maniac"),
    ("オート", "Auto"),
    ("マニュアル", "Manual"),
    ("ポーズ", "Paused"),
    ("一時停止", "Paused"),
    ("リザルト", "Results"),
    ("合格", "Passed"),
    ("不合格", "Failed"),
    ("持ち時間", "Time Bonus"),
    ("残り時間", "Time Remaining"),
    ("減点", "Penalty"),
    ("加点", "Bonus"),
    ("ボーナス得点", "Bonus Points"),
    ("定通", "On-Time Pass"),
    ("定着", "On-Time Stop"),
    ("定時運行", "On Schedule"),
    ("延着", "Delayed Arrival"),
    ("早着", "Early Arrival"),
    ("通過", "Pass"),
    ("停車", "Stop"),
    ("停車位置", "Stop Position"),
    ("停止位置", "Stop Position"),
    ("停車中", "Stopped at Station"),
    ("発車", "Depart"),
    ("発車オーライ", "All Clear to Depart"),
    ("戸閉", "Doors Closed"),
    ("戸じめ", "Doors Closed"),
    ("ドア閉", "Doors Closed"),
    ("ドア開", "Doors Open"),
    # Signals & ATC / Speed limits
    ("出発進行", "Departure Signal: Clear"),
    ("出発注意", "Departure Signal: Caution"),
    ("出発減速", "Departure Signal: Reduce Speed"),
    ("出発警戒", "Departure Signal: Restricted"),
    ("出発停止", "Departure Signal: Stop"),
    ("場内進行", "Home Signal: Clear"),
    ("場内注意", "Home Signal: Caution"),
    ("場内減速", "Home Signal: Reduce Speed"),
    ("場内警戒", "Home Signal: Restricted"),
    ("場内停止", "Home Signal: Stop"),
    ("閉塞進行", "Block Signal: Clear"),
    ("閉塞注意", "Block Signal: Caution"),
    ("閉塞減速", "Block Signal: Reduce Speed"),
    ("閉塞警戒", "Block Signal: Restricted"),
    ("閉塞停止", "Block Signal: Stop"),
    ("中継進行", "Repeater Signal: Clear"),
    ("中継制限", "Repeater Signal: Restricted"),
    ("進行", "Clear"),
    ("注意", "Caution"),
    ("減速", "Reduce Speed"),
    ("警戒", "Restricted"),
    ("停止", "Stop"),
    ("制限速度", "Speed Limit"),
    ("制限解除", "Speed Limit Lifted"),
    ("速度超過", "Overspeed"),
    ("発車信号が青に変わったら", "When the departure signal turns green"),
    # Train / Shinkansen / Steam Locomotive (SL) Controls
    ("マスコン", "Power Handle"),
    ("力行", "Power / Accelerate"),
    ("惰行", "Coasting"),
    ("ブレーキ", "Brake"),
    ("非常ブレーキ", "Emergency Brake"),
    ("空気ブレーキ", "Air Brake"),
    ("ブレーキを解除", "Release the Brake"),
    ("加減弁", "Regulator"),
    ("レギュレータ", "Regulator"),
    ("逆転機", "Reverser"),
    ("リバー", "Reverser"),
    ("汽笛", "Whistle / Horn"),
    ("警笛", "Horn / Whistle"),
    ("砂まき", "Sander"),
    ("ドレン弁", "Cylinder Drain Valve"),
    ("ドレン", "Cylinder Drain"),
    ("投炭", "Shovel Coal"),
    ("給水", "Water Injector"),
    ("空転", "Wheel Slip"),
    ("滑走", "Wheel Slide"),
    ("踏み切り", "Rail Crossing"),
    ("鉄橋", "Iron Bridge"),
    ("トンネル", "Tunnel"),
    ("上り勾配", "Uphill Grade"),
    ("下り勾配", "Downhill Grade"),
    ("機器開放", "Equipment Cutout"),
    ("準備未了", "Not Ready"),
    ("台車", "Bogie Fault"),
    ("電気機器", "Electrical Equipment"),
    ("電制失効", "Regen Brake Off"),
    ("緊急ブレーキ", "Emergency Brake"),
    # Station announcements / directions
    ("各駅停車", "Local Train"),
    ("普通", "Local"),
    ("快速", "Rapid"),
    ("急行", "Express"),
    ("特急", "Limited Express"),
    ("新快速", "Special Rapid"),
    ("通勤快速", "Commuter Rapid"),
    ("のぞみ", "Nozomi"),
    ("ひかり", "Hikari"),
    ("こだま", "Kodama"),
    ("つばめ", "Tsubame"),
    ("こまち", "Komachi"),
    ("山手線", "Yamanote Line"),
    ("中央線", "Chuo Line"),
    ("東海道線", "Tokaido Line"),
    ("京浜東北線", "Keihin-Tohoku Line"),
    ("大阪環状線", "Osaka Loop Line"),
    ("次は", "Next Stop:"),
    ("まもなく", "Arriving at"),
    ("間もなく", "Arriving at"),
    ("到着します", "Arriving"),
    ("発車時刻", "Departure Time"),
    ("到着時刻", "Arrival Time"),
    ("新幹線", "Shinkansen"),
    ("右の窓", "Right Window View"),
    ("左の窓", "Left Window View"),
    ("機関室画面", "Cab View"),
    ("フル画面", "Full Screen View"),
    ("サイド画面", "Side View"),
    # Flight Simulator (Jet de Go! & Airport Hero)
    ("離陸", "Takeoff"),
    ("着陸", "Landing"),
    ("進入", "Approach"),
    ("滑走路", "Runway"),
    ("高度", "Altitude"),
    ("対気速度", "Airspeed"),
    ("フラップ", "Flaps"),
    ("ギア", "Landing Gear"),
    ("車輪", "Landing Gear"),
    ("逆噴射", "Thrust Reverser"),
    ("オートパイロット", "Autopilot"),
    ("管制官", "Air Traffic Control"),
    ("離陸許可", "Cleared for Takeoff"),
    ("着陸許可", "Cleared to Land"),
    ("燃料", "Fuel"),
    ("操縦桿", "Control Yoke"),
    ("スロットル", "Throttle"),
)

# Longest-first helps substring substitution match compound terms before roots.
_SORTED_GLOSSARY: tuple[tuple[str, str], ...] = tuple(
    sorted(_RAIL_AIR_GLOSSARY, key=lambda pair: len(pair[0]), reverse=True)
)
_EXACT_GLOSSARY: dict[str, str] = dict(_RAIL_AIR_GLOSSARY)


@dataclass(frozen=True, slots=True)
class OcrLine:
    """Single recognized text region with normalized top-left bounding box [0..1]."""

    text: str
    x: float
    y: float
    w: float
    h: float


def contains_japanese(text: str) -> bool:
    """Return True if text includes Hiragana, Katakana, CJK Kanji, or full-width forms."""
    return bool(_JP_CHAR_RE.search(text))


class TranslationCache:
    """Thread-safe bounded LRU cache for translated Japanese strings."""

    def __init__(self, max_entries: int = 1024) -> None:
        self._max_entries = max(32, max_entries)
        self._lock = threading.Lock()
        self._items: OrderedDict[tuple[str, str], str] = OrderedDict()

    def get(self, mode: str, text: str) -> str | None:
        key = (mode, text)
        with self._lock:
            val = self._items.get(key)
            if val is not None:
                self._items.move_to_end(key)
            return val

    def put(self, mode: str, text: str, translated: str) -> None:
        key = (mode, text)
        with self._lock:
            self._items[key] = translated
            self._items.move_to_end(key)
            while len(self._items) > self._max_entries:
                self._items.popitem(last=False)


_GLOBAL_TRANSLATION_CACHE = TranslationCache()


def glossary_translate(text: str) -> tuple[str, bool]:
    """Translate using curated rail/flight glossary. Returns (translated_text, exact_or_changed)."""
    stripped = text.strip()
    if not stripped:
        return "", False

    clean = stripped.rstrip("。．.！!？?：:・ ")
    if stripped in _EXACT_GLOSSARY:
        return _EXACT_GLOSSARY[stripped], True
    if clean in _EXACT_GLOSSARY:
        return _EXACT_GLOSSARY[clean], True

    out = stripped
    changed = False
    for jp, en in _SORTED_GLOSSARY:
        if jp in out:
            out = out.replace(jp, f" {en} ")
            changed = True
    if changed:
        out = re.sub(r"\s+", " ", out).strip()
    return out, changed


def _online_translate_ja_en(text: str, timeout_s: float = 1.8) -> str | None:
    """Translate Japanese text to English via public translate endpoint with tight timeout."""
    q = urllib.parse.quote(text)
    url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=ja&tl=en&dt=t&q={q}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
        if isinstance(data, list) and data and isinstance(data[0], list):
            joined = "".join(seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0])
            if joined.strip():
                return joined.strip()
    except (OSError, urllib.error.URLError, ValueError, TimeoutError):
        return None
    return None


def translate_japanese_to_english(
    text: str,
    *,
    mode: str = "auto",
    cache: TranslationCache | None = None,
    online_fn: Callable[[str], str | None] | None = None,
) -> str:
    """Translate Japanese text to English using Rail/Flight glossary + optional online fallback."""
    src = text.strip()
    if not src:
        return ""
    if not contains_japanese(src):
        return src

    norm_mode = (mode or "auto").strip().lower()
    if norm_mode not in ("auto", "offline"):
        norm_mode = "auto"

    lru = cache if cache is not None else _GLOBAL_TRANSLATION_CACHE
    cached = lru.get(norm_mode, src)
    if cached is not None:
        return cached

    stripped_punct = src.rstrip("。．.！!？?：:・ ")
    if src in _EXACT_GLOSSARY:
        res = _EXACT_GLOSSARY[src]
        lru.put(norm_mode, src, res)
        return res
    if stripped_punct in _EXACT_GLOSSARY:
        res = _EXACT_GLOSSARY[stripped_punct]
        lru.put(norm_mode, src, res)
        return res

    res = src
    if norm_mode == "auto":
        translator = online_fn if online_fn is not None else _online_translate_ja_en
        remote = translator(src)
        if remote and remote.strip():
            res = remote.strip()
        else:
            gloss, changed = glossary_translate(src)
            if changed:
                res = gloss
    else:
        gloss, changed = glossary_translate(src)
        if changed:
            res = gloss

    lru.put(norm_mode, src, res)
    return res


def _minimal_transparent_png(width: int = 1, height: int = 1) -> bytes:
    """Pure-Python minimal valid RGBA transparent PNG fallback."""
    w = max(1, min(width, 2048))
    h = max(1, min(height, 2048))
    row = b"\x00" + (b"\x00\x00\x00\x00" * w)
    raw = row * h

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    idat = zlib.compress(raw, level=1)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


# ---------------------------------------------------------------------------
# macOS Native CoreGraphics / CoreText / ImageIO / Vision OCR & Overlay
# ---------------------------------------------------------------------------

class _CGRect(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double), ("w", c_double), ("h", c_double)]


class _MacOSVisionBridge:
    """Lazy-loaded ctypes bridge to macOS CoreGraphics, CoreText, ImageIO, and Vision."""

    def __init__(self) -> None:
        self._loaded = False
        self._lock = threading.Lock()

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            self.objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
            self.cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
            self.fd = ctypes.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
            self.cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
            self.ct = ctypes.CDLL("/System/Library/Frameworks/CoreText.framework/CoreText")
            self.vis = ctypes.CDLL("/System/Library/Frameworks/Vision.framework/Vision")
            self.imageio = ctypes.CDLL("/System/Library/Frameworks/ImageIO.framework/ImageIO")

            self.sel = self.objc.sel_registerName
            self.sel.restype = c_void_p
            self.sel.argtypes = [c_char_p]
            self.cls = self.objc.objc_getClass
            self.cls.restype = c_void_p
            self.cls.argtypes = [c_char_p]
            self.msg_ptr = ctypes.cast(self.objc.objc_msgSend, ctypes.c_void_p).value

            self.cf.CFRelease.argtypes = [c_void_p]

            self.cg.CGColorSpaceCreateDeviceRGB.restype = c_void_p
            self.cg.CGBitmapContextCreate.restype = c_void_p
            self.cg.CGBitmapContextCreate.argtypes = [
                c_void_p, c_uint64, c_uint64, c_uint64, c_uint64, c_void_p, c_uint32
            ]
            self.cg.CGBitmapContextCreateImage.restype = c_void_p
            self.cg.CGBitmapContextCreateImage.argtypes = [c_void_p]
            self.cg.CGImageGetWidth.restype = c_uint64
            self.cg.CGImageGetWidth.argtypes = [c_void_p]
            self.cg.CGImageGetHeight.restype = c_uint64
            self.cg.CGImageGetHeight.argtypes = [c_void_p]
            self.cg.CGContextSetRGBFillColor.argtypes = [c_void_p, c_double, c_double, c_double, c_double]
            self.cg.CGContextFillRect.argtypes = [c_void_p, _CGRect]
            self.cg.CGContextSetTextPosition.argtypes = [c_void_p, c_double, c_double]
            self.cg.CGWindowListCopyWindowInfo.restype = c_void_p
            self.cg.CGWindowListCopyWindowInfo.argtypes = [c_uint32, c_uint32]

            self.ct.CTFontCreateWithName.restype = c_void_p
            self.ct.CTFontCreateWithName.argtypes = [c_void_p, c_double, c_void_p]
            self.ct.CTLineCreateWithAttributedString.restype = c_void_p
            self.ct.CTLineCreateWithAttributedString.argtypes = [c_void_p]
            self.ct.CTLineGetTypographicBounds.restype = c_double
            self.ct.CTLineGetTypographicBounds.argtypes = [c_void_p, c_void_p, c_void_p, c_void_p]
            self.ct.CTLineDraw.argtypes = [c_void_p, c_void_p]

            self.imageio.CGImageSourceCreateWithData.restype = c_void_p
            self.imageio.CGImageSourceCreateWithData.argtypes = [c_void_p, c_void_p]
            self.imageio.CGImageSourceCreateImageAtIndex.restype = c_void_p
            self.imageio.CGImageSourceCreateImageAtIndex.argtypes = [c_void_p, c_uint64, c_void_p]
            self.imageio.CGImageDestinationCreateWithData.restype = c_void_p
            self.imageio.CGImageDestinationCreateWithData.argtypes = [c_void_p, c_void_p, c_uint64, c_void_p]
            self.imageio.CGImageDestinationAddImage.argtypes = [c_void_p, c_void_p, c_void_p]
            self.imageio.CGImageDestinationFinalize.restype = c_bool
            self.imageio.CGImageDestinationFinalize.argtypes = [c_void_p]

            self.S_ALLOC = self.sel(b"alloc")
            self.S_INIT = self.sel(b"init")
            self.S_RELEASE = self.sel(b"release")
            self.S_UTF8 = self.sel(b"UTF8String")
            self.S_COUNT = self.sel(b"count")
            self.S_OBJ_AT = self.sel(b"objectAtIndex:")
            self.S_OBJ_KEY = self.sel(b"objectForKey:")
            self.S_STR_UTF8 = self.sel(b"stringWithUTF8String:")
            self.S_DATA_BYTES = self.sel(b"dataWithBytes:length:")
            self._loaded = True

    def _call(self, ret, *args):
        return CFUNCTYPE(ret, c_void_p, c_void_p, *args)(self.msg_ptr)

    def _nsstr(self, s: str) -> c_void_p:
        return self._call(c_void_p, c_char_p)(self.cls(b"NSString"), self.S_STR_UTF8, s.encode("utf-8"))

    def _to_py_str(self, p: c_void_p) -> str:
        if not p:
            return ""
        b = self._call(c_char_p)(p, self.S_UTF8)
        return b.decode("utf-8", "replace") if b else ""

    def list_windows(self) -> list[tuple[str, int]]:
        """Return [(owner_name, cg_window_id), ...] for visible on-screen windows."""
        self._ensure_loaded()
        pool = self._call(c_void_p)(self._call(c_void_p)(self.cls(b"NSAutoreleasePool"), self.S_ALLOC), self.S_INIT)
        out: list[tuple[str, int]] = []
        try:
            arr = self.cg.CGWindowListCopyWindowInfo(17, 0)
            if not arr:
                return out
            k_owner = self._nsstr("kCGWindowOwnerName")
            k_num = self._nsstr("kCGWindowNumber")
            k_layer = self._nsstr("kCGWindowLayer")
            cnt = self._call(c_uint64)(arr, self.S_COUNT)
            int_val = self._call(c_long)
            for i in range(cnt):
                d = self._call(c_void_p, c_uint64)(arr, self.S_OBJ_AT, i)
                layer_obj = self._call(c_void_p, c_void_p)(d, self.S_OBJ_KEY, k_layer)
                if layer_obj and int_val(layer_obj, self.sel(b"integerValue")) != 0:
                    continue
                owner_obj = self._call(c_void_p, c_void_p)(d, self.S_OBJ_KEY, k_owner)
                num_obj = self._call(c_void_p, c_void_p)(d, self.S_OBJ_KEY, k_num)
                owner = self._to_py_str(owner_obj)
                if owner and num_obj:
                    win_id = int(int_val(num_obj, self.sel(b"integerValue")))
                    out.append((owner, win_id))
            self.cf.CFRelease(arr)
        finally:
            self._call(None)(pool, self.S_RELEASE)
        return out

    def ocr_image_bytes(self, image_bytes: bytes) -> tuple[int, int, list[OcrLine]]:
        """Decode image bytes via ImageIO and recognize Japanese/English text via Apple Vision."""
        self._ensure_loaded()
        pool = self._call(c_void_p)(self._call(c_void_p)(self.cls(b"NSAutoreleasePool"), self.S_ALLOC), self.S_INIT)
        lines: list[OcrLine] = []
        width = 0
        height = 0
        try:
            ns_data = self._call(c_void_p, c_char_p, c_uint64)(
                self.cls(b"NSData"), self.S_DATA_BYTES, image_bytes, len(image_bytes)
            )
            src = self.imageio.CGImageSourceCreateWithData(ns_data, None)
            if not src:
                return 0, 0, []
            try:
                cg_img = self.imageio.CGImageSourceCreateImageAtIndex(src, 0, None)
                if not cg_img:
                    return 0, 0, []
                try:
                    width = int(self.cg.CGImageGetWidth(cg_img))
                    height = int(self.cg.CGImageGetHeight(cg_img))
                    opts = self._call(c_void_p)(self.cls(b"NSDictionary"), self.sel(b"dictionary"))
                    handler = self._call(c_void_p, c_void_p, c_void_p)(
                        self._call(c_void_p)(self.cls(b"VNImageRequestHandler"), self.S_ALLOC),
                        self.sel(b"initWithCGImage:options:"),
                        cg_img,
                        opts,
                    )
                    req = self._call(c_void_p)(self._call(c_void_p)(self.cls(b"VNRecognizeTextRequest"), self.S_ALLOC), self.S_INIT)
                    langs = self._call(c_void_p, c_void_p, c_void_p, c_void_p)(
                        self.cls(b"NSArray"),
                        self.sel(b"arrayWithObjects:"),
                        self._nsstr("ja-JP"),
                        self._nsstr("en-US"),
                        None,
                    )
                    self._call(None, c_void_p)(req, self.sel(b"setRecognitionLanguages:"), langs)
                    self._call(None, c_long)(req, self.sel(b"setRecognitionLevel:"), 0)  # accurate
                    self._call(None, c_bool)(req, self.sel(b"setUsesLanguageCorrection:"), True)
                    reqs = self._call(c_void_p, c_void_p)(self.cls(b"NSArray"), self.sel(b"arrayWithObject:"), req)
                    err = c_void_p()
                    ok = self._call(c_bool, c_void_p, c_void_p)(handler, self.sel(b"performRequests:error:"), reqs, byref(err))
                    if ok:
                        results = self._call(c_void_p)(req, self.sel(b"results"))
                        cnt = self._call(c_uint64)(results, self.S_COUNT) if results else 0
                        get_box = CFUNCTYPE(_CGRect, c_void_p, c_void_p)(self.msg_ptr)
                        s_top = self.sel(b"topCandidates:")
                        s_str = self.sel(b"string")
                        s_box = self.sel(b"boundingBox")
                        for i in range(cnt):
                            obs = self._call(c_void_p, c_uint64)(results, self.S_OBJ_AT, i)
                            top = self._call(c_void_p, c_uint64)(obs, s_top, 1)
                            if self._call(c_uint64)(top, self.S_COUNT) > 0:
                                cand = self._call(c_void_p, c_uint64)(top, self.S_OBJ_AT, 0)
                                text = self._to_py_str(self._call(c_void_p)(cand, s_str)).strip()
                                if text:
                                    box = get_box(obs, s_box)
                                    # Vision boundingBox origin is bottom-left; flip to top-left
                                    top_y = max(0.0, min(1.0, 1.0 - box.y - box.h))
                                    lines.append(OcrLine(text=text, x=box.x, y=top_y, w=box.w, h=box.h))
                finally:
                    self.cf.CFRelease(cg_img)
            finally:
                self.cf.CFRelease(src)
        finally:
            self._call(None)(pool, self.S_RELEASE)
        return width, height, lines

    def render_overlay_png(self, width: int, height: int, boxes: list[tuple[OcrLine, str]]) -> bytes:
        """Render English translation pills at OCR coordinates onto a transparent PNG."""
        w = max(64, min(width or 640, 2560))
        h = max(64, min(height or 480, 1440))
        if not boxes:
            return _minimal_transparent_png(w, h)

        self._ensure_loaded()
        pool = self._call(c_void_p)(self._call(c_void_p)(self.cls(b"NSAutoreleasePool"), self.S_ALLOC), self.S_INIT)
        try:
            cs = self.cg.CGColorSpaceCreateDeviceRGB()
            bctx = self.cg.CGBitmapContextCreate(None, w, h, 8, w * 4, cs, 1)
            self.cf.CFRelease(cs)
            if not bctx:
                return _minimal_transparent_png(w, h)
            try:
                font_name_key = ctypes.c_void_p.in_dll(self.ct, "kCTFontAttributeName").value
                fg_from_ctx_key = ctypes.c_void_p.in_dll(self.ct, "kCTForegroundColorFromContextAttributeName").value
                k_true = ctypes.c_void_p.in_dll(self.cf, "kCFBooleanTrue").value
                s_set = self.sel(b"setObject:forKey:")
                s_init_attr = self.sel(b"initWithString:attributes:")

                for line, translated in boxes:
                    if not translated:
                        continue
                    bx = max(4.0, line.x * w)
                    # Convert top-left box back to CoreGraphics bottom-left coords
                    bh = max(18.0, min(h * 0.25, line.h * h + 8.0))
                    by = max(4.0, h - (line.y * h) - bh)
                    font_size = max(12.0, min(28.0, bh * 0.62))
                    font = self.ct.CTFontCreateWithName(self._nsstr("HelveticaNeue-Medium"), font_size, None)

                    attrs = self._call(c_void_p)(self._call(c_void_p)(self.cls(b"NSMutableDictionary"), self.S_ALLOC), self.S_INIT)
                    self._call(None, c_void_p, c_void_p)(attrs, s_set, font, font_name_key)
                    self._call(None, c_void_p, c_void_p)(attrs, s_set, k_true, fg_from_ctx_key)
                    attr_str = self._call(c_void_p, c_void_p, c_void_p)(
                        self._call(c_void_p)(self.cls(b"NSAttributedString"), self.S_ALLOC),
                        s_init_attr,
                        self._nsstr(translated),
                        attrs,
                    )
                    ct_line = self.ct.CTLineCreateWithAttributedString(attr_str)
                    text_w = self.ct.CTLineGetTypographicBounds(ct_line, None, None, None)
                    pill_w = min(float(w) - bx - 4.0, max(line.w * w + 12.0, text_w + 14.0))

                    self.cg.CGContextSetRGBFillColor(bctx, 0.04, 0.07, 0.11, 0.88)
                    self.cg.CGContextFillRect(bctx, _CGRect(bx, by, pill_w, bh))

                    self.cg.CGContextSetRGBFillColor(bctx, 0.86, 0.96, 0.93, 1.0)
                    self.cg.CGContextSetTextPosition(bctx, bx + 7.0, by + max(4.0, (bh - font_size) * 0.45))
                    self.ct.CTLineDraw(ct_line, bctx)

                    self.cf.CFRelease(ct_line)
                    self.cf.CFRelease(font)

                cg_img = self.cg.CGBitmapContextCreateImage(bctx)
                if not cg_img:
                    return _minimal_transparent_png(w, h)
                try:
                    out_data = self._call(c_void_p)(self.cls(b"NSMutableData"), self.sel(b"data"))
                    dest = self.imageio.CGImageDestinationCreateWithData(out_data, self._nsstr("public.png"), 1, None)
                    if not dest:
                        return _minimal_transparent_png(w, h)
                    try:
                        self.imageio.CGImageDestinationAddImage(dest, cg_img, None)
                        if not self.imageio.CGImageDestinationFinalize(dest):
                            return _minimal_transparent_png(w, h)
                    finally:
                        self.cf.CFRelease(dest)
                    length = self._call(c_uint64)(out_data, self.sel(b"length"))
                    raw_ptr = self._call(c_void_p)(out_data, self.sel(b"bytes"))
                    return ctypes.string_at(raw_ptr, length)
                finally:
                    self.cf.CFRelease(cg_img)
            finally:
                self.cf.CFRelease(bctx)
        finally:
            self._call(None)(pool, self.S_RELEASE)


_MAC_BRIDGE = _MacOSVisionBridge()


def _tesseract_ocr(image_bytes: bytes) -> tuple[int, int, list[OcrLine]]:
    """Fallback OCR via Tesseract CLI when running on Linux, Windows, or Termux."""
    tess = shutil.which("tesseract")
    if not tess:
        raise RuntimeError(
            "Japanese OCR requires macOS Vision (built in) or Tesseract with Japanese language data (`tesseract-ocr-jpn`)."
        )
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        tf.write(image_bytes)
        tmp_path = Path(tf.name)
    try:
        langs = subprocess.run([tess, "--list-langs"], capture_output=True, text=True, timeout=3.0, check=False)
        lang_arg = "jpn+eng" if "jpn" in (langs.stdout + langs.stderr) else "eng"
        proc = subprocess.run(
            [tess, str(tmp_path), "stdout", "-l", lang_arg, "--psm", "6", "tsv"],
            capture_output=True,
            text=True,
            timeout=6.0,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or "Tesseract OCR failed")
        width, height = 640, 480
        lines: list[OcrLine] = []
        grouped: dict[tuple[int, int, int], list[tuple[int, int, int, int, str]]] = {}
        for row in proc.stdout.splitlines()[1:]:
            cols = row.split("\t")
            if len(cols) < 12:
                continue
            level = int(cols[0])
            if level == 1:
                width = max(1, int(cols[8]))
                height = max(1, int(cols[9]))
            elif level == 5 and cols[11].strip():
                key = (int(cols[2]), int(cols[3]), int(cols[4]))
                grouped.setdefault(key, []).append(
                    (int(cols[6]), int(cols[7]), int(cols[8]), int(cols[9]), cols[11].strip())
                )
        for words in grouped.values():
            x0 = min(w[0] for w in words)
            y0 = min(w[1] for w in words)
            x1 = max(w[0] + w[2] for w in words)
            y1 = max(w[1] + w[3] for w in words)
            text = " ".join(w[4] for w in words)
            lines.append(
                OcrLine(
                    text=text,
                    x=x0 / width,
                    y=y0 / height,
                    w=max(0.01, (x1 - x0) / width),
                    h=max(0.02, (y1 - y0) / height),
                )
            )
        return width, height, lines
    finally:
        tmp_path.unlink(missing_ok=True)


def recognize_japanese_in_image(image_bytes: bytes) -> tuple[int, int, list[OcrLine]]:
    """Run Japanese/English OCR on PNG/BMP/JPEG bytes using native OS engine."""
    if not image_bytes:
        return 0, 0, []
    if sys.platform == "darwin":
        return _MAC_BRIDGE.ocr_image_bytes(image_bytes)
    return _tesseract_ocr(image_bytes)


def render_translation_overlay_png(width: int, height: int, boxes: list[tuple[OcrLine, str]]) -> bytes:
    """Render translated English text overlay boxes onto a transparent PNG image."""
    if sys.platform == "darwin":
        return _MAC_BRIDGE.render_overlay_png(width, height, boxes)
    return _minimal_transparent_png(width or 640, height or 480)


def list_emulator_windows() -> list[tuple[str, int]]:
    """Return running emulator windows [(owner, window_id), ...] on macOS."""
    if sys.platform != "darwin":
        return []
    windows = _MAC_BRIDGE.list_windows()
    matched: list[tuple[str, int]] = []
    for preferred in EMULATOR_WINDOW_OWNERS:
        p_low = preferred.lower()
        for owner, win_id in windows:
            if p_low in owner.lower():
                matched.append((owner, win_id))
    return matched


def capture_emulator_window(preferred_emulator: str | None = None) -> tuple[str, bytes]:
    """Capture a screenshot PNG of the active emulator window (PCSX2, DuckStation, RetroArch, PPSSPP, etc.)."""
    if sys.platform != "darwin":
        raise RuntimeError(
            "Direct standalone window capture is currently supported on macOS; use RetroArch AI Service on Linux/Windows."
        )
    windows = list_emulator_windows()
    if not windows:
        raise RuntimeError(
            "No running emulator window found (open DuckStation, PCSX2, RetroArch, PPSSPP, Dolphin, Flycast, RPCS3, or Ryujinx)."
        )

    chosen_owner, chosen_id = windows[0]
    if preferred_emulator:
        pref_low = preferred_emulator.strip().lower()
        for owner, win_id in windows:
            if pref_low in owner.lower():
                chosen_owner, chosen_id = owner, win_id
                break

    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        tmp_path = Path(tf.name)
    try:
        proc = subprocess.run(
            ["/usr/sbin/screencapture", "-x", "-o", "-l", str(chosen_id), str(tmp_path)],
            capture_output=True,
            text=True,
            timeout=4.0,
            check=False,
        )
        if proc.returncode != 0 or not tmp_path.exists() or tmp_path.stat().st_size == 0:
            raise RuntimeError(
                f"Screen capture failed for {chosen_owner}. Grant Screen Recording permission in macOS System Settings -> Privacy & Security."
            )
        return chosen_owner, tmp_path.read_bytes()
    finally:
        tmp_path.unlink(missing_ok=True)


def translate_image_bytes(
    image_bytes: bytes,
    *,
    mode: str = "auto",
    source_name: str = "frame",
    only_japanese: bool = True,
    ocr_fn: Callable[[bytes], tuple[int, int, list[OcrLine]]] | None = None,
    translate_fn: Callable[[str], str] | None = None,
    overlay_fn: Callable[[int, int, list[tuple[OcrLine, str]]], bytes] | None = None,
) -> dict[str, object]:
    """Run OCR + Japanese-to-English translation + PNG overlay synthesis on raw image bytes."""
    reader = ocr_fn if ocr_fn is not None else recognize_japanese_in_image
    width, height, raw_lines = reader(image_bytes)

    entries: list[dict[str, object]] = []
    boxes: list[tuple[OcrLine, str]] = []
    for line in raw_lines:
        if only_japanese and not contains_japanese(line.text):
            continue
        tr = (
            translate_fn(line.text)
            if translate_fn is not None
            else translate_japanese_to_english(line.text, mode=mode)
        )
        if not tr:
            continue
        boxes.append((line, tr))
        entries.append(
            {
                "jp": line.text,
                "en": tr,
                "x": round(line.x, 4),
                "y": round(line.y, 4),
                "w": round(line.w, 4),
                "h": round(line.h, 4),
            }
        )

    renderer = overlay_fn if overlay_fn is not None else render_translation_overlay_png
    overlay_png = renderer(width or 640, height or 480, boxes)
    combined_text = "\n".join(str(item["en"]) for item in entries)
    return {
        "ok": True,
        "source": source_name,
        "mode": mode,
        "width": width,
        "height": height,
        "lines": entries,
        "text": combined_text,
        "overlay_png": overlay_png,
        "updated_at": time.time(),
    }


def process_ai_service_request(
    payload: dict[str, object],
    *,
    mode: str = "auto",
    ocr_fn: Callable[[bytes], tuple[int, int, list[OcrLine]]] | None = None,
    translate_fn: Callable[[str], str] | None = None,
    overlay_fn: Callable[[int, int, list[tuple[OcrLine, str]]], bytes] | None = None,
) -> dict[str, object]:
    """Process a RetroArch AI Service JSON payload (`{"image": "<b64>"}`) and return JSON response."""
    raw_b64 = payload.get("image")
    if not isinstance(raw_b64, str) or not raw_b64.strip():
        return {
            "image": base64.b64encode(_minimal_transparent_png(640, 480)).decode("ascii"),
            "text": "",
            "lines": [],
            "error": "Missing base64 'image' payload",
        }
    try:
        image_bytes = base64.b64decode(raw_b64)
    except ValueError as exc:
        return {
            "image": base64.b64encode(_minimal_transparent_png(640, 480)).decode("ascii"),
            "text": "",
            "lines": [],
            "error": f"Invalid base64 image: {exc}",
        }

    result = translate_image_bytes(
        image_bytes,
        mode=mode,
        source_name="RetroArch AI Service",
        only_japanese=True,
        ocr_fn=ocr_fn,
        translate_fn=translate_fn,
        overlay_fn=overlay_fn,
    )
    overlay_b64 = base64.b64encode(bytes(result["overlay_png"])).decode("ascii")  # type: ignore[arg-type]
    return {
        "image": overlay_b64,
        "text": str(result.get("text") or ""),
        "lines": result.get("lines") or [],
        "source": "RetroArch AI Service",
    }


def make_ai_service_server(
    host: str = "127.0.0.1",
    port: int = DEFAULT_AI_SERVICE_PORT,
    *,
    get_mode: Callable[[], str] | None = None,
    on_result: Callable[[dict[str, object]], None] | None = None,
) -> ThreadingHTTPServer:
    """Create a standalone RetroArch AI Service HTTP server (`http://localhost:4404/`)."""

    class _AIServiceHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def _send_json(self, status: int, body: dict[str, object]) -> None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                return

        def do_GET(self) -> None:
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "service": "taito-cab-studio-ai-translator", "port": port},
            )

        def do_POST(self) -> None:
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
                raw = self.rfile.read(length) if length > 0 else b"{}"
                payload = json.loads(raw.decode("utf-8", errors="replace"))
                if not isinstance(payload, dict):
                    payload = {}
                mode = get_mode() if get_mode is not None else "auto"
                res = process_ai_service_request(payload, mode=mode)
                if on_result is not None:
                    on_result(res)
                self._send_json(HTTPStatus.OK, res)
            except (ValueError, OSError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    server = ThreadingHTTPServer((host, port), _AIServiceHandler)
    server.daemon_threads = True
    return server
