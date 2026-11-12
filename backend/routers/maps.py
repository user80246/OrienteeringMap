from fastapi import APIRouter, Depends, HTTPException

from lib.auth import as_utc, get_current_user
from lib.db import db
from lib.sample_map import sample_controls, sample_features
from models.maps import (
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
    await db.maps.update_one(
        {"id": map_id},
        {"$set": {
            "base_image": body.base_image,
            "has_base_image": body.base_image is not None,
            "updated_at": utcnow(),
        }},
    )
    return MapOut(**await _owned(map_id, user))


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
    return {"ok": True}
