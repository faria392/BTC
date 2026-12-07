# Registro de experimentos

Cada execução gera `data/reports/<id>/report.json` (config completa, fingerprint dos dados, versões) e
`oos_predictions.parquet`. Este arquivo registra **todas** as execuções, inclusive as negativas, para que o
número total de configurações testadas seja conhecido (controle de múltiplos testes entre execuções).

**Contador acumulado de configurações testadas (modelo × custo × variante): 99**
**Holdout final usado: não** (reservado: ~dez/2025 → dez/2026)

Dados comuns: Binance BTC/USDT spot 15m, 2021-12-08 → 2026-12-07, fingerprint `0195cbae55ea12d0`.
Walk-forward: 5 folds expansivos, teste fora da amostra 2023-07-20 → 2025-12-08 (≈83.760 previsões).
Hiperparâmetros fixos (`models/registry.py`). Features: 30 de 15m + 12 de 1h/4h. Decisão: `μ − custo > 0` e `p_up` do mesmo lado de 0,5.

---

## E1. Horizontes 15m × {1, 4, 16} candles (2026-12-07)

Relatórios: `20261207T033508Z_15m_h1`, `20261207T033700Z_15m_h4`, `20261207T033848Z_15m_h16`.
Configurações: 3 × 5 modelos × 3 perfis de custo = 45.

### Capacidade preditiva (fora da amostra)

| h | Modelo | AUC [IC95%] | IC Spearman | Brier (base 0,2500) |
|---|---|---|---|---|
| 1 (15 min) | base_rate | 0,499 | — | 0,2500 |
| | momentum | 0,525 [0,521; 0,528] | −0,015 | 0,2495 |
| | logística | 0,545 [0,541; 0,549] | 0,032 | 0,2488 |
| | XGBoost | 0,548 [0,544; 0,552] | 0,038 | 0,2485 |
| | LightGBM | **0,549** [0,545; 0,552] | **0,041** | 0,2486 |
| 4 (1 h) | LightGBM | 0,549 [0,543; 0,554] | 0,029 | 0,2487 |
| 16 (4 h) | XGBoost | 0,548 [0,538; 0,560] | −0,005 | 0,2490 |

- O sinal direcional é **estatisticamente real**: IC95% do AUC acima de 0,5, superior aos dois baselines, presente nos 5 folds e nos 3 regimes de volatilidade.
- **Decai com o tempo**: AUC do LightGBM em h=1 por fold: 0,557 → 0,562 → 0,549 → 0,539 → 0,537.
- A **regressão de magnitude praticamente não supera prever zero**: R² fora da amostra entre −0,002 e +0,002
  em h=1 e h=4 (melhor: XGBoost h=1, +0,0017), e **negativo** em h=16 (até −0,023 no LightGBM, pior que prever zero).
  O IC positivo vem da ordenação, não do nível previsto.
- Calibração: o LightGBM é sobreconfiante nos extremos (prevê 62,4% e observa 58,3%).

### Resultado financeiro (expectância líquida por trade; p-valor com Bonferroni)

| h | Movimento típico (mediana) | Sem custo (LightGBM) | CFD placeholder 10 bps | Binance taker 23 bps |
|---|---|---|---|---|
| 1 | 10,8 bps | +1,47 bps [1,09; 1,88], p≈0 · 30.551 trades | +2,9 bps [−5,1; 11,5], 257 trades, n.s. | 16 trades (amostra insuficiente) |
| 4 | 20,1 bps | +2,29 bps [0,92; 3,66], p_bonf=0,02 | +1,3 bps [−5,8; 8,2], n.s. | +11,7 bps [−12,6; 36,2], 135 trades, n.s. |
| 16 | 40,0 bps | +3,68 bps [−1,2; 8,8], n.s. | −3,1 bps, n.s. | −8,8 bps, n.s. |

Buy & hold no mesmo período: +206% (Sharpe 1,22, drawdown máximo −35,8%).

**Conclusão E1:** existe sinal bruto, mas ele vale de 1,5 a 4 bps por operação, contra um custo de 10 a 23 bps. Nenhuma configuração tem
expectância líquida significativa. Com custos realistas, a decisão correta neste momento é **não operar**.
O "Sharpe 5" sem custos em h=1 é um artefato de giro altíssimo (30 mil trades) sem relevância prática.

---

## E2. Ablação leave-one-group-out, h=1, LightGBM (2026-12-07) — exploratória

Relatórios `20261207T0341*`–`20261207T0347*` (notas "ablacao exploratoria"). Configurações: 9 × 2 modelos × 3 custos = 54.

| Grupo removido | AUC | Δ AUC | IC Spearman |
|---|---|---|---|
| nenhum (referência) | 0,5489 | — | 0,041 |
| **candle** (corpo/pavios) | **0,5442** | **−0,0047** | **0,018** |
| returns | 0,5472 | −0,0017 | 0,034 |
| calendar | 0,5475 | −0,0014 | 0,040 |
| oscillators | 0,5486 | −0,0003 | 0,037 |
| volatility | 0,5485 | −0,0004 | 0,042 |
| trend | 0,5490 | +0,0001 | 0,042 |
| autocorr | 0,5489 | 0,0000 | 0,040 |
| volume | 0,5491 | +0,0002 | 0,038 |

**Leitura:** a posição do fechamento dentro do range do candle concentra a maior parte do sinal (padrão
compatível com reversão à média de curtíssimo prazo). Retornos e calendário contribuem pouco. Volume,
tendência, autocorrelação e volatilidade são individualmente redundantes. Os IC95% do AUC (~±0,004) se sobrepõem na maioria dos casos:
só a remoção de "candle" é claramente distinguível. Próximo passo: ablação "apenas o grupo X" e seleção de features dentro do treino.

---

## Hipóteses para a fase 2 (não testadas)

1. Filtrar operações por |μ| alto e baixa incerteza (quantis) aumenta a expectância por trade o suficiente para cobrir 10 bps.
2. Timeframes base maiores (1h/4h) melhoram a razão movimento/custo sem perder todo o AUC.
3. O decaimento do AUC entre folds indica não-estacionariedade; janelas de treino deslizantes podem ajudar.
4. O custo real do CFD na Mitrade (a medir) define se qualquer uma das anteriores é relevante.

---

## Correções datadas (o texto acima foi preservado como estava)

### 2026-12-07 — auditoria pré-E3 (ver [PREREG_E3_1H.md](PREREG_E3_1H.md), seção 1)

1. **"Holdout final usado: não" é impreciso.** O período reservado foi fixado em 2025-12-01 → 2026-12-31. Os metadados dos
   12 relatórios mostram teste fora da amostra até 2025-12-08 (13:15 em h=1, 12:45 em h=4, 10:30 em h=16). Logo, ~7,5 dias
   do período reservado já foram avaliados no E1 e no E2. O holdout era cortado por fração de linhas
   (`validation/splits.py::holdout_split`), não por data. O artefato `logistic_15m_h1_20261207T034202Z` foi treinado até
   2026-12-07. Esses fatos foram verificados só com metadados: os resultados desse trecho não foram relidos.
2. **Venda a descoberto em spot.** As 12 execuções usaram `allow_short=True` (`decision/engine.py`). Os resultados
   econômicos do E1 e do E2 **não valem** para spot long/flat. Além disso, o backtest estendia posições e o alvo era retorno
   logarítmico comparado com custo em fração simples.
3. **Correção de múltiplos testes.** O `p_bonf` das tabelas acima corrige só pelas 15 configurações da execução. Considerando as
   99 configurações acumuladas, o único resultado "significativo" (sem custo, h=4, p_bonf=0,02, logo p≈0,0013) passaria a p≈0,13.
   O valor "p≈0" (h=1 sem custo) é arredondamento de exibição: o p-valor mínimo possível com 2000 reamostras é ≈5·10⁻⁴.
4. **Status dos números acima:** documentados e não reproduzidos. O E3 usa um protocolo corrigido e não os reproduz exatamente.

---

## E3. Base 1h × base 15m, horizonte de 1 hora, spot long/flat (2026-12-07) — pré-registrado

Protocolo, desvios (D1–D8) e resultados completos em [PREREG_E3_1H.md](PREREG_E3_1H.md); números em
[E3_results_summary.json](E3_results_summary.json). Partição autorizada `[2021-12-08, 2025-12-01)`, fingerprint `c44979502a525c5b`.
Teste: 2023-07-01 → 2025-11-30, 21.215 decisões hh:00, retreino mensal. Execução válida `E3_399bddb` (commit `399bddb`).

**Contador acumulado de configurações: 129** (99 anteriores + 30 orçadas no manifesto do E3: 28 executadas, a reserva C29
usada na reexecução após o defeito D6 e a C30 não usada. K é fixo em 129 por pré-registro.)

- **Econômico:** **0 operações em todas as 28 configurações**, a 23 bps e também a 10 bps. Os testes econômicos
  ficaram degenerados. No melhor grupo (p calibrado ≥ 0,60), o retorno bruto realizado foi de +3,5 bps por hora.
- **Preditivo:** AUC entre 0,548 e 0,554 em todas as variantes binárias. A comparação primária 1h − 15m (LightGBM) deu
  ΔAUC = +0,0007, com intervalo ajustado [−0,0073; +0,0091]: equivalente dentro de ±0,01.
- **H2:** sem ganho. **H3:** nenhum regressor supera zero ou a média, e as magnitudes são superestimadas (inclinação de 0,33 a 0,55).
  **H4:** pavios e `clv` carregam o efeito do grupo candle (+0,004 de AUC, nominal), mas sem passar α/129.
  **H5:** a janela móvel não ajuda. O AUC cai ~0,01/ano, sem causa identificável.
- **Decisão:** nenhuma configuração aprovada. O holdout não foi aberto e não há paper trading.
