export type Calendar = 'persian' | 'gregory';

const DAY_MS = 86_400_000;
export const FIRST_DAY = 0;
export const LAST_DAY = Date.UTC(9999, 11, 31) / DAY_MS;
const locales = {persian: 'fa-IR-u-ca-persian', gregory: 'fa-IR-u-ca-gregory-nu-latn'};
const dayLabels = {
  persian: new Intl.DateTimeFormat(locales.persian, {timeZone: 'UTC', dateStyle: 'long'}),
  gregory: new Intl.DateTimeFormat(locales.gregory, {timeZone: 'UTC', dateStyle: 'long'}),
};
const tehranParts = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Tehran', year: 'numeric', month: '2-digit', day: '2-digit',
});
const persianParts = new Intl.DateTimeFormat('fa-IR-u-ca-persian-nu-latn', {
  timeZone: 'UTC', year: 'numeric', month: 'numeric', day: 'numeric',
});

export function isoDay(day: number) {
  return new Date(day * DAY_MS).toISOString().slice(0, 10);
}

export function parseDay(value: string) {
  const day = Date.parse(value + 'T00:00:00Z') / DAY_MS;
  return Number.isInteger(day) && day >= FIRST_DAY && day <= LAST_DAY && isoDay(day) === value ? day : undefined;
}

export function calendarParts(day: number, calendar: Calendar) {
  const date = new Date(day * DAY_MS);
  if (calendar === 'gregory') {
    return {year: date.getUTCFullYear(), month: date.getUTCMonth() + 1, day: date.getUTCDate()};
  }
  const parts = persianParts.formatToParts(date);
  const part = (type: 'year' | 'month' | 'day') => Number(parts.find(p => p.type === type)?.value);
  return {year: part('year'), month: part('month'), day: part('day')};
}

export function firstOfMonth(year: number, month: number, calendar: Calendar) {
  if (calendar === 'gregory') return Date.UTC(year, month - 1, 1) / DAY_MS;
  // A Persian year begins in March of the Gregorian year 621 years ahead.
  // Find the first matching day with the same calendar rules used for display.
  let low = Date.UTC(year + 621, 0, 1) / DAY_MS;
  let high = Date.UTC(year + 623, 0, 1) / DAY_MS;
  const target = year * 12 + month;
  while (low < high) {
    const mid = Math.floor((low + high) / 2);
    const parts = calendarParts(mid, calendar);
    if (parts.year * 12 + parts.month < target) low = mid + 1;
    else high = mid;
  }
  return low;
}

export function tehranDay(timestamp: string | null) {
  if (timestamp === null || !timestamp.trim()) return '';
  const date = new Date(Number(timestamp) * 1000);
  if (!Number.isFinite(date.getTime())) return '';
  const parts = tehranParts.formatToParts(date);
  const part = (type: 'year' | 'month' | 'day') => parts.find(p => p.type === type)?.value;
  const value = [part('year'), part('month'), part('day')].join('-');
  return parseDay(value) === undefined ? '' : value;
}

export function dateLabel(day: number, calendar: Calendar) {
  return dayLabels[calendar].format(day * DAY_MS);
}

export function boundLabel(timestamp: string, calendar: Calendar) {
  const date = new Date(Number(timestamp) * 1000);
  if (!timestamp.trim() || !Number.isFinite(date.getTime())) return '';
  return new Intl.DateTimeFormat(locales[calendar], {
    timeZone: 'Asia/Tehran', dateStyle: 'medium', timeStyle: 'short',
  }).format(date);
}
