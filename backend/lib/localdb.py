"""Local file-backed stand-in for the Motor database handle.

Used only when ORIMAP_LOCAL=1 (see lib/db.py); the Mongo path never
imports this module. Implements exactly the surface the app code uses:

    users/sessions/maps collections with
    find_one(filter, projection?) · find(filter, projection?).sort().to_list()
    insert_one · update_one({"$set": ...}) · delete_one · count_documents
    create_indexes (no-op; lib.db.ensure_indexes is itself a no-op locally)

Storage: one JSON file per collection in the data dir, documents kept
in memory and written through on every mutation (atomic tmp + rename),
so data survives restarts and a backup is just a copy of the data dir.
datetime values are tagged in JSON and decode back to datetimes, so
session-expiry comparisons behave exactly as with Mongo.
"""

import copy
import json
import os
import uuid
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

_DT = "__orimap_dt__"
_DATE = "__orimap_date__"


def _encode(value):
    if isinstance(value, datetime):
        return {_DT: value.isoformat()}
    if isinstance(value, date):
        return {_DATE: value.isoformat()}
    if isinstance(value, dict):
        return {k: _encode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_encode(v) for v in value]
    return value


def _decode(value):
    if isinstance(value, dict):
        if set(value) == {_DT}:
            return datetime.fromisoformat(value[_DT])
        if set(value) == {_DATE}:
            return date.fromisoformat(value[_DATE])
        return {k: _decode(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_decode(v) for v in value]
    return value


def _matches(doc: dict, filter: dict) -> bool:
    return all(doc.get(key) == val for key, val in (filter or {}).items())


def _project(doc: dict, projection: dict | None) -> dict:
    doc = copy.deepcopy(doc)
    if not projection:
        return doc
    included = {k for k, v in projection.items() if v}
    excluded = {k for k, v in projection.items() if not v}
    if included:
        keep = included | ({"_id"} if "_id" not in excluded else set())
        doc = {k: v for k, v in doc.items() if k in keep}
    for key in excluded:
        doc.pop(key, None)
    return doc


class LocalCursor:
    def __init__(self, docs: list[dict]):
        self._docs = docs

    def sort(self, key: str, direction: int = 1) -> "LocalCursor":
        self._docs.sort(key=lambda d: (d.get(key) is None, d.get(key)), reverse=direction < 0)
        return self

    async def to_list(self, length: int | None = None) -> list[dict]:
        return self._docs if length is None else self._docs[:length]


class LocalCollection:
    def __init__(self, db: "LocalDB", name: str):
        self._db = db
        self._name = name

    @property
    def _docs(self) -> list[dict]:
        return self._db._load(self._name)

    async def find_one(self, filter: dict, projection: dict | None = None) -> dict | None:
        for doc in self._docs:
            if _matches(doc, filter):
                return _project(doc, projection)
        return None

    def find(self, filter: dict | None = None, projection: dict | None = None) -> LocalCursor:
        return LocalCursor(
            [_project(d, projection) for d in self._docs if _matches(d, filter or {})]
        )

    async def insert_one(self, doc: dict):
        stored = copy.deepcopy(doc)
        if "_id" not in stored:
            stored["_id"] = uuid.uuid4().hex
        doc["_id"] = stored["_id"]  # pymongo parity: the caller's dict gains _id
        self._docs.append(stored)
        self._db._flush(self._name)
        return SimpleNamespace(inserted_id=stored["_id"])

    async def update_one(self, filter: dict, update: dict):
        for doc in self._docs:
            if _matches(doc, filter):
                for key, val in (update.get("$set") or {}).items():
                    doc[key] = copy.deepcopy(val)
                self._db._flush(self._name)
                return SimpleNamespace(matched_count=1, modified_count=1)
        return SimpleNamespace(matched_count=0, modified_count=0)

    async def delete_one(self, filter: dict):
        docs = self._docs
        for i, doc in enumerate(docs):
            if _matches(doc, filter):
                del docs[i]
                self._db._flush(self._name)
                return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)

    async def count_documents(self, filter: dict) -> int:
        return sum(1 for d in self._docs if _matches(d, filter))

    async def create_indexes(self, models) -> list:  # pragma: no cover - parity stub
        return []


class LocalDB:
    """Attribute/item access to collections, mirroring Motor's database."""

    def __init__(self, data_dir: Path):
        self._dir = Path(data_dir)
        self._store: dict[str, list[dict]] = {}
        self._loaded: set[str] = set()

    def __getitem__(self, name: str) -> LocalCollection:
        return LocalCollection(self, name)

    def __getattr__(self, name: str) -> LocalCollection:
        if name.startswith("_"):
            raise AttributeError(name)
        return LocalCollection(self, name)

    def _path(self, name: str) -> Path:
        return self._dir / f"{name}.json"

    def _load(self, name: str) -> list[dict]:
        if name not in self._loaded:
            path = self._path(name)
            docs = []
            if path.is_file():
                docs = _decode(json.loads(path.read_text(encoding="utf-8")))
            self._store[name] = docs
            self._loaded.add(name)
        return self._store[name]

    def _flush(self, name: str) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._path(name)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(_encode(self._store[name]), ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)

    def flush_all(self) -> None:
        for name in list(self._loaded):
            self._flush(name)


class LocalClient:
    """Drop-in for AsyncIOMotorClient in server.py's lifespan (close only)."""

    def __init__(self, db: LocalDB):
        self._db = db

    def close(self) -> None:
        self._db.flush_all()
