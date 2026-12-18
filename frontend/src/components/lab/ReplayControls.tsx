import { useEffect, useMemo, useRef, useState } from 'react';
import type { Agent, Mission } from '../../types';
import { loadReplay, replayAt, type ReplayTrack } from './replay';

export function useMissionReplay(identities: Agent[], tasks: Mission[]) {
  const [taskId, setTaskId] = useState<string | null>(null);
  const [track, setTrack] = useState<ReplayTrack | null>(null);
  const [cursor, setCursor] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const clock = useRef(0);
  useEffect(() => {
    let cancelled = false;
    setTrack(null); setCursor(0); setPlaying(false); setError(null);
    if (taskId) void loadReplay(taskId).then((result) => { if (!cancelled) setTrack(result); })
      .catch(() => { if (!cancelled) setError('Unable to load recorded mission events.'); });
    return () => { cancelled = true; };
  }, [taskId]);
  useEffect(() => {
    if (!playing || !track) return;
    clock.current = performance.now();
    const timer = window.setInterval(() => {
      const now = performance.now(), elapsed = Math.min(250, now - clock.current) * speed;
      clock.current = now;
      setCursor((current) => Math.min(track.duration, current + elapsed));
    }, 50);
    return () => window.clearInterval(timer);
  }, [playing, track, speed]);
  useEffect(() => { if (track && cursor >= track.duration) setPlaying(false); }, [cursor, track]);
  const task = tasks.find((item) => item.id === taskId) ?? null;
  const frame = useMemo(() => track && task ? replayAt(track, cursor, identities, task) : null, [track, cursor, identities, task]);
  function play() { if (!track || track.duration === 0) return; if (cursor >= track.duration) setCursor(0); setPlaying(true); }
  function seek(value: number) { setPlaying(false); setCursor(Math.max(0, Math.min(track?.duration ?? 0, value))); }
  function selectTask(id: string | null) { setTrack(null); setCursor(0); setPlaying(false); setTaskId(id); }
  return { taskId, setTaskId: selectTask, track, cursor, playing, speed, setSpeed, error, task, frame, play,
    pause: () => setPlaying(false), seek };
}

export function ReplayControls({ replay, tasks }: { replay: ReturnType<typeof useMissionReplay>; tasks: Mission[] }) {
  const { taskId, track, cursor } = replay;
  const eventIndex = track ? track.offsets.reduce((last, offset, i) => offset <= cursor ? i : last, -1) : -1;
  const event = eventIndex >= 0 ? track?.events[eventIndex] : undefined;
  return <section className="lab-replay panel" aria-label="Mission replay controls">
    <span className="lab-kicker">{taskId ? 'HISTORICAL REPLAY' : 'LIVE RUNTIME'}</span>
    <label>Recorded mission<select value={taskId ?? ''} onChange={(e) => replay.setTaskId(e.target.value || null)}>
      <option value="">Live mode</option>{tasks.filter((t) => ['COMPLETED', 'FAILED', 'CANCELLED'].includes(t.status))
        .map((t) => <option key={t.id} value={t.id}>{t.title} · {t.id.slice(0, 8)}</option>)}
    </select></label>
    {taskId && <>
      {replay.error && <p role="alert">{replay.error}</p>}
      {!track && !replay.error && <p>Loading recorded events…</p>}
      {track && <><div className="lab-replay-buttons">
        <button type="button" className="lab-button" onClick={replay.play} disabled={replay.playing}>Play</button>
        <button type="button" className="lab-button" onClick={replay.pause} disabled={!replay.playing}>Pause</button>
        <button type="button" className="lab-button" onClick={() => replay.seek(0)}>Restart</button>
      </div><label>Timeline<input type="range" min="0" max={Math.max(1, track.duration)} step="1" value={cursor}
        onChange={(e) => replay.seek(Number(e.target.value))} /></label>
      <label>Speed<select value={replay.speed} onChange={(e) => replay.setSpeed(Number(e.target.value))}>
        {[0.5, 1, 2, 4].map((v) => <option key={v} value={v}>{v}×</option>)}</select></label>
      <p>{(cursor / 1000).toFixed(2)} / {(track.duration / 1000).toFixed(2)} s · {track.events.length} events</p>
      <p>{event ? `#${event.sequence} · ${event.type} · ${event.occurred_at}` : 'No recorded event at cursor'}</p>
      {track.truncated && <p role="alert">History reached the replay limit. Later events may be missing.</p>}</>}
      <button type="button" className="lab-button" onClick={() => replay.setTaskId(null)}>Return to live</button>
    </>}
  </section>;
}
