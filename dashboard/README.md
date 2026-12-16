# COVID Analytics

[Acessar a versão pública](https://agabrielsto.github.io/covid-data-engineering/)

Dashboard web de análise epidemiológica sobre os dados do pipeline Medallion. A aplicação consulta a Gold no PostgreSQL em transações somente leitura. Um snapshot Parquet Gold também pode ser usado explicitamente. A série histórica nacional é opcional e vem da Silver, com conferência do último registro contra a Gold.

![Visão global](docs/screenshots/visao-global.png)

## Páginas

| Página | Conteúdo |
| --- | --- |
| Visão global | Indicadores nacionais agregados, série diária global, média móvel de sete dias, mapa e ranking |
| Países | Comparação de dois países, indicadores, ranking e histórico Silver validado quando disponível |
| Continentes | Indicadores, população, taxas e participação nos casos |
| Qualidade dos dados | Contagens, chaves distintas e valores ausentes no snapshot consultado |
| Pipeline | Fluxo Medallion e metadados do manifesto Gold local, quando disponível |

Os filtros de período se aplicam à série global. O ranking pode ser filtrado por continente e ordenado por indicador. A busca de países aceita nome ou código. Os gráficos oferecem zoom e tooltips. A exportação CSV respeita a seleção da página.

## Execução local

Requisitos

- Node.js 22 ou superior e npm
- Python 3.14, conforme a versão usada no pipeline
- PostgreSQL com as três tabelas Gold carregadas

Na pasta `dashboard`, copie `.env.example` para `.env` e configure as credenciais de leitura e a porta publicada pelo PostgreSQL. O arquivo `.env` é ignorado pelo Git. A API também aceita as variáveis `PG_*` do `.env` da raiz quando não definidas no dashboard.

No PowerShell

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r api/requirements-dev.txt
npm ci
```

Em dois terminais, a partir de `dashboard`

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.app:app --host 127.0.0.1 --port 8000
```

```powershell
npm run dev
```

Abra [http://127.0.0.1:5173](http://127.0.0.1:5173). O Vite encaminha `/api` à API. A documentação interativa da API fica em [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

Para servir a versão compilada pela própria API

```powershell
npm run build
.\.venv\Scripts\python.exe -m uvicorn api.app:app --host 127.0.0.1 --port 8000
```

Abra [http://127.0.0.1:8000](http://127.0.0.1:8000).

### Histórico nacional opcional

O histórico não existe nas tabelas Gold. Para habilitá-lo, instale as dependências opcionais e configure as variáveis `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` e `AWS_DEFAULT_REGION` para acesso de leitura ao bucket `silver`. O comando copia o Parquet mais recente para o cache local do dashboard.

```powershell
.\.venv\Scripts\python.exe -m pip install -r api/requirements-silver.txt
.\.venv\Scripts\python.exe -m api.fetch_silver
```

Defina `SILVER_FILE=.runtime/silver.parquet` no `.env` e reinicie a API. O cache é uma cópia local. Atualize-o quando necessário. A API só publica uma série se a data, os casos, as mortes e a população do último registro coincidirem com a Gold. Essa verificação não comprova a identidade de todas as observações anteriores. Sem arquivo ou com divergência, a interface informa a indisponibilidade.

### Parquet Gold

Para consultar um snapshot local sem PostgreSQL, configure `DATA_SOURCE=parquet` e `GOLD_DIR` com o diretório que contém `manifest.json` e os arquivos apontados por ele. O leitor valida os caminhos e consulta os Parquets em modo somente leitura.

### Docker

Com o PostgreSQL existente acessível pelo host, configure `dashboard/.env` e execute

```powershell
docker compose --env-file .env -f compose.yml up --build
```

A aplicação fica em [http://127.0.0.1:8000](http://127.0.0.1:8000). A porta do banco em `PG_PORT` deve ser a porta publicada no host. O padrão do contêiner é `host.docker.internal`. Para outro endereço, configure `DASHBOARD_PG_HOST`. O Compose do dashboard não cria nem altera o banco existente. O diretório `.runtime` é montado somente leitura para acesso ao histórico opcional. Para incluir o manifesto Gold local, acrescente `-f compose.gold.yml` antes de `up`. O diretório é montado somente leitura. A porta HTTP pode ser alterada por `DASHBOARD_PORT`.

## Variáveis de ambiente

| Variável | Uso |
| --- | --- |
| `DATA_SOURCE` | `postgres` (padrão) ou `parquet` |
| `PG_HOST`, `PG_PORT`, `PG_DATABASE`, `PG_USER`, `PG_PASSWORD` | Conexão PostgreSQL no servidor |
| `GOLD_DIR` | Diretório do manifesto Gold local |
| `SILVER_FILE` | Caminho opcional do Parquet Silver |
| `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `AWS_DEFAULT_REGION` | Download opcional da Silver |
| `API_PROXY_URL` | Destino do proxy Vite em desenvolvimento |
| `DASHBOARD_PG_HOST`, `DASHBOARD_PORT` | Endereço do banco e porta HTTP no Compose |

Use um usuário PostgreSQL com `USAGE` no schema `gold` e `SELECT` nas três tabelas. A API inicia transações `READ ONLY`, com isolamento `REPEATABLE READ` e timeout de consulta. Credenciais permanecem no servidor. O Compose publica a porta apenas em loopback. Para exposição pública, configure autenticação, TLS, limites de requisição e uma política de acesso adequada.

## Verificação

```powershell
.\.venv\Scripts\python.exe -m pytest api -q
npm test
npm run build
.\.venv\Scripts\python.exe -m api.validate_gold
```

O último comando consulta a fonte configurada e confere totais e taxas continentais contra os registros nacionais da Gold. Os testes unitários usam dados sintéticos restritos a fixtures.

Com API e Vite em execução e Chrome instalado

```powershell
.\.venv\Scripts\python.exe tests/browser_check.py
```

O teste navega pelas cinco páginas, verifica filtros, exportação, gráfico nacional e largura móvel. As capturas são salvas em `docs/screenshots`. A variável `DASHBOARD_URL` permite selecionar outro endereço.

## Arquitetura e métricas

Consulte [Arquitetura](docs/architecture.md) e a [sugestão para o README principal](docs/readme-suggestion.md). O dashboard é independente do Power BI e não modifica o pipeline.

Fonte dos dados [Our World in Data](https://ourworldindata.org/coronavirus). Os valores refletem registros publicados, sujeitos a revisões e diferenças de cobertura. As datas nacionais podem variar. A data exibida na visão global é a observação nacional mais recente, sem indicar a hora da carga.

## Publicação estática

O GitHub Pages serve um snapshot público dos indicadores derivados do OWID. A aplicação publicada oferece filtros, gráficos, exportação e séries nacionais validadas no momento da exportação. Ela não consulta o PostgreSQL nem atualiza os dados em tempo real. A data da exportação aparece no rodapé.

Para atualizar o snapshot, configure uma conexão de leitura com a Gold e `SILVER_FILE` apontando para o Parquet Silver público. Na pasta `dashboard`, execute

```powershell
.\.venv\Scripts\python.exe -m api.export_static
```

Revise as alterações em `static-data/` antes de enviá-las ao GitHub. O workflow `pages.yml` compila e publica o snapshot. A versão local continua usando a API por padrão.
