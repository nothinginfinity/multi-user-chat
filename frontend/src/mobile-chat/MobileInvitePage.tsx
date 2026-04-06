import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';

import { acceptMobileInvite, previewMobileInvite } from './api';
import type { InvitePreviewResponse } from './types';

interface MobileInvitePageProps {
  codeOverride?: string;
}

export function MobileInvitePage({ codeOverride }: MobileInvitePageProps) {
  const navigate = useNavigate();
  const { code } = useParams<{ code: string }>();
  const resolvedCode = codeOverride || code;
  const [preview, setPreview] = useState<InvitePreviewResponse | null>(null);
  const [displayName, setDisplayName] = useState('');
  const [loading, setLoading] = useState(true);
  const [joining, setJoining] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function loadPreview() {
      if (!resolvedCode) {
        setError('Missing invite code');
        setLoading(false);
        return;
      }

      try {
        const result = await previewMobileInvite(resolvedCode);
        if (!cancelled) {
          setPreview(result);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to load invite');
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }

    loadPreview();
    return () => {
      cancelled = true;
    };
  }, [resolvedCode]);

  const handleJoin = async () => {
    if (!resolvedCode || !displayName.trim()) {
      setError('Add your display name to continue');
      return;
    }

    setJoining(true);
    setError(null);

    try {
      const result = await acceptMobileInvite(resolvedCode, displayName.trim());
      sessionStorage.setItem(`mobile-room-token:${result.room.room_id}`, result.participant_token);
      navigate(`/rooms/${result.room.room_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to join room');
    } finally {
      setJoining(false);
    }
  };

  return (
    <div className="min-h-screen bg-[linear-gradient(180deg,_#1f2937_0%,_#111827_100%)] text-white">
      <div className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-5 py-8">
        <div className="rounded-[28px] border border-white/10 bg-white/5 p-6 shadow-2xl backdrop-blur">
          {loading ? (
            <div className="space-y-4 text-center">
              <div className="mx-auto h-14 w-14 animate-spin rounded-full border-4 border-teal-300/40 border-t-teal-300" />
              <p className="text-sm text-slate-300">Loading invite...</p>
            </div>
          ) : error && !preview ? (
            <div className="space-y-4 text-center">
              <p className="text-sm uppercase tracking-[0.3em] text-rose-300">Invite error</p>
              <h1 className="text-2xl font-semibold">This invite is not available</h1>
              <p className="text-sm text-slate-300">{error}</p>
            </div>
          ) : preview ? (
            <div className="space-y-5">
              <div>
                <p className="text-sm uppercase tracking-[0.3em] text-teal-300">Join room</p>
                <h1 className="mt-3 text-3xl font-semibold">{preview.room_title}</h1>
                <p className="mt-2 text-sm leading-6 text-slate-300">{preview.room_topic}</p>
              </div>

              <div className="rounded-3xl border border-white/10 bg-slate-950/50 p-4">
                <p className="text-xs uppercase tracking-[0.25em] text-slate-400">Hosted by</p>
                <p className="mt-2 text-lg font-medium text-white">{preview.host_name}</p>
                <p className="mt-1 text-sm text-slate-400">Invite code {preview.invite.invite_code}</p>
              </div>

              <label className="block">
                <span className="mb-2 block text-sm text-slate-300">Display name</span>
                <input
                  value={displayName}
                  onChange={(event) => setDisplayName(event.target.value)}
                  className="w-full rounded-2xl border border-white/10 bg-slate-950/60 px-4 py-3 text-white outline-none placeholder:text-slate-500"
                  placeholder="Your name in the room"
                />
              </label>

              {error && (
                <div className="rounded-2xl border border-rose-400/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
                  {error}
                </div>
              )}

              <button
                onClick={handleJoin}
                disabled={joining}
                className="w-full rounded-2xl bg-teal-400 px-4 py-4 text-base font-semibold text-slate-950 transition hover:bg-teal-300 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {joining ? 'Joining room...' : 'Join room'}
              </button>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
