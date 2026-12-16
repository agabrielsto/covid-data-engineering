# Arquitetura do dashboard

```text
OWID → Bronze (MinIO) → Silver (Parquet) → Gold (Parquet)
                                               ↓
                                           PostgreSQL
                                               ↓
                                       FastAPI, leitura
                                               ↓
                                      React + TypeScript

Silver → cache local opcional → API de histórico nacional
Gold → manifesto local opcional → API de linhagem
```

## Contrato de dados

- `gold.country_indicators` contém uma linha por código, com país, continente, última observação, totais, população, taxas por milhão e letalidade.
- `gold.continent_indicators` contém uma linha por continente, agregados e contagens de cobertura.
- `gold.global_daily_metrics` contém novos casos e mortes por data, com contagens de registros e cobertura. Não oferece recorte por país ou continente.

A API lê as três tabelas em uma transação consistente somente leitura. Os nomes das tabelas e colunas são fixos. O histórico opcional consulta Parquet com parâmetros para caminho, código e data. O endpoint limita a comparação a dois códigos. O leitor Gold Parquet usa o manifesto versionado e restringe os caminhos ao diretório configurado.

## Regras analíticas

Os totais globais somam uma única observação por código. A data de cada país pode variar. Para as taxas globais, o numerador e o denominador usam somente países com ambos os valores disponíveis. A letalidade é a razão entre mortes e casos, multiplicada por 100. As taxas por milhão usam população e o fator 1.000.000. A cobertura dos totais pode diferir da cobertura das taxas.

Os indicadores continentais são os valores publicados na Gold. A validação reproduz a regra de agregação do pipeline para comparar somas e taxas. A média móvel global requer sete datas consecutivas com valores presentes. Valores ausentes permanecem ausentes. Correções negativas da série diária são preservadas.

O mapa associa códigos ISO alfa-3 a identificadores numéricos. Códigos sem correspondência ficam sem representação geográfica. A escala logarítmica limita os extremos aos percentis 5 e 95 dos valores disponíveis. A seleção pelo ranking e pela página de países continua disponível.

A série nacional é lida da Silver até a data Gold de cada país. A API rejeita datas duplicadas e confere os totais de casos e mortes e a população na última observação. Os valores por milhão usam a população de cada dia.

## Qualidade e observabilidade

A página de qualidade mede nulos e unicidade no snapshot retornado. Chaves duplicadas impedem a entrega do snapshot. O manifesto local contém identificador, horário de geração e contagens dos arquivos Gold. Sua presença não comprova uma carga no PostgreSQL. Histórico de execuções, duração, erros e mudanças de schema não são persistidos nessas tabelas e não são apresentados como monitoramento ao vivo.

## Tecnologias

| Tecnologia | Papel |
| --- | --- |
| React e TypeScript | Navegação e componentes tipados |
| Vite | Desenvolvimento e build estático |
| Apache ECharts | Séries temporais, zoom e mapa |
| world-atlas e topojson-client | Geometria do mapa |
| Lucide | Ícones de interface |
| FastAPI e pg8000 | API HTTP e acesso PostgreSQL |
| DuckDB | Leitura opcional de Parquet |
| Playwright, pytest e Vitest | Verificação de interface e testes |
| Docker | Empacotamento isolado da aplicação |

CSS próprio mantém os tokens e componentes visuais pequenos. Tailwind e shadcn/ui foram dispensados para reduzir dependências de interface. O driver pg8000 mantém o acesso PostgreSQL em Python puro. A API dedicada evita credenciais no navegador. ECharts fornece mapas, zoom e séries no mesmo componente. O frontend carrega a biblioteca de gráficos sob demanda.

## Versão pública

O GitHub Pages serve arquivos estáticos exportados da Gold e da Silver. A exportação confere a última observação nacional contra a Gold. A interface informa a data da exportação e não apresenta conexão ativa com o banco. Credenciais e arquivos de ambiente não fazem parte da publicação.
