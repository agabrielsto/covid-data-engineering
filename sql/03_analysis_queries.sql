-- Top 10 países por número de mortes
SELECT
    country,
    continent,
    total_deaths
FROM gold.country_indicators
WHERE total_deaths IS NOT NULL
ORDER BY total_deaths DESC, code
LIMIT 10;

-- Média simples das taxas nacionais por continente (cada entidade tem o mesmo peso)
SELECT
    continent,
    COUNT(*) AS countries,
    SUM(total_cases) AS total_cases,
    SUM(total_deaths) AS total_deaths,
    AVG(cases_per_million) AS avg_cases_per_million,
    AVG(deaths_per_million) AS avg_deaths_per_million
FROM gold.country_indicators
GROUP BY continent
ORDER BY total_deaths DESC NULLS LAST;

-- Países com maior taxa de letalidade
SELECT
    country,
    continent,
    fatality_rate
FROM gold.country_indicators
WHERE fatality_rate IS NOT NULL
ORDER BY fatality_rate DESC, code
LIMIT 10;

-- Top 10 entidades por casos acumulados
SELECT country, code, continent, total_cases
FROM gold.country_indicators
WHERE total_cases IS NOT NULL
ORDER BY total_cases DESC, code
LIMIT 10;

-- Indicadores continentais calculados sobre os totais (não médias simples)
SELECT continent, last_updated, total_cases, total_deaths, population,
       cases_per_million, deaths_per_million, fatality_rate,
       reporting_entities, entities_with_cases, entities_with_deaths
FROM gold.continent_indicators
ORDER BY total_deaths DESC NULLS LAST, continent;

-- Totais globais acumulados a partir das últimas observações nacionais
-- As datas e a cobertura dos campos podem diferir entre entidades.
SELECT SUM(total_cases) AS total_cases,
       SUM(total_deaths) AS total_deaths,
       SUM(population) AS population,
       100.0 * SUM(total_deaths) / NULLIF(SUM(total_cases), 0) AS fatality_rate,
       COUNT(*) AS reporting_entities,
       COUNT(total_cases) AS entities_with_cases,
       COUNT(total_deaths) AS entities_with_deaths
FROM gold.country_indicators;

-- Série global diária com cobertura; não segmentável por continente
SELECT date, new_cases, new_deaths, reporting_entities,
       entities_with_cases, entities_with_deaths
FROM gold.global_daily_metrics
ORDER BY date;

-- Últimos 30 dias de calendário a partir da última data disponível
SELECT date, new_cases, new_deaths,
       100.0 * entities_with_cases / NULLIF(reporting_entities, 0) AS cases_coverage_pct,
       100.0 * entities_with_deaths / NULLIF(reporting_entities, 0) AS deaths_coverage_pct
FROM gold.global_daily_metrics
WHERE date >= (SELECT MAX(date) - 29 FROM gold.global_daily_metrics)
ORDER BY date;
