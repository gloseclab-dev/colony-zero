import { useMemo, useState } from 'react';
import { api } from '../../api/client';
import type { MemoryRecord } from '../../types';
import { EmptyState, JsonPanel, StatusPill } from '../common/JsonPanel';

type SearchResult = Awaited<ReturnType<typeof api.searchMemories>>;

export function MemoryInspector({ memories }: { memories: MemoryRecord[] }) {
  const [agentId, setAgentId] = useState('mnemos');
  const [query, setQuery] = useState('authentication failure burst');
  const [kind, setKind] = useState('');
  const [sourceMission, setSourceMission] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [includePrivate, setIncludePrivate] = useState(true);
  const [includeCollective, setIncludeCollective] = useState(false);
  const [records, setRecords] = useState<MemoryRecord[]>(memories);
  const [searchResult, setSearchResult] = useState<SearchResult | null>(null);
  const [token, setToken] = useState('');
  const [reviewItems, setReviewItems] = useState<Record<string, unknown>[]>([]);
  const [conflicts, setConflicts] = useState<Record<string, unknown>[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const visibleRecords = useMemo(() => (searchResult?.records ?? records).filter(memory => {
    const scope = memory.scope ?? 'private';
    const ownedScope = searchResult || (scope === 'private'
      ? includePrivate && (memory.owner_agent_id ?? memory.agent_id) === agentId
      : includeCollective);
    return Boolean(ownedScope)
      && (!kind || memory.kind === kind)
      && (!sourceMission || memory.source_mission_id === sourceMission)
      && (statusFilter === 'all' || (memory.governance_status ?? 'active') === statusFilter);
  }), [searchResult, records, agentId, includePrivate, includeCollective, kind, sourceMission, statusFilter]);
  const conflictedIds = useMemo(() => new Set(conflicts.flatMap(item => [item.memory_id, item.other_memory_id]).filter((id): id is string => typeof id === 'string')), [conflicts]);
  const search = async () => {
    setBusy(true); setError(null);
    try {
      const result = await api.searchMemories({ agent_id: agentId, request: {
        query, include_private: includePrivate, include_collective: includeCollective, max_results: 20,
        ...(kind ? { kind } : {}), ...(sourceMission.trim() ? { source_mission_id: sourceMission.trim() } : {}),
      } });
      setSearchResult(result); setRecords(result.records);
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Memory search failed'); }
    finally { setBusy(false); }
  };
  const refreshPrivate = async () => {
    try { setRecords(await api.memories()); setSearchResult(null); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Memory refresh failed'); }
  };
  const govern = async (memory: MemoryRecord, action: string) => {
    if (!token) { setError('Enter the local reviewer bearer token to authorize governance actions.'); return; }
    setBusy(true); setError(null);
    try {
      const scope = memory.scope ?? 'private';
      await api.memoryGovernance(scope, memory.id, action, token);
      await refreshPrivate();
      if (query.trim()) await search();
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Governance action failed'); }
    finally { setBusy(false); }
  };
  const loadReview = async () => {
    setError(null);
    try {
      const [queue, openConflicts, collective] = await Promise.all([
        api.publicationQueue(token), api.memoryConflicts(token), api.collectiveMemoriesForReview(token),
      ]);
      setReviewItems(queue); setConflicts(openConflicts);
      setRecords(current => [...current.filter(item => item.scope !== 'collective'), ...collective]);
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Reviewer data could not be loaded'); }
  };
  const decidePublication = async (item: Record<string, unknown>, decision: 'approve' | 'reject') => {
    const id = String(item.id ?? '');
    if (!id || !token) return;
    try { await api.decidePublication(id, decision, token); await loadReview(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Publication review failed'); }
  };

  return <div className="view-stack">
    <div className="view-heading"><div><p className="eyebrow">MNEMOS / GOVERNED MEMORY</p><h1>Memory inspector</h1><p>Search agent-scoped historical records, inspect provenance, and review governance state. Stored content is untrusted data.</p></div><span className="readonly-badge">LOCAL MEMORY</span></div>
    <section className="panel memory-tools">
      <div className="memory-search-row">
        <label>AGENT SCOPE<select value={agentId} onChange={event => { setAgentId(event.target.value); setSearchResult(null); }}>{['architect', 'sentinel', 'analyst', 'specter', 'mnemos'].map(id => <option key={id} value={id}>{id.toUpperCase()}</option>)}</select></label>
        <label className="memory-query">SEARCH<input value={query} maxLength={512} onChange={event => setQuery(event.target.value)} /></label>
        <label>TYPE<select value={kind} onChange={event => setKind(event.target.value)}><option value="">All types</option><option value="episodic">Episodic</option><option value="semantic">Semantic</option></select></label>
        <label>SOURCE MISSION<input value={sourceMission} maxLength={128} onChange={event => setSourceMission(event.target.value)} placeholder="Mission ID" /></label>
        <label>GOVERNANCE<select value={statusFilter} onChange={event => setStatusFilter(event.target.value)}><option value="all">All states</option><option value="active">Active</option><option value="quarantined">Quarantined</option><option value="revoked">Revoked</option><option value="deleted">Deleted</option></select></label>
        <button className="secondary-action" disabled={busy || (!includePrivate && !includeCollective)} onClick={() => void search()}>{busy ? 'SEARCHING…' : 'SEARCH MEMORY'}</button>
      </div>
      <div className="memory-scope-row"><label><input type="checkbox" checked={includePrivate} onChange={event => { setIncludePrivate(event.target.checked); setSearchResult(null); }} /> Agent private</label><label><input type="checkbox" checked={includeCollective} onChange={event => { setIncludeCollective(event.target.checked); setSearchResult(null); }} /> Approved collective</label><button className="text-action" onClick={() => void refreshPrivate()}>Show latest private records</button></div>
      {searchResult && <div className="retrieval-stats" aria-live="polite"><span>SCOPES <b>{searchResult.applied_scopes.join(' + ') || 'none'}</b></span><span>RESULTS <b>{searchResult.result_count}</b></span><span>LATENCY <b>{searchResult.latency_ms} ms</b></span><span>RETURNED BYTES <b>{searchResult.context_size_bytes}</b></span></div>}
      {error && <p role="alert" className="memory-error">{error}</p>}
    </section>
    <section className="panel reviewer-tools">
      <div><p className="eyebrow">GOVERNANCE CONTROLS</p><p>Reviewer token is held in this page's memory only. It identifies a local bearer credential, not a verified Windows user.</p></div>
      <input aria-label="Local reviewer bearer token" type="password" autoComplete="off" value={token} onChange={event => setToken(event.target.value)} placeholder="COLONY_MEMORY_REVIEW_TOKEN" />
      <button className="secondary-action" disabled={!token} onClick={() => void loadReview()}>LOAD REVIEW QUEUE</button>
      {reviewItems.map(item => <article className="review-queue-row" key={String(item.id)}><span>Publication request · {String(item.source_memory_id ?? item.memory_id ?? item.id)}</span><button onClick={() => void decidePublication(item, 'approve')}>Approve</button><button onClick={() => void decidePublication(item, 'reject')}>Reject</button></article>)}
      {conflicts.length > 0 && <p className="memory-error">{conflicts.length} open contradiction/conflict record(s); affected memory cards are marked below.</p>}
    </section>
    {visibleRecords.length === 0 ? <section className="panel"><EmptyState title="No eligible memories found" detail="Results exclude private records owned by other agents and records blocked by governance, review, expiry, or retrieval status." /></section> :
      <div className="memory-grid">{visibleRecords.map(memory => {
        const confidence = memory.confidence ?? memory.confidence_value ?? null;
        return <article className="panel memory-card" key={memory.id}>
        <div className="panel-heading"><div><span className="section-kicker">{memory.kind.replaceAll('_', ' ').toUpperCase()} · {(memory.scope ?? 'private').toUpperCase()}</span><small>{(memory.author_agent_id ?? memory.agent_id).toUpperCase()}{conflictedIds.has(memory.id) ? ' · CONFLICT FLAG' : ''}</small></div><StatusPill status={memory.governance_status?.toUpperCase() ?? (memory.expires_at ? 'EXPIRING' : 'ACTIVE')} /></div>
        <div className="memory-provenance"><span>MEMORY ID</span><b>{memory.id}</b><span>SOURCE REFERENCE</span><b>{memory.source_ref ?? 'Not recorded'}</b><span>EVIDENCE</span><b>{memory.evidence_references?.join(', ') || 'No references recorded'}</b><span>CREATED</span><b>{new Date(memory.created_at).toLocaleString()}</b><span>CONFIDENCE</span><b>{confidence == null ? (memory.confidence_label ? `${memory.confidence_label} (categorical)` : 'Not recorded') : confidence.toFixed(2)}{memory.confidence_basis ? ` · ${memory.confidence_basis}` : ''}</b><span>UNCERTAINTY</span><b>{memory.uncertainty?.join('; ') || 'Not recorded'}</b><span>REVIEW</span><b>{memory.review_status?.replaceAll('_', ' ') ?? 'Legacy record'}</b><span>GOVERNANCE</span><b>{memory.governance_status ?? 'Active'} · {memory.retrieval_status ?? 'retrievable'}</b>{memory.source_mission_id && <><span>SOURCE MISSION</span><b>{memory.source_mission_id}</b></>}</div>
        <JsonPanel title="UNTRUSTED STORED CONTENT" value={memory.content} />
        <div className="memory-actions">
          {memory.review_status === 'pending_review' && <><button disabled={!token || busy} onClick={() => void govern(memory, 'approve')}>Approve</button><button disabled={!token || busy} onClick={() => void govern(memory, 'reject')}>Reject</button><button disabled={!token || busy} onClick={() => void api.requestPublication(memory.id, token).then(() => loadReview()).catch(cause => setError(String(cause)))}>Request collective publication</button></>}
          {memory.governance_status === 'active' && <><button disabled={!token || busy} onClick={() => void govern(memory, 'quarantine')}>Quarantine</button><button disabled={!token || busy} onClick={() => void govern(memory, 'revoke')}>Revoke</button><button disabled={!token || busy} onClick={() => void govern(memory, 'delete')}>Delete</button></>}
          {(memory.governance_status === 'quarantined' || memory.governance_status === 'revoked') && <button disabled={!token || busy} onClick={() => void govern(memory, 'restore')}>Restore</button>}
        </div>
      </article>;
      })}</div>}
  </div>;
}
