# API HTTP

Base: `http://127.0.0.1:8000` (`btcquant serve`). Documentação interativa gerada pelo FastAPI em `/docs`.
Nenhum endpoint envia ordens. Nenhum endpoint aceita dados para treino. POSTs exigem o cabeçalho `X-BQL-Client: 1` (força preflight CORS; outros sites não conseguem dispará-los).

| Método | Caminho | Descrição |
|---|---|---|
| GET | `/api/health` | `{"status":"ok","version":"0.6.0","real_orders":false}` |
| GET | `/api/data/series` | Metadados de proveniência das séries armazenadas |
| GET | `/api/data/quality?interval=15m` | Relatório de qualidade (lacunas, duplicatas, OHLC) |
| GET | `/api/candles?interval=15m&limit=500` | Candles fechados armazenados (`time` em segundos UTC) |
| GET | `/api/experiments` | Lista de relatórios com resumo por modelo |
| GET | `/api/experiments/{id}` | Relatório completo (config, folds, métricas, curvas) |
| GET | `/api/models` | Artefatos treinados e seus metadados |
| POST | `/api/predict/latest?model_id=...` | Previsão para o último candle fechado (busca dados frescos na Binance). **Não** grava no ledger |
| GET | `/api/paper/predictions?limit=200&model_id=` | Registros do ledger com resultado, se liquidado |
| GET | `/api/paper/summary?starting_capital=10000` | Métricas prospectivas por modelo + verificação da cadeia de hashes |

## Exemplo

```bash
curl -s -X POST -H "X-BQL-Client: 1" "http://127.0.0.1:8000/api/predict/latest?model_id=logistic_15m_h1_20261207T034202Z"
```

```json
{
  "model_name": "logistic", "interval": "15m", "horizon": 1,
  "decision_time": "2026-12-07T03:30:00+00:00", "exit_time": "2026-12-07T03:45:00+00:00",
  "p_up": 0.532, "p_down": 0.468, "mu": 0.000165,
  "decision": "flat", "reason": "movimento previsto não cobre o custo de ida e volta",
  "cost_round_trip": 0.0023, "expected_net_return": 0.0,
  "limitations": ["Probabilidade ainda não calibrada em conjunto separado (fase 2).", "..."],
  "validated_by_report": "20261207T033508Z_15m_h1"
}
```

## CLI

```
btcquant fetch      --interval 15m 1h 4h --days 1825
btcquant quality    --interval 15m
btcquant experiment --interval 15m --horizon 1 [--models ...] [--drop-groups volume] [--long-only]
                    [--min-edge 0.0005] [--prob-margin 0.02] [--stop-loss 0.01 --take-profit 0.02]
                    [--evaluate-holdout]
btcquant train      --model logistic --interval 15m --horizon 1 --report <id-do-relatório>
btcquant paper      --model-path data/models/<id>.joblib [--once]
btcquant serve      [--port 8000] [--reload]
```
