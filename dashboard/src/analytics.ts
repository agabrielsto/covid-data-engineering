import type { Daily, Metric } from './types';

const number = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 1 });
const integer = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 });
const compact = new Intl.NumberFormat('pt-BR', { notation: 'compact', maximumFractionDigits: 1 });
export const fmt = (value: number | null | undefined, mode: 'number' | 'compact' | 'integer' | 'percent' = 'number') => {
  if (value == null || !Number.isFinite(value)) return '—';
  if (mode === 'percent') return number.format(value) + '%';
  return (mode === 'compact' ? compact : mode === 'integer' ? integer : number).format(value);
};
export const dateLabel = (value: string | null | undefined) => {
  if (!value) return '—';
  const d = new Date(value.length === 10 ? value + 'T12:00:00Z' : value);
  return Number.isNaN(d.valueOf()) ? '—' : new Intl.DateTimeFormat('pt-BR', { timeZone: 'UTC' }).format(d);
};
export const metricLabels: Record<Metric, string> = {
  total_cases: 'Casos acumulados', total_deaths: 'Mortes acumuladas',
  cases_per_million: 'Casos por milhão', deaths_per_million: 'Mortes por milhão', fatality_rate: 'Letalidade'
};
export function movingAverage(rows: Daily[], key: 'new_cases' | 'new_deaths'): (number | null)[] {
  const byDay = new Map(rows.map(r => [r.date, r[key]]));
  return rows.map(r => {
    const time = Date.parse(r.date + 'T00:00:00Z');
    const values = Array.from({length: 7}, (_, i) => byDay.get(new Date(time - i * 86400000).toISOString().slice(0, 10)));
    return values.every((v): v is number => v != null) ? values.reduce((a, b) => a + b, 0) / 7 : null;
  });
}
export function periodStart(end: string, days: number): string {
  return new Date(Date.parse(end + 'T00:00:00Z') - (days - 1) * 86400000).toISOString().slice(0, 10);
}
export function csvText(rows: Record<string, unknown>[]): string {
  if (!rows.length) return '';
  const keys = Object.keys(rows[0]);
  const cell = (value: unknown) => {
    let text = value == null ? '' : String(value);
    if (typeof value === 'string' && /^[=+@\t\r-]/.test(text)) text = "'" + text;
    return '"' + text.replaceAll('"', '""') + '"';
  };
  return [keys.map(cell).join(','), ...rows.map(row => keys.map(key => cell(row[key])).join(','))].join('\r\n');
}
export function downloadCsv(name: string, rows: Record<string, unknown>[]) {
  if (!rows.length) return;
  const url = URL.createObjectURL(new Blob(['\uFEFF' + csvText(rows)], {type: 'text/csv;charset=utf-8'}));
  const link = document.createElement('a'); link.href = url; link.download = name + '.csv'; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
