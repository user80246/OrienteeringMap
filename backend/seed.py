"""Idempotent seed: demo account with sample maps. Run: cd /app/backend && python seed.py"""

import asyncio

from lib.auth import hash_password
from lib.db import db, ensure_indexes
from models.maps import new_id, utcnow
from routers.maps import create_sample_map

DEMO_EMAIL = "demo@omap.cn"
DEMO_PASSWORD = "demo1234"


async def main() -> None:
    await ensure_indexes()
    user = await db.users.find_one({"email": DEMO_EMAIL})
    if not user:
        user = {
            "id": new_id(),
            "email": DEMO_EMAIL,
            "name": "演示用户",
            "password_hash": hash_password(DEMO_PASSWORD),
            "created_at": utcnow(),
        }
        await db.users.insert_one(user)
    if await db.maps.count_documents({"owner_id": user["id"]}) == 0:
        await create_sample_map(user["id"])
    print(f"seeded {DEMO_EMAIL} / {DEMO_PASSWORD}")


if __name__ == "__main__":
    asyncio.run(main())
