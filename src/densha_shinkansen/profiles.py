"""System and game profile definitions for Taito Shinkansen (train) and Jet de Go! (flight) controllers."""

from __future__ import annotations

from dataclasses import dataclass
import re

from .protocol import (
    BUTTON_TO_OJD,
    GamepadSnapshot,
    JetControllerState,
    NotchStepper,
    ShinkansenState,
    StepperConfig,
    ThrottleStepper,
)


@dataclass(frozen=True, slots=True)
class ControllerProfile:
    """Describes how a physical controller maps onto a target emulator, core, or game."""

    id: str
    controller: str  # "shinkansen" | "jet"
    name: str
    system: str
    emulators: str
    games: str
    mode: str  # "native_analog" | "dual_stick" | "step_pulser" | "flight_analog" | "flight_step"
    axis_mode: str = "triggers"
    type2_rescale: bool = False
    enable_pine: bool = False
    enable_retroarch_leds: bool = False
    stepper: StepperConfig | None = None
    retroarch_core: str | None = None
    ojd_persona: str | None = None
    notes: str = ""


TRAIN_PROFILES: tuple[ControllerProfile, ...] = (
    ControllerProfile(
        id="pcsx2-shinkansen",
        controller="shinkansen",
        name="PS2 PCSX2 (Shinkansen Native + PINE LEDs)",
        system="PlayStation 2",
        emulators="PCSX2",
        games="Densha de Go! Shinkansen, Final, Professional 2, Ryojou-hen, Train Simulator: Kyushu Shinkansen",
        mode="native_analog",
        axis_mode="triggers",
        enable_pine=True,
        notes="Set PCSX2 USB Port 1 -> Train Controller -> Shinkansen (Axes Passthrough ON).",
    ),
    ControllerProfile(
        id="pcsx2-type2",
        controller="shinkansen",
        name="PS2 PCSX2 (Type 2 Train Controller)",
        system="PlayStation 2",
        emulators="PCSX2",
        games="Densha de Go! 3 Tsuukin-hen, Train Simulator + Densha de Go! Tokyo Kyukou",
        mode="native_analog",
        axis_mode="triggers",
        type2_rescale=True,
        enable_pine=False,
        notes="Set PCSX2 USB Port 1 -> Train Controller -> Type 2; rescales 14P/9B to 6P/10B.",
    ),
    ControllerProfile(
        id="retroarch-ps1",
        controller="shinkansen",
        name="PS1 RetroArch / DuckStation (Standard Pad Stepper)",
        system="PlayStation 1",
        emulators="RetroArch (Beetle PSX / SwanStation / PCSX ReARMed), DuckStation",
        games="Densha de Go! 1, 2, Nagoya Tetsudou, Pro, Kisha de Go!, The Train",
        mode="step_pulser",
        retroarch_core="Beetle PSX",
        ojd_persona="SDLCompatible",
        enable_retroarch_leds=True,
        stepper=StepperConfig(
            power_max_notch=5,
            brake_max_service_notch=8,
            power_up_control="DpadDown",
            power_down_control="DpadUp",
            brake_up_control="West",      # Square
            brake_down_control="South",   # Cross
            eb_control="North",           # Triangle
        ),
        notes="D-Pad Down/Up=Power +/-, Square/Cross=Brake +/-, Triangle=EB, Circle/Pedal=Horn.",
    ),
    ControllerProfile(
        id="duckstation-native",
        controller="shinkansen",
        name="PS1 DuckStation (Analog Axis Mode)",
        system="PlayStation 1",
        emulators="DuckStation (Standalone)",
        games="Densha de Go! 1, 2, Nagoya Tetsudou, Pro, Kisha de Go!",
        mode="native_analog",
        axis_mode="triggers",
        type2_rescale=True,
        ojd_persona="SDLCompatible",
        notes="Bind LeftTrigger (Brake) & RightTrigger (Power) in DuckStation DDGoController; rescales Release/N to 0.0 (no stuck notch 1) and EB/P13 to 1.0.",
    ),
    ControllerProfile(
        id="ps1-sl-de-ikou",
        controller="shinkansen",
        name="PS1 SL de Ikou! (DuckStation / RetroArch Standard Pad)",
        system="PlayStation 1",
        emulators="DuckStation (DigitalController), RetroArch (Beetle PSX / SwanStation)",
        games="Jouki Kikansha Unten Simulation: SL de Ikou! (SLPS-01739), SL de Ikou! II",
        mode="step_pulser",
        retroarch_core="Beetle PSX",
        ojd_persona="SDLCompatible",
        stepper=StepperConfig(
            power_max_notch=5,
            brake_max_service_notch=5,
            power_up_control="RightShoulder",
            power_down_control="RightTrigger",
            brake_up_control="LeftShoulder",
            brake_down_control="LeftTrigger",
            eb_control=None,
        ),
        notes="Set DuckStation Port 1 to DigitalController (SLPS-01739.ini); map Regulator=R1/R2, Brake=L1/L2, D-Pad=Reverser, C/Pedal=Whistle.",
    ),
    ControllerProfile(
        id="retroarch-psp",
        controller="shinkansen",
        name="PSP RetroArch / PPSSPP (Train Stepper)",
        system="PlayStation Portable",
        emulators="RetroArch (PPSSPP), PPSSPP Standalone",
        games="Densha de Go! Pocket (Yamanote/Chuo/Osaka/Tokaido), Final, Tokyo Kyukou",
        mode="step_pulser",
        retroarch_core="PPSSPP",
        ojd_persona="SDLCompatible",
        stepper=StepperConfig(
            power_max_notch=5,
            brake_max_service_notch=8,
            power_up_control="DpadDown",
            power_down_control="DpadUp",
            brake_up_control="West",      # Square
            brake_down_control="South",   # Cross
            eb_control="North",           # Triangle
        ),
        notes="Rescales Shinkansen 14P/9B to PSP 5P/8B+EB. Pedal/C=Circle (Horn).",
    ),
    ControllerProfile(
        id="retroarch-n64",
        controller="shinkansen",
        name="N64 RetroArch (Mupen64Plus-Next / ParaLLEl N64)",
        system="Nintendo 64",
        emulators="RetroArch (Mupen64Plus-Next, ParaLLEl N64)",
        games="Densha de Go! 64",
        mode="step_pulser",
        retroarch_core="Mupen64Plus-Next",
        ojd_persona="SDLCompatible",
        stepper=StepperConfig(
            power_max_notch=5,
            brake_max_service_notch=8,
            power_up_control="DpadDown",
            power_down_control="DpadUp",
            brake_up_control="East",      # N64 A
            brake_down_control="South",   # N64 B
            eb_control="North",           # C-Up / EB remap
        ),
        notes="Use Port 1 Standard Controller in Densha de Go! 64; D-Pad=Power, A/B=Brake, C-Up=EB.",
    ),
    ControllerProfile(
        id="retroarch-dreamcast",
        controller="shinkansen",
        name="Dreamcast RetroArch / Flycast",
        system="Sega Dreamcast",
        emulators="RetroArch (Flycast), Flycast Standalone",
        games="Densha de Go! 2 Kousoku-hen 3000-bandai",
        mode="step_pulser",
        retroarch_core="Flycast",
        ojd_persona="SDLCompatible",
        stepper=StepperConfig(
            power_max_notch=5,
            brake_max_service_notch=8,
            power_up_control="DpadDown",
            power_down_control="DpadUp",
            power_zero_control="LeftShoulder",
            brake_up_control="West",      # DC X
            brake_down_control="South",   # DC A
            eb_control="North",           # DC Y
        ),
        notes="Works in Dreamcast standard pad mode (L=Coast, X/A=Brake, Y=EB, B=Horn).",
    ),
    ControllerProfile(
        id="retroarch-saturn",
        controller="shinkansen",
        name="Sega Saturn RetroArch (Beetle Saturn / Kronos)",
        system="Sega Saturn",
        emulators="RetroArch (Beetle Saturn, YabaSanshiro, Yabause)",
        games="Densha de Go! EX",
        mode="step_pulser",
        retroarch_core="Beetle Saturn",
        ojd_persona="SDLCompatible",
        stepper=StepperConfig(
            power_max_notch=5,
            brake_max_service_notch=8,
            power_up_control="DpadDown",
            power_down_control="DpadUp",
            brake_up_control="West",
            brake_down_control="South",
            eb_control="North",
        ),
        notes="Maps Saturn 6-button pad for Densha de Go! EX.",
    ),
    ControllerProfile(
        id="retroarch-wii",
        controller="shinkansen",
        name="Wii RetroArch / Dolphin (Shinkansen EX)",
        system="Nintendo Wii",
        emulators="RetroArch (Dolphin), Dolphin Standalone",
        games="Densha de Go! Shinkansen EX: Sanyou Shinkansen-hen",
        mode="step_pulser",
        retroarch_core="Dolphin",
        ojd_persona="SDLCompatible",
        stepper=StepperConfig(
            power_max_notch=13,
            brake_max_service_notch=7,
            power_up_control="DpadDown",
            power_down_control="DpadUp",
            brake_up_control="West",
            brake_down_control="South",
            eb_control="North",
        ),
        notes="1:1 13P/7B+EB notch stepping for Wii Classic / Sideways Wiimote control scheme.",
    ),
    ControllerProfile(
        id="retroarch-ds",
        controller="shinkansen",
        name="Nintendo DS RetroArch (melonDS / DeSmuME)",
        system="Nintendo DS",
        emulators="RetroArch (melonDS, melonDS DS, DeSmuME)",
        games="Densha de Go! Tokubetsu-hen: Fukkatsu Shouwa no Yamanotesen",
        mode="step_pulser",
        retroarch_core="melonDS",
        ojd_persona="SDLCompatible",
        stepper=StepperConfig(
            power_max_notch=5,
            brake_max_service_notch=8,
            power_up_control="DpadDown",
            power_down_control="DpadUp",
            brake_up_control="West",
            brake_down_control="South",
            eb_control="North",
        ),
        notes="Standard DS pad stepping (enable Button Controls in-game).",
    ),
    ControllerProfile(
        id="retroarch-mame",
        controller="shinkansen",
        name="Arcade MAME (Step Inc/Dec Mode)",
        system="Arcade (Taito JC)",
        emulators="RetroArch (MAME), MAME Standalone",
        games="Densha de Go! 1, EX, 2, 2 3000-bandai, 3 Tsuukin-hen",
        mode="step_pulser",
        retroarch_core="MAME",
        ojd_persona="SDLCompatible",
        stepper=StepperConfig(
            power_max_notch=5,
            brake_max_service_notch=8,
            power_up_control="DpadDown",
            power_down_control="DpadUp",
            brake_up_control="West",
            brake_down_control="South",
            eb_control="North",
        ),
        notes="Bind MAME Tab -> Input (this machine) Throttle/Brake Inc & Dec to these buttons.",
    ),
    ControllerProfile(
        id="retroarch-mame-analog",
        controller="shinkansen",
        name="Arcade MAME (Analog Trigger Axes)",
        system="Arcade (Taito JC)",
        emulators="RetroArch (MAME), MAME Standalone",
        games="Densha de Go! 1, EX, 2, 3 (Analog Brake/Throttle)",
        mode="native_analog",
        axis_mode="triggers",
        retroarch_core="MAME",
        ojd_persona="SDLCompatible",
        notes="Bind LeftTrigger (Brake Analog) & RightTrigger (Throttle) in MAME Tab menu.",
    ),
    ControllerProfile(
        id="retroarch-lrps2",
        controller="shinkansen",
        name="PS2 RetroArch LRPS2 / ARMSX2 / Ongakukan Train Simulator",
        system="PlayStation 2",
        emulators="RetroArch (LRPS2, ARMSX2), PCSX2 DualShock 2 mode",
        games="Train Simulator (Yamanote/Midousuji/Kyushu), Densha de Go! DS2 mode",
        mode="step_pulser",
        retroarch_core="LRPS2",
        ojd_persona="SDLCompatible",
        stepper=StepperConfig(
            power_max_notch=5,
            brake_max_service_notch=8,
            power_up_control="DpadDown",
            power_down_control="DpadUp",
            brake_up_control="West",
            brake_down_control="South",
            eb_control="North",
        ),
        notes="For LRPS2 core or Ongakukan Train Simulator titles using DualShock 2 step controls.",
    ),
    ControllerProfile(
        id="rpcs3-railfan",
        controller="shinkansen",
        name="PS3 RPCS3 (Railfan)",
        system="PlayStation 3",
        emulators="RPCS3",
        games="Railfan (Chuo Line, Keihan, Taiwan High Speed Rail)",
        mode="step_pulser",
        stepper=StepperConfig(
            power_max_notch=5,
            brake_max_service_notch=8,
            power_up_control="DpadUp",
            power_down_control="DpadDown",
            brake_up_control="West",
            brake_down_control="South",
            eb_control="North",
        ),
        notes="Maps Railfan DualShock 3 step controls (D-Pad Up/Down=Power, Square/Cross=Brake).",
    ),
    ControllerProfile(
        id="switch-yamanote",
        controller="shinkansen",
        name="Switch / PS4 (Densha de Go!! Hashirou Yamanote Sen)",
        system="Nintendo Switch / PS4 / PC",
        emulators="Ryujinx, Eden, Switch/PS4 Adapters",
        games="Densha de Go!! Hashirou Yamanote Sen",
        mode="dual_stick",
        axis_mode="dual-stick-switch",
        notes="LeftStickY=Power, RightStickY=Brake; matches Standard Two-Handle stick mode.",
    ),
    ControllerProfile(
        id="pc-trainsim",
        controller="shinkansen",
        name="PC Train Simulators (OpenBVE / BVE / JR East / Train Sim World)",
        system="Windows / macOS / Linux PC",
        emulators="OpenBVE, JR East Train Simulator, Train Sim World, Densha de Go! PC",
        games="OpenBVE, BVE Trainsim, JR East Train Simulator, Train Sim World",
        mode="dual_stick",
        axis_mode="sticks",
        notes="Publishes LeftStickY (Power) and RightStickY (Brake) + Pedal=Horn.",
    ),
)

JET_PROFILES: tuple[ControllerProfile, ...] = (
    ControllerProfile(
        id="jet-ps1",
        controller="jet",
        name="PS1 Jet de Go! (RetroArch / DuckStation)",
        system="PlayStation 1",
        emulators="RetroArch (Beetle PSX / SwanStation / PCSX ReARMed), DuckStation",
        games="Jet de Go! Let's Go By Airliner",
        mode="flight_step",
        retroarch_core="Beetle PSX",
        ojd_persona="SDLCompatible",
        notes="Yoke -> LeftStick, Throttle -> stepped Circle/Cross (or RightStickY with --jet-throttle-mode axis).",
    ),
    ControllerProfile(
        id="jet-ps2",
        controller="jet",
        name="PS2 Jet de Go! 2 (PCSX2 / LRPS2)",
        system="PlayStation 2",
        emulators="PCSX2, RetroArch (LRPS2)",
        games="Jet de Go! 2: Let's Go By Airliner",
        mode="flight_analog",
        retroarch_core="LRPS2",
        notes="Yoke -> LeftStickX/Y, Throttle -> RightStickY & Triggers, Gear/Flaps/Seatbelts mapped.",
    ),
    ControllerProfile(
        id="jet-psp",
        controller="jet",
        name="PSP Jet de Go! Pocket (RetroArch / PPSSPP)",
        system="PlayStation Portable",
        emulators="RetroArch (PPSSPP), PPSSPP Standalone",
        games="Jet de Go! Pocket",
        mode="flight_step",
        retroarch_core="PPSSPP",
        ojd_persona="SDLCompatible",
        notes="Yoke -> LeftStick, Throttle -> stepped Circle/Cross, Gear=Square, Seatbelts=Triangle.",
    ),
    ControllerProfile(
        id="flight-sim",
        controller="jet",
        name="Universal Flight Simulators (Pilotwings / Ace Combat / MSFS / X-Plane)",
        system="SNES / N64 / PS1 / PS2 / Dreamcast / PSP / PC / Mac",
        emulators="RetroArch (all flight cores), PCSX2, Dolphin, Flycast, PPSSPP, MSFS, X-Plane, FlightGear",
        games="Pilotwings, Ace Combat, Sky Odyssey, Aerowings, After Burner, FlightGear, X-Plane",
        mode="flight_analog",
        notes="Yoke -> LeftStickX/Y, Throttle -> RightTrigger (and RightStickY), Yaw/Flaps -> L1/R1.",
    ),
)

ALL_PROFILES: tuple[ControllerProfile, ...] = (*TRAIN_PROFILES, *JET_PROFILES)
PROFILE_MAP: dict[str, ControllerProfile] = {p.id: p for p in ALL_PROFILES}

PROFILE_ALIASES: dict[str, str] = {
    "pcsx2": "pcsx2-shinkansen",
    "shinkansen": "pcsx2-shinkansen",
    "type2": "pcsx2-type2",
    "ps1": "retroarch-ps1",
    "retroarch": "retroarch-ps1",
    "beetle-psx": "retroarch-ps1",
    "swanstation": "retroarch-ps1",
    "duckstation": "duckstation-native",
    "sl-de-ikou": "ps1-sl-de-ikou",
    "slps-01739": "ps1-sl-de-ikou",
    "psp": "retroarch-psp",
    "ppsspp": "retroarch-psp",
    "n64": "retroarch-n64",
    "mupen64": "retroarch-n64",
    "dreamcast": "retroarch-dreamcast",
    "flycast": "retroarch-dreamcast",
    "saturn": "retroarch-saturn",
    "wii": "retroarch-wii",
    "dolphin": "retroarch-wii",
    "ds": "retroarch-ds",
    "melonds": "retroarch-ds",
    "mame": "retroarch-mame",
    "mame-analog": "retroarch-mame-analog",
    "lrps2": "retroarch-lrps2",
    "railfan": "rpcs3-railfan",
    "ps3": "rpcs3-railfan",
    "switch": "switch-yamanote",
    "yamanote": "switch-yamanote",
    "pc": "pc-trainsim",
    "jet": "jet-ps1",
    "jet1": "jet-ps1",
    "jet2": "jet-ps2",
    "jet-pocket": "jet-psp",
    "flight": "flight-sim",
}


@dataclass(frozen=True, slots=True)
class GameCatalogEntry:
    """Selectable game title mapping directly to the best controller profile and LED support."""

    id: str
    title: str
    system: str
    emulator: str
    profile_id: str
    controller: str
    leds_supported: bool = False
    serials: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    notes: str = ""


_GAME_NORM_RE = re.compile(r"[^a-z0-9]+")


def _norm_game_text(text: str) -> str:
    return _GAME_NORM_RE.sub("", text.strip().lower())


# Ordered from most specific titles/serials to broader series fallbacks so live matching picks accurately.
GAME_CATALOG: tuple[GameCatalogEntry, ...] = (
    # --- PS2 PCSX2 (Full PINE Hardware LEDs) ---
    GameCatalogEntry(
        id="ps2-shinkansen",
        title="Densha de Go! Shinkansen: San'you Shinkansen-hen",
        system="PlayStation 2",
        emulator="PCSX2",
        profile_id="pcsx2-shinkansen",
        controller="shinkansen",
        leds_supported=True,
        serials=("SLPM-65039",),
        keywords=("san'you shinkansen", "sanyou shinkansen", "sanyo shinkansen", "go! shinkansen", "go shinkansen"),
        notes="Native Shinkansen controller + full PINE 7-segment, bars, door lamp, and rumble.",
    ),
    GameCatalogEntry(
        id="ps2-final",
        title="Densha de Go! Final",
        system="PlayStation 2",
        emulator="PCSX2",
        profile_id="pcsx2-shinkansen",
        controller="shinkansen",
        leds_supported=True,
        serials=("SLPM-65590",),
        keywords=("final",),
        notes="Native Shinkansen controller + full PINE LEDs & rumble.",
    ),
    GameCatalogEntry(
        id="ps2-pro2",
        title="Densha de Go! Professional 2",
        system="PlayStation 2",
        emulator="PCSX2",
        profile_id="pcsx2-shinkansen",
        controller="shinkansen",
        leds_supported=True,
        serials=("SLPM-65243",),
        keywords=("professional 2", "pro 2", "pro2"),
        notes="Native Shinkansen controller + full PINE LEDs & rumble.",
    ),
    GameCatalogEntry(
        id="ps2-ryojou",
        title="Densha de Go! Ryojou-hen",
        system="PlayStation 2",
        emulator="PCSX2",
        profile_id="pcsx2-shinkansen",
        controller="shinkansen",
        leds_supported=True,
        serials=("SLPM-65148",),
        keywords=("ryojou", "ryojo"),
        notes="Native Shinkansen controller + full PINE LEDs & rumble.",
    ),
    GameCatalogEntry(
        id="ps2-kyushu",
        title="Train Simulator: Kyushu Shinkansen",
        system="PlayStation 2",
        emulator="PCSX2",
        profile_id="pcsx2-shinkansen",
        controller="shinkansen",
        leds_supported=True,
        serials=("SLPM-67006",),
        keywords=("kyushu shinkansen", "kyushu"),
        notes="Native Shinkansen controller + PINE EE telemetry (speed, ATC, door lamp).",
    ),
    # --- PS2 PCSX2 (Type 2 Required) ---
    GameCatalogEntry(
        id="ps2-ddg3",
        title="Densha de Go! 3: Tsuukin-hen",
        system="PlayStation 2",
        emulator="PCSX2",
        profile_id="pcsx2-type2",
        controller="shinkansen",
        leds_supported=False,
        serials=("SLPM-62052", "SLPM-62051"),
        keywords=("tsuukin", "tsukin", "go! 3", "go 3"),
        notes="Set PCSX2 USB Port 1 -> Train Controller -> Type 2 (game does not use Shinkansen USB).",
    ),
    GameCatalogEntry(
        id="ps2-tokyo-kyukou",
        title="Train Simulator + Densha de Go! Tokyo Kyukou",
        system="PlayStation 2",
        emulator="PCSX2",
        profile_id="pcsx2-type2",
        controller="shinkansen",
        leds_supported=False,
        serials=("SLPM-65083",),
        keywords=("tokyo kyukou", "kyukou", "tokyu"),
        notes="Set PCSX2 USB Port 1 -> Train Controller -> Type 2.",
    ),
    GameCatalogEntry(
        id="ps2-train-sim",
        title="Ongakukan Train Simulator (Yamanote / Midousuji / Real)",
        system="PlayStation 2",
        emulator="RetroArch (LRPS2 / ARMSX2) or PCSX2 DS2",
        profile_id="retroarch-lrps2",
        controller="shinkansen",
        leds_supported=False,
        serials=("SLPM-65027", "SLPM-65432", "SLPM-65115"),
        keywords=("train simulator real", "yamanote-sen", "midousuji", "midosuji"),
        notes="Uses DualShock 2 step controls (enable LRPS2 / PCSX2 DualShock 2 mode).",
    ),
    GameCatalogEntry(
        id="ps2-keikyu",
        title="The Keihin Kyuukou: Train Simulator Real",
        system="PlayStation 2",
        emulator="PCSX2 / RetroArch (LRPS2)",
        profile_id="pcsx2-type2",
        controller="shinkansen",
        leds_supported=False,
        serials=("SLPM-65170",),
        keywords=("keihin kyuukou", "keihin kyuko", "keikyu"),
        notes="Ongakukan / Taito Keikyu Line simulation; supports PCSX2 Type 2 or DualShock 2 mode.",
    ),
    GameCatalogEntry(
        id="ps2-keisei-asakusa",
        title="Train Simulator: Keisei, Toei Asakusa & Keikyuusen",
        system="PlayStation 2",
        emulator="PCSX2 / RetroArch (LRPS2)",
        profile_id="pcsx2-type2",
        controller="shinkansen",
        leds_supported=False,
        serials=("SLPM-66130",),
        keywords=("keisei", "toei asakusa", "keikyuusen"),
        notes="Three-company Tokyo-Haneda/Narita through-service simulation.",
    ),
    GameCatalogEntry(
        id="ps2-simple2000-untenshi",
        title="Simple 2000 Series Vol. 22: The Tsuukin Densha Untenshi",
        system="PlayStation 2",
        emulator="RetroArch (LRPS2) / PCSX2 DS2",
        profile_id="retroarch-lrps2",
        controller="shinkansen",
        leds_supported=False,
        serials=("SLPM-62285",),
        keywords=("simple 2000", "tsuukin densha untenshi", "untenshi"),
        notes="Commuter rail driver simulation using standard PS2 step controls.",
    ),
    GameCatalogEntry(
        id="ps2-a-ressha-trainkit",
        title="Train Kit for A-Ressha de Ikou 2001",
        system="PlayStation 2",
        emulator="RetroArch (LRPS2) / PCSX2 DS2",
        profile_id="retroarch-lrps2",
        controller="shinkansen",
        leds_supported=False,
        serials=("SLPM-65088",),
        keywords=("train kit", "a ressha", "a-ressha"),
        notes="A-Train 2001 cab-view & timetable expansion; standard PS2 pad mode.",
    ),
    # --- PS1 RetroArch / DuckStation (Live RAM Telemetry -> Shinkansen LEDs) ---
    GameCatalogEntry(
        id="ps1-nagoya",
        title="Densha de Go! Nagoya Tetsudou-hen (Meitetsu)",
        system="PlayStation 1",
        emulator="RetroArch (Beetle PSX / SwanStation)",
        profile_id="retroarch-ps1",
        controller="shinkansen",
        leds_supported=True,
        serials=("SLPM-86424",),
        keywords=("nagoya", "meitetsu"),
        notes="Supports live PS1 RetroArch speed/ATC/door LED sync via UDP 55355.",
    ),
    GameCatalogEntry(
        id="ps1-pro",
        title="Densha de Go! Professional Shiyou",
        system="PlayStation 1",
        emulator="RetroArch (Beetle PSX / SwanStation)",
        profile_id="retroarch-ps1",
        controller="shinkansen",
        leds_supported=True,
        serials=("SLPM-86378", "SLPM-86705"),
        keywords=("professional shiyou", "professional"),
        notes="Supports live PS1 RetroArch speed/ATC/door LED sync via UDP 55355.",
    ),
    GameCatalogEntry(
        id="ps1-kisha",
        title="Kisha de Go!",
        system="PlayStation 1",
        emulator="RetroArch (Beetle PSX / SwanStation)",
        profile_id="retroarch-ps1",
        controller="shinkansen",
        leds_supported=True,
        serials=("SLPM-86449",),
        keywords=("kisha de go", "kisha"),
        notes="Supports live PS1 RetroArch speed/ATC/door LED sync via UDP 55355.",
    ),
    GameCatalogEntry(
        id="ps1-ddg2",
        title="Densha de Go! 2 (PS1)",
        system="PlayStation 1",
        emulator="RetroArch (Beetle PSX / SwanStation)",
        profile_id="retroarch-ps1",
        controller="shinkansen",
        leds_supported=True,
        serials=("SLPM-86142", "SLPM-86141"),
        keywords=("densha de go! 2", "densha de go 2", "de go! 2", "de go 2"),
        notes="Supports live PS1 RetroArch speed/ATC/door LED sync via UDP 55355.",
    ),
    GameCatalogEntry(
        id="ps1-ddg1",
        title="Densha de Go! (PS1)",
        system="PlayStation 1",
        emulator="RetroArch (Beetle PSX / SwanStation)",
        profile_id="retroarch-ps1",
        controller="shinkansen",
        leds_supported=True,
        serials=("SLPS-01150", "SLPM-86263", "SLPM-87212"),
        keywords=("densha de go! (japan)", "densha de go (japan)", "slps01150"),
        notes="Supports live PS1 RetroArch speed/ATC/door LED sync via UDP 55355.",
    ),
    GameCatalogEntry(
        id="ps1-sl-ikoi2",
        title="Jouki Kikansha Unten Simulation: SL de Ikou! II",
        system="PlayStation 1",
        emulator="DuckStation (DigitalController) / RetroArch",
        profile_id="ps1-sl-de-ikou",
        controller="shinkansen",
        leds_supported=False,
        serials=("SLPS-02478",),
        keywords=("sl de ikou! ii", "sl de ikou ii", "sl de ikou 2", "sl de ikoi 2", "slps02478"),
        notes="Standard DigitalController (per-game SLPS-02478.ini); Regulator=R1/R2, Brake=L1/L2, L1=Sand, L2=View, R2=Drain.",
    ),
    GameCatalogEntry(
        id="ps1-sl-ikoi",
        title="Jouki Kikansha Unten Simulation: SL de Ikou! (Steam Locomotive)",
        system="PlayStation 1",
        emulator="DuckStation (DigitalController) / RetroArch",
        profile_id="ps1-sl-de-ikou",
        controller="shinkansen",
        leds_supported=False,
        serials=("SLPS-01739",),
        keywords=("sl de ikou", "sl de ikoi", "jouki kikansha", "slps01739"),
        notes="Tomy steam sim rejects DDGoController; uses per-game DigitalController (Regulator R1/R2, Brake L1/L2, Pedal=Whistle).",
    ),
    GameCatalogEntry(
        id="ps1-gatan-goton",
        title="N Gauge Unten Kibun Game: Hassha Orai! Gatan Goton",
        system="PlayStation 1",
        emulator="DuckStation (DigitalController) / RetroArch",
        profile_id="retroarch-ps1",
        controller="shinkansen",
        leds_supported=False,
        serials=("SLPM-86217",),
        keywords=("gatan goton", "hassha orai", "n gauge", "slpm86217"),
        notes="Uses DigitalController (per-game SLPM-86217.ini); D-Pad Down/Up=Power +/-, Square/Cross=Brake +/-, Circle/Pedal=Horn.",
    ),
    GameCatalogEntry(
        id="ps1-plarail",
        title="Densha Daisuki: Plarail ga Ippai",
        system="PlayStation 1",
        emulator="DuckStation (DigitalController) / RetroArch",
        profile_id="retroarch-ps1",
        controller="shinkansen",
        leds_supported=False,
        serials=("SLPS-01753",),
        keywords=("plarail", "densha daisuki", "slps01753"),
        notes="TOMY Plarail train sim using DigitalController (per-game SLPS-01753.ini); D-Pad Down/Up=Power +/-, Square/Cross=Brake +/-, Circle/Pedal=Horn.",
    ),
    # --- Other Consoles, Arcade, Switch, PC ---
    GameCatalogEntry(
        id="wii-shinkansen-ex",
        title="Densha de Go! Shinkansen EX: Sanyou Shinkansen-hen",
        system="Nintendo Wii",
        emulator="RetroArch (Dolphin) / Dolphin",
        profile_id="retroarch-wii",
        controller="shinkansen",
        leds_supported=False,
        serials=("RD9J", "RD9J18"),
        keywords=("shinkansen ex",),
        notes="1:1 13P/7B+EB notch stepping for Wii Dolphin.",
    ),
    GameCatalogEntry(
        id="n64-ddg64",
        title="Densha de Go! 64",
        system="Nintendo 64",
        emulator="RetroArch (Mupen64Plus-Next / ParaLLEl N64)",
        profile_id="retroarch-n64",
        controller="shinkansen",
        leds_supported=False,
        keywords=("go! 64", "go 64", "ddg64"),
        notes="Standard N64 controller step mode.",
    ),
    GameCatalogEntry(
        id="dc-ddg2",
        title="Densha de Go! 2 Kousoku-hen 3000-bandai",
        system="Sega Dreamcast",
        emulator="RetroArch (Flycast) / Flycast",
        profile_id="retroarch-dreamcast",
        controller="shinkansen",
        leds_supported=False,
        keywords=("kousoku", "3000-bandai", "3000bandai"),
        notes="Dreamcast standard pad step mode.",
    ),
    GameCatalogEntry(
        id="saturn-ex",
        title="Densha de Go! EX (Sega Saturn)",
        system="Sega Saturn",
        emulator="RetroArch (Beetle Saturn / Kronos)",
        profile_id="retroarch-saturn",
        controller="shinkansen",
        leds_supported=False,
        keywords=("go! ex", "go ex"),
        notes="Saturn 6-button pad step mode.",
    ),
    GameCatalogEntry(
        id="psp-pocket",
        title="Densha de Go! Pocket (Yamanote / Chuo / Osaka / Tokaido)",
        system="PlayStation Portable",
        emulator="RetroArch (PPSSPP) / PPSSPP",
        profile_id="retroarch-psp",
        controller="shinkansen",
        leds_supported=False,
        serials=("ULJM-05044", "ULJM-05076", "ULJM-05121", "ULJM-05158"),
        keywords=("pocket",),
        notes="PSP step pulser mode (5P/8B+EB).",
    ),
    GameCatalogEntry(
        id="psp-mobile-ts-keisei",
        title="Mobile Train Simulator: Keisei / Toei Asakusa / Keikyuusen",
        system="PlayStation Portable",
        emulator="RetroArch (PPSSPP) / PPSSPP",
        profile_id="retroarch-psp",
        controller="shinkansen",
        leds_supported=False,
        serials=("ULJM-05008", "ULJM-05107"),
        keywords=("mobile train simulator", "keisei", "toei asakusa", "keikyuusen"),
        notes="PSP live-video Keisei/Toei/Keikyu simulation using step pulser mode.",
    ),
    GameCatalogEntry(
        id="psp-mobile-ts-tokyu",
        title="Mobile Train Simulator + Densha de Go! Tokyo Kyuukou-hen",
        system="PlayStation Portable",
        emulator="RetroArch (PPSSPP) / PPSSPP",
        profile_id="retroarch-psp",
        controller="shinkansen",
        leds_supported=False,
        serials=("ULJM-05012",),
        keywords=("mobile train simulator", "tokyo kyuukou", "tokyu"),
        notes="PSP Tokyu Toyoko / Den-en-toshi / Oimachi simulation.",
    ),
    GameCatalogEntry(
        id="ds-shouwa",
        title="Densha de Go! Tokubetsu-hen: Shouwa no Yamanotesen",
        system="Nintendo DS",
        emulator="RetroArch (melonDS / DeSmuME)",
        profile_id="retroarch-ds",
        controller="shinkansen",
        leds_supported=False,
        keywords=("shouwa", "showa", "tokubetsu"),
        notes="Nintendo DS button step mode.",
    ),
    GameCatalogEntry(
        id="mame-arcade",
        title="Densha de Go! Arcade (Taito JC / MAME)",
        system="Arcade (Taito JC)",
        emulator="RetroArch (MAME) / MAME",
        profile_id="retroarch-mame",
        controller="shinkansen",
        leds_supported=False,
        keywords=("densha1", "densha2", "densha3", "taito jc"),
        notes="Arcade step Inc/Dec mode (or choose retroarch-mame-analog for analog axes).",
    ),
    GameCatalogEntry(
        id="ps3-railfan",
        title="Railfan (Chuo / Keihan / Taiwan High Speed Rail)",
        system="PlayStation 3",
        emulator="RPCS3",
        profile_id="rpcs3-railfan",
        controller="shinkansen",
        leds_supported=False,
        keywords=("railfan", "taiwan high speed"),
        notes="RPCS3 DualShock 3 step mode.",
    ),
    GameCatalogEntry(
        id="switch-yamanote",
        title="Densha de Go!! Hashirou Yamanote Sen",
        system="Switch / PS4 / PC",
        emulator="Ryujinx / Eden / Adapter",
        profile_id="switch-yamanote",
        controller="shinkansen",
        leds_supported=False,
        keywords=("hashirou", "hashiro", "yamanote sen"),
        notes="Dual-stick mapping matching Two-Handle stick mode.",
    ),
    GameCatalogEntry(
        id="pc-trainsim",
        title="OpenBVE / BVE / JR East Train Simulator / Train Sim World",
        system="PC / Mac / Linux",
        emulator="Standalone PC Simulator",
        profile_id="pc-trainsim",
        controller="shinkansen",
        leds_supported=False,
        keywords=("openbve", "bve", "jr east", "train sim world"),
        notes="LeftStickY=Power, RightStickY=Brake, Pedal=Horn.",
    ),
    # --- Jet de Go! Flight Simulator Titles ---
    GameCatalogEntry(
        id="jet-ps2-title",
        title="Jet de Go! 2: Let's Go By Airliner",
        system="PlayStation 2",
        emulator="PCSX2 / RetroArch (LRPS2)",
        profile_id="jet-ps2",
        controller="jet",
        leds_supported=False,
        serials=("SLPM-62171", "SLPM-65080"),
        keywords=("jet de go! 2", "jet de go 2"),
        notes="Jet de Go! PS1/USB yoke + analog throttle.",
    ),
    GameCatalogEntry(
        id="jet-psp-title",
        title="Jet de Go! Pocket",
        system="PlayStation Portable",
        emulator="RetroArch (PPSSPP) / PPSSPP",
        profile_id="jet-psp",
        controller="jet",
        leds_supported=False,
        serials=("ULJM-05074",),
        keywords=("jet de go! pocket", "jet de go pocket"),
        notes="Jet de Go! yoke + stepped throttle.",
    ),
    GameCatalogEntry(
        id="psp-airport-hero",
        title="Boku wa Koukuu Kanseikan: Airport Hero (Haneda / Kankuu / Naha / Narita)",
        system="PlayStation Portable",
        emulator="RetroArch (PPSSPP) / PPSSPP",
        profile_id="jet-psp",
        controller="jet",
        leds_supported=False,
        serials=("ULJM-05060", "ULJM-05127", "ULJM-05197", "ULJS-00050"),
        keywords=("koukuu kanseikan", "airport hero", "haneda", "kankuu", "naha", "narita"),
        notes="Air Traffic Control simulator; pair with Taito Cab Studio live Japanese->English ATC translator.",
    ),
    GameCatalogEntry(
        id="jet-ps1-title",
        title="Jet de Go! Let's Go By Airliner",
        system="PlayStation 1",
        emulator="RetroArch (Beetle PSX / SwanStation) / DuckStation",
        profile_id="jet-ps1",
        controller="jet",
        leds_supported=False,
        serials=("SLPS-02387", "SLPM-86452"),
        keywords=("jet de go", "airliner"),
        notes="Jet de Go! yoke + stepped throttle.",
    ),
    GameCatalogEntry(
        id="flight-sim-title",
        title="Pilotwings / Ace Combat / MSFS / X-Plane / FlightGear",
        system="Multi-System / PC",
        emulator="RetroArch / PCSX2 / Dolphin / PC Flight Sims",
        profile_id="flight-sim",
        controller="jet",
        leds_supported=False,
        keywords=("pilotwings", "ace combat", "sky odyssey", "aerowings", "flightgear", "x-plane", "msfs"),
        notes="Universal analog flight yoke & trigger throttle.",
    ),
)

GAME_CATALOG_MAP: dict[str, GameCatalogEntry] = {g.id: g for g in GAME_CATALOG}


def resolve_game_entry(game_id: str) -> GameCatalogEntry:
    """Resolve a GameCatalogEntry by its canonical ID."""
    key = game_id.strip().lower()
    if key not in GAME_CATALOG_MAP:
        raise ValueError(f"Unknown game ID {game_id!r}")
    return GAME_CATALOG_MAP[key]


def match_game_entry(
    title: str = "",
    *,
    serial: str = "",
    system: str = "",
    emulator: str = "",
    controller: str = "auto",
) -> GameCatalogEntry | None:
    """Match a running game's serial, title, and system/emulator hints to a GAME_CATALOG entry."""
    norm_serial = _norm_game_text(serial)
    norm_title = _norm_game_text(title)
    lower_title = (title or "").strip().lower()
    norm_sys = _norm_game_text(system)
    norm_emu = _norm_game_text(emulator)

    candidates = [
        g for g in GAME_CATALOG if controller in ("auto", "") or g.controller == controller
    ]

    if norm_serial:
        for g in candidates:
            for s in g.serials:
                if _norm_game_text(s) == norm_serial or _norm_game_text(s) in norm_serial:
                    return g
    if norm_title:
        for g in candidates:
            for s in g.serials:
                if _norm_game_text(s) in norm_title:
                    return g

    def _matches_platform(g: GameCatalogEntry) -> bool:
        gsys = _norm_game_text(g.system)
        gemu = _norm_game_text(g.emulator)
        if norm_sys:
            sys_tokens = {
                "ps2": ("playstation2", "ps2", "pcsx2", "lrps2"),
                "ps1": ("playstation1", "playstation", "ps1", "psx", "duckstation", "swanstation", "beetlepsx", "pcsx"),
                "psp": ("playstationportable", "psp", "ppsspp"),
                "n64": ("nintendo64", "n64", "mupen64", "parallel"),
                "dc": ("dreamcast", "flycast"),
                "sat": ("saturn", "kronos", "yabause", "yabasanshiro"),
                "wii": ("wii", "dolphin"),
                "nds": ("nintendods", "nds", "melonds", "desmume"),
                "mame": ("arcade", "mame"),
            }
            for toks in sys_tokens.values():
                if any(t in norm_sys for t in toks):
                    if any(t in gsys or t in gemu for t in toks):
                        return True
                    # Reject PlayStation 1 match when system clearly says Nintendo/PSP/etc. (unless Flight Sim universal)
                    if g.profile_id != "flight-sim":
                        return False
        if norm_emu and "pcsx2" in norm_emu and "ps2" not in gsys and g.profile_id != "flight-sim":
            return False
        return True

    if lower_title or norm_title:
        for g in candidates:
            if not _matches_platform(g):
                continue
            for kw in g.keywords:
                if kw in lower_title or _norm_game_text(kw) in norm_title:
                    return g
        # Broad PS1 Densha de Go! title fallback when RetroArch runs an unrecognized filename
        if ("denshadego" in norm_title or "densha de go" in lower_title) and _matches_platform(
            GAME_CATALOG_MAP["ps1-ddg1"]
        ):
            if norm_sys and ("ps1" in norm_sys or "playstation" in norm_sys or "psx" in norm_sys):
                return GAME_CATALOG_MAP["ps1-ddg1"]
    return None


def resolve_profile(name: str) -> ControllerProfile:
    """Resolve a profile ID or short alias to a ControllerProfile."""
    key = name.strip().lower()
    canonical = PROFILE_ALIASES.get(key, key)
    if canonical not in PROFILE_MAP:
        valid = ", ".join(p.id for p in ALL_PROFILES)
        raise ValueError(f"Unknown profile {name!r}. Valid profiles: {valid}")
    return PROFILE_MAP[canonical]


def build_shinkansen_snapshot(
    state: ShinkansenState,
    profile: ControllerProfile,
    *,
    stepper: NotchStepper | None = None,
    axis_mode_override: str | None = None,
    pedal_as_c: bool = True,
    now: float | None = None,
) -> GamepadSnapshot:
    """Convert a ShinkansenState into a GamepadSnapshot according to the selected profile."""
    if profile.mode in ("native_analog", "dual_stick"):
        return state.to_gamepad_snapshot(
            axis_mode=axis_mode_override or profile.axis_mode,
            pedal_as_c=pedal_as_c,
            type2_rescale=profile.type2_rescale,
        )

    if profile.mode == "step_pulser":
        buttons = {BUTTON_TO_OJD[b] for b in state.buttons}
        if pedal_as_c and state.pedal_pressed:
            buttons.add("East")
        dpad = set(state.dpad)
        if stepper is not None:
            step_btns, step_dpad = stepper.advance(now)
            buttons.update(step_btns)
            dpad.update(step_dpad)
        axes: dict[str, float] = {}
        for trig in ("LeftTrigger", "RightTrigger"):
            if trig in buttons:
                buttons.discard(trig)
                axes[trig] = 1.0
        return GamepadSnapshot(axes=axes, buttons=frozenset(buttons), dpad=tuple(sorted(dpad)))

    raise ValueError(f"Profile {profile.id!r} is not a Shinkansen train profile.")


def build_jet_snapshot(
    state: JetControllerState,
    profile: ControllerProfile,
    *,
    throttle_stepper: ThrottleStepper | None = None,
    throttle_mode: str = "auto",
    now: float | None = None,
) -> GamepadSnapshot:
    """Convert a JetControllerState into a GamepadSnapshot according to the selected flight profile."""
    effective_mode = throttle_mode
    if effective_mode == "auto":
        effective_mode = "step" if profile.mode == "flight_step" else "axis"

    axes: dict[str, float] = {
        "LeftStickX": state.roll,
        "LeftStickY": state.pitch,
    }
    buttons = set(state.buttons)
    dpad = set(state.dpad)

    if effective_mode == "step" and throttle_stepper is not None:
        step_btns, step_dpad = throttle_stepper.advance(now)
        buttons.update(step_btns)
        dpad.update(step_dpad)
    else:
        axes["RightTrigger"] = state.throttle
        axes["RightStickY"] = round(1.0 - (state.throttle * 2.0), 6)

    return GamepadSnapshot(axes=axes, buttons=frozenset(buttons), dpad=tuple(sorted(dpad)))


# ---------------------------------------------------------------------------
# Per-Route Train & Cabin Passenger Occupancy Metadata
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RoutePassengerProfile:
    """Typical capacity and passenger load metadata for a specific game route."""

    id: str
    game_id: str
    route_name: str
    corridor: str
    cars: int
    seated_capacity: int
    max_capacity: int
    default_passengers: int


ROUTE_CATALOG: tuple[RoutePassengerProfile, ...] = (
    # PS2 San'you Shinkansen (SLPM-65039)
    RoutePassengerProfile("sanyou-nozomi-500", "ps2-shinkansen", "Nozomi (500 Series)", "Shin-Osaka ↔ Hakata", 16, 1323, 1650, 1060),
    RoutePassengerProfile("sanyou-hikari-railstar", "ps2-shinkansen", "Hikari Rail Star (700-7000)", "Shin-Osaka ↔ Hakata", 8, 571, 720, 445),
    RoutePassengerProfile("sanyou-kodama-0", "ps2-shinkansen", "Kodama (0 / 100 Series)", "Shin-Osaka ↔ Hakata", 12, 985, 1240, 560),
    # PS2 Densha de Go! Final (SLPM-65590)
    RoutePassengerProfile("final-yamanote", "ps2-final", "Yamanote Line (205 Series)", "Tokyo Inner / Outer Loop", 11, 594, 1620, 1280),
    RoutePassengerProfile("final-chuo-rapid", "ps2-final", "Chuo Line Rapid (201 Series)", "Tokyo ↔ Takao", 10, 540, 1480, 1190),
    RoutePassengerProfile("final-osaka-loop", "ps2-final", "Osaka Loop Line (103 Series)", "Osaka Loop", 8, 416, 1140, 880),
    RoutePassengerProfile("final-tokaido", "ps2-final", "Tokaido Main Line (223 Series)", "Kyoto ↔ Kobe", 8, 512, 1280, 810),
    # PS2 Densha de Go! Professional 2 (SLPM-65243)
    RoutePassengerProfile("pro2-seto-ohashi", "ps2-pro2", "Seto-Ohashi Marine Liner", "Okayama ↔ Takamatsu", 5, 308, 560, 355),
    RoutePassengerProfile("pro2-komachi", "ps2-pro2", "Akita Shinkansen Komachi (E3)", "Morioka ↔ Akita", 6, 338, 440, 270),
    RoutePassengerProfile("pro2-kagoshima", "ps2-pro2", "Kagoshima Main Line (813)", "Mojiko ↔ Hakata", 6, 336, 780, 540),
    RoutePassengerProfile("pro2-konan", "ps2-pro2", "Konan Railway (7000 Series)", "Hirosaki ↔ Kuroishi", 2, 92, 220, 112),
    # PS2 Densha de Go! Ryojou-hen (SLPM-65148)
    RoutePassengerProfile("ryojou-enoden", "ps2-ryojou", "Enoshima Electric (Enoden)", "Kamakura ↔ Fujisawa", 2, 84, 210, 172),
    RoutePassengerProfile("ryojou-randen", "ps2-ryojou", "Keifuku Randen Tramway", "Shijo-Omiya ↔ Arashiyama", 1, 42, 105, 86),
    RoutePassengerProfile("ryojou-iyo", "ps2-ryojou", "Iyo Railway Matsuyama City", "Matsuyama Castle Loop", 1, 38, 95, 64),
    RoutePassengerProfile("ryojou-hakodate", "ps2-ryojou", "Hakodate City Tram", "Hakodate Dock ↔ Yunokawa", 1, 36, 90, 52),
    # PS2 Train Simulator: Kyushu Shinkansen (SLPM-67006)
    RoutePassengerProfile("kyushu-tsubame-800", "ps2-kyushu", "Tsubame (800 Series)", "Shin-Yatsushiro ↔ Kagoshima-Chuo", 6, 392, 500, 315),
    # PS2 Densha de Go! 3: Tsuukin-hen
    RoutePassengerProfile("ddg3-chuo-sobu", "ps2-ddg3", "Chuo-Sobu Local (209-500)", "Chiba ↔ Mitaka", 10, 540, 1520, 1320),
    RoutePassengerProfile("ddg3-sanin", "ps2-ddg3", "San'in / Kyoto Line (221)", "Kyoto ↔ Sonobe", 6, 376, 820, 550),
    RoutePassengerProfile("ddg3-kintetsu", "ps2-ddg3", "Kintetsu Kyoto / Kashihara", "Kyoto ↔ Kashiharajingu", 4, 216, 540, 380),
    # PS2 Tokyo Kyukou
    RoutePassengerProfile("tokyu-toyoko", "ps2-tokyo-kyukou", "Tokyu Toyoko Line (9000)", "Shibuya ↔ Sakuragicho", 8, 432, 1160, 945),
    RoutePassengerProfile("tokyu-denentoshi", "ps2-tokyo-kyukou", "Tokyu Den-en-toshi (8500)", "Shibuya ↔ Chuo-Rinkan", 10, 540, 1480, 1265),
    RoutePassengerProfile("tokyu-oimachi", "ps2-tokyo-kyukou", "Tokyu Oimachi Line (8090)", "Oimachi ↔ Futako-Tamagawa", 5, 264, 710, 485),
    # PS2 Ongakukan Train Simulator
    RoutePassengerProfile("ts-yamanote", "ps2-train-sim", "Yamanote Line (E231-500)", "Tokyo Loop", 11, 594, 1620, 1290),
    RoutePassengerProfile("ts-midosuji", "ps2-train-sim", "Osaka Metro Midosuji (21)", "Esaka ↔ Nakamozu", 10, 496, 1420, 1185),
    # PS1 Titles
    RoutePassengerProfile("ps1-nagoya-main", "ps1-nagoya", "Meitetsu Nagoya Main Line", "Toyohashi ↔ Shin-Gifu", 6, 364, 720, 495),
    RoutePassengerProfile("ps1-nagoya-inuyama", "ps1-nagoya", "Meitetsu Inuyama Line (7000)", "Shin-Nagoya ↔ Shin-Unuma", 4, 248, 520, 345),
    RoutePassengerProfile("ps1-pro-tokaido", "ps1-pro", "Tokaido / San'in Pro Routes", "Kyoto ↔ Osaka / Yonago", 6, 340, 760, 510),
    RoutePassengerProfile("ps1-kisha-sl", "ps1-kisha", "SL Steam Excursion (D51)", "Kyoto ↔ Tokaido Heritage", 4, 320, 440, 365),
    RoutePassengerProfile("ps1-ddg2-komachi", "ps1-ddg2", "Akita Shinkansen / Tohoku", "Morioka ↔ Akita / Omiya", 6, 338, 620, 460),
    RoutePassengerProfile("ps1-ddg1-yamanote", "ps1-ddg1", "Yamanote / Keihin-Tohoku", "Tokyo Classic Loop", 10, 540, 1450, 1080),
    RoutePassengerProfile("sl1-oigawa-c11", "ps1-sl-ikoi", "Oigawa Railway (C11 227 SL)", "Kanaya ↔ Ieyama / Senzu", 4, 240, 320, 218),
    RoutePassengerProfile("sl1-yamaguchi-c57", "ps1-sl-ikoi", "JR Yamaguchi Line (C57 / D51)", "Shin-Yamaguchi ↔ Tsuwano", 5, 320, 400, 275),
    RoutePassengerProfile("sl2-banetsu-c57", "ps1-sl-ikoi2", "Banetsu West / SL Heritage (C57 / D51)", "Niitsu ↔ Aizu-Wakamatsu", 5, 310, 390, 268),
    RoutePassengerProfile("sl2-d51-mountain", "ps1-sl-ikoi2", "D51 Mountain Grade Consist", "Steep Alpine Pass", 4, 240, 310, 195),
    RoutePassengerProfile("gatan-keihin-103", "ps1-gatan-goton", "Keihin-Tohoku Line (103 Series N-Gauge)", "Omiya ↔ Yokohama Diorama", 6, 324, 720, 480),
    RoutePassengerProfile("gatan-tokaido-211", "ps1-gatan-goton", "Tokaido Main Line (211 Series N-Gauge)", "Tokyo ↔ Odawara Diorama", 6, 360, 680, 435),
    RoutePassengerProfile("gatan-nex-253", "ps1-gatan-goton", "Narita Express (253 Series N-Gauge)", "Shinjuku ↔ Narita Airport", 6, 312, 420, 295),
    RoutePassengerProfile("gatan-asama-489", "ps1-gatan-goton", "L-Tokkyu Asama (489 Series N-Gauge)", "Ueno ↔ Yokokawa", 6, 344, 460, 315),
    RoutePassengerProfile("gatan-hokutosei-ef81", "ps1-gatan-goton", "Sleeper Hokutosei (EF81 N-Gauge)", "JR East Omiya Layout", 6, 264, 340, 240),
    RoutePassengerProfile("plarail-chitose-muroran", "ps1-plarail", "Plarail Chitose / Muroran Line", "Shin-Sapporo ↔ Higashi-Muroran", 3, 132, 220, 148),
    RoutePassengerProfile("plarail-chuo-kofu", "ps1-plarail", "Plarail Chuo Main Line", "Mitaka ↔ Kofu", 3, 144, 240, 176),
    # Other Train Consoles / Arcade / PC
    RoutePassengerProfile("wii-sanyou-n700", "wii-shinkansen-ex", "San'you Shinkansen (N700)", "Shin-Osaka ↔ Hakata", 16, 1323, 1650, 1105),
    RoutePassengerProfile("n64-shinkansen-tokaido", "n64-ddg64", "Yamanote / Akita / San'in 64", "JR East Multi-Route", 6, 340, 780, 560),
    RoutePassengerProfile("dc-kousoku-3000", "dc-ddg2", "Hokuetsu / Keihin-Tohoku", "Muikamachi ↔ Naoetsu", 6, 348, 760, 515),
    RoutePassengerProfile("saturn-ex-yamanote", "saturn-ex", "Yamanote / Tokaido EX", "Shinagawa ↔ Ueno", 10, 540, 1440, 1020),
    RoutePassengerProfile("psp-pocket-yamanote", "psp-pocket", "Pocket Yamanote / Chuo", "Tokyo Commuter Corridors", 11, 594, 1620, 1210),
    RoutePassengerProfile("ds-shouwa-yamanote", "ds-shouwa", "Shouwa Yamanote (103 Series)", "Classic Tokyo Loop", 10, 520, 1400, 990),
    RoutePassengerProfile("arcade-taito-jc", "mame-arcade", "Taito JC Yamanote / San'in", "Classic Arcade Line", 6, 336, 780, 540),
    RoutePassengerProfile("ps3-railfan-chuo", "ps3-railfan", "Chuo / Keihan / Taiwan HSR", "Tokyo / Kyoto / Taipei", 12, 989, 1320, 880),
    RoutePassengerProfile("switch-yamanote-e235", "switch-yamanote", "Yamanote Line (E235-0)", "Tokyo Loop", 11, 558, 1628, 1310),
    RoutePassengerProfile("pc-bve-jr", "pc-trainsim", "JR East / OpenBVE / TSW", "Custom Route Consist", 10, 540, 1400, 890),
    # PS2 Additional Train Simulators
    RoutePassengerProfile("ps2-keikyu-kaitoku", "ps2-keikyu", "Keikyu Airport / Main Line (2100)", "Shinagawa ↔ Uraga / Haneda", 8, 420, 1080, 765),
    RoutePassengerProfile("ps2-keisei-skyliner", "ps2-keisei-asakusa", "Skyliner / Access Express (AE100)", "Ueno ↔ Narita ↔ Haneda", 8, 432, 920, 640),
    RoutePassengerProfile("ps2-simple2000-line", "ps2-simple2000-untenshi", "Commuter Local (Simple 2000)", "Suburban Loop", 6, 324, 880, 610),
    RoutePassengerProfile("ps2-a-ressha-custom", "ps2-a-ressha-trainkit", "A-Train 2001 Custom Consist", "Metropolitan Rail Network", 8, 440, 1120, 720),
    # PSP Mobile Train Simulator & Airport Hero
    RoutePassengerProfile("psp-mts-keisei", "psp-mobile-ts-keisei", "Keisei / Asakusa / Keikyu (3700)", "Narita ↔ Haneda", 8, 424, 1040, 750),
    RoutePassengerProfile("psp-mts-tokyu", "psp-mobile-ts-tokyu", "Tokyu Toyoko / Den-en-toshi", "Shibuya ↔ Yokohama / Chuo-Rinkan", 8, 432, 1160, 895),
    RoutePassengerProfile("jet-airport-hero-atc", "psp-airport-hero", "Airport Hero Terminal Sector", "HND / KIX / OKA / NRT Airspace", 1, 280, 350, 245),
    # Jet de Go! Flight Routes (Cabin Passengers)
    RoutePassengerProfile("jet-777-haneda", "jet-ps2-title", "JAL Boeing 777-200", "Haneda (HND) ↔ Itami (ITM)", 1, 375, 400, 328),
    RoutePassengerProfile("jet-737-domestic", "jet-psp-title", "Boeing 737 / MD-81 Pocket", "Regional Japan Hop", 1, 165, 180, 142),
    RoutePassengerProfile("jet-747-domestic", "jet-ps1-title", "Boeing 747-400D Airliner", "Haneda (HND) ↔ Chitose (CTS)", 1, 546, 568, 462),
    RoutePassengerProfile("jet-generic-liner", "flight-sim-title", "Commercial / General Aviation", "Custom Flight Leg", 1, 180, 210, 145),
)

ROUTE_CATALOG_MAP: dict[str, RoutePassengerProfile] = {r.id: r for r in ROUTE_CATALOG}


def routes_for_game(game_id: str | None = None, profile_id: str | None = None) -> list[RoutePassengerProfile]:
    """Return all RoutePassengerProfile entries matching game_id (or falling back to profile_id)."""
    gid = (game_id or "").strip().lower()
    if gid and gid in GAME_CATALOG_MAP:
        direct = [r for r in ROUTE_CATALOG if r.game_id == gid]
        if direct:
            return direct
    pid = (profile_id or "").strip().lower()
    if pid:
        matching_games = {g.id for g in GAME_CATALOG if g.profile_id == pid}
        by_profile = [r for r in ROUTE_CATALOG if r.game_id in matching_games]
        if by_profile:
            return by_profile
    return [ROUTE_CATALOG[0]]


def resolve_route_profile(route_id: str | None, *, game_id: str | None = None, profile_id: str | None = None) -> RoutePassengerProfile:
    """Resolve a RoutePassengerProfile by ID or fall back to the first route for the active game/profile."""
    key = (route_id or "").strip().lower()
    if key and key in ROUTE_CATALOG_MAP:
        return ROUTE_CATALOG_MAP[key]
    return routes_for_game(game_id=game_id, profile_id=profile_id)[0]


def passenger_occupancy_summary(route: RoutePassengerProfile, passengers: int | None = None) -> dict[str, object]:
    """Return serialized route & occupancy telemetry for the GUI."""
    count = route.default_passengers if passengers is None else max(0, min(route.max_capacity, int(passengers)))
    pct = round((count / max(1, route.seated_capacity)) * 100)
    fill_ratio = min(1.0, count / max(1, route.max_capacity))
    if pct >= 110:
        level, label = "crush", "Rush Hour Crowded"
    elif pct >= 85:
        level, label = "busy", "Standing Room"
    elif pct >= 55:
        level, label = "moderate", "Comfortable"
    else:
        level, label = "light", "Light Load"
    return {
        "route_id": route.id,
        "game_id": route.game_id,
        "route_name": route.route_name,
        "corridor": route.corridor,
        "cars": route.cars,
        "passengers": count,
        "seated_capacity": route.seated_capacity,
        "max_capacity": route.max_capacity,
        "occupancy_pct": pct,
        "fill_ratio": round(fill_ratio, 3),
        "level": level,
        "level_label": label,
    }
