from fastapi import APIRouter, HTTPException, Request, Response

from lib.auth import COOKIE_NAME, get_current_user, hash_password, start_session, verify_password
from lib.db import LOCAL_MODE, db
from models.auth import LoginIn, MeOut, RegisterIn, UserPublic
from models.maps import new_id, utcnow
from routers.maps import create_sample_map
from seed import DEMO_EMAIL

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


@router.get("/me", response_model=MeOut)
async def me(request: Request, response: Response):
    try:
        user = await get_current_user(request)
    except HTTPException:
        if not LOCAL_MODE:
            raise
        # Local edition only (ORIMAP_LOCAL=1): no valid session means
        # "opened the app on this machine" — sign in the seeded demo
        # account instead of bouncing to a login page, so the app can
        # open straight into the editor. A valid existing session (any
        # account) always wins; this branch only fires when there is
        # none. The online deployment never reaches it: LOCAL_MODE is
        # False there and the original 401 propagates untouched.
        demo = await db.users.find_one({"email": DEMO_EMAIL}, {"_id": 0})
        if not demo:
            raise
        await start_session(response, demo["id"])
        user = demo
    return MeOut(**user, local_mode=LOCAL_MODE)
