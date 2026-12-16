export interface HistoryRow {
  date: string; total_cases: number | null; total_deaths: number | null; population: number | null;
}
export type History = Record<string, {status: 'available' | 'unavailable' | 'mismatch'; rows: HistoryRow[]}>;
export type HistoryMetric = 'total_cases' | 'total_deaths' | 'cases_per_million' | 'deaths_per_million';
export function historyValue(row: HistoryRow, metric: HistoryMetric): number | null {
  if (metric === 'total_cases' || metric === 'total_deaths') return row[metric];
  const value = metric === 'cases_per_million' ? row.total_cases : row.total_deaths;
  return value != null && row.population != null && row.population > 0 ? value / row.population * 1_000_000 : null;
}
