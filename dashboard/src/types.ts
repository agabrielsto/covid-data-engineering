export interface Country {
  country: string; code: string; continent: string; last_updated: string | null;
  total_cases: number | null; total_deaths: number | null; population: number | null;
  cases_per_million: number | null; deaths_per_million: number | null; fatality_rate: number | null;
}
export interface Continent extends Omit<Country, 'country' | 'code'> {
  reporting_entities: number | null; entities_with_cases: number | null; entities_with_deaths: number | null;
}
export interface Daily {
  date: string; new_cases: number | null; new_deaths: number | null;
  reporting_entities: number | null; entities_with_cases: number | null; entities_with_deaths: number | null;
}
export interface Quality { rows: number; distinct_keys: number; nulls: Record<string, number> }
export interface Snapshot {
  source: 'postgres' | 'parquet' | 'static';
  exported_at?: string;
  overview: {
    total_cases: number | null; total_deaths: number | null; population: number | null;
    cases_per_million: number | null; deaths_per_million: number | null; fatality_rate: number | null;
    countries: number; continents: number; last_observation: string | null;
  };
  countries: Country[]; continents: Continent[]; daily: Daily[];
  quality: Record<'countries' | 'continents' | 'daily', Quality>;
  pipeline: null | { run_id: string; generated_at: string; source_layer: string; outputs: Record<string, {rows: number}> };
}
export type Page = 'overview' | 'countries' | 'continents' | 'quality' | 'pipeline';
export type Metric = 'total_cases' | 'total_deaths' | 'cases_per_million' | 'deaths_per_million' | 'fatality_rate';
