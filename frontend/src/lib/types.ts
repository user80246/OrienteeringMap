// Hand-written mirrors of backend/models/*.py — keep in sync.

export interface User {
  id: string;
  email: string;
  name: string;
  created_at: string;
}

export type Pt = [number, number];

export interface Feature {
  id: string;
  symbol: string;
  points: Pt[];
  text: string | null;
}

export type ControlKind = "start" | "control" | "finish";

export interface Control {
  id: string;
  kind: ControlKind;
  x: number;
  y: number;
  code: number | null;
  c: string;
  d: string;
  e: string;
  f: string;
  g: string;
  h: string;
  /**
   * Explicit IOF pictorial symbol id per column (Phase G, symbol
   * picker). Optional/null = derive from the vocab text above (legacy
   * behaviour); when set, the symbol wins over the vocab mapping.
   * Column F is a free-text dimension and has no symbol field.
   */
  c_sym?: string | null;
  d_sym?: string | null;
  e_sym?: string | null;
  g_sym?: string | null;
  h_sym?: string | null;
}

/**
 * Base-map calibration (gap #2), in sheet coordinate units.
 * The underlay image is first fitted to the full sheet as before (SVG meet
 * fit); the rendered placement is T(dx, dy) ∘ S(scale about the sheet
 * centre) applied to that fit. Identity {dx: 0, dy: 0, scale: 1} is the
 * legacy behaviour and the default for maps saved before this field
 * existed.
 */
export interface BaseTransform {
  dx: number;
  dy: number;
  scale: number;
}

export const IDENTITY_BASE_TRANSFORM: BaseTransform = { dx: 0, dy: 0, scale: 1 };

/**
 * Finished-sheet layout (Phase H, station 4 版面设计) — mirrors
 * backend/models/maps.py MapLayout. A sponsor is a name (bottom credit
 * row), a freely placed logo image (data URL; x/y = centre as sheet
 * fractions, scale multiplies the base logo height of 5.5% of the sheet
 * height, aspect = width/height captured at upload), or both.
 */
export interface SponsorMark {
  id: string;
  name: string;
  logo: string | null;
  x: number;
  y: number;
  scale: number;
  aspect: number;
}

export interface EventInfo {
  show: boolean;
  meeting_point: string;
  start_interval: string;
  closing_time: string;
  safety: string;
}

export interface LayoutPos {
  x: number;
  y: number;
}

export interface MapLayout {
  event_name: string;
  organizer: string;
  sponsors: SponsorMark[];
  show_desc: boolean;
  event_info: EventInfo;
  /** Drag-and-drop layout (Phase J): title block centre anchor,
   *  description-table top-left corner and organizer block centre
   *  anchor, as sheet fractions. null = the approved default
   *  composition (organizer in the bottom credit row) — pre-existing
   *  documents render exactly as in Phase H. */
  title_pos: LayoutPos | null;
  desc_pos: LayoutPos | null;
  org_pos: LayoutPos | null;
}

export const DEFAULT_LAYOUT: MapLayout = {
  event_name: "",
  organizer: "",
  sponsors: [],
  show_desc: true,
  event_info: { show: true, meeting_point: "", start_interval: "", closing_time: "", safety: "" },
  title_pos: null,
  desc_pos: null,
  org_pos: null,
};

/** Defensive accessor: docs from an older backend may lack `layout`. */
export function layoutOf(doc: { layout?: MapLayout | null }): MapLayout {
  if (!doc.layout) return DEFAULT_LAYOUT;
  return {
    ...DEFAULT_LAYOUT,
    ...doc.layout,
    event_info: { ...DEFAULT_LAYOUT.event_info, ...(doc.layout.event_info ?? {}) },
    sponsors: doc.layout.sponsors ?? [],
  };
}

/**
 * Whiteout brush stroke (Phase I, layout station 版面设计) — mirrors
 * backend/models/maps.py WhiteoutStroke. One stroke of the whiteout
 * brush: a polyline in sheet coordinates plus the brush radius (sheet
 * units). Strokes render after all map content and before the layout
 * furniture, as white smooth paths with round caps/joins, so edges can
 * be brushed white by hand (the whitened border of finished maps) and
 * sponsor logos parked on the cleared area. An empty list — the state
 * of every map saved before this field existed — means no whiteout.
 */
export interface WhiteoutStroke {
  points: Pt[];
  radius: number;
}

/** The document's whiteout strokes, [] when the field is absent (docs
 *  from an older backend). Strokes with no points are dropped. */
export function whiteoutStrokesOf(doc: { whiteout_strokes?: WhiteoutStroke[] }): WhiteoutStroke[] {
  return (doc.whiteout_strokes ?? []).filter((s) => s && s.points && s.points.length >= 1 && s.radius > 0);
}

/** True once the layout carries any content; an all-default layout keeps
 *  printing on the legacy path (plain sheet + separate description page). */
export function hasLayoutContent(l: MapLayout): boolean {
  const ei = l.event_info;
  return Boolean(
    l.event_name.trim() ||
      l.organizer.trim() ||
      l.sponsors.length > 0 ||
      (ei.show && (ei.meeting_point.trim() || ei.start_interval.trim() || ei.closing_time.trim() || ei.safety.trim())),
  );
}

export interface MapCreate {
  name: string;
  description?: string;
  scale: number;
  width: number;
  height: number;
  contour_interval?: number;
}

export interface MapUpdate {
  name: string;
  description: string;
  scale: number;
  contour_interval: number;
  base_opacity: number;
  base_visible: boolean;
  base_transform: BaseTransform;
  layout: MapLayout;
  whiteout_strokes: WhiteoutStroke[];
  features: Feature[];
  controls: Control[];
}

export interface MapDoc {
  id: string;
  name: string;
  description: string;
  scale: number;
  width: number;
  height: number;
  contour_interval: number;
  base_image: string | null;
  base_opacity: number;
  base_visible: boolean;
  base_transform: BaseTransform;
  layout: MapLayout;
  whiteout_strokes: WhiteoutStroke[];
  features: Feature[];
  controls: Control[];
  created_at: string;
  updated_at: string;
}

export interface MapSummary {
  id: string;
  name: string;
  description: string;
  scale: number;
  width: number;
  height: number;
  has_base_image: boolean;
  features: Feature[];
  controls: Control[];
  created_at: string;
  updated_at: string;
}

/** Fields MapSheet needs to draw a sheet — satisfied by both MapDoc and MapSummary. */
export interface SheetData {
  name: string;
  scale: number;
  width: number;
  height: number;
  contour_interval?: number;
  base_image?: string | null;
  base_opacity?: number;
  base_visible?: boolean;
  base_transform?: BaseTransform;
  layout?: MapLayout;
  whiteout_strokes?: WhiteoutStroke[];
  features: Feature[];
  controls: Control[];
}
