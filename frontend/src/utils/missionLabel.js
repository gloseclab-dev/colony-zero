export function missionLabel(task) {
  const shortId = task.id.slice(0, 8);
  const created = Date.parse(task.created_at);
  const timestamp = Number.isFinite(created) ? new Date(created).toLocaleString() : 'time unavailable';
  return `${task.title} · ${shortId} · ${timestamp}`;
}
