# API HTTP

Base: `http://127.0.0.1:8000` (`btcquant serve`). Documentação interativa gerada pelo FastAPI em `/docs`.
Nenhum endpoint envia ordens. Nenhum endpoint aceita dados para treino. POSTs exigem o cabeçalho `X-BQL-Client: 1` (força preflight CORS; outros sites não conseguem dispará-los).

| Método | Caminho | Descrição |
|---|---|---|
| GET | `/api/health` | `{"status":"ok","version":"0.6.0","real_orders":false}` |
| GET | `/api/data/series` | Metadados da partição autorizada (`data/dev`, fechamento < 2025-12-01) |
| GET | `/api/data/quality?interval=15m` | Validação da partição autorizada (só 15m) |
| GET | `/api/candles?interval=15m&limit=500&end=` | Reprodução histórica: candles da partição autorizada (só 15m; `time` e `end` em segundos UTC) |
| GET | `/api/experiments` | Lista de relatórios; os que usam o período bloqueado vêm com `blocked: true` e sem métricas |
| GET | `/api/experiments/{id}` | Relatório completo; **423** se usar o período bloqueado (durante o bloqueio) |
| GET | `/api/models` | Artefatos treinados; `blocked: true` se treinados com o período bloqueado |
| POST | `/api/predict/latest?model_id=...` | Previsão para o último candle fechado (busca dados frescos na Binance). **Não** grava no ledger. Liberado pelo desvio D1 (sem ele, **423** até 2027-01-01) |
| GET | `/api/paper/predictions?limit=200&model_id=` | Registros do ledger com resultado, se liquidado. **423** até 2027-01-01 |
| GET | `/api/paper/summary?starting_capital=10000` | Métricas prospectivas por modelo + verificação da cadeia de hashes. **423** até 2027-01-01 |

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

## Período bloqueado (2025-12-01 → 2026-12-31)

Regra do usuário, sem exceção (`btcquant/blocked.py`, `frontend/src/lib/blocked.ts`, `docs/PREREG_E4_EXTREMES.md` seção 0).
Enquanto `agora < 2027-01-01`: a API nunca abre `data/raw` (que contém o período) e só lê `data/dev`; endpoints que consultariam
dados atuais ou artefatos com o período respondem **423**; a CLI recusa `fetch`, `quality`, `experiment`, `train` e `paper`
(código de saída 2); o frontend não conecta na Binance (`binance.ts` lança `BlockedPeriodError` antes de qualquer requisição) e
o gráfico usa a reprodução histórica. Depois do bloqueio, `fetchKlines` nunca pede candles anteriores a 2027-01-01.

**Desvio D1 (2026-12-07, decisão do usuário):** gráfico ao vivo e `POST /api/predict/latest` liberados durante o bloqueio
(`LIVE_DISPLAY_RELEASED`). O restante acima continua valendo. Ver `docs/PREREG_E4_EXTREMES.md`, seção "Desvios".

## Paper trading com dinheiro fictício (`/api/sim`)

Modos sintético e replay (partição autorizada). O prospectivo fica bloqueado até 2027-01-01 e depois exige `BTCQ_PAPER_PROSPECTIVE=1`.
Rotas, regras de execução e limitações em [PAPER_TRADING.md](PAPER_TRADING.md).

**Desvio D3 (2026-12-08, decisão do usuário):** o bloqueio de 01/12/2025 a 31/12/2026 foi retirado do app (`BLOCK_LIFTED`).
As respostas 423 acima deixam de ocorrer. A pesquisa do E4 continua só com `data/dev`.

## Simulação manual de entrada (`/api/manual`)

`POST /api/manual/entries {prediction_id}` registra a entrada (idempotente por previsão); `GET /api/manual/entries` devolve a lista e o resumo.
`/api/predict/latest` passa a devolver `prediction_id`. Detalhes em [PAPER_TRADING.md](PAPER_TRADING.md).

