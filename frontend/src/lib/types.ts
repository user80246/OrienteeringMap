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
  features: Feature[];
  controls: Control[];
}
