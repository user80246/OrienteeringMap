"""Loader and matplotlib renderer for the shared IOF control-description
symbol package (symbols.json in this directory).

Data derived from Purple Pen by Peter Golde, Copyright (c) 2006-2008
Peter Golde, BSD 3-Clause-style terms -- see README.md in this package.

Coordinates in symbols.json are the original Purple Pen box coordinates:
box 200 units high, centred on (0, 0), x to the right, **y UP**
(north = +y). Matplotlib's default axes orientation is also y-up, so the
geometry is used verbatim here -- no flipping. (The companion symbols.svg
is pre-flipped instead, because SVG is y-down.)

Typical use in the map generator::

    import iof_symbols
    fig, ax = plt.subplots()
    ax.set_xlim(...); ax.set_ylim(...)      # set limits first
    fig.canvas.draw()                        # settle transforms (for lw)
    iof_symbols.draw_symbol(ax, "11.1N", center=(x, y), size=cell_mm)

`size` is the symbol box height in *data* units; on a geographically
scaled axes, pass the ground size you want the description cell to be.
Stroke widths from the data (in symbol units) are converted to points
through the axes transform, so they scale with the symbol.
"""

import json
from pathlib import Path

from matplotlib.patches import Circle, PathPatch
from matplotlib.path import Path as MplPath

_DATA_FILE = Path(__file__).with_name("symbols.json")
_cache = None


def _load():
    global _cache
    if _cache is None:
        doc = json.loads(_DATA_FILE.read_text(encoding="utf-8"))
        _cache = {"meta": doc["meta"], "symbols": doc["symbols"]}
    return _cache


def meta():
    """Package metadata dict from symbols.json."""
    return _load()["meta"]


def list_symbols(kind=None):
    """All symbol records, in source order; optionally filter by kind.

    NOTE: two IOF ids occur twice in the source, as standard-version
    pairs -- "1.10" (Knoll: 2004 and 2018 variants) and "11.7" (Bend:
    column G in 2004, column F in 2018). They are distinct records here.
    """
    syms = list(_load()["symbols"])
    if kind is not None:
        syms = [s for s in syms if s["kind"] == kind]
    return syms


def get_symbols(symbol_id):
    """All records with this IOF id (usually one; see list_symbols note)."""
    return [s for s in _load()["symbols"] if s["id"] == symbol_id]


def get_symbol(symbol_id, standard=None):
    """Full record for one symbol id (names, texts, strokes, ...).

    If the id is one of the duplicated standard-version pairs, pass
    standard="2004" or "2018" to choose; without it a ValueError is
    raised rather than silently picking a variant.
    """
    matches = get_symbols(symbol_id)
    if not matches:
        raise KeyError(f"no symbol with id {symbol_id!r}")
    if standard is not None:
        sel = [s for s in matches
               if s.get("standard") and standard in s["standard"]]
        if len(sel) == 1:
            return sel[0]
        raise ValueError(
            f"symbol {symbol_id!r}: no unique variant for standard "
            f"{standard!r} ({len(matches)} records)")
    if len(matches) > 1:
        raise ValueError(
            f"symbol id {symbol_id!r} has {len(matches)} standard-version "
            "variants; pass standard='2004' or '2018'")
    return matches[0]


def name(symbol_id, lang="en", standard=None):
    """Display name of a symbol in a language ('zh-CN' gives the draft
    simplified-Chinese name). Falls back to English, then to the id."""
    sym = get_symbol(symbol_id, standard=standard)
    if lang == "zh-CN" and sym.get("name_zh_cn"):
        return sym["name_zh_cn"]
    names = sym.get("names", {})
    v = names.get(lang) or names.get("en")
    if isinstance(v, list):
        v = v[0]
    return v or symbol_id


def _bezier_path(points, close=False):
    verts = [tuple(p) for p in points]
    codes = [MplPath.MOVETO] + [MplPath.CURVE4] * (len(verts) - 1)
    if close:
        verts = verts + [verts[0]]
        codes = codes + [MplPath.CLOSEPOLY]
    return MplPath(verts, codes)


def _line_path(points, close=False):
    verts = [tuple(p) for p in points]
    codes = [MplPath.MOVETO] + [MplPath.LINETO] * (len(verts) - 1)
    if close:
        verts = verts + [verts[0]]
        codes = codes + [MplPath.CLOSEPOLY]
    return MplPath(verts, codes)


def stroke_path(stroke):
    """Convert one JSON stroke to a matplotlib Path (disc/circle excluded:
    those are patches, see draw_symbol). Coordinates are NOT transformed;
    they are in symbol units, y-up, centred on (0, 0)."""
    t = stroke["type"]
    pts = stroke["points"]
    if t == "polyline":
        return _line_path(pts)
    if t == "polygon":
        return _line_path(pts, close=True)
    if t == "filled-polygon":
        return _line_path(pts, close=True)
    if t == "polybezier":
        return _bezier_path(pts)
    if t == "filled-polybezier":
        return _bezier_path(pts, close=True)
    raise ValueError(f"stroke type {t!r} is a patch, not a path")


_CAP = {"round": "round", "flat": "butt"}
_JOIN = {"round": "round", "sharp": "miter"}


def _points_per_data_unit(ax):
    (x0, y0) = ax.transData.transform((0.0, 0.0))
    (x1, y1) = ax.transData.transform((1.0, 0.0))
    px_per_unit = abs(x1 - x0)
    return px_per_unit * 72.0 / ax.figure.dpi


def draw_symbol(ax, symbol_id, center=(0.0, 0.0), size=200.0, color="black",
                zorder=10, standard=None):
    """Draw one symbol into a matplotlib Axes. Returns the artists added.

    center -- (x, y) data coords of the symbol box centre.
    size   -- box height in data units (200 = native symbol units).
              Wide instructional symbols (box width 1600) scale by the
              same factor, so they come out 8x wider than high.
    standard -- "2004"/"2018", required only for the two duplicated ids
              ("1.10", "11.7").
    Set the axes limits and draw the canvas once before calling if you
    need exact stroke widths (they are derived from the axes transform).
    """
    sym = get_symbol(symbol_id, standard=standard)
    scale = size / 200.0
    cx, cy = center
    ppu = _points_per_data_unit(ax)
    artists = []
    for st in sym["strokes"]:
        t = st["type"]
        if t in ("disc", "circle"):
            (px, py) = st["points"][0]
            centre = (cx + px * scale, cy + py * scale)
            r = st["radius"] * scale
            if t == "disc":
                art = Circle(centre, r, facecolor=color, edgecolor="none",
                             zorder=zorder)
            else:
                art = Circle(centre, r, facecolor="none", edgecolor=color,
                             linewidth=st["thickness"] * scale * ppu,
                             zorder=zorder)
            ax.add_patch(art)
            artists.append(art)
            continue
        path = stroke_path(st)
        # scale + translate the path into place
        import matplotlib.transforms as mtr
        tr = (mtr.Affine2D().scale(scale).translate(cx, cy)
              + ax.transData)
        filled = t in ("filled-polygon", "filled-polybezier")
        if filled:
            # NOTE: Purple Pen fills with the alternate (even-odd) rule;
            # matplotlib PathPatch uses nonzero winding. The filled shapes
            # in this dataset are simple (non self-overlapping), so the
            # results agree in practice.
            art = PathPatch(path, transform=tr, facecolor=color,
                            edgecolor="none", zorder=zorder)
        else:
            art = PathPatch(
                path, transform=tr, facecolor="none", edgecolor=color,
                linewidth=st.get("thickness", 0) * scale * ppu,
                capstyle=_CAP.get(st.get("ends", "round"), "round"),
                joinstyle=_JOIN.get(st.get("corners", "round"), "round"),
                zorder=zorder)
        ax.add_patch(art)
        artists.append(art)
    return artists
