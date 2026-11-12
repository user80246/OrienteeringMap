"""Shared DB handle — import `client`/`db` from here (server.py, routers, seed.py).

Two backends behind one surface:

- default: MongoDB via Motor (MONGO_URL / DB_NAME env) — the online
  deployment, unchanged.
- ORIMAP_LOCAL=1: local JSON-file store (lib/localdb.py) for the
  single-machine edition. No MongoDB needed; data lives in
  ORIMAP_DATA_DIR, or ./data beside backend/ when unset.
"""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

logger = logging.getLogger(__name__)

LOCAL_MODE = os.environ.get("ORIMAP_LOCAL") == "1"

if LOCAL_MODE:
    from lib.localdb import LocalClient, LocalDB

    _data_dir = Path(
        os.environ.get("ORIMAP_DATA_DIR", Path(__file__).parent.parent / "data")
    )
    db = LocalDB(_data_dir)
    client = LocalClient(db)

    async def ensure_indexes() -> None:
        return None  # the file store keeps no indexes; lookups scan in memory

else:
    from motor.motor_asyncio import AsyncIOMotorClient
    from pymongo import ASCENDING, DESCENDING, IndexModel

    mongo_url = os.environ["MONGO_URL"]
    client = AsyncIOMotorClient(mongo_url)
    db = client[os.environ["DB_NAME"]]

    # One entry per collection: every field a route filters, sorts, or dedupes on. Applied by ensure_indexes() at startup.
    INDEXES: dict[str, list[IndexModel]] = {
        "users": [
            IndexModel([("id", ASCENDING)], name="id", unique=True),
            IndexModel([("email", ASCENDING)], name="email", unique=True),
        ],
        "sessions": [
            IndexModel([("token", ASCENDING)], name="token", unique=True),
            IndexModel([("expires_at", ASCENDING)], name="expires_ttl", expireAfterSeconds=0),
        ],
        "maps": [
            IndexModel([("id", ASCENDING)], name="id", unique=True),
            IndexModel([("owner_id", ASCENDING), ("updated_at", DESCENDING)], name="owner_updated"),
        ],
    }

    async def ensure_indexes() -> None:
        for collection, models in INDEXES.items():
            for model in models:  # one at a time so a bad spec skips only itself
                try:
                    await db[collection].create_indexes([model])
                except Exception as exc:  # never block boot on an index; the log line names what to fix
                    logger.error("ensure_indexes(%s.%s): %s", collection, model.document["name"], exc)
