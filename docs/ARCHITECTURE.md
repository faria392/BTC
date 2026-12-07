# Arquitetura

## Visão geral

```
                        ┌───────────────────────────── frontend (React + TS + Tailwind) ─────────────────────────────┐
  Binance (público)     │  Mercado ao vivo: Lightweight Charts v5 ◄── WebSocket kline + REST (backfill)              │
  data-api.binance.vision ◄─┤  Dashboard / ML / Backtesting / Paper / Dados ◄── /api (proxy Vite) ──┐                  │
  data-stream.binance.vision └──────────────────────────────────────────────────────────────────────┼──────────────────┘
          ▲                                                                                       │
          │ REST paginado (somente candles fechados)                                              ▼
┌─────────┴──────────────────────────── backend: pacote Python `btcquant` ─────────────────────────────────────────────┐
│ data/       binance.py (cliente, retries, rate limit) · store.py (Parquet + proveniência) · quality.py · ingest.py │
│ features/   technical.py (indicadores causais) · build.py (dataset, rótulos, multi-timeframe as-of)                │
│ validation/ splits.py (holdout + walk-forward com purge/embargo)                                                    │
│ models/     registry.py (baselines, logística, XGBoost, LightGBM) · artifact.py (treino final + joblib)             │
│ decision/   engine.py (custos, regra compra/venda/não operar, explicação)                                           │
│ backtest/   engine.py (eventos barra a barra, stops, limites de risco) · metrics.py (ML + financeiras + bootstrap)  │
│ research/   experiment.py (protocolo completo → relatório JSON + previsões OOS em Parquet)                          │
│ paper/      ledger.py (SQLite append-only + cadeia de hashes) · runner.py (loop por candle fechado)                 │
│ api/        main.py (FastAPI, somente leitura + previsão) · cli.py (`btcquant ...`)                                  │
└────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
          │
          ▼
  data/ (fora do Git)   raw/binance_spot/BTCUSDT/{15m,1h,4h}.parquet (+ .meta.json)
                        reports/<id>/report.json, oos_predictions.parquet
                        models/<id>.joblib (+ .json com metadados)
                        paper.sqlite3
```

## Decisões e justificativas

| Decisão | Por quê | Alternativa considerada |
|---|---|---|
| **Pacote Python + CLI** como núcleo | Pesquisa reproduzível exige scripts versionados; a interface só consome resultados | Lógica no navegador (v5): impossível testar, duplicada |
| **Parquet** para candles | Colunar, tipado, compacto (175 mil candles de 15m ≈ 13 MB) | CSV (sem tipos), SQLite (lento para análise) |
| **SQLite** para paper trading | Transações, triggers append-only, arquivo único; a migração para PostgreSQL é direta (SQL padrão) | localStorage (v5): apagável |
| **Relatórios JSON** por experimento | Cada execução é imutável e traz config, fingerprint dos dados e versões das bibliotecas | **MLflow**: adiado. Com menos de ~50 experimentos o JSON basta; reavaliar na fase 2 |
| **FastAPI** somente leitura | Nenhum endpoint aceita dados para treino; CORS restrito; 127.0.0.1 | Servidor HTTP manual da v5 (aceitava POSTs de qualquer site) |
| Gráfico ao vivo **direto da Binance** no navegador | Dados públicos; evita um proxy de WebSocket no backend sem ganho real | Backend como proxy, a considerar se houver várias fontes |
| **Lightweight Charts com versão fixada** (npm) | A v5 sem versão fixada quebrou o app (AUDIT C1) | CDN sem versão |
| Sem Docker, sem ORM, sem Redis/Celery | Não há necessidade comprovada; cada dependência é custo de manutenção | Avaliar quando houver deploy remoto |
| Optuna, SHAP, MLflow **adiados** | Otimizar hiperparâmetros antes de existir edge líquido aumenta o risco de overfitting e não resolve o problema de custo | Fase 2, com validação aninhada |

## Contrato temporal (o mais importante do projeto)

Para cada candle base `t` (abertura `open_time`):

| Momento | Definição |
|---|---|
| Informação disponível | candles com `open_time ≤ t` (fechados) e candles maiores com `fechamento ≤ decision_time` |
| `decision_time` | `open_time + intervalo` (fechamento de t) |
| Entrada | `open[t+1]` (+ meio spread + slippage) |
| Saída por tempo | `open[t+1+h]` |
| Rótulo de regressão | `log(open[t+1+h] / open[t+1])` |
| Rótulo de classificação | rótulo de regressão > 0 |

Garantido por testes em `backend/tests/test_features_leakage.py`: alterar qualquer dado posterior a T não muda nenhuma feature com `decision_time ≤ T`, inclusive as features de 1h e 4h.

## Multi-timeframe

Os timeframes maiores são **derivados por agregação** dos candles base (uma única fonte de verdade), mantendo
apenas buckets completos (`resample_closed`). Cada candle maior fica disponível no seu fechamento
(`available_at`) e é unido por `merge_asof(direction="backward")` com tolerância igual ao próprio intervalo.
Assim, um candle de 1h ou 4h ainda aberto nunca contribui, e uma lacuna nos dados descarta a linha em vez de reaproveitar um valor velho.

## Fluxo de pesquisa

```
btcquant fetch → btcquant quality → btcquant experiment (dev walk-forward, holdout intocado)
   → [iterações: ablação, horizontes, custos — cada uma registrada em docs/EXPERIMENTS.md]
   → btcquant experiment --evaluate-holdout (UMA vez, configuração congelada)
   → btcquant train --report <id> → btcquant paper (prospectivo, semanas/meses)
```
