"""SEC Company Facts snapshots for the historical six-bank workspace."""
from __future__ import annotations

import asyncio
import json
import os
import re
import tempfile
from functools import lru_cache
from pathlib import Path
from weakref import WeakKeyDictionary

from fastapi import HTTPException
from corpus_mode import require_live

ROOT = Path(__file__).resolve().parent
_locks = WeakKeyDictionary()


def cik_code(cik):
    if not re.fullmatch(r"[0-9]{1,10}", str(cik)) or int(cik) == 0:
        raise ValueError("Invalid CIK")
    return f"{int(cik):010d}"


def _check(cik, data):
    if (not isinstance(data, dict) or cik_code(data.get("cik")) != cik_code(cik)
            or not isinstance(data.get("facts"), dict)
            or not isinstance(data["facts"].get("us-gaap"), dict) or not data["facts"]["us-gaap"]):
        raise ValueError("SEC Company Facts identity or taxonomy mismatch")


@lru_cache(maxsize=3)
def _read(path, cik, mtime, size):
    with path.open(encoding="utf-8-sig") as stream:
        data = json.load(stream)
    _check(cik, data)
    return data


def read_cache(cik, root=None):
    """Return a shared read-only snapshot, or None when the file is absent."""
    code = cik_code(cik)
    path = (root or ROOT) / ".cache" / "sec_companyfacts" / f"CIK{code}.json"
    try:
        stamp = path.stat()
    except FileNotFoundError:
        return None
    return _read(path, code, stamp.st_mtime_ns, stamp.st_size)


def write_cache(cik, data, root=None):
    _check(cik, data)
    directory = (root or ROOT) / ".cache" / "sec_companyfacts"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"CIK{cik_code(cik)}.json"
    with tempfile.NamedTemporaryFile(dir=directory, delete=False, mode="w", encoding="utf-8") as stream:
        tmp = Path(stream.name)
    try:
        with tmp.open("w", encoding="utf-8") as stream:
            json.dump(data, stream, separators=(",", ":"))
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


async def load_facts(client, cik):
    code = cik_code(cik)
    cached = await asyncio.to_thread(read_cache, code)
    if cached is not None:
        return cached
    require_live()
    # Serialize cold downloads in the API process and recheck after waiting.
    lock = _locks.setdefault(asyncio.get_running_loop(), asyncio.Lock())
    async with lock:
        cached = await asyncio.to_thread(read_cache, code)
        if cached is not None:
            return cached
        agent = os.getenv("SEC_USER_AGENT", "").strip()
        if not agent or "example.com" in agent.lower():
            raise HTTPException(503, detail="SEC_USER_AGENT requis pour les données absentes du cache.")
        await asyncio.sleep(0.25)
        response = await client.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{code}.json",
                                    headers={"User-Agent": agent})
        response.raise_for_status()
        data = response.json()
        await asyncio.to_thread(write_cache, code, data)
        return data
