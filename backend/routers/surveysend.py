"""Survey-package hand-off endpoints (local edition, 发送实勘文件).

Registered only when ORIMAP_LOCAL=1 (see server.py): the flow is a
PC → phone hand-off on the user's own LAN / tailnet, which the
hosted deployment has no equivalent of.

Flow: station 2 assembles the survey package in the browser (base
image + geo anchor + stored survey items + symbol palette, the
exact format the field-survey phone app imports) and POSTs it here.
The backend holds it under the install's FIXED survey-send token
and answers with the address the phone browser should open — the
machine's Tailscale address (100.64.0.0/10) when one is present,
else its first LAN address, never localhost. The phone GETs the
package URL (no session auth: the token IS the capability, and a
phone browser that was just told to "log in if asked" may not have
the editor session yet); that fetch flips the entry to fetched,
which the editor's dialog polls through the status endpoint.

v1.17 fixed address: v1.16 minted a random token per send, and the
user's real-device test failed on exactly that friction — he
re-clicked 发送， got a second token, and the phone still held the
first address. There is now ONE token per editor install: minted
once, stored in the data dir (survey_send.json), reused across
sends and restarts, so the address (and the QR code the dialog
shows for it) never changes. Each POST simply replaces the pending
package under the fixed token and resets fetched — latest send
wins. The pending package itself stays in memory and dies with the
process, as before.
"""

import json
import os
import secrets
import socket
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from lib.auth import get_current_user
from routers.maps import _owned

router = APIRouter(tags=["survey-send"])

# The single pending hand-off, under the fixed token:
# {"package": dict, "fetched": bool, "map_id": str} or None.
_pending: dict | None = None


def _data_dir() -> Path:
    """Same data dir the local store uses (lib/db.py)."""
    return Path(
        os.environ.get(
            "ORIMAP_DATA_DIR", Path(__file__).resolve().parent.parent / "data"
        )
    )


def _fixed_token() -> str:
    """The install's one survey-send token: read from
    data/survey_send.json, minted and stored on first use. Falls
    back to a process-lifetime token if the file cannot be
    written (the address then still stays fixed for the session)."""
    global _token_cache
    if _token_cache:
        return _token_cache
    path = _data_dir() / "survey_send.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        token = saved.get("token")
        if isinstance(token, str) and len(token) >= 16:
            _token_cache = token
            return token
    except (OSError, ValueError, AttributeError):
        pass
    token = secrets.token_urlsafe(24)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"token": token}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
    except OSError:
        pass
    _token_cache = token
    return token


_token_cache: str | None = None


class SurveySendIn(BaseModel):
    package: dict = Field(...)


def _candidate_ipv4s() -> list[str]:
    """This machine's non-loopback IPv4 addresses, best first."""
    ips: list[str] = []

    def _add(ip: str) -> None:
        if ip and not ip.startswith("127.") and ip not in ips:
            ips.append(ip)

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            _add(info[4][0])
    except OSError:
        pass
    try:
        # The address this machine would use to reach the internet —
        # on a typical home PC that is the LAN address.
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("8.8.8.8", 80))
            _add(probe.getsockname()[0])
        finally:
            probe.close()
    except OSError:
        pass
    return ips


def _pick_address() -> tuple[str, list[str]]:
    """(chosen, all candidates): a Tailscale CGNAT address
    (100.64.0.0/10) wins — it is the address the phone can always
    reach, on any network."""
    cands = _candidate_ipv4s()
    for ip in cands:
        try:
            first, second = (int(p) for p in ip.split(".")[:2])
        except ValueError:
            continue
        if first == 100 and 64 <= second <= 127:
            return ip, cands
    return (cands[0] if cands else ""), cands


@router.post("/maps/{map_id}/survey-send")
async def create_survey_send(
    map_id: str,
    body: SurveySendIn,
    user: dict = Depends(get_current_user),
):
    global _pending
    await _owned(map_id, user)
    token = _fixed_token()
    _pending = {"package": body.package, "fetched": False, "map_id": map_id}
    port = os.environ.get("PORT", "25117")
    host, cands = _pick_address()
    path = f"/api/survey-send/{token}"
    return {
        "token": token,
        "address": f"http://{host}:{port}{path}" if host else path,
        "candidates": [f"http://{ip}:{port}{path}" for ip in cands],
    }


@router.get("/survey-send/{token}")
async def fetch_survey_package(token: str):
    if token != _fixed_token() or _pending is None:
        raise HTTPException(status_code=404, detail="实勘包不存在或已过期，请在编辑器里重新发送")
    _pending["fetched"] = True
    return JSONResponse(
        content=_pending["package"],
        headers={
            "Content-Disposition": 'attachment; filename="survey.surveypkg.json"',
        },
    )


@router.get("/survey-send/{token}/status")
async def survey_send_status(token: str):
    if token != _fixed_token() or _pending is None:
        raise HTTPException(status_code=404, detail="发送记录不存在或已过期")
    return {"fetched": bool(_pending["fetched"])}
