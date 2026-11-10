"""Demo map geometry (sheet units: 5 units = 1 mm on paper, A4 portrait 1050x1485)."""

from models.maps import Control, Feature


def _f(symbol, pts, text=None):
    return Feature(symbol=symbol, points=pts, text=text).model_dump()


def sample_features() -> list[dict]:
    return [
        _f("open_land", [(90, 230), (420, 170), (540, 360), (330, 540), (110, 470)]),
        _f("rough_open", [(560, 1080), (760, 1040), (820, 1180), (620, 1220)]),
        _f("forest_slow", [(600, 640), (960, 600), (990, 980), (720, 1060), (560, 880)]),
        _f("forest_difficult", [(700, 720), (880, 700), (900, 880), (760, 920)]),
        _f("vegetation_impassable", [(760, 260), (920, 240), (940, 420), (790, 450)]),
        _f("lake", [(190, 900), (370, 850), (440, 970), (310, 1060), (170, 1010)]),
        _f("marsh", [(430, 1110), (580, 1140), (560, 1240), (400, 1220)]),
        _f("paved_area", [(820, 1260), (980, 1250), (990, 1340), (830, 1350)]),
        _f("building", [(860, 1150), (930, 1150), (930, 1210), (860, 1210)]),
        _f("contour", [(60, 640), (220, 590), (400, 615), (560, 550), (720, 575), (1000, 500)]),
        _f("index_contour", [(60, 720), (240, 670), (420, 700), (590, 630), (760, 660), (1000, 590)]),
        _f("contour", [(60, 800), (180, 760), (300, 790), (470, 760), (620, 720), (780, 760), (1000, 690)]),
        _f("form_line", [(520, 300), (600, 250), (700, 290), (680, 380), (580, 400), (520, 300)]),
        _f("contour", [(140, 140), (300, 110), (480, 120), (640, 90), (820, 120), (1000, 80)]),
        _f("stream", [(440, 970), (500, 1040), (560, 1100), (620, 1180)]),
        _f("road", [(0, 1380), (300, 1320), (700, 1340), (1050, 1270)]),
        _f("track", [(300, 1320), (330, 1150), (470, 880), (600, 640)]),
        _f("footpath", [(600, 640), (650, 470), (700, 300), (720, 120)]),
        _f("fence", [(820, 1260), (820, 1100), (1000, 1080)]),
        _f("cliff", [(250, 330), (300, 360), (350, 350)]),
        _f("knoll", [(260, 470)]),
        _f("knoll", [(640, 330)]),
        _f("boulder", [(880, 880)]),
        _f("boulder", [(470, 1000)]),
        _f("depression", [(150, 590)]),
        _f("water_hole", [(510, 1150)]),
        _f("label", [(230, 960)], "镜湖"),
        _f("label", [(110, 300)], "西草坪"),
    ]


def sample_controls() -> list[dict]:
    return [
        Control(kind="start", x=520, y=1300).model_dump(),
        Control(kind="control", x=260, y=470, code=31, c="", d="土丘", e="", f="", g="北侧").model_dump(),
        Control(kind="control", x=640, y=330, code=32, d="土丘", g="顶部").model_dump(),
        Control(kind="control", x=880, y=880, code=33, d="巨石", f="1.5m", g="东侧").model_dump(),
        Control(kind="control", x=470, y=1000, code=34, d="巨石", g="西侧").model_dump(),
        Control(kind="control", x=510, y=1150, code=35, d="水坑", e="", g="").model_dump(),
        Control(kind="finish", x=700, y=1300).model_dump(),
    ]
