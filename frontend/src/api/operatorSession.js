// The operator credential exists only in this page's memory.
let token = '';

export function setOperatorToken(value) {
  token = /^[A-Za-z0-9_-]{43,128}$/.test(value) ? value : '';
}

export function operatorHeaders() {
  return token ? { 'X-Colony-Operator-Token': token } : {};
}

export function operatorProtocols() {
  return token ? ['colony.v1', 'colony.auth.' + token] : ['colony.v1'];
}

export async function verifyOperator(value) {
  if (!/^[A-Za-z0-9_-]{43,128}$/.test(value)) return false;
  const response = await fetch('/api/v1/session', {
    headers: { 'X-Colony-Operator-Token': value }, redirect: 'error', cache: 'no-store',
  });
  if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) return false;
  return (await response.json()).status === 'authorized';
}
