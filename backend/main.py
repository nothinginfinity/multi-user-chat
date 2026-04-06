from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware

from src.llm_runtime import generate_room_reply
from src.llm_providers import router as llm_providers_router
from src.mobile_rooms import mobile_room_service
from src.mobile_rooms.routes import router as mobile_rooms_router

app = FastAPI(
    title="multi-user-chat",
    description="Standalone mobile multi-user LLM room service",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(llm_providers_router, prefix="/api/v1")
app.include_router(mobile_rooms_router, prefix="/api/v1")


@app.get("/health")
async def health() -> Dict[str, str]:
    return {"status": "healthy"}


_room_websockets: Dict[str, Dict[str, WebSocket]] = {}


async def _broadcast_room_event(
    room_id: str,
    event: Dict[str, Any],
    exclude_participant_id: Optional[str] = None,
) -> None:
    room_sockets = _room_websockets.get(room_id, {})
    stale_participants: List[str] = []

    for participant_id, socket in room_sockets.items():
        if exclude_participant_id and participant_id == exclude_participant_id:
            continue
        try:
            await socket.send_json(event)
        except Exception:
            stale_participants.append(participant_id)

    for participant_id in stale_participants:
        room_sockets.pop(participant_id, None)


def _resolve_primary_agent_id(room_id: str) -> Optional[str]:
    snapshot = mobile_room_service.get_snapshot(room_id)
    if not snapshot:
        return None
    if snapshot.room.pinned_agent_ids:
        return snapshot.room.pinned_agent_ids[0]
    agent = next((entry for entry in snapshot.room.participants if entry.kind == "agent"), None)
    return agent.participant_id if agent else None


@app.websocket("/ws/mobile-rooms/{room_id}")
async def mobile_room_websocket(
    websocket: WebSocket,
    room_id: str,
    participant_token: str = Query(...),
) -> None:
    await websocket.accept()

    resolved = mobile_room_service.resolve_participant_token(participant_token, room_id=room_id)
    if not resolved:
        await websocket.send_json({"type": "error", "room_id": room_id, "payload": {"message": "Invalid participant token"}})
        await websocket.close(code=4003, reason="Invalid participant token")
        return

    room, participant = resolved
    room_id = room.room_id
    participant_id = participant.participant_id

    room_sockets = _room_websockets.setdefault(room_id, {})
    room_sockets[participant_id] = websocket
    participant = mobile_room_service.set_participant_online(room_id, participant_id, True) or participant
    snapshot = mobile_room_service.get_snapshot(room_id)
    timeline = mobile_room_service.get_timeline(room_id, after_seq=0)

    if not snapshot or not timeline:
        await websocket.send_json({"type": "error", "room_id": room_id, "payload": {"message": "Mobile room not found"}})
        await websocket.close(code=4004, reason="Mobile room not found")
        return

    try:
        await websocket.send_json({
            "type": "room.snapshot",
            "room": snapshot.room.model_dump(mode="json"),
            "timeline": [message.model_dump(mode="json") for message in timeline.messages],
            "latest_seq": timeline.latest_seq,
            "participant_id": participant_id,
        })

        await _broadcast_room_event(
            room_id,
            {
                "type": "participant.joined",
                "room_id": room_id,
                "payload": {
                    "participant": participant.model_dump(mode="json"),
                    "participants": [entry.model_dump(mode="json") for entry in snapshot.room.participants],
                },
            },
            exclude_participant_id=participant_id,
        )

        while True:
            data = await websocket.receive_json()
            event_type = data.get("type")

            if event_type == "message.send":
                body = str(data.get("body", "")).strip()
                visibility = str(data.get("visibility", "all"))
                if not body:
                    continue

                message = mobile_room_service.append_message(
                    room_id=room_id,
                    participant_id=participant_id,
                    body=body,
                    visibility=visibility,
                    metadata={"transport": "websocket"},
                )
                if not message:
                    continue

                await _broadcast_room_event(
                    room_id,
                    {
                        "type": "message.created",
                        "room_id": room_id,
                        "payload": {"message": message.model_dump(mode="json")},
                    },
                )

                if participant.kind == "human" and visibility == "all":
                    snapshot = mobile_room_service.get_snapshot(room_id)
                    timeline = mobile_room_service.get_timeline(room_id, after_seq=0)
                    agent_id = _resolve_primary_agent_id(room_id)
                    if snapshot and timeline and agent_id:
                        reply = await asyncio.to_thread(generate_room_reply, snapshot.room, timeline.messages)
                        if reply:
                            agent_message = mobile_room_service.append_message(
                                room_id=room_id,
                                participant_id=agent_id,
                                body=reply,
                                visibility="all",
                                metadata={
                                    "transport": "llm",
                                    "provider": snapshot.room.llm_provider,
                                    "model": snapshot.room.llm_model,
                                },
                            )
                            if agent_message:
                                await _broadcast_room_event(
                                    room_id,
                                    {
                                        "type": "message.created",
                                        "room_id": room_id,
                                        "payload": {"message": agent_message.model_dump(mode="json")},
                                    },
                                )

            elif event_type == "presence.heartbeat":
                snapshot = mobile_room_service.get_snapshot(room_id)
                if snapshot:
                    await websocket.send_json({
                        "type": "presence.sync",
                        "room_id": room_id,
                        "payload": {
                            "participants": [entry.model_dump(mode="json") for entry in snapshot.room.participants],
                        },
                    })

            elif event_type == "typing.set":
                await _broadcast_room_event(
                    room_id,
                    {
                        "type": "typing.updated",
                        "room_id": room_id,
                        "payload": {
                            "participant_id": participant_id,
                            "is_typing": bool(data.get("is_typing", False)),
                        },
                    },
                    exclude_participant_id=participant_id,
                )

            elif event_type == "ping":
                await websocket.send_json({"type": "pong", "room_id": room_id, "payload": {}})

    except WebSocketDisconnect:
        pass
    finally:
        room_sockets = _room_websockets.get(room_id, {})
        room_sockets.pop(participant_id, None)
        participant = mobile_room_service.set_participant_online(room_id, participant_id, False)
        snapshot = mobile_room_service.get_snapshot(room_id)
        if snapshot and participant:
            await _broadcast_room_event(
                room_id,
                {
                    "type": "participant.left",
                    "room_id": room_id,
                    "payload": {
                        "participant": participant.model_dump(mode="json"),
                        "participants": [entry.model_dump(mode="json") for entry in snapshot.room.participants],
                    },
                },
            )
