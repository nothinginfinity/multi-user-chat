import type {
  AcceptMobileRoomInviteResponse,
  CreateMobileRoomResponse,
  InvitePreviewResponse,
  MobileLlmProvider,
  MobileRoomInvite,
  MobileRoomSnapshot,
  MobileRoomTimelineResponse,
} from './types';

function getDefaultApiBase(): string {
  if (typeof window === 'undefined') {
    return 'http://127.0.0.1:8010';
  }

  return `${window.location.protocol}//${window.location.hostname}:8010`;
}

export const API_BASE = import.meta.env.VITE_API_URL || getDefaultApiBase();

export function getWebSocketBase(): string {
  return API_BASE.replace(/^http/, 'ws');
}

async function parseJson<T>(response: Response): Promise<T> {
  const data = await response.json();
  if (!response.ok) {
    const detail = typeof data?.detail === 'string' ? data.detail : 'Request failed';
    throw new Error(detail);
  }
  return data as T;
}

export async function createMobileRoom(payload: {
  title: string;
  topic: string;
  host_name: string;
  agent_name: string;
  llm_provider?: string;
  llm_model?: string;
}): Promise<CreateMobileRoomResponse> {
  const response = await fetch(`${API_BASE}/api/v1/mobile-rooms`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return parseJson<CreateMobileRoomResponse>(response);
}

export async function getMobileRoom(roomId: string): Promise<MobileRoomSnapshot> {
  const response = await fetch(`${API_BASE}/api/v1/mobile-rooms/${roomId}`);
  return parseJson<MobileRoomSnapshot>(response);
}

export async function getMobileRoomTimeline(roomId: string): Promise<MobileRoomTimelineResponse> {
  const response = await fetch(`${API_BASE}/api/v1/mobile-rooms/${roomId}/timeline`);
  return parseJson<MobileRoomTimelineResponse>(response);
}

export async function getMobileLlmProviders(): Promise<MobileLlmProvider[]> {
  const [providersResponse, availableResponse] = await Promise.all([
    fetch(`${API_BASE}/api/v1/llm-providers/`),
    fetch(`${API_BASE}/api/v1/llm-providers/org/default/available`),
  ]);

  const providers = await parseJson<MobileLlmProvider[]>(providersResponse);
  const available = await parseJson<Record<string, MobileLlmProvider>>(availableResponse);

  return providers.map((provider) => ({
    ...provider,
    has_org_key: available?.[provider.id]?.has_org_key || false,
    is_default: available?.[provider.id]?.is_default || false,
    available: available?.[provider.id]?.available || false,
    last_validated: available?.[provider.id]?.last_validated || null,
  }));
}

export async function createMobileRoomInvite(payload: {
  roomId: string;
  participantToken: string;
  role?: 'guest' | 'observer';
}): Promise<MobileRoomInvite> {
  const response = await fetch(`${API_BASE}/api/v1/mobile-rooms/${payload.roomId}/invites`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      participant_token: payload.participantToken,
      role: payload.role ?? 'guest',
    }),
  });
  return parseJson<MobileRoomInvite>(response);
}

export async function saveMobileProviderKey(payload: {
  provider: string;
  apiKey: string;
}): Promise<{ success: boolean; provider: string; message: string }> {
  const response = await fetch(`${API_BASE}/api/v1/llm-providers/org/default/${payload.provider}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      api_key: payload.apiKey,
      validate: false,
    }),
  });
  return parseJson<{ success: boolean; provider: string; message: string }>(response);
}

export async function updateMobileRoomLlmConfig(payload: {
  roomId: string;
  participantToken: string;
  provider: string;
  model: string;
}): Promise<MobileRoomSnapshot> {
  const response = await fetch(`${API_BASE}/api/v1/mobile-rooms/${payload.roomId}/llm-config`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      participant_token: payload.participantToken,
      provider: payload.provider,
      model: payload.model,
    }),
  });
  return parseJson<MobileRoomSnapshot>(response);
}

export async function previewMobileInvite(inviteCode: string): Promise<InvitePreviewResponse> {
  const response = await fetch(`${API_BASE}/api/v1/mobile-rooms/invites/${inviteCode}`);
  return parseJson<InvitePreviewResponse>(response);
}

export async function acceptMobileInvite(inviteCode: string, displayName: string): Promise<AcceptMobileRoomInviteResponse> {
  const response = await fetch(`${API_BASE}/api/v1/mobile-rooms/invites/${inviteCode}/accept`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ display_name: displayName }),
  });
  return parseJson<AcceptMobileRoomInviteResponse>(response);
}
