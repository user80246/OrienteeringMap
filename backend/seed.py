"""Idempotent seed: demo account only. Run: cd /app/backend && python seed.py

Local v1.24: the sample map （示例 · 镜湖公园短距离） is no longer
seeded — Lijian asked for it gone, so a fresh install starts with an
empty map list. create_sample_map() stays in routers/maps.py as the
documented geometry source for the landing-page preview mirror
(frontend/src/lib/sample.ts); it is simply never called at seed time.
"""

import asyncio

from lib.auth import hash_password
from lib.db import db, ensure_indexes
from models.maps import new_id, utcnow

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
    print(f"seeded {DEMO_EMAIL} / {DEMO_PASSWORD}")


if __name__ == "__main__":
    asyncio.run(main())
