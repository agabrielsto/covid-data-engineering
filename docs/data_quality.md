# Qualidade de Dados — COVID-19 Global Data Pipeline

## Controles implementados

| Camada | Controle |
|---|---|
| Bronze | Sucesso HTTP, presença de country/date, criação idempotente do bucket, acesso e preservação do CSV original |
| Silver | TRY_CAST para tipos, descarte de país/data inválidos, remoção de duplicatas idênticas, bloqueio de conflitos de chave country/date |
| Silver | `src/silver/schema.py` declara uma vez os campos e tipos consumidos; colunas ausentes interrompem a transformação e colunas adicionais são registradas |
| Silver | Contagem e log por coluna de conversões inválidas; gera alerta quando a taxa ultrapassa `SILVER_INVALID_CONVERSION_RATE_THRESHOLD` (padrão: 1%) |
| Silver | Validação de dataset não vazio, país/data não nulos e unicidade da chave antes do upload |
| Silver/Gold | Metadados Silver apontam para o objeto Bronze; manifesto Gold aponta para um snapshot completo e registra fonte e contagens por execução |
| Gold | Filtro de país/código/continente não nulos, seleção da última observação por código e NULLIF para divisões por zero |
| Gold | Contagens de cobertura por continente e por data; preservação de métricas ausentes |
| PostgreSQL | Rejeição de qualquer dataset vazio na carga completa, chaves primárias, transação única e conferência de contagem de linhas |
| SILO | Criação idempotente dos buckets Bronze e Silver; erros de permissão não são tratados como buckets ausentes |

A carga completa resolve as três saídas pelo manifesto Gold e usa TRUNCATE e INSERT; falhas na transação impedem a publicação parcial das três tabelas. A função legada de carga individual não aplica a mesma rejeição explícita de dataset vazio.

## Evidências históricas

Execução local de 27/11/2026, com dados até 08/11/2026. Os valores não constituem uma nova medição da versão atual.

| Métrica | Resultado |
|---|---:|
| Registros Silver | 635.097 |
| País/data duplicados após validação | 0 |
| Países nulos na Silver | 0 |
| Datas nulas na Silver | 0 |
| Entidades na Gold por código | 239 |
| Entidades sem casos acumulados | 6 |
| Entidades sem população | 2 |
| Cobertura de casos (233/239) | 97,49% |

A cobertura indica presença do campo, não exatidão epidemiológica. Valores nulos não são substituídos automaticamente por zero.

## Testes automatizados

Os testes cobrem conversões, deduplicação, conflitos, validações Silver, seleção da observação mais recente, cálculos Gold, agregações por continente/data, preservação de nulos, carga PostgreSQL, idempotência, rollback, rejeição de datasets vazios, logging e acesso S3.

```powershell
python -m pytest -v
```

Os testes de integração exigem serviços e configuração adequados. O workflow em .github/workflows/ci.yml executa Ruff e a suíte em Linux com PostgreSQL e SILO, publicando o relatório de cobertura no log do job. Localmente, use `python -m ruff check` e `python -m pytest -v --cov=src --cov-report=term-missing`.

## Observabilidade

Os módulos src/utils/observability.py e src/utils/s3.py registram etapas, duração, exceções e métricas operacionais, criam buckets ausentes e verificam acesso aos buckets necessários. Eventos de ingestão, transformações, conversões inválidas, leitura e carga seguem o logger configurado. LOG_LEVEL permite configurar a verbosidade.

## Limitações e próximos controles

- Medir descartes e variações de volume entre execuções.
- Validar faixas plausíveis e unicidade de código/data.
- Avaliar cobertura comparável entre numeradores e denominadores.
- Validar no Power BI Desktop as medidas DAX e interações do relatório após resolver o erro `System.OutOfMemoryException` ao abrir o PBIP. A revisão estática ajustou as taxas por milhão para usar totais agregados; a atualização de dados ainda não foi executada.

O limite de conversão gera um alerta no log e não interrompe a transformação. Os controles atuais não garantem qualidade estatística ou epidemiológica completa.
