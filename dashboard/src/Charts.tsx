import { useEffect, useRef } from 'react';
import * as echarts from 'echarts/core';
import { LineChart, MapChart } from 'echarts/charts';
import { GridComponent, TooltipComponent, DataZoomComponent, GeoComponent, AriaComponent, LegendComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import type { EChartsOption } from 'echarts';
import { feature } from 'topojson-client';
import world from 'world-atlas/countries-110m.json';
import { alpha3ToNumeric } from 'i18n-iso-countries';
import type { FeatureCollection } from 'geojson';
import type { Country, Daily } from './types';
import { fmt, movingAverage } from './analytics';

echarts.use([LineChart, MapChart, GridComponent, TooltipComponent, DataZoomComponent, GeoComponent, AriaComponent, LegendComponent, CanvasRenderer]);

const geo = feature(world as never, world.objects.countries as never) as unknown as FeatureCollection;
for (const item of geo.features) {
  item.properties = {...item.properties, iso: String(item.id).padStart(3, '0')};
}
echarts.registerMap('world-countries', geo as never);

export function Chart({option, label, className = '', onSelect}: {
  option: EChartsOption; label: string; className?: string; onSelect?: (name: string) => void;
}) {
  const node = useRef<HTMLDivElement>(null);
  const callback = useRef(onSelect);
  callback.current = onSelect;
  useEffect(() => {
    if (!node.current) return;
    const chart = echarts.init(node.current, undefined, {renderer: 'canvas'});
    chart.on('click', (event: {name?: string}) => { if (event.name) callback.current?.(event.name); });
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(node.current);
    return () => { observer.disconnect(); chart.dispose(); };
  }, []);
  useEffect(() => {
    if (node.current) echarts.getInstanceByDom(node.current)?.setOption(option, true);
  }, [option]);
  return <div ref={node} className={'chart ' + className} role="img" aria-label={label}/>;
}

export function Trend({all, start, end, metric}: {
  all: Daily[]; start: string; end: string; metric: 'new_cases' | 'new_deaths';
}) {
  const average = movingAverage(all, metric);
  const points = all.map((r, i) => ({...r, average: average[i]})).filter(r => r.date >= start && r.date <= end);
  const color = metric === 'new_cases' ? '#42c6e5' : '#ef8190';
  const option: EChartsOption = {
    animation: false, backgroundColor: 'transparent',
    aria: {enabled: true},
    grid: {left: 12, right: 16, top: 20, bottom: 42, containLabel: true},
    tooltip: {trigger: 'axis', renderMode: 'richText', backgroundColor: '#182534', borderColor: '#304357', textStyle: {color: '#e2ebf4'}},
    xAxis: {type: 'category', boundaryGap: false, data: points.map(r => r.date),
      axisLine: {lineStyle: {color: '#2b3b4d'}}, axisTick: {show: false},
      axisLabel: {color: '#8394a8', hideOverlap: true, formatter: (v: string) => v.slice(0, 7)}},
    yAxis: {type: 'value', splitLine: {lineStyle: {color: '#233142', type: 'dashed'}},
      axisLabel: {color: '#8394a8', formatter: (v: number) => fmt(v, 'compact')}},
    dataZoom: [{type: 'inside'}, {type: 'slider', height: 14, bottom: 4, borderColor: '#26384a',
      backgroundColor: '#14202c', fillerColor: '#254354', handleStyle: {color: '#45c6e5'},
      textStyle: {color: '#9baabe'}, showDetail: false}],
    series: [
      {name: 'Diário', type: 'line', data: points.map(r => r[metric]), showSymbol: false,
        lineStyle: {width: 1, color, opacity: .55}, itemStyle: {color},
        areaStyle: {color, opacity: .09}, connectNulls: false},
      {name: 'Média de 7 dias', type: 'line', data: points.map(r => r.average), showSymbol: false,
        lineStyle: {width: 2.5, color}, itemStyle: {color}, connectNulls: false}
    ]
  };
  return <Chart option={option} label="Série global diária e média móvel de sete dias" className="trend-chart"/>;
}

export function WorldMap({countries, select}: {countries: Country[]; select: (code: string) => void}) {
  const mapped = countries.map(c => ({...c, id: alpha3ToNumeric(c.code)})).filter(c => c.id);
  const values = mapped.flatMap(c => c.cases_per_million == null ? [] : [Math.max(0, c.cases_per_million)]).sort((a,b) => a-b);
  const min = Math.log1p(values[Math.floor((values.length - 1) * .05)] ?? 0);
  const max = Math.log1p(values[Math.floor((values.length - 1) * .95)] ?? 1);
  const color = (v: number | null) => {
    if (v == null) return '#263647';
    const t = Math.max(0, Math.min(1, (Math.log1p(Math.max(0, v)) - min) / (max - min || 1)));
    const a = [29, 68, 93], b = [66, 203, 224];
    return 'rgb(' + a.map((x, i) => Math.round(x + (b[i] - x) * t)).join(',') + ')';
  };
  const byId = new Map(mapped.map(c => [String(c.id).padStart(3, '0'), c]));
  const option: EChartsOption = {
    animation: false, aria: {enabled: true},
    tooltip: {trigger: 'item', renderMode: 'richText', formatter: (p: unknown) => {
      const c = byId.get(String((p as {name: string}).name));
      return c ? c.country + '\n' + fmt(c.cases_per_million) + ' casos / milhão' : 'Sem dados';
    }},
    series: [{type: 'map', map: 'world-countries', nameProperty: 'iso', roam: true,
      scaleLimit: {min: 1, max: 5}, left: '1%', right: '1%', top: '6%', bottom: '6%', aspectScale: .8,
      itemStyle: {areaColor: '#263647', borderColor: '#0d1823', borderWidth: .65},
      emphasis: {itemStyle: {borderColor: '#a1e8f4', borderWidth: 1.3}},
      data: Array.from(byId, ([id, c]) => ({name: id, value: c.cases_per_million ?? undefined,
        itemStyle: {areaColor: color(c.cases_per_million)}}))}]
  };
  return <Chart option={option} label="Mapa de casos acumulados por milhão. Use a página de países para selecionar pelo teclado."
    className="map-chart" onSelect={id => {const c = byId.get(id); if (c) select(c.code);}}/>;
}


import { historyValue, type History, type HistoryMetric } from './history';

export function CountryTrend({history, countries, metric}: {history: History; countries: Country[]; metric: HistoryMetric}) {
  const available = countries.filter(c => history[c.code]?.status === 'available');
  const dates = [...new Set(available.flatMap(c => history[c.code].rows.map(r => r.date)))].sort();
  const series = available.map((c, i) => {
    const values = new Map(history[c.code].rows.map(r => [r.date, historyValue(r, metric)]));
    const color = i ? '#8daeff' : '#49cbe5';
    return {name: c.country, type: 'line' as const, showSymbol: false, connectNulls: false,
      data: dates.map(d => values.get(d) ?? null), lineStyle: {color, width: 2}, itemStyle: {color}};
  });
  const option: EChartsOption = {
    animation: false, tooltip: {trigger: 'axis', renderMode: 'richText', backgroundColor: '#182534', borderColor: '#304357', textStyle: {color: '#e2ebf4'}},
    legend: {textStyle: {color: '#a9b7c7'}, top: 0},
    grid: {left: 12, right: 16, top: 35, bottom: 42, containLabel: true},
    xAxis: {type: 'category', boundaryGap: false, data: dates, axisLabel: {color: '#8394a8', hideOverlap: true, formatter: (v: string) => v.slice(0, 7)}},
    yAxis: {type: 'value', axisLabel: {color: '#8394a8', formatter: (v: number) => fmt(v, 'compact')}, splitLine: {lineStyle: {color: '#233142'}}},
    dataZoom: [{type: 'inside'}, {type: 'slider', height: 14, bottom: 4, showDetail: false}],
    series
  };
  return <Chart option={option} label="Evolução histórica dos países selecionados" className="trend-chart"/>;
}
