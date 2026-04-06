from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/llm-providers", tags=["LLM Providers"])

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
LLM_KEYS_DIR = DATA_DIR / "llm_keys"
LLM_KEYS_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_ORG = "default"

AVAILABLE_PROVIDERS: List[Dict[str, Any]] = [
    {
        "id": "openai",
        "name": "OpenAI",
        "models": ["gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini"],
        "default_model": "gpt-4o-mini",
        "api_style": "openai",
        "icon": "🤖",
        "docs_url": "https://platform.openai.com/docs",
    },
    {
        "id": "anthropic",
        "name": "Anthropic",
        "models": ["claude-3-5-sonnet-20241022", "claude-3-5-haiku-20241022"],
        "default_model": "claude-3-5-sonnet-20241022",
        "api_style": "anthropic",
        "icon": "🧠",
        "docs_url": "https://docs.anthropic.com",
    },
    {
        "id": "google",
        "name": "Google AI",
        "models": ["gemini-1.5-flash", "gemini-1.5-pro", "gemini-2.0-flash-exp"],
        "default_model": "gemini-1.5-flash",
        "api_style": "google",
        "icon": "🌐",
        "docs_url": "https://ai.google.dev/docs",
    },
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "default_model": "deepseek-chat",
        "api_style": "openai",
        "icon": "🔍",
        "docs_url": "https://platform.deepseek.com/docs",
    },
    {
        "id": "groq",
        "name": "Groq",
        "models": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "mixtral-8x7b-32768"],
        "default_model": "llama-3.3-70b-versatile",
        "api_style": "openai",
        "icon": "⚡",
        "docs_url": "https://console.groq.com/docs",
    },
    {
        "id": "mistral",
        "name": "Mistral AI",
        "models": ["mistral-large-latest", "mistral-small-latest"],
        "default_model": "mistral-large-latest",
        "api_style": "openai",
        "icon": "🌪️",
        "docs_url": "https://docs.mistral.ai",
    },
]


class StoreKeyRequest(BaseModel):
    api_key: str = Field(..., min_length=4)
    should_validate: bool = Field(default=False, alias="validate")


def get_provider(provider_id: str) -> Optional[Dict[str, Any]]:
    return next((provider for provider in AVAILABLE_PROVIDERS if provider["id"] == provider_id), None)


def keys_file(org_id: str = DEFAULT_ORG) -> Path:
    return LLM_KEYS_DIR / f"{org_id}.json"


def load_keys(org_id: str = DEFAULT_ORG) -> Dict[str, Any]:
    path = keys_file(org_id)
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"providers": {}, "default_provider": None}


def save_keys(data: Dict[str, Any], org_id: str = DEFAULT_ORG) -> None:
    keys_file(org_id).write_text(json.dumps(data, indent=2), encoding="utf-8")


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def mask_key(key: str) -> str:
    if len(key) <= 8:
        return "***"
    return f"{key[:4]}...{key[-4:]}"


def get_provider_key(provider_id: str, org_id: str = DEFAULT_ORG) -> Optional[str]:
    data = load_keys(org_id)
    provider = data.get("providers", {}).get(provider_id)
    if not provider:
      return None
    return provider.get("key")


def get_default_provider(org_id: str = DEFAULT_ORG) -> Optional[Dict[str, Any]]:
    data = load_keys(org_id)
    provider_id = data.get("default_provider")
    if not provider_id:
        return None
    provider = get_provider(provider_id)
    if not provider:
        return None
    return provider


@router.get("/")
async def list_providers() -> List[Dict[str, Any]]:
    return AVAILABLE_PROVIDERS


@router.get("/org/{org_id}/available")
async def get_available_providers(org_id: str) -> Dict[str, Dict[str, Any]]:
    data = load_keys(org_id)
    configured = data.get("providers", {})
    default_provider = data.get("default_provider")

    return {
        provider["id"]: {
            **provider,
            "has_org_key": provider["id"] in configured,
            "is_default": provider["id"] == default_provider,
            "available": provider["id"] in configured,
            "last_validated": configured.get(provider["id"], {}).get("last_validated"),
        }
        for provider in AVAILABLE_PROVIDERS
    }


@router.post("/org/{org_id}/{provider_id}")
async def store_provider_key(org_id: str, provider_id: str, request: StoreKeyRequest) -> Dict[str, Any]:
    provider = get_provider(provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail=f"Unknown provider: {provider_id}")

    data = load_keys(org_id)
    data.setdefault("providers", {})[provider_id] = {
        "key_hash": hash_key(request.api_key),
        "key_masked": mask_key(request.api_key),
        "key": request.api_key,
        "is_validated": False,
        "last_validated": None,
        "configured_at": datetime.now().isoformat(),
    }

    if not data.get("default_provider"):
        data["default_provider"] = provider_id

    save_keys(data, org_id)
    return {"success": True, "provider": provider_id, "message": "API key stored"}
