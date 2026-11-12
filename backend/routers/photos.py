"""Field-photo endpoints (local edition v1.7, 现场照片修图）.

Registered only when ORIMAP_LOCAL=1 (see server.py): photo bytes
live on disk under the local data dir (lib/photostore.py), which
the online MongoDB deployment has no equivalent of. The photo
*metadata* model (MapPhoto) lives in the shared map document, so
both modes validate it identically — only the byte endpoints are
local-only, and the frontend only shows the photo UI in local mode.

Upload flow: the client parses EXIF itself (frontend lib/exif.ts —
the single EXIF implementation) and posts the image as a data URL
plus the parsed fields; the server stores the bytes, appends the
metadata record to the map document and returns it. Placement and
interpretation then ride the normal full-state map PUT, exactly
like every other document edit.
"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from lib import photostore
from lib.auth import get_current_user
from lib.db import db
from models.maps import MapPhoto, PhotoIn, new_id, utcnow
from routers.maps import _owned

router = APIRouter(prefix="/maps", tags=["photos"])


@router.post("/{map_id}/photos", response_model=MapPhoto, status_code=201)
async def upload_photo(map_id: str, body: PhotoIn, user: dict = Depends(get_current_user)):
    doc = await _owned(map_id, user)
    try:
        raw, ext = photostore.decode_data_url(body.data_url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    photo = MapPhoto(
        id=new_id(),
        filename=body.filename,
        taken_at=body.taken_at,
        lat=body.lat,
        lon=body.lon,
        heading=body.heading,
    )
    photostore.save_photo(map_id, photo.id, raw, ext)
    photos = [*(doc.get("photos") or []), photo.model_dump()]
    await db.maps.update_one(
        {"id": map_id}, {"$set": {"photos": photos, "updated_at": utcnow()}}
    )
    return photo


@router.get("/{map_id}/photos/{photo_id}/image")
async def photo_image(map_id: str, photo_id: str, user: dict = Depends(get_current_user)):
    await _owned(map_id, user)
    path = photostore.find_photo_file(map_id, photo_id)
    if path is None:
        raise HTTPException(status_code=404, detail="照片文件不存在")
    return FileResponse(path, media_type=photostore.media_type_of(path))


@router.delete("/{map_id}/photos/{photo_id}")
async def delete_photo(map_id: str, photo_id: str, user: dict = Depends(get_current_user)):
    doc = await _owned(map_id, user)
    photos = [p for p in (doc.get("photos") or []) if p.get("id") != photo_id]
    if len(photos) != len(doc.get("photos") or []):
        await db.maps.update_one(
            {"id": map_id}, {"$set": {"photos": photos, "updated_at": utcnow()}}
        )
    photostore.delete_photo_file(map_id, photo_id)
    return {"ok": True}
