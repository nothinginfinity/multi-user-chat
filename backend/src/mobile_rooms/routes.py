from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from .models import (
    AcceptMobileRoomInviteRequest,
    AcceptMobileRoomInviteResponse,
    CreateMobileRoomInviteRequest,
    CreateMobileRoomRequest,
    CreateMobileRoomResponse,
    InvitePreviewResponse,
    MobileRoomInvite,
    MobileRoomParticipantsResponse,
    MobileRoomSnapshot,
    MobileRoomTimelineResponse,
    UpdateMobileRoomLlmConfigRequest,
)
from .service import mobile_room_service

router = APIRouter(prefix="/mobile-rooms", tags=["Mobile Rooms"])


@router.post("", response_model=CreateMobileRoomResponse)
async def create_mobile_room(payload: CreateMobileRoomRequest) -> CreateMobileRoomResponse:
    return mobile_room_service.create_room(payload)


@router.get("/{room_id}", response_model=MobileRoomSnapshot)
async def get_mobile_room(room_id: str) -> MobileRoomSnapshot:
    snapshot = mobile_room_service.get_snapshot(room_id)
    if not snapshot:
        raise HTTPException(status_code=404, detail="Mobile room not found")
    return snapshot


@router.get("/{room_id}/participants", response_model=MobileRoomParticipantsResponse)
async def get_mobile_room_participants(room_id: str) -> MobileRoomParticipantsResponse:
    participants = mobile_room_service.list_participants(room_id)
    if not participants:
        raise HTTPException(status_code=404, detail="Mobile room not found")
    return participants


@router.get("/{room_id}/timeline", response_model=MobileRoomTimelineResponse)
async def get_mobile_room_timeline(room_id: str, after_seq: int = Query(default=0, ge=0)) -> MobileRoomTimelineResponse:
    timeline = mobile_room_service.get_timeline(room_id, after_seq=after_seq)
    if not timeline:
        raise HTTPException(status_code=404, detail="Mobile room not found")
    return timeline


@router.post("/{room_id}/invites", response_model=MobileRoomInvite)
async def create_mobile_room_invite(room_id: str, payload: CreateMobileRoomInviteRequest) -> MobileRoomInvite:
    resolved = mobile_room_service.resolve_participant_token(payload.participant_token, room_id=room_id)
    if not resolved:
        raise HTTPException(status_code=403, detail="Invalid participant token")
    _, participant = resolved
    invite = mobile_room_service.create_invite(room_id=room_id, created_by_participant_id=participant.participant_id, role=payload.role)
    if not invite:
        raise HTTPException(status_code=404, detail="Mobile room not found")
    return invite


@router.get("/invites/{invite_code}", response_model=InvitePreviewResponse)
async def preview_mobile_room_invite(invite_code: str) -> InvitePreviewResponse:
    preview = mobile_room_service.preview_invite(invite_code)
    if not preview:
        raise HTTPException(status_code=404, detail="Invite not found or expired")
    return preview


@router.post("/invites/{invite_code}/accept", response_model=AcceptMobileRoomInviteResponse)
async def accept_mobile_room_invite(
    invite_code: str,
    payload: AcceptMobileRoomInviteRequest,
) -> AcceptMobileRoomInviteResponse:
    accepted = mobile_room_service.accept_invite(invite_code, payload.display_name)
    if not accepted:
        raise HTTPException(status_code=404, detail="Invite not found or expired")
    return accepted


@router.put("/{room_id}/llm-config", response_model=MobileRoomSnapshot)
async def update_mobile_room_llm_config(
    room_id: str,
    payload: UpdateMobileRoomLlmConfigRequest,
) -> MobileRoomSnapshot:
    resolved = mobile_room_service.resolve_participant_token(payload.participant_token, room_id=room_id)
    if not resolved:
        raise HTTPException(status_code=403, detail="Invalid participant token")
    _, participant = resolved
    if participant.role != "host":
        raise HTTPException(status_code=403, detail="Only the host can change room model settings")
    room = mobile_room_service.update_llm_config(room_id, participant.participant_id, payload.provider, payload.model)
    if not room:
        raise HTTPException(status_code=404, detail="Mobile room not found")
    timeline = mobile_room_service.get_timeline(room_id, after_seq=0)
    return MobileRoomSnapshot(
        room=room,
        latest_seq=timeline.latest_seq if timeline else 0,
        timeline_count=len(timeline.messages) if timeline else 0,
    )
