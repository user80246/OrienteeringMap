from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from lib import basestore
from lib.auth import as_utc, get_current_user
from lib.db import db
from lib.sample_map import sample_controls, sample_features
from models.maps import (
    BaseImageFullIn,
    BaseImageIn,
    MapCreate,
    MapOut,
    MapSummary,
    MapUpdate,
    new_id,
    utcnow,
)

router = APIRouter(prefix="/maps", tags=["maps"])


def _clean(doc: dict) -> dict:
    doc.pop("_id", None)
    for key in ("created_at", "updated_at"):
        doc[key] = as_utc(doc[key])
    return doc


async def _owned(map_id: str, user: dict) -> dict:
    doc = await db.maps.find_one({"id": map_id, "owner_id": user["id"]})
    if not doc:
        raise HTTPException(status_code=404, detail="地图不存在")
    return _clean(doc)


def _new_doc(owner_id: str, body: MapCreate) -> dict:
    now = utcnow()
    return {
        "id": new_id(),
        "owner_id": owner_id,
        **body.model_dump(),
        "base_image": None,
        "base_image_ref": None,
        "has_base_image": False,
        "base_opacity": 0.6,
        "base_visible": True,
        "versions": [],
        "features": [],
        "controls": [],
        "created_at": now,
        "updated_at": now,
    }


async def create_sample_map(owner_id: str, name: str = "示例 · 镜湖公园短距离") -> dict:
    doc = _new_doc(owner_id, MapCreate(name=name, description="系统生成的示例地图", scale=5000))
    doc["features"] = sample_features()
    doc["controls"] = sample_controls()
    await db.maps.insert_one(dict(doc))
    return doc


@router.get("", response_model=list[MapSummary])
async def list_maps(user: dict = Depends(get_current_user)):
    docs = (
        await db.maps.find({"owner_id": user["id"]}, {"_id": 0, "base_image": 0})
        .sort("updated_at", -1)
        .to_list(500)
    )
    return [MapSummary(**_clean(d)) for d in docs]


@router.post("", response_model=MapOut, status_code=201)
async def create_map(body: MapCreate, user: dict = Depends(get_current_user)):
    doc = _new_doc(user["id"], body)
    await db.maps.insert_one(dict(doc))
    return MapOut(**doc)


@router.get("/{map_id}", response_model=MapOut)
async def get_map(map_id: str, user: dict = Depends(get_current_user)):
    return MapOut(**await _owned(map_id, user))


@router.put("/{map_id}", response_model=MapOut)
async def update_map(map_id: str, body: MapUpdate, user: dict = Depends(get_current_user)):
    await _owned(map_id, user)
    await db.maps.update_one(
        {"id": map_id}, {"$set": {**body.model_dump(), "updated_at": utcnow()}}
    )
    return MapOut(**await _owned(map_id, user))


@router.put("/{map_id}/base-image", response_model=MapOut)
async def set_base_image(map_id: str, body: BaseImageIn, user: dict = Depends(get_current_user)):
    await _owned(map_id, user)
    if body.base_image is not None and not body.base_image.startswith("data:image/"):
        raise HTTPException(status_code=422, detail="底图必须是图片")
    # The legacy path carries no original: any stored full-res
    # file belongs to the previous base and must not outlive it
    # (local v1.27).
    basestore.delete_base_files(map_id)
    await db.maps.update_one(
        {"id": map_id},
        {"$set": {
            "base_image": body.base_image,
            "base_image_ref": None,
            "has_base_image": body.base_image is not None,
            "updated_at": utcnow(),
        }},
    )
    return MapOut(**await _owned(map_id, user))


@router.post("/{map_id}/base-image-full", response_model=MapOut)
async def set_base_image_full(map_id: str, body: BaseImageFullIn, user: dict = Depends(get_current_user)):
    """Upload a base image WITH its original pixels (local v1.27):
    the original is stored untouched in lib/basestore, and the
    document receives the usual <=2400 px JPEG preview (produced
    by the same converter the generation path uses) plus the
    content-addressed ref. Print/export read the original."""
    await _owned(map_id, user)
    try:
        raw, ext = basestore.decode_data_url(body.data_url)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    ref = basestore.save_base_bytes(map_id, raw, ext)
    stored = basestore.find_base_file(map_id, ref)
    try:
        from lib.genjobs import _to_jpeg_data_url, generator_python

        preview = _to_jpeg_data_url(generator_python(), stored)
    except Exception:
        basestore.delete_base_files(map_id)
        raise HTTPException(status_code=422, detail="底图转换失败（图片可能损坏）")
    await db.maps.update_one(
        {"id": map_id},
        {"$set": {
            "base_image": preview,
            "base_image_ref": ref,
            "has_base_image": True,
            "updated_at": utcnow(),
        }},
    )
    return MapOut(**await _owned(map_id, user))


@router.get("/{map_id}/base-image-full")
async def get_base_image_full(map_id: str, ref: str = "", user: dict = Depends(get_current_user)):
    await _owned(map_id, user)
    path = basestore.find_base_file(map_id, ref or None)
    if path is None:
        raise HTTPException(status_code=404, detail="没有高清底图原件")
    return FileResponse(path, media_type=basestore.media_type_of(path))


@router.post("/{map_id}/duplicate", response_model=MapSummary, status_code=201)
async def duplicate_map(map_id: str, user: dict = Depends(get_current_user)):
    src = await _owned(map_id, user)
    now = utcnow()
    copy = {**src, "id": new_id(), "name": f"{src['name']} 副本"[:80], "created_at": now, "updated_at": now}
    # Field photos (v1.7): the copy keeps the photo metadata only if
    # the photo files come with it (local edition); online, or when
    # the files are gone, the copy starts photo-free rather than
    # pointing at another map's files.
    if copy.get("photos"):
        from lib import photostore

        if not photostore.copy_map_photos(map_id, copy["id"]):
            copy["photos"] = []
    # Full-res base original (local v1.27): same rule as photos —
    # the copy keeps the ref only if the stored file comes with
    # it (the ref is content-addressed, so it stays valid).
    if copy.get("base_image_ref"):
        src_file = basestore.find_base_file(map_id,
                                            copy["base_image_ref"])
        if src_file is not None:
            basestore.save_base_file(copy["id"], src_file)
        else:
            copy["base_image_ref"] = None
    await db.maps.insert_one(dict(copy))
    return MapSummary(**copy)


@router.delete("/{map_id}")
async def delete_map(map_id: str, user: dict = Depends(get_current_user)):
    await _owned(map_id, user)
    await db.maps.delete_one({"id": map_id})
    # The map's field-photo files go with it (local edition; a
    # no-op when there is no photo directory).
    from lib import photostore

    photostore.delete_map_photos(map_id)
    basestore.delete_base_files(map_id)
    return {"ok": True}
