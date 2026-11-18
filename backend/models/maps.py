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
    # Field-check status (Phase K1): True once the surveyor has
    # verified this object on the ground （已核勘）. Default False =
    # "drawn but not yet checked"; old documents and old clients
    # simply lack the field and load as unchecked.
    surveyed: bool = False
    # Provenance (local v1.7): the id of the field photo whose
    # interpretation created this feature （现场照片判读）, else None.
    # The photo record carries the reverse link (verdict.
    # applied_feature_id). Defaulted like `surveyed`.
    photo_id: Optional[str] = None
    # Provenance (local v1.20): the id of the entry in an imported
    # survey-result package （判读包， kind "orimap-survey-result")
    # that created this feature, else None. The importer skips
    # entries whose id is already present, so re-importing the same
    # package never duplicates a feature. Defaulted like `photo_id`.
    survey_id: Optional[str] = None


class SurveyItem(BaseModel):
    """One generator survey-checklist item (local v1.16).

    Persisted on the map document at generation time (lib/genjobs.py
    reads the engine's ``-survey.json``) so the station-2
    「发送实勘文件」 flow can assemble the field-survey package the
    phone app imports. The shape is the package item format exactly.
    """

    id: str
    type: str = ""
    lat: float
    lon: float
    grade: str = ""
    priority: str = "普通"
    reason: str = ""
    # Field verdict (local v1.20): written when a survey-result
    # package （判读包） for this map is imported at station 2 — the
    # return leg of the survey loop. `verdict` is the survey app's
    # verdict string verbatim （与图一致 / 应为 405 / 与图不符 /
    # 不存在 / 位置有偏 …); the rest are its note, the shrub height
    # class (vegetation items) and the judging time (ISO). All
    # defaulted: items never judged simply lack a verdict.
    verdict: Optional[str] = None
    verdict_note: str = ""
    height_class: Optional[str] = None
    judged_at: Optional[str] = None


class GeoAnchor(BaseModel):
    """Geographic anchor of a generated base map (local v1.7).

    Written by the generation-job registration (lib/genjobs.py) from
    the job's own parameters: the frame centre, the ground extent in
    metres and the map scale, plus the declination the engine actually
    used (its sheet is rotated so magnetic north is vertical — the
    photo projection must rotate by the same angle). This is the
    editor's only geographic reference: field photos with EXIF GPS
    are projected through it (engine frame layout + the base image's
    placement rect) into sheet coordinates. Maps whose base was
    uploaded by hand have no anchor (None) — their photos are placed
    by dragging, which needs no geography. Pure metadata for every
    other consumer; old documents load as None."""
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    extent_w: float = Field(gt=0, le=40000)
    extent_h: float = Field(gt=0, le=40000)
    scale: int = Field(ge=500, le=50000)
    declination: Optional[float] = Field(default=None, ge=-180, le=180)


class BaseNatural(BaseModel):
    """The underlay image's intrinsic pixel size (local v1.9).

    Written by the editor whenever the base image changes (it loads
    the image anyway for its calibration overlay). Consumers that
    never load the image — the finished-sheet 图白 frame mask and
    the station-4 sheet geometry ops — compute the base placement
    from this. Pure metadata for everyone else; old documents load
    as None and simply cannot draw the frame mask until the editor
    next opens them and backfills the field."""
    w: float = Field(gt=0, le=100000)
    h: float = Field(gt=0, le=100000)


class PhotoVerdict(BaseModel):
    """One field photo's interpretation （判读）, local v1.7.

    kind selects which of the four interpretations applies:
    vegetation → grade (ISOM 405..410) + shrub height band;
    feature → a point/area symbol code + size band;
    road → width band (road / track / footpath in the editor's
    existing line-symbol口径）;
    control → 设点： role (start/finish/control) + optional code,
    applied into the map's existing controls list (the same data
    station 3 线路设计 edits). applied_feature_id links the feature
    — or, for kind="control", the control — the interpretation
    created (or, for road, reclassed) once 「应用」 has run;
    None = recorded but not yet applied."""
    kind: Optional[Literal["vegetation", "feature", "road", "control"]] = None
    grade: Optional[str] = Field(default=None, max_length=4)
    shrub: Optional[str] = Field(default=None, max_length=20)
    symbol: Optional[str] = Field(default=None, max_length=40)
    size: Optional[str] = Field(default=None, max_length=20)
    width: Optional[str] = Field(default=None, max_length=40)
    # 设点 (kind="control"): role picks which course element the
    # photo fixes — start ▲ / finish ◎ / a control point; code is
    # the control's code number, optional at survey time (station 3
    # 线路设计 can fill it in later; the editor auto-assigns the
    # next free code when it is left empty).
    role: Optional[Literal["start", "finish", "control"]] = None
    code: Optional[int] = Field(default=None, ge=1, le=999)
    note: str = Field(default="", max_length=500)
    applied_feature_id: Optional[str] = None


class MapPhoto(BaseModel):
    """Metadata of one imported field photo (local v1.7).

    The image bytes live on disk (lib/photostore.py, local edition
    only) under the map's photo directory; this record — stored in
    the map document — carries everything else: the EXIF reading
    (lat/lon/taken_at/heading, all optional: a photo without GPS is
    still imported and hand-placed), the sheet position (x/y in
    sheet units; both None = 未定位， waiting in the panel list),
    how the position was set (gps projection / manual drag or
    placement), and the interpretation. `placed` is "none" exactly
    while x/y are None."""
    id: str = Field(default_factory=new_id)
    filename: str = Field(default="", max_length=200)
    taken_at: Optional[str] = Field(default=None, max_length=40)
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lon: Optional[float] = Field(default=None, ge=-180, le=180)
    heading: Optional[float] = Field(default=None, ge=0, lt=360)
    x: Optional[float] = None
    y: Optional[float] = None
    placed: Literal["gps", "manual", "none"] = "none"
    verdict: PhotoVerdict = Field(default_factory=PhotoVerdict)


class PhotoIn(BaseModel):
    """Upload body for one field photo (local v1.7): the image as a
    data URL plus the EXIF fields the client already parsed out of
    it (the single EXIF implementation lives in the frontend —
    lib/exif.ts; the server stores what it is given)."""
    filename: str = Field(default="", max_length=200)
    data_url: str = Field(max_length=34_000_000)
    taken_at: Optional[str] = Field(default=None, max_length=40)
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lon: Optional[float] = Field(default=None, ge=-180, le=180)
    heading: Optional[float] = Field(default=None, ge=0, lt=360)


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
    # Provenance (local v1.7): the field photo whose 设点
    # interpretation placed this control, else None. The photo
    # record carries the reverse link (verdict.applied_feature_id).
    photo_id: Optional[str] = None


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
    # Map-body rotation (local v1.9, station 4 版面设计): degrees,
    # clockwise on the page, about the sheet centre. The renderer
    # applies it to the underlay image only; the client bakes the
    # same angle into every vector layer when it changes this, so
    # the whole map body turns as one rigid piece. Rigid rotation
    # never changes the map's scale. Defaulted: old documents and
    # old clients read as 0.
    rotation: float = Field(default=0, ge=-180, le=180)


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
    # 图白 (local v1.9): whiten everything outside the base image's
    # placement quad on the finished sheet. Defaulted off: old
    # documents render exactly as before.
    frame_whiteout: bool = False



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


class MapSnapshot(BaseModel):
    """The full editable content of a map at a moment in time —
    the payload of one manual version snapshot (Phase K3). Mirrors
    the fields MapUpdate carries, minus versions themselves (no
    nesting) and the server-owned base image."""
    name: str
    description: str = ""
    scale: int
    width: float
    height: float
    contour_interval: float
    declination: Optional[float] = None
    # Base-map standard (local v1.26): "ISSprOM 2019-2" / "ISOM
    # 2017-2", written by the generation job; the sheet footer
    # follows it. None on snapshots of older documents.
    base_standard: Optional[str] = None
    base_opacity: float = 0.6
    base_visible: bool = True
    base_transform: BaseTransform
    layout: MapLayout
    whiteout_strokes: list[WhiteoutStroke] = Field(default_factory=list)
    features: list[Feature] = Field(default_factory=list)
    controls: list[Control] = Field(default_factory=list)


class MapVersion(BaseModel):
    """One manual version snapshot (Phase K3). created_at is an ISO
    string written by the client (the editor owns the clock here —
    the same value is what the version list displays)."""
    id: str = Field(default_factory=new_id)
    created_at: str
    label: str = ""
    snapshot: MapSnapshot


class MapCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    scale: int = Field(default=10000, ge=500, le=50000)
    width: float = Field(default=1050, gt=0, le=5000)
    height: float = Field(default=1485, gt=0, le=5000)
    contour_interval: float = Field(default=5, gt=0, le=50)
    # Magnetic declination in degrees (Phase K3), east positive.
    # Pure metadata in the editor: recorded on the document and
    # annotated on the finished sheet; the editor has no geographic
    # reference, so nothing is ever rotated by it.
    declination: Optional[float] = Field(default=None, ge=-180, le=180)
    base_transform: BaseTransform = Field(default_factory=BaseTransform)
    base_natural: Optional[BaseNatural] = None
    layout: MapLayout = Field(default_factory=MapLayout)
    whiteout_strokes: list[WhiteoutStroke] = Field(default_factory=list)


class MapUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    scale: int = Field(ge=500, le=50000)
    # Paper size (Phase K0 fix): MapCreate has carried width/height
    # since the beginning but MapUpdate never did, so changing the
    # paper in 图面设定 only touched the local draft and silently
    # reverted on reload. They are required here — the editor (the
    # only client) always sends the document's full state.
    width: float = Field(gt=0, le=5000)
    height: float = Field(gt=0, le=5000)
    contour_interval: float = Field(gt=0, le=50)
    declination: Optional[float] = Field(default=None, ge=-180, le=180)
    # Manual version snapshots (Phase K3): full-document copies the
    # user froze with the 「存为版本」 button. Capped client-side
    # (FIFO, 10); max_length here is just a storage safety net.
    versions: list[MapVersion] = Field(default_factory=list, max_length=20)
    base_opacity: float = Field(ge=0, le=1)
    base_visible: bool
    base_transform: BaseTransform = Field(default_factory=BaseTransform)
    layout: MapLayout = Field(default_factory=MapLayout)
    whiteout_strokes: list[WhiteoutStroke] = Field(default_factory=list)
    features: list[Feature]
    controls: list[Control]
    # Field photos + geographic anchor (local v1.7). Defaulted: old
    # clients that never send them keep working, and old documents
    # load with no photos and no anchor.
    photos: list[MapPhoto] = Field(default_factory=list, max_length=500)
    geo_anchor: Optional[GeoAnchor] = None
    base_natural: Optional[BaseNatural] = None
    # Survey checklist (local v1.16): defaulted like photos — the
    # editor's update body always carries the live list, so autosave
    # never wipes what the generation job stored.
    survey_items: list[SurveyItem] = Field(default_factory=list, max_length=2000)
    # Base-map standard (local v1.26): defaulted like survey_items —
    # written by the generation job's registration, carried by the
    # editor's full-state PUT thereafter.
    base_standard: Optional[str] = None
    # Full-resolution base original (local v1.27): the bytes live
    # in lib/basestore under the data dir; the document carries
    # only this content-addressed filename. None = preview-only
    # (older documents, other machines' project files).
    base_image_ref: Optional[str] = None


class BaseImageIn(BaseModel):
    base_image: Optional[str] = Field(default=None, max_length=12_000_000)


class BaseImageFullIn(BaseModel):
    # An untouched original as a data URL (local v1.27 upload
    # path): 96 MB of image ≈ 128M base64 chars.
    data_url: str = Field(max_length=140_000_000)


class MapOut(BaseModel):
    id: str
    name: str
    description: str
    scale: int
    width: float
    height: float
    contour_interval: float
    declination: Optional[float] = None
    versions: list[MapVersion] = Field(default_factory=list)
    base_image: Optional[str] = None
    base_image_ref: Optional[str] = None
    base_opacity: float
    base_visible: bool
    base_transform: BaseTransform = Field(default_factory=BaseTransform)
    layout: MapLayout = Field(default_factory=MapLayout)
    whiteout_strokes: list[WhiteoutStroke] = Field(default_factory=list)
    features: list[Feature]
    controls: list[Control]
    photos: list[MapPhoto] = Field(default_factory=list)
    geo_anchor: Optional[GeoAnchor] = None
    base_natural: Optional[BaseNatural] = None
    survey_items: list[SurveyItem] = Field(default_factory=list)
    base_standard: Optional[str] = None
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
