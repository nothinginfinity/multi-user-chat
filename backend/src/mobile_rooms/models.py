from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


ParticipantKind = Literal["human", "agent"]
ParticipantRole = Literal["host", "guest", "observer", "agent"]
RoomStatus = Literal["draft", "active", "archived"]
MessageVisibility = Literal["all", "humans_only"]


class MobileRoomParticipant(BaseModel):
    participant_id: str
    display_name: str
    kind: ParticipantKind
    role: ParticipantRole
    joined_at: datetime = Field(default_factory=utc_now)
    is_online: bool = False
    accent_color: Optional[str] = None
    avatar: Optional[str] = None


class MobileRoomMessage(BaseModel):
    message_id: str
    room_id: str
    seq: int
    participant_id: str
    participant_name: str
    visibility: MessageVisibility = "all"
    body: str
    created_at: datetime = Field(default_factory=utc_now)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class MobileRoomInvite(BaseModel):
    invite_code: str
    room_id: str
    created_by_participant_id: str
    role: ParticipantRole = "guest"
    expires_at: datetime
    revoked: bool = False


class MobileRoom(BaseModel):
    room_id: str
    title: str
    topic: str
    host_participant_id: str
    status: RoomStatus = "active"
    created_at: datetime = Field(default_factory=utc_now)
    participants: List[MobileRoomParticipant] = Field(default_factory=list)
    pinned_agent_ids: List[str] = Field(default_factory=list)
    artifact_count: int = 0
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None


class MobileRoomSnapshot(BaseModel):
    room: MobileRoom
    timeline_count: int
    latest_seq: int


class CreateMobileRoomRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=120)
    topic: str = Field(..., min_length=3, max_length=280)
    host_name: str = Field(..., min_length=1, max_length=80)
    agent_name: str = Field(default="Dragon Counsel", min_length=1, max_length=80)
    llm_provider: Optional[str] = Field(default=None, min_length=1, max_length=80)
    llm_model: Optional[str] = Field(default=None, min_length=1, max_length=200)


class CreateMobileRoomResponse(BaseModel):
    room: MobileRoom
    host_token: str
    invite_code: str


class CreateMobileRoomInviteRequest(BaseModel):
    participant_token: str = Field(..., min_length=8)
    role: ParticipantRole = "guest"


class InvitePreviewResponse(BaseModel):
    invite: MobileRoomInvite
    room_title: str
    room_topic: str
    host_name: str


class AcceptMobileRoomInviteRequest(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=80)


class AcceptMobileRoomInviteResponse(BaseModel):
    room: MobileRoom
    participant: MobileRoomParticipant
    participant_token: str


class MobileRoomParticipantsResponse(BaseModel):
    room_id: str
    participants: List[MobileRoomParticipant]


class MobileRoomTimelineResponse(BaseModel):
    room_id: str
    messages: List[MobileRoomMessage]
    latest_seq: int


class UpdateMobileRoomLlmConfigRequest(BaseModel):
    participant_token: str = Field(..., min_length=8)
    provider: str = Field(..., min_length=1, max_length=80)
    model: str = Field(..., min_length=1, max_length=200)
