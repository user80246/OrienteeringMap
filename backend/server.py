import asyncio
from contextlib import asynccontextmanager, suppress
from fastapi import FastAPI, APIRouter
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
import os
import logging
from pathlib import Path


ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# Database handle (MongoDB, or the local file store when ORIMAP_LOCAL=1)
from lib.db import client, ensure_indexes
from routers import auth as auth_router
from routers import generate as generate_router
from routers import maps as maps_router

LOCAL_MODE = os.environ.get("ORIMAP_LOCAL") == "1"


# Startup runs before the yield, shutdown after it. Add your own setup/teardown here.
@asynccontextmanager
async def lifespan(app: FastAPI):
    if LOCAL_MODE:
        # Idempotent: creates the demo account + sample map on first run only.
        from seed import main as _seed_main

        await _seed_main()
    app.state.index_task = asyncio.create_task(ensure_indexes())  # background: a big index build must not block boot
    gen_task = None
    if LOCAL_MODE:
        # v1.6: write finished generation jobs into their map documents
        # (base image + settings sync) on this loop. Local mode only —
        # the online deployment has no bundled engine.
        from lib.genjobs import registration_watcher

        gen_task = asyncio.create_task(registration_watcher())
    yield
    app.state.index_task.cancel()  # stop a build still running before its client closes
    with suppress(asyncio.CancelledError):
        await app.state.index_task
    if gen_task is not None:
        gen_task.cancel()
        with suppress(asyncio.CancelledError):
            await gen_task
    client.close()


# Create the main app without a prefix
app = FastAPI(lifespan=lifespan)

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")


@api_router.get("/")
async def root():
    return {"message": "Orienteering map studio API"}


api_router.include_router(auth_router.router)
api_router.include_router(maps_router.router)
api_router.include_router(generate_router.router)
if LOCAL_MODE:
    # Field photos (v1.7): the byte endpoints store files under the
    # local data dir — a local-edition capability with no online
    # equivalent, so the router simply does not exist online (404).
    from routers import photos as photos_router

    api_router.include_router(photos_router.router)

    # Survey-package hand-off (v1.16, 发送实勘文件): serves the
    # assembled package at a token URL the phone browser opens —
    # likewise a local-edition-only capability.
    from routers import surveysend as surveysend_router

    api_router.include_router(surveysend_router.router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Include the router in the main app — keep this last
app.include_router(api_router)

# Local single-process mode: serve the prebuilt frontend from the same
# origin (the SPA calls relative /api, so one port serves everything).
# Registered after the API routes; anything under /api that matched no
# route still 404s instead of falling back to the SPA shell.
if LOCAL_MODE:
    from fastapi import HTTPException
    from fastapi.responses import FileResponse

    _dist_candidates = [
        Path(os.environ["ORIMAP_FRONTEND_DIST"])
        if os.environ.get("ORIMAP_FRONTEND_DIST")
        else None,
        ROOT_DIR.parent / "frontend" / "dist",  # repo layout (dev)
        ROOT_DIR.parent / "frontend-dist",  # local package layout
        ROOT_DIR / "frontend-dist",
    ]
    _dist = next(
        (p for p in _dist_candidates if p is not None and (p / "index.html").is_file()),
        None,
    )
    if _dist is not None:
        _dist_root = _dist.resolve()

        @app.get("/{full_path:path}", include_in_schema=False)
        async def _spa_fallback(full_path: str):
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404)
            target = (_dist_root / full_path).resolve()
            if full_path and target.is_file() and target.is_relative_to(_dist_root):
                return FileResponse(target)
            return FileResponse(_dist_root / "index.html")
