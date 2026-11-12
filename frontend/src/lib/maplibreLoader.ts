/**
 * MapLibre GL loader (local v1.6; vendored in v1.8).
 *
 * v1.8: the library ships INSIDE the package (public/vendor/maplibre/,
 * maplibre-gl@4.7.1 — downloaded once at build time) and loads from
 * the app's own origin first. The jsdelivr CDN is kept only as a
 * fallback. Reason: on the user's machine the station-1 map came up
 * blank while the component reported "loaded" — the CDN leg is one
 * more network dependency that can fail silently in ways a local
 * file cannot. Same-origin first removes it.
 *
 * The CSS is awaited (with a timeout) before the script executes:
 * the v1.6 loader appended the stylesheet fire-and-forget, so the
 * map could initialise before its layout CSS arrived.
 */

// The small slice of the MapLibre API the extent-box component uses,
// declared structurally so no @types package is needed.
export interface MlMarker {
  setLngLat(lngLat: [number, number]): MlMarker;
  getLngLat(): { lng: number; lat: number };
  addTo(map: MlMap): MlMarker;
  on(type: "drag" | "dragstart" | "dragend", listener: () => void): MlMarker;
  setDraggable(draggable: boolean): void;
  remove(): void;
}

export interface MlTileSource {
  setData(data: unknown): void;
  setTiles(tiles: string[]): void;
}

export interface MlMap {
  on(type: string, listener: (e?: unknown) => void): void;
  addSource(id: string, source: unknown): void;
  getSource(id: string): MlTileSource | undefined;
  addLayer(layer: unknown): void;
  addControl(control: unknown, position?: string): void;
  jumpTo(options: { center: [number, number] }): void;
  getCenter(): { lng: number; lat: number };
  getZoom(): number;
  remove(): void;
}

export interface MapLibreGl {
  Map: new (options: Record<string, unknown>) => MlMap;
  Marker: new (options: Record<string, unknown>) => MlMarker;
  NavigationControl: new () => unknown;
  ScaleControl: new (options?: Record<string, unknown>) => unknown;
}

const CDN_BASE = "https://cdn.jsdelivr.net/npm/maplibre-gl@4.7.1/dist";
// v1.11 fix: root-absolute. The old code resolved "vendor/maplibre/"
// against document.baseURI — on an editor page (/maps/<id>) that
// produced /maps/vendor/... which the SPA fallback answers with
// index.html, so the vendored copy NEVER actually loaded and the
// map silently depended on the CDN all along.
const LOCAL_BASE = new URL("/vendor/maplibre/", window.location.origin).href;

let pending: Promise<MapLibreGl> | null = null;

function loadCss(href: string): Promise<void> {
  return new Promise((resolve) => {
    if (document.querySelector(`link[href="${href}"]`)) {
      resolve();
      return;
    }
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = href;
    const done = () => resolve();
    link.onload = done;
    link.onerror = done; // CSS failing must not hang the map forever
    setTimeout(done, 3000);
    document.head.appendChild(link);
  });
}

function loadScript(src: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = src;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error(`script failed: ${src}`));
    document.head.appendChild(script);
  });
}

async function loadFrom(base: string): Promise<MapLibreGl> {
  const w = window as unknown as { maplibregl?: MapLibreGl };
  await loadCss(`${base}maplibre-gl.css`);
  await loadScript(`${base}maplibre-gl.js`);
  if (w.maplibregl) return w.maplibregl;
  throw new Error("maplibre loaded without a global");
}

export function loadMapLibre(): Promise<MapLibreGl> {
  const w = window as unknown as { maplibregl?: MapLibreGl };
  if (w.maplibregl) return Promise.resolve(w.maplibregl);
  if (pending) return pending;
  pending = loadFrom(LOCAL_BASE)
    .catch(() => loadFrom(CDN_BASE))
    .catch((e) => {
      pending = null; // a later mount may retry
      throw e;
    });
  return pending;
}
