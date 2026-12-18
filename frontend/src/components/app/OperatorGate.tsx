import { useState, type FormEvent, type ReactNode } from 'react';
import { setOperatorToken, verifyOperator } from '../../api/operatorSession.js';

export function OperatorGate({ children }: { children: ReactNode }) {
  const [authorized, setAuthorized] = useState(false);
  const [value, setValue] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function signIn(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      if (!await verifyOperator(value)) {
        setError('Authorization failed. Check the backend operator token and configuration.');
        return;
      }
      setOperatorToken(value);
      setValue('');
      setAuthorized(true);
    } catch {
      setError('The local backend could not be reached.');
    } finally {
      setBusy(false);
    }
  }
  if (authorized) return <>
    <button className="operator-signout" onClick={() => {
      setOperatorToken('');
      window.location.reload();
    }}>Lock laboratory</button>
    {children}
  </>;
  return <main className="app-shell">
    <section className="panel startup-panel operator-gate">
      <p className="eyebrow">COLONY ZERO / LOCAL ACCESS</p>
      <h1>Unlock laboratory</h1>
      <p>Enter the operator token configured for the backend. It stays in this page's memory.</p>
      <form onSubmit={event => void signIn(event)}>
        <label>Operator token
          <input type="password" autoComplete="off" value={value}
            onChange={event => setValue(event.target.value)} required />
        </label>
        <button className="secondary-action" disabled={busy || !value}>Unlock</button>
      </form>
      {error && <p role="alert">{error}</p>}
    </section>
  </main>;
}
