import {StrictMode, useEffect, useState, type FormEvent} from 'react';
import {createRoot} from 'react-dom/client';
import {QueryClient, QueryClientProvider, useQuery} from '@tanstack/react-query';
import {BrowserRouter, Navigate, Route, Routes, useLocation} from 'react-router-dom';
import {registerSW} from 'virtual:pwa-register';
import ReaderApp from './ReaderApp';
import {APP_TITLE} from './labels';
import {api, ApiError} from './sdk';
import {ACCOUNT_KEY, getCachedAccount, setCachedAccount, type Account} from './sdk/private-cache';
import './tokens.css';
import './standalone.css';

const queries = new QueryClient({defaultOptions: {queries: {networkMode: 'offlineFirst'}}});
const sessionKey = ['session'] as const;

function clearReportQueries() {
  queries.removeQueries({queryKey: ['newsreader']});
}

async function readSession(signal: AbortSignal) {
  try {
    const account = await api<Account>('/api/auth/me', {signal});
    if (getCachedAccount()?.id !== account.id) clearReportQueries();
    await setCachedAccount(account);
    return account;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    if (error instanceof TypeError) {
      const cached = getCachedAccount();
      if (cached) return cached;
    }
    throw error;
  }
}

function Login({connectionError}: {connectionError: boolean}) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setBusy(true);
    setMessage('');
    try {
      const account = await api<Account>('/api/auth/login', {
        method: 'POST',
        json: {username: fields.get('username'), password: fields.get('password'), remember: fields.has('remember')},
      });
      await queries.cancelQueries({queryKey: sessionKey});
      clearReportQueries();
      await setCachedAccount(account);
      queries.setQueryData(sessionKey, account);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) setMessage('نام کاربری یا گذرواژه نادرست است.');
      else if (error instanceof ApiError && error.status === 429) setMessage('تعداد تلاش‌ها زیاد است. چند دقیقهٔ دیگر دوباره تلاش کنید.');
      else setMessage('ورود انجام نشد. اتصال را بررسی و دوباره تلاش کنید.');
    } finally {
      setBusy(false);
    }
  }

  return <main className="login">
    <form className="card" onSubmit={submit}>
      <h1>{APP_TITLE}</h1>
      <label className="field">نام کاربری<input name="username" autoComplete="username" required maxLength={40} dir="ltr"/></label>
      <label className="field">گذرواژه<input name="password" type="password" autoComplete="current-password" required maxLength={200} dir="ltr"/></label>
      <label className="remember"><input name="remember" type="checkbox"/>مرا به خاطر بسپار</label>
      {message ? <p className="err" role="alert">{message}</p> : connectionError && <p className="muted" role="status">اتصال به سرور برقرار نشد.</p>}
      <button className="btn" disabled={busy}>{busy ? 'در حال ورود…' : 'ورود'}</button>
    </form>
  </main>;
}

function App() {
  const location = useLocation();
  const session = useQuery({
    queryKey: sessionKey, queryFn: ({signal}) => readSession(signal),
    retry: false, networkMode: 'always', staleTime: 30_000, refetchInterval: 60_000,
  });
  const [signingOut, setSigningOut] = useState(false);
  const [logoutError, setLogoutError] = useState(false);

  useEffect(() => {
    function reset() {
      clearReportQueries();
      queries.setQueryData(sessionKey, null);
    }
    function storageChanged(event: StorageEvent) {
      if (event.key === ACCOUNT_KEY && event.oldValue !== event.newValue) {
        reset();
        void queries.invalidateQueries({queryKey: sessionKey});
      }
    }
    window.addEventListener('irannews:unauthorized', reset);
    window.addEventListener('storage', storageChanged);
    return () => {
      window.removeEventListener('irannews:unauthorized', reset);
      window.removeEventListener('storage', storageChanged);
    };
  }, []);

  async function logout() {
    setSigningOut(true);
    setLogoutError(false);
    try {
      await api('/api/auth/logout', {method: 'POST'});
      await queries.cancelQueries({queryKey: sessionKey});
      clearReportQueries();
      await setCachedAccount(null);
      queries.setQueryData(sessionKey, null);
    } catch {
      setLogoutError(true);
    } finally {
      setSigningOut(false);
    }
  }

  if (session.isPending) return <p className="session-status" role="status">در حال بررسی ورود…</p>;
  if (!session.data) return <Login connectionError={session.isError}/>;
  return <Routes>
    <Route path="/newsreader/*" element={<ReaderApp key={session.data.id} onLogout={logout} signingOut={signingOut} logoutError={logoutError}/>}/>
    <Route path="*" element={<Navigate to={'/newsreader' + location.search} replace/>}/>
  </Routes>;
}

registerSW({immediate: true});
createRoot(document.getElementById('root')!).render(
  <StrictMode><QueryClientProvider client={queries}><BrowserRouter><App/></BrowserRouter></QueryClientProvider></StrictMode>,
);
