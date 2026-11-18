// Hand-written mirrors of backend/models/*.py — keep in sync.

export interface User {
  id: string;
  email: string;
  name: string;
  created_at: string;
  // Reported by /auth/me only: true exclusively in the local
  // single-machine edition, which auto-signs-in the seeded demo
  // account (see lib/directTarget.ts). Absent/false online.
  local_mode?: boolean;
}

export type Pt = [number, number];

export interface Feature {
  id: string;
  symbol: string;
  points: Pt[];
  text: string | null;
  /** Field-check status (Phase K1): true = verified on the ground
   *  （已核勘）. Optional because documents saved before the field
   *  existed simply omit it — treat anything but `true` as unchecked. */
  surveyed?: boolean;
  /** Provenance (local v1.7): id of the field photo whose
   *  interpretation created this feature, else null/absent. The
   *  photo carries the reverse link (verdict.applied_feature_id). */
  photo_id?: string | null;
  /** Provenance (local v1.20): id of the entry in an imported
   *  survey-result package （判读包） that created this feature,
   *  else null/absent. The importer dedupes on it — re-importing
   *  the same package never duplicates a feature. */
  survey_id?: string | null;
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
  /** Provenance (local v1.7): id of the field photo whose 设点
   *  interpretation placed this control, else null/absent. */
  photo_id?: string | null;
}

/**
 * Geographic anchor of a generated base map (local v1.7) — mirrors
 * backend GeoAnchor. Written by the generation registration from
 * the job parameters; the editor's only geographic reference, used
 * to project field photos' EXIF GPS into sheet coordinates
 * (lib/geo.ts). null/absent on hand-uploaded bases — their photos
 * are placed by dragging instead.
 */
export interface GeoAnchor {
  lat: number;
  lon: number;
  /** Ground extent of the generated frame, metres. */
  extent_w: number;
  extent_h: number;
  /** Scale the base sheet was rendered at (1:scale). */
  scale: number;
  /** Declination the engine rotated the terrain by, degrees east
   *  positive; null when the engine reported none (projection then
   *  refuses — a wrong rotation would misplace every photo). */
  declination: number | null;
}

export type PhotoVerdictKind = "vegetation" | "feature" | "road" | "control";
export type ControlRole = "start" | "finish" | "control";

/** One field photo's interpretation — mirrors backend PhotoVerdict. */
export interface PhotoVerdict {
  kind: PhotoVerdictKind | null;
  /** vegetation: ISOM grade "405".."410". */
  grade: string | null;
  /** vegetation: shrub height band （及腰/及肩/2 米以上/无灌木）. */
  shrub: string | null;
  /** feature: symbol code from the catalog. */
  symbol: string | null;
  /** feature: size band （小/中/大）. */
  size: string | null;
  /** road: target line symbol code (road/track/footpath). */
  width: string | null;
  /** control: which course element this photo fixes. */
  role: ControlRole | null;
  /** control: control code, optional at survey time. */
  code: number | null;
  note: string;
  /** Id of the feature (or control, for kind="control") the
   *  interpretation created/reclassed on 「应用」; null = not applied. */
  applied_feature_id: string | null;
}

export const EMPTY_VERDICT: PhotoVerdict = {
  kind: null,
  grade: null,
  shrub: null,
  symbol: null,
  size: null,
  width: null,
  role: null,
  code: null,
  note: "",
  applied_feature_id: null,
};

/** Metadata of one imported field photo — mirrors backend MapPhoto.
 *  The image bytes live server-side (local edition); x/y are the
 *  sheet position in sheet units, both null = 未定位. */
export interface MapPhoto {
  id: string;
  filename: string;
  taken_at: string | null;
  lat: number | null;
  lon: number | null;
  heading: number | null;
  x: number | null;
  y: number | null;
  placed: "gps" | "manual" | "none";
  verdict: PhotoVerdict;
}

/** The document's field photos, [] when absent (older docs). */
export function photosOf(doc: { photos?: MapPhoto[] | null }): MapPhoto[] {
  return (doc.photos ?? []).filter((p) => p && p.id);
}

/** The underlay's stored intrinsic size, null when absent/invalid. */
/** The base map's governing standard (local v1.26): written by the
 *  generation job from the engine's resolved style — "ISSprOM 2019-2"
 *  for sprint bases, "ISOM 2017-2" for forest bases. Null on documents
 *  whose base was uploaded or generated before the field existed; the
 *  sheet footer then claims no standard (it used to hardcode ISOM,
 *  which mislabelled every sprint sheet). */
export function baseStandardOf(doc: { base_standard?: string | null }): string | null {
  return doc.base_standard ?? null;
}

/** The full-resolution base original's ref (local v1.27): the
 *  original bytes live in the backend's file store; the document
 *  carries only this content-addressed filename. Null when the
 *  base has no stored original (uploaded before v1.27, or a
 *  project file imported on another machine) — print/export
 *  then fall back to the preview in base_image. */
export function baseImageRefOf(doc: { base_image_ref?: string | null }): string | null {
  return doc.base_image_ref ?? null;
}

export function baseNaturalOf(doc: { base_natural?: BaseNatural | null }): BaseNatural | null {
  const n = doc.base_natural;
  if (!n || !(n.w > 0) || !(n.h > 0)) return null;
  return n;
}

/** The document's geographic anchor, null when absent. */
export function geoAnchorOf(doc: { geo_anchor?: GeoAnchor | null }): GeoAnchor | null {
  const a = doc.geo_anchor;
  if (!a || typeof a.lat !== "number" || typeof a.lon !== "number") return null;
  return a;
}

/**
 * One generator survey-checklist item (local v1.16) — mirrors
 * backend SurveyItem and the field-survey package item format.
 * Persisted on the document at generation time; station 2's
 * 「发送实勘文件」 assembles the phone package from these.
 */
export interface SurveyItem {
  id: string;
  type: string;
  lat: number;
  lon: number;
  grade: string;
  priority: string;
  reason: string;
  /** Field verdict (local v1.20): set when a survey-result package
   *  （判读包） carrying this item's id is imported at station 2.
   *  `verdict` is the survey app's verdict string verbatim; absent
   *  on items never judged. Mirrors backend SurveyItem. */
  verdict?: string | null;
  verdict_note?: string;
  height_class?: string | null;
  judged_at?: string | null;
}

/** The document's stored survey checklist ([] on documents saved
 *  before v1.16 or whose base was not generated at station 1). */
export function surveyItemsOf(doc: { survey_items?: SurveyItem[] | null }): SurveyItem[] {
  return (doc.survey_items ?? []).filter((it) => it && typeof it.lat === "number" && typeof it.lon === "number");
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
  /** Finished-sheet map-body rotation (local v1.9, station 4):
   *  degrees, clockwise on the page, about the sheet centre. The
   *  renderer applies it to the underlay image only; every vector
   *  layer (features / controls / whiteout / photo markers) is
   *  rotated into the same frame by the sheet op that sets this
   *  (lib/sheetOps), so the whole map body turns as one rigid piece
   *  while layout furniture stays paper-aligned. Rotation is rigid:
   *  it never changes the map's scale. Optional — documents saved
   *  before v1.9 omit it and read as 0. */
  rotation?: number;
}

/** The underlay image's intrinsic pixel size (local v1.9). Stored
 *  on the document so renderers that never load the image (print,
 *  exports, the 图白 frame mask) can compute the base placement
 *  exactly; the editor refreshes it whenever the base changes. */
export interface BaseNatural {
  w: number;
  h: number;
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
  /** 图白 (local v1.9, station 4): when true the renderer whitens
   *  everything outside the (possibly rotated) base-image placement
   *  quad, so the finished sheet's map body sits on a clean white
   *  field and furniture never touches map content. Optional —
   *  older layouts omit it and read as false. */
  frame_whiteout?: boolean;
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

/** Version snapshots on a document (Phase K3), defensively: docs
 *  saved before the field existed read as an empty list. */
export function versionsOf(doc: { versions?: MapVersion[] | null }): MapVersion[] {
  return (doc.versions ?? []).filter((v) => v && v.snapshot && Array.isArray(v.snapshot.features) && Array.isArray(v.snapshot.controls));
}

/** Freeze a document's editable content as a version snapshot
 *  (Phase K3). Deep-copied so later edits never bleed into it. */
export function snapshotOf(doc: MapDoc): MapSnapshot {
  return structuredClone({
    name: doc.name,
    description: doc.description,
    scale: doc.scale,
    width: doc.width,
    height: doc.height,
    contour_interval: doc.contour_interval,
    declination: doc.declination ?? null,
    base_standard: doc.base_standard ?? null,
    base_opacity: doc.base_opacity,
    base_visible: doc.base_visible,
    base_transform: doc.base_transform,
    layout: layoutOf(doc),
    whiteout_strokes: whiteoutStrokesOf(doc),
    features: doc.features,
    controls: doc.controls,
  });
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
  /** Magnetic declination in degrees, east positive (Phase K3).
   *  Metadata only — annotated on the finished sheet, never used
   *  to rotate anything (the editor has no geographic reference). */
  declination?: number | null;
  // The backend MapCreate also accepts these (all defaulted there);
  // the file-import path (lib/fileIo) uses them so an imported map
  // keeps its calibration, layout and whiteout from the first save.
  base_transform?: BaseTransform;
  base_natural?: BaseNatural | null;
  layout?: MapLayout;
  whiteout_strokes?: WhiteoutStroke[];
}

/** Full editable content of a map at a moment in time — the payload
 *  of one manual version snapshot (Phase K3). Mirrors the backend
 *  MapSnapshot: no versions inside (no nesting), no base image. */
export interface MapSnapshot {
  name: string;
  description: string;
  scale: number;
  width: number;
  height: number;
  contour_interval: number;
  declination?: number | null;
  /** Base-map standard (local v1.26) — see baseStandardOf. */
  base_standard?: string | null;
  base_opacity: number;
  base_visible: boolean;
  base_transform: BaseTransform;
  layout: MapLayout;
  whiteout_strokes: WhiteoutStroke[];
  features: Feature[];
  controls: Control[];
}

export interface MapVersion {
  id: string;
  /** ISO timestamp written by the client when the version was saved. */
  created_at: string;
  label: string;
  snapshot: MapSnapshot;
}

export interface MapUpdate {
  name: string;
  description: string;
  scale: number;
  /** Paper size (Phase K0): part of the full-state PUT like every
   *  other document field — omitting it is what made paper changes
   *  silently revert on reload. */
  width: number;
  height: number;
  contour_interval: number;
  declination?: number | null;
  /** Manual version snapshots (Phase K3). Optional on the update
   *  body only so non-editor callers (file import) can omit it —
   *  the editor's toUpdate always sends the live list. */
  versions?: MapVersion[];
  base_opacity: number;
  base_visible: boolean;
  base_transform: BaseTransform;
  layout: MapLayout;
  whiteout_strokes: WhiteoutStroke[];
  features: Feature[];
  controls: Control[];
  /** Field photos + geographic anchor (local v1.7). Optional on
   *  the update body only so non-editor callers (file import) can
   *  omit them — the editor's toUpdate always sends the live list. */
  photos?: MapPhoto[];
  geo_anchor?: GeoAnchor | null;
  /** Underlay intrinsic size (local v1.9) — see BaseNatural. */
  base_natural?: BaseNatural | null;
  /** Survey checklist (local v1.16) — see SurveyItem. Optional on
   *  the update body like photos; the editor always sends it. */
  survey_items?: SurveyItem[];
  /** Base-map standard (local v1.26) — see baseStandardOf. Optional
   *  like survey_items; the editor's toUpdate always sends it. */
  base_standard?: string | null;
}

export interface MapDoc {
  id: string;
  name: string;
  description: string;
  scale: number;
  width: number;
  height: number;
  contour_interval: number;
  /** Magnetic declination (Phase K3): optional/null on documents
   *  saved before the field existed. */
  declination?: number | null;
  /** Manual version snapshots (Phase K3): optional on old docs. */
  versions?: MapVersion[];
  base_image: string | null;
  /** Full-resolution base original ref (local v1.27) — read via
   *  baseImageRefOf(). Optional on documents saved before the
   *  field existed. */
  base_image_ref?: string | null;
  base_opacity: number;
  base_visible: boolean;
  base_transform: BaseTransform;
  layout: MapLayout;
  whiteout_strokes: WhiteoutStroke[];
  features: Feature[];
  controls: Control[];
  /** Field photos (local v1.7): optional on documents saved
   *  before the field existed — read via photosOf(). */
  photos?: MapPhoto[];
  /** Geographic anchor (local v1.7) — read via geoAnchorOf(). */
  geo_anchor?: GeoAnchor | null;
  /** Base-map standard (local v1.26): optional on documents saved
   *  before the field existed — read via baseStandardOf(). */
  base_standard?: string | null;
  /** Underlay intrinsic size (local v1.9): optional on documents
   *  saved before the field existed — read via baseNaturalOf(). */
  base_natural?: BaseNatural | null;
  /** Survey checklist (local v1.16): optional on documents saved
   *  before the field existed — read via surveyItemsOf(). */
  survey_items?: SurveyItem[] | null;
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
  /** Magnetic declination (Phase K3): when set, the finished
   *  sheet's title sub-line annotates it. */
  declination?: number | null;
  base_image?: string | null;
  base_opacity?: number;
  base_visible?: boolean;
  base_transform?: BaseTransform;
  /** Base-map standard (local v1.26) — see baseStandardOf. */
  base_standard?: string | null;
  base_natural?: BaseNatural | null;
  layout?: MapLayout;
  whiteout_strokes?: WhiteoutStroke[];
  features: Feature[];
  controls: Control[];
}
