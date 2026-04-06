from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from threading import RLock
from typing import Dict, List, Optional, Tuple
from uuid import uuid4

from src.llm_providers import get_default_provider

from .models import (
    AcceptMobileRoomInviteResponse,
    CreateMobileRoomRequest,
    CreateMobileRoomResponse,
    InvitePreviewResponse,
    MobileRoom,
    MobileRoomInvite,
    MobileRoomMessage,
    MobileRoomParticipant,
    MobileRoomParticipantsResponse,
    MobileRoomSnapshot,
    MobileRoomTimelineResponse,
    utc_now,
)


class MobileRoomService:
    def __init__(self, store_path: Optional[Path] = None) -> None:
        default_path = Path(__file__).resolve().parents[2] / "data" / "mobile_rooms.json"
        self._store_path = store_path or default_path
        self._store_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        self._rooms: Dict[str, MobileRoom] = {}
        self._invites: Dict[str, MobileRoomInvite] = {}
        self._room_messages: Dict[str, List[MobileRoomMessage]] = {}
        self._participant_tokens: Dict[str, Tuple[str, str]] = {}
        self._load()

    def create_room(self, payload: CreateMobileRoomRequest) -> CreateMobileRoomResponse:
        with self._lock:
            room_id = f"mr_{uuid4().hex[:10]}"
            host_id = f"host_{uuid4().hex[:8]}"
            agent_id = f"agent_{uuid4().hex[:8]}"
            invite_code = self._generate_invite_code()
            host_token = self._generate_token()
            default_provider = get_default_provider()
            room_provider = (payload.llm_provider or (default_provider or {}).get("id") or "").strip() or None
            room_model = (payload.llm_model or (default_provider or {}).get("default_model") or "").strip() or None

            host = MobileRoomParticipant(
                participant_id=host_id,
                display_name=payload.host_name.strip(),
                kind="human",
                role="host",
                is_online=False,
                accent_color="#0f766e",
                avatar=(payload.host_name.strip()[:2] or "H").upper(),
            )
            agent = MobileRoomParticipant(
                participant_id=agent_id,
                display_name=payload.agent_name.strip(),
                kind="agent",
                role="agent",
                is_online=True,
                accent_color="#b45309",
                avatar="AI",
            )

            room = MobileRoom(
                room_id=room_id,
                title=payload.title.strip(),
                topic=payload.topic.strip(),
                host_participant_id=host_id,
                participants=[host, agent],
                pinned_agent_ids=[agent_id],
                llm_provider=room_provider,
                llm_model=room_model,
            )

            self._rooms[room_id] = room
            self._participant_tokens[host_token] = (room_id, host_id)
            self._invites[invite_code] = MobileRoomInvite(
                invite_code=invite_code,
                room_id=room_id,
                created_by_participant_id=host_id,
                expires_at=utc_now() + timedelta(days=7),
            )
            self._room_messages[room_id] = [
                MobileRoomMessage(
                    message_id=f"msg_{uuid4().hex[:10]}",
                    room_id=room_id,
                    seq=1,
                    participant_id=agent_id,
                    participant_name=agent.display_name,
                    body="Room created. Invite a collaborator or connect another device to start testing.",
                    metadata={"kind": "system_bootstrap"},
                )
            ]
            self._save()
            return CreateMobileRoomResponse(room=room, host_token=host_token, invite_code=invite_code)

    def get_snapshot(self, room_id: str) -> Optional[MobileRoomSnapshot]:
        with self._lock:
            room = self._rooms.get(room_id)
            if not room:
                return None
            messages = self._room_messages.get(room_id, [])
            latest_seq = messages[-1].seq if messages else 0
            return MobileRoomSnapshot(
                room=room.model_copy(deep=True),
                timeline_count=len(messages),
                latest_seq=latest_seq,
            )

    def get_timeline(self, room_id: str, after_seq: int = 0) -> Optional[MobileRoomTimelineResponse]:
        with self._lock:
            if room_id not in self._rooms:
                return None
            messages = [message.model_copy(deep=True) for message in self._room_messages.get(room_id, []) if message.seq > after_seq]
            latest_seq = self._room_messages[room_id][-1].seq if self._room_messages.get(room_id) else 0
            return MobileRoomTimelineResponse(room_id=room_id, messages=messages, latest_seq=latest_seq)

    def list_participants(self, room_id: str) -> Optional[MobileRoomParticipantsResponse]:
        with self._lock:
            room = self._rooms.get(room_id)
            if not room:
                return None
            return MobileRoomParticipantsResponse(
                room_id=room_id,
                participants=[participant.model_copy(deep=True) for participant in room.participants],
            )

    def create_invite(self, room_id: str, created_by_participant_id: str, role: str = "guest") -> Optional[MobileRoomInvite]:
        with self._lock:
            room = self._rooms.get(room_id)
            if not room:
                return None
            if not any(participant.participant_id == created_by_participant_id for participant in room.participants):
                return None
            invite_code = self._generate_invite_code()
            invite = MobileRoomInvite(
                invite_code=invite_code,
                room_id=room_id,
                created_by_participant_id=created_by_participant_id,
                role=role,
                expires_at=utc_now() + timedelta(days=7),
            )
            self._invites[invite_code] = invite
            self._save()
            return invite.model_copy(deep=True)

    def preview_invite(self, invite_code: str) -> Optional[InvitePreviewResponse]:
        with self._lock:
            invite = self._invites.get(invite_code)
            if not invite or invite.revoked or invite.expires_at <= utc_now():
                return None
            room = self._rooms.get(invite.room_id)
            if not room:
                return None
            host = next((p for p in room.participants if p.participant_id == room.host_participant_id), None)
            return InvitePreviewResponse(
                invite=invite.model_copy(deep=True),
                room_title=room.title,
                room_topic=room.topic,
                host_name=host.display_name if host else "Host",
            )

    def accept_invite(self, invite_code: str, display_name: str) -> Optional[AcceptMobileRoomInviteResponse]:
        with self._lock:
            preview = self.preview_invite(invite_code)
            if not preview:
                return None

            room = self._rooms[preview.invite.room_id]
            normalized_name = display_name.strip()
            existing = next(
                (
                    participant
                    for participant in room.participants
                    if participant.kind == "human" and participant.display_name.lower() == normalized_name.lower()
                ),
                None,
            )

            if existing:
                participant = existing
            else:
                participant = MobileRoomParticipant(
                    participant_id=f"guest_{uuid4().hex[:8]}",
                    display_name=normalized_name,
                    kind="human",
                    role=preview.invite.role,
                    accent_color="#1d4ed8",
                    avatar=(normalized_name[:2] or "G").upper(),
                )
                room.participants.append(participant)
                self._append_message_locked(
                    room.room_id,
                    participant.participant_id,
                    participant.display_name,
                    "Joined the room from an invite link.",
                    metadata={"kind": "join_notice"},
                )

            participant_token = self._generate_token()
            self._participant_tokens[participant_token] = (room.room_id, participant.participant_id)
            self._save()
            return AcceptMobileRoomInviteResponse(
                room=room.model_copy(deep=True),
                participant=participant.model_copy(deep=True),
                participant_token=participant_token,
            )

    def resolve_participant_token(self, participant_token: str, room_id: Optional[str] = None) -> Optional[Tuple[MobileRoom, MobileRoomParticipant]]:
        with self._lock:
            resolved = self._participant_tokens.get(participant_token)
            if not resolved:
                return None
            resolved_room_id, participant_id = resolved
            if room_id and room_id != resolved_room_id:
                return None
            room = self._rooms.get(resolved_room_id)
            if not room:
                return None
            participant = next((entry for entry in room.participants if entry.participant_id == participant_id), None)
            if not participant:
                return None
            return room.model_copy(deep=True), participant.model_copy(deep=True)

    def set_participant_online(self, room_id: str, participant_id: str, is_online: bool) -> Optional[MobileRoomParticipant]:
        with self._lock:
            room = self._rooms.get(room_id)
            if not room:
                return None
            participant = next((entry for entry in room.participants if entry.participant_id == participant_id), None)
            if not participant:
                return None
            participant.is_online = is_online
            self._save()
            return participant.model_copy(deep=True)

    def append_message(
        self,
        room_id: str,
        participant_id: str,
        body: str,
        visibility: str = "all",
        metadata: Optional[dict] = None,
    ) -> Optional[MobileRoomMessage]:
        with self._lock:
            room = self._rooms.get(room_id)
            if not room:
                return None
            participant = next((entry for entry in room.participants if entry.participant_id == participant_id), None)
            if not participant:
                return None
            message = self._append_message_locked(
                room_id,
                participant_id,
                participant.display_name,
                body,
                visibility=visibility,
                metadata=metadata or {},
            )
            self._save()
            return message.model_copy(deep=True)

    def update_llm_config(self, room_id: str, participant_id: str, provider: str, model: str) -> Optional[MobileRoom]:
        with self._lock:
            room = self._rooms.get(room_id)
            if not room:
                return None
            if not any(entry.participant_id == participant_id for entry in room.participants):
                return None
            room.llm_provider = provider
            room.llm_model = model
            self._save()
            return room.model_copy(deep=True)

    def _append_message_locked(
        self,
        room_id: str,
        participant_id: str,
        participant_name: str,
        body: str,
        visibility: str = "all",
        metadata: Optional[dict] = None,
    ) -> MobileRoomMessage:
        timeline = self._room_messages.setdefault(room_id, [])
        message = MobileRoomMessage(
            message_id=f"msg_{uuid4().hex[:10]}",
            room_id=room_id,
            seq=len(timeline) + 1,
            participant_id=participant_id,
            participant_name=participant_name,
            visibility=visibility,
            body=body.strip(),
            metadata=metadata or {},
        )
        timeline.append(message)
        return message

    def _generate_invite_code(self) -> str:
        return uuid4().hex[:6].upper()

    def _generate_token(self) -> str:
        return uuid4().hex

    def _save(self) -> None:
        payload = {
            "rooms": {room_id: room.model_dump(mode="json") for room_id, room in self._rooms.items()},
            "invites": {invite_code: invite.model_dump(mode="json") for invite_code, invite in self._invites.items()},
            "room_messages": {
                room_id: [message.model_dump(mode="json") for message in messages]
                for room_id, messages in self._room_messages.items()
            },
            "participant_tokens": self._participant_tokens,
        }
        self._store_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    def _load(self) -> None:
        if not self._store_path.exists():
            return
        raw = self._store_path.read_text(encoding="utf-8").strip()
        if not raw:
            return
        payload = json.loads(raw)
        self._rooms = {room_id: MobileRoom.model_validate(value) for room_id, value in payload.get("rooms", {}).items()}
        self._invites = {invite_code: MobileRoomInvite.model_validate(value) for invite_code, value in payload.get("invites", {}).items()}
        self._room_messages = {
            room_id: [MobileRoomMessage.model_validate(message) for message in values]
            for room_id, values in payload.get("room_messages", {}).items()
        }
        self._participant_tokens = {token: (room_id, participant_id) for token, (room_id, participant_id) in payload.get("participant_tokens", {}).items()}


mobile_room_service = MobileRoomService()
