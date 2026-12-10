# Pipeline de Dados Epidemiológicos

![CI](https://github.com/agabrielsto/covid-data-engineering/actions/workflows/ci.yml/badge.svg?branch=master)

Projeto de engenharia de dados que coleta, processa, valida e disponibiliza dados globais de COVID-19 da [Our World in Data (OWID)](https://ourworldindata.org/coronavirus), usando arquitetura Medallion e uma camada de relatórios no Power BI.

## Painel analítico

O relatório do Power BI conecta-se ao PostgreSQL e apresenta casos confirmados, mortes, taxa de letalidade, população, cobertura geográfica, tendências globais diárias, ranking de países e distribuição por continente. Também há uma página separada de qualidade dos dados. A formatação percentual da taxa de letalidade e as medidas por milhão, calculadas com totais agregados, foram revisadas. Os cartões e as interações dos filtros foram verificados no Power BI Desktop.

![Painel analítico de COVID-19](docs/images/dashboard-overview.png)

## Arquitetura de dados

```mermaid
flowchart TD
    A["CSV da OWID"] --> B["Python / Requests"]
    B --> C["Bronze: CSV no SILO / S3"]
    C --> D["DuckDB / SQL"]
    D --> E["Silver: Parquet validado no SILO / S3"]
    E --> F["Gold: Parquet local"]
    F --> G["Indicadores por país"]
    F --> H["Indicadores por continente"]
    F --> I["Métricas globais diárias"]
    G --> J["PostgreSQL"]
    H --> J
    I --> J
    J --> K["Power BI"]
```

A camada Gold lê o artefato Silver local mais recente. Bronze e Silver também são armazenadas no SILO. O Docker Compose executa PostgreSQL e SILO; o pipeline Python é executado em um ambiente virtual local.

## Tecnologias

| Tecnologia | Finalidade |
|---|---|
| Python, Requests | Coleta de dados e execução do pipeline |
| SQL, DuckDB | Transformações analíticas e validação |
| Pandas | Análise exploratória |
| Apache Parquet | Armazenamento colunar |
| SILO, Boto3 | Armazenamento compatível com S3 e acesso aos objetos |
| PostgreSQL, Psycopg | Disponibilização analítica e integração com o banco |
| Docker Compose | Infraestrutura local |
| Pytest, pytest-cov, Ruff, GitHub Actions | Testes automatizados, cobertura, análise estática e integração contínua |
| Power BI | Relatórios analíticos |

## Pipeline ETL

- **Bronze:** transmite o CSV da OWID, valida as colunas obrigatórias de país e data, mantém uma cópia local e envia o arquivo original ao SILO com uma chave particionada por data.
- **Silver:** obtém o objeto Bronze mais recente, normaliza os tipos com DuckDB SQL, remove registros inválidos de país/data e duplicatas idênticas, rejeita conflitos para a mesma chave país/data, valida a saída e publica o Parquet no SILO.
- **Gold:** seleciona o arquivo Silver local mais recente e gera datasets Parquet de indicadores por país, por continente e globais diários. Calcula taxas com proteção contra divisão por zero e preserva valores ausentes.
- **Disponibilização:** carrega os três datasets Gold no PostgreSQL dentro de uma transação. Rejeita entradas vazias e confere a quantidade de linhas carregadas.

## Modelo analítico

| Tabela PostgreSQL | Granularidade | Principais métricas |
|---|---|---|
| `gold.country_indicators` | Uma linha por código de país/território | Casos acumulados, mortes, população, taxas e data da última observação |
| `gold.continent_indicators` | Uma linha por continente | Totais agregados, taxas e cobertura dos registros |
| `gold.global_daily_metrics` | Uma linha por data | Novos casos, novas mortes e cobertura dos registros |

A agregação global diária exclui registros sem país, código ou continente. Os indicadores por país usam a observação mais recente disponível para cada entidade; as datas podem variar entre entidades. Valores ausentes não equivalem a zero. Taxas agregadas por milhão podem ser afetadas pela cobertura incompleta de população e casos.

## Qualidade de dados e observabilidade

- Verificação dos campos obrigatórios de país/data e da unicidade da chave país/data na Silver.
- Remoção de duplicatas idênticas e rejeição de registros conflitantes.
- Verificação de datasets vazios, validação da quantidade de linhas e carga transacional.
- Contagem de cobertura dos registros e preservação de métricas ausentes.
- Registro em log do início, conclusão, duração, falhas e métricas operacionais de cada etapa.
- Verificação de acesso aos buckets S3 antes da coleta e transformação.
- Os metadados S3 da Silver vinculam cada objeto Parquet à origem Bronze; a Gold grava um `manifest.json` por execução com a origem e a quantidade de linhas de cada saída.

Consulte as [regras de qualidade dos dados](docs/data_quality.md), as [notas de arquitetura](docs/architecture.md) e o [dicionário de dados](docs/data_dictionary.md).

## Estrutura do projeto

Caminhos principais:

```text
.github/workflows/ci.yml
docs/
scripts/inspect_silver.py
sql/
src/
  analysis/
  ingestion/ingest_owid.py
  silver/transform_covid.py
  gold/build_country_indicators.py
  gold/load_gold_postgres.py
  utils/observability.py
  utils/s3.py
tests/
.env.example
docker-compose.yml
requirements.txt
README.md
```

## Como começar

Pré-requisitos: Git, Python 3.14, Docker com Compose e acesso à internet.

### 1. Configurar o ambiente (Windows PowerShell)

```powershell
git clone https://github.com/agabrielsto/covid-data-engineering.git
cd covid-data-engineering
git switch master
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Configure as credenciais locais em `.env`. Nunca versione esse arquivo.

A variável `SILVER_INVALID_CONVERSION_RATE_THRESHOLD` define o limite de alerta para conversões inválidas em cada coluna (padrão: `0.01`, ou 1%). Ao ultrapassar o limite, o pipeline registra um aviso e continua a transformação.

### 2. Iniciar a infraestrutura

```powershell
docker compose up -d
docker compose ps
```

As etapas Bronze e Silver criam no SILO os buckets necessários quando ainda não existem. A API S3 usa a porta 9000; o PostgreSQL usa a porta do host configurada em `PG_PORT`. Confira se o PostgreSQL está pronto com `docker compose ps`.

### 3. Executar o pipeline

```powershell
python -m src.ingestion.ingest_owid
python -m src.silver.transform_covid
python -m src.gold.build_country_indicators
python -m src.gold.load_gold_postgres
```

Execute os comandos na ordem indicada, a partir da raiz do repositório. Cada etapa depende dos artefatos produzidos pela etapa anterior.

### 4. Executar os testes

```powershell
python -m pytest -v --cov=src --cov-report=term-missing
python -m ruff check
```

Os testes de integração exigem os serviços PostgreSQL e S3 configurados. O GitHub Actions executa a suíte no Ubuntu com ambos os serviços.

### 5. Conectar o Power BI

Use o conector PostgreSQL com o host, a porta e o banco configurados em `.env`. Importe as tabelas necessárias do schema `gold`. Não exponha credenciais do banco na documentação dos relatórios.

## Testes e integração contínua

Os testes cobrem conversão de tipos, desvio de esquema, monitoramento de conversões inválidas, tratamento de duplicatas, validação, cálculos Gold, valores ausentes, carga PostgreSQL, idempotência, rollback, registro em logs e verificação dos buckets S3. A CI executa Ruff e a suíte de testes com relatório de cobertura em envios para o repositório e solicitações de alteração (pull requests).

## Resultados

Execução local histórica de 27 de novembro de 2026 (não representa um benchmark do commit atual):

| Métrica | Resultado observado |
|---|---:|
| CSV de origem | 178,01 MiB |
| Registros Silver | 635.097 |
| Chaves país/data duplicadas após validação | 0 |
| Entidades por país/território na Gold | 239 |
| Observação mais recente na origem | 2026-11-08 |
| Testes locais naquela execução | 21 aprovados |

Os resultados dependem da versão dos dados de origem. A suíte ampliada e o desempenho ponta a ponta devem ser medidos separadamente.

## Validação do relatório

- Medidas DAX e interações dos filtros verificadas no Power BI Desktop.

---

Projeto de portfólio sobre engenharia de dados, reprodutibilidade, qualidade dos dados e análise.
