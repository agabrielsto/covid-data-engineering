# Dicionário de Dados — Pipeline de Dados Epidemiológicos

Tipos abaixo correspondem ao DDL do carregador PostgreSQL. Os três datasets são produzidos em Parquet antes da carga.

## gold.country_indicators

Uma linha por código, selecionando a observação mais recente disponível entre registros com país, código e continente não nulos.

| Campo | Tipo PostgreSQL | Descrição |
|---|---|---|
| country | VARCHAR NOT NULL | Nome da entidade |
| code | VARCHAR PRIMARY KEY | Código da entidade |
| continent | VARCHAR NOT NULL | Continente |
| last_updated | DATE | Data da observação selecionada |
| total_cases | DOUBLE PRECISION | Casos acumulados |
| total_deaths | DOUBLE PRECISION | Mortes acumuladas |
| population | DOUBLE PRECISION | População de referência |
| cases_per_million | DOUBLE PRECISION | Casos por milhão |
| deaths_per_million | DOUBLE PRECISION | Mortes por milhão |
| fatality_rate | DOUBLE PRECISION | Mortes como percentual dos casos |

## gold.continent_indicators

Uma linha por continente, agregada a partir dos indicadores por código.

| Campo | Tipo PostgreSQL | Descrição |
|---|---|---|
| continent | VARCHAR PRIMARY KEY | Continente |
| last_updated | DATE | Maior data entre as entidades |
| total_cases | DOUBLE PRECISION | Soma dos casos acumulados |
| total_deaths | DOUBLE PRECISION | Soma das mortes acumuladas |
| population | DOUBLE PRECISION | Soma da população disponível |
| cases_per_million | DOUBLE PRECISION | Taxa calculada sobre as somas |
| deaths_per_million | DOUBLE PRECISION | Taxa calculada sobre as somas |
| fatality_rate | DOUBLE PRECISION | Letalidade calculada sobre as somas |
| reporting_entities | BIGINT | Quantidade de linhas por continente |
| entities_with_cases | BIGINT | Linhas com total_cases não nulo |
| entities_with_deaths | BIGINT | Linhas com total_deaths não nulo |

## gold.global_daily_metrics

Uma linha por data, agregada diretamente do Silver após filtro de país, código e continente não nulos.

| Campo | Tipo PostgreSQL | Descrição |
|---|---|---|
| date | DATE PRIMARY KEY | Data de referência |
| new_cases | DOUBLE PRECISION | Soma de novos casos |
| new_deaths | DOUBLE PRECISION | Soma de novas mortes |
| reporting_entities | BIGINT | Quantidade de linhas elegíveis no dia |
| entities_with_cases | BIGINT | Linhas com new_cases não nulo |
| entities_with_deaths | BIGINT | Linhas com new_deaths não nulo |

As contagens diárias utilizam COUNT(*) ou COUNT(campo), não COUNT(DISTINCT code). Portanto, a interpretação como entidades distintas depende da unicidade dos códigos por data.

## Fórmulas

- Casos por milhão: total_cases / NULLIF(population, 0) × 1.000.000.
- Mortes por milhão: total_deaths / NULLIF(population, 0) × 1.000.000.
- Letalidade: total_deaths / NULLIF(total_cases, 0) × 100.

Para continentes, as fórmulas utilizam as somas dos campos, não a média das taxas individuais.

## Cuidados analíticos

- Totais acumulados não representam casos ativos.
- NULL significa ausência de informação ou impossibilidade de cálculo, não zero.
- SUM ignora valores nulos e retorna NULL quando todos os valores são nulos.
- As datas de referência podem diferir entre entidades.
- Taxas agregadas podem combinar numeradores e denominadores com coberturas diferentes.
- A taxa de letalidade armazenada já está em pontos percentuais; uma medida DAX formatada como porcentagem deve usar a razão sem multiplicar por 100.
- A série global diária não permite segmentação por continente sem outra fonte de dados nessa granularidade.
