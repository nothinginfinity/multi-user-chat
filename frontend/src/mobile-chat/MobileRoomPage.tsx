import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import {
  getWebSocketBase,
  createMobileRoomInvite,
  getMobileLlmProviders,
  getMobileRoom,
  getMobileRoomTimeline,
  saveMobileProviderKey,
  updateMobileRoomLlmConfig,
} from './api';
import type {
  MobileLlmProvider,
  MobileRoomMessage,
  MobileRoomParticipant,
  MobileRoomSnapshot,
  MobileRoomSocketEvent,
  MobileRoomSocketHello,
} from './types';

const PANEL_TABS = ['People', 'Model', 'Artifacts', 'Case', 'Team'] as const;

function dedupeMessages(messages: MobileRoomMessage[]): MobileRoomMessage[] {
  const seen = new Map<string, MobileRoomMessage>();
  messages.forEach((message) => {
    seen.set(message.message_id, message);
  });
  return Array.from(seen.values()).sort((left, right) => left.seq - right.seq);
}

export function MobileRoomPage() {
  const { roomId } = useParams<{ roomId: string }>();
  const socketRef = useRef<WebSocket | null>(null);
  const heartbeatRef = useRef<number | null>(null);
  const [snapshot, setSnapshot] = useState<MobileRoomSnapshot | null>(null);
  const [messages, setMessages] = useState<MobileRoomMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [composerValue, setComposerValue] = useState('');
  const [activeTab, setActiveTab] = useState<(typeof PANEL_TABS)[number]>('People');
  const [inviteCode, setInviteCode] = useState<string | null>(roomId ? sessionStorage.getItem(`mobile-room-invite:${roomId}`) : null);
  const [creatingInvite, setCreatingInvite] = useState(false);
  const [connectionState, setConnectionState] = useState<'connecting' | 'connected' | 'disconnected'>('connecting');
  const [currentParticipantId, setCurrentParticipantId] = useState<string | null>(null);
  const [llmProviders, setLlmProviders] = useState<MobileLlmProvider[]>([]);
  const [selectedProvider, setSelectedProvider] = useState('');
  const [selectedModel, setSelectedModel] = useState('');
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [llmBusy, setLlmBusy] = useState(false);
  const [llmStatus, setLlmStatus] = useState<string | null>(null);
  const [inviteStatus, setInviteStatus] = useState<string | null>(null);
  const [connectionNotice, setConnectionNotice] = useState<string | null>(null);
  const participantToken = roomId ? sessionStorage.getItem(`mobile-room-token:${roomId}`) : null;

  useEffect(() => {
    let cancelled = false;

    async function loadRoom() {
      if (!roomId) {
        setError('Missing room id');
        setLoading(false);
        return;
      }

      if (!participantToken) {
        setError('No participant token found for this room. Re-open from the room create page or invite link.');
        setLoading(false);
        return;
      }

      try {
        const [roomSnapshot, timeline] = await Promise.all([
          getMobileRoom(roomId),
          getMobileRoomTimeline(roomId),
        ]);

        if (!cancelled) {
          setSnapshot(roomSnapshot);
          setMessages(timeline.messages);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to load room');
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }

    loadRoom();
    return () => {
      cancelled = true;
    };
  }, [participantToken, roomId]);

  useEffect(() => {
    let cancelled = false;

    async function loadProviders() {
      try {
        const providers = await getMobileLlmProviders();
        if (!cancelled) {
          setLlmProviders(providers);
        }
      } catch (err) {
        if (!cancelled) {
          setLlmStatus(err instanceof Error ? err.message : 'Failed to load model providers');
        }
      }
    }

    loadProviders();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!snapshot) {
      return;
    }
    const providerFromRoom = snapshot.room.llm_provider || '';
    const providerFromDefault = llmProviders.find((provider) => provider.is_default)?.id || '';
    const nextProvider = providerFromRoom || selectedProvider || providerFromDefault;
    if (nextProvider && nextProvider !== selectedProvider) {
      setSelectedProvider(nextProvider);
    }
  }, [llmProviders, selectedProvider, snapshot]);

  useEffect(() => {
    if (snapshot && !snapshot.room.llm_provider && activeTab === 'People') {
      setActiveTab('Model');
    }
  }, [activeTab, snapshot]);

  useEffect(() => {
    if (!selectedProvider) {
      return;
    }
    const provider = llmProviders.find((entry) => entry.id === selectedProvider);
    if (!provider) {
      return;
    }
    const preferredModel = snapshot?.room.llm_provider === selectedProvider ? snapshot.room.llm_model : null;
    if (selectedModel && provider.models.includes(selectedModel) && !preferredModel) {
      return;
    }
    const nextModel = preferredModel || provider.default_model || provider.models[0] || '';
    if (nextModel && nextModel !== selectedModel) {
      setSelectedModel(nextModel);
    }
  }, [llmProviders, selectedModel, selectedProvider, snapshot]);

  useEffect(() => {
    if (!roomId || !participantToken) {
      return undefined;
    }

    const socket = new WebSocket(`${getWebSocketBase()}/ws/mobile-rooms/${roomId}?participant_token=${participantToken}`);
    socketRef.current = socket;
    setConnectionState('connecting');
    setConnectionNotice(null);

    socket.onopen = () => {
      setConnectionState('connected');
      setConnectionNotice(null);
      heartbeatRef.current = window.setInterval(() => {
        socket.send(JSON.stringify({ type: 'presence.heartbeat' }));
      }, 15000);
    };

    socket.onmessage = (event) => {
      const parsed = JSON.parse(event.data) as MobileRoomSocketHello | MobileRoomSocketEvent;

      if (parsed.type === 'room.snapshot') {
        const hello = parsed as MobileRoomSocketHello;
        setSnapshot({
          room: hello.room,
          latest_seq: hello.latest_seq,
          timeline_count: hello.timeline.length,
        });
        setMessages(hello.timeline);
        setCurrentParticipantId(hello.participant_id);
        return;
      }

      const roomEvent = parsed as MobileRoomSocketEvent;
      if (roomEvent.type === 'message.created') {
        const message = roomEvent.payload.message as MobileRoomMessage;
        setMessages((current) => dedupeMessages([...current, message]));
        setSnapshot((current) => current ? {
          ...current,
          latest_seq: message.seq,
          timeline_count: current.timeline_count + 1,
        } : current);
      } else if (roomEvent.type === 'participant.joined' || roomEvent.type === 'participant.left' || roomEvent.type === 'presence.sync') {
        const participants = roomEvent.payload.participants as MobileRoomParticipant[] | undefined;
        if (participants) {
          setSnapshot((current) => current ? {
            ...current,
            room: {
              ...current.room,
              participants,
            },
          } : current);
        }
      } else if (roomEvent.type === 'error') {
        const message = typeof roomEvent.payload?.message === 'string' ? roomEvent.payload.message : 'WebSocket error';
        setConnectionNotice(message);
      }
    };

    socket.onclose = () => {
      setConnectionState('disconnected');
      if (heartbeatRef.current) {
        window.clearInterval(heartbeatRef.current);
      }
      setConnectionNotice('Live room disconnected. Reopen the room or refresh to reconnect.');
    };

    socket.onerror = () => {
      setConnectionState('disconnected');
      setConnectionNotice('Live room connection failed. Refresh to reconnect.');
    };

    return () => {
      if (heartbeatRef.current) {
        window.clearInterval(heartbeatRef.current);
      }
      socket.close();
      socketRef.current = null;
    };
  }, [participantToken, roomId]);

  const handleCreateInvite = async () => {
    if (!snapshot || !participantToken) {
      return;
    }

    setCreatingInvite(true);
    setError(null);
    setInviteStatus(null);

    try {
      const invite = await createMobileRoomInvite({
        roomId: snapshot.room.room_id,
        participantToken,
      });
      sessionStorage.setItem(`mobile-room-invite:${snapshot.room.room_id}`, invite.invite_code);
      setInviteCode(invite.invite_code);
      setInviteStatus('Invite link refreshed.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create invite');
    } finally {
      setCreatingInvite(false);
    }
  };

  const inviteUrl = inviteCode ? `${window.location.origin}/join/${encodeURIComponent(inviteCode)}` : null;

  const handleCopyInvite = async () => {
    if (!inviteUrl) {
      return;
    }

    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(inviteUrl);
      } else {
        const textarea = document.createElement('textarea');
        textarea.value = inviteUrl;
        textarea.setAttribute('readonly', 'true');
        textarea.style.position = 'absolute';
        textarea.style.left = '-9999px';
        document.body.appendChild(textarea);
        textarea.select();
        textarea.setSelectionRange(0, textarea.value.length);
        const copied = document.execCommand('copy');
        document.body.removeChild(textarea);
        if (!copied) {
          throw new Error('copy failed');
        }
      }
      setInviteStatus('Invite link copied.');
    } catch {
      setInviteStatus('Copy failed on this device.');
    }
  };

  const handleShareInvite = async () => {
    if (!inviteUrl) {
      return;
    }

    try {
      if (navigator.share) {
        await navigator.share({
          title: snapshot?.room.title || 'Join room',
          text: `Join ${snapshot?.room.title || 'my room'}`,
          url: inviteUrl,
        });
        setInviteStatus('Invite link shared.');
        return;
      }
      await handleCopyInvite();
    } catch {
      setInviteStatus('Share cancelled.');
    }
  };

  const handleSaveKey = async () => {
    if (!selectedProvider || !apiKeyInput.trim()) {
      setLlmStatus('Choose a provider and paste a key first.');
      return;
    }

    setLlmBusy(true);
    setLlmStatus(null);

    try {
      await saveMobileProviderKey({ provider: selectedProvider, apiKey: apiKeyInput.trim() });
      setApiKeyInput('');
      setLlmProviders((current) => current.map((provider) => (
        provider.id === selectedProvider ? { ...provider, has_org_key: true, available: true } : provider
      )));
      setLlmStatus(`Saved ${selectedProvider} into this repo's provider key store.`);
    } catch (err) {
      setLlmStatus(err instanceof Error ? err.message : 'Failed to save provider key');
    } finally {
      setLlmBusy(false);
    }
  };

  const handleApplyModel = async () => {
    if (!roomId || !participantToken || !selectedProvider || !selectedModel) {
      setLlmStatus('Choose a provider and model first.');
      return;
    }

    setLlmBusy(true);
    setLlmStatus(null);

    try {
      const updated = await updateMobileRoomLlmConfig({
        roomId,
        participantToken,
        provider: selectedProvider,
        model: selectedModel,
      });
      setSnapshot(updated);
      setLlmStatus(`Room model set to ${selectedProvider} • ${selectedModel}.`);
    } catch (err) {
      setLlmStatus(err instanceof Error ? err.message : 'Failed to update room model');
    } finally {
      setLlmBusy(false);
    }
  };

  const handleSend = () => {
    const socket = socketRef.current;
    const trimmed = composerValue.trim();
    if (!socket || socket.readyState !== WebSocket.OPEN || !trimmed) {
      return;
    }

    socket.send(JSON.stringify({
      type: 'message.send',
      body: trimmed,
      visibility: 'all',
    }));
    setComposerValue('');
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-950 text-white">
        <div className="mx-auto flex min-h-screen max-w-md items-center justify-center px-6">
          <div className="space-y-4 text-center">
            <div className="mx-auto h-14 w-14 animate-spin rounded-full border-4 border-amber-300/30 border-t-amber-300" />
            <p className="text-sm text-slate-300">Loading room...</p>
          </div>
        </div>
      </div>
    );
  }

  if (!snapshot) {
    return (
      <div className="min-h-screen bg-slate-950 text-white">
        <div className="mx-auto flex min-h-screen max-w-md flex-col items-center justify-center gap-4 px-6 text-center">
          <p className="text-sm uppercase tracking-[0.25em] text-rose-300">Room error</p>
          <h1 className="text-3xl font-semibold">Room unavailable</h1>
          <p className="text-sm text-slate-300">{error || 'Missing room snapshot'}</p>
          <Link to="/rooms/new" className="rounded-2xl bg-teal-400 px-5 py-3 font-semibold text-slate-950">
            Build a new room
          </Link>
        </div>
      </div>
    );
  }

  const selectedProviderInfo = llmProviders.find((provider) => provider.id === selectedProvider) || null;
  const roomProviderInfo = snapshot.room.llm_provider
    ? llmProviders.find((provider) => provider.id === snapshot.room.llm_provider) || null
    : null;
  const roomHasKey = roomProviderInfo?.has_org_key || false;
  const statusMessage = error || connectionNotice || llmStatus;
  const statusClassName = error
    ? 'border-rose-400/30 bg-rose-500/10 text-rose-200'
    : connectionNotice
      ? 'border-amber-300/30 bg-amber-400/10 text-amber-100'
      : 'border-cyan-300/30 bg-cyan-400/10 text-cyan-100';

  return (
    <div className="min-h-screen bg-[radial-gradient(circle_at_top,_rgba(245,158,11,0.18),_transparent_30%),linear-gradient(180deg,_#0b1120_0%,_#111827_100%)] text-white">
      <div className="mx-auto flex min-h-screen max-w-md flex-col px-4 py-4">
        <div className="rounded-[28px] border border-white/10 bg-white/5 p-4 shadow-2xl backdrop-blur">
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-xs uppercase tracking-[0.3em] text-amber-300">Room</p>
              <h1 className="mt-2 text-2xl font-semibold">{snapshot.room.title}</h1>
              <p className="mt-2 text-sm leading-6 text-slate-300">{snapshot.room.topic}</p>
            </div>
            <Link to="/rooms/new" className="rounded-full border border-white/10 px-3 py-2 text-xs text-slate-300">
              New
            </Link>
          </div>

          <div className="mt-4 flex items-center justify-between rounded-2xl border border-white/10 bg-slate-950/50 px-4 py-3">
            <div>
              <p className="text-xs uppercase tracking-[0.25em] text-slate-400">Connection</p>
              <p className={`mt-1 text-sm font-medium ${connectionState === 'connected' ? 'text-emerald-300' : connectionState === 'connecting' ? 'text-amber-200' : 'text-rose-300'}`}>
                {connectionState}
              </p>
            </div>
            <div className="text-right">
              <p className="text-xs text-slate-400">messages {messages.length}</p>
              {snapshot.room.llm_provider && (
                <p className="mt-1 text-[11px] text-cyan-200">
                  {snapshot.room.llm_provider} • {snapshot.room.llm_model}
                </p>
              )}
            </div>
          </div>

          <div className="mt-4 rounded-3xl border border-white/10 bg-slate-950/50 p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-xs uppercase tracking-[0.25em] text-slate-400">AI status</p>
                <p className="mt-1 text-lg font-semibold text-white">
                  {snapshot.room.llm_provider && snapshot.room.llm_model
                    ? `${snapshot.room.llm_provider} • ${snapshot.room.llm_model}`
                    : 'No room model selected'}
                </p>
                <p className="mt-1 text-sm text-slate-300">
                  {snapshot.room.llm_provider
                    ? roomHasKey
                      ? 'Host key is ready. Guests can chat with the AI in this room.'
                      : 'Pick the Model tab and save a host key to make AI replies live.'
                    : 'Choose a provider and model for this room.'}
                </p>
              </div>
              <button
                onClick={() => setActiveTab('Model')}
                className="rounded-2xl border border-cyan-300/30 bg-cyan-400/10 px-4 py-3 text-sm font-semibold text-cyan-100"
              >
                {snapshot.room.llm_provider ? 'Adjust AI' : 'Set up AI'}
              </button>
            </div>
          </div>

          <div className="mt-5 flex gap-2 overflow-x-auto pb-1">
            {snapshot.room.participants.map((participant) => (
              <div key={participant.participant_id} className="min-w-[92px] rounded-3xl border border-white/10 bg-slate-950/50 px-3 py-3">
                <div
                  className="flex h-10 w-10 items-center justify-center rounded-2xl text-sm font-semibold text-white"
                  style={{ backgroundColor: participant.accent_color || '#334155' }}
                >
                  {participant.avatar || participant.display_name.slice(0, 2).toUpperCase()}
                </div>
                <p className="mt-2 truncate text-sm font-medium">{participant.display_name}</p>
                <p className="text-xs text-slate-400">
                  {participant.kind === 'agent' ? 'Agent' : participant.role} {participant.is_online ? '• online' : '• offline'}
                </p>
              </div>
            ))}
          </div>

          <div className="mt-5 rounded-3xl border border-white/10 bg-slate-950/60 p-4">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="text-xs uppercase tracking-[0.25em] text-slate-400">Invite</p>
                <p className="mt-1 text-lg font-semibold">{inviteCode || 'Not created yet'}</p>
              </div>
              <button
                onClick={handleCreateInvite}
                disabled={creatingInvite}
                className="rounded-2xl bg-amber-300 px-4 py-3 text-sm font-semibold text-slate-950 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {creatingInvite ? 'Creating...' : inviteCode ? 'Refresh code' : 'Create code'}
              </button>
            </div>
            {inviteCode && (
              <div className="mt-3 space-y-3">
                <div className="rounded-2xl border border-white/10 bg-white/[0.03] px-4 py-3">
                  <p className="text-xs uppercase tracking-[0.2em] text-slate-500">Join link</p>
                  <p className="mt-2 break-all text-sm text-slate-200">{inviteUrl}</p>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <button
                    onClick={handleShareInvite}
                    className="rounded-2xl bg-teal-400 px-4 py-3 text-sm font-semibold text-slate-950"
                  >
                    Share link
                  </button>
                  <button
                    onClick={handleCopyInvite}
                    className="rounded-2xl border border-white/10 bg-white/[0.03] px-4 py-3 text-sm font-semibold text-white"
                  >
                    Copy link
                  </button>
                </div>
                {inviteStatus && (
                  <p className="text-sm text-slate-400">{inviteStatus}</p>
                )}
              </div>
            )}
          </div>
        </div>

        <div className="mt-4 flex-1 rounded-[28px] border border-white/10 bg-slate-950/60 p-4 shadow-2xl">
          <div className="space-y-3">
            {messages.map((message) => {
              const isSelf = message.participant_id === currentParticipantId;
              return (
                <div
                  key={message.message_id}
                  className={`rounded-3xl border p-4 ${isSelf ? 'border-teal-400/30 bg-teal-400/10' : 'border-white/10 bg-white/[0.03]'}`}
                >
                  <div className="flex items-center justify-between gap-3">
                    <p className="text-sm font-semibold text-white">{message.participant_name}</p>
                    <p className="text-xs text-slate-400">#{message.seq}</p>
                  </div>
                  <p className="mt-2 text-sm leading-6 text-slate-200">{message.body}</p>
                </div>
              );
            })}
          </div>
        </div>

        <div className="mt-4 rounded-[28px] border border-white/10 bg-white/5 p-4 shadow-2xl backdrop-blur">
          <div className="flex gap-2 overflow-x-auto pb-3">
            {PANEL_TABS.map((tab) => (
              <button
                key={tab}
                onClick={() => setActiveTab(tab)}
                className={`rounded-full px-4 py-2 text-sm font-medium transition ${
                  activeTab === tab ? 'bg-teal-400 text-slate-950' : 'bg-slate-900/70 text-slate-300'
                }`}
              >
                {tab}
              </button>
            ))}
          </div>
          <div className="rounded-3xl border border-dashed border-white/10 bg-slate-950/50 p-4 text-sm leading-6 text-slate-300">
            {activeTab === 'Model' ? (
              <div className="space-y-4">
                <div>
                  <p className="font-semibold text-white">Bring Your Own Model</p>
                  <p className="mt-2 text-sm text-slate-300">
                    Store provider keys locally in this repo and apply a provider and model to the current room.
                  </p>
                </div>

                <label className="block">
                  <span className="mb-2 block text-xs uppercase tracking-[0.2em] text-slate-400">Provider</span>
                  <select
                    value={selectedProvider}
                    onChange={(event) => setSelectedProvider(event.target.value)}
                    className="w-full rounded-2xl border border-white/10 bg-slate-900/80 px-4 py-3 text-sm text-white outline-none"
                  >
                    <option value="">Select provider</option>
                    {llmProviders.map((provider) => (
                      <option key={provider.id} value={provider.id}>
                        {provider.icon || '🤖'} {provider.name}{provider.has_org_key ? ' • configured' : ''}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="block">
                  <span className="mb-2 block text-xs uppercase tracking-[0.2em] text-slate-400">Model</span>
                  <select
                    value={selectedModel}
                    onChange={(event) => setSelectedModel(event.target.value)}
                    className="w-full rounded-2xl border border-white/10 bg-slate-900/80 px-4 py-3 text-sm text-white outline-none"
                  >
                    {(selectedProviderInfo?.models || []).map((model) => (
                      <option key={model} value={model}>{model}</option>
                    ))}
                  </select>
                </label>

                <label className="block">
                  <span className="mb-2 block text-xs uppercase tracking-[0.2em] text-slate-400">API key</span>
                  <input
                    type="password"
                    value={apiKeyInput}
                    onChange={(event) => setApiKeyInput(event.target.value)}
                    placeholder="Paste a provider key"
                    className="w-full rounded-2xl border border-white/10 bg-slate-900/80 px-4 py-3 text-sm text-white outline-none placeholder:text-slate-500"
                  />
                </label>

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <button
                    onClick={handleSaveKey}
                    disabled={llmBusy || !selectedProvider || !apiKeyInput.trim()}
                    className="rounded-2xl bg-cyan-300 px-4 py-3 text-sm font-semibold text-slate-950 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {llmBusy ? 'Working...' : 'Save Key'}
                  </button>
                  <button
                    onClick={handleApplyModel}
                    disabled={llmBusy || !selectedProvider || !selectedModel}
                    className="rounded-2xl border border-white/10 bg-white/[0.03] px-4 py-3 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    Use In Room
                  </button>
                </div>
              </div>
            ) : (
              <>
                <p className="font-semibold text-white">{activeTab} drawer placeholder</p>
                <p className="mt-2">
                  This extraction keeps the live room shell. People, artifacts, case state, and team surfaces can be expanded next.
                </p>
              </>
            )}
          </div>

          {statusMessage && (
            <div className={`mt-3 rounded-2xl border px-4 py-3 text-sm ${statusClassName}`}>
              {statusMessage}
            </div>
          )}

          <div className="mt-4 rounded-3xl border border-white/10 bg-slate-950/70 p-4">
            <p className="text-xs uppercase tracking-[0.25em] text-slate-400">Composer</p>
            <div className="mt-3 flex items-end gap-3">
              <textarea
                value={composerValue}
                onChange={(event) => setComposerValue(event.target.value)}
                placeholder={connectionState === 'connected' ? 'Send a live message to the room' : 'Connect to the room to send messages'}
                className="min-h-[64px] flex-1 resize-none rounded-3xl border border-white/10 bg-slate-900/80 px-4 py-4 text-sm text-white outline-none placeholder:text-slate-500"
              />
              <button
                onClick={handleSend}
                disabled={connectionState !== 'connected' || !composerValue.trim()}
                className="rounded-2xl bg-teal-400 px-4 py-4 text-sm font-semibold text-slate-950 disabled:cursor-not-allowed disabled:opacity-60"
              >
                Send
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
