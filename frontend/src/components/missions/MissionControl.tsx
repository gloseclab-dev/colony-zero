import { useEffect, useMemo, useState } from 'react';
import { api } from '../../api/client';
import { runtimeStore } from '../../state/runtimeStore';
import type { MemoryRecord, Mission, RuntimeEvent } from '../../types';
import { missionDurationSeconds, missionInferenceTelemetry } from '../../utils/inferenceTelemetry.js';
import { EmptyState, StatusPill } from '../common/JsonPanel';
import { JsonPanel } from '../common/JsonPanel';

function dateLabel(value?: string | null) {
  return value ? new Date(value).toLocaleString() : '—';
}

export function MissionControl({ tasks, events, memories }: {
  tasks: Mission[]; events: RuntimeEvent[]; memories: MemoryRecord[];
}) {
  const [selectedId, setSelectedId] = useState<string | null>(tasks[0]?.id ?? null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState('ALL');
  const [clock, setClock] = useState(Date.now());
  const missions = useMemo(() => tasks.filter((item) => filter === 'ALL' || item.status === filter), [tasks, filter]);
  const selected = tasks.find((item) => item.id === selectedId) ?? missions[0] ?? null;
  useEffect(() => {
    if (selected?.status !== 'RUNNING') return;
    const timer = window.setInterval(() => setClock(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [selected?.id, selected?.status]);
  const inference = selected ? missionInferenceTelemetry(events, selected.id) : null;
  const elapsed = missionDurationSeconds(selected, clock);

  async function launch() {
    setBusy(true); setError(null);
    try {
      const task = await api.runDemo();
      runtimeStore.upsert('tasks', task);
      setSelectedId(task.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Mission request failed');
    } finally { setBusy(false); }
  }

  async function cancel() {
    if (!selected) return;
    setBusy(true); setError(null);
    try { runtimeStore.upsert('tasks', await api.cancelTask(selected.id)); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Cancellation failed'); }
    finally { setBusy(false); }
  }

  const result = selected?.result;
  const summaries = result && typeof result.summaries === 'object' && result.summaries !== null
    ? result.summaries as Record<string, unknown> : {};
  const architect = typeof summaries.architect === 'object' && summaries.architect !== null
    ? summaries.architect as Record<string, unknown> : {};
  const mnemos = typeof summaries.mnemos === 'object' && summaries.mnemos !== null
    ? summaries.mnemos as Record<string, unknown> : {};
  const sourceIds = Array.isArray(result?.source_ids) ? result.source_ids : [];
  const memoryContexts = Array.isArray(result?.memory_contexts)
    ? result.memory_contexts as Array<Record<string, unknown>> : [];
  return <div className="view-stack">
    <div className="view-heading"><div><p className="eyebrow">OPERATIONS / TASK QUEUE</p><h1>Mission control</h1><p>Run and inspect bounded defensive work from the local synthetic corpus.</p></div>
      <button className="primary-action" type="button" onClick={launch} disabled={busy || tasks.some((task) => ['QUEUED', 'RUNNING'].includes(task.status))}>
        {busy ? 'PROCESSING…' : '＋ RUN SYNTHETIC REVIEW'}
      </button>
    </div>
    {error && <div className="inline-error" role="alert">{error}</div>}
    <div className="mission-layout">
      <section className="panel mission-list-panel">
        <div className="panel-heading"><div><span className="section-kicker">MISSION HISTORY</span><small>{tasks.length} persisted records</small></div>
          <select aria-label="Filter missions" value={filter} onChange={(event) => setFilter(event.target.value)}>
            {['ALL', 'QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED'].map((status) => <option key={status}>{status}</option>)}
          </select>
        </div>
        <div className="mission-list">
          {missions.map((task) => <button key={task.id} className={`mission-row ${selected?.id === task.id ? 'selected' : ''}`} onClick={() => setSelectedId(task.id)}>
            <div><strong>{task.title}</strong><span>{task.id.slice(0, 8)} · {dateLabel(task.created_at)}</span></div>
            <StatusPill status={task.status} />
          </button>)}
          {missions.length === 0 && <EmptyState title="No missions here" detail="Completed and active missions will appear in this persisted history." />}
        </div>
      </section>
      <section className="panel mission-detail-panel">
        {!selected ? <EmptyState title="Select a mission" detail="Choose a record or run a synthetic review to inspect its execution." /> : <>
          <div className="panel-heading detail-heading"><div><span className="section-kicker">MISSION DETAIL</span><h2>{selected.title}</h2><code>{selected.id}</code></div><StatusPill status={selected.status} /></div>
          <div className="detail-metrics">
            <div><span>DATASET</span><b>{String(selected.input?.dataset_id ?? '—')}</b></div>
            <div><span>EXECUTION</span><b>{elapsed == null || !Number.isFinite(elapsed) ? '—' : `${elapsed.toFixed(2)} s`}</b></div>
            <div><span>STARTED</span><b>{dateLabel(selected.started_at)}</b></div>
            <div><span>FINISHED</span><b>{dateLabel(selected.completed_at)}</b></div>
          </div>
          <div className="detail-metrics inference-overview" aria-label="Mission inference telemetry">
            <div><span>PROVIDER</span><b>{inference?.provider ?? 'No inference event'}</b></div>
            <div><span>MODEL</span><b>{inference?.model ?? '—'}</b></div>
            <div><span>LOGICAL CALLS</span><b>{inference?.logicalCalls ?? 0}</b></div>
            <div><span>PHYSICAL ATTEMPTS</span><b>{inference?.physicalAttempts ?? 0}</b></div>
            <div><span>RETRIES</span><b>{inference?.retries ?? 0}</b></div>
            <div><span>TOKENS</span><b>{inference ? `${inference.totalTokens} (${inference.inputTokens} in / ${inference.outputTokens} out)` : '—'}</b></div>
          </div>
          {inference?.agents.length ? <section className="inference-panel" aria-label="Per-agent inference history">
            <div className="panel-heading"><div><span className="section-kicker">AGENT INFERENCE</span><small>Persisted lifecycle events · retries included in attempt metrics</small></div></div>
            {inference.agents.map((item) => <article className="inference-row" key={item.agentId}>
              <div className="inference-agent"><b>{item.agentId.toUpperCase()}</b><StatusPill status={item.status} /><small>{item.provider ?? '—'} · {item.model ?? '—'}</small></div>
              <div><span>LATENCY</span><b>{item.latencyMs == null ? '—' : `${(item.latencyMs / 1000).toFixed(2)} s`}</b></div>
              <div><span>TOKENS IN / OUT</span><b>{item.inputTokens ?? '—'} / {item.outputTokens ?? '—'}</b></div>
              <div><span>RETRIES</span><b>{item.retryCount}</b></div>
              {item.failureType && <p className="inference-failure" role="alert">{item.failureType}{item.failureStage ? ` · ${item.failureStage}` : ''}{item.failureReason ? ` · ${item.failureReason}` : ''}</p>}
            </article>)}
          </section> : <section className="inference-panel"><EmptyState title="Waiting for inference telemetry" detail="Provider and agent metrics will appear when runtime inference events are persisted." /></section>}
          {['QUEUED', 'RUNNING'].includes(selected.status) && <button className="danger-action" onClick={cancel} disabled={busy}>CANCEL MISSION</button>}
          {result && <>
            <div className="result-summary"><span>STRUCTURED CONCLUSION</span><p>{String(result.conclusion ?? 'No summary reported.')}</p></div>
            <div className="evidence-list"><span className="section-kicker">EVIDENCE & SOURCES</span>
              <div>{sourceIds.map((source) => <span className="evidence-chip" key={String(source)}>{String(source)}</span>)}</div>
            </div>
            <JsonPanel title="STRUCTURED RESULT" value={result} />
            {result.summaries && <div className="detail-metrics synthesis-metrics">
              <div><span>ARCHITECT SYNTHESIS</span><b>{String(architect.summary ?? 'Not persisted')}</b></div>
              <div><span>MEMORY ID</span><b>{String(mnemos.memory_id ?? result.memory_id ?? 'Not persisted')}</b></div>
              <div><span>MEMORY PROVENANCE</span><b>{Array.isArray(mnemos.source_ids) ? mnemos.source_ids.join(' · ') : 'No source references'}</b></div>
              <div><span>PERSISTED MEMORY</span><b>{memories.some((memory) => memory.id === result.memory_id) ? 'CONFIRMED' : 'Not present in current snapshot'}</b></div>
            </div>}
            {memoryContexts.length > 0 && <section className="inference-panel" aria-label="Historical memory context references">
              <div className="panel-heading"><div><span className="section-kicker">HISTORICAL CONTEXT REFERENCES</span><small>Retrieval metadata only · historical memory was treated as untrusted</small></div></div>
              {memoryContexts.map((item) => <article className="inference-row" key={String(item.agent_id)}>
                <div><b>{String(item.agent_id ?? 'AGENT').toUpperCase()}</b><small>{Array.isArray(item.applied_scopes) ? item.applied_scopes.join(' + ') : 'no scope'}</small></div>
                <div><span>IN CONTEXT / CANDIDATES</span><b>{String(item.included_count ?? item.result_count ?? 0)} / {String(item.candidate_count ?? item.retrieved_count ?? 0)}</b></div>
                <div><span>PARTIAL / EXCLUDED</span><b>{String(item.partial_count ?? 0)} / {String(item.excluded_count ?? 0)}</b></div>
                <div><span>EST. TOKENS / BYTES</span><b>{String(item.estimated_tokens ?? '—')} / {String(item.context_size_bytes ?? '—')}</b></div>
                <div><span>STATUS</span><b>{String(item.disposition ?? '—')}</b></div>
                <div><span>MEMORY IDS</span><b>{Array.isArray(item.memory_ids) && item.memory_ids.length ? item.memory_ids.join(', ') : 'none'}</b></div>
              </article>)}
            </section>}
          </>}
          {!result && <EmptyState title="Result pending" detail="Structured output will be available when this mission finishes." />}
        </>}
      </section>
    </div>
  </div>;
}
