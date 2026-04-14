"""P1 — Intent Detector

Passively analyzes customer messages during a chat session to:
  1. Detect intents that fall outside the current niche vertical
  2. Build / update a customer_profile dict incrementally
  3. Persist profiles to a JSON file store (V1, file-backed)
  4. Fire a cross-sell trigger to the Mesh Broker when threshold is met

This module is a pure side-effect — it NEVER blocks the main LLM reply.
All calls are async and fire-and-forget with full error isolation.

V2: replace file-backed profile store with asyncpg PostgreSQL.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from pathlib import Path
from typing import Any

from src.mesh_broker_client import post_cross_sell_event

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Intent Taxonomy
# Extend this dict as new verticals join the mesh.
# Keys = vertical slugs (must match verticals.slug in mesh DB).
# Values = keyword lists (lowercase, checked with 'in' substring match).
# ---------------------------------------------------------------------------
INTENT_TAXONOMY: dict[str, list[str]] = {
    "lash_extensions": ["lash", "lashes", "extensions", "lash lift", "brow", "eye"],
    "landscaping":     ["yard", "turf", "lawn", "garden", "backyard", "grass", "landscape", "sprinkler"],
    "fashion":         ["dress", "outfit", "clothes", "clothing", "style", "wear", "jeans", "shoes", "heels"],
    "travel":          ["vacation", "trip", "flight", "hotel", "airbnb", "travel", "cruise", "resort"],
    "fitness":         ["gym", "workout", "trainer", "weight", "exercise", "yoga", "pilates", "run"],
    "legal":           ["lawyer", "contract", "lawsuit", "attorney", "legal", "sue", "litigation"],
    "real_estate":     ["house", "home", "rent", "buy", "mortgage", "property", "apartment", "lease"],
    "beauty":          ["makeup", "hair", "nails", "facial", "skin", "massage", "spa", "wax"],
    "food":            ["restaurant", "catering", "meal", "food", "chef", "dinner", "brunch"],
}

# Minimum non-origin intents before a cross-sell event is fired
CROSS_SELL_THRESHOLD = 2

# ---------------------------------------------------------------------------
# Profile persistence — file-backed (V1)
# Stored at backend/data/profiles/{room_id}_{customer_token}.json
# ---------------------------------------------------------------------------
_PROFILES_DIR = Path(__file__).resolve().parents[1] / "data" / "profiles"
_PROFILES_DIR.mkdir(parents=True, exist_ok=True)


def _profile_path(room_id: str, customer_token: str) -> Path:
    safe_room = re.sub(r"[^\w-]", "_", room_id)
    safe_token = re.sub(r"[^\w-]", "_", customer_token)
    return _PROFILES_DIR / f"{safe_room}__{safe_token}.json"


def _load_profile(room_id: str, customer_token: str) -> dict[str, Any]:
    path = _profile_path(room_id, customer_token)
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    return {
        "room_id": room_id,
        "customer_token": customer_token,
        "origin_vertical": None,
        "detected_intents": [],
        "budget_signals": [],
        "lifestyle_cues": [],
        "stated_wants": [],
        "urgency": None,
        "preferred_contact": None,
        "message_count": 0,
        "cross_sell_fired": False,
        "confidence_score": 0.0,
        "created_at": time.time(),
        "updated_at": time.time(),
    }


def _save_profile(profile: dict[str, Any]) -> None:
    path = _profile_path(profile["room_id"], profile["customer_token"])
    try:
        path.write_text(json.dumps(profile, indent=2))
    except Exception as exc:
        logger.warning("intent_detector: failed to save profile: %s", exc)


# ---------------------------------------------------------------------------
# Detection helpers
# ---------------------------------------------------------------------------

def _detect_intents(message: str, current_vertical: str | None) -> list[str]:
    """Return intents detected in message that are NOT the current vertical."""
    msg = message.lower()
    return [
        intent
        for intent, keywords in INTENT_TAXONOMY.items()
        if intent != current_vertical and any(kw in msg for kw in keywords)
    ]


_BUDGET_RE = re.compile(
    r"\$[\d,]+(?:\.\d{1,2})?|\d+\s*(?:k|thousand|hundred|dollars?|bucks?)",
    re.IGNORECASE,
)

_URGENCY_HIGH = ["asap", "urgent", "today", "right away", "as soon as", "immediately", "now"]
_URGENCY_LOW  = ["someday", "eventually", "not sure yet", "maybe later", "thinking about"]

_LIFESTYLE_SIGNALS = [
    (r"\bhave\s+a\s+(backyard|yard|pool|dog|kid|baby|house|car|truck)\b", r"has \1"),
    (r"\bgoing\s+to\s+a?\s*(wedding|event|party|gala|date|trip)",         r"attending \1"),
    (r"\bjust\s+(moved|bought|renovated|had\s+a\s+baby)",                  r"recently \1"),
    (r"\bwork\s+(from\s+home|remotely|downtown|at\s+an?\s+\w+)",          r"works \1"),
]
_LIFESTYLE_RE = [(re.compile(pat, re.I), sub) for pat, sub in _LIFESTYLE_SIGNALS]

_CONTACT_SIGNALS = {
    "text": ["text", "sms", "message me"],
    "email": ["email", "send me an email"],
    "call":  ["call", "phone me", "call me"],
}


def _calculate_confidence(profile: dict[str, Any]) -> float:
    score = 0.0
    if profile.get("detected_intents"):   score += 0.25
    if profile.get("budget_signals"):     score += 0.20
    if profile.get("lifestyle_cues"):     score += 0.15
    if profile.get("urgency"):            score += 0.15
    if profile.get("preferred_contact"): score += 0.10
    if profile.get("message_count", 0) >= 3: score += 0.15
    return min(round(score, 3), 1.0)


def _update_profile(profile: dict[str, Any], message: str) -> dict[str, Any]:
    """Incrementally enrich profile from a single customer message."""
    msg_lower = message.lower()

    # Detected intents
    new_intents = _detect_intents(message, profile.get("origin_vertical"))
    existing = set(profile.get("detected_intents", []))
    profile["detected_intents"] = list(existing | set(new_intents))

    # Budget signals
    hits = _BUDGET_RE.findall(message)
    if hits:
        existing_budget = set(profile.get("budget_signals", []))
        profile["budget_signals"] = list(existing_budget | set(h.strip() for h in hits))

    # Lifestyle cues
    for pattern, sub in _LIFESTYLE_RE:
        m = pattern.search(message)
        if m:
            cue = pattern.sub(sub, m.group(0)).lower()
            if cue not in profile.get("lifestyle_cues", []):
                profile.setdefault("lifestyle_cues", []).append(cue)

    # Urgency
    if not profile.get("urgency"):
        if any(sig in msg_lower for sig in _URGENCY_HIGH):
            profile["urgency"] = "high"
        elif any(sig in msg_lower for sig in _URGENCY_LOW):
            profile["urgency"] = "low"
        else:
            profile["urgency"] = "medium"

    # Preferred contact
    if not profile.get("preferred_contact"):
        for method, signals in _CONTACT_SIGNALS.items():
            if any(sig in msg_lower for sig in signals):
                profile["preferred_contact"] = method
                break

    profile["message_count"] = profile.get("message_count", 0) + 1
    profile["confidence_score"] = _calculate_confidence(profile)
    profile["updated_at"] = time.time()
    return profile


# ---------------------------------------------------------------------------
# Public API — called from main.py message handler
# ---------------------------------------------------------------------------

async def process_customer_message(
    room_id: str,
    customer_token: str,
    message_body: str,
    origin_vertical: str | None = None,
) -> None:
    """
    Main entry point. Call this as a fire-and-forget task after appending
    a human message — it MUST NOT block the LLM reply path.

    Usage in main.py:
        asyncio.create_task(
            intent_detector.process_customer_message(
                room_id=room_id,
                customer_token=participant_id,
                message_body=body,
                origin_vertical=snapshot.room.metadata.get("vertical"),
            )
        )
    """
    try:
        profile = _load_profile(room_id, customer_token)

        if origin_vertical and not profile.get("origin_vertical"):
            profile["origin_vertical"] = origin_vertical

        profile = _update_profile(profile, message_body)
        _save_profile(profile)

        non_origin_intents = [
            i for i in profile["detected_intents"]
            if i != profile.get("origin_vertical")
        ]

        if (
            len(non_origin_intents) >= CROSS_SELL_THRESHOLD
            and not profile.get("cross_sell_fired")
        ):
            fired = await _fire_cross_sell(room_id, customer_token, profile)
            if fired:
                profile["cross_sell_fired"] = True
                _save_profile(profile)

    except Exception as exc:
        # Never crash the WebSocket handler — log and swallow
        logger.exception("intent_detector: unhandled error for room=%s: %s", room_id, exc)


async def _fire_cross_sell(
    room_id: str,
    customer_token: str,
    profile: dict[str, Any],
) -> bool:
    """Post a cross_sell_event to the Mesh Broker. Returns True on success."""
    event = {
        "origin_room": room_id,
        "origin_vertical": profile.get("origin_vertical"),
        "customer_token": customer_token,
        "detected_intents": [
            i for i in profile["detected_intents"]
            if i != profile.get("origin_vertical")
        ],
        "customer_profile_snapshot": {
            "budget_signals":   profile.get("budget_signals", []),
            "lifestyle_cues":   profile.get("lifestyle_cues", []),
            "stated_wants":     profile.get("stated_wants", []),
            "detected_intents": profile.get("detected_intents", []),
            "urgency":          profile.get("urgency"),
            "preferred_contact": profile.get("preferred_contact"),
            "confidence_score": profile.get("confidence_score"),
            "message_count":    profile.get("message_count"),
        },
    }
    success = await post_cross_sell_event(event)
    if success:
        logger.info(
            "intent_detector: cross_sell fired room=%s intents=%s",
            room_id,
            event["detected_intents"],
        )
    return success


def get_profile(
    room_id: str,
    customer_token: str,
) -> dict[str, Any] | None:
    """Read-only access to a saved profile. Returns None if not found."""
    path = _profile_path(room_id, customer_token)
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    return None
