import { useState } from 'react';
import { useNavigate } from 'react-router-dom';

import { createMobileRoom } from './api';

export function MobileRoomCreatePage() {
  const navigate = useNavigate();
  const [title, setTitle] = useState('Shared Strategy Room');
  const [topic, setTopic] = useState('Coordinate humans and agents in one mobile-first room.');
  const [hostName, setHostName] = useState('Host');
  const [agentName, setAgentName] = useState('Dragon Counsel');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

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

  return (
    <div className="min-h-screen bg-[radial-gradient(circle_at_top,_rgba(20,184,166,0.15),_transparent_40%),linear-gradient(180deg,_#07111f_0%,_#0f172a_45%,_#111827_100%)] text-white">
      <div className="mx-auto flex min-h-screen max-w-md flex-col px-5 py-8">
        <div className="mb-8">
          <p className="text-sm uppercase tracking-[0.3em] text-teal-300/80">multi-user-chat</p>
          <h1 className="mt-3 text-4xl font-semibold leading-tight">Create a shared room</h1>
          <p className="mt-3 text-sm leading-6 text-slate-300">
            Start a mobile-first room with humans, invite links, and agent participants.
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
            {submitting ? 'Creating room...' : 'Create room'}
          </button>
        </div>
      </div>
    </div>
  );
}
