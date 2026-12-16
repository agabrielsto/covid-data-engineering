import type { History, HistoryRow } from './history';
import type { Snapshot } from './types';

const staticMode = import.meta.env.VITE_STATIC_DATA === 'true';
const base = import.meta.env.BASE_URL;

export async function loadSnapshot(signal: AbortSignal): Promise<Snapshot> {
  const response = await fetch(staticMode ? base + 'data/snapshot.json' : '/api/snapshot', {signal});
  if (!response.ok) throw new Error('Fonte indisponível');
  return response.json() as Promise<Snapshot>;
}

export async function loadHistory(codes: string[], signal: AbortSignal): Promise<History> {
  if (!staticMode) {
    const params = new URLSearchParams();
    codes.forEach(code => params.append('code', code));
    const response = await fetch('/api/country-history?' + params, {signal});
    if (!response.ok) throw new Error('Série indisponível');
    return response.json() as Promise<History>;
  }
  const entries = await Promise.all(codes.map(async code => {
    if (!/^[A-Za-z0-9_]{1,16}$/.test(code)) return [code, {status: 'unavailable', rows: []}] as const;
    const response = await fetch(base + 'data/history/' + encodeURIComponent(code) + '.json', {signal});
    if (response.status === 404) return [code, {status: 'unavailable', rows: []}] as const;
    if (!response.ok) throw new Error('Série indisponível');
    const data = await response.json() as [string, number | null, number | null, number | null][];
    const rows: HistoryRow[] = data.map(([date, total_cases, total_deaths, population]) =>
      ({date, total_cases, total_deaths, population}));
    return [code, {status: 'available', rows}] as const;
  }));
  return Object.fromEntries(entries) as History;
}
