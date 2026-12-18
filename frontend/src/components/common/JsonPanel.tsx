export function JsonPanel({ title, value }: { title: string; value: unknown }) {
  return <section className="json-panel"><header>{title}</header><pre>{JSON.stringify(value, null, 2)}</pre></section>;
}

export function EmptyState({ title, detail }: { title: string; detail: string }) {
  return <div className="empty-state"><span className="empty-marker" /><strong>{title}</strong><p>{detail}</p></div>;
}

export function StatusPill({ status }: { status: string }) {
  return <span className={`pill pill-${status.toLowerCase()}`}><i />{status.replaceAll('_', ' ')}</span>;
}
