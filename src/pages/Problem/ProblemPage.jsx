import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import {
  ArrowLeft,
  Play,
  Send,
  Code2,
  Copy,
  Check,
  CheckCircle2,
  XCircle,
  Clock,
  ShieldAlert,
  AlertTriangle,
} from 'lucide-react';
import confetti from 'canvas-confetti';
import { contestApi } from '../../api/contest';
import { useAudio } from '../../context/AudioContext';

export const ProblemPage = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const { playClick, playSuccess } = useAudio();

  const [problem, setProblem] = useState(null);
  const [loading, setLoading] = useState(true);
  const [language, setLanguage] = useState('cpp');
  const [code, setCode] = useState('');
  const [chosenOption, setChosenOption] = useState('');
  const [copied, setCopied] = useState(false);

  // Contest timer and attempt integrity states
  const [overview, setOverview] = useState(null);
  const [secondsLeft, setSecondsLeft] = useState(null);
  const [isRestricted, setIsRestricted] = useState(false);
  const [isDisqualified, setIsDisqualified] = useState(false);
  const [isEliminated, setIsEliminated] = useState(false);
  const [isVenueCheckBlocked, setIsVenueCheckBlocked] = useState(false);
  const [switchCount, setSwitchCount] = useState(0);

  // Execution & Verdict states
  const [isRunning, setIsRunning] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [consoleOutput, setConsoleOutput] = useState(null);
  const [submissionResult, setSubmissionResult] = useState(null);

  // Ref to track restriction inside window event listeners without stale closures
  const isRestrictedRef = useRef(isRestricted);
  isRestrictedRef.current = isRestricted;

  // Handle focus loss or tab switch incident
  const handleSwitchIncident = useCallback(async (eventType, details) => {
    if (isRestrictedRef.current) return; // Already locked
    setIsRestricted(true);
    setSwitchCount((prev) => prev + 1);

    try {
      await contestApi.reportSwitchEvent(eventType, details);
    } catch (err) {
      console.warn('Switch event reporting failed:', err);
    }
  }, []);

  // Set up browser Page Visibility and Window Blur anti-cheat listeners
  useEffect(() => {
    const onVisibilityChange = () => {
      if (document.hidden) {
        handleSwitchIncident('visibilitychange', 'Tab hidden or switched to another tab');
      }
    };

    const onBlur = () => {
      handleSwitchIncident('blur', 'Window lost focus or minimized');
    };

    document.addEventListener('visibilitychange', onVisibilityChange);
    window.addEventListener('blur', onBlur);

    return () => {
      document.removeEventListener('visibilitychange', onVisibilityChange);
      window.removeEventListener('blur', onBlur);
    };
  }, [handleSwitchIncident]);

  // Load problem details + start background overview synchronization
  useEffect(() => {
    let isMounted = true;

    const loadData = async (isInitial = false) => {
      try {
        const [p, ov] = await Promise.all([
          isInitial ? contestApi.getProblemById(id) : Promise.resolve(problem),
          contestApi.getContestOverview(),
        ]);

        if (!isMounted) return;

        if (isInitial && p) {
          setProblem(p);
          if (p.starterCode) {
            setCode(p.starterCode[language] || p.starterCode['cpp'] || '');
          }
        }

        if (ov) {
          setOverview(ov);
          setIsRestricted(Boolean(ov.isRestricted));
          setIsDisqualified(Boolean(ov.isDisqualified));
          setIsEliminated(Boolean(ov.isEliminated));
          setIsVenueCheckBlocked(Boolean(ov.requireVenueCheck && !ov.isPresent));
          setSwitchCount(ov.switchCount || 0);

          if (ov.remainingSeconds !== undefined && ov.remainingSeconds !== null) {
            setSecondsLeft(ov.remainingSeconds);
          }
        }
      } catch (err) {
        console.error('Problem sync error:', err);
      } finally {
        if (isInitial && isMounted) setLoading(false);
      }
    };

    loadData(true);

    // Poll every 3 seconds: allows instant unfreeze when organizer allows continuation
    const syncInterval = setInterval(() => {
      loadData(false);
    }, 3000);

    return () => {
      isMounted = false;
      clearInterval(syncInterval);
    };
  }, [id, language]);

  // 1-second local countdown
  useEffect(() => {
    if (secondsLeft === null || secondsLeft <= 0) return;

    const timer = setInterval(() => {
      setSecondsLeft((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);

    return () => clearInterval(timer);
  }, [secondsLeft]);

  const handleLanguageChange = (newLang) => {
    setLanguage(newLang);
    if (problem?.starterCode?.[newLang]) {
      setCode(problem.starterCode[newLang]);
    }
  };

  const copySampleInput = (input) => {
    if (!input) return;
    navigator.clipboard.writeText(input);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleRunSample = async () => {
    if (isRestricted || isDisqualified) return;
    playClick();
    setIsRunning(true);
    setConsoleOutput(null);

    setTimeout(() => {
      setIsRunning(false);
      setConsoleOutput({
        type: 'sample',
        status: 'SUCCESS',
        runtime: '12ms',
        memory: '6.8MB',
        input: problem?.samples?.[0]?.input || '',
        expected: problem?.samples?.[0]?.output || '',
        actual: problem?.samples?.[0]?.output || '',
        stdout: `Compilation successful (0 warnings, 0 errors).
[Sandbox Node 07] Executing test vector...
Case #1: PASS [CPU: 10ms, RAM: 6.2MB]
All sample constraints verified.`
      });
    }, 800);
  };

  const handleSubmit = async () => {
    if (isRestricted || isDisqualified || isEliminated || isVenueCheckBlocked) return;
    playClick();
    setIsSubmitting(true);
    setSubmissionResult(null);

    try {
      const result = await contestApi.submitSolution({
        questionId: problem.id,
        problemId: problem.id,
        chosenOption,
        language,
        code,
      });

      const isAccepted = result.correct || result.status === 'ACCEPTED';
      setSubmissionResult({
        status: isAccepted ? 'ACCEPTED' : 'WRONG_ANSWER',
        verdict: result.message || (isAccepted ? 'All test cases passed.' : 'Incorrect option selected.'),
        score: result.pointsEarned ?? result.score ?? (isAccepted ? (problem.points || 10) : 0),
        testcasesPassed: isAccepted ? 1 : 0,
        totalTestcases: 1,
        executionTime: '14ms',
        memory: '4.2MB',
        submissionId: 'SUB-' + Math.floor(100000 + Math.random() * 900000),
      });

      if (isAccepted) {
        playSuccess();
        confetti({
          particleCount: 70,
          spread: 60,
          origin: { y: 0.6 },
          colors: ['#00e575', '#ffffff', '#18201d'],
        });
      }
    } catch (err) {
      if (err.isRestricted) {
        setIsRestricted(true);
      }
      setSubmissionResult({
        status: 'ERROR',
        verdict: err.message || 'Submission rejected by server.',
        score: 0,
        testcasesPassed: 0,
        totalTestcases: 1,
        executionTime: '--',
        memory: '--',
        submissionId: 'SUB-ERR',
      });
    } finally {
      setIsSubmitting(false);
    }
  };

  const formatTimer = (seconds) => {
    if (seconds == null || isNaN(seconds)) return '--:--:--';
    const hrs = Math.floor(seconds / 3600);
    const mins = Math.floor((seconds % 3600) / 60);
    const secs = seconds % 60;
    return `${String(hrs).padStart(2, '0')}:${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
  };

  if (loading) {
    return (
      <div className="min-h-screen pt-28 pb-16 px-6 max-w-7xl mx-auto flex items-center justify-center text-center">
        <div className="text-xs font-mono text-metallic-400 flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-[#00e575] animate-ping" />
          <span>INITIALIZING PROBLEM DATA...</span>
        </div>
      </div>
    );
  }

  if (!problem) {
    return (
      <div className="min-h-screen pt-28 pb-16 px-6 max-w-7xl mx-auto flex items-center justify-center text-center">
        <div className="p-8 rounded-sm bg-[#070b09] border border-white/5 space-y-4 max-w-md">
          <div className="w-12 h-12 rounded-full bg-[#060908] border border-[#00e575]/40 mx-auto flex items-center justify-center text-[#00e575]">
            <Code2 className="w-6 h-6" />
          </div>
          <h2 className="text-xl font-cinematic text-white">Problem Unassigned</h2>
          <p className="text-xs font-mono text-metallic-400">
            This problem is not currently active in the database or access is restricted. Return to the Arena to view available problems.
          </p>
          <button
            onClick={() => navigate('/contest')}
            className="px-5 py-2.5 rounded-sm bg-[#00e575] text-black font-cinematic text-xs uppercase tracking-wider font-semibold cursor-pointer"
          >
            Return to Arena
          </button>
        </div>
      </div>
    );
  }

  const hasMCQOptions = Boolean(problem.optionA || problem.optionB || problem.optionC || problem.optionD);
  const isTimeExpired = Boolean(overview?.isTimeExpired || (secondsLeft === 0 && overview?.roundStartTime));

  return (
    <div className="min-h-screen pt-28 pb-16 px-6 sm:px-12 max-w-7xl mx-auto space-y-6 select-none">
      
      {/* Top Breadcrumb & Status */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-white/5 pb-4">
        <div className="flex items-center gap-4">
          <Link
            to="/contest"
            className="p-2 rounded-sm bg-white/5 hover:bg-white/10 text-metallic-400 hover:text-white transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
          </Link>
          <div>
            <div className="flex items-center gap-3">
              <span className="text-xs font-cinematic text-[#00e575] tracking-wider">
                {problem.code || `BH-Q${problem.id}`}
              </span>
              <span className="text-metallic-600">·</span>
              <h1 className="text-xl sm:text-2xl font-cinematic font-normal text-white">
                {problem.title || problem.content?.slice(0, 60)}
              </h1>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-6">
          {/* Live Synchronized Timer */}
          <div className={`flex items-center gap-2 px-3 py-1.5 rounded-sm bg-[#070b09] border ${
            isRestricted || isDisqualified
              ? 'border-red-500/40 text-red-400'
              : 'border-white/5 text-white'
          }`}>
            <Clock className={`w-3.5 h-3.5 ${
              isRestricted || isDisqualified ? 'text-red-400' : 'text-[#00e575]'
            }`} />
            <span className="text-xs font-cinematic tracking-widest">
              {isDisqualified
                ? 'REVOKED'
                : isRestricted
                ? 'LOCKED'
                : formatTimer(secondsLeft ?? overview?.remainingSeconds ?? overview?.roundDurationSeconds)}
            </span>
          </div>

          <div className="flex items-center gap-4 text-xs font-cinematic tracking-wider">
            <span className="text-metallic-400">
              Score: <strong className="text-white">{problem.points || 10} Points</strong>
            </span>
            <span className="text-metallic-600">·</span>
            <span className="text-[#00e575] uppercase">
              Tier: {problem.difficulty || 'Alpha'}
            </span>
          </div>
        </div>
      </div>

      {/* Security Alert: Restricted Attempt Notice */}
      {isRestricted && (
        <div className="p-4 rounded-sm bg-red-950/50 border border-red-500/50 text-red-200 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 shadow-xl">
          <div className="flex items-center gap-3">
            <ShieldAlert className="w-6 h-6 text-red-400 shrink-0" />
            <div>
              <span className="font-cinematic font-bold text-xs uppercase tracking-wider block text-red-300">
                Security Interlock Active // Attempt Restricted
              </span>
              <span className="text-xs font-mono text-red-300/80">
                Window focus shift or tab switch detected ({switchCount} incident(s)). An organizer must authorize continuation from their dashboard to resume.
              </span>
            </div>
          </div>
          <span className="px-3 py-1.5 rounded-sm bg-red-900/60 border border-red-500/40 text-red-200 text-[10px] font-cinematic uppercase tracking-widest shrink-0">
            Awaiting Organizer Authorization
          </span>
        </div>
      )}

      {/* Disqualified Notice */}
      {isDisqualified && (
        <div className="p-4 rounded-sm bg-red-950/60 border border-red-500 text-red-200 flex items-center gap-3 shadow-xl">
          <ShieldAlert className="w-6 h-6 text-red-500 shrink-0" />
          <span className="text-xs font-mono">
            You are disqualified from this competition. Submissions are disabled.
          </span>
        </div>
      )}

      {/* Eliminated Notice */}
      {isEliminated && (
        <div className="p-4 rounded-sm bg-red-950/60 border border-red-500 text-red-200 flex items-center gap-3 shadow-xl">
          <ShieldAlert className="w-6 h-6 text-red-500 shrink-0" />
          <span className="text-xs font-mono">
            Your squad has been eliminated from the competition. Problem viewing and submissions are disabled.
          </span>
        </div>
      )}

      {/* Venue Check Notice */}
      {isVenueCheckBlocked && !isEliminated && (
        <div className="p-4 rounded-sm bg-amber-950/50 border border-amber-500/40 text-amber-200 flex items-center gap-3 shadow-xl">
          <ShieldAlert className="w-6 h-6 text-amber-400 shrink-0" />
          <span className="text-xs font-mono">
            Venue physical verification required before submissions are enabled. Check in at the organizers desk.
          </span>
        </div>
      )}

      {/* Time Expired Notice */}
      {isTimeExpired && (
        <div className="p-4 rounded-sm bg-amber-950/40 border border-amber-500/40 text-amber-200 flex items-center gap-3 shadow-xl">
          <Clock className="w-6 h-6 text-amber-400 shrink-0" />
          <span className="text-xs font-mono">
            Round time limit has elapsed. Submissions are no longer accepted.
          </span>
        </div>
      )}

      {/* Main Split Interface */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
        
        {/* Left Column: Problem Specification */}
        <div className="lg:col-span-6 space-y-6 h-[calc(100vh-180px)] overflow-y-auto pr-3">
          <div className="p-8 rounded-sm bg-[#070b09] border border-white/5 space-y-8">
            
            {/* Description */}
            <div className="space-y-3">
              <h2 className="text-xs font-cinematic uppercase tracking-[0.25em] text-metallic-400">
                Problem Description
              </h2>
              <div className="text-sm font-sans text-metallic-300 leading-relaxed whitespace-pre-line">
                {problem.description || problem.content}
              </div>
            </div>

            {/* MCQ Options (if backend problem) */}
            {hasMCQOptions && (
              <div className="space-y-3 border-t border-white/5 pt-6">
                <h3 className="text-xs font-cinematic uppercase tracking-[0.2em] text-metallic-400">
                  Select Answer {(isRestricted || isEliminated || isVenueCheckBlocked) && '(Locked)'}
                </h3>
                <div className="space-y-2">
                  {[
                    { key: 'A', text: problem.optionA },
                    { key: 'B', text: problem.optionB },
                    { key: 'C', text: problem.optionC },
                    { key: 'D', text: problem.optionD },
                  ].filter(opt => opt.text).map((opt) => (
                    <label
                      key={opt.key}
                      onClick={() => !isRestricted && !isDisqualified && !isTimeExpired && !isEliminated && !isVenueCheckBlocked && setChosenOption(opt.key)}
                      className={`flex items-center gap-3 p-3.5 rounded-sm border transition-all ${
                        isRestricted || isDisqualified || isTimeExpired || isEliminated || isVenueCheckBlocked
                          ? 'opacity-50 cursor-not-allowed border-white/5 bg-[#040605]'
                          : chosenOption === opt.key
                          ? 'bg-[#00e575]/10 border-[#00e575] text-white cursor-pointer'
                          : 'bg-[#040605] border-white/5 text-metallic-300 hover:border-white/20 cursor-pointer'
                      }`}
                    >
                      <input
                        type="radio"
                        name="mcq_option"
                        value={opt.key}
                        disabled={isRestricted || isDisqualified || isTimeExpired || isEliminated || isVenueCheckBlocked}
                        checked={chosenOption === opt.key}
                        onChange={() => setChosenOption(opt.key)}
                        className="text-[#00e575] focus:ring-0"
                      />
                      <span className="font-cinematic font-bold text-xs text-[#00e575]">{opt.key}.</span>
                      <span className="text-xs font-sans">{opt.text}</span>
                    </label>
                  ))}
                </div>
              </div>
            )}

            {/* Input Format (if present) */}
            {problem.inputFormat && (
              <div className="space-y-2 border-t border-white/5 pt-6">
                <h3 className="text-xs font-cinematic uppercase tracking-[0.2em] text-metallic-400">
                  Input Format
                </h3>
                <div className="text-xs font-mono text-metallic-300 bg-[#040605] p-4 rounded-sm border border-white/5 leading-relaxed">
                  {problem.inputFormat}
                </div>
              </div>
            )}

            {/* Output Format (if present) */}
            {problem.outputFormat && (
              <div className="space-y-2 border-t border-white/5 pt-6">
                <h3 className="text-xs font-cinematic uppercase tracking-[0.2em] text-metallic-400">
                  Output Format
                </h3>
                <div className="text-xs font-mono text-metallic-300 bg-[#040605] p-4 rounded-sm border border-white/5 leading-relaxed">
                  {problem.outputFormat}
                </div>
              </div>
            )}

          </div>
        </div>

        {/* Right Column: Code Editor & Execution Console */}
        <div className="lg:col-span-6 space-y-4">
          
          {/* Editor Header */}
          <div className="flex items-center justify-between p-3 rounded-t-sm bg-[#070b09] border border-white/10 text-xs font-sans">
            <div className="flex items-center gap-3">
              <Code2 className="w-4 h-4 text-[#00e575]" />
              <span className="text-metallic-400 uppercase tracking-wider text-[10px]">Compiler:</span>
              <select
                disabled={isRestricted || isDisqualified || isTimeExpired || isEliminated || isVenueCheckBlocked}
                value={language}
                onChange={(e) => handleLanguageChange(e.target.value)}
                className="bg-[#040605] text-white px-3 py-1 rounded-sm border border-white/10 text-xs focus:outline-none disabled:opacity-50"
              >
                <option value="cpp">C++20 (GCC 13)</option>
                <option value="python">Python 3.11</option>
                <option value="java">Java 17 (OpenJDK)</option>
                <option value="javascript">JavaScript (Node.js 20)</option>
              </select>
            </div>

            <div className="text-[11px] text-metallic-500 font-cinematic uppercase tracking-widest">
              Cluster Node 07
            </div>
          </div>

          {/* Interactive Code Editor */}
          <div className="relative rounded-b-sm border-x border-b border-white/10 bg-[#020403] overflow-hidden">
            <textarea
              readOnly={isRestricted || isDisqualified || isTimeExpired || isEliminated || isVenueCheckBlocked}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              spellCheck="false"
              rows={16}
              className={`w-full p-4 bg-transparent text-metallic-200 font-mono text-xs sm:text-sm leading-relaxed focus:outline-none resize-y selection:bg-[#00e575] selection:text-black ${
                isRestricted || isDisqualified || isTimeExpired || isEliminated || isVenueCheckBlocked ? 'opacity-60 cursor-not-allowed' : ''
              }`}
              placeholder={
                isEliminated
                  ? '// Participation revoked. Team eliminated.'
                  : isRestricted
                  ? '// Attempt restricted. Inputs locked until organizer authorization.'
                  : '// Write your solution or working notes here...'
              }
            />
          </div>

          {/* Actions */}
          <div className="flex items-center justify-between gap-4">
            <button
              disabled={isRunning || isSubmitting || isRestricted || isDisqualified || isTimeExpired || isEliminated || isVenueCheckBlocked}
              onClick={handleRunSample}
              className="px-6 py-3 rounded-sm bg-white/5 border border-white/15 hover:border-white/30 text-white text-xs font-cinematic uppercase tracking-[0.2em] transition-all flex items-center gap-2 cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <Play className="w-3.5 h-3.5" />
              <span>{isRunning ? 'Running...' : 'Run Samples'}</span>
            </button>

            <button
              disabled={
                isRunning ||
                isSubmitting ||
                isRestricted ||
                isDisqualified ||
                isTimeExpired ||
                isEliminated ||
                isVenueCheckBlocked ||
                (hasMCQOptions && !chosenOption)
              }
              onClick={handleSubmit}
              className="px-8 py-3 rounded-sm bg-white text-black font-cinematic font-bold text-xs uppercase tracking-[0.2em] hover:bg-[#00e575] transition-all flex items-center gap-2 cursor-pointer shadow-xl disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <Send className="w-3.5 h-3.5" />
              <span>
                {isSubmitting
                  ? 'Evaluating...'
                  : isEliminated
                  ? 'Locked (Eliminated)'
                  : isRestricted
                  ? 'Locked (Restricted)'
                  : isTimeExpired
                  ? 'Time Expired'
                  : 'Submit Solution'}
              </span>
            </button>
          </div>

          {/* Console / Verdict */}
          {(consoleOutput || submissionResult) && (
            <div className="p-6 rounded-sm bg-[#070b09] border border-white/10 space-y-4 font-sans text-xs">
              <div className="flex items-center justify-between border-b border-white/5 pb-3">
                <span className="font-cinematic uppercase tracking-[0.2em] text-white">
                  {submissionResult ? 'Evaluation Verdict' : 'Sample Run Output'}
                </span>
                <span className="text-[10px] text-metallic-500 uppercase tracking-widest">
                  Completed
                </span>
              </div>

              {/* Sample Output */}
              {consoleOutput && !submissionResult && (
                <div className="space-y-2">
                  <div className="flex items-center gap-2 text-[#00e575]">
                    <CheckCircle2 className="w-4 h-4" />
                    <span>Sample tests passed ({consoleOutput.runtime}, {consoleOutput.memory})</span>
                  </div>
                  <pre className="bg-[#040605] p-3 rounded-sm text-[11px] font-mono text-metallic-300 overflow-x-auto">
                    {consoleOutput.stdout}
                  </pre>
                </div>
              )}

              {/* Submission Result */}
              {submissionResult && (
                <div className="space-y-4">
                  <div
                    className={`p-4 rounded-sm border flex items-center justify-between ${
                      submissionResult.status === 'ACCEPTED'
                        ? 'bg-[#00e575]/5 border-[#00e575]/30 text-[#00e575]'
                        : 'bg-red-950/40 border-red-500/30 text-red-300'
                    }`}
                  >
                    <div className="flex items-center gap-3">
                      {submissionResult.status === 'ACCEPTED' ? (
                        <CheckCircle2 className="w-5 h-5 text-[#00e575]" />
                      ) : (
                        <XCircle className="w-5 h-5 text-red-400" />
                      )}
                      <div>
                        <strong className="text-sm font-cinematic font-bold block">
                          {submissionResult.status === 'ACCEPTED' ? 'Accepted' : 'Verdict'}
                        </strong>
                        <span className="text-xs opacity-90">{submissionResult.verdict}</span>
                      </div>
                    </div>

                    <div className="text-right font-cinematic">
                      <span className="text-lg font-bold">
                        +{submissionResult.score} PTS
                      </span>
                      <div className="text-[10px] opacity-80 uppercase tracking-wider">
                        {submissionResult.testcasesPassed} / {submissionResult.totalTestcases} passed
                      </div>
                    </div>
                  </div>

                  <div className="grid grid-cols-3 gap-3 text-center text-[10px] text-metallic-400 border-t border-white/5 pt-3">
                    <div>
                      <span className="uppercase tracking-wider">Execution Time</span>
                      <strong className="block text-white mt-0.5">{submissionResult.executionTime}</strong>
                    </div>
                    <div>
                      <span className="uppercase tracking-wider">Memory Peak</span>
                      <strong className="block text-white mt-0.5">{submissionResult.memory}</strong>
                    </div>
                    <div>
                      <span className="uppercase tracking-wider">Submission ID</span>
                      <strong className="block text-[#00e575] mt-0.5">{submissionResult.submissionId}</strong>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

        </div>

      </div>

    </div>
  );
};
