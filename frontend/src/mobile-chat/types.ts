export interface MobileRoomParticipant {
  participant_id: string;
  display_name: string;
  kind: 'human' | 'agent';
  role: 'host' | 'guest' | 'observer' | 'agent';
  joined_at: string;
  is_online: boolean;
  accent_color?: string | null;
  avatar?: string | null;
}

export interface MobileRoom {
  room_id: string;
  title: string;
  topic: string;
  host_participant_id: string;
  status: 'draft' | 'active' | 'archived';
  created_at: string;
  participants: MobileRoomParticipant[];
  pinned_agent_ids: string[];
  artifact_count: number;
  llm_provider?: string | null;
  llm_model?: string | null;
}

export interface MobileRoomSnapshot {
  room: MobileRoom;
  timeline_count: number;
  latest_seq: number;
}

export interface MobileRoomMessage {
  message_id: string;
  room_id: string;
  seq: number;
  participant_id: string;
  participant_name: string;
  visibility: 'all' | 'humans_only';
  body: string;
  created_at: string;
  metadata?: Record<string, unknown>;
}

export interface MobileRoomTimelineResponse {
  room_id: string;
  messages: MobileRoomMessage[];
  latest_seq: number;
}

export interface MobileRoomInvite {
  invite_code: string;
  room_id: string;
  created_by_participant_id: string;
  role: 'host' | 'guest' | 'observer' | 'agent';
  expires_at: string;
  revoked: boolean;
}

export interface InvitePreviewResponse {
  invite: MobileRoomInvite;
  room_title: string;
  room_topic: string;
  host_name: string;
}

export interface CreateMobileRoomResponse {
  room: MobileRoom;
  host_token: string;
  invite_code: string;
}

export interface AcceptMobileRoomInviteResponse {
  room: MobileRoom;
  participant: MobileRoomParticipant;
  participant_token: string;
}

export interface MobileRoomSocketHello {
  type: 'room.snapshot';
  room: MobileRoom;
  timeline: MobileRoomMessage[];
  latest_seq: number;
  participant_id: string;
}

export interface MobileRoomSocketEvent {
  type: string;
  room_id: string;
  payload: Record<string, unknown>;
}

export interface MobileLlmProvider {
  id: string;
  name: string;
  models: string[];
  default_model: string;
  api_style: string;
  docs_url?: string;
  icon?: string;
  has_org_key?: boolean;
  is_default?: boolean;
  available?: boolean;
  last_validated?: string | null;
}
