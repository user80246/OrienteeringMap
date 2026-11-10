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


class MapCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    scale: int = Field(default=10000, ge=500, le=50000)
    width: float = Field(default=1050, gt=0, le=5000)
    height: float = Field(default=1485, gt=0, le=5000)
    contour_interval: float = Field(default=5, gt=0, le=50)
    base_transform: BaseTransform = Field(default_factory=BaseTransform)


class MapUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    scale: int = Field(ge=500, le=50000)
    contour_interval: float = Field(gt=0, le=50)
    base_opacity: float = Field(ge=0, le=1)
    base_visible: bool
    base_transform: BaseTransform = Field(default_factory=BaseTransform)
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
