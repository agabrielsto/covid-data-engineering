-- Total de registros
SELECT COUNT(*) AS total_records
FROM gold.country_indicators;

-- Verificar códigos duplicados
SELECT
    code,
    COUNT(*) AS occurrences
FROM gold.country_indicators
GROUP BY code
HAVING COUNT(*) > 1;

-- Verificar valores ausentes
SELECT
    COUNT(*) FILTER (WHERE total_cases IS NULL) AS missing_cases,
    COUNT(*) FILTER (WHERE total_deaths IS NULL) AS missing_deaths,
    COUNT(*) FILTER (WHERE population IS NULL) AS missing_population
FROM gold.country_indicators;

-- Volume das três tabelas
SELECT 'country_indicators' AS dataset, COUNT(*) AS total_records
FROM gold.country_indicators
UNION ALL
SELECT 'continent_indicators', COUNT(*) FROM gold.continent_indicators
UNION ALL
SELECT 'global_daily_metrics', COUNT(*) FROM gold.global_daily_metrics;

-- Cobertura nacional: NULL significa ausência, não zero
SELECT
    COUNT(*) AS reporting_entities,
    COUNT(total_cases) AS entities_with_cases,
    COUNT(total_deaths) AS entities_with_deaths,
    COUNT(population) AS entities_with_population,
    100.0 * COUNT(total_cases) / NULLIF(COUNT(*), 0) AS cases_coverage_pct
FROM gold.country_indicators;

-- Contagens inconsistentes (resultado esperado: nenhuma linha)
SELECT continent, reporting_entities, entities_with_cases, entities_with_deaths
FROM gold.continent_indicators
WHERE reporting_entities IS NULL
   OR entities_with_cases IS NULL
   OR entities_with_deaths IS NULL
   OR reporting_entities <= 0
   OR entities_with_cases NOT BETWEEN 0 AND reporting_entities
   OR entities_with_deaths NOT BETWEEN 0 AND reporting_entities;

SELECT date, reporting_entities, entities_with_cases, entities_with_deaths
FROM gold.global_daily_metrics
WHERE reporting_entities IS NULL
   OR entities_with_cases IS NULL
   OR entities_with_deaths IS NULL
   OR reporting_entities <= 0
   OR entities_with_cases NOT BETWEEN 0 AND reporting_entities
   OR entities_with_deaths NOT BETWEEN 0 AND reporting_entities;

-- Reconciliação das contagens continentais com os dados nacionais
WITH expected AS (
    SELECT continent, COUNT(*) AS reporting_entities,
           COUNT(total_cases) AS entities_with_cases,
           COUNT(total_deaths) AS entities_with_deaths
    FROM gold.country_indicators
    GROUP BY continent
)
SELECT COALESCE(e.continent, c.continent) AS continent
FROM expected e
FULL JOIN gold.continent_indicators c USING (continent)
WHERE e.continent IS NULL OR c.continent IS NULL
   OR e.reporting_entities IS DISTINCT FROM c.reporting_entities
   OR e.entities_with_cases IS DISTINCT FROM c.entities_with_cases
   OR e.entities_with_deaths IS DISTINCT FROM c.entities_with_deaths;

-- Intervalos de referência e valores que merecem investigação
SELECT MIN(last_updated) AS first_observation,
       MAX(last_updated) AS last_observation
FROM gold.country_indicators;

SELECT MIN(date) AS first_date, MAX(date) AS last_date
FROM gold.global_daily_metrics;

SELECT code, country, total_cases, total_deaths, population
FROM gold.country_indicators
WHERE total_cases < 0 OR total_deaths < 0 OR population <= 0
   OR total_deaths > total_cases;
