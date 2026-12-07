# Bitcoin Quant Lab

Plataforma de **pesquisa quantitativa** sobre Bitcoin: coleta de dados reais, features causais, modelos de
Machine Learning, validação walk-forward, backtest com custos, paper trading auditável e uma interface no estilo TradingView.

> **Não é um robô de trading.** O sistema não envia ordens reais e não usa alavancagem. O objetivo é
> verificar empiricamente se existe uma vantagem estatística **depois dos custos**. A hipótese padrão é que não existe.

## Resultado atual (v0.6, honesto)

Dados: Binance BTC/USDT spot, 15m, dez/2021 → dez/2026. Validação walk-forward fora da amostra:
jul/2023 → dez/2025 (~84 mil previsões). O último ano está reservado como holdout e **ainda não foi usado**.

| Horizonte | Melhor AUC [IC95%] | Expectância bruta (sem custo) | Custo ida+volta | Edge líquido significativo? |
|---|---|---|---|---|
| 15 min | 0,549 [0,545; 0,552] (LightGBM) | ~1,5 bps/trade | 10–23 bps | **Não** |
| 1 h | 0,549 [0,543; 0,554] (LightGBM) | ~2,3 bps/trade | 10–23 bps | **Não** |
| 4 h | 0,548 [0,538; 0,560] (XGBoost) | ~3,7 bps/trade (n.s.) | 10–23 bps | **Não** |

**Leitura:** existe capacidade de prever a direção melhor que o acaso, estável nos 5 folds e nos 3 regimes
de volatilidade. Mas o ganho médio por operação é **uma ordem de grandeza menor que o custo**. Com custos
realistas, o motor de decisão escolhe "não operar" na grande maioria dos candles (83% a 99,9%, conforme
horizonte e custo), e os trades restantes não têm expectância significativa. Detalhes e ablação em [`docs/EXPERIMENTS.md`](docs/EXPERIMENTS.md).

## Estado das funcionalidades

| Área | Implementado | Testado | Observação |
|---|---|---|---|
| Coleta Binance (REST paginado, retries, só candles fechados) | ✅ | ✅ (mock HTTP) | 5 anos baixados |
| Qualidade de dados (lacunas, duplicatas, OHLC) | ✅ | ✅ | |
| Features causais + 1h/4h sem look-ahead | ✅ | ✅ (teste de perturbação do futuro) | |
| Walk-forward + purge + holdout | ✅ | ✅ (inclusive resolução µs do pandas 3) | |
| Modelos: baselines, logística, XGBoost, LightGBM (classificação + regressão) | ✅ | ✅ (controles negativo/positivo) | hiperparâmetros fixos |
| Motor de decisão (compra/venda/não operar) | ✅ | ✅ | regra simples |
| Backtest com custos, stops, limites de risco | ✅ | ✅ | |
| Métricas com IC (bootstrap em blocos) e Bonferroni | ✅ | ✅ | |
| Paper trading (ledger imutável + executor) | ✅ | ✅ (ledger) / manual (executor ao vivo) | rodar por semanas |
| API FastAPI | ✅ | ✅ | |
| Frontend (9 páginas) | ✅ 6 páginas funcionais, 3 parciais | build + inspeção visual | Risco/Config. parciais |
| Calibração, regressão quantílica, Optuna, SHAP | ⬜ | | fase 2 ([ROADMAP](docs/ROADMAP.md)) |
| Funding rate, open interest, livro de ofertas, Coinbase | ⬜ | | fase 3, se justificar |

## Instalação

Pré-requisitos: Python ≥ 3.11 e Node ≥ 20.

```bash
# backend
python -m venv .venv
.venv\Scripts\activate            # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -e "backend[dev]"

# frontend
cd frontend && npm ci && cd ..
```

## Uso

```bash
btcquant fetch --interval 15m 1h 4h --days 1825     # ~2 min; dados em ./data (fora do Git)
btcquant quality --interval 15m
btcquant experiment --interval 15m --horizon 1        # ~2 min; relatório em data/reports/<id>
btcquant train --model logistic --report <id>         # artefato em data/models
btcquant paper --model-path data/models/<id>.joblib   # loop: prevê e registra a cada candle fechado

btcquant serve                                         # API em http://127.0.0.1:8000 (docs em /docs)
cd frontend && npm run dev                             # interface em http://127.0.0.1:5173
```

Testes: `pytest backend/tests` (35 testes) · lint: `ruff check backend` · frontend: `npm run build`.

## Estrutura

```
backend/src/btcquant/   data · features · validation · models · decision · backtest · research · paper · api · cli
backend/tests/          testes de vazamento, purge, backtest, ledger, cliente, controles, API
frontend/src/           React + TS + Tailwind + Lightweight Charts 5.3.0
docs/                   AUDIT · ARCHITECTURE · METHODOLOGY · API · ROADMAP · EXPERIMENTS
legacy/v5/              versão anterior, preservada sem alterações para referência
```

## Documentação

- [Auditoria da v5](docs/AUDIT.md): problemas por criticidade, com evidência linha a linha
- [Arquitetura](docs/ARCHITECTURE.md) e [contrato temporal](docs/ARCHITECTURE.md#contrato-temporal-o-mais-importante-do-projeto)
- [Metodologia](docs/METHODOLOGY.md)
- [API e CLI](docs/API.md)
- [Registro de experimentos](docs/EXPERIMENTS.md)
- [Roadmap](docs/ROADMAP.md) · [Changelog](CHANGELOG.md)

## Avisos

- BTC/USDT spot da Binance **não é** o CFD de Bitcoin da Mitrade: preço, spread, financiamento e execução diferem.
- Os perfis de custo são suposições documentadas, não tarifas oficiais. Meça os custos reais antes de qualquer conclusão.
- Nada aqui é recomendação de investimento.
