"""On-disk storage for full-resolution base images (local v1.27).

The map document keeps only a <=2400 px JPEG preview in
``base_image`` (small enough for the document store and the
interactive sheet). The ORIGINAL pixels — the engine's 600 dpi
PNG, or an uploaded file untouched — live here, under the local
data dir:

    <data_dir>/base_images/<map_id>/base-<sha1[:12]>.<ext>

so print/PDF/PNG export can read full resolution while the
document stays light. The content-hash filename doubles as the
``base_image_ref`` stored on the document: it changes whenever
the base changes, so a stale cached copy can never be served
for a new base. Mirrors lib/photostore.py's conventions (same
data-dir resolution, same id sanitising).
"""

import base64
import binascii
import hashlib
import os
import re
from pathlib import Path

# A 600 dpi sheet PNG can be large; the cap sits well above any
# real sheet while still bounding abuse.
MAX_BASE_BYTES = 96 * 1024 * 1024

_EXT_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

_SAFE_ID = re.compile(r"[^A-Za-z0-9_-]")


def data_dir() -> Path:
    return Path(
        os.environ.get(
            "ORIMAP_DATA_DIR", Path(__file__).parent.parent / "data"
        )
    )


def base_root() -> Path:
    return data_dir() / "base_images"


def _safe(segment: str) -> str:
    return _SAFE_ID.sub("_", segment)


def map_base_dir(map_id: str) -> Path:
    return base_root() / _safe(map_id)


def save_base_bytes(map_id: str, raw: bytes, ext: str) -> str:
    """Store the original bytes; return the base_image_ref (the
    content-addressed filename). Any previous base file for the
    map is removed — a document has exactly one current base."""
    if len(raw) == 0:
        raise ValueError("底图是空的")
    if len(raw) > MAX_BASE_BYTES:
        raise ValueError("底图太大（上限 96 MB）")
    digest = hashlib.sha1(raw).hexdigest()[:12]
    name = f"base-{digest}{ext.lower()}"
    d = map_base_dir(map_id)
    d.mkdir(parents=True, exist_ok=True)
    path = d / name
    if not path.is_file():
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(raw)
        os.replace(tmp, path)
    for old in d.iterdir():
        if old.is_file() and old.name != name:
            old.unlink(missing_ok=True)
    return name


def save_base_file(map_id: str, src: Path) -> str:
    """Store an existing file (the engine's sheet PNG) as the
    map's full-resolution base; returns the ref."""
    return save_base_bytes(map_id, Path(src).read_bytes(),
                           Path(src).suffix or ".png")


def find_base_file(map_id: str, ref: str | None) -> Path | None:
    """The stored original for (map, ref). The ref must match the
    stored filename exactly — a mismatched ref (stale document,
    another machine's project file) resolves to None and callers
    fall back to the preview."""
    if not ref:
        return None
    # The ref is a server-generated filename; accept it only as a
    # bare filename (no separators, no dot-dot) — never sanitise
    # it with _safe(), which would mangle the extension dot.
    if "/" in ref or "\\" in ref or ref in (".", ".."):
        return None
    p = map_base_dir(map_id) / ref
    return p if p.is_file() else None


def delete_base_files(map_id: str) -> None:
    d = map_base_dir(map_id)
    if d.is_dir():
        for p in d.iterdir():
            if p.is_file():
                p.unlink(missing_ok=True)


def media_type_of(path: Path) -> str:
    return _EXT_MIME.get(path.suffix.lower(), "application/octet-stream")


_MIME_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}


def decode_data_url(data_url: str) -> tuple[bytes, str]:
    """(bytes, extension) from a `data:image/...;base64,...` URL
    carrying an UNTOUCHED original (the upload path). Raises
    ValueError with a user-facing Chinese message."""
    if not data_url.startswith("data:") or ";base64," not in data_url:
        raise ValueError("底图数据格式不对（需要图片文件）")
    header, payload = data_url.split(";base64,", 1)
    mime = header[5:].strip().lower()
    ext = _MIME_EXT.get(mime)
    if ext is None:
        raise ValueError(f"不支持的图片格式：{mime or '未知'}（请用 PNG / JPEG）")
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("底图数据损坏，无法解码")
    if len(raw) == 0:
        raise ValueError("底图是空的")
    if len(raw) > MAX_BASE_BYTES:
        raise ValueError("底图太大（上限 96 MB）")
    return raw, ext
