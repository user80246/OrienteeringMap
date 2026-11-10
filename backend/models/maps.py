import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Feature(BaseModel):
    """One ISOM map object: point (1 pt), line (>=2 pts), area (>=3 pts) or text label (1 pt)."""
    id: str = Field(default_factory=new_id)
    symbol: str = Field(min_length=1, max_length=40)
    points: list[tuple[float, float]]
    text: Optional[str] = None


class Control(BaseModel):
    """Course element. c..h are the IOF control description columns C–H
    (vocab text). c_sym..h_sym (Phase G) hold an explicit IOF pictorial
    symbol id per column, picked from the symbol palette; None means
    "derive from the vocab text" (the legacy behaviour), so old Mongo
    documents and old clients are unaffected. When set, the symbol id
    wins over the vocab mapping at render time. Column F is a free-text
    dimension and has no symbol field."""
    id: str = Field(default_factory=new_id)
    kind: Literal["start", "control", "finish"]
    x: float
    y: float
    code: Optional[int] = None
    c: str = ""
    d: str = ""
    e: str = ""
    f: str = ""
    g: str = ""
    h: str = ""
    c_sym: Optional[str] = None
    d_sym: Optional[str] = None
    e_sym: Optional[str] = None
    g_sym: Optional[str] = None
    h_sym: Optional[str] = None


class BaseTransform(BaseModel):
    """Base-map calibration (gap #2): placement of the underlay image.

    Sheet coordinate units. The image is first fitted to the full sheet
    exactly as before (SVG meet fit); the rendered placement is then
    T(dx, dy) ∘ S(scale about the sheet centre) applied to that fit.
    Identity {dx: 0, dy: 0, scale: 1} reproduces the legacy behaviour, so
    it is the default everywhere: old Mongo documents (which lack the
    field) load as identity, and old clients that never send it are
    unaffected.
    """
    dx: float = 0
    dy: float = 0
    scale: float = Field(default=1, gt=0, le=20)


class SponsorMark(BaseModel):
    """One sponsor entry on the finished sheet (Phase H, layout station).

    A sponsor may be a name only (rendered in the bottom credit row), a
    logo image (data URL) placed freely on the sheet, or both (logo with
    the name captioned under it). x/y are the mark's centre as fractions
    of the sheet width/height (0..1); scale multiplies the base logo
    height (5.5% of the sheet height). aspect is the logo's width/height
    ratio captured at upload time so the renderer can size the image box
    exactly. All fields defaulted: marks saved by older clients still
    validate."""
    id: str = Field(default_factory=new_id)
    name: str = Field(default="", max_length=80)
    logo: Optional[str] = Field(default=None, max_length=4_000_000)
    x: float = Field(default=0.5, ge=0, le=1)
    y: float = Field(default=0.93, ge=0, le=1)
    scale: float = Field(default=1, gt=0, le=10)
    aspect: float = Field(default=2, gt=0, le=20)


class EventInfo(BaseModel):
    """Optional event-day information block on the finished sheet."""
    show: bool = True
    meeting_point: str = Field(default="", max_length=120)
    start_interval: str = Field(default="", max_length=120)
    closing_time: str = Field(default="", max_length=120)
    safety: str = Field(default="", max_length=400)


class LayoutPos(BaseModel):
    """A freely placed layout block's anchor, as fractions of the
    sheet (Phase J drag-and-drop layout)."""

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


class MapLayout(BaseModel):
    """Finished-sheet layout (Phase H, station 4 版面设计).

    Every field is defaulted exactly like BaseTransform: old Mongo
    documents (which lack the field) load as the empty layout, and old
    clients that never send it are unaffected. An all-default layout
    means "not configured" — printing then follows the legacy behaviour
    (plain sheet + separate description page); once event_name /
    organizer / sponsors / event_info carry content, the print sheet is
    composed with the layout (event name on top, description table in
    the right column when show_desc, credit row along the bottom)."""
    event_name: str = Field(default="", max_length=80)
    organizer: str = Field(default="", max_length=120)
    sponsors: list[SponsorMark] = Field(default_factory=list)
    show_desc: bool = True
    event_info: EventInfo = Field(default_factory=EventInfo)
    # Drag-and-drop layout (Phase J): anchors as sheet fractions —
    # title_pos is the title block's centre anchor, desc_pos the
    # description table's top-left corner, org_pos the organizer
    # block's centre anchor. None = the approved default composition
    # (organizer in the bottom credit row), so old documents render
    # as in Phase H.
    title_pos: Optional[LayoutPos] = None
    desc_pos: Optional[LayoutPos] = None
    org_pos: Optional[LayoutPos] = None



class WhiteoutStroke(BaseModel):
    """One whiteout brush stroke (Phase I, layout station 版面设计):
    a polyline in sheet coordinates plus the brush radius (sheet
    units). Rendered — after all map content, before the layout
    furniture — as a white, round-capped/joined smooth path, so the
    mapper can brush the map edges white by hand (the whitened border
    of finished maps, e.g. GVOC Mount Seymour) and park sponsor logos
    on the cleared area. Non-destructive: the strokes only paint over;
    undo/clear restores the content underneath."""

    points: list[tuple[float, float]]
    radius: float = Field(default=26, gt=0, le=200)


class MapCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    scale: int = Field(default=10000, ge=500, le=50000)
    width: float = Field(default=1050, gt=0, le=5000)
    height: float = Field(default=1485, gt=0, le=5000)
    contour_interval: float = Field(default=5, gt=0, le=50)
    base_transform: BaseTransform = Field(default_factory=BaseTransform)
    layout: MapLayout = Field(default_factory=MapLayout)
    whiteout_strokes: list[WhiteoutStroke] = Field(default_factory=list)


class MapUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    scale: int = Field(ge=500, le=50000)
    contour_interval: float = Field(gt=0, le=50)
    base_opacity: float = Field(ge=0, le=1)
    base_visible: bool
    base_transform: BaseTransform = Field(default_factory=BaseTransform)
    layout: MapLayout = Field(default_factory=MapLayout)
    whiteout_strokes: list[WhiteoutStroke] = Field(default_factory=list)
    features: list[Feature]
    controls: list[Control]


class BaseImageIn(BaseModel):
    base_image: Optional[str] = Field(default=None, max_length=12_000_000)


class MapOut(BaseModel):
    id: str
    name: str
    description: str
    scale: int
    width: float
    height: float
    contour_interval: float
    base_image: Optional[str] = None
    base_opacity: float
    base_visible: bool
    base_transform: BaseTransform = Field(default_factory=BaseTransform)
    layout: MapLayout = Field(default_factory=MapLayout)
    whiteout_strokes: list[WhiteoutStroke] = Field(default_factory=list)
    features: list[Feature]
    controls: list[Control]
    created_at: datetime
    updated_at: datetime


class MapSummary(BaseModel):
    id: str
    name: str
    description: str
    scale: int
    width: float
    height: float
    has_base_image: bool
    features: list[Feature]
    controls: list[Control]
    created_at: datetime
    updated_at: datetime
