"""Mesh Broker Client

Fire-and-forget HTTP client that posts cross_sell_events to the
Prax-Mesh Broker service (services/mesh-broker in the prax-mesh repo).

Configuration via environment variables:
  MESH_BROKER_URL   — base URL of the broker (default: disabled / no-op)
  MESH_BROKER_TOKEN — shared secret for broker auth (optional in V1)

If MESH_BROKER_URL is not set, all calls are no-ops so the chat rooms
work in standalone mode without a broker deployed.
"""
from __future__ import annotations

import logging
import os
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_BROKER_URL   = os.getenv("MESH_BROKER_URL", "").rstrip("/")
_BROKER_TOKEN = os.getenv("MESH_BROKER_TOKEN", "")
_TIMEOUT      = httpx.Timeout(5.0, connect=2.0)


async def post_cross_sell_event(event: dict[str, Any]) -> bool:
    """
    POST a cross_sell_event payload to the Mesh Broker.

    Returns True on HTTP 2xx, False on any error or if broker is not configured.
    Never raises — callers treat this as fire-and-forget.
    """
    if not _BROKER_URL:
        logger.debug("mesh_broker_client: MESH_BROKER_URL not set — skipping cross-sell post")
        return False

    url = f"{_BROKER_URL}/api/v1/events"
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if _BROKER_TOKEN:
        headers["Authorization"] = f"Bearer {_BROKER_TOKEN}"

    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.post(url, json=event, headers=headers)
            resp.raise_for_status()
            logger.info(
                "mesh_broker_client: event posted — status=%s event_id=%s",
                resp.status_code,
                resp.json().get("event_id"),
            )
            return True
    except httpx.HTTPStatusError as exc:
        logger.warning(
            "mesh_broker_client: broker returned error %s: %s",
            exc.response.status_code,
            exc.response.text[:200],
        )
    except httpx.RequestError as exc:
        logger.warning("mesh_broker_client: request failed: %s", exc)
    except Exception as exc:
        logger.exception("mesh_broker_client: unexpected error: %s", exc)

    return False


async def health_check() -> bool:
    """Ping the broker health endpoint. Used at startup to confirm connectivity."""
    if not _BROKER_URL:
        return False
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(2.0)) as client:
            resp = await client.get(f"{_BROKER_URL}/health")
            return resp.status_code == 200
    except Exception:
        return False
