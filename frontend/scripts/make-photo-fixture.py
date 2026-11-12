# Synthesizes the v1.7 acceptance photos with known EXIF GPS.
#
#   fixtures/field-photo-qe.jpg    GPS 49.2418, -123.1126 (Queen
#                                  Elizabeth Park, Vancouver — the
#                                  v1.6 generation centre), heading
#                                  135.5°, shot 2026-11-11 09:41:27.
#   fixtures/field-photo-nogps.jpg DateTime only, no GPS IFD (the
#                                  未定位 import path).
#
# The EXIF is built byte-by-byte (little-endian TIFF, APP1 splice
# after the JPEG SOI) so the fixture does not depend on any EXIF
# writer's quirks; the script then cross-checks its own work by
# reading the file back with Pillow's independent EXIF parser.
#
# Hand-computed expectations (the vitest proof asserts these):
#   lat rationals (49/1, 14/1, 3048/100)
#     = 49 + 14/60 + 30.48/3600 = 49.2418 exactly
#   lon rationals (123/1, 6/1, 4536/100), ref W
#     = -(123 + 6/60 + 45.36/3600) = -123.1126 exactly
#   heading rational 1355/10 = 135.5
#
# Run: python3 scripts/make-photo-fixture.py

import io
import struct
import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"


def _ascii(s: str) -> bytes:
    return s.encode("ascii") + b"\x00"


def build_exif() -> bytes:
    """TIFF payload (without the 'Exif\\0\\0' prefix)."""
    dt = _ascii("2026:11:11 09:41:27")          # 20 bytes
    dto = _ascii("2026:11:11 09:41:27")         # 20 bytes
    lat_rats = struct.pack("<6I", 49, 1, 14, 1, 3048, 100)   # 24 bytes
    lon_rats = struct.pack("<6I", 123, 1, 6, 1, 4536, 100)   # 24 bytes
    dir_rat = struct.pack("<2I", 1355, 10)                   # 8 bytes

    # Layout: TIFF header 8 | IFD0 (3 entries) | Exif IFD (1) |
    # GPS IFD (7) | data area. All offsets from TIFF start.
    ifd0_at = 8
    exif_at = ifd0_at + 2 + 3 * 12 + 4            # 50
    gps_at = exif_at + 2 + 1 * 12 + 4             # 68
    data_at = gps_at + 2 + 7 * 12 + 4             # 158
    dt_at = data_at                               # 158..178
    dto_at = dt_at + len(dt)                      # 178..198
    lat_at = dto_at + len(dto)                    # 198..222
    lon_at = lat_at + len(lat_rats)               # 222..246
    dir_at = lon_at + len(lon_rats)               # 246..254

    def entry(tag, typ, count, value4):
        return struct.pack("<HHI", tag, typ, count) + value4

    def inline_ascii2(s: str) -> bytes:
        return s.encode("ascii") + b"\x00" * (4 - len(s))

    out = io.BytesIO()
    out.write(b"II" + struct.pack("<HI", 42, ifd0_at))
    # IFD0: DateTime(0x0132), ExifPtr(0x8769), GPSPtr(0x8825)
    out.write(struct.pack("<H", 3))
    out.write(entry(0x0132, 2, len(dt), struct.pack("<I", dt_at)))
    out.write(entry(0x8769, 4, 1, struct.pack("<I", exif_at)))
    out.write(entry(0x8825, 4, 1, struct.pack("<I", gps_at)))
    out.write(struct.pack("<I", 0))
    # Exif IFD: DateTimeOriginal(0x9003)
    assert out.tell() == exif_at
    out.write(struct.pack("<H", 1))
    out.write(entry(0x9003, 2, len(dto), struct.pack("<I", dto_at)))
    out.write(struct.pack("<I", 0))
    # GPS IFD: VersionID(0), LatRef(1), Lat(2), LonRef(3), Lon(4),
    # DirRef(16), Dir(17)
    assert out.tell() == gps_at
    out.write(struct.pack("<H", 7))
    out.write(entry(0x0000, 1, 4, bytes([2, 3, 0, 0])))
    out.write(entry(0x0001, 2, 2, inline_ascii2("N")))
    out.write(entry(0x0002, 5, 3, struct.pack("<I", lat_at)))
    out.write(entry(0x0003, 2, 2, inline_ascii2("W")))
    out.write(entry(0x0004, 5, 3, struct.pack("<I", lon_at)))
    out.write(entry(0x0010, 2, 2, inline_ascii2("T")))
    out.write(entry(0x0011, 5, 1, struct.pack("<I", dir_at)))
    out.write(struct.pack("<I", 0))
    assert out.tell() == data_at
    out.write(dt)
    out.write(dto)
    out.write(lat_rats)
    out.write(lon_rats)
    out.write(dir_rat)
    return out.getvalue()


def build_exif_nogps() -> bytes:
    dt = _ascii("2026:11:11 10:02:03")
    ifd0_at = 8
    data_at = ifd0_at + 2 + 1 * 12 + 4
    out = io.BytesIO()
    out.write(b"II" + struct.pack("<HI", 42, ifd0_at))
    out.write(struct.pack("<H", 1))
    out.write(struct.pack("<HHI", 0x0132, 2, len(dt)) + struct.pack("<I", data_at))
    out.write(struct.pack("<I", 0))
    out.write(dt)
    return out.getvalue()


def make_photo(path: Path, exif_tiff: bytes | None, hue: tuple[int, int, int]) -> None:
    img = Image.new("RGB", (320, 240), hue)
    d = ImageDraw.Draw(img)
    # A path diagonal + tree blobs, so the "photo" reads as a photo.
    d.line([(0, 240), (130, 120), (320, 90)], fill=(150, 120, 80), width=16)
    for cx, cy, r in [(60, 50, 30), (260, 45, 38), (290, 170, 26), (40, 180, 22)]:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(34, 110, 44))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    raw = buf.getvalue()
    assert raw[:2] == b"\xff\xd8"
    if exif_tiff is not None:
        app1 = b"Exif\x00\x00" + exif_tiff
        segment = b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1
        raw = raw[:2] + segment + raw[2:]
    path.write_bytes(raw)


def main() -> int:
    FIXTURES.mkdir(exist_ok=True)
    qe = FIXTURES / "field-photo-qe.jpg"
    nogps = FIXTURES / "field-photo-nogps.jpg"
    make_photo(qe, build_exif(), (88, 140, 74))
    make_photo(nogps, build_exif_nogps(), (120, 130, 90))

    # Cross-check with Pillow's own EXIF reader (independent code).
    im = Image.open(qe)
    exif = im.getexif()
    gps = exif.get_ifd(0x8825)
    lat = gps[2][0] + gps[2][1] / 60 + gps[2][2] / 3600
    lon = -(gps[4][0] + gps[4][1] / 60 + gps[4][2] / 3600)
    print(f"Pillow readback: lat={lat:.7f} lon={lon:.7f} dir={gps[17]} dt={exif.get_ifd(0x8769).get(36867)}")
    assert abs(lat - 49.2418) < 1e-9, lat
    assert abs(lon - (-123.1126)) < 1e-9, lon
    assert float(gps[17]) == 135.5
    im2 = Image.open(nogps)
    assert not im2.getexif().get_ifd(0x8825), "nogps fixture must have no GPS IFD"
    print(f"nogps readback: datetime={im2.getexif().get(306)} gps=none OK")
    print(f"wrote {qe} ({qe.stat().st_size} B), {nogps} ({nogps.stat().st_size} B)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
