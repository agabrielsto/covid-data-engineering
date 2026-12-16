# Arquitetura — COVID-19 Global Data Pipeline

## Visão geral

Pipeline ETL local com arquitetura Medallion, dados públicos do [OWID](https://ourworldindata.org/coronavirus), armazenamento compatível com S3, processamento DuckDB, PostgreSQL e Power BI.

```mermaid
flowchart TD
 A[OWID CSV] --> B[Bronze: CSV local e SILO]
 B --> C[DuckDB: limpeza e validação]
 C --> D[Silver: Parquet local e SILO]
 D --> E[Gold: indicadores por entidade]
 E --> F[Gold: indicadores por continente]
 D --> G[Gold: métricas globais diárias]
 E --> H[PostgreSQL]
 F --> H
 G --> H
 H --> I[Power BI]
```

## Camadas e responsabilidades

| Camada | Implementação | Saída |
|---|---|---|
| Bronze | `src/ingestion/ingest_owid.py` | CSV original local e bucket bronze |
| Silver | `src/silver/transform_covid.py` | Parquet validado local e bucket silver |
| Gold | `src/gold/build_country_indicators.py` | Snapshot Parquet em `data/gold/runs/<run_id>/` e `data/gold/manifest.json` |
| Consumo | `src/gold/load_gold_postgres.py` | Três tabelas no schema gold |

Bronze baixa o CSV via HTTP com timeout, verifica country e date e preserva o original em chave particionada por data de ingestão. Silver seleciona o objeto Bronze mais recente, converte tipos com DuckDB usando o contrato declarado em `src/silver/schema.py`, remove linhas sem país/data válidos e duplicatas idênticas, bloqueia conflitos de chave e valida o Parquet antes do upload. Bronze e Silver carregam `.env`, calculam caminhos e criam clientes HTTP/S3 no início da execução; importar os módulos não cria diretórios nem clientes.

Gold utiliza o Silver local mais recentemente modificado, ou um arquivo informado explicitamente. Seleciona a última observação por código, agrega os registros por continente e calcula métricas globais diárias diretamente do Silver. Exclui registros sem país, código ou continente nas agregações nacionais. Cada execução grava os três arquivos em uma pasta temporária; após concluir, renomeia a pasta para `runs/<run_id>/` e substitui atomicamente `manifest.json`, que contém caminhos relativos, origem e contagens. O loader resolve os três arquivos pelo mesmo manifesto antes de iniciar a transação PostgreSQL.

## Modelo analítico

| Arquivo em data/gold/ | Tabela PostgreSQL | Granularidade |
|---|---|---|
| runs/<run_id>/country_indicators.parquet | gold.country_indicators | Código |
| runs/<run_id>/continent_indicators.parquet | gold.continent_indicators | Continente |
| runs/<run_id>/global_daily_metrics.parquet | gold.global_daily_metrics | Data |
| manifest.json | — | Linhagem da execução Gold |

A carga completa lê os três arquivos, rejeita datasets vazios antes de iniciar a carga e substitui os registros via TRUNCATE e INSERT em uma transação. Verifica a contagem de linhas por tabela. Não mantém histórico de snapshots de carga.

## Infraestrutura e execução

Docker Compose executa PostgreSQL 16 e SILO com volumes persistentes. O Python roda em ambiente virtual local. Configure o .env a partir do .env.example; as etapas Bronze e Silver criam os buckets necessários no SILO quando eles ainda não existem:

```powershell
docker compose up -d
python -m src.ingestion.ingest_owid
python -m src.silver.transform_covid
python -m src.gold.build_country_indicators
python -m src.gold.load_gold_postgres
python -m pytest -v
```

Execute a partir da raiz, com dependências instaladas. Consulte o [README](../README.md) para configuração completa. Não versione credenciais.

### Avaliação de orquestração

As quatro etapas são executadas manualmente em sequência; o Compose mantém apenas PostgreSQL e SILO. Para o uso local atual, sem frequência agendada, SLA ou operação contínua definidos, a decisão é manter essa execução explícita e não adicionar um orquestrador. Se o projeto passar a exigir cargas recorrentes, primeiro devem ser definidos agenda, política de retries, alertas de falha e responsável operacional; esses requisitos orientarão a escolha da ferramenta.

## Observabilidade e testes

Os módulos em src/utils registram início, conclusão, duração, exceções e métricas operacionais; verificam acesso aos buckets antes das etapas dependentes. LOG_LEVEL configura o nível dos logs. GitHub Actions executa testes em Linux com PostgreSQL e SILO.

## Power BI

O relatório utiliza PostgreSQL e apresenta indicadores acumulados, evolução diária global, ranking e distribuição geográfica. A revisão estática do PBIP corrigiu a formatação percentual da taxa de letalidade e definiu casos/mortes por milhão como totais divididos pela população total no contexto do filtro. O arquivo de consulta DAX foi atualizado para consultar as medidas. A validação no Power BI Desktop permanece pendente: ao abrir o projeto, o aplicativo lançou `System.OutOfMemoryException`. Não foi executada atualização de dados.

## Limitações

- Seleção por horário de modificação não constitui linhagem completa.
- Datas de observação podem diferir entre entidades.
- Valores ausentes afetam a cobertura e os denominadores das taxas.
- A série global diária não possui dimensão de continente.
- Não há orquestração ou carga incremental implementada.
- Pastas de execuções Gold antigas são mantidas para permitir leitura por consumidores que já resolveram um manifesto anterior.

Veja também [dicionário de dados](data_dictionary.md) e [qualidade](data_quality.md).
