import { useEffect, useRef, useState } from "react";
import {
  extentCorners,
  extentRing,
  resizeExtentByCorner,
  type Extent,
  type GeoCenter,
} from "@/lib/baseGen";
import { tNow, useLang } from "@/lib/i18n";
import { loadMapLibre, type MlMap, type MlMarker } from "@/lib/maplibreLoader";

interface Props {
  center: GeoCenter;
  extent: Extent;
  onChange: (center: GeoCenter, extent: Extent) => void;
  disabled?: boolean;
}

interface LiveMap {
  map: MlMap;
  corners: MlMarker[];
  centre: MlMarker;
}

const BOX_COLOR = "#b400b4"; // the generator's extent-box purple

/** Wrap a longitude into [-180, 180) — a dragged centre must never
 * accumulate whole turns around the Earth (the v1.10 runaway bug:
 * "一拖就跑，快转一个地球了"). */
function wrapLon(lon: number): number {
  return ((((lon + 180) % 360) + 360) % 360) - 180;
}

/** Web-Mercator latitude limit, with margin. */
function clampLat(lat: number): number {
  return Math.min(85, Math.max(-85, lat));
}

// Tile sources (v1.8): OSM via its a/b/c hosts first; if the centre
// tile cannot be fetched at all (host blocked / down), the map
// switches to the CARTO basemap CDN and says so — a silent blank
// map (the v1.7 behaviour the user hit) must never happen again.
const OSM_TILES = [
  "https://a.tile.openstreetmap.org/{z}/{x}/{y}.png",
  "https://b.tile.openstreetmap.org/{z}/{x}/{y}.png",
  "https://c.tile.openstreetmap.org/{z}/{x}/{y}.png",
];
const FALLBACK_TILES = [
  "https://basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png",
];

function tileUrl(template: string, lat: number, lon: number, z: number): string {
  const n = 2 ** z;
  const x = Math.floor(((lon + 180) / 360) * n);
  const latRad = (lat * Math.PI) / 180;
  const y = Math.floor(
    ((1 - Math.log(Math.tan(latRad) + 1 / Math.cos(latRad)) / Math.PI) / 2) * n,
  );
  return template
    .replace("{z}", String(z))
    .replace("{x}", String(x))
    .replace("{y}", String(y));
}

function probeTile(url: string, timeoutMs = 6000): Promise<boolean> {
  return new Promise((resolve) => {
    const img = new Image();
    const timer = setTimeout(() => resolve(false), timeoutMs);
    img.onload = () => {
      clearTimeout(timer);
      resolve(true);
    };
    img.onerror = () => {
      clearTimeout(timer);
      resolve(false);
    };
    img.src = url;
  });
}

type TileState = "osm" | "fallback" | "failed";

function cornerEl(): HTMLDivElement {
  const el = document.createElement("div");
  Object.assign(el.style, {
    width: "14px",
    height: "14px",
    background: "#ffffff",
    border: `2px solid ${BOX_COLOR}`,
    borderRadius: "3px",
    cursor: "nwse-resize",
    boxSizing: "border-box",
  });
  return el;
}

function centreEl(): HTMLDivElement {
  const el = document.createElement("div");
  el.title = tNow("拖动移动范围");
  Object.assign(el.style, {
    width: "18px",
    height: "18px",
    background: BOX_COLOR,
    border: "2px solid #ffffff",
    borderRadius: "50%",
    cursor: "move",
    boxShadow: "0 1px 4px rgba(0,0,0,0.35)",
    boxSizing: "border-box",
  });
  return el;
}

/**
 * Station-1 generation map (local v1.6): an OSM map with the
 * generator's purple extent box. Drag the centre dot to move the
 * box, drag a corner to resize it (width/height independently).
 * MapLibre arrives via CDN (lib/maplibreLoader.ts); if it cannot
 * load, a Chinese fallback explains that the right panel's numeric
 * inputs still drive generation.
 */
export default function BaseGenMap({ center, extent, onChange, disabled }: Props) {
  const { t } = useLang();
  const containerRef = useRef<HTMLDivElement>(null);
  const liveRef = useRef<LiveMap | null>(null);
  const propsRef = useRef({ center, extent, onChange });
  propsRef.current = { center, extent, onChange };
  // The last values this component itself emitted; prop changes that
  // merely echo them must not re-centre the map mid-drag.
  const emittedRef = useRef<{ center: GeoCenter; extent: Extent } | null>(null);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const [tileState, setTileState] = useState<TileState>("osm");

  // Probe the centre tile on OSM; fall back to CARTO; report honestly.
  const checkTiles = async (map: MlMap) => {
    const c = map.getCenter();
    const z = Math.round(map.getZoom());
    const osmOk = await probeTile(tileUrl(OSM_TILES[0], c.lat, c.lng, z));
    if (osmOk) {
      map.getSource("osm")?.setTiles(OSM_TILES);
      setTileState("osm");
      return;
    }
    const fbOk = await probeTile(tileUrl(FALLBACK_TILES[0], c.lat, c.lng, z));
    if (fbOk) {
      map.getSource("osm")?.setTiles(FALLBACK_TILES);
      setTileState("fallback");
      return;
    }
    setTileState("failed");
  };

  const emit = (c: GeoCenter, e: Extent) => {
    emittedRef.current = { center: c, extent: e };
    propsRef.current.onChange(c, e);
  };

  // v1.11 drag discipline: while a handle is being dragged, the map
  // is updated LOCALLY (polygon + the OTHER handles) and nothing is
  // emitted to React and the dragged handle is never setLngLat'd.
  // The v1.10 code emitted on every drag event and re-positioned
  // every handle from React state mid-drag; that round-trip fought
  // MapLibre's own drag bookkeeping and the box ran away from the
  // pointer (wrapping longitude repeatedly). One emit, at dragend.
  const dragRef = useRef<null | { kind: "centre" } | { kind: "corner"; idx: number }>(null);

  const drawBox = (c: GeoCenter, e: Extent, except?: MlMarker) => {
    const live = liveRef.current;
    if (!live) return;
    live.map.getSource("extent")?.setData({
      type: "Feature",
      geometry: { type: "Polygon", coordinates: [extentRing(c, e)] },
    });
    extentCorners(c, e).forEach((ll, i) => {
      if (live.corners[i] && live.corners[i] !== except) live.corners[i].setLngLat(ll);
    });
    if (live.centre !== except) live.centre.setLngLat([c.lon, c.lat]);
  };

  const syncVisual = () => {
    const { center: c, extent: e } = propsRef.current;
    drawBox(c, e);
  };

  useEffect(() => {
    let cancelled = false;
    loadMapLibre()
      .then((ml) => {
        if (cancelled || !containerRef.current) return;
        const { center: c0 } = propsRef.current;
        const map = new ml.Map({
          container: containerRef.current,
          style: {
            version: 8,
            sources: {
              osm: {
                type: "raster",
                tiles: OSM_TILES,
                tileSize: 256,
                attribution: "© OpenStreetMap contributors",
              },
            },
            layers: [{ id: "osm", type: "raster", source: "osm" }],
          },
          center: [c0.lon, c0.lat],
          zoom: 13,
          // v1.11: double-click is "position the box here", not zoom.
          doubleClickZoom: false,
        });
        map.addControl(new ml.NavigationControl(), "top-right");
        // v1.16: on narrow (phone) screens the scale control moves
        // to the top-left — at bottom-right its "3 km" chip sat on
        // top of the bottom-left help card and hid a line of it.
        // Top-left is otherwise empty (navigation is top-right);
        // wide screens keep the familiar bottom-right position.
        const scalePosition = window.innerWidth <= 768 ? "top-left" : "bottom-right";
        map.addControl(new ml.ScaleControl({ maxWidth: 120 }), scalePosition);
        map.on("load", () => {
          if (cancelled) return;
          map.addSource("extent", {
            type: "geojson",
            data: { type: "Feature", geometry: { type: "Polygon", coordinates: [[]] } },
          });
          map.addLayer({
            id: "extent-fill",
            type: "fill",
            source: "extent",
            paint: { "fill-color": BOX_COLOR, "fill-opacity": 0.07 },
          });
          map.addLayer({
            id: "extent-line",
            type: "line",
            source: "extent",
            paint: { "line-color": BOX_COLOR, "line-width": 2, "line-dasharray": [2, 1.4] },
          });
          const corners: MlMarker[] = [];
          for (let i = 0; i < 4; i++) {
            const mk = new ml.Marker({ element: cornerEl(), draggable: true })
              .setLngLat([0, 0])
              .addTo(map);
            mk.on("dragstart", () => {
              dragRef.current = { kind: "corner", idx: i };
            });
            mk.on("drag", () => {
              const p = propsRef.current;
              const ll = mk.getLngLat();
              const e2 = resizeExtentByCorner(p.center, p.extent, i, [ll.lng, ll.lat]);
              drawBox(p.center, e2, mk);
            });
            mk.on("dragend", () => {
              const p = propsRef.current;
              const ll = mk.getLngLat();
              dragRef.current = null;
              emit(p.center, resizeExtentByCorner(p.center, p.extent, i, [ll.lng, ll.lat]));
              syncVisual();
            });
            corners.push(mk);
          }
          const centreMk = new ml.Marker({ element: centreEl(), draggable: true })
            .setLngLat([0, 0])
            .addTo(map);
          centreMk.on("dragstart", () => {
            dragRef.current = { kind: "centre" };
          });
          centreMk.on("drag", () => {
            const p = propsRef.current;
            const ll = centreMk.getLngLat();
            drawBox({ lat: clampLat(ll.lat), lon: wrapLon(ll.lng) }, p.extent, centreMk);
          });
          centreMk.on("dragend", () => {
            const p = propsRef.current;
            const ll = centreMk.getLngLat();
            dragRef.current = null;
            emit({ lat: clampLat(ll.lat), lon: wrapLon(ll.lng) }, p.extent);
            syncVisual();
          });
          // Double-click: put the box centre (and the view) exactly
          // where the user clicked — "双击定位" (v1.11 request).
          map.on("dblclick", (ev) => {
            const e = ev as { lngLat: { lat: number; lng: number } };
            const p = propsRef.current;
            const c = { lat: clampLat(e.lngLat.lat), lon: wrapLon(e.lngLat.lng) };
            emit(c, p.extent);
            map.jumpTo({ center: [c.lon, c.lat] });
            drawBox(c, p.extent);
          });
          liveRef.current = { map, corners, centre: centreMk };
          syncVisual();
          setReady(true);
          void checkTiles(map);
        });
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
      liveRef.current?.map.remove();
      liveRef.current = null;
    };
    // One-time mount: prop changes flow through the sync effect below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // External prop changes (search, numeric inputs, our own drags):
  // refresh the box; only re-centre the map when the centre arrived
  // from outside (not as an echo of a centre-handle drag).
  useEffect(() => {
    const live = liveRef.current;
    if (!live) return;
    if (dragRef.current) return; // mid-drag: the drag handlers own the visuals
    syncVisual();
    const echoed =
      emittedRef.current !== null &&
      Math.abs(emittedRef.current.center.lat - center.lat) < 1e-9 &&
      Math.abs(emittedRef.current.center.lon - center.lon) < 1e-9;
    if (!echoed) {
      const mc = live.map.getCenter();
      if (Math.abs(mc.lng - center.lon) > 1e-7 || Math.abs(mc.lat - center.lat) > 1e-7) {
        live.map.jumpTo({ center: [center.lon, center.lat] });
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [center, extent]);

  useEffect(() => {
    const live = liveRef.current;
    if (!live) return;
    live.corners.forEach((mk) => mk.setDraggable(!disabled));
    live.centre.setDraggable(!disabled);
  }, [disabled, ready]);

  return (
    <div className="relative h-full w-full" data-testid="base-gen-map-wrap">
      {/* v1.8 root-cause fix: this container must NOT use
          `absolute inset-0`. MapLibre's own stylesheet (injected
          after the app's CSS) sets .maplibregl-map{position:relative},
          which overrides Tailwind's .absolute at equal specificity;
          the container then collapses to height 0 (all its children
          are absolutely positioned), MapLibre sizes its canvas from
          a 0-height box, and the user sees an empty field with the
          "loaded" hint chip — the exact v1.7 blank-map report.
          h-full/w-full set height directly, which MapLibre's CSS
          does not touch. */}
      <div ref={containerRef} className="h-full w-full" data-testid="base-gen-map" />
      {!ready && !failed && (
        <div className="absolute inset-0 flex items-center justify-center bg-slate-100 text-sm text-slate-500">
          {t("地图加载中…")}
        </div>
      )}
      {failed && (
        <div
          className="absolute inset-0 flex items-center justify-center bg-slate-100 p-8"
          data-testid="base-gen-map-fallback"
        >
          <div className="max-w-md rounded-xl bg-white p-6 text-center shadow">
            <p className="font-heading text-base font-semibold text-slate-800">{t("地图没能加载出来")}</p>
            <p className="mt-2 text-sm leading-relaxed text-slate-500">
              {t("选范围的地图需要联网加载地图组件与 OpenStreetMap 瓦片，请检查网络后重新打开本工位。也可以直接在右侧面板填写经纬度与范围大小，照样能点「生成底图」。")}
            </p>
          </div>
        </div>
      )}
      {ready && tileState !== "osm" && (
        <div
          className={`absolute left-1/2 top-3 flex -translate-x-1/2 items-center gap-3 rounded-lg px-3.5 py-2 text-xs shadow-md ${
            tileState === "failed"
              ? "bg-red-50 text-red-700"
              : "bg-amber-50 text-amber-800"
          }`}
          data-testid="base-gen-tile-notice"
        >
          <span>
            {tileState === "failed"
              ? t("地图瓦片加载失败（网络不通）：紫色范围框仍可用，右侧填经纬度也能生成。")
              : t("OpenStreetMap 瓦片加载失败，已自动切换备用瓦片源。")}
          </span>
          <button
            type="button"
            className="shrink-0 rounded-md bg-white/80 px-2 py-1 font-medium shadow-sm"
            onClick={() => {
              const live = liveRef.current;
              if (live) void checkTiles(live.map);
            }}
          >
            {t("重试")}
          </button>
        </div>
      )}
      {ready && (
        <div className="prose-hint pointer-events-none absolute bottom-4 left-4 rounded-lg border border-white/60 bg-white/75 px-3.5 py-2 text-xs text-slate-700 shadow-md backdrop-blur-md max-md:right-4 max-md:bottom-14">
          {t("紫色框 = 出图范围 · 拖动紫色圆点移动范围 · 拖动四角缩放范围 · 双击地图把范围定位到点击处")}
        </div>
      )}
    </div>
  );
}
