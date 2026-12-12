export type Account = {id: number; username: string; name: string; is_admin: boolean};
export const ACCOUNT_KEY = 'irannews.account';
const CACHE_PREFIX = 'irannews-reports-';
const REPORT_PATH = /^\/api\/newsreader\/(reports|sources|saved)(\/|\?|$)/;

export function getCachedAccount(): Account | null {
  try {
    const account = JSON.parse(localStorage.getItem(ACCOUNT_KEY) ?? 'null');
    return account && Number.isSafeInteger(account.id) ? account : null;
  } catch {
    return null;
  }
}

export async function setCachedAccount(account: Account | null) {
  const previous = getCachedAccount();
  try {
    if (account) localStorage.setItem(ACCOUNT_KEY, JSON.stringify(account));
    else localStorage.removeItem(ACCOUNT_KEY);
  } catch {}
  if (previous && previous.id !== account?.id && 'caches' in window) {
    try { await caches.delete(CACHE_PREFIX + previous.id); } catch {}
  }
}

export async function privateFetch(path: string, init: RequestInit): Promise<Response> {
  const accountId = getCachedAccount()?.id;
  if (!accountId || (init.method ?? 'GET') !== 'GET' || !REPORT_PATH.test(path) || !('caches' in window)) {
    return fetch(path, init);
  }

  const cacheName = CACHE_PREFIX + accountId;
  const key = new URL(path, location.origin).href;
  const isCurrentAccount = () => getCachedAccount()?.id === accountId;
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    if (error instanceof TypeError && isCurrentAccount()) {
      try {
        const cache = await caches.open(cacheName);
        const hit = await cache.match(key);
        if (hit && isCurrentAccount()) return hit;
      } catch {}
    }
    throw error;
  }

  if (response.ok && isCurrentAccount()) {
    try {
      const snapshot = response.clone();
      const cache = await caches.open(cacheName);
      if (isCurrentAccount()) await cache.put(key, snapshot);
      if (!isCurrentAccount()) await caches.delete(cacheName);
      else {
        const keys = await cache.keys();
        await Promise.all(keys.slice(0, Math.max(0, keys.length - 100)).map(key => cache.delete(key)));
      }
    } catch {}
  }
  return response;
}
