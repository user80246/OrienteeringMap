from fastapi import APIRouter, Depends, HTTPException, Request, Response

from lib.auth import COOKIE_NAME, get_current_user, hash_password, start_session, verify_password
from lib.db import db
from models.auth import LoginIn, RegisterIn, UserPublic
from models.maps import new_id, utcnow
from routers.maps import create_sample_map

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserPublic, status_code=201)
async def register(body: RegisterIn, response: Response):
    email = body.email.lower()
    if await db.users.find_one({"email": email}):
        raise HTTPException(status_code=409, detail="该邮箱已注册")
    user = {
        "id": new_id(),
        "email": email,
        "name": body.name.strip(),
        "password_hash": hash_password(body.password),
        "created_at": utcnow(),
    }
    await db.users.insert_one(user)
    await create_sample_map(user["id"])
    await start_session(response, user["id"])
    return UserPublic(**user)


@router.post("/login", response_model=UserPublic)
async def login(body: LoginIn, response: Response):
    user = await db.users.find_one({"email": body.email.lower()}, {"_id": 0})
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="邮箱或密码错误")
    await start_session(response, user["id"])
    return UserPublic(**user)


@router.post("/logout")
async def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        await db.sessions.delete_one({"token": token})
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me", response_model=UserPublic)
async def me(user: dict = Depends(get_current_user)):
    return UserPublic(**user)
