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
  features: Feature[];
  controls: Control[];
}
