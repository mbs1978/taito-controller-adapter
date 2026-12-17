"""Japanese railway route diagrams with English station names and live distance interpolation."""

from __future__ import annotations

from dataclasses import dataclass
import math


@dataclass(frozen=True, slots=True)
class RouteStation:
    """Single station stop along a 1000x360 stylized route diagram."""

    name: str
    km: float
    x: float
    y: float
    major: bool = False
    note: str = ""


@dataclass(frozen=True, slots=True)
class RouteDiagram:
    """Stylized geographic route diagram for a train line corridor."""

    id: str
    line_name: str
    line_code: str
    color: str
    total_km: float
    is_loop: bool
    stations: tuple[RouteStation, ...]
    landmarks: tuple[tuple[float, float, str], ...] = ()

    def to_dict(self) -> dict[str, object]:
        terrain = _TERRAIN_BY_DIAGRAM.get(self.id, _TERRAIN_DEFAULT)
        return {
            "id": self.id,
            "line_name": self.line_name,
            "line_code": self.line_code,
            "color": self.color,
            "total_km": self.total_km,
            "is_loop": self.is_loop,
            "terrain": terrain,
            "landmarks": [{"x": lx, "y": ly, "label": lbl} for lx, ly, lbl in self.landmarks],
            "stations": [
                {
                    "index": idx,
                    "name": st.name,
                    "km": st.km,
                    "x": st.x,
                    "y": st.y,
                    "major": st.major,
                    "note": st.note,
                }
                for idx, st in enumerate(self.stations)
            ],
        }


def _linear_corridor(
    pts: tuple[tuple[str, float, float, float, bool, str], ...],
) -> tuple[RouteStation, ...]:
    return tuple(RouteStation(name=n, km=km, x=x, y=y, major=m, note=nt) for n, km, x, y, m, nt in pts)


def _loop_stations(
    names: tuple[tuple[str, bool], ...],
    *,
    total_km: float,
    cx: float = 500.0,
    cy: float = 182.0,
    rx: float = 340.0,
    ry: float = 122.0,
    start_deg: float = -75.0,
) -> tuple[RouteStation, ...]:
    """Arrange loop-line stations evenly clockwise around an oval loop and close back to index 0."""
    n = len(names)
    out: list[RouteStation] = []
    for i, (name, major) in enumerate(names):
        ang = math.radians(start_deg + (360.0 * i / n))
        x = round(cx + rx * math.cos(ang), 1)
        y = round(cy + ry * math.sin(ang), 1)
        km = round((total_km * i) / n, 1)
        out.append(RouteStation(name=name, km=km, x=x, y=y, major=major))
    return tuple(out)


_DIAGRAMS: dict[str, RouteDiagram] = {
    "sanyou_shinkansen": RouteDiagram(
        id="sanyou_shinkansen",
        line_name="San'you Shinkansen",
        line_code="JR West",
        color="#3b9ae1",
        total_km=553.7,
        is_loop=False,
        landmarks=((840, 225, "Osaka Bay"), (565, 232, "Seto Inland Sea"), (120, 240, "Kanmon Strait")),
        stations=_linear_corridor(
            (
                ("Shin-Osaka", 0.0, 915, 118, True, "Tokaido Junction"),
                ("Shin-Kobe", 32.5, 868, 128, True, "Rokko Tunnel"),
                ("Nishi-Akashi", 55.3, 825, 144, False, ""),
                ("Himeji", 84.5, 780, 148, True, "Himeji Castle"),
                ("Aioi", 104.7, 742, 152, False, ""),
                ("Okayama", 143.4, 692, 142, True, "Seto-Ohashi Hub"),
                ("Shin-Kurashiki", 168.6, 650, 150, False, ""),
                ("Fukuyama", 199.7, 604, 154, False, ""),
                ("Shin-Onomichi", 218.5, 565, 160, False, ""),
                ("Mihara", 229.0, 526, 164, False, ""),
                ("Higashi-Hiroshima", 258.5, 482, 158, False, ""),
                ("Hiroshima", 287.4, 434, 152, True, "Major Terminal"),
                ("Shin-Iwakuni", 328.9, 382, 168, False, ""),
                ("Tokuyama", 374.1, 326, 180, False, ""),
                ("Shin-Yamaguchi", 418.4, 272, 182, True, "Yamaguchi SL Hub"),
                ("Asa", 451.8, 228, 188, False, ""),
                ("Shin-Shimonoseki", 477.1, 186, 198, False, ""),
                ("Kokura", 495.9, 142, 214, True, "Kyushu Gateway"),
                ("Hakata", 553.7, 82, 240, True, "Fukuoka Terminus"),
            )
        ),
    ),
    "kyushu_shinkansen": RouteDiagram(
        id="kyushu_shinkansen",
        line_name="Kyushu Shinkansen (Tsubame 800)",
        line_code="JR Kyushu",
        color="#e35b52",
        total_km=126.8,
        is_loop=False,
        landmarks=((310, 260, "Yatsushiro Sea"), (705, 250, "Sakurajima Bay")),
        stations=_linear_corridor(
            (
                ("Shin-Yatsushiro", 0.0, 125, 110, True, "Northern Junction"),
                ("Shin-Minamata", 42.8, 290, 158, True, "Coastal Viaduct"),
                ("Izumi", 58.8, 430, 190, True, "Crane Plain"),
                ("Sendai", 91.5, 635, 220, True, "Sendai River"),
                ("Kagoshima-Chuo", 126.8, 865, 252, True, "Southern Terminus"),
            )
        ),
    ),
    "akita_komachi": RouteDiagram(
        id="akita_komachi",
        line_name="Akita Shinkansen Komachi",
        line_code="JR East",
        color="#ec5b8e",
        total_km=127.3,
        is_loop=False,
        landmarks=((470, 102, "Ou Mountains"), (150, 255, "Sea of Japan")),
        stations=_linear_corridor(
            (
                ("Morioka", 0.0, 870, 178, True, "Tohoku Split"),
                ("Shizukuishi", 16.0, 745, 154, False, ""),
                ("Tazawako", 40.1, 610, 146, True, "Mountain Pass"),
                ("Kakunodate", 58.8, 465, 176, True, "Samurai District"),
                ("Omagari", 75.6, 335, 206, True, "Switchback Station"),
                ("Akita", 127.3, 125, 165, True, "Sea of Japan Port"),
            )
        ),
    ),
    "yamanote_loop": RouteDiagram(
        id="yamanote_loop",
        line_name="JR Yamanote Line Loop",
        line_code="JY",
        color="#80c342",
        total_km=34.5,
        is_loop=True,
        landmarks=((500, 182, "Imperial Palace"), (885, 260, "Tokyo Bay")),
        stations=_loop_stations(
            (
                ("Tokyo", True),
                ("Kanda", False),
                ("Akihabara", True),
                ("Okachimachi", False),
                ("Ueno", True),
                ("Uguisudani", False),
                ("Nippori", False),
                ("Nishi-Nippori", False),
                ("Tabata", True),
                ("Komagome", False),
                ("Sugamo", False),
                ("Otsuka", False),
                ("Ikebukuro", True),
                ("Mejiro", False),
                ("Takadanobaba", False),
                ("Shin-Okubo", False),
                ("Shinjuku", True),
                ("Yoyogi", False),
                ("Harajuku", False),
                ("Shibuya", True),
                ("Ebisu", False),
                ("Meguro", False),
                ("Gotanda", False),
                ("Osaki", True),
                ("Shinagawa", True),
                ("Tamachi", False),
                ("Hamamatsucho", False),
                ("Shimbashi", True),
                ("Yurakucho", False),
            ),
            total_km=34.5,
            start_deg=-15.0,
        ),
    ),
    "chuo_rapid": RouteDiagram(
        id="chuo_rapid",
        line_name="JR Chuo Line Rapid",
        line_code="JC",
        color="#eb5c01",
        total_km=53.1,
        is_loop=False,
        landmarks=((840, 238, "Tokyo Core"), (145, 118, "Mt. Takao")),
        stations=_linear_corridor(
            (
                ("Tokyo", 0.0, 910, 198, True, "Terminus"),
                ("Kanda", 1.3, 868, 178, False, ""),
                ("Ochanomizu", 2.6, 826, 166, True, "Sobu Split"),
                ("Yotsuya", 6.6, 782, 180, False, ""),
                ("Shinjuku", 10.3, 736, 184, True, "Major Hub"),
                ("Nakano", 14.7, 686, 170, True, "Tozai Merge"),
                ("Koenji", 16.1, 646, 170, False, ""),
                ("Asagaya", 17.3, 608, 170, False, ""),
                ("Ogikubo", 18.7, 570, 170, False, ""),
                ("Nishi-Ogikubo", 20.6, 532, 170, False, ""),
                ("Kichijoji", 22.5, 492, 170, True, ""),
                ("Mitaka", 24.1, 452, 170, True, "Depot Yard"),
                ("Musashi-Sakai", 25.7, 412, 174, False, ""),
                ("Musashi-Koganei", 29.1, 372, 176, False, ""),
                ("Kokubunji", 31.4, 334, 178, True, ""),
                ("Kunitachi", 34.5, 296, 180, False, ""),
                ("Tachikawa", 37.5, 256, 184, True, "Ome Split"),
                ("Hino", 40.8, 218, 194, False, ""),
                ("Toyoda", 43.1, 182, 198, False, ""),
                ("Hachioji", 47.4, 142, 198, True, "Yokohama Hub"),
                ("Nishi-Hachioji", 49.8, 108, 192, False, ""),
                ("Takao", 53.1, 74, 182, True, "Mountain Gate"),
            )
        ),
    ),
    "chuo_sobu": RouteDiagram(
        id="chuo_sobu",
        line_name="JR Chuo-Sobu Local",
        line_code="JB",
        color="#f5c700",
        total_km=56.8,
        is_loop=False,
        landmarks=((845, 260, "Chiba Coast"), (480, 118, "Sumida River")),
        stations=_linear_corridor(
            (
                ("Chiba", 0.0, 915, 224, True, "East Terminus"),
                ("Inage", 3.5, 868, 206, False, ""),
                ("Makuhari", 8.2, 820, 192, False, ""),
                ("Tsudanuma", 12.6, 772, 180, True, ""),
                ("Funabashi", 16.0, 724, 172, False, ""),
                ("Nishi-Funabashi", 18.6, 676, 172, True, "Musashino Hub"),
                ("Ichikawa", 23.8, 626, 166, False, ""),
                ("Koiwa", 26.4, 578, 162, False, ""),
                ("Shin-Koiwa", 29.2, 530, 162, False, ""),
                ("Kinshicho", 34.4, 482, 166, True, ""),
                ("Ryogoku", 35.9, 434, 170, False, ""),
                ("Akihabara", 37.8, 386, 168, True, "Yamanote Hub"),
                ("Ochanomizu", 38.7, 340, 170, False, ""),
                ("Iidabashi", 41.0, 294, 178, False, ""),
                ("Yotsuya", 43.3, 248, 186, False, ""),
                ("Shinjuku", 47.0, 198, 186, True, "Major Hub"),
                ("Nakano", 51.4, 140, 176, False, ""),
                ("Mitaka", 56.8, 82, 170, True, "West Terminus"),
            )
        ),
    ),
    "osaka_loop": RouteDiagram(
        id="osaka_loop",
        line_name="JR Osaka Loop Line",
        line_code="JR-O",
        color="#e63946",
        total_km=21.7,
        is_loop=True,
        landmarks=((495, 180, "Osaka Castle"), (105, 220, "Osaka Bay")),
        stations=_loop_stations(
            (
                ("Osaka", True),
                ("Temma", False),
                ("Sakuranomiya", False),
                ("Kyobashi", True),
                ("Osakajokoen", False),
                ("Morinomiya", False),
                ("Tamatsukuri", False),
                ("Tsuruhashi", True),
                ("Momodani", False),
                ("Teradacho", False),
                ("Tennoji", True),
                ("Shin-Imamiya", True),
                ("Imamiya", False),
                ("Ashiharabashi", False),
                ("Taisho", False),
                ("Bentencho", True),
                ("Nishikujo", True),
                ("Noda", False),
                ("Fukushima", False),
            ),
            total_km=21.7,
            start_deg=-90.0,
        ),
    ),
    "tokaido_kyoto_kobe": RouteDiagram(
        id="tokaido_kyoto_kobe",
        line_name="JR Kyoto & Kobe Line",
        line_code="JR-A",
        color="#2a86d4",
        total_km=75.9,
        is_loop=False,
        landmarks=((840, 108, "Kamo River"), (360, 260, "Osaka Bay")),
        stations=_linear_corridor(
            (
                ("Kyoto", 0.0, 910, 125, True, "Ancient Capital"),
                ("Nagaokakyo", 10.1, 825, 146, False, ""),
                ("Takatsuki", 21.6, 740, 160, True, ""),
                ("Ibaraki", 28.2, 660, 170, False, ""),
                ("Shin-Osaka", 39.0, 575, 182, True, "Shinkansen Hub"),
                ("Osaka", 42.8, 490, 192, True, "Umeda Core"),
                ("Amagasaki", 50.5, 405, 198, True, ""),
                ("Ashiya", 62.0, 315, 206, False, ""),
                ("Sannomiya", 73.4, 215, 214, True, "Kobe Center"),
                ("Motomachi", 74.2, 145, 222, False, ""),
                ("Kobe", 75.9, 82, 232, True, "Harbor Terminus"),
            )
        ),
    ),
    "seto_ohashi": RouteDiagram(
        id="seto_ohashi",
        line_name="Seto-Ohashi Marine Liner",
        line_code="JR-M",
        color="#26a6d1",
        total_km=71.8,
        is_loop=False,
        landmarks=((470, 235, "Seto Inland Sea"), (520, 122, "Great Seto Bridge")),
        stations=_linear_corridor(
            (
                ("Okayama", 0.0, 110, 108, True, "Honshu Terminal"),
                ("Chayamachi", 14.9, 250, 124, True, "Uno Split"),
                ("Kojima", 27.8, 390, 152, True, "Bridge Approach"),
                ("Sakaide", 46.5, 620, 222, True, "Shikoku Landing"),
                ("Kamogawa", 51.2, 715, 232, False, ""),
                ("Kinashi", 61.4, 805, 238, False, ""),
                ("Takamatsu", 71.8, 900, 244, True, "Shikoku Terminus"),
            )
        ),
    ),
    "kagoshima_main": RouteDiagram(
        id="kagoshima_main",
        line_name="JR Kagoshima Main Line",
        line_code="JA",
        color="#d94e4e",
        total_km=78.2,
        is_loop=False,
        landmarks=((845, 105, "Kanmon Strait"), (470, 110, "Genkai Sea")),
        stations=_linear_corridor(
            (
                ("Mojiko", 0.0, 905, 122, True, "Historic Port"),
                ("Moji", 5.5, 825, 134, False, ""),
                ("Kokura", 11.0, 745, 146, True, "Shinkansen Hub"),
                ("Kurosaki", 24.4, 650, 160, False, ""),
                ("Orio", 29.7, 575, 168, True, ""),
                ("Akama", 44.3, 475, 180, False, ""),
                ("Fukuma", 56.8, 385, 192, False, ""),
                ("Kashii", 69.9, 285, 206, True, ""),
                ("Hakozaki", 75.0, 195, 218, False, ""),
                ("Yoshizuka", 76.4, 138, 228, False, ""),
                ("Hakata", 78.2, 82, 240, True, "Fukuoka Terminus"),
            )
        ),
    ),
    "konan_line": RouteDiagram(
        id="konan_line",
        line_name="Konan Railway Konan Line",
        line_code="KK",
        color="#e68a2e",
        total_km=16.8,
        is_loop=False,
        landmarks=((310, 115, "Mt. Iwaki View"), (640, 260, "Tsugaru Apple Orchards")),
        stations=_linear_corridor(
            (
                ("Hirosaki", 0.0, 110, 220, True, "Castle City"),
                ("Hirosaki-Higashikoumae", 0.9, 215, 208, False, ""),
                ("Undoukouenmae", 2.1, 320, 194, False, ""),
                ("Nisato", 3.6, 425, 182, False, ""),
                ("Hiraka", 7.5, 515, 168, False, ""),
                ("Tsugaru-Onoe", 11.1, 610, 156, True, ""),
                ("Kuroishi", 16.8, 880, 132, True, "Mountain Terminus"),
            )
        ),
    ),
    "enoden": RouteDiagram(
        id="enoden",
        line_name="Enoshima Electric Railway",
        line_code="EN",
        color="#2d9d68",
        total_km=10.0,
        is_loop=False,
        landmarks=((480, 275, "Sagami Bay Coast"), (250, 105, "Enoshima Island")),
        stations=_linear_corridor(
            (
                ("Kamakura", 0.0, 910, 198, True, "Great Buddha Hub"),
                ("Wadazuka", 0.8, 848, 212, False, ""),
                ("Yuigahama", 1.1, 790, 220, False, ""),
                ("Hase", 1.7, 730, 224, True, "Hasedera Temple"),
                ("Gokurakuji", 2.7, 668, 222, False, ""),
                ("Inamuragasaki", 3.5, 608, 230, False, "Ocean Curve"),
                ("Shichirigahama", 4.7, 545, 234, False, ""),
                ("Kamakurakokomae", 5.6, 480, 230, True, "Famous Crossing"),
                ("Koshigoe", 6.3, 415, 214, False, "Street Track"),
                ("Enoshima", 6.7, 355, 196, True, "Beach Hub"),
                ("Kugenuma", 8.1, 230, 164, False, ""),
                ("Yanagikoji", 8.8, 165, 146, False, ""),
                ("Fujisawa", 10.0, 88, 125, True, "JR / Odakyu Hub"),
            )
        ),
    ),
    "randen": RouteDiagram(
        id="randen",
        line_name="Keifuku Randen Arashiyama Line",
        line_code="A",
        color="#7e57c2",
        total_km=7.2,
        is_loop=False,
        landmarks=((150, 125, "Togetsukyo Bridge"), (760, 250, "Central Kyoto")),
        stations=_linear_corridor(
            (
                ("Shijo-Omiya", 0.0, 905, 210, True, "Kyoto Streetcar Hub"),
                ("Sai", 1.4, 800, 202, False, ""),
                ("Nishi-Oji-Sanjo", 2.2, 705, 192, False, ""),
                ("Yamanouchi", 3.0, 610, 184, False, ""),
                ("Randen-Tenjingawa", 3.7, 520, 178, True, "Subway Transfer"),
                ("Uzumasa-Koryuji", 4.4, 428, 174, False, ""),
                ("Katabiranotsuji", 5.2, 338, 168, True, "Kitano Junction"),
                ("Randen-Saga", 6.7, 210, 160, False, ""),
                ("Arashiyama", 7.2, 95, 152, True, "Bamboo Grove"),
            )
        ),
    ),
    "iyo_matsuyama": RouteDiagram(
        id="iyo_matsuyama",
        line_name="Iyo Railway Matsuyama City",
        line_code="IY",
        color="#ef6c00",
        total_km=7.4,
        is_loop=False,
        landmarks=((470, 120, "Matsuyama Castle"), (855, 240, "Hot Springs")),
        stations=_linear_corridor(
            (
                ("Matsuyama-Eki", 0.0, 100, 210, True, "JR Transfer"),
                ("Otemachi", 0.4, 215, 200, True, "Diamond Crossing"),
                ("Nishi-Horibata", 0.8, 330, 188, False, ""),
                ("Kenchomae", 1.6, 445, 178, False, ""),
                ("Okaido", 2.1, 560, 168, True, "Castle Arcade"),
                ("Katsuyamacho", 2.6, 675, 160, False, ""),
                ("Kami-Ichiman", 3.0, 775, 150, False, ""),
                ("Dogo-Onsen", 7.4, 895, 138, True, "Historic Onsen"),
            )
        ),
    ),
    "hakodate_tram": RouteDiagram(
        id="hakodate_tram",
        line_name="Hakodate City Tram",
        line_code="HD",
        color="#1e88e5",
        total_km=10.9,
        is_loop=False,
        landmarks=((170, 250, "Mt. Hakodate Bay"), (730, 118, "Goryokaku Fort")),
        stations=_linear_corridor(
            (
                ("Hakodate-Dock-mae", 0.0, 95, 198, True, "Bayfront Docks"),
                ("Suehirocho", 0.8, 195, 214, False, ""),
                ("Jujigai", 1.5, 295, 224, True, "Yachihead Split"),
                ("Uoichibadori", 2.0, 395, 206, False, ""),
                ("Hakodate-Ekimae", 2.8, 495, 184, True, "JR Hub"),
                ("Matsukaze-cho", 3.3, 595, 174, False, ""),
                ("Goryokaku-Koen-mae", 6.4, 725, 154, True, "Star Fort"),
                ("Yunokawa-Onsen", 9.8, 830, 146, False, ""),
                ("Yunokawa", 10.9, 915, 140, True, "Hot Spring Terminus"),
            )
        ),
    ),
    "sanin_kyoto": RouteDiagram(
        id="sanin_kyoto",
        line_name="JR San'in / Sagano Line",
        line_code="JR-E",
        color="#7a51c7",
        total_km=34.2,
        is_loop=False,
        landmarks=((470, 240, "Hozu Gorge River")),
        stations=_linear_corridor(
            (
                ("Kyoto", 0.0, 905, 210, True, "Kyoto Terminal"),
                ("Tambaguchi", 2.5, 815, 196, False, ""),
                ("Nijo", 4.2, 725, 184, True, "Nijo Castle"),
                ("Emmachi", 5.8, 635, 174, False, ""),
                ("Hanazono", 6.9, 548, 166, False, ""),
                ("Saga-Arashiyama", 10.3, 455, 156, True, "Scenic Gorge"),
                ("Hozukyo", 14.3, 365, 150, False, "River Bridge"),
                ("Umahori", 18.1, 275, 144, False, ""),
                ("Kameoka", 20.2, 185, 138, True, ""),
                ("Sonobe", 34.2, 92, 128, True, "Rural Terminus"),
            )
        ),
    ),
    "kintetsu_kyoto": RouteDiagram(
        id="kintetsu_kyoto",
        line_name="Kintetsu Kyoto & Kashihara Line",
        line_code="B",
        color="#c62828",
        total_km=58.4,
        is_loop=False,
        landmarks=((535, 125, "Uji River"), (340, 245, "Nara Park")),
        stations=_linear_corridor(
            (
                ("Kyoto", 0.0, 110, 110, True, "North Terminal"),
                ("Toji", 0.9, 215, 122, False, ""),
                ("Takeda", 3.6, 320, 136, True, "Subway Through"),
                ("Tambabashi", 6.0, 425, 150, True, "Keihan Hub"),
                ("Okubo", 13.6, 535, 166, False, ""),
                ("Shin-Tanabe", 19.6, 635, 182, False, ""),
                ("Yamato-Saidaiji", 34.6, 740, 200, True, "Flat Junction"),
                ("Yamato-Yagi", 55.1, 830, 224, False, ""),
                ("Kashiharajingu-mae", 58.4, 905, 242, True, "South Terminus"),
            )
        ),
    ),
    "tokyu_toyoko": RouteDiagram(
        id="tokyu_toyoko",
        line_name="Tokyu Toyoko Line",
        line_code="TY",
        color="#da0442",
        total_km=26.3,
        is_loop=False,
        landmarks=((470, 232, "Tama River"), (790, 252, "Yokohama Port")),
        stations=_linear_corridor(
            (
                ("Shibuya", 0.0, 100, 126, True, "Tokyo Hub"),
                ("Daikan-yama", 1.5, 190, 138, False, ""),
                ("Naka-Meguro", 2.2, 275, 150, True, "Hibiya Transfer"),
                ("Gakugei-daigaku", 4.2, 360, 160, False, ""),
                ("Jiyugaoka", 7.0, 450, 172, True, "Oimachi Cross"),
                ("Den-en-chofu", 8.2, 535, 182, False, ""),
                ("Musashi-Kosugi", 10.8, 620, 194, True, "JR / Meguro Hub"),
                ("Hiyoshi", 13.6, 705, 204, True, ""),
                ("Kikuna", 18.8, 785, 216, False, ""),
                ("Yokohama", 24.2, 855, 228, True, "Port Hub"),
                ("Sakuragicho", 26.3, 915, 240, True, "Minatomirai"),
            )
        ),
    ),
    "tokyu_denentoshi": RouteDiagram(
        id="tokyu_denentoshi",
        line_name="Tokyu Den-en-toshi Line",
        line_code="DT",
        color="#20a288",
        total_km=31.5,
        is_loop=False,
        landmarks=((485, 236, "Tama Hills")),
        stations=_linear_corridor(
            (
                ("Shibuya", 0.0, 905, 146, True, "Subway Through"),
                ("Ikejiri-ohashi", 1.9, 815, 156, False, ""),
                ("Sangen-jaya", 3.3, 725, 166, True, ""),
                ("Futako-tamagawa", 9.4, 620, 178, True, "Oimachi Merge"),
                ("Mizonokuchi", 11.4, 520, 188, True, "Nambu Hub"),
                ("Saginuma", 15.7, 420, 198, True, "Depot Yard"),
                ("Tama-Plaza", 17.1, 330, 206, False, ""),
                ("Azamino", 18.2, 245, 214, True, "Subway Hub"),
                ("Nagatsuta", 25.6, 160, 224, True, "Yokohama Hub"),
                ("Chuo-Rinkan", 31.5, 85, 236, True, "Odakyu Terminus"),
            )
        ),
    ),
    "tokyu_oimachi": RouteDiagram(
        id="tokyu_oimachi",
        line_name="Tokyu Oimachi Line",
        line_code="OM",
        color="#f18c43",
        total_km=10.4,
        is_loop=False,
        stations=_linear_corridor(
            (
                ("Oimachi", 0.0, 900, 198, True, "JR Keihin Hub"),
                ("Nakanobu", 2.1, 765, 188, False, ""),
                ("Hatanodai", 3.1, 635, 180, True, "Ikegami Cross"),
                ("Ookayama", 4.8, 505, 172, True, "Meguro Cross"),
                ("Jiyugaoka", 6.3, 375, 166, True, "Toyoko Cross"),
                ("Todoroki", 8.2, 240, 176, False, "Ravine Park"),
                ("Futako-tamagawa", 10.4, 100, 188, True, "Tama River"),
            )
        ),
    ),
    "osaka_midosuji": RouteDiagram(
        id="osaka_midosuji",
        line_name="Osaka Metro Midosuji Line",
        line_code="M",
        color="#e5171f",
        total_km=24.5,
        is_loop=False,
        landmarks=((760, 118, "Yodo River")),
        stations=_linear_corridor(
            (
                ("Esaka", 0.0, 100, 115, True, "Kita-Osaka Express"),
                ("Shin-Osaka", 2.9, 185, 128, True, "Shinkansen Hub"),
                ("Nakatsu", 5.4, 270, 140, False, ""),
                ("Umeda", 6.4, 355, 154, True, "Osaka North Hub"),
                ("Yodoyabashi", 7.7, 440, 166, False, ""),
                ("Honmachi", 8.6, 525, 178, True, "Chuo Cross"),
                ("Shinsaibashi", 9.6, 610, 190, False, ""),
                ("Namba", 10.5, 695, 204, True, "Kintetsu / Nankai"),
                ("Tennoji", 13.7, 795, 222, True, "JR Loop Hub"),
                ("Nakamozu", 24.5, 905, 246, True, "South Terminus"),
            )
        ),
    ),
    "meitetsu_nagoya": RouteDiagram(
        id="meitetsu_nagoya",
        line_name="Meitetsu Nagoya Main / Inuyama",
        line_code="NH",
        color="#d12026",
        total_km=99.8,
        is_loop=False,
        landmarks=((470, 112, "Nagoya Castle"), (180, 248, "Mikawa Bay")),
        stations=_linear_corridor(
            (
                ("Toyohashi", 0.0, 910, 232, True, "East Terminal"),
                ("Higashi-Okazaki", 29.8, 790, 206, True, ""),
                ("Shin-Anjo", 38.3, 690, 192, False, ""),
                ("Chiryu", 43.1, 600, 180, True, ""),
                ("Narumi", 55.1, 510, 170, False, ""),
                ("Kanayama", 64.4, 420, 160, True, "Airport Junction"),
                ("Meitetsu-Nagoya", 68.0, 325, 152, True, "Central Station"),
                ("Kokufu-nomiya", 82.0, 230, 140, False, ""),
                ("Ichinomiya", 86.4, 155, 132, True, ""),
                ("Meitetsu-Gifu", 99.8, 85, 120, True, "North Terminus"),
            )
        ),
    ),
    "oigawa_sl": RouteDiagram(
        id="oigawa_sl",
        line_name="Oigawa Railway SL Heritage",
        line_code="OIG",
        color="#c8903c",
        total_km=39.5,
        is_loop=False,
        landmarks=((560, 108, "Southern Alps"), (460, 248, "Oigawa Tea Hills")),
        stations=_linear_corridor(
            (
                ("Kanaya", 0.0, 100, 235, True, "Tokaido Hub"),
                ("Shin-Kanaya", 2.3, 210, 218, True, "SL Turntable"),
                ("Goka", 5.0, 315, 202, False, ""),
                ("Fukuyo", 9.8, 415, 184, False, ""),
                ("Ieyama", 17.1, 520, 166, True, "Sakura Tunnel"),
                ("Kawane-Onsen", 20.0, 625, 148, False, "River Bridge"),
                ("Shimoizumi", 27.4, 735, 134, False, ""),
                ("Suruga-Tokuyama", 34.1, 825, 122, False, ""),
                ("Senzu", 39.5, 910, 110, True, "Abt Line Terminal"),
            )
        ),
    ),
    "yamaguchi_sl": RouteDiagram(
        id="yamaguchi_sl",
        line_name="JR Yamaguchi Line (SL Yamaguchi)",
        line_code="YMG",
        color="#d49338",
        total_km=62.9,
        is_loop=False,
        landmarks=((480, 110, "Chomonkyo Gorge")),
        stations=_linear_corridor(
            (
                ("Shin-Yamaguchi", 0.0, 100, 238, True, "Shinkansen SL Start"),
                ("Yuda-Onsen", 10.3, 225, 214, False, ""),
                ("Yamaguchi", 12.7, 345, 198, True, ""),
                ("Miyano", 17.9, 455, 184, False, ""),
                ("Shinome", 33.4, 570, 168, False, "Steep Grade"),
                ("Chomonkyo", 37.9, 685, 152, True, "Gorge Valley"),
                ("Tokusa", 49.9, 800, 134, False, ""),
                ("Tsuwano", 62.9, 910, 116, True, "Little Kyoto SL End"),
            )
        ),
    ),
    "banetsu_sl": RouteDiagram(
        id="banetsu_sl",
        line_name="JR Banetsu West Line (SL Banetsu)",
        line_code="BNW",
        color="#c48a34",
        total_km=79.1,
        is_loop=False,
        landmarks=((490, 245, "Agano River Gorge")),
        stations=_linear_corridor(
            (
                ("Niitsu", 0.0, 95, 188, True, "Railway Town"),
                ("Gosen", 9.9, 200, 180, False, ""),
                ("Sakihana", 22.8, 305, 174, False, ""),
                ("Tsugawa", 37.1, 415, 164, True, "SL Water Stop"),
                ("Nozawa", 56.2, 540, 156, False, ""),
                ("Yamato", 62.9, 650, 148, False, ""),
                ("Kitakata", 72.1, 775, 140, True, ""),
                ("Aizu-Wakamatsu", 79.1, 905, 134, True, "Samurai Castle"),
            )
        ),
    ),
    "keihin_tokaido_nex": RouteDiagram(
        id="keihin_tokaido_nex",
        line_name="JR East Corridor (Keihin-Tohoku / Tokaido / N'EX)",
        line_code="JK/JT",
        color="#00b2e5",
        total_km=83.9,
        is_loop=False,
        landmarks=((620, 232, "Tokyo Bay")),
        stations=_linear_corridor(
            (
                ("Omiya", 0.0, 110, 110, True, "North Hub"),
                ("Ueno", 26.7, 255, 136, True, "North Terminal"),
                ("Tokyo", 30.3, 380, 154, True, "Central Hub"),
                ("Shinagawa", 37.1, 495, 174, True, "Shinkansen Split"),
                ("Kawasaki", 48.5, 600, 192, False, ""),
                ("Yokohama", 59.1, 710, 210, True, "Port City"),
                ("Ofuna", 76.8, 820, 228, True, "Shonan Split"),
                ("Odawara", 83.9, 915, 244, True, "Hakone Gate"),
            )
        ),
    ),
    "chitose_muroran": RouteDiagram(
        id="chitose_muroran",
        line_name="JR Hokkaido Chitose & Muroran",
        line_code="H",
        color="#4bb5ab",
        total_km=92.0,
        is_loop=False,
        landmarks=((610, 248, "Pacific Coast")),
        stations=_linear_corridor(
            (
                ("Shin-Sapporo", 0.0, 100, 118, True, "Sapporo East"),
                ("Eniwa", 22.0, 245, 146, False, ""),
                ("Chitose", 31.8, 375, 166, True, ""),
                ("Minami-Chitose", 34.8, 495, 180, True, "Airport Junction"),
                ("Tomakomai", 56.6, 650, 206, True, "Coastal Port"),
                ("Noboribetsu", 78.0, 790, 226, False, "Hot Springs"),
                ("Higashi-Muroran", 92.0, 910, 242, True, "Industrial Bay"),
            )
        ),
    ),
    "hokuetsu_line": RouteDiagram(
        id="hokuetsu_line",
        line_name="Hokuetsu Express Hokuhoku Line",
        line_code="HK",
        color="#dc2626",
        total_km=59.5,
        is_loop=False,
        landmarks=((490, 118, "Yakushitouge Tunnel 10.5km")),
        stations=_linear_corridor(
            (
                ("Muikamachi", 0.0, 905, 208, True, "Joetsu Split"),
                ("Uonuma-Kyuryo", 3.6, 790, 198, False, ""),
                ("Tokamachi", 15.9, 660, 182, True, "Iiyama Hub"),
                ("Matsudai", 29.2, 520, 168, False, ""),
                ("Hokuhoku-Oshima", 38.6, 405, 162, False, ""),
                ("Uragawara", 46.8, 295, 160, False, ""),
                ("Saigata", 54.0, 190, 162, False, ""),
                ("Naoetsu", 59.5, 95, 170, True, "Sea of Japan"),
            )
        ),
    ),
    "keikyu_main": RouteDiagram(
        id="keikyu_main",
        line_name="Keikyu Main & Airport Line",
        line_code="KK",
        color="#e61e43",
        total_km=55.5,
        is_loop=False,
        landmarks=((425, 112, "Haneda Airport"), (730, 245, "Tokyo Bay")),
        stations=_linear_corridor(
            (
                ("Shinagawa", 0.0, 100, 134, True, "Tokyo Gateway"),
                ("Keikyu-Kamata", 8.0, 250, 150, True, "Airport Branch"),
                ("Keikyu-Kawasaki", 11.8, 395, 166, True, ""),
                ("Yokohama", 22.2, 560, 188, True, "JR Hub"),
                ("Kamiooka", 30.8, 720, 212, False, ""),
                ("Kanazawa-Hakkei", 40.9, 825, 228, True, "Zushi Split"),
                ("Uraga", 55.5, 915, 244, True, "Miura Coast"),
            )
        ),
    ),
    "keisei_asakusa_keikyu": RouteDiagram(
        id="keisei_asakusa_keikyu",
        line_name="Keisei · Toei Asakusa · Keikyu Through Service",
        line_code="KS/A/KK",
        color="#0068b7",
        total_km=68.5,
        is_loop=False,
        landmarks=((260, 108, "Narita Airport"), (830, 232, "Haneda Airport")),
        stations=_linear_corridor(
            (
                ("Keisei-Ueno", 0.0, 100, 128, True, "Skyliner Start"),
                ("Nippori", 2.1, 210, 136, True, "Yamanote Transfer"),
                ("Aoto", 11.5, 330, 146, True, "Oshiage Merge"),
                ("Oshiage", 18.0, 445, 162, True, "Tokyo Skytree"),
                ("Asakusa", 21.0, 550, 176, True, "Kaminarimon Gate"),
                ("Nihombashi", 25.0, 650, 192, False, "Central Subway"),
                ("Shinagawa", 33.5, 760, 210, True, "Keikyu Link"),
                ("Haneda-Airport", 68.5, 905, 232, True, "Airport Terminal"),
            )
        ),
    ),
}

_ROUTE_TO_DIAGRAM: dict[str, str] = {
    "sanyou-nozomi-500": "sanyou_shinkansen",
    "sanyou-hikari-railstar": "sanyou_shinkansen",
    "sanyou-kodama-0": "sanyou_shinkansen",
    "wii-sanyou-n700": "sanyou_shinkansen",
    "kyushu-tsubame-800": "kyushu_shinkansen",
    "pro2-komachi": "akita_komachi",
    "ps1-ddg2-komachi": "akita_komachi",
    "final-yamanote": "yamanote_loop",
    "ts-yamanote": "yamanote_loop",
    "ps1-ddg1-yamanote": "yamanote_loop",
    "saturn-ex-yamanote": "yamanote_loop",
    "psp-pocket-yamanote": "yamanote_loop",
    "ds-shouwa-yamanote": "yamanote_loop",
    "arcade-taito-jc": "yamanote_loop",
    "switch-yamanote-e235": "yamanote_loop",
    "pc-bve-jr": "yamanote_loop",
    "n64-shinkansen-tokaido": "keihin_tokaido_nex",
    "final-chuo-rapid": "chuo_rapid",
    "ps3-railfan-chuo": "chuo_rapid",
    "plarail-chuo-kofu": "chuo_rapid",
    "ddg3-chuo-sobu": "chuo_sobu",
    "final-osaka-loop": "osaka_loop",
    "final-tokaido": "tokaido_kyoto_kobe",
    "ps1-pro-tokaido": "tokaido_kyoto_kobe",
    "ps1-kisha-sl": "tokaido_kyoto_kobe",
    "pro2-seto-ohashi": "seto_ohashi",
    "pro2-kagoshima": "kagoshima_main",
    "pro2-konan": "konan_line",
    "ryojou-enoden": "enoden",
    "ryojou-randen": "randen",
    "ryojou-iyo": "iyo_matsuyama",
    "ryojou-hakodate": "hakodate_tram",
    "ddg3-sanin": "sanin_kyoto",
    "ddg3-kintetsu": "kintetsu_kyoto",
    "tokyu-toyoko": "tokyu_toyoko",
    "psp-mts-tokyu": "tokyu_toyoko",
    "tokyu-denentoshi": "tokyu_denentoshi",
    "tokyu-oimachi": "tokyu_oimachi",
    "ts-midosuji": "osaka_midosuji",
    "ps1-nagoya-main": "meitetsu_nagoya",
    "ps1-nagoya-inuyama": "meitetsu_nagoya",
    "sl1-oigawa-c11": "oigawa_sl",
    "sl1-yamaguchi-c57": "yamaguchi_sl",
    "sl2-banetsu-c57": "banetsu_sl",
    "sl2-d51-mountain": "banetsu_sl",
    "gatan-keihin-103": "keihin_tokaido_nex",
    "gatan-tokaido-211": "keihin_tokaido_nex",
    "gatan-nex-253": "keihin_tokaido_nex",
    "gatan-asama-489": "keihin_tokaido_nex",
    "gatan-hokutosei-ef81": "keihin_tokaido_nex",
    "plarail-chitose-muroran": "chitose_muroran",
    "dc-kousoku-3000": "hokuetsu_line",
    "ps2-keikyu-kaitoku": "keikyu_main",
    "ps2-keisei-skyliner": "keisei_asakusa_keikyu",
    "psp-mts-keisei": "keisei_asakusa_keikyu",
    "ps2-simple2000-line": "yamanote_loop",
    "ps2-a-ressha-custom": "keihin_tokaido_nex",
}


def get_route_diagram(route_id: str) -> RouteDiagram | None:
    """Return the RouteDiagram for a given ROUTE_CATALOG ID, or None for non-train routes."""
    key = (route_id or "").strip().lower()
    if key.startswith("jet-"):
        return None
    diag_id = _ROUTE_TO_DIAGRAM.get(key)
    if diag_id and diag_id in _DIAGRAMS:
        return _DIAGRAMS[diag_id]
    # Fallback by partial route ID hint
    if "yamanote" in key:
        return _DIAGRAMS["yamanote_loop"]
    if "shinkansen" in key or "sanyou" in key:
        return _DIAGRAMS["sanyou_shinkansen"]
    return _DIAGRAMS["yamanote_loop"]


_TERRAIN_DEFAULT: dict[str, object] = {
    "sea": False,
    "land_polys": [
        "0,0 1000,0 1000,360 0,360",
    ],
    "ridge_polys": [
        "120,42 290,22 470,48 680,18 880,45 1000,0 0,0",
    ],
    "rivers": [
        "0,295 240,282 500,304 760,280 1000,296",
    ],
    "bridges": [],
}

_TERRAIN_KANTO_BAY: dict[str, object] = {
    "sea": True,
    "land_polys": [
        # Main Kanto / Tokyo mainland wrapping north, west, and south-west leaving Tokyo Bay open lower-right
        "0,0 1000,0 1000,158 935,172 868,186 802,216 742,248 665,274 585,305 510,335 460,360 0,360",
        # Boso Peninsula lower-right shoreline (Chiba side across Tokyo Bay)
        "920,360 955,278 1000,235 1000,360",
    ],
    "ridge_polys": [
        "0,0 210,0 175,92 105,148 0,185",
    ],
    "rivers": [
        "280,0 385,84 490,156 595,212 690,262",
        "0,265 220,256 410,278 585,305",
    ],
    "bridges": [],
}

_TERRAIN_KANSAI_BAY: dict[str, object] = {
    "sea": True,
    "land_polys": [
        # Honshu / Kyoto / Osaka / Kobe shoreline above Osaka Bay
        "0,0 1000,0 1000,360 410,360 365,302 285,268 185,256 90,260 0,272",
        # Awaji Island tip bottom-left
        "0,318 85,304 128,332 95,360 0,360",
    ],
    "ridge_polys": [
        "0,0 360,0 310,85 160,122 0,145",
        "780,0 1000,0 1000,98 840,78",
    ],
    "rivers": [
        "920,35 760,108 585,152 440,188 285,268",
    ],
    "bridges": [],
}

_TERRAIN_SANYOU: dict[str, object] = {
    "sea": True,
    "land_polys": [
        # Honshu mainland across northern & central corridor
        "0,0 1000,0 1000,192 925,204 835,198 765,186 680,178 595,192 505,186 420,188 330,206 235,212 155,220 95,210 0,200",
        # Kyushu island (lower-left behind Kanmon Strait)
        "0,224 148,218 182,248 165,360 0,360",
        # Shikoku island (lower-center/right across Seto Inland Sea)
        "445,360 475,272 565,248 690,242 795,264 825,315 805,360",
        # Awaji Island
        "848,225 892,208 905,252 868,268",
    ],
    "ridge_polys": [
        "180,0 820,0 785,68 615,82 425,65 230,90",
    ],
    "rivers": [],
    "bridges": [
        "142,214 186,198",
        "692,142 668,244",
    ],
}

_TERRAIN_SETO_OHASHI: dict[str, object] = {
    "sea": True,
    "land_polys": [
        # Honshu (Okayama -> Kojima) top shoreline
        "0,0 1000,0 1000,98 760,115 535,148 430,176 285,165 130,160 0,180",
        # Seto Inland Sea stepping-stone islands
        "445,188 492,180 505,204 456,210",
        "530,202 572,196 582,218 538,222",
        # Shikoku (Sakaide -> Takamatsu) bottom shoreline
        "460,360 515,245 615,212 750,218 935,232 1000,245 1000,360",
    ],
    "ridge_polys": [
        "0,0 420,0 375,55 150,72 0,88",
        "650,360 880,295 1000,310 1000,360",
    ],
    "rivers": [],
    "bridges": [
        "390,152 620,222",
    ],
}

_TERRAIN_ENODEN: dict[str, object] = {
    "sea": True,
    "land_polys": [
        # Shonan hillside / Kamakura mainland above Sagami Bay coast
        "0,0 1000,0 1000,212 910,228 790,246 635,250 485,245 360,224 215,196 0,165",
        # Enoshima Island offshore
        "315,288 375,280 398,308 355,326 308,308",
    ],
    "ridge_polys": [
        "460,0 1000,0 1000,105 840,122 650,86",
    ],
    "rivers": [
        "310,0 335,112 355,224",
    ],
    "bridges": [
        "355,224 352,286",
    ],
}

_TERRAIN_KYUSHU: dict[str, object] = {
    "sea": True,
    "land_polys": [
        # Kyushu mainland (east/center) with Yatsushiro Sea on west and Kagoshima Bay lower-right
        "105,0 1000,0 1000,360 765,360 755,285 705,242 645,270 665,360 220,360 250,245 190,185 110,152 65,85",
        # Amakusa islands off west coast
        "28,175 115,165 135,235 45,248",
    ],
    "ridge_polys": [
        "480,0 1000,0 1000,175 790,160 610,95",
    ],
    "rivers": [
        "680,145 540,192 430,228",
    ],
    "bridges": [],
}

_TERRAIN_HOKKAIDO_BAY: dict[str, object] = {
    "sea": True,
    "land_polys": [
        # Oshima peninsula + Hakodate tombolo
        "0,0 1000,0 1000,295 815,270 630,245 480,228 335,244 215,248 115,220 55,240 20,208 0,140",
        # Mt. Hakodate headland connected by narrow sandbar
        "45,260 130,248 150,308 82,326 35,296",
    ],
    "ridge_polys": [
        "650,0 1000,0 1000,108 770,88",
    ],
    "rivers": [],
    "bridges": [],
}

_TERRAIN_MOUNTAIN_COAST: dict[str, object] = {
    "sea": True,
    "land_polys": [
        # Sea of Japan along left/northwest coast, mountainous Honshu across interior
        "105,0 1000,0 1000,360 0,360 0,255 85,228 115,148 92,72",
    ],
    "ridge_polys": [
        "320,0 780,0 735,98 560,124 410,96 290,55",
        "440,360 560,262 720,275 840,360",
    ],
    "rivers": [
        "840,115 620,175 390,210 110,195",
    ],
    "bridges": [],
}

_TERRAIN_BY_DIAGRAM: dict[str, dict[str, object]] = {
    "sanyou_shinkansen": _TERRAIN_SANYOU,
    "kyushu_shinkansen": _TERRAIN_KYUSHU,
    "kagoshima_main": _TERRAIN_KYUSHU,
    "akita_komachi": _TERRAIN_MOUNTAIN_COAST,
    "hokuetsu_line": _TERRAIN_MOUNTAIN_COAST,
    "yamanote_loop": _TERRAIN_KANTO_BAY,
    "chuo_rapid": _TERRAIN_KANTO_BAY,
    "chuo_sobu": _TERRAIN_KANTO_BAY,
    "tokyu_toyoko": _TERRAIN_KANTO_BAY,
    "tokyu_denentoshi": _TERRAIN_KANTO_BAY,
    "tokyu_oimachi": _TERRAIN_KANTO_BAY,
    "keihin_tokaido_nex": _TERRAIN_KANTO_BAY,
    "keikyu_main": _TERRAIN_KANTO_BAY,
    "keisei_asakusa_keikyu": _TERRAIN_KANTO_BAY,
    "osaka_loop": _TERRAIN_KANSAI_BAY,
    "tokaido_kyoto_kobe": _TERRAIN_KANSAI_BAY,
    "osaka_midosuji": _TERRAIN_KANSAI_BAY,
    "seto_ohashi": _TERRAIN_SETO_OHASHI,
    "enoden": _TERRAIN_ENODEN,
    "hakodate_tram": _TERRAIN_HOKKAIDO_BAY,
    "chitose_muroran": _TERRAIN_HOKKAIDO_BAY,
}


_STATION_ELEVATIONS_M: dict[str, tuple[float, ...]] = {
    "sanyou_shinkansen": (6, 42, 18, 16, 22, 5, 14, 10, 28, 16, 215, 8, 52, 14, 38, 22, 19, 8, 6),
    "kyushu_shinkansen": (12, 18, 24, 16, 6),
    "akita_komachi": (126, 205, 260, 62, 28, 7),
    "yamanote_loop": (5, 7, 6, 8, 14, 19, 22, 25, 28, 26, 24, 23, 30, 32, 34, 36, 38, 36, 31, 18, 19, 24, 14, 10, 7, 5, 4, 4, 5),
    "chuo_rapid": (5, 7, 15, 28, 38, 41, 43, 45, 48, 52, 56, 62, 66, 72, 78, 82, 85, 96, 106, 115, 148, 188),
    "chuo_sobu": (12, 8, 6, 7, 5, 6, 8, 6, 5, 4, 6, 7, 15, 24, 30, 38, 42, 62),
    "osaka_loop": (4, 6, 8, 9, 12, 14, 16, 17, 15, 14, 13, 8, 6, 5, 4, 4, 3, 4, 4),
    "tokaido_kyoto_kobe": (45, 26, 18, 14, 6, 4, 5, 12, 9, 8, 7),
    "seto_ohashi": (5, 10, 20, 65, 24, 12, 4),
    "kagoshima_main": (6, 8, 12, 18, 22, 28, 18, 10, 6, 6, 6),
    "konan_line": (36, 42, 48, 54, 62, 70, 78),
    "enoden": (11, 10, 9, 12, 24, 16, 8, 10, 7, 6, 9, 12, 14),
    "randen": (36, 37, 38, 40, 42, 45, 47, 52, 55),
    "iyo_matsuyama": (22, 24, 28, 31, 34, 38, 42, 58),
    "hakodate_tram": (5, 8, 10, 6, 5, 7, 14, 18, 20),
    "sanin_kyoto": (45, 42, 40, 44, 48, 55, 76, 95, 105, 145),
    "kintetsu_kyoto": (45, 40, 32, 28, 35, 48, 72, 68, 74),
    "tokyu_toyoko": (18, 26, 16, 28, 36, 24, 12, 24, 18, 6, 4),
    "tokyu_denentoshi": (18, 32, 36, 18, 24, 56, 72, 64, 78, 86),
    "tokyu_oimachi": (8, 18, 24, 32, 36, 24, 18),
    "osaka_midosuji": (18, 7, 5, 4, 4, 5, 6, 6, 13, 24),
    "meitetsu_nagoya": (14, 24, 18, 15, 11, 8, 7, 10, 12, 18),
    "oigawa_sl": (68, 82, 95, 116, 142, 184, 224, 262, 300),
    "yamaguchi_sl": (18, 28, 36, 65, 235, 268, 315, 185),
    "banetsu_sl": (8, 18, 42, 74, 165, 188, 212, 220),
    "keihin_tokaido_nex": (16, 14, 5, 7, 6, 6, 18, 26),
    "chitose_muroran": (26, 24, 18, 16, 8, 24, 10),
    "hokuetsu_line": (175, 198, 145, 210, 135, 68, 22, 8),
    "keikyu_main": (7, 6, 5, 6, 12, 22, 8),
    "keisei_asakusa_keikyu": (14, 18, 6, 5, 5, 5, 7, 4),
}


def _compute_track_ahead(
    diagram: RouteDiagram,
    seg_points: list[RouteStation],
    seg_idx: int,
    t: float,
) -> dict[str, object]:
    """Compute grade (inclination/declination in permille) and curvature ahead of current position."""
    n = len(seg_points)
    if n < 2:
        return {
            "grade_permille": 0.0,
            "slope_kind": "level",
            "slope_label": "Level 0.0‰",
            "curve_dir": "straight",
            "curve_severity": "straight",
            "curve_radius_m": None,
            "curve_label": "Tangent Straight",
        }

    # Check grade on current segment (or blend into upcoming segment near end of segment)
    elevs = _STATION_ELEVATIONS_M.get(diagram.id)
    def _elev(idx: int) -> float:
        if not elevs:
            return 0.0
        base_n = len(diagram.stations)
        real_idx = idx % base_n
        return elevs[real_idx] if real_idx < len(elevs) else elevs[-1]

    look_idx = seg_idx if t < 0.7 or seg_idx + 1 >= n - 1 else seg_idx + 1
    a = seg_points[look_idx]
    b = seg_points[min(n - 1, look_idx + 1)]
    span_km = max(0.25, b.km - a.km)
    raw_grade = (_elev(look_idx + 1) - _elev(look_idx)) / span_km
    grade_pm = round(max(-35.0, min(35.0, raw_grade)), 1)
    if abs(grade_pm) < 1.0:
        grade_pm = 0.0
        slope_kind = "level"
        slope_label = "Level 0.0‰"
    elif grade_pm > 0:
        slope_kind = "uphill"
        slope_label = f"Incline +{grade_pm:.1f}‰"
    else:
        slope_kind = "downhill"
        slope_label = f"Decline {grade_pm:.1f}‰"

    # Compute ahead curvature from current segment tangent -> next segment tangent
    i0 = min(seg_idx, n - 2)
    if diagram.is_loop and i0 + 2 >= n:
        p0, p1, p2 = seg_points[i0], seg_points[i0 + 1], seg_points[1 if n > 1 else 0]
    else:
        i1 = min(i0 + 1, n - 2)
        p0, p1, p2 = seg_points[i0], seg_points[i0 + 1], seg_points[min(n - 1, i1 + 1)]

    dx1, dy1 = (p1.x - p0.x), (p1.y - p0.y)
    dx2, dy2 = (p2.x - p1.x), (p2.y - p1.y)
    len1 = math.hypot(dx1, dy1)
    len2 = math.hypot(dx2, dy2)
    if len1 < 1e-3 or len2 < 1e-3:
        angle = 0.0
    else:
        cross = dx1 * dy2 - dy1 * dx2
        dot = dx1 * dx2 + dy1 * dy2
        angle = math.atan2(cross, dot)

    abs_a = abs(angle)
    is_hsr = "shinkansen" in diagram.id
    if abs_a < 0.04:
        curve_dir = "straight"
        curve_sev = "straight"
        radius_m: int | None = None
        curve_label = "Straight Ahead"
    else:
        # SVG Y points down: negative cross turns Left relative to travel, positive cross turns Right.
        curve_dir = "left" if angle < 0 else "right"
        side_txt = "Left" if curve_dir == "left" else "Right"
        if abs_a >= 0.30:
            curve_sev = "sharp"
            radius_m = 1200 if is_hsr else 300
        elif abs_a >= 0.14:
            curve_sev = "moderate"
            radius_m = 1800 if is_hsr else 600
        else:
            curve_sev = "gentle"
            radius_m = 2500 if is_hsr else 1000
        curve_label = f"{side_txt} R{radius_m}m"

    return {
        "grade_permille": grade_pm,
        "slope_kind": slope_kind,
        "slope_label": slope_label,
        "curve_dir": curve_dir,
        "curve_severity": curve_sev,
        "curve_radius_m": radius_m,
        "curve_label": curve_label,
    }


def _compute_cab_ahead_status(
    diagram: RouteDiagram,
    track_ahead: dict[str, object],
    *,
    dist_next_km: float,
    seg_t: float,
    speed_kmh: int,
    atc_limit: int,
    limit_approach: int,
    door_lamp: bool,
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    """Compute constant station stop distance, approaching speed limit alert, and signal aspect."""
    stop_m = max(0, round(dist_next_km * 1000))
    if stop_m >= 1000:
        dist_label = f"{dist_next_km:.2f} km"
    else:
        dist_label = f"{stop_m} m"

    if stop_m <= 15 or (speed_kmh == 0 and not door_lamp and seg_t < 0.05):
        stop_zone = "stopped"
    elif stop_m <= 400:
        stop_zone = "stopping"
    elif stop_m <= 1200:
        stop_zone = "approach"
    else:
        stop_zone = "cruising"

    is_hsr = "shinkansen" in diagram.id
    curve_sev = str(track_ahead.get("curve_severity") or "straight")
    line_max = 270 if is_hsr else (105 if diagram.total_km >= 25.0 else 60)

    if curve_sev == "sharp":
        curve_limit = 170 if is_hsr else 45
    elif curve_sev == "moderate":
        curve_limit = 210 if is_hsr else 65
    elif stop_m <= 450:
        curve_limit = 70 if is_hsr else 45
    else:
        curve_limit = line_max

    effective_limit = atc_limit if atc_limit > 0 else curve_limit
    if atc_limit > 0 and (speed_kmh > effective_limit or limit_approach >= 10):
        alert_level = "overspeed"
        limit_label = f"OVERSPEED! LIMIT {effective_limit} km/h"
    elif (atc_limit > 0 and (limit_approach >= 5 or effective_limit < line_max)) or stop_m <= 800 or curve_sev in ("sharp", "moderate"):
        alert_level = "approach"
        limit_label = f"APPROACH LIMIT {effective_limit} km/h"
    else:
        alert_level = "normal"
        limit_label = f"MAX {effective_limit} km/h"

    speed_limit_ahead = {
        "limit_kmh": effective_limit,
        "alert_level": alert_level,
        "label": limit_label,
    }

    # Approaching signal aspect, name, status & distance to signal stand ahead
    if is_hsr:
        sig_kind = "atc"
        sig_name = "ATC Cab Signal"
        if seg_t < 0.08 or (speed_kmh == 0 and not door_lamp and seg_t < 0.2):
            sig_dist_m = max(35, round(150 * (1.0 - min(seg_t, 0.19) / 0.20)))
        elif stop_m <= 2100:
            sig_dist_m = (stop_m - 300) if stop_m > 300 else max(25, stop_m)
        else:
            rem = (stop_m - 300) % 1800
            sig_dist_m = rem if rem > 0 else 1800

        if not door_lamp and speed_kmh == 0 and atc_limit == 0:
            aspect, sig_status = "stop", "Stop (Red · ATC 0)"
        elif effective_limit >= 220:
            aspect, sig_status = "proceed", f"Proceed (Green) · ATC {effective_limit}"
        elif effective_limit >= 120:
            aspect, sig_status = "reduced", f"Reduced (Yellow/Green) · ATC {effective_limit}"
        elif effective_limit >= 45:
            aspect, sig_status = "caution", f"Caution (Yellow) · ATC {effective_limit}"
        else:
            aspect, sig_status = "restricted", f"Restricted (Amber) · ATC {effective_limit}"
    else:
        sig_kind = "color_light"
        if seg_t < 0.16 or (speed_kmh == 0 and not door_lamp):
            sig_name = "Departure Signal"
            sig_dist_m = max(15, round(85 * (1.0 - min(seg_t, 0.17) / 0.18)))
        elif stop_m <= 760:
            sig_name = "Home Signal"
            sig_dist_m = (stop_m - 160) if stop_m > 160 else max(15, stop_m)
        else:
            sig_name = "Block Signal"
            rem = (stop_m - 160) % 600
            sig_dist_m = rem if rem > 0 else 600

        if not door_lamp and speed_kmh == 0 and stop_m <= 30:
            aspect, sig_status = "stop", "Stop (Red) · Doors Open"
        elif (atc_limit > 0 and atc_limit <= 25) or stop_m <= 250:
            aspect, sig_status = "restricted", "Restricted (YY) · ≤25 km/h"
        elif (atc_limit > 0 and atc_limit <= 50) or stop_m <= 650:
            aspect, sig_status = "caution", "Caution (Yellow) · ≤45 km/h"
        elif (atc_limit > 0 and atc_limit <= 80) or curve_sev == "sharp":
            aspect, sig_status = "reduced", "Reduced (G+Y) · ≤75 km/h"
        else:
            aspect, sig_status = "proceed", "Proceed (Green) · Clear"

    sig_dist_m = max(0, int(sig_dist_m))
    sig_dist_label = f"{sig_dist_m / 1000.0:.2f} km" if sig_dist_m >= 1000 else f"{sig_dist_m} m"

    signal_ahead = {
        "kind": sig_kind,
        "name": sig_name,
        "aspect": aspect,
        "status": sig_status,
        "limit_kmh": effective_limit,
        "distance_m": sig_dist_m,
        "distance_label": sig_dist_label,
    }
    stop_point = {
        "distance_m": stop_m,
        "distance_label": dist_label,
        "zone": stop_zone,
    }
    return stop_point, speed_limit_ahead, signal_ahead


def summarize_map_progress(
    diagram: RouteDiagram,
    progress_km: float,
    *,
    speed_kmh: int = 0,
    atc_limit: int = 0,
    limit_approach: int = 0,
    door_lamp: bool = True,
) -> dict[str, object]:
    """Compute interpolated (x, y), stop point distance, limit alert, signal aspect & track ahead."""
    stations = diagram.stations
    total = max(0.1, diagram.total_km)
    if diagram.is_loop:
        km = progress_km % total
    else:
        km = max(0.0, min(total, progress_km))

    # Build segment list (closing loop back to stations[0] at total_km when is_loop=True)
    seg_points = list(stations)
    if diagram.is_loop and stations:
        first = stations[0]
        seg_points.append(RouteStation(first.name, total, first.x, first.y, first.major, first.note))

    cur_idx = 0
    next_idx = 0 if not seg_points else min(1, len(seg_points) - 1)
    seg_idx = 0
    seg_t = 0.0
    x = seg_points[0].x if seg_points else 500.0
    y = seg_points[0].y if seg_points else 180.0

    for i in range(len(seg_points) - 1):
        a = seg_points[i]
        b = seg_points[i + 1]
        if a.km <= km <= b.km + 1e-6 or i == len(seg_points) - 2:
            span = max(0.001, b.km - a.km)
            t = max(0.0, min(1.0, (km - a.km) / span))
            seg_idx = i
            seg_t = t
            x = round(a.x + (b.x - a.x) * t, 2)
            y = round(a.y + (b.y - a.y) * t, 2)
            cur_idx = i if t < 0.85 else (0 if (diagram.is_loop and i + 1 == len(seg_points) - 1) else i + 1)
            next_idx = 0 if (diagram.is_loop and i + 1 >= len(seg_points) - 1) else min(i + 1, len(stations) - 1)
            break

    cur_st = stations[cur_idx]
    next_st = stations[next_idx]
    if diagram.is_loop and next_idx == 0 and km > cur_st.km:
        dist_next = max(0.0, total - km)
    else:
        dist_next = max(0.0, next_st.km - km)

    ahead = _compute_track_ahead(diagram, seg_points, seg_idx, seg_t)
    stop_pt, spd_alert, sig_ahead = _compute_cab_ahead_status(
        diagram,
        ahead,
        dist_next_km=dist_next,
        seg_t=seg_t,
        speed_kmh=speed_kmh,
        atc_limit=atc_limit,
        limit_approach=limit_approach,
        door_lamp=door_lamp,
    )

    return {
        "diagram": diagram.to_dict(),
        "progress_km": round(km, 2),
        "progress_pct": round((km / total) * 100.0, 1),
        "x": x,
        "y": y,
        "current_station_index": cur_idx,
        "current_station": cur_st.name,
        "next_station": next_st.name,
        "distance_to_next_km": round(dist_next, 2),
        "track_ahead": ahead,
        "stop_point": stop_pt,
        "speed_limit_ahead": spd_alert,
        "signal_ahead": sig_ahead,
    }
