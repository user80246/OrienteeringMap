"""Station-1 in-editor base-map generation (local edition v1.6).

Thin HTTP shell over lib/genjobs.py: availability probe, job start
(one job at a time — the engine is heavy and the package targets a
single-user machine), and job polling. All real work (subprocess,
parsing, registration) lives in the lib module.
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from lib import genjobs
from lib.auth import get_current_user
from routers.maps import _owned

router = APIRouter(tags=["generate"])


class GenerateBaseIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    scale: int = Field(ge=1000, le=30000)
    interval: float = Field(gt=0, le=50)
    style: Literal["auto", "forest", "sprint"] = "auto"
    extent_w: float = Field(ge=150, le=30000)
    extent_h: float = Field(ge=100, le=26000)


@router.get("/generate/available")
async def generate_available(user: dict = Depends(get_current_user)):
    ok, reason = genjobs.availability()
    return {"available": ok, "reason": reason}


@router.post("/maps/{map_id}/generate-base", status_code=202)
async def start_generate_base(
    map_id: str, body: GenerateBaseIn, user: dict = Depends(get_current_user)
):
    await _owned(map_id, user)
    ok, reason = genjobs.availability()
    if not ok:
        raise HTTPException(status_code=503, detail=reason)
    if genjobs.running_job() is not None:
        raise HTTPException(
            status_code=409, detail="已有生成任务正在进行，请等它完成后再生成下一张"
        )
    job = genjobs.start_job(map_id, user["id"], body.model_dump())
    return {"job_id": job["id"], "status": job["status"]}


@router.get("/generate-jobs/{job_id}")
async def get_generate_job(job_id: str, user: dict = Depends(get_current_user)):
    job = genjobs.get_job(job_id)
    if job is None or job["owner_id"] != user["id"]:
        raise HTTPException(status_code=404, detail="生成任务不存在")
    return genjobs.job_view(job)
