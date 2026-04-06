from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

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


FRONTEND_DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
FRONTEND_ASSETS = FRONTEND_DIST / "assets"

if FRONTEND_ASSETS.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_ASSETS), name="frontend-assets")


@app.get("/join/{invite_code}", include_in_schema=False)
async def join_page(invite_code: str) -> HTMLResponse:
    preview = mobile_room_service.preview_invite(invite_code)
    if not preview:
        return HTMLResponse(
            """
            <!doctype html>
            <html lang="en">
              <head>
                <meta charset="UTF-8" />
                <meta name="viewport" content="width=device-width, initial-scale=1.0" />
                <title>Invite unavailable</title>
                <style>
                  body { font-family: -apple-system, BlinkMacSystemFont, sans-serif; background: #0f172a; color: white; display:flex; align-items:center; justify-content:center; min-height:100vh; margin:0; }
                  .card { width:min(92vw, 420px); background: rgba(255,255,255,.05); border:1px solid rgba(255,255,255,.12); border-radius:24px; padding:24px; }
                  p { color:#cbd5e1; line-height:1.5; }
                </style>
              </head>
              <body>
                <div class="card">
                  <h1>Invite unavailable</h1>
                  <p>This invite is missing, expired, or revoked.</p>
                </div>
              </body>
            </html>
            """,
            status_code=404,
        )

    room_title = preview.room_title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    room_topic = preview.room_topic.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    host_name = preview.host_name.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    html = f"""
    <!doctype html>
    <html lang="en">
      <head>
        <meta charset="UTF-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1.0" />
        <title>Join room</title>
        <style>
          body {{
            font-family: -apple-system, BlinkMacSystemFont, sans-serif;
            background: linear-gradient(180deg, #0f172a 0%, #111827 100%);
            color: white;
            min-height: 100vh;
            margin: 0;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
          }}
          .card {{
            width: min(92vw, 440px);
            background: rgba(255,255,255,.05);
            border: 1px solid rgba(255,255,255,.12);
            border-radius: 28px;
            padding: 24px;
            box-shadow: 0 20px 60px rgba(0,0,0,.35);
          }}
          h1 {{ margin: 12px 0 8px; font-size: 32px; line-height: 1.1; }}
          p {{ color: #cbd5e1; line-height: 1.6; }}
          .label {{ font-size: 12px; text-transform: uppercase; letter-spacing: .2em; color: #5eead4; }}
          .panel {{ margin-top: 18px; border: 1px solid rgba(255,255,255,.10); border-radius: 20px; padding: 16px; background: rgba(2,6,23,.45); }}
          input {{
            width: 100%;
            box-sizing: border-box;
            margin-top: 8px;
            padding: 14px 16px;
            border-radius: 18px;
            border: 1px solid rgba(255,255,255,.12);
            background: rgba(2,6,23,.75);
            color: white;
            font-size: 16px;
          }}
          button {{
            width: 100%;
            margin-top: 16px;
            padding: 15px 16px;
            border: 0;
            border-radius: 18px;
            background: #2dd4bf;
            color: #06202a;
            font-size: 16px;
            font-weight: 700;
          }}
          .status {{ margin-top: 14px; font-size: 14px; color: #cbd5e1; }}
          .error {{ color: #fecaca; }}
        </style>
      </head>
      <body>
        <div class="card">
          <div class="label">Join room</div>
          <h1>{room_title}</h1>
          <p>{room_topic}</p>

          <div class="panel">
            <div class="label" style="color:#94a3b8;">Hosted by</div>
            <div style="margin-top:10px;font-size:20px;font-weight:600;">{host_name}</div>
            <div style="margin-top:6px;color:#94a3b8;">Invite code {invite_code}</div>
          </div>

          <div class="panel">
            <label for="displayName" style="font-size:14px;color:#e2e8f0;">Display name</label>
            <input id="displayName" type="text" placeholder="Your name in the room" />
            <button id="joinButton">Join room</button>
            <div id="status" class="status"></div>
          </div>
        </div>

        <script>
          const button = document.getElementById('joinButton');
          const input = document.getElementById('displayName');
          const status = document.getElementById('status');

          async function joinRoom() {{
            const displayName = input.value.trim();
            if (!displayName) {{
              status.textContent = 'Add your display name to continue.';
              status.className = 'status error';
              return;
            }}

            button.disabled = true;
            button.textContent = 'Joining...';
            status.textContent = '';
            status.className = 'status';

            try {{
              const response = await fetch('/api/v1/mobile-rooms/invites/{invite_code}/accept', {{
                method: 'POST',
                headers: {{ 'Content-Type': 'application/json' }},
                body: JSON.stringify({{ display_name: displayName }})
              }});
              const data = await response.json();
              if (!response.ok) {{
                throw new Error(data.detail || 'Failed to join room');
              }}
              const nextUrl = `/?room_id=${{encodeURIComponent(data.room.room_id)}}&participant_token=${{encodeURIComponent(data.participant_token)}}`;
              window.location.href = nextUrl;
            }} catch (error) {{
              status.textContent = error instanceof Error ? error.message : 'Failed to join room';
              status.className = 'status error';
              button.disabled = false;
              button.textContent = 'Join room';
            }}
          }}

          button.addEventListener('click', joinRoom);
          input.addEventListener('keydown', (event) => {{
            if (event.key === 'Enter') {{
              joinRoom();
            }}
          }});
        </script>
      </body>
    </html>
    """
    return HTMLResponse(html)


@app.get("/diag", include_in_schema=False)
async def diagnostic_page() -> HTMLResponse:
    return HTMLResponse(
        """
        <!doctype html>
        <html lang="en">
          <head>
            <meta charset="UTF-8" />
            <meta name="viewport" content="width=device-width, initial-scale=1.0" />
            <title>Diagnostic</title>
          </head>
          <body style="margin:0;padding:24px;font-family:-apple-system,BlinkMacSystemFont,sans-serif;background:#ffffff;color:#111111;">
            <h1 style="margin:0 0 12px 0;">multi-user-chat diagnostic</h1>
            <p style="margin:0 0 12px 0;">If you can read this on phone 2, the phone can render plain HTML from this Mac.</p>
            <p style="margin:0;">Backend time: served from port 8010.</p>
          </body>
        </html>
        """
    )


@app.get("/{full_path:path}", include_in_schema=False)
async def frontend_app(full_path: str) -> FileResponse:
    index_path = FRONTEND_DIST / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    raise FileNotFoundError("Frontend build not found. Run the frontend build first.")
