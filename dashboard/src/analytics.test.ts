import { describe, expect, it } from 'vitest';
import { csvText, movingAverage, periodStart } from './analytics';
import type { Daily } from './types';

const row = (date: string, value: number | null): Daily => ({
  date, new_cases: value, new_deaths: null, reporting_entities: null,
  entities_with_cases: null, entities_with_deaths: null
});
describe('análise', () => {
  it('exige sete dias com valores para a média móvel', () => {
    const rows = Array.from({length: 7}, (_, i) => row('2022-01-0' + (i + 1), 7));
    expect(movingAverage(rows, 'new_cases')).toEqual([null, null, null, null, null, null, 7]);
    rows[3].new_cases = null;
    expect(movingAverage(rows, 'new_cases')[6]).toBeNull();
  });
  it('respeita dias ausentes e limites de período', () => {
    expect(movingAverage([row('2022-01-01', 3), row('2022-01-08', 3)], 'new_cases')[1]).toBeNull();
    expect(periodStart('2022-01-07', 7)).toBe('2022-01-01');
  });
  it('escapa CSV e neutraliza fórmulas em texto', () => {
    expect(csvText([{name: '=SUM(A1)', value: -2}])).toBe('"name","value"\r\n"\'=SUM(A1)","-2"');
  });
});
