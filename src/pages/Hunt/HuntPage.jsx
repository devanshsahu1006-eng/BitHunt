import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Camera, MapPin, CheckCircle2, XCircle } from 'lucide-react';
import { huntApi } from '../../api/hunt';
import { QrScanner } from './QrScanner';

// This page deliberately has no tab-switch anti-cheat: players walk around with
// phones, and camera prompts or screen locks would lock the whole team.

const BonusQuestion = ({ question, onAnswer }) => {
  const [choice, setChoice] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    await onAnswer(question.id, choice);
    setBusy(false);
  };

  return (
    <div className="space-y-3 border-t border-white/5 pt-4">
      <p className="text-sm font-sans text-white">
        {question.content} <span className="text-[#00e575] text-xs">({question.points} pts)</span>
      </p>
      <div className="grid sm:grid-cols-2 gap-2">
        {Object.entries(question.options).map(([key, text]) => {
          let style = 'border-white/10 text-metallic-400';
          if (question.answered && key === question.correctOption) style = 'border-[#00e575] text-[#00e575]';
          else if (question.answered && key === question.chosenOption) style = 'border-red-500/60 text-red-400';
          else if (!question.answered && key === choice) style = 'border-white text-white';
          return (
            <button
              key={key}
              type="button"
              disabled={question.answered || busy}
              onClick={() => setChoice(key)}
              className={`text-left text-xs px-4 py-3 rounded-sm border ${style}`}
            >
              {key}. {text}
            </button>
          );
        })}
      </div>
      {question.answered ? (
        <p className={`flex items-center gap-2 text-xs font-mono ${question.isCorrect ? 'text-[#00e575]' : 'text-red-400'}`}>
          {question.isCorrect ? <CheckCircle2 className="w-4 h-4" /> : <XCircle className="w-4 h-4" />}
          {question.isCorrect ? `Correct, +${question.points}` : 'Wrong answer'}
        </p>
      ) : (
        <button
          type="button"
          disabled={!choice || busy}
          onClick={submit}
          className="px-5 py-2 rounded-sm bg-white text-black text-xs font-cinematic uppercase tracking-[0.2em] disabled:opacity-30"
        >
          Lock Answer
        </button>
      )}
    </div>
  );
};

export const HuntPage = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [state, setState] = useState(null);
  const [scanning, setScanning] = useState(false);
  const [code, setCode] = useState('');
  const [notice, setNotice] = useState(null);
  const urlCodeUsed = useRef(false);

  const refresh = useCallback(async () => {
    try {
      setState(await huntApi.getState());
    } catch (err) {
      setNotice({ ok: false, text: err.message });
    }
  }, []);

  useEffect(() => {
    refresh();
    const poll = setInterval(refresh, 3000);
    return () => clearInterval(poll);
  }, [refresh]);

  const sendCode = useCallback(async (value) => {
    setScanning(false);
    try {
      const res = await huntApi.scan(value);
      setNotice({ ok: true, text: res.message });
      setCode('');
    } catch (err) {
      setNotice({ ok: false, text: err.message });
    }
    refresh();
  }, [refresh]);

  // Opened by the phone's own camera: /hunt?code=XXXX
  useEffect(() => {
    const fromUrl = searchParams.get('code');
    if (fromUrl && !urlCodeUsed.current) {
      urlCodeUsed.current = true;
      setSearchParams({}, { replace: true });
      sendCode(fromUrl);
    }
  }, [searchParams, setSearchParams, sendCode]);

  const answer = async (questionId, choice) => {
    try {
      await huntApi.submit(questionId, choice);
    } catch (err) {
      setNotice({ ok: false, text: err.message });
    }
    await refresh();
  };

  const drop = async (clueId) => {
    if (!window.confirm('Drop this clue? Your team can do this only once, and the new clue is worth 75% of the marks.')) return;
    setScanning(false);
    try {
      const res = await huntApi.drop(clueId);
      setNotice({ ok: true, text: res.message });
    } catch (err) {
      setNotice({ ok: false, text: err.message });
    }
    await refresh();
  };

  const clues = state?.clues || [];
  const canScan = clues.some((c) => !c.scanned && c.clue);

  return (
    <div className="min-h-screen pt-28 pb-20 px-6 max-w-3xl mx-auto space-y-8">
      <div className="space-y-2 border-b border-white/5 pb-6">
        <h1 className="text-4xl font-cinematic text-white">The Clue Hunt</h1>
        <p className="text-sm text-metallic-400">
          Follow a clue, scan the QR at that spot, then answer the bonus questions.
          Stay on this page while you move: leaving an open problem page locks your team.
        </p>
        {state && <p className="text-xs font-mono text-[#00e575]">Team score: {state.teamScore}</p>}
      </div>

      {notice && (
        <div role="status" className={`p-4 rounded-sm border text-sm ${notice.ok ? 'border-[#00e575]/40 text-[#00e575]' : 'border-red-500/40 text-red-300'}`}>
          {notice.text}
        </div>
      )}

      {!state && <p className="text-xs font-mono text-metallic-400">Loading clues...</p>}
      {state?.blocked && <p className="text-sm text-amber-300">{state.blocked}</p>}
      {state && !state.blocked && clues.length === 0 && (
        <p className="text-sm text-metallic-400">No clues yet. One appears after the organizers verify your coding solution.</p>
      )}

      {canScan && (
        <div className="space-y-3">
          <button
            type="button"
            onClick={() => { setNotice(null); setScanning((v) => !v); }}
            className="px-6 py-3 rounded-sm bg-white/5 border border-white/15 hover:border-[#00e575] text-white text-xs font-cinematic uppercase tracking-[0.2em] flex items-center gap-2"
          >
            <Camera className="w-4 h-4" />
            {scanning ? 'Close Camera' : 'Scan QR Code'}
          </button>
          {scanning && <QrScanner onResult={sendCode} />}
          <form
            onSubmit={(e) => { e.preventDefault(); if (code.trim()) sendCode(code); }}
            className="flex gap-2"
          >
            <input
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="Or type the code under the QR"
              className="flex-1 bg-[#060908] border border-white/10 rounded-sm px-4 py-2 text-sm text-white font-mono uppercase"
            />
            <button type="submit" className="px-5 rounded-sm border border-white/15 text-white text-xs uppercase">
              Verify
            </button>
          </form>
        </div>
      )}

      {[...clues].reverse().map((clue) => (
        <div key={clue.id} className="p-6 rounded-sm bg-[#060908] border border-white/10 space-y-4">
          <div className="flex items-center gap-3 text-[10px] font-cinematic uppercase tracking-[0.25em] text-metallic-400">
            <MapPin className="w-4 h-4 text-[#00e575]" />
            <span>{clue.label} · {clue.reduced ? '75% marks · ' : ''}{clue.done ? 'Completed' : clue.scanned ? `Checkpoint found · ${clue.topic}` : 'Find this checkpoint'}</span>
          </div>
          <p className="text-base text-white">
            {clue.clue}
          </p>
          {clue.questions.map((q) => (
            <BonusQuestion key={q.id} question={q} onAnswer={answer} />
          ))}
          {clue.canDrop && (
            <button type="button" onClick={() => drop(clue.id)} className="text-xs uppercase tracking-widest text-red-400">
              Drop this clue
            </button>
          )}
        </div>
      ))}
    </div>
  );
};
