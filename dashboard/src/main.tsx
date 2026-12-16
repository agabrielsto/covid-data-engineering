import React, { useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Activity, ArrowDownToLine, ArrowRight, BarChart3, CheckCircle2, ChevronRight, CircleAlert, Database, Globe2, HeartPulse, Layers3, MapPin, Network, Search, ShieldCheck, Skull, Waves } from 'lucide-react';
const Trend = React.lazy(() => import('./Charts').then(m => ({default: m.Trend})));
const WorldMap = React.lazy(() => import('./Charts').then(m => ({default: m.WorldMap})));
const CountryTrend = React.lazy(() => import('./Charts').then(m => ({default: m.CountryTrend})));
import type { History, HistoryMetric } from './history';
import { dateLabel, downloadCsv, fmt, metricLabels, periodStart } from './analytics';
import type { Country, Continent, Daily, Metric, Page, Snapshot } from './types';
import './styles.css';

const pages: {id: Page; label: string; icon: typeof Globe2; description: string}[] = [
  {id: 'overview', label: 'Visão global', icon: Globe2, description: 'Panorama epidemiológico'},
  {id: 'countries', label: 'Países', icon: MapPin, description: 'Análise por país'},
  {id: 'continents', label: 'Continentes', icon: BarChart3, description: 'Comparação continental'},
  {id: 'quality', label: 'Qualidade dos dados', icon: ShieldCheck, description: 'Cobertura da camada Gold'},
  {id: 'pipeline', label: 'Pipeline', icon: Network, description: 'Linhagem e processamento'}
];
const getPage = (): Page => pages.find(p => '#' + p.id === window.location.hash)?.id ?? 'overview';
const asRows = (rows: (Country | Continent | Daily)[]) => rows as unknown as Record<string, unknown>[];

function App() {
  const [page, setPage] = useState<Page>(getPage);
  const [data, setData] = useState<Snapshot | null>(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [selectedCode, setSelectedCode] = useState('');
  useEffect(() => {
    const update = () => setPage(getPage());
    window.addEventListener('hashchange', update);
    return () => window.removeEventListener('hashchange', update);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setError(false);
    fetch('/api/snapshot', {signal: controller.signal})
      .then(r => {if (!r.ok) throw new Error('Fonte indisponível'); return r.json() as Promise<Snapshot>;})
      .then(setData)
      .catch(e => {if (e.name !== 'AbortError') setError(true);});
    return () => controller.abort();
  }, [attempt]);
  const selectCountry = (code: string) => {setSelectedCode(code); window.location.hash = 'countries';};
  const current = pages.find(p => p.id === page)!;
  return <div className="app-shell">
    <aside className="sidebar">
      <a className="brand" href="#overview" aria-label="COVID Analytics, início">
        <span className="brand-mark"><Activity size={25} strokeWidth={2}/></span>
        <span><strong>COVID Analytics</strong><small>Observatório de dados</small></span>
      </a>
      <div className="nav-heading">Explorar</div>
      <nav aria-label="Navegação principal" className="nav">
        {pages.map(({id, label, icon: Icon}) => <a key={id} href={'#' + id} className={page === id ? 'active' : ''} aria-current={page === id ? 'page' : undefined}>
          <Icon size={18} strokeWidth={1.8}/><span>{label}</span>
        </a>)}
      </nav>
      <div className="sidebar-foot">
        <div className="source-card"><span className="source-icon"><Layers3 size={18}/></span><div><strong>Camada Gold</strong><small>{data ? (data.source === 'postgres' ? 'PostgreSQL' : 'Parquet local') : 'Aguardando fonte'}</small></div></div>
        <span className="foot-note">Dados históricos · OWID</span>
      </div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="breadcrumb"><span>Observatório</span><ChevronRight size={15}/><strong>{current.label}</strong></div>
        <div className={'connection ' + (data ? 'connected' : '')}><span className="status-dot"/>{data ? 'Fonte conectada' : error ? 'Fonte indisponível' : 'Conectando'}</div>
      </header>
      <main>
        {!data && !error && <div className="state-panel" role="status"><Waves size={26}/><h2>Carregando dados Gold</h2><p>Consultando a fonte analítica.</p></div>}
        {error && <div className="state-panel" role="alert"><CircleAlert size={28}/><h2>Fonte Gold indisponível</h2><p>Verifique a conexão PostgreSQL ou o manifesto Parquet nas configurações da API.</p><button onClick={() => {setData(null); setAttempt(n => n + 1);}}>Tentar novamente</button></div>}
        {data && !error && <React.Suspense fallback={<p className="empty" role="status">Carregando visualização.</p>}>
          {page === 'overview' && <Overview data={data} selectCountry={selectCountry}/>}
          {page === 'countries' && <Countries data={data} initialCode={selectedCode} key={selectedCode}/>}
          {page === 'continents' && <Continents data={data}/>}
          {page === 'quality' && <QualityPage data={data}/>}
          {page === 'pipeline' && <Pipeline data={data}/>}
        </React.Suspense>}
      </main>
      <footer>COVID Analytics <span>·</span> Fonte: Our World in Data / camada Gold</footer>
    </div>
  </div>;
}

function Heading({title, description, action}: {title: string; description: string; action?: React.ReactNode}) {
  return <div className="page-heading"><div><h1>{title}</h1><p>{description}</p></div>{action}</div>;
}
function Export({name, rows}: {name: string; rows: (Country | Continent | Daily)[]}) {
  return <button className="secondary" disabled={!rows.length} onClick={() => downloadCsv(name, asRows(rows))}><ArrowDownToLine size={16}/> Exportar CSV</button>;
}
function MetricCard({label, value, detail, icon: Icon, tone}: {label: string; value: string; detail: string; icon: typeof Globe2; tone: string}) {
  return <div className={'metric ' + tone}><div className="metric-top"><span>{label}</span><span className="metric-icon"><Icon size={19}/></span></div>
    <div className="metric-value">{value}</div><div className="metric-detail">{detail}</div></div>;
}
function Panel({title, subtitle, action, children, className = ''}: {title: string; subtitle?: string; action?: React.ReactNode; children: React.ReactNode; className?: string}) {
  return <section className={'panel ' + className}><div className="panel-head"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div>{children}</section>;
}

function Overview({data, selectCountry}: {data: Snapshot; selectCountry: (code: string) => void}) {
  const [metric, setMetric] = useState<'new_cases' | 'new_deaths'>('new_cases');
  const [range, setRange] = useState('all');
  const [customStart, setCustomStart] = useState('');
  const [customEnd, setCustomEnd] = useState('');
  const [continent, setContinent] = useState('all');
  const [rank, setRank] = useState<Metric>('total_cases');
  const o = data.overview;
  const first = data.daily[0]?.date ?? '';
  const last = data.daily.at(-1)?.date ?? '';
  const end = range === 'custom' ? customEnd || last : last;
  const start = range === 'custom' ? customStart || first : last && range !== 'all' ? periodStart(last, Number(range)) : first;
  const valid = !start || !end || start <= end;
  const filtered = useMemo(() => data.daily.filter(r => valid && r.date >= start && r.date <= end), [data.daily, start, end, valid]);
  const countries = useMemo(() => data.countries.filter(c => continent === 'all' || c.continent === continent)
    .sort((a, b) => (b[rank] ?? -Infinity) - (a[rank] ?? -Infinity)), [data.countries, continent, rank]);
  return <>
    <Heading title="Visão global" description="Panorama dos registros de COVID-19 na camada analítica." action={<Export name="serie-global" rows={filtered}/>}/>
    <div className="metrics">
      <MetricCard label="Casos registrados" value={fmt(o.total_cases, 'compact')} detail={fmt(o.cases_per_million) + ' por milhão'} icon={Activity} tone="cyan"/>
      <MetricCard label="Mortes registradas" value={fmt(o.total_deaths, 'compact')} detail={fmt(o.deaths_per_million) + ' por milhão'} icon={Skull} tone="rose"/>
      <MetricCard label="Letalidade" value={fmt(o.fatality_rate, 'percent')} detail="Mortes / casos com cobertura" icon={HeartPulse} tone="blue"/>
      <MetricCard label="Países e territórios" value={fmt(o.countries, 'integer')} detail={o.continents + ' continentes monitorados'} icon={Globe2} tone="green"/>
    </div>
    <div className="context-line"><span className="status-dot"/> Última observação nacional · {dateLabel(o.last_observation)} <span className="context-divider">|</span> Totais acumulados por país</div>
    <div className="visual-grid">
      <Panel title="Evolução global" subtitle="Novos registros diários" className="trend-panel"
        action={<div className="segmented" aria-label="Indicador diário">
          <button className={metric === 'new_cases' ? 'selected' : ''} onClick={() => setMetric('new_cases')}>Casos</button>
          <button className={metric === 'new_deaths' ? 'selected' : ''} onClick={() => setMetric('new_deaths')}>Mortes</button>
        </div>}>
        <div className="chart-toolbar"><label>Período <select value={range} onChange={e => setRange(e.target.value)}>
          <option value="all">Todo o período</option><option value="365">Último ano</option><option value="90">90 dias</option><option value="custom">Personalizado</option>
        </select></label></div>
        {range === 'custom' && <div className="date-inputs"><label>De <input type="date" min={first} max={last} value={customStart || first} onChange={e => setCustomStart(e.target.value)}/></label>
          <label>Até <input type="date" min={first} max={last} value={customEnd || last} onChange={e => setCustomEnd(e.target.value)}/></label></div>}
        {!valid || !filtered.length ? <p className="empty">Nenhum registro no período selecionado.</p> : <Trend all={data.daily} start={start} end={end} metric={metric}/>}
        <div className="legend"><span><i className="legend-line muted"/> Diário</span><span><i className={'legend-line ' + (metric === 'new_deaths' ? 'rose-line' : '')}/> Média de 7 dias</span></div>
      </Panel>
      <Panel title="Distribuição mundial" subtitle="Casos acumulados por milhão" className="map-panel">
        <WorldMap countries={data.countries} select={selectCountry}/>
        <div className="map-legend"><span>Menor</span><i/><span>Maior</span></div>
        <p className="panel-note">Escala logarítmica · extremos limitados a P5–P95</p>
      </Panel>
    </div>
    <div className="lower-grid">
      <Panel title="Ranking de países" subtitle="Última observação disponível por país"
        action={<select aria-label="Filtrar ranking por continente" value={continent} onChange={e => setContinent(e.target.value)}>
          <option value="all">Todos os continentes</option>{data.continents.map(c => <option key={c.continent}>{c.continent}</option>)}
        </select>}>
        <div className="table-tools"><label>Ordenar por <select value={rank} onChange={e => setRank(e.target.value as Metric)}>
          {Object.entries(metricLabels).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select></label></div>
        <div className="table-wrap"><table><thead><tr><th>Posição</th><th>País</th><th>{metricLabels[rank]}</th><th/></tr></thead>
          <tbody>{countries.slice(0, 8).map((c, i) => <tr key={c.code}><td className="muted-text">{String(i + 1).padStart(2, '0')}</td>
            <td>{c.country} <small>{c.code}</small></td><td>{fmt(c[rank], rank === 'fatality_rate' ? 'percent' : 'number')}</td>
            <td><button className="icon-button" aria-label={'Analisar ' + c.country} onClick={() => selectCountry(c.code)}><ArrowRight size={16}/></button></td></tr>)}</tbody></table></div>
      </Panel>
      <Panel title="Casos por continente" subtitle="Participação nos casos acumulados">
        <ContinentBars rows={data.continents} metric="total_cases"/>
      </Panel>
    </div>
  </>;
}

function ContinentBars({rows, metric}: {rows: Continent[]; metric: Metric}) {
  const ordered = [...rows].sort((a, b) => (b[metric] ?? -Infinity) - (a[metric] ?? -Infinity));
  const max = Math.max(1, ...ordered.map(r => r[metric] ?? 0));
  const total = rows.reduce((s, r) => s + (r.total_cases ?? 0), 0);
  return <div className="bars">{ordered.map((r, i) => <div className="bar-row" key={r.continent}>
    <div className="bar-label"><span>{r.continent}</span><strong>{fmt(r[metric], metric === 'fatality_rate' ? 'percent' : 'compact')}</strong></div>
    <div className="bar-track"><i style={{width: (Math.max(0, r[metric] ?? 0) / max * 100) + '%', opacity: 1 - i * .08}}/></div>
    {metric === 'total_cases' && <small>{r.total_cases != null && total ? fmt(r.total_cases / total * 100, 'percent') : '—'} do total</small>}
  </div>)}</div>;
}

function CountryPicker({label, countries, value, onChange}: {label: string; countries: Country[]; value: string; onChange: (v: string) => void}) {
  const [search, setSearch] = useState('');
  const filtered = countries.filter(c => (c.country + ' ' + c.code).toLowerCase().includes(search.toLowerCase()));
  const options = countries.find(c => c.code === value);
  return <div className="picker"><label>{label}<span className="search-box"><Search size={16}/><input aria-label={'Pesquisar ' + label} placeholder="Pesquisar país ou código" value={search} onChange={e => setSearch(e.target.value)}/></span></label>
    <select aria-label={label} value={value} onChange={e => {onChange(e.target.value); setSearch('');}}>
      {options && !filtered.some(c => c.code === value) && <option value={value}>{options.country} ({value})</option>}
      {filtered.map(c => <option key={c.code} value={c.code}>{c.country} ({c.code})</option>)}
    </select></div>;
}
function Countries({data, initialCode}: {data: Snapshot; initialCode: string}) {
  const [continent, setContinent] = useState('all');
  const [a, setA] = useState(initialCode || data.countries[0]?.code || '');
  const [b, setB] = useState(data.countries.find(c => c.code !== a)?.code || '');
  const list = data.countries.filter(c => continent === 'all' || c.continent === continent);
  const [history, setHistory] = useState<History | null>(null);
  const [historyError, setHistoryError] = useState(false);
  const [historyMetric, setHistoryMetric] = useState<HistoryMetric>('total_cases');
  useEffect(() => {
    const controller = new AbortController();
    setHistory(null); setHistoryError(false);
    const params = new URLSearchParams();
    [...new Set([a, b].filter(Boolean))].forEach(code => params.append('code', code));
    if (!params.size) return () => controller.abort();
    fetch('/api/country-history?' + params, {signal: controller.signal})
      .then(r => {if (!r.ok) throw new Error('Série indisponível'); return r.json() as Promise<History>;})
      .then(setHistory).catch(e => {if (e.name !== 'AbortError') setHistoryError(true);});
    return () => controller.abort();
  }, [a, b]);
  const changeA = (code: string) => {if (code === b) setB(a); setA(code);};
  const changeB = (code: string) => {if (code === a) setA(b); setB(code);};
  const selected = [data.countries.find(c => c.code === a), data.countries.find(c => c.code === b)].filter((c): c is Country => !!c);
  const rank = (c: Country) => c.total_cases == null ? '—' : String(1 + data.countries.filter(r => r.total_cases != null && r.total_cases > c.total_cases!).length);
  const changeContinent = (v: string) => {
    setContinent(v); const subset = data.countries.filter(c => v === 'all' || c.continent === v);
    setA(subset[0]?.code || ''); setB(subset[1]?.code || '');
  };
  return <>
    <Heading title="Análise por país" description="Compare os últimos indicadores nacionais disponíveis." action={<Export name="comparacao-paises" rows={selected}/>}/>
    <Panel title="Selecionar países" subtitle="Os indicadores refletem a última observação de cada país.">
      <div className="picker-grid">
        <label>Continente<select value={continent} onChange={e => changeContinent(e.target.value)}><option value="all">Todos</option>{data.continents.map(c => <option key={c.continent}>{c.continent}</option>)}</select></label>
        <CountryPicker label="País principal" countries={list} value={a} onChange={changeA}/>
        <CountryPicker label="Comparar com" countries={list} value={b} onChange={changeB}/>
      </div>
    </Panel>
    <Panel title="Evolução histórica" subtitle="Série Silver com último registro conferido contra a Gold."
      action={<select aria-label="Indicador histórico" value={historyMetric} onChange={e => setHistoryMetric(e.target.value as HistoryMetric)}>
        <option value="total_cases">Casos acumulados</option><option value="total_deaths">Mortes acumuladas</option>
        <option value="cases_per_million">Casos por milhão</option><option value="deaths_per_million">Mortes por milhão</option>
      </select>}>
      {historyError ? <p className="empty">Não foi possível consultar a série Silver.</p> :
       !history ? <p className="empty" role="status">Consultando série histórica.</p> :
       selected.some(c => history[c.code]?.status === 'available') ?
         <CountryTrend history={history} countries={selected} metric={historyMetric}/> :
         <p className="empty">Série Silver indisponível ou divergente da última observação Gold.</p>}
      {history && selected.filter(c => history[c.code]?.status !== 'available').map(c =>
        <p className="panel-note" key={c.code}>{c.country} · série indisponível ou divergente.</p>)}
    </Panel>
    <div className="country-grid">{selected.map((c, i) => <Panel key={c.code + i} title={c.country} subtitle={c.continent + ' · ' + c.code}>
      <div className="stat-list">
        <div><span>Última observação</span><strong>{dateLabel(c.last_updated)}</strong></div>
        <div><span>Posição global por casos</span><strong>{rank(c)}</strong></div>
        {Object.entries(metricLabels).map(([k, label]) => <div key={k}><span>{label}</span><strong>{fmt(c[k as Metric], k === 'fatality_rate' ? 'percent' : 'number')}</strong></div>)}
        <div><span>População</span><strong>{fmt(c.population, 'integer')}</strong></div>
      </div>
    </Panel>)}</div>

  </>;
}

function Continents({data}: {data: Snapshot}) {
  const [metric, setMetric] = useState<Metric>('total_cases');
  return <>
    <Heading title="Análise continental" description="Compare os agregados continentais publicados na Gold." action={<Export name="continentes" rows={data.continents}/>}/>
    <Panel title="Comparação entre continentes" subtitle="Indicadores acumulados e proporcionais"
      action={<select aria-label="Indicador continental" value={metric} onChange={e => setMetric(e.target.value as Metric)}>
        {Object.entries(metricLabels).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}>
      <ContinentBars rows={data.continents} metric={metric}/>
    </Panel>
    <Panel title="Indicadores continentais" subtitle="As datas refletem a observação nacional mais recente de cada continente.">
      <div className="table-wrap"><table><thead><tr><th>Continente</th><th>Casos</th><th>Mortes</th><th>População</th><th>Letalidade</th><th>Casos / mi</th><th>Mortes / mi</th><th>Data</th></tr></thead>
        <tbody>{data.continents.map(c => <tr key={c.continent}><td>{c.continent}</td><td>{fmt(c.total_cases, 'compact')}</td><td>{fmt(c.total_deaths, 'compact')}</td>
          <td>{fmt(c.population, 'compact')}</td><td>{fmt(c.fatality_rate, 'percent')}</td><td>{fmt(c.cases_per_million)}</td><td>{fmt(c.deaths_per_million)}</td><td>{dateLabel(c.last_updated)}</td></tr>)}</tbody></table></div>
    </Panel>
  </>;
}

function QualityPage({data}: {data: Snapshot}) {
  const [table, setTable] = useState<'countries' | 'continents' | 'daily'>('countries');
  const q = data.quality[table];
  return <>
    <Heading title="Qualidade dos dados" description="Inspeção de cobertura e valores ausentes nos registros Gold carregados."/>
    <div className="metrics three">
      <MetricCard label="Registros nacionais" value={fmt(data.quality.countries.rows, 'integer')} detail="Tabela country_indicators" icon={Database} tone="cyan"/>
      <MetricCard label="Dias na série" value={fmt(data.quality.daily.rows, 'integer')} detail="Tabela global_daily_metrics" icon={Activity} tone="blue"/>
      <MetricCard label="Chaves nacionais únicas" value={fmt(data.quality.countries.distinct_keys, 'integer')} detail="Verificação por código" icon={CheckCircle2} tone="green"/>
    </div>
    <Panel title="Valores ausentes por coluna" subtitle="Contagem calculada sobre o snapshot consultado."
      action={<select aria-label="Tabela de qualidade" value={table} onChange={e => setTable(e.target.value as typeof table)}>
        <option value="countries">Países</option><option value="continents">Continentes</option><option value="daily">Série global</option></select>}>
      <div className="quality-list">{Object.entries(q.nulls).map(([col, count]) => {
        const coverage = q.rows ? (q.rows - count) / q.rows * 100 : null;
        return <div className="quality-row" key={col}><span>{col}</span><div className="bar-track"><i style={{width: (coverage ?? 0) + '%'}}/></div>
          <strong>{fmt(coverage, 'percent')}</strong><small>{count} nulos</small></div>;
      })}</div>
    </Panel>
    <p className="notice"><CircleAlert size={17}/> Histórico de validações e alterações de schema não é disponibilizado pelas tabelas Gold. Chaves duplicadas impedem a publicação do snapshot na API.</p>
  </>;
}

function Pipeline({data}: {data: Snapshot}) {
  const stages = ['OWID', 'Bronze', 'Silver', 'Gold', 'PostgreSQL', 'Dashboard'];
  return <>
    <Heading title="Pipeline de dados" description="Arquitetura Medallion e linhagem disponível para a camada analítica."/>
    <Panel title="Fluxo de dados" subtitle="Etapas arquiteturais do pipeline existente.">
      <div className="flow">{stages.map((s, i) => <React.Fragment key={s}><div className={'flow-node ' + (s === 'Gold' ? 'highlight' : '')}>
        {i === 0 ? <Globe2 size={19}/> : i === 5 ? <BarChart3 size={19}/> : <Layers3 size={19}/>}<span>{s}</span></div>
        {i < stages.length - 1 && <ArrowRight className="flow-arrow" size={16}/>}</React.Fragment>)}</div>
      <p className="panel-note">Fonte consultada pela API · {data.source === 'postgres' ? 'PostgreSQL' : 'Parquet Gold local'}</p>
    </Panel>
    <Panel title="Manifesto Gold" subtitle="Metadados do último manifesto local disponível.">
      {data.pipeline ? <div className="stat-list">
        <div><span>Execução</span><strong className="mono">{data.pipeline.run_id}</strong></div>
        <div><span>Manifesto gerado em</span><strong>{dateLabel(data.pipeline.generated_at)}</strong></div>
        <div><span>Origem</span><strong>{data.pipeline.source_layer}</strong></div>
        {Object.entries(data.pipeline.outputs).map(([name, out]) => <div key={name}><span>{name}</span><strong>{fmt(out.rows, 'integer')} registros</strong></div>)}
      </div> : <p className="empty">Nenhum manifesto Gold local disponível neste ambiente.</p>}
    </Panel>
    <p className="notice"><CircleAlert size={17}/> O manifesto local não comprova a carga no PostgreSQL. Duração, erros e histórico de execuções não estão persistidos nesta fonte.</p>
  </>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);
