import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Clock,
  ArrowRight,
  CheckCircle2,
  AlertTriangle,
  ShieldAlert,
  MapPin,
} from 'lucide-react';
import { contestApi } from '../../api/contest';

export const ContestPage = () => {
  const navigate = useNavigate();
  const [activeTab, setActiveTab] = useState('problems'); // 'problems' | 'leaderboard'
  const [difficultyFilter, setDifficultyFilter] = useState('ALL');
  const [overview, setOverview] = useState(null);
  const [problems, setProblems] = useState([]);
  const [leaderboard, setLeaderboard] = useState([]);
  const [loading, setLoading] = useState(true);
  const [secondsLeft, setSecondsLeft] = useState(null);

  // Initial load + real-time polling (every 3 seconds) for live synchronization
  useEffect(() => {
    let isMounted = true;

    const fetchState = async (isInitial = false) => {
      try {
        const [ov, lb] = await Promise.all([
          contestApi.getContestOverview(),
          contestApi.getLeaderboard(),
        ]);

        if (!isMounted) return;

        setOverview(ov);
        setLeaderboard(lb || []);

        if (ov?.remainingSeconds !== undefined && ov?.remainingSeconds !== null) {
          setSecondsLeft(ov.remainingSeconds);
        }

        const isRoundActive = ov?.currentRound === 2 ? ov?.round2Active : ov?.round1Active;
        const isEligible = !ov?.isRestricted && !ov?.isDisqualified && !ov?.isEliminated && (!ov?.requireVenueCheck || ov?.isPresent);

        if (isRoundActive && isEligible) {
          const pr = await contestApi.getProblems();
          if (isMounted) setProblems(Array.isArray(pr) ? pr : []);
        } else {
          if (isMounted) setProblems([]);
        }
      } catch (err) {
        console.error('Contest sync error:', err);
      } finally {
        if (isInitial && isMounted) setLoading(false);
      }
    };

    fetchState(true);

    const pollInterval = setInterval(() => {
      fetchState(false);
    }, 3000);

    return () => {
      isMounted = false;
      clearInterval(pollInterval);
    };
  }, []);

  // 1-second local decrement for smooth countdown between polls
  useEffect(() => {
    if (secondsLeft === null || secondsLeft <= 0) return;

    const timer = setInterval(() => {
      setSecondsLeft((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);

    return () => clearInterval(timer);
  }, [secondsLeft]);

  const isRoundActive = overview
    ? (overview.currentRound === 2 ? overview.round2Active : overview.round1Active)
    : false;

  const isRestricted = Boolean(overview?.isRestricted);
  const isDisqualified = Boolean(overview?.isDisqualified);
  const isEliminated = Boolean(overview?.isEliminated);
  const isVenueCheckBlocked = Boolean(overview?.requireVenueCheck && !overview?.isPresent);
  const isTimeExpired = Boolean(overview?.isTimeExpired || (secondsLeft === 0 && overview?.roundStartTime));

  const filteredProblems = problems.filter((p) => {
    if (difficultyFilter === 'ALL') return true;
    return (p.difficulty || '').toUpperCase() === difficultyFilter;
  });

  const formatTimer = (seconds) => {
    if (seconds == null || isNaN(seconds)) return '--:--:--';
    const hrs = Math.floor(seconds / 3600);
    const mins = Math.floor((seconds % 3600) / 60);
    const secs = seconds % 60;
    return `${String(hrs).padStart(2, '0')}:${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
  };

  return (
    <div className="min-h-screen pt-28 pb-20 px-6 sm:px-12 lg:px-20 max-w-7xl mx-auto space-y-12 select-none">
      
      {/* Editorial Arena Header */}
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-6 border-b border-white/5 pb-8">
        <div className="space-y-3">
          {isDisqualified ? (
            <div className="flex items-center gap-3 text-xs font-cinematic uppercase tracking-[0.25em] text-red-400">
              <span className="w-1.5 h-1.5 rounded-full bg-red-500 animate-ping" />
              <span>Status: Disqualified // Access Terminated</span>
            </div>
          ) : isEliminated ? (
            <div className="flex items-center gap-3 text-xs font-cinematic uppercase tracking-[0.25em] text-red-400">
              <span className="w-1.5 h-1.5 rounded-full bg-red-500 animate-ping" />
              <span>Status: Eliminated // Access Terminated</span>
            </div>
          ) : isVenueCheckBlocked ? (
            <div className="flex items-center gap-3 text-xs font-cinematic uppercase tracking-[0.25em] text-amber-400">
              <span className="w-1.5 h-1.5 rounded-full bg-amber-500 animate-pulse" />
              <span>Status: Pending Venue Verification</span>
            </div>
          ) : isRestricted ? (
            <div className="flex items-center gap-3 text-xs font-cinematic uppercase tracking-[0.25em] text-red-400">
              <span className="w-1.5 h-1.5 rounded-full bg-red-500 animate-pulse" />
              <span>Restricted // Integrity Violation Flagged</span>
            </div>
          ) : isRoundActive ? (
            <div className="flex items-center gap-3 text-xs font-cinematic uppercase tracking-[0.25em] text-metallic-400">
              <span>Round {overview?.currentRound === 2 ? '02 · The Conquest' : '01 · The Search'}</span>
              <span className="w-1.5 h-1.5 rounded-full bg-[#00e575]" />
              <span className="text-[#00e575]">Live Engagement</span>
            </div>
          ) : (
            <div className="flex items-center gap-3 text-xs font-cinematic uppercase tracking-[0.25em] text-metallic-400">
              <span>Round {overview?.currentRound === 2 ? '02' : '01'} · Standing By</span>
              <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse" />
              <span className="text-amber-400">Locked // Standby for Tech Team Activation</span>
            </div>
          )}
          <h1 className="text-4xl sm:text-6xl font-cinematic font-normal text-white">
            The Competition Arena
          </h1>
          <p className="text-sm font-sans text-metallic-400 tracking-wide">
            Parsec 7.0 · IIT Dharwad Official Challenge Tier
          </p>
        </div>

        {/* Live Timer */}
        <div className={`flex items-center gap-4 px-6 py-3 rounded-sm bg-[#070b09] border ${
          isRestricted || isDisqualified || isEliminated
            ? 'border-red-500/40 text-red-400'
            : isRoundActive
            ? 'border-white/5'
            : 'border-white/5'
        }`}>
          <Clock className={`w-4 h-4 ${
            isRestricted || isDisqualified || isEliminated
              ? 'text-red-400'
              : isRoundActive
              ? 'text-[#00e575]'
              : 'text-amber-400'
          }`} />
          <div>
            <span className="text-[10px] font-sans uppercase tracking-[0.2em] text-metallic-500 block">
              {isEliminated ? 'Eliminated' : isRestricted ? 'Attempt' : isRoundActive ? 'Time Remaining' : 'Status'}
            </span>
            <span className="text-2xl font-cinematic font-light text-white tracking-widest">
              {isDisqualified || isEliminated
                ? 'REVOKED'
                : isRestricted
                ? 'LOCKED'
                : isRoundActive
                ? formatTimer(secondsLeft ?? overview?.remainingSeconds ?? overview?.roundDurationSeconds)
                : 'LOCKED'}
            </span>
          </div>
        </div>
      </div>

      {/* Security Alert: Restricted Attempt Notice */}
      {isRestricted && (
        <div className="p-6 rounded-sm bg-red-950/40 border border-red-500/40 text-red-200 flex flex-col md:flex-row items-start md:items-center justify-between gap-4 shadow-2xl">
          <div className="flex items-start gap-4">
            <ShieldAlert className="w-8 h-8 text-red-400 shrink-0 mt-0.5" />
            <div>
              <h3 className="text-sm font-cinematic uppercase tracking-[0.2em] text-red-300 font-bold">
                Security Alert // Quiz Attempt Restricted
              </h3>
              <p className="text-xs font-mono text-red-300/80 mt-1 max-w-2xl leading-relaxed">
                Tab or window switching has been detected during your active quiz ({overview?.switchCount || 1} incident(s) logged).
                Pursuant to competition integrity policy, problem solving is suspended until authorized by the organizers.
              </p>
              <div className="mt-2 text-[10px] font-mono text-red-400/90 uppercase tracking-widest">
                Action: Report to the venue organizer desk for review and session reactivation.
              </div>
            </div>
          </div>
          <div className="shrink-0 self-end md:self-center">
            <span className="px-4 py-2 rounded-sm bg-red-900/60 border border-red-500/50 text-red-200 text-xs font-cinematic uppercase tracking-widest">
              Awaiting Review
            </span>
          </div>
        </div>
      )}

      {/* Elimination Notice */}
      {isEliminated && (
        <div className="p-6 rounded-sm bg-red-950/60 border border-red-500 text-red-200 flex items-start gap-4 shadow-2xl">
          <ShieldAlert className="w-8 h-8 text-red-500 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <h3 className="text-sm font-cinematic uppercase tracking-[0.2em] text-red-300 font-bold">
              Competition Status // Eliminated
            </h3>
            <p className="text-xs font-mono text-red-300/80 leading-relaxed">
              Your squad has been eliminated from the BitHunt competition ({overview?.eliminatedReason || 'Administrative decision'}). Problem solving and quiz progression have been terminated.
            </p>
          </div>
        </div>
      )}

      {/* Venue Check Required Notice */}
      {isVenueCheckBlocked && !isEliminated && (
        <div className="p-6 rounded-sm bg-amber-950/40 border border-amber-500/40 text-amber-200 flex items-start gap-4 shadow-2xl">
          <MapPin className="w-8 h-8 text-amber-400 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <h3 className="text-sm font-cinematic uppercase tracking-[0.2em] text-amber-300 font-bold">
              Venue Attendance Required // Check-in Pending
            </h3>
            <p className="text-xs font-mono text-amber-300/80 leading-relaxed">
              Organizer security policy requires physical venue verification before quiz access is unlocked. Please visit the event registration desk to check in your team.
            </p>
          </div>
        </div>
      )}

      {/* Disqualification Notice */}
      {isDisqualified && (
        <div className="p-6 rounded-sm bg-red-950/60 border border-red-500 text-red-200 flex items-start gap-4 shadow-2xl">
          <ShieldAlert className="w-8 h-8 text-red-500 shrink-0 mt-0.5" />
          <div>
            <h3 className="text-sm font-cinematic uppercase tracking-[0.2em] text-red-300 font-bold">
              Competition Status // Disqualified
            </h3>
            <p className="text-xs font-mono text-red-300/80 mt-1 leading-relaxed">
              Your account or team has been disqualified from participating in the current round by the competition organizers.
            </p>
          </div>
        </div>
      )}

      {/* QR Clue Hunt entry point */}
      <button
        onClick={() => navigate('/hunt')}
        className="w-full flex items-center justify-between gap-4 px-6 py-4 rounded-sm border border-[#00e575]/30 hover:border-[#00e575] text-left cursor-pointer"
      >
        <span className="flex items-center gap-3 text-sm text-white">
          <MapPin className="w-4 h-4 text-[#00e575]" />
          Clue Hunt: open the clues the organizers have released to your team
        </span>
        <ArrowRight className="w-4 h-4 text-[#00e575]" />
      </button>

      {/* Navigation Tabs: Problems vs Standings */}
      <div className="flex flex-col sm:flex-row items-center justify-between gap-6 border-b border-white/5 pb-4">
        <div className="flex items-center gap-6">
          <button
            onClick={() => setActiveTab('problems')}
            className={`text-xs font-cinematic tracking-[0.2em] uppercase transition-all duration-300 py-1 relative ${
              activeTab === 'problems'
                ? 'text-white font-semibold'
                : 'text-metallic-500 hover:text-white'
            }`}
          >
            <span>Problems</span>
            {activeTab === 'problems' && (
              <span className="absolute bottom-0 inset-x-0 h-[1px] bg-[#00e575]" />
            )}
          </button>

          <button
            onClick={() => setActiveTab('leaderboard')}
            className={`text-xs font-cinematic tracking-[0.2em] uppercase transition-all duration-300 py-1 relative ${
              activeTab === 'leaderboard'
                ? 'text-white font-semibold'
                : 'text-metallic-500 hover:text-white'
            }`}
          >
            <span>Standings</span>
            {activeTab === 'leaderboard' && (
              <span className="absolute bottom-0 inset-x-0 h-[1px] bg-[#00e575]" />
            )}
          </button>
        </div>

        {/* Difficulty Filter */}
        {activeTab === 'problems' && isRoundActive && !isRestricted && !isDisqualified && !isEliminated && !isVenueCheckBlocked && (
          <div className="flex items-center gap-3 text-xs font-sans">
            <span className="text-metallic-500 uppercase tracking-wider text-[10px]">Tier:</span>
            {['ALL', 'ALPHA', 'GAMMA', 'OMEGA'].map((tier) => (
              <button
                key={tier}
                onClick={() => setDifficultyFilter(tier)}
                className={`px-3 py-1 rounded-sm text-[11px] font-cinematic tracking-wider transition-all ${
                  difficultyFilter === tier
                    ? 'bg-white text-black font-semibold'
                    : 'text-metallic-400 hover:text-white'
                }`}
              >
                {tier}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Tab 1: Problems List */}
      {activeTab === 'problems' && (
        <>
          {isDisqualified ? (
            <div className="py-20 text-center space-y-4 border-y border-white/5 bg-[#060908]/60 rounded-sm p-8">
              <div className="w-12 h-12 rounded-full bg-[#060908] border border-red-500/40 mx-auto flex items-center justify-center text-red-500 shadow-lg">
                <ShieldAlert className="w-6 h-6" />
              </div>
              <h3 className="text-2xl font-cinematic font-normal text-white">
                Arena Inaccessible // Disqualified
              </h3>
              <p className="text-xs font-mono text-metallic-400 max-w-lg mx-auto leading-relaxed">
                Your entry has been flagged and disqualified by the administrators. Contact the technical helpdesk at the venue.
              </p>
            </div>
          ) : isEliminated ? (
            <div className="py-20 text-center space-y-4 border-y border-white/5 bg-[#060908]/60 rounded-sm p-8">
              <div className="w-12 h-12 rounded-full bg-[#060908] border border-red-500/40 mx-auto flex items-center justify-center text-red-500 shadow-lg">
                <ShieldAlert className="w-6 h-6" />
              </div>
              <h3 className="text-2xl font-cinematic font-normal text-white">
                Arena Inaccessible // Squad Eliminated
              </h3>
              <p className="text-xs font-mono text-metallic-400 max-w-lg mx-auto leading-relaxed">
                Your squad has been eliminated from competition rounds. Problem viewing and submissions are disabled.
              </p>
            </div>
          ) : isVenueCheckBlocked ? (
            <div className="py-20 text-center space-y-4 border-y border-white/5 bg-[#060908]/60 rounded-sm p-8">
              <div className="w-12 h-12 rounded-full bg-[#060908] border border-amber-500/40 mx-auto flex items-center justify-center text-amber-400 shadow-lg">
                <MapPin className="w-6 h-6" />
              </div>
              <div className="eyebrow-inscriptional text-[10px] text-amber-400">
                Physical Attendance Verification Required
              </div>
              <h3 className="text-2xl font-cinematic font-normal text-white">
                Venue Attendance Check-In Required
              </h3>
              <p className="text-xs font-mono text-metallic-400 max-w-lg mx-auto leading-relaxed">
                Organizers have enabled venue verification. Please check in at the event registration desk. Once marked present, the quiz will become accessible immediately.
              </p>
            </div>
          ) : isRestricted ? (
            <div className="py-20 text-center space-y-4 border-y border-white/5 bg-[#060908]/60 rounded-sm p-8">
              <div className="w-12 h-12 rounded-full bg-[#060908] border border-red-500/40 mx-auto flex items-center justify-center text-red-400 shadow-lg">
                <AlertTriangle className="w-6 h-6" />
              </div>
              <div className="eyebrow-inscriptional text-[10px] text-red-400">
                Security Interlock Active · Problem Solving Disabled
              </div>
              <h3 className="text-2xl font-cinematic font-normal text-white">
                Quiz Locked Pending Organizer Review
              </h3>
              <p className="text-xs font-mono text-metallic-400 max-w-lg mx-auto leading-relaxed">
                When you navigated away or switched windows, your quiz was locked. Once an organizer confirms your session from the dashboard, this screen will automatically restore your problems and countdown.
              </p>
              <div className="pt-2 text-[10px] font-mono text-metallic-500 uppercase tracking-widest">
                Monitoring Status: <span className="text-red-400 font-bold">LOCKED ({overview?.switchCount || 1} INCIDENT)</span>
              </div>
            </div>
          ) : isTimeExpired ? (
            <div className="py-20 text-center space-y-4 border-y border-white/5 bg-[#060908]/60 rounded-sm p-8">
              <div className="w-12 h-12 rounded-full bg-[#060908] border border-amber-500/40 mx-auto flex items-center justify-center text-amber-400 shadow-lg">
                <Clock className="w-6 h-6" />
              </div>
              <h3 className="text-2xl font-cinematic font-normal text-white">
                Round Time Expired
              </h3>
              <p className="text-xs font-mono text-metallic-400 max-w-lg mx-auto leading-relaxed">
                The allotted time limit for Round {overview?.currentRound || 1} has elapsed. Submissions are no longer accepted for this round.
              </p>
            </div>
          ) : !isRoundActive ? (
            <div className="py-20 text-center space-y-4 border-y border-white/5 bg-[#060908]/60 rounded-sm p-8">
              <div className="w-12 h-12 rounded-full bg-[#060908] border border-amber-500/40 mx-auto flex items-center justify-center text-amber-400 shadow-lg">
                <Clock className="w-6 h-6" />
              </div>
              <div className="eyebrow-inscriptional text-[10px] text-metallic-400">
                Citadel Security Protocol · Access Suspended
              </div>
              <h3 className="text-2xl font-cinematic font-normal text-white">
                Arena Locked // Tech Team System Control
              </h3>
              <p className="text-xs font-mono text-metallic-400 max-w-lg mx-auto leading-relaxed">
                Round {overview?.currentRound || 1} has not been activated by the Tech Team yet.
                The terminal will automatically allow functionality once the organizers initiate the round.
              </p>
              <div className="pt-2 text-[10px] font-mono text-metallic-500 uppercase tracking-widest">
                System Status: <span className="text-amber-400 font-bold">INACTIVE</span>
              </div>
            </div>
          ) : filteredProblems.length === 0 ? (
            <div className="py-20 text-center space-y-3 border-y border-white/5 bg-[#060908]/40 rounded-sm p-8">
              <h3 className="text-xl font-cinematic text-white uppercase tracking-wider">
                No Questions Selected Yet
              </h3>
              <p className="text-xs font-mono text-metallic-400 max-w-md mx-auto">
                Round {overview?.currentRound || 1} is live, but no questions have been activated for this round by the organizers yet.
              </p>
            </div>
          ) : (
            <div className="divide-y divide-white/5 border-y border-white/5">
              {filteredProblems.map((problem) => (
                <div
                  key={problem.id}
                  className="py-8 flex flex-col md:flex-row md:items-center justify-between gap-6 group"
                >
                  <div className="space-y-2 max-w-3xl">
                    <div className="flex items-center gap-4 text-xs font-cinematic tracking-wider">
                      <span className="text-[#00e575]">{problem.code || `BH-Q${problem.id}`}</span>
                      <span className="text-metallic-500">·</span>
                      <span className="text-metallic-400 uppercase">{problem.difficulty || 'Alpha'}</span>
                      <span className="text-metallic-500">·</span>
                      <span className="text-white">{problem.points || 10} Points</span>
                    </div>

                    <h3 className="text-2xl font-cinematic font-normal text-white group-hover:text-[#00e575] transition-colors">
                      {problem.title || problem.content?.slice(0, 60)}
                    </h3>

                    <p className="text-sm text-metallic-400 font-sans leading-relaxed">
                      {problem.summary || problem.content}
                    </p>

                    {problem.tags && problem.tags.length > 0 && (
                      <div className="flex flex-wrap gap-3 pt-2 text-[11px] font-sans text-metallic-500">
                        {problem.tags.map((tag, i) => (
                          <span key={i}>#{tag}</span>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Action */}
                  <div className="flex items-center gap-8 shrink-0">
                    {problem.solvedCount !== undefined && (
                      <div className="text-right text-xs font-sans text-metallic-400 hidden sm:block">
                        <span className="text-white font-cinematic block">{problem.solvedCount} solved</span>
                        <span className="text-metallic-500 text-[11px]">{problem.accuracy || '100%'} accuracy</span>
                      </div>
                    )}

                    <button
                      onClick={() => navigate(`/contest/problem/${problem.id}`)}
                      className="px-6 py-3 rounded-sm bg-white/5 border border-white/15 hover:border-[#00e575] text-white hover:text-[#00e575] text-xs font-cinematic uppercase tracking-[0.2em] transition-all duration-300 flex items-center gap-2 cursor-pointer"
                    >
                      <span>Solve</span>
                      <ArrowRight className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {/* Tab 2: Leaderboard */}
      {activeTab === 'leaderboard' && (
        <div className="border border-white/5 rounded-sm bg-[#060908] overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-sans">
              <thead>
                <tr className="border-b border-white/5 text-[10px] font-cinematic text-metallic-500 uppercase tracking-[0.25em]">
                  <th className="py-4 px-6">Rank</th>
                  <th className="py-4 px-6">Squad</th>
                  <th className="py-4 px-6 text-center">Round 1</th>
                  <th className="py-4 px-6 text-center">Round 2</th>
                  <th className="py-4 px-6 text-right">Total Score</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {leaderboard.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-8 text-center text-metallic-500 font-mono text-xs">
                      No team standings recorded yet. Standings will populate as teams submit.
                    </td>
                  </tr>
                ) : (
                  leaderboard.map((row, idx) => (
                    <tr key={row.teamId || idx} className="hover:bg-white/[0.02] transition-colors">
                      <td className="py-4 px-6 font-cinematic font-normal text-white">
                        #{row.rank || idx + 1}
                      </td>
                      <td className="py-4 px-6 text-white font-medium flex items-center gap-2">
                        <span>{row.teamName || row.name}</span>
                        {row.verified && (
                          <CheckCircle2 className="w-3 h-3 text-[#00e575]" />
                        )}
                      </td>
                      <td className="py-4 px-6 text-center text-metallic-400">
                        {row.round1Score ?? 0}
                      </td>
                      <td className="py-4 px-6 text-center text-metallic-400">
                        {row.round2Score ?? 0}
                      </td>
                      <td className="py-4 px-6 text-right font-cinematic font-bold text-[#00e575]">
                        {row.totalScore ?? row.score ?? 0}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

    </div>
  );
};