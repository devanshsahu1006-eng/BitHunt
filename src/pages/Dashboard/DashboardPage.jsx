import React, { useState, useEffect } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import { ArrowRight, ShieldCheck, ShieldAlert, Sliders, LogOut, UserMinus } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { contestApi } from '../../api/contest';
import { userApi } from '../../api/user';
import { TeamPanel } from './TeamPanel';

export const DashboardPage = () => {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const [overview, setOverview] = useState(null);
  const [dashboardData, setDashboardData] = useState(null);
  const [showLeaveModal, setShowLeaveModal] = useState(false);
  const [isLeaving, setIsLeaving] = useState(false);
  const [leaveError, setLeaveError] = useState('');

  // Live countdown to Parsec 7.0
  const [timeLeft, setTimeLeft] = useState({
    days: '24',
    hours: '14',
    minutes: '38',
    seconds: '19',
  });

  useEffect(() => {
    const timer = setInterval(() => {
      setTimeLeft((prev) => {
        let sec = parseInt(prev.seconds, 10) - 1;
        if (sec < 0) sec = 59;
        return {
          ...prev,
          seconds: sec < 10 ? `0${sec}` : `${sec}`,
        };
      });
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  // Poll contest overview & dashboard to keep real-time track of round activation, team status, and selection
  useEffect(() => {
    let isMounted = true;

    const fetchState = async () => {
      try {
        const [ovData, dashData] = await Promise.all([
          contestApi.getContestOverview(),
          userApi.getDashboard(),
        ]);
        if (isMounted) {
          if (ovData) setOverview(ovData);
          if (dashData) setDashboardData(dashData);
        }
      } catch (err) {
        console.error('Failed to sync contest state:', err);
      }
    };

    fetchState();
    const interval = setInterval(fetchState, 3000);

    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, []);

  const isRoundActive = overview
    ? (overview.currentRound === 2 ? overview.round2Active : overview.round1Active)
    : false;

  const teamInfo = dashboardData?.team || null;
  // The signed-in user object is from login time; prefer the live team.
  const teamName = dashboardData ? teamInfo?.name : user?.teamName;
  const isEliminated = Boolean(overview?.isEliminated || teamInfo?.isEliminated);
  const isSelected = Boolean(overview?.isSelected || teamInfo?.isSelected);
  const teamStatus = teamInfo?.selectionStatus || overview?.selectionStatus || 'ACTIVE';

  const handleConfirmLeave = async () => {
    setIsLeaving(true);
    setLeaveError('');
    try {
      await contestApi.leaveEvent();
      await logout();
      navigate('/');
    } catch (err) {
      setLeaveError(err.message || 'Failed to leave event. Please try again.');
      setIsLeaving(false);
    }
  };

  const dispatches = [
    {
      id: 1,
      date: 'Latest',
      tag: 'Platform',
      title: 'Competition Sandbox Active',
      text: 'Compilers for C++20, Python 3.11, Java 17, and Node.js are synchronized with test clusters.',
    },
    {
      id: 2,
      date: 'Notice',
      tag: 'Protocol',
      title: 'Round 01: The Search Parameters',
      text: 'Round 1 will feature multi-testcase evaluation with strict time complexity limits.',
    },
    {
      id: 3,
      date: 'Advisory',
      tag: 'Integrity',
      title: 'Zero Tolerance Plagiarism Verification',
      text: 'All submissions are parsed through automated algorithmic similarity engines.',
    },
  ];

  return (
    <div className="min-h-screen pt-28 pb-20 px-6 sm:px-12 lg:px-20 max-w-7xl mx-auto space-y-8 select-none">
      
      {/* Top Editorial Header */}
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-6 border-b border-white/5 pb-8">
        <div className="space-y-3">
          <div className="flex items-center gap-3 text-xs font-cinematic uppercase tracking-[0.25em] text-metallic-400">
            <span>Parsec 7.0 · Candidate Portal</span>
            <span className={`w-1.5 h-1.5 rounded-full ${isRoundActive ? 'bg-[#00e575] animate-ping' : 'bg-[#00e575]'}`} />
            <span className={isRoundActive ? 'text-[#00e575]' : 'text-[#00e575]'}>
              {isRoundActive ? 'Round Live · Arena Open' : 'Registration Confirmed'}
            </span>
          </div>
          <h1 className="text-4xl sm:text-5xl font-cinematic font-normal text-white">
            {user?.name || 'Hunter Candidate'}
          </h1>
          <p className="text-sm font-sans text-metallic-400 tracking-wide">
            Team: <span className="text-white">{teamName || 'Independent Hunter'}</span> · {user?.college || 'IIT Dharwad'}
          </p>
        </div>

        <div className="flex items-center gap-3 flex-wrap">
          {user?.role === 'developer' && (
            <a
              href="/developer/dashboard"
              className="px-5 py-3 rounded-sm bg-amber-500 text-black font-cinematic font-bold text-xs uppercase tracking-[0.2em] hover:bg-amber-400 transition-all duration-300 flex items-center gap-2"
            >
              <Sliders className="w-3.5 h-3.5" />
              <span>Organizer Console</span>
            </a>
          )}

          <button
            onClick={() => navigate('/contest')}
            disabled={isEliminated}
            className={`px-6 py-3 rounded-sm font-cinematic font-bold text-xs uppercase tracking-[0.2em] transition-all duration-300 cursor-pointer shadow-xl ${
              isEliminated
                ? 'bg-red-950/60 text-red-400 border border-red-500/30 cursor-not-allowed opacity-75'
                : isRoundActive
                ? 'bg-[#00e575] text-black hover:bg-white'
                : 'bg-white text-black hover:bg-[#00e575]'
            }`}
          >
            {isEliminated ? 'Arena Locked (Eliminated)' : isRoundActive ? 'Enter Arena (Live)' : 'Enter Arena'}
          </button>

          <button
            onClick={() => {
              logout();
              navigate('/');
            }}
            className="px-4 py-3 rounded-sm border border-white/10 text-xs font-cinematic text-metallic-400 hover:text-white uppercase tracking-[0.2em] transition-colors"
          >
            Sign Out
          </button>
        </div>
      </div>

      {/* Dynamic Team Status Alert: Eliminated */}
      {isEliminated && (
        <div className="p-5 rounded-sm bg-red-950/50 border border-red-500/40 text-red-200 flex items-start gap-4 shadow-xl">
          <ShieldAlert className="w-6 h-6 text-red-400 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <h4 className="text-xs font-cinematic uppercase tracking-[0.2em] text-red-300 font-bold">
              Team Status // Eliminated
            </h4>
            <p className="text-xs font-mono text-red-300/80 leading-relaxed">
              Your squad has been eliminated from the BitHunt competition ({teamInfo?.eliminatedReason || overview?.eliminatedReason || 'Administrative decision'}). Active challenge tiers are locked.
            </p>
          </div>
        </div>
      )}

      {/* Dynamic Team Status Alert: Selected for R2 */}
      {isSelected && !isEliminated && (
        <div className="p-5 rounded-sm bg-[#00e575]/10 border border-[#00e575]/40 text-[#00e575] flex items-start gap-4 shadow-xl">
          <ShieldCheck className="w-6 h-6 text-[#00e575] shrink-0 mt-0.5" />
          <div className="space-y-1">
            <h4 className="text-xs font-cinematic uppercase tracking-[0.2em] text-[#00e575] font-bold">
              Team Status // Qualified For Round 2
            </h4>
            <p className="text-xs font-mono text-metallic-300 leading-relaxed">
              Congratulations! Your squad has been officially selected to advance to Round 02: The Conquest. Stand by for the Tech Team to initiate Round 2.
            </p>
          </div>
        </div>
      )}

      <TeamPanel />

      {/* Grid: Profile Dossier & Event Countdown */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8">
        
        {/* Hunter Dossier */}
        <div className="lg:col-span-4 p-8 rounded-sm bg-[#070b09] border border-white/5 space-y-6 flex flex-col justify-between">
          <div className="space-y-6">
            <div className="flex items-center justify-between text-xs font-cinematic uppercase tracking-[0.25em] text-metallic-400 border-b border-white/5 pb-4">
              <span>Candidate Dossier</span>
              <span className={isEliminated ? 'text-red-400' : isSelected ? 'text-[#00e575]' : 'text-[#00e575]'}>
                {isEliminated ? 'Eliminated' : isSelected ? 'Selected' : 'Active'}
              </span>
            </div>

            <div className="space-y-4 font-sans text-xs">
              <div className="flex justify-between py-1 border-b border-white/5">
                <span className="text-metallic-500 uppercase tracking-wider">Candidate</span>
                <span className="text-white font-medium">{user?.name || 'Candidate'}</span>
              </div>
              <div className="flex justify-between py-1 border-b border-white/5">
                <span className="text-metallic-500 uppercase tracking-wider">Email</span>
                <span className="text-metallic-300">{user?.email || '—'}</span>
              </div>
              <div className="flex justify-between py-1 border-b border-white/5">
                <span className="text-metallic-500 uppercase tracking-wider">Institution</span>
                <span className="text-white">{user?.college || 'IIT Dharwad'}</span>
              </div>
              <div className="flex justify-between py-1 border-b border-white/5">
                <span className="text-metallic-500 uppercase tracking-wider">Squad</span>
                <span className="text-[#00e575] font-medium">{teamName || 'Solo Hunter'}</span>
              </div>
              <div className="flex justify-between py-1 border-b border-white/5">
                <span className="text-metallic-500 uppercase tracking-wider">Selection Status</span>
                <span className={`font-cinematic font-bold ${
                  isEliminated
                    ? 'text-red-400'
                    : isSelected
                    ? 'text-[#00e575]'
                    : 'text-cyan-400'
                }`}>
                  {teamStatus}
                </span>
              </div>
              <div className="flex justify-between py-1 border-b border-white/5">
                <span className="text-metallic-500 uppercase tracking-wider">Round Status</span>
                <span className={isRoundActive ? 'text-[#00e575] font-bold' : 'text-amber-400'}>
                  {isRoundActive ? 'Live in Arena' : 'Standing By'}
                </span>
              </div>
              <div className="flex justify-between py-1">
                <span className="text-metallic-500 uppercase tracking-wider">Attempt State</span>
                <span className={`font-semibold ${
                  overview?.isRestricted
                    ? 'text-red-400'
                    : overview?.isDisqualified
                    ? 'text-red-500'
                    : 'text-[#00e575]'
                }`}>
                  {overview?.isRestricted
                    ? 'Restricted'
                    : overview?.isDisqualified
                    ? 'Disqualified'
                    : overview?.attemptStatus || 'Ready'}
                </span>
              </div>
            </div>
          </div>

          {/* Dossier Footer Actions: Leave Event */}
          <div className="pt-6 border-t border-white/5 space-y-4">
            <div className="flex items-center gap-3 text-xs text-metallic-400">
              {overview?.isRestricted ? (
                <>
                  <ShieldAlert className="w-4 h-4 text-red-400 shrink-0" />
                  <span className="text-red-300">Attempt flagged for switch detection review</span>
                </>
              ) : isEliminated ? (
                <>
                  <ShieldAlert className="w-4 h-4 text-red-400 shrink-0" />
                  <span className="text-red-300">Participation revoked by organizers</span>
                </>
              ) : (
                <>
                  <ShieldCheck className="w-4 h-4 text-[#00e575] shrink-0" />
                  <span>Pass authorized for Round 0{overview?.currentRound || 1}</span>
                </>
              )}
            </div>

            <button
              onClick={() => setShowLeaveModal(true)}
              className="w-full py-2.5 px-3 rounded-sm bg-red-950/20 border border-red-500/20 hover:border-red-500/60 hover:bg-red-950/40 text-red-400 text-xs font-cinematic uppercase tracking-widest transition-all duration-200 flex items-center justify-center gap-2 cursor-pointer"
            >
              <UserMinus className="w-3.5 h-3.5" />
              <span>Leave Event</span>
            </button>
          </div>
        </div>

        {/* Countdown & Event Status */}
        <div className="lg:col-span-8 space-y-6">
          <div className="p-8 sm:p-10 rounded-sm bg-[#070b09] border border-white/5 space-y-8">
            <div className="flex items-center justify-between border-b border-white/5 pb-4">
              <span className="text-xs font-cinematic uppercase tracking-[0.25em] text-metallic-400">
                Championship Countdown
              </span>
              <span className="text-xs font-sans tracking-[0.2em] uppercase text-metallic-500">
                Team Parsec · IIT Dharwad
              </span>
            </div>

            {/* Countdown Digits */}
            <div className="grid grid-cols-4 gap-4 text-center">
              <div className="p-5 rounded-sm bg-[#040605] border border-white/5">
                <span className="text-3xl sm:text-5xl font-cinematic font-light text-white block">
                  {timeLeft.days}
                </span>
                <span className="text-[10px] font-sans tracking-[0.25em] uppercase text-metallic-500 mt-2 block">
                  Days
                </span>
              </div>
              <div className="p-5 rounded-sm bg-[#040605] border border-white/5">
                <span className="text-3xl sm:text-5xl font-cinematic font-light text-white block">
                  {timeLeft.hours}
                </span>
                <span className="text-[10px] font-sans tracking-[0.25em] uppercase text-metallic-500 mt-2 block">
                  Hours
                </span>
              </div>
              <div className="p-5 rounded-sm bg-[#040605] border border-white/5">
                <span className="text-3xl sm:text-5xl font-cinematic font-light text-white block">
                  {timeLeft.minutes}
                </span>
                <span className="text-[10px] font-sans tracking-[0.25em] uppercase text-metallic-500 mt-2 block">
                  Minutes
                </span>
              </div>
              <div className="p-5 rounded-sm bg-[#040605] border border-[#00e575]/20">
                <span className="text-3xl sm:text-5xl font-cinematic font-light text-[#00e575] block">
                  {timeLeft.seconds}
                </span>
                <span className="text-[10px] font-sans tracking-[0.25em] uppercase text-[#00e575] mt-2 block">
                  Seconds
                </span>
              </div>
            </div>
          </div>

          {/* Real-time Broadcast Feed */}
          <div className="p-8 rounded-sm bg-[#070b09] border border-white/5 space-y-6">
            <div className="flex items-center justify-between border-b border-white/5 pb-4">
              <span className="text-xs font-cinematic uppercase tracking-[0.25em] text-metallic-400">
                Official Contest Directives
              </span>
              <span className="text-[10px] font-mono text-[#00e575] uppercase tracking-widest">
                Realtime Feed
              </span>
            </div>

            <div className="space-y-4">
              {dispatches.map((item) => (
                <div
                  key={item.id}
                  className="p-4 rounded-sm bg-[#040605] border border-white/5 space-y-2 hover:border-[#00e575]/30 transition-colors"
                >
                  <div className="flex items-center justify-between text-[11px] font-cinematic">
                    <span className="text-[#00e575] tracking-wider uppercase">
                      [{item.tag}] {item.title}
                    </span>
                    <span className="text-metallic-500">{item.date}</span>
                  </div>
                  <p className="text-xs font-sans text-metallic-400 leading-relaxed">
                    {item.text}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>

      </div>

      {/* Leave Event Confirmation Modal */}
      {showLeaveModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-sm">
          <div className="max-w-md w-full bg-[#070b09] border border-red-500/40 rounded-sm p-6 space-y-6 shadow-2xl">
            <div className="flex items-center gap-3 text-red-400">
              <ShieldAlert className="w-6 h-6 shrink-0" />
              <h3 className="text-lg font-cinematic tracking-wider uppercase text-white font-bold">
                Confirm Leave Event
              </h3>
            </div>

            <p className="text-xs font-mono text-metallic-300 leading-relaxed">
              Are you sure you want to leave BitHunt? This action will permanently remove you from team{' '}
              <span className="text-white font-bold">{teamName || 'your team'}</span>, delete your candidate account from the event, and safely purge your submissions.
            </p>

            {leaveError && (
              <div className="p-3 rounded bg-red-950/80 border border-red-500/40 text-xs font-mono text-red-300">
                {leaveError}
              </div>
            )}

            <div className="flex items-center justify-end gap-3 pt-4 border-t border-white/5">
              <button
                type="button"
                onClick={() => setShowLeaveModal(false)}
                disabled={isLeaving}
                className="px-4 py-2 rounded-sm border border-white/10 text-xs font-cinematic text-metallic-400 hover:text-white uppercase tracking-wider cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleConfirmLeave}
                disabled={isLeaving}
                className="px-5 py-2 rounded-sm bg-red-600 hover:bg-red-500 text-white text-xs font-cinematic uppercase tracking-widest font-bold flex items-center gap-2 cursor-pointer shadow-lg"
              >
                {isLeaving ? 'Leaving Event...' : 'Confirm & Leave'}
              </button>
            </div>
          </div>
        </div>
      )}

    </div>
  );
};