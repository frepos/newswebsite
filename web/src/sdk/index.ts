import {getCachedAccount, privateFetch, setCachedAccount} from './private-cache';

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, init: RequestInit & {json?: unknown} = {}): Promise<T> {
  const {json, headers, ...rest} = init;
  const requestHeaders = new Headers(headers);
  requestHeaders.set('x-onei-client', '1');
  if (json !== undefined) requestHeaders.set('Content-Type', 'application/json');
  const account = getCachedAccount();
  const response = await privateFetch(path, {
    ...rest,
    credentials: 'same-origin',
    headers: requestHeaders,
    body: json === undefined ? rest.body : JSON.stringify(json),
  });
  if (response.status === 401 && account && getCachedAccount()?.id === account.id && !path.endsWith('/login')) {
    await setCachedAccount(null);
    window.dispatchEvent(new Event('irannews:unauthorized'));
  }
  if (!response.ok) throw new ApiError(response.status, await response.text());
  return response.status === 204 ? undefined as T : response.json();
}

export const faNum = (number: number) => number.toLocaleString('fa-IR');
const TZ = 'Asia/Tehran';
const seconds = (timestamp: number) => timestamp > 1e12 ? timestamp / 1000 : timestamp;

export function ago(timestamp: number, now = Date.now() / 1000): string {
  const elapsed = now - seconds(timestamp);
  if (elapsed < 90) return 'هم‌اکنون';
  if (elapsed < 3600) return `${faNum(Math.round(elapsed / 60))} دقیقه پیش`;
  if (elapsed < 86400) return `${faNum(Math.round(elapsed / 3600))} ساعت پیش`;
  if (elapsed < 2 * 86400) return 'دیروز';
  return new Intl.DateTimeFormat('fa-IR-u-ca-persian', {day: 'numeric', month: 'long', timeZone: TZ}).format(seconds(timestamp) * 1000);
}

export const fullDate = (timestamp: number) =>
  new Intl.DateTimeFormat('fa-IR-u-ca-persian', {dateStyle: 'long', timeStyle: 'short', timeZone: TZ}).format(seconds(timestamp) * 1000);

export {Icon, type IconName} from './Icon';
