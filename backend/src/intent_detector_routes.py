"""Intent Detector — Debug / Admin Routes

Optional read-only REST endpoints for inspecting saved customer profiles.
Mount with:  app.include_router(intent_detector_router, prefix="/api/v1")

Endpoints:
  GET  /intent/profiles/{room_id}/{customer_token}   — get a single profile
  GET  /intent/profiles/{room_id}                    — list all profiles in a room
  DELETE /intent/profiles/{room_id}/{customer_token} — delete a profile (admin)

All endpoints require the X-Admin-Token header matching ADMIN_TOKEN env var.
If ADMIN_TOKEN is not set, endpoints return 501.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Header, HTTPException

from src.intent_detector import _PROFILES_DIR, get_profile

router = APIRouter(prefix="/intent", tags=["intent-detector"])

_ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")


def _require_admin(x_admin_token: str | None) -> None:
    if not _ADMIN_TOKEN:
        raise HTTPException(status_code=501, detail="Admin token not configured")
    if x_admin_token != _ADMIN_TOKEN:
        raise HTTPException(status_code=403, detail="Forbidden")


@router.get("/profiles/{room_id}/{customer_token}")
async def get_customer_profile(
    room_id: str,
    customer_token: str,
    x_admin_token: str | None = Header(default=None),
) -> dict[str, Any]:
    """Return the saved customer profile for a room + token pair."""
    _require_admin(x_admin_token)
    profile = get_profile(room_id, customer_token)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile


@router.get("/profiles/{room_id}")
async def list_room_profiles(
    room_id: str,
    x_admin_token: str | None = Header(default=None),
) -> dict[str, Any]:
    """List all customer profiles saved for a given room."""
    _require_admin(x_admin_token)
    safe_room = re.sub(r"[^\w-]", "_", room_id)
    profiles = []
    for path in _PROFILES_DIR.glob(f"{safe_room}__*.json"):
        try:
            import json
            profiles.append(json.loads(path.read_text()))
        except Exception:
            pass
    return {"room_id": room_id, "count": len(profiles), "profiles": profiles}


@router.delete("/profiles/{room_id}/{customer_token}")
async def delete_customer_profile(
    room_id: str,
    customer_token: str,
    x_admin_token: str | None = Header(default=None),
) -> dict[str, str]:
    """Delete a saved profile (admin only)."""
    _require_admin(x_admin_token)
    import re
    safe_room  = re.sub(r"[^\w-]", "_", room_id)
    safe_token = re.sub(r"[^\w-]", "_", customer_token)
    path = _PROFILES_DIR / f"{safe_room}__{safe_token}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Profile not found")
    path.unlink()
    return {"status": "deleted", "room_id": room_id, "customer_token": customer_token}
