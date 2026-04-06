import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';

import { createMobileRoom, getMobileLlmProviders, saveMobileProviderKey } from './api';
import type { MobileLlmProvider } from './types';

export function MobileRoomCreatePage() {
  const navigate = useNavigate();
  const [title, setTitle] = useState('Shared Strategy Room');
  const [topic, setTopic] = useState('Coordinate humans and agents in one mobile-first room.');
  const [hostName, setHostName] = useState('Host');
  const [agentName, setAgentName] = useState('Dragon Counsel');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [providers, setProviders] = useState<MobileLlmProvider[]>([]);
  const [selectedProvider, setSelectedProvider] = useState('');
  const [selectedModel, setSelectedModel] = useState('');
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [aiBusy, setAiBusy] = useState(false);
  const [aiStatus, setAiStatus] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function loadProviders() {
      try {
        const result = await getMobileLlmProviders();
        if (cancelled) {
          return;
        }
        setProviders(result);
        const preferredProvider = result.find((provider) => provider.is_default) || result.find((provider) => provider.has_org_key) || result[0];
        if (preferredProvider) {
          setSelectedProvider(preferredProvider.id);
          setSelectedModel(preferredProvider.default_model || preferredProvider.models[0] || '');
          if (preferredProvider.has_org_key) {
            setAiStatus(`${preferredProvider.name} is already configured for this repo.`);
          }
        }
      } catch (err) {
        if (!cancelled) {
          setAiStatus(err instanceof Error ? err.message : 'Failed to load providers');
        }
      }
    }

    loadProviders();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!selectedProvider) {
      return;
    }
    const provider = providers.find((entry) => entry.id === selectedProvider);
    if (!provider) {
      return;
    }
    if (selectedModel && provider.models.includes(selectedModel)) {
      return;
    }
    const nextModel = provider.default_model || provider.models[0] || '';
    if (nextModel) {
      setSelectedModel(nextModel);
    }
  }, [providers, selectedModel, selectedProvider]);

  const selectedProviderInfo = providers.find((provider) => provider.id === selectedProvider) || null;

  const handleCreate = async () => {
    if (!title.trim() || !topic.trim() || !hostName.trim() || !agentName.trim()) {
      setError('Fill in the room basics before creating it.');
      return;
    }

    setSubmitting(true);
    setError(null);

    try {
      const result = await createMobileRoom({
        title: title.trim(),
        topic: topic.trim(),
        host_name: hostName.trim(),
        agent_name: agentName.trim(),
        llm_provider: selectedProvider || undefined,
        llm_model: selectedModel || undefined,
      });

      sessionStorage.setItem(`mobile-room-token:${result.room.room_id}`, result.host_token);
      sessionStorage.setItem(`mobile-room-invite:${result.room.room_id}`, result.invite_code);
      navigate(`/rooms/${result.room.room_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create room');
    } finally {
      setSubmitting(false);
    }
  };

  const handleSaveKey = async () => {
    if (!selectedProvider || !apiKeyInput.trim()) {
      setAiStatus('Choose a provider and paste a key first.');
      return;
    }

    setAiBusy(true);
    setAiStatus(null);

    try {
      await saveMobileProviderKey({ provider: selectedProvider, apiKey: apiKeyInput.trim() });
      setApiKeyInput('');
      setProviders((current) => current.map((provider) => (
        provider.id === selectedProvider ? { ...provider, has_org_key: true, available: true } : provider
      )));
      setAiStatus(`Saved ${selectedProvider} for host-owned room replies.`);
    } catch (err) {
      setAiStatus(err instanceof Error ? err.message : 'Failed to save provider key');
    } finally {
      setAiBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-[radial-gradient(circle_at_top,_rgba(20,184,166,0.15),_transparent_40%),linear-gradient(180deg,_#07111f_0%,_#0f172a_45%,_#111827_100%)] text-white">
      <div className="mx-auto flex min-h-screen max-w-md flex-col px-5 py-8">
        <div className="mb-8">
          <p className="text-sm uppercase tracking-[0.3em] text-teal-300/80">multi-user-chat</p>
          <h1 className="mt-3 text-4xl font-semibold leading-tight">Create a shared room</h1>
          <p className="mt-3 text-sm leading-6 text-slate-300">
            Start a room, set the host model, and hand a join link to another phone.
          </p>
        </div>

        <div className="space-y-4 rounded-[28px] border border-white/10 bg-white/5 p-5 shadow-2xl backdrop-blur">
          <label className="block">
            <span className="mb-2 block text-sm text-slate-300">Room title</span>
            <input
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              className="w-full rounded-2xl border border-white/10 bg-slate-950/60 px-4 py-3 text-white outline-none placeholder:text-slate-500"
            />
          </label>

          <label className="block">
            <span className="mb-2 block text-sm text-slate-300">Topic</span>
            <textarea
              value={topic}
              onChange={(event) => setTopic(event.target.value)}
              className="min-h-[120px] w-full rounded-2xl border border-white/10 bg-slate-950/60 px-4 py-3 text-white outline-none placeholder:text-slate-500"
            />
          </label>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <label className="block">
              <span className="mb-2 block text-sm text-slate-300">Host name</span>
              <input
                value={hostName}
                onChange={(event) => setHostName(event.target.value)}
                className="w-full rounded-2xl border border-white/10 bg-slate-950/60 px-4 py-3 text-white outline-none"
              />
            </label>

            <label className="block">
              <span className="mb-2 block text-sm text-slate-300">Primary agent</span>
              <input
                value={agentName}
                onChange={(event) => setAgentName(event.target.value)}
                className="w-full rounded-2xl border border-white/10 bg-slate-950/60 px-4 py-3 text-white outline-none"
              />
            </label>
          </div>

          <div className="rounded-[24px] border border-cyan-300/20 bg-cyan-400/5 p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-sm font-semibold text-white">AI setup</p>
                <p className="mt-1 text-sm leading-6 text-slate-300">
                  The host key is used for the whole room. Guests can talk to the model without adding their own key.
                </p>
              </div>
              {selectedProviderInfo?.has_org_key && (
                <span className="rounded-full border border-emerald-300/30 bg-emerald-400/10 px-3 py-1 text-[11px] font-medium text-emerald-200">
                  key ready
                </span>
              )}
            </div>

            <div className="mt-4 space-y-4">
              <label className="block">
                <span className="mb-2 block text-sm text-slate-300">Provider</span>
                <select
                  value={selectedProvider}
                  onChange={(event) => setSelectedProvider(event.target.value)}
                  className="w-full rounded-2xl border border-white/10 bg-slate-950/60 px-4 py-3 text-white outline-none"
                >
                  <option value="">Select provider</option>
                  {providers.map((provider) => (
                    <option key={provider.id} value={provider.id}>
                      {provider.icon || '🤖'} {provider.name}{provider.has_org_key ? ' • configured' : ''}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block">
                <span className="mb-2 block text-sm text-slate-300">Model</span>
                <select
                  value={selectedModel}
                  onChange={(event) => setSelectedModel(event.target.value)}
                  className="w-full rounded-2xl border border-white/10 bg-slate-950/60 px-4 py-3 text-white outline-none"
                >
                  {(selectedProviderInfo?.models || []).map((model) => (
                    <option key={model} value={model}>
                      {model}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block">
                <span className="mb-2 block text-sm text-slate-300">API key</span>
                <input
                  type="password"
                  value={apiKeyInput}
                  onChange={(event) => setApiKeyInput(event.target.value)}
                  placeholder={selectedProviderInfo?.has_org_key ? 'Optional: replace saved key' : 'Paste a host API key'}
                  className="w-full rounded-2xl border border-white/10 bg-slate-950/60 px-4 py-3 text-white outline-none placeholder:text-slate-500"
                />
              </label>

              <button
                onClick={handleSaveKey}
                disabled={aiBusy || !selectedProvider || !apiKeyInput.trim()}
                className="w-full rounded-2xl border border-cyan-300/30 bg-cyan-300 px-4 py-3 text-sm font-semibold text-slate-950 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {aiBusy ? 'Saving key...' : selectedProviderInfo?.has_org_key ? 'Replace saved key' : 'Save host key'}
              </button>

              {aiStatus && (
                <div className="rounded-2xl border border-cyan-300/20 bg-slate-950/40 px-4 py-3 text-sm text-cyan-100">
                  {aiStatus}
                </div>
              )}
            </div>
          </div>

          {error && (
            <div className="rounded-2xl border border-rose-400/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
              {error}
            </div>
          )}

          <button
            onClick={handleCreate}
            disabled={submitting}
            className="w-full rounded-2xl bg-teal-400 px-4 py-4 text-base font-semibold text-slate-950 transition hover:bg-teal-300 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {submitting ? 'Creating room...' : 'Create room and open chat'}
          </button>
        </div>
      </div>
    </div>
  );
}
