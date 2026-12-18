export function reconnectDelay(attempt, baseDelay = 500, maximumDelay = 8000) {
  const boundedAttempt = Math.max(1, Math.floor(attempt));
  return Math.min(baseDelay * (2 ** Math.min(boundedAttempt - 1, 30)), maximumDelay);
}
