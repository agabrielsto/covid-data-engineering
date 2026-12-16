# Pipeline de Dados Epidemiológicos

![CI](https://github.com/agabrielsto/covid-data-engineering/actions/workflows/ci.yml/badge.svg?branch=master)

Pipeline ETL para transformar dados públicos de COVID-19 em indicadores
analíticos por país, continente e data.

O projeto utiliza uma arquitetura Medallion com Python, DuckDB, Parquet,
armazenamento compatível com S3 e PostgreSQL. Os dados preparados podem
ser consumidos pelo Power BI.

## O problema

Dados epidemiológicos exigem cuidados antes de serem utilizados em
análises. Valores ausentes, diferenças de tipos e registros duplicados
podem comprometer indicadores e comparações.

O pipeline organiza o processamento em etapas que preservam os dados
originais, validam os registros e produzem datasets com granularidades
definidas.

A fonte utilizada é o conjunto público de COVID-19 do
[Our World in Data](https://ourworldindata.org/coronavirus).

## Dashboard web

[Acessar o dashboard publicado](https://agabrielsto.github.io/covid-data-engineering/)

![Visão global do dashboard web](dashboard/docs/screenshots/visao-global.png)

A aplicação React e TypeScript consulta a Gold por uma API FastAPI somente leitura. Inclui análises globais, nacionais e continentais, qualidade dos dados e linhagem do pipeline.

Consulte a [instalação e execução](dashboard/README.md) e a [arquitetura](dashboard/docs/architecture.md). O histórico nacional opcional utiliza a Silver com validação contra a Gold.

## Dashboard Power BI

![Dashboard de indicadores globais de COVID-19](docs/images/dashboard-overview.png)

A imagem apresenta uma visão histórica do dashboard desenvolvido para
explorar casos, mortes, distribuição geográfica e evolução temporal.

Os cartões e as interações dos filtros foram verificados no Power BI Desktop. A atualização dos dados permanece sem validação registrada.

## Arquitetura

```mermaid
flowchart TD
    A["Our World in Data CSV"] --> B["Bronze: ingestão Python"]
    B --> C["SILO: bucket Bronze"]
    C --> D["Silver: transformação DuckDB"]
    D --> E["Parquet Silver local"]
    D --> F["SILO: bucket Silver"]

    E --> G["Gold: indicadores por país"]
    G --> H["Gold: indicadores por continente"]
    E --> I["Gold: métricas globais diárias"]

    G --> J["Snapshot Gold e manifesto"]
    H --> J
    I --> J

    J --> K["PostgreSQL"]
    K --> L["Power BI"]
    K --> M["FastAPI somente leitura"]
    M --> N["Dashboard React"]
```

### Bronze

A ingestão baixa o CSV do OWID em streaming.

Antes de publicar o arquivo no SILO, verifica a presença das colunas
`country` e `date`. Falhas transitórias de rede recebem novas tentativas.

O download utiliza um arquivo temporário para evitar a publicação de
CSV incompleto.

### Silver

A transformação utiliza DuckDB para converter tipos e preparar os dados
em Parquet.

Os controles incluem

- Verificação das colunas exigidas pelo contrato.
- Conversão de datas e campos numéricos com `TRY_CAST`.
- Remoção de registros sem país ou data válidos.
- Remoção de duplicatas idênticas.
- Rejeição de registros conflitantes para a mesma chave país/data.
- Monitoramento de conversões inválidas por coluna.
- Validação do Parquet antes do upload.

O contrato de campos e tipos está em `src/silver/schema.py`.

### Gold

A camada Gold produz três datasets analíticos.

| Dataset | Granularidade | Conteúdo |
|---|---|---|
| `country_indicators` | Código da entidade | Casos, mortes, população e taxas |
| `continent_indicators` | Continente | Totais, taxas agregadas e cobertura |
| `global_daily_metrics` | Data | Novos casos, novas mortes e cobertura |

Os indicadores por país utilizam a observação mais recente disponível
para cada código.

Os indicadores continentais são agregados a partir dos registros Gold
por país. A série diária é calculada diretamente do Silver.

Cada execução publica os arquivos em uma pasta própria.

```text
data/gold/
  manifest.json
  runs/
    <run_id>/
      country_indicators.parquet
      continent_indicators.parquet
      global_daily_metrics.parquet
```

O manifesto identifica a origem Silver, os arquivos produzidos e suas
contagens de linhas.

A publicação do manifesto ocorre após a geração dos três arquivos.
O carregador PostgreSQL utiliza esse manifesto para localizar os dados
da mesma execução.

### PostgreSQL

A carga substitui os registros das três tabelas Gold em uma transação.

O processo rejeita datasets vazios e verifica as contagens após a
inserção.

As tabelas estão no schema `gold`.

## Tecnologias

| Tecnologia | Uso no projeto |
|---|---|
| Python | Execução das etapas e integração |
| Requests | Download HTTP |
| DuckDB | Transformações SQL e leitura de Parquet |
| Apache Parquet | Armazenamento colunar |
| Boto3 e SILO | Armazenamento compatível com S3 |
| PostgreSQL e Psycopg | Carga e consulta dos dados Gold |
| Pandas | Análise exploratória |
| Docker Compose | Infraestrutura local |
| pytest e pytest-cov | Testes e cobertura |
| Ruff | Verificação estática |
| GitHub Actions | Integração contínua |
| Power BI | Visualização dos indicadores |

A análise exploratória com gráficos também utiliza `matplotlib`,
que precisa ser instalada separadamente da lista atual de dependências.

## Qualidade dos dados

O pipeline preserva valores ausentes e utiliza `NULLIF` nas divisões
para evitar divisão por zero.

As taxas por milhão são calculadas a partir dos totais disponíveis.
Diferenças de cobertura entre casos e população podem afetar sua
interpretação.

O limite de conversões inválidas é configurável pela variável
`SILVER_INVALID_CONVERSION_RATE_THRESHOLD`.

O valor padrão é `0.01`. Ao ultrapassar esse limite, o pipeline registra
um alerta sem interromper a transformação.

Também estão disponíveis consultas SQL para verificar volumes,
cobertura, duplicatas e reconciliação dos indicadores.

## Como executar

### Pré-requisitos

- Git
- Python 3.14
- Docker com Compose
- Acesso à internet

Os comandos abaixo utilizam PowerShell.

### 1. Preparar o ambiente

```powershell
git clone https://github.com/agabrielsto/covid-data-engineering.git
cd covid-data-engineering

python -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Configure as credenciais locais no arquivo `.env`.

O arquivo contém configurações de PostgreSQL e armazenamento S3.
Não publique credenciais no GitHub.

### 2. Iniciar a infraestrutura

```powershell
docker compose up -d
docker compose ps
```

O Compose inicia PostgreSQL e SILO.

O pipeline cria os buckets necessários quando eles ainda não existem.

### 3. Executar o pipeline

Execute os comandos na raiz do repositório.

```powershell
python -m src.ingestion.ingest_owid
python -m src.silver.transform_covid
python -m src.gold.build_country_indicators
python -m src.gold.load_gold_postgres
```

A etapa Gold seleciona o arquivo Silver local mais recentemente modificado.

A carga PostgreSQL substitui os dados das tabelas Gold. Utilize uma
instância destinada ao projeto.

### 4. Consultar os dados

As consultas SQL estão disponíveis em `sql/`.

- `01_create_schema.sql` define as tabelas Gold.
- `02_validation_queries.sql` reúne verificações dos dados.
- `03_analysis_queries.sql` contém consultas analíticas.

Para conectar o Power BI, utilize o conector PostgreSQL com as
configurações do ambiente local e selecione as tabelas do schema `gold`.

### 5. Executar os testes

```powershell
python -m ruff check
python -m pytest -v --cov=src --cov-report=term-missing
```

Os testes de integração exigem PostgreSQL e SILO disponíveis.

O workflow do GitHub Actions configura esses serviços e executa
verificações de código e testes automatizados.

## Testes

A suíte cobre comportamentos relevantes para o processamento e a carga.

- Retry e limpeza após falhas de download.
- Conversões e mudanças no schema Silver.
- Duplicatas e conflitos de chave.
- Cálculo e agregação dos indicadores Gold.
- Preservação de valores ausentes.
- Publicação e leitura do manifesto Gold.
- Falha durante a geração de um snapshot.
- Idempotência e rollback da carga PostgreSQL.
- Verificações de acesso ao armazenamento S3.

## Estrutura do projeto

```text
dashboard/         # Aplicação web e API de leitura
src/
  ingestion/       # Ingestão do OWID
  silver/          # Contrato, transformação e validação
  gold/            # Indicadores e carga PostgreSQL
  analysis/        # Análise exploratória
  utils/           # Logs, linhagem e acesso S3

sql/               # Schema e consultas SQL
tests/             # Testes automatizados
docs/              # Documentação e imagem do dashboard
scripts/           # Inspeção de dados
.github/workflows/ # Integração contínua
```

## Resultados históricos

Uma execução local realizada em 27/11/2026 registrou os seguintes
resultados.

| Indicador | Resultado |
|---|---:|
| Tamanho do CSV | 178,01 MiB |
| Registros Silver | 635.097 |
| Chaves país/data duplicadas após validação | 0 |
| Entidades Gold por código | 239 |
| Última observação da fonte | 08/11/2026 |

Os valores dependem do snapshot utilizado. A execução atual deve ser
medida separadamente.

## Decisões e limitações

- DuckDB executa as transformações locais e produz arquivos Parquet.
- O SILO armazena os dados Bronze e Silver.
- O PostgreSQL atende às consultas sobre os datasets Gold.
- As etapas são executadas manualmente em sequência.
- A seleção do Silver por horário de modificação tem limitações de
  rastreabilidade.
- As datas das observações nacionais podem diferir.
- A atualização dos dados do relatório Power BI permanece sem validação registrada.

## Documentação

- [Arquitetura](docs/architecture.md)
- [Qualidade dos dados](docs/data_quality.md)
- [Dicionário de dados](docs/data_dictionary.md)
