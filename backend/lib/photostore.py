"""On-disk storage for field photos (local edition v1.7).

Photo metadata lives in the map document (models.maps.MapPhoto);
the image bytes live here, under the local data dir:

    <data_dir>/photos/<map_id>/<photo_id>.<ext>

so a backup of the data dir carries the photos with the maps, and
deleting a map's directory removes exactly its photos. This module
is only exercised by the local edition (the photos router is only
registered when ORIMAP_LOCAL=1); the data-dir resolution mirrors
lib/db.py exactly so both always agree on where "data" is.

Ids are server-generated uuids, but every path builder still
sanitises its inputs — a map/photo id must never be able to walk
out of the photos root.
"""

import base64
import binascii
import os
import re
import shutil
from pathlib import Path

# Decoded-size cap for one photo (the PhotoIn data-URL cap of
# 34M chars ≈ 25 MB of base64 head-room sits above this).
MAX_PHOTO_BYTES = 20 * 1024 * 1024

_MIME_EXT = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/heic": ".heic",
    "image/heif": ".heif",
    "image/gif": ".gif",
}
_EXT_MIME = {v: k for k, v in _MIME_EXT.items()}
_SAFE_ID = re.compile(r"[^A-Za-z0-9_-]")


def data_dir() -> Path:
    return Path(
        os.environ.get(
            "ORIMAP_DATA_DIR", Path(__file__).parent.parent / "data"
        )
    )


def photos_root() -> Path:
    return data_dir() / "photos"


def _safe(segment: str) -> str:
    return _SAFE_ID.sub("_", segment)


def map_photo_dir(map_id: str) -> Path:
    return photos_root() / _safe(map_id)


def photo_path(map_id: str, photo_id: str, ext: str) -> Path:
    return map_photo_dir(map_id) / f"{_safe(photo_id)}{ext}"


def find_photo_file(map_id: str, photo_id: str) -> Path | None:
    """The stored file for a photo, whatever its extension."""
    d = map_photo_dir(map_id)
    if not d.is_dir():
        return None
    for p in sorted(d.glob(f"{_safe(photo_id)}.*")):
        if p.is_file():
            return p
    return None


def media_type_of(path: Path) -> str:
    return _EXT_MIME.get(path.suffix.lower(), "application/octet-stream")


def decode_data_url(data_url: str) -> tuple[bytes, str]:
    """(bytes, extension) from a `data:image/...;base64,...` URL.

    Raises ValueError with a Chinese, user-facing message on any
    problem — the router turns it into a 422 with that text.
    """
    if not data_url.startswith("data:") or ";base64," not in data_url:
        raise ValueError("照片数据格式不对（需要图片文件）")
    header, payload = data_url.split(";base64,", 1)
    mime = header[5:].strip().lower()
    ext = _MIME_EXT.get(mime)
    if ext is None:
        raise ValueError(f"不支持的图片格式：{mime or '未知'}（请用 JPEG / PNG）")
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("照片数据损坏，无法解码")
    if len(raw) == 0:
        raise ValueError("照片是空的")
    if len(raw) > MAX_PHOTO_BYTES:
        raise ValueError("照片太大（单张上限 20 MB）")
    return raw, ext


def save_photo(map_id: str, photo_id: str, raw: bytes, ext: str) -> Path:
    path = photo_path(map_id, photo_id, ext)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(raw)
    os.replace(tmp, path)
    return path


def delete_photo_file(map_id: str, photo_id: str) -> bool:
    p = find_photo_file(map_id, photo_id)
    if p is None:
        return False
    p.unlink(missing_ok=True)
    return True


def delete_map_photos(map_id: str) -> None:
    shutil.rmtree(map_photo_dir(map_id), ignore_errors=True)


def copy_map_photos(src_map_id: str, dst_map_id: str) -> bool:
    """Copy a map's whole photo directory (map duplication).
    Returns False when the source has no photo directory."""
    src = map_photo_dir(src_map_id)
    if not src.is_dir():
        return False
    dst = map_photo_dir(dst_map_id)
    shutil.copytree(src, dst, dirs_exist_ok=True)
    return True
