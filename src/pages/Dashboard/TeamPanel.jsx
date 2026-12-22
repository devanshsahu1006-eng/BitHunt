import React, { useCallback, useEffect, useState } from 'react';
import { Users, Lock } from 'lucide-react';
import { teamApi } from '../../api/team';

const inputClass = 'flex-1 min-w-0 bg-[#040605] border border-white/10 rounded-sm px-3 py-2 text-sm text-white';
const buttonClass =
  'px-4 py-2 rounded-sm border border-white/15 hover:border-[#00e575] text-white text-xs font-cinematic uppercase tracking-widest disabled:opacity-40';

export const TeamPanel = () => {
  const [state, setState] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [teamName, setTeamName] = useState('');
  const [email, setEmail] = useState('');

  const refresh = useCallback(async () => {
    try {
      setState(await teamApi.getState());
    } catch {
      // keep the last good state; the next poll retries
    }
  }, []);

  useEffect(() => {
    refresh();
    const poll = setInterval(refresh, 3000);
    return () => clearInterval(poll);
  }, [refresh]);

  const run = async (action, after) => {
    setBusy(true);
    setError('');
    try {
      setState(await action());
      after?.();
    } catch (err) {
      setError(err.message);
      refresh();
    }
    setBusy(false);
  };

  if (!state) return null;
  const { team, locked, invitations, pendingRequests, maxMembers } = state;

  const answerButtons = (request) => (
    <span className="flex gap-2 shrink-0">
      {!locked && (
        <button type="button" disabled={busy} className={buttonClass} onClick={() => run(() => teamApi.accept(request.id))}>
          Accept
        </button>
      )}
      <button type="button" disabled={busy} className={buttonClass} onClick={() => run(() => teamApi.decline(request.id))}>
        Decline
      </button>
    </span>
  );

  return (
    <div className="p-8 rounded-sm bg-[#070b09] border border-white/5 space-y-5">
      <div className="flex items-center justify-between border-b border-white/5 pb-4 text-xs font-cinematic uppercase tracking-[0.25em] text-metallic-400">
        <span className="flex items-center gap-2">
          <Users className="w-4 h-4 text-[#00e575]" />
          {team ? `${team.name} · ${team.members.length}/${maxMembers}` : 'Your Squad'}
        </span>
        {locked && (
          <span className="flex items-center gap-2 text-amber-400">
            <Lock className="w-3.5 h-3.5" /> Teams locked
          </span>
        )}
      </div>

      {error && <p className="text-xs font-mono text-red-300">{error}</p>}

      {team && (
        <>
          <ul className="space-y-2">
            {team.members.map((m) => (
              <li key={m.id} className="flex items-center justify-between gap-3 text-sm text-white">
                <span>
                  {m.name}
                  {m.isLeader && <span className="ml-2 text-[10px] uppercase text-[#00e575]">Leader</span>}
                  {m.isYou && <span className="ml-2 text-[10px] uppercase text-metallic-500">You</span>}
                </span>
                {team.isLeader && !m.isYou && !locked && (
                  <button
                    type="button"
                    disabled={busy}
                    className={buttonClass}
                    onClick={() => window.confirm(`Remove ${m.name}?`) && run(() => teamApi.kick(m.id))}
                  >
                    Remove
                  </button>
                )}
              </li>
            ))}
          </ul>

          {team.joinRequests.length > 0 && (
            <div className="space-y-2">
              <p className="text-xs uppercase text-metallic-400">Join requests</p>
              {team.joinRequests.map((r) => (
                <div key={r.id} className="flex items-center justify-between gap-3 text-sm text-white">
                  <span>{r.name} <span className="text-metallic-500">({r.email})</span></span>
                  {answerButtons(r)}
                </div>
              ))}
            </div>
          )}

          {team.isLeader && !locked && team.members.length < maxMembers && (
            <form
              className="flex gap-2"
              onSubmit={(e) => { e.preventDefault(); run(() => teamApi.invite(email), () => setEmail('')); }}
            >
              <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Invite a participant by email" className={inputClass} />
              <button type="submit" disabled={busy} className={buttonClass}>Invite</button>
            </form>
          )}
          {team.sentInvites.map((r) => (
            <p key={r.id} className="text-xs text-metallic-500">Invite pending: {r.name} ({r.email})</p>
          ))}

          {!locked && (
            <button
              type="button"
              disabled={busy}
              className="text-xs uppercase tracking-widest text-red-400"
              onClick={() => window.confirm('Leave this team?') && run(() => teamApi.leave())}
            >
              Leave team
            </button>
          )}
        </>
      )}

      {!team && (
        <>
          {invitations.map((r) => (
            <div key={r.id} className="flex items-center justify-between gap-3 text-sm text-white">
              <span>Invite from team <b>{r.teamName}</b></span>
              {answerButtons(r)}
            </div>
          ))}
          {pendingRequests.map((r) => (
            <p key={r.id} className="text-xs text-metallic-400">Waiting for the leader of {r.teamName} to accept you.</p>
          ))}
          {locked ? (
            <p className="text-sm text-amber-300">Round 1 has started, so teams can no longer change.</p>
          ) : (
            <form className="flex flex-wrap gap-2" onSubmit={(e) => e.preventDefault()}>
              <input value={teamName} onChange={(e) => setTeamName(e.target.value)} placeholder="Team name" className={inputClass} />
              <button type="button" disabled={busy || !teamName.trim()} className={buttonClass} onClick={() => run(() => teamApi.requestJoin(teamName), () => setTeamName(''))}>
                Request to join
              </button>
              <button type="button" disabled={busy || !teamName.trim()} className={buttonClass} onClick={() => run(() => teamApi.create(teamName), () => setTeamName(''))}>
                Create team
              </button>
            </form>
          )}
        </>
      )}
    </div>
  );
};
