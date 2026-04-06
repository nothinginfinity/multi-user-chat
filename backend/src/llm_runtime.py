from __future__ import annotations

import json
from typing import List, Optional
from urllib import error, request

from src.llm_providers import get_provider_key
from src.mobile_rooms.models import MobileRoom, MobileRoomMessage


OPENAI_COMPAT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "mistral": "https://api.mistral.ai/v1",
}

DEFAULT_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "User-Agent": "multi-user-chat/0.1",
}


def _system_prompt(room: MobileRoom) -> str:
    return (
        "You are the primary assistant in a shared multi-user chat room. "
        "Reply clearly and briefly. Track the room topic, help both humans, "
        "and avoid roleplay unless they ask for it. "
        f"Room topic: {room.topic}"
    )


def _conversation_messages(room: MobileRoom, timeline: List[MobileRoomMessage]) -> List[dict]:
    messages = [{"role": "system", "content": _system_prompt(room)}]
    for entry in timeline[-12:]:
        role = "assistant" if entry.participant_id in room.pinned_agent_ids else "user"
        messages.append({
            "role": role,
            "content": f"{entry.participant_name}: {entry.body}" if role == "user" else entry.body,
        })
    return messages


def _openai_compatible_completion(provider: str, model: str, api_key: str, messages: List[dict]) -> str:
    payload = json.dumps({
        "model": model,
        "messages": messages,
        "temperature": 0.7,
        "max_tokens": 400,
    }).encode("utf-8")

    req = request.Request(
        f"{OPENAI_COMPAT_BASE_URLS[provider]}/chat/completions",
        data=payload,
        headers={
            **DEFAULT_HEADERS,
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    with request.urlopen(req, timeout=45) as response:
        body = json.loads(response.read().decode("utf-8"))
    return body["choices"][0]["message"]["content"].strip()


def _anthropic_completion(model: str, api_key: str, messages: List[dict]) -> str:
    anthropic_messages = [message for message in messages if message["role"] != "system"]
    system = next((message["content"] for message in messages if message["role"] == "system"), "")
    payload = json.dumps({
        "model": model,
        "system": system,
        "messages": anthropic_messages,
        "max_tokens": 400,
    }).encode("utf-8")

    req = request.Request(
        "https://api.anthropic.com/v1/messages",
        data=payload,
        headers={
            **DEFAULT_HEADERS,
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )

    with request.urlopen(req, timeout=45) as response:
        body = json.loads(response.read().decode("utf-8"))
    parts = body.get("content", [])
    text = "".join(part.get("text", "") for part in parts if part.get("type") == "text")
    return text.strip()


def generate_room_reply(room: MobileRoom, timeline: List[MobileRoomMessage]) -> Optional[str]:
    provider = room.llm_provider
    model = room.llm_model
    if not provider or not model:
        return None

    api_key = get_provider_key(provider)
    if not api_key:
        return None

    messages = _conversation_messages(room, timeline)

    try:
        if provider in OPENAI_COMPAT_BASE_URLS:
            return _openai_compatible_completion(provider, model, api_key, messages)
        if provider == "anthropic":
            return _anthropic_completion(model, api_key, messages)
        return f"{room.participants[0].display_name}, provider {provider} is configured but not implemented in this standalone repo yet."
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        return f"Provider error from {provider}: {detail[:240]}"
    except Exception as exc:
        return f"Provider error from {provider}: {str(exc)[:240]}"
