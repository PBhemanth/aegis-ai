import React, { useEffect, useState } from 'react';
import App from './App';

export function PrivateGate() {
  const [state, setState] = useState<'loading' | 'unconfigured' | 'signed-out' | 'signed-in'>('loading');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    fetch('/api/private/status', {credentials:'same-origin'}).then(async r => {
      if (!r.ok) throw new Error('Could not check private access.');
      return r.json();
    }).then(data => { if (active) setState(!data.configured ? 'unconfigured' : data.signed_in ? 'signed-in' : 'signed-out'); })
      .catch(() => { if (active) { setError('Unable to reach Aegis. Please refresh and try again.'); setState('signed-out'); } });
    return () => { active = false; };
  }, []);

  const login = async (event: React.FormEvent) => {
    event.preventDefault(); setBusy(true); setError('');
    try {
      const response = await fetch('/api/private/login', {method:'POST', credentials:'same-origin', headers:{'Content-Type':'application/json'}, body:JSON.stringify({password})});
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Sign-in failed.');
      setPassword(''); setState('signed-in');
    } catch (err) { setError(err instanceof Error ? err.message : 'Sign-in failed.'); }
    finally { setBusy(false); }
  };
  const logout = async () => {
    setError('');
    try { const response = await fetch('/api/private/logout', {method:'POST', credentials:'same-origin'}); if (!response.ok) throw new Error('Could not sign out.'); setState('signed-out'); }
    catch (err) { setError(err instanceof Error ? err.message : 'Could not sign out.'); }
  };

  if (state === 'loading') return <div className="p-8 text-white">Checking access…</div>;
  if (state === 'signed-in') return <><div className="flex flex-wrap items-center justify-between gap-2 bg-slate-900 px-4 py-2 text-sm text-slate-200"><span>Private prototype · Google Drive and Calendar are temporarily disabled</span><button onClick={logout} className="rounded border border-slate-500 px-3 py-1">Sign out</button></div>{error && <p role="alert" className="bg-red-900 p-3 text-white">{error}</p>}<App /></>;
  return <main className="flex min-h-screen items-center justify-center bg-slate-950 px-4 text-white"><div className="w-full max-w-sm space-y-4 rounded-2xl border border-slate-700 bg-slate-900 p-6"><h1 className="text-2xl font-bold">Aegis AI</h1><p className="text-sm text-slate-300">Private prototype</p>{state === 'unconfigured' ? <p>Private access has not been configured. The owner needs to finish setup.</p> : <form onSubmit={login} className="space-y-4"><label className="block">Password<input className="mt-1 w-full rounded-lg border border-slate-600 bg-slate-800 p-2" type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} required maxLength={256}/></label><button disabled={busy} className="rounded-lg bg-cyan-600 px-4 py-2 font-semibold">{busy ? 'Signing in…' : 'Sign in'}</button></form>}{error && <p role="alert" className="text-red-300">{error}</p>}</div></main>;
}
