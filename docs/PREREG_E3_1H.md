# E3 — Base 1h × base 15m, horizonte de 1 hora: auditoria e plano pré-registrado (v2)

**Status: PRÉ-REGISTRO. Nenhum experimento do E3 foi implementado ou executado.**
v2 redigida em 2026-12-07. Ela substitui a v1 do mesmo dia, que nunca foi executada nem commitada (ver "Histórico").
Desvios posteriores vão na seção "Desvios", com data e motivo.

Legenda: **[verificado]** conferido no código ou nos metadados · **[documentado]** consta em `EXPERIMENTS.md`, não reproduzido ·
**[novo]** calculado nesta etapa · **[hipótese]** ainda não testado.

---

## 1. Auditoria do código atual

Estado auditado: commit `bc6d9f7` (`origin/main`, sem alterações de backend depois de `7b8cddd`).

### 1.1 Achados da leitura anterior (A–F)

| # | Achado | Classificação | Evidência |
|---|---|---|---|
| A | Holdout separado por fração de linhas | **Confirmado** | `validation/splits.py::holdout_split` faz `cut = round(n·(1−holdout_frac))`, e `research/experiment.py::run_experiment` a chama com `holdout_frac=0,2`. Nos metadados, a fronteira se desloca com o horizonte: 2025-12-08 **13:30** (h=1), **13:00** (h=4) e **10:45** (h=16). |
| B | Rótulos construídos antes da divisão | **Confirmado** | `run_experiment` chama `build_dataset(candles, spec)` sobre a série inteira. Só depois aplica `ds = ds[ds.fwd_logret.notna()]` e `holdout_split`. O purge de `walk_forward` só atua entre treino e teste **dentro** do desenvolvimento. Assim, as últimas `h` linhas do desenvolvimento têm `exit_open = open[t+1+h]` dentro do holdout, e são justamente linhas de teste do último fold. O backtest corre até `oos_end + h` candles. |
| C | Janelas medidas em candles | **Confirmado** | `features/build.py::base_features` usa `ret_{1,2,4,12,48}`, `vol_20`, `vol_96`, `atr(14)`, `ema(9/21)`, `macd(12,26,9)`, `zscore_20`, `sma_96`, `rsi_14`, `rel_volume_20`, `autocorr_96`, `vwap_96` e `WARMUP_BARS=100`, tudo em número de candles. Exemplo: `vol_96` cobre 24h na base 15m e 96h na base 1h. |
| D | Contexto TF maior igual à base | **Confirmado (como risco de configuração; não é vazamento)** | `DatasetSpec` e `ExperimentConfig` usam por padrão `higher_timeframes=("1h","4h")`. Com `interval="1h"`, `htf_features(candles,"1h","1h")` agrega com razão 1, e `attach_htf` casa exatamente em `available_at = decision_time`. Resultado: `1h_ret_1 ≡ ret_1`, `1h_vol_20 ≡ vol_20` etc. São colunas duplicadas e nenhuma proteção impede isso. |
| E | Agregação conferia só a contagem | **Confirmado em parte. Risco não comprovado** | `resample_closed` exige `grouped["close"].count() == 4`. **Unicidade:** garantida antes, por `schema.normalize_candles` (`drop_duplicates("open_time")`). **Alinhamento:** **não** verificado na carga. `quality_report` conta `misaligned`, mas `CandleStore.load` não rejeita. Um registro em 10:07 cairia no balde 10:00 e poderia completar "4" com um candle de 15m faltando. **Fechamento:** `binance.fetch_closed_klines` filtra `close_time < server_now`, mas `close_time` **não é armazenado** (`CANDLE_COLUMNS`). O fechamento não pode ser reverificado a partir do disco. Nenhum caso real foi demonstrado. |
| F | Múltiplos testes só dentro da execução | **Confirmado** | `run_experiment`: `n_configs = len(models)·len(cost_profiles)` e `pvalue_bonferroni = pv·n_configs`. O contador de 99 só existe em `EXPERIMENTS.md`. |

### 1.2 Achados adicionais

| # | Achado | Classificação | Evidência e consequência |
|---|---|---|---|
| G | Posição estendida automaticamente | **Confirmado** | `backtest/engine.py::run_backtest`, passo 1: `if sig[j-1] == side: exit_due = j + horizon`. Isso contraria o contrato do E3 (holding fixo de 1h). |
| H | Venda a descoberto em spot | **Confirmado** | `decision/engine.py::DecisionParams.allow_short=True`, usado nas 12 execuções. A economia documentada do E1/E2 não vale para long/flat. |
| I | Unidades de retorno misturadas | **Confirmado** | Rótulo e regressão em log (`build_dataset`: `fwd_logret`). `decide` compara `μ_log − custo` com o custo em fração simples. Viés ≈ σ²/2 ≈ 0,2 bps/h: pequeno, mas sistemático e errado por construção. |
| J | P-valor mínimo incompatível com a correção | **Confirmado** | `experiment.py::_pvalue_mean_le_zero` usa `n_boot=2000`, então o p mínimo é 1/2001 ≈ 5,0·10⁻⁴. Isso é **maior** que α/K = 0,05/129 ≈ 3,9·10⁻⁴: nenhuma configuração poderia passar Bonferroni acumulado. O valor "p≈0" que aparece em `EXPERIMENTS.md` (E1, h=1 sem custo) é arredondamento de exibição, mas não deveria ser reportado assim. |
| K | Fingerprint sobre a série completa | **Confirmado** | `experiment.py::data_fingerprint(candles)` faz hash de todos os valores, inclusive do período reservado. É proibido pela regra nova. |
| L | Artefato de paper trading treinado no período reservado | **Confirmado** | Metadados de `data/models/logistic_15m_h1_20261207T034202Z.json`: `train_end = 2026-12-07T02:45`. Não usar no E3. |
| M | Interface exibe o período reservado | **Confirmado** | As páginas Mercado, ML e Previsão mostram candles e previsões de dez/2026. Não usar durante o E3. |
| N | Candles com volume zero tratados como válidos | **Risco não comprovado** | Nenhuma regra em `features/build.py` ou `data/quality.py` os exclui. Ver 4.1. |

### 1.3 Exposição preexistente ao período reservado (2025-12-01 → 2026-12-31), só metadados

- Teste fora da amostra do E1 e do E2: termina em 2025-12-08 13:15 (h=1), 12:45 (h=4) e 10:30 (h=16), em 12 execuções
  com base 15m. Isso dá cerca de **7,5 dias do período reservado** com previsões avaliadas, mais `h` candles de backtest.
- O modelo de paper trading foi treinado com rótulos de todo o período até 2026-12-07.
- **Dezembro de 2025 não está intocado.** Numa eventual confirmação, a análise primária começa em **2025-12-09 00:00 UTC**.

### 1.4 Violação cometida por mim na auditoria anterior (v1)

Na v1, para calcular lacunas, comparar a 1h agregada com a nativa e estimar a volatilidade, **carreguei os arquivos completos
`15m.parquet` e `1h.parquet` e só depois filtrei** em `open_time < 2025-12-01`. Nenhuma estatística, gráfico ou fingerprint
foi calculado sobre linhas do período reservado. Mesmo assim, os valores foram lidos para a memória, o que a regra atual proíbe.
Consequências:
- Os números da v1 sobre os dados (lacunas, "agregada = nativa", σ ≈ 63 bps) **ficam descartados**. Serão refeitos sobre a
  partição autorizada (seção 5, passo 1).
- O σ desta v2 foi calculado sem abrir nenhum arquivo local: baixei da Binance **só** o intervalo `[2021-12-08, 2023-01-01)`,
  com `endTime` limitado e asserções de faixa (seção 3.8).

---

## 2. Correções necessárias antes dos experimentos

| # | Correção | Resolve |
|---|---|---|
| 1 | **Partição autorizada:** novo comando que baixa da Binance com `end_ms = 2025-12-01T00:00Z` (exclusivo) para `data/dev/binance_spot/BTCUSDT/15m.parquet`, guardando `close_time` e `trades`. O código de pesquisa lê **só** esse diretório. Os arquivos em `data/raw` nunca são abertos pelo E3. | §2 do pedido, K |
| 2 | **Carregador protegido:** rejeita qualquer arquivo fora de `data/dev`. Verifica `max(open_time) + intervalo ≤ fronteira` e lança erro em vez de filtrar silenciosamente. | §2, A |
| 3 | **Guarda do contrato:** toda linha usada precisa ter `decision_time`, `entry_time`, `label_end` e `exit_time` < fronteira, verificado por asserção no dataset e no backtest. `evaluate_holdout` é removido do caminho do E3 (lança erro). | A, B |
| 4 | **Validação de candles na carga:** timestamps únicos; `open_time % 15min == 0`; `close_time == open_time + 15min − 1ms`; OHLC coerente; volume > 0. Candle com volume zero = ausente. Uma hora só é agregada com os 4 `open_time` **exatos** (`H, H+15, H+30, H+45`), e não apenas com contagem 4. | E, N |
| 5 | **Splitter por calendário mensal** com purge de rótulos que atravessam fronteiras e separação adicional de 1h (seção 3.3). | A, B |
| 6 | **Conjuntos de features parametrizados:** "naturais" e "memória equivalente" (seção 3.2); `clv`; `higher_timeframes=()` como padrão; erro se um TF de contexto for ≤ base. | C, D |
| 7 | **Alvo em retorno simples:** `r = open(T+1h)/open(T) − 1`. Custos e P&L em fração simples. O P&L é multiplicativo exato com taxa e slippage por lado. | I |
| 8 | **Backtest de holding fixo:** long/flat, uma posição, saída exatamente 1h depois, sem extensão. Sinal persistente abre um trade novo com custo completo. Sem stop ou alvo. | G, H |
| 9 | **Inferência:** série diária de retorno sobre capital (dias sem trade = 0); bootstrap circular em blocos com B = 19.999; p = (k+1)/(B+1); Bonferroni com K = 129 no relatório. | F, J |
| 10 | **Manifesto e registro de tentativas:** `docs/E3_manifest.json` com as 30 configurações e hash. O executor recusa configuração fora do manifesto e anexa toda execução a `docs/E3_attempts.jsonl`, inclusive as falhas. | F |
| 11 | **Testes com dados sintéticos:** série que atravessa a fronteira (o carregador deve recusar); rótulo e saída sempre < fronteira; purge e separação de 1h no splitter; hora com 4 registros desalinhados recusada; volume zero excluído; rótulos de 1h idênticos entre a referência em hh:00 e a candidata; ausência de extensão; long-only. | §2 do pedido |
| 12 | Fingerprint calculado **só** sobre a partição autorizada. | K |

---

## 3. Plano pré-registrado

### 3.1 Contrato de previsão e execução (comum a todas as configurações)

- Instrumento: BTC/USDT **spot** da Binance. Long/flat, sem alavancagem, `position_fraction = 1`, uma posição por vez.
- Decisão em `T` = hora cheia (hh:00 UTC), depois do fechamento do último candle (15m ou 1h) que termina em `T`.
- Entrada a `open` do candle de 15m que começa em `T`. Saída a `open` do candle de 15m que começa em `T+1h`. As duas configurações usam
  **exatamente os mesmos preços**. Holding fixo de 1h, sem stop, sem alvo e sem extensão.
- **Hipótese otimista declarada:** a abertura em `T` supõe latência zero e execução no primeiro preço do candle.
  Sensibilidades (só na partição autorizada): entrada em `T+15min` e saída em `T+1h15min`; slippage extra de +2, +5 e +10 bps por lado.
- **Custo primário:** taxa taker de 10 bps por lado + meio spread de 0,5 bps + slippage de 1 bps por lado = **23 bps de ida e volta**
  (é a suposição existente, não uma tarifa medida). **Custo conservador:** 23 + 2×5 = **33 bps**. Custo secundário: **10 bps**.
- Alvo econômico: retorno **simples** assinado `r`. Classificação binária: `r > 0`. Três classes: `r > c`, `|r| ≤ c`, `r < −c`,
  com `c` = custo de ida e volta da configuração (constante, conhecido antes da decisão).
- Nenhuma conclusão será transferida para o CFD da Mitrade.

### 3.2 Configurações e features

| Nome | Base | Features | Linhas de treino |
|---|---|---|---|
| **CAND-nat** | 1h, agregada de 15m pela regra estrita | `base_features` + calendário, janelas naturais em candles de 1h (memória de até 96h) | decisões hh:00 |
| **REF-nat** | 15m | `base_features` + calendário, janelas naturais em candles de 15m (memória de até 24h) | decisões hh:00 (mesmo N da candidata) |
| **REF-mem** | 15m | todas as janelas ×4, para cobrir o mesmo tempo de relógio da candidata (ex.: `vol_384` = 96h; `ret_4` = 1h ≡ `ret_1` da 1h) | decisões hh:00 |
| REF-nat-all | 15m | como REF-nat | **todas** as decisões de 15m (rótulos sobrepostos), avaliada em hh:00 |

Sem contexto de TF maior em nenhuma configuração primária. 4h/1d é só uma configuração secundária (C28).

**Estudo 1 (configurações completas):** CAND-nat × REF-nat. **Estudo 2 (memória equivalente):** CAND-nat × REF-mem.
A memória foi igualada **subindo** as janelas de 15m para o tempo da 1h, porque o oposto é impossível: a base 1h não representa janelas de 15 min.

**O que não pode ser igualado exatamente no Estudo 2:**
- Retornos e `zscore`, `dist_sma` e `vwap_dev` sobre fechamentos: **coincidem** em hh:00, porque usam os mesmos fechamentos.
- Volatilidade realizada (`vol_*`): o desvio de retornos de 15m não é o mesmo estimador que o de retornos de 1h. Inclui ruído intra-hora. É um efeito legítimo de resolução.
- `atr`, `range_pct`: a soma dos ranges de 15m não equivale ao range de 1h.
- EMA, MACD e RSI: recursões com span ×4 só aproximam a memória da versão horária.
- `autocorr`: lag 1 de 15m ≠ lag 1 de 1h. O significado muda, não só a janela.
- **Geometria do candle** (`body_frac`, pavios, `clv`): na REF descreve os últimos 15 min; na CAND, a última hora. Não há equivalente.
- `taker_buy_ratio` de 1 candle: 15 min × 1 h. A versão de 4 candles da REF-mem cobre 1h.
Por isso, mesmo no Estudo 2, uma diferença só pode ser atribuída à "resolução + forma de cálculo desses indicadores", e nunca à agregação isoladamente.

**Contrastes:** CAND-nat × REF-nat = representação + memória. CAND-nat × REF-mem = representação com memória ≈ igual.
REF-nat × REF-nat-all = efeito de treinar com 4× mais linhas sobrepostas. A frequência de **decisão** é a mesma em todas
(hh:00), então o efeito da frequência de negociação fica fora da comparação principal por construção.

**Amostra comum:** a comparação principal usa a **interseção** dos instantes hh:00 válidos em todas as configurações da
comparação. O relatório trará uma tabela de exclusões por motivo: aquecimento após lacuna (400 candles de 15m ≡ 100h), hora
incompleta ou desalinhada, volume zero, separação de fronteira e período reservado.

### 3.3 Calendário (UTC, intervalos [início, fim))

Inicial:

| Etapa | Período |
|---|---|
| Treino inicial | 2021-12-08 → 2023-01-01 (as primeiras ~100h são consumidas pelo aquecimento) |
| Calibração inicial | 2023-01-01 → 2023-04-01 |
| Seleção inicial da política | 2023-04-01 → 2023-07-01 |
| Teste | 2023-07-01 → 2025-12-01 |

**Atualização mensal.** Para cada mês de teste `M` ∈ {2023-07, 2023-08, …, 2025-11} (29 meses):
- Treino: `[2021-12-08, M − 6 meses)` no modo expansivo, ou `[M − 18 meses, M − 6 meses)` na janela móvel de 12 meses.
- Calibração: `[M − 6 meses, M − 3 meses)`.
- Seleção da política: `[M − 3 meses, M)`.
- Teste: `[M, M + 1 mês)`. No último mês, termina em 2025-12-01.
- O modelo é retreinado, recalibrado e tem a política reselecionada **automaticamente** em cada `M`, pelo mesmo código, sem intervenção humana.

**Purge e separação:** em qualquer bloco `[a, b)`, uma decisão `T` só é usada se `T ≥ a` e `T + 1h (fim do rótulo) ≤ b − 1h`.
Ou seja, a última decisão de cada bloco é `b − 2h`. Isso vale nas fronteiras treino|calibração, calibração|seleção,
seleção|teste e teste|reservado. A última decisão do E3 é **2025-11-30 22:00**, com saída às 23:00.

**Períodos de relatório:** P1 = 2023-07 → 2024-01 · P2 = 2024-01 → 2024-07 · P3 = 2024-07 → 2025-01 · P4 = 2025-01 → 2025-07 ·
P5 = 2025-07 → 2025-12-01. São só agregações dos meses de teste: não há modelo por período.

**Reuso de meses avaliados.** Meses que já foram teste (no E1 ou aqui) entram depois como treino, calibração ou seleção de
meses posteriores. Isso é legítimo **porque o procedimento está congelado**: cada uso é decidido pelo calendário acima, e
não por quem olha resultados. Nenhuma regra, parâmetro, feature ou conjunto de configurações será alterado por causa de um
resultado. Uma mudança só pode ocorrer como desvio declarado, que conta no orçamento. Como 2023-07 → 2025-11 já foi teste no E1,
**nada no E3 é confirmação independente**.

### 3.4 Modelos e política

**Hiperparâmetros (preservados de `models/registry.py`, sem busca):** logística `C=0,05`, `max_iter=2000`; Ridge `alpha=100`;
XGBoost com `n_estimators=300`, `max_depth=3`, `learning_rate=0,03`, `subsample=0,8`, `colsample_bytree=0,8`, `min_child_weight=50`,
`reg_lambda=10`, `tree_method=hist`, `random_state=42`; LightGBM com `n_estimators=300`, `num_leaves=15`, `max_depth=4`,
`learning_rate=0,03`, `min_child_samples=200`, `subsample=0,8` (freq 1), `colsample_bytree=0,8`, `reg_lambda=10`, `random_state=42`.
Versões multiclasse (`multinomial`, `multi:softprob`, `multiclass`) com os mesmos valores. Regressores em bps.

**Calibração de probabilidade** (só para as métricas probabilísticas), ajustada no bloco de calibração: Platt (binário) e
temperature scaling (3 classes). O AUC não muda.

**Política (idêntica para todas as configurações):**
1. Escore bruto `s`: `p̂(alta)` (binário); `Σ_k p̂_k·m_k` com `m_k` = retorno simples médio da classe `k` **no treino**
   (3 classes, para considerar os payoffs e não só a probabilidade); `μ̂` (regressão).
2. **Mapeamento de payoff** no bloco de calibração: 10 faixas de `s` pelos decis da calibração. `g(s)` = retorno simples
   médio realizado na faixa. Isso converte qualquer escore em retorno esperado e corrige magnitudes superestimadas.
3. Regra: **comprar se `g(s) − c − τ > 0`**, senão caixa.
4. `τ ∈ {0, 5, 10, 20} bps` é escolhido no bloco de seleção pelo maior retorno médio diário líquido sobre capital. É elegível
   só com ≥ 30 trades no bloco; empate vai para o maior `τ`. Se nenhum `τ` tiver média positiva, **a política fica em caixa no
   mês**. Essa escolha automática é a única seleção guiada por resultado, e está dentro de cada configuração.

### 3.5 Hipóteses

- **H1 — Base temporal.** CAND-nat melhora a previsão (ΔAUC, Δlog loss, ΔBrier) **e**, separadamente, o resultado
  líquido diário frente à REF-nat (Estudo 1) e à REF-mem (Estudo 2), em pares nos mesmos instantes. Par primário
  pré-especificado: **C06 × C03** (LightGBM). O resto é secundário.
- **H2 — Alvo sensível a custos.** O alvo de 3 classes, com payoff, gera decisões melhores que o binário (C10–C12 × C04–C06,
  mesmo modelo). A classe "queda relevante" só pesa no escore; nunca gera venda.
- **H3 — Magnitude.** Ridge, XGBoost e LightGBM superam a previsão zero e a média do treino em MSE (teste pareado de
  erro) e têm calibração de magnitude aceitável. Calibração aceitável significa inclinação de `r ~ μ̂` > 0 e tabela por
  decis sem superestimação sistemática. Também se avalia se a política resultante é melhor.
- **H4 — Geometria.** Redundância: `|body_frac| + upper + lower = 1`, e `clv = body_frac + lower` se close ≥ open, ou `lower`
  caso contrário. O grupo tem 2 graus de liberdade. Ablações pareadas contra C06: sem o grupo; só o grupo (+ `clv`); sem o
  grupo + `clv`; sem o grupo + `body_frac`; sem o grupo + pavios. A ablação do E2 removeu o grupo inteiro e **não**
  isolou a posição do fechamento.
- **H5 — Estabilidade.** Janela móvel de 12 meses × expansiva, com o mesmo retreino mensal. Diagnósticos separados e descritivos
  por mês: deriva de cada feature (PSI treino → teste), frequência de classes, ECE e inclinação de calibração, e MAE de
  magnitude. A queda de AUC **não** será atribuída a overfitting ou regime sem esses diagnósticos.
- **Secundária:** contexto 4h/1d (candles fechados, `available_at` = fechamento) na CAND-nat.

### 3.6 Manifesto (30 configurações; K acumulado = 99 + 30 = **129**)

Todas usam a política de 3.4, o calendário de 3.3, decisões em hh:00, long/flat e holding de 1h. Custo de 23 bps, salvo indicação.

| Id | Configuração | Modelo | Treino | Custo | Hipótese |
|---|---|---|---|---|---|
| C01 | REF-nat binário | logística | expansivo | 23 | H1 |
| C02 | REF-nat binário | XGBoost | expansivo | 23 | H1 |
| **C03** | **REF-nat binário** | **LightGBM** | expansivo | 23 | **H1 primária (referência)** |
| C04 | CAND-nat binário | logística | expansivo | 23 | H1 |
| C05 | CAND-nat binário | XGBoost | expansivo | 23 | H1 |
| **C06** | **CAND-nat binário** | **LightGBM** | expansivo | 23 | **H1 primária (candidata)** |
| C07 | REF-mem binário | logística | expansivo | 23 | H1, Estudo 2 |
| C08 | REF-mem binário | XGBoost | expansivo | 23 | H1, Estudo 2 |
| C09 | REF-mem binário | LightGBM | expansivo | 23 | H1, Estudo 2 |
| C10 | CAND-nat 3 classes | logística multinomial | expansivo | 23 | H2 |
| C11 | CAND-nat 3 classes | XGBoost | expansivo | 23 | H2 |
| C12 | CAND-nat 3 classes | LightGBM | expansivo | 23 | H2 |
| C13 | CAND-nat regressão | previsão zero | — | 23 | H3 (baseline) |
| C14 | CAND-nat regressão | média do treino | expansivo | 23 | H3 (baseline) |
| C15 | CAND-nat regressão | Ridge | expansivo | 23 | H3 |
| C16 | CAND-nat regressão | XGBoost | expansivo | 23 | H3 |
| C17 | CAND-nat regressão | LightGBM | expansivo | 23 | H3 |
| C18 | CAND-nat sem grupo candle | LightGBM | expansivo | 23 | H4 |
| C19 | CAND-nat só grupo candle + `clv` | LightGBM | expansivo | 23 | H4 |
| C20 | CAND-nat sem candle + `clv` | LightGBM | expansivo | 23 | H4 |
| C21 | CAND-nat sem candle + `body_frac` | LightGBM | expansivo | 23 | H4 |
| C22 | CAND-nat sem candle + pavios | LightGBM | expansivo | 23 | H4 |
| C23 | CAND-nat binário | logística | móvel 12m | 23 | H5 |
| C24 | CAND-nat binário | LightGBM | móvel 12m | 23 | H5 |
| C25 | REF-nat-all binário | LightGBM | expansivo | 23 | tamanho de amostra de treino |
| C26 | REF-nat binário | LightGBM | expansivo | **10** | custo |
| C27 | CAND-nat binário | LightGBM | expansivo | **10** | custo |
| C28 | CAND-nat + contexto 4h/1d | LightGBM | expansivo | 23 | secundária |
| C29 | reserva: só para reexecução por defeito de código, declarada em "Desvios" | — | — | — | — |
| C30 | reserva: idem | — | — | — | — |

Itens que poderiam ser escolhidos por resultado, todos fixados aqui: custos (23/10/33), `τ` (grade fixa, escolhido
automaticamente), janela móvel (12m), número de faixas de payoff (10), mínimo de 30 trades, blocos de bootstrap.
**K = 129 é fixo:** sobras da reserva não diminuem K.

### 3.7 Métricas e inferência

**Reportado por configuração:** AUC, Brier e log loss (bruto e calibrado), ECE; MAE, MSE e skill (1 − MSE/MSE_base) contra
zero e contra a média; IC de Spearman; inclinação e tabela por decis da magnitude; retorno bruto e líquido; expectância por
trade com IC; turnover; exposição; drawdown máximo; pior dia, pior semana e CVaR 5% diário; nº de trades e de dias ativos;
resultados por mês e por P1–P5. Faixas fixadas agora: `p̂` calibrado (<0,50 · 0,50–0,55 · 0,55–0,60 · ≥0,60); `g(s) − c`
(<0 · 0–5 · 5–20 · ≥20 bps); volatilidade (tercis de `vol_20` em 1h, com cortes do treino inicial); custo (10/23/33 bps).
Custo de equilíbrio com sinais congelados. Benchmarks: buy & hold e entrada aleatória com a mesma exposição por mês (1000 sorteios).

**Inferência (método fixado agora, sem alternativas oportunistas):**
- Unidade econômica: **retorno diário sobre capital** (dia UTC), incluindo dias sem operação (= 0).
- Bootstrap circular em blocos de **7 dias**, B = **19.999**, semente 20261207. P unilateral = (k+1)/(B+1), mínimo 5·10⁻⁵:
  **nunca 0**. As sensibilidades de bloco (3 e 14 dias) e o HAC de Newey-West são reportados, mas **não** decidem.
- Unidade preditiva: decisão horária, com blocos de **168 h** e B = 9.999, pareados nos mesmos índices.
- Comparações: diferenças pareadas (CAND − REF) nos mesmos dias ou horas.
- **Múltiplos testes:** Bonferroni com K = 129 para toda afirmação inferencial do E3, preditiva ou econômica. α unilateral = 0,05/129 = 3,9·10⁻⁴.
  Os intervalos "ajustados" são unilaterais nesse nível.

### 3.8 Poder estatístico [novo, só com dados de treino]

Fonte: 15m baixados da Binance só para `[2021-12-08, 2023-01-01)` (37.344 candles, sem lacunas nesse trecho).
Nenhum arquivo local foi aberto. Retorno simples hh:00 → hh:00+1h: **σ ≈ 67,8 bps** (9.335 h). σ do terço mais volátil ≈ 114 bps.
Com α = 3,9·10⁻⁴ unilateral (z = 3,36) e poder de 80% (z = 0,84):

| Trades | Expectância detectável (bps/trade) |
|---|---|
| 300 | 16,5 |
| 1.000 | 9,0 |
| 3.000 | 5,2 |
| 10.000 | 2,8 |
| **≈ 20.300** | **2,0** (meta proposta) |

- **2 bps líquidos por trade é o efeito mínimo de interesse** usado no cálculo de poder. Não é promessa nem meta de lucro,
  e não será aumentado para facilitar a significância.
- Cálculo: n = ((z_α + z_β)·σ / δ)² = ((3,36 + 0,84)·67,8 / 2)² ≈ 20.300 trades. O teste tem cerca de 21.200 horas de
  decisão. Uma política que filtra por custo opera em uma fração delas. **Isso é insuficiência estatística da amostra,
  não impossibilidade econômica:** um edge de 2 bps pode existir e, ainda assim, não ser detectável aqui com 80% de poder.
  O σ usado é um limite inferior, porque as horas escolhidas tendem a ser mais voláteis.
- MDE com a amostra disponível: mesmo operando nas ~21.200 horas, ≈ 1,9 bps. Na prática, o relatório traz o
  **MDE ≈ 4,2·σ_trades/√n** calculado com o número real de trades e o σ realizado de cada configuração.
- Consequência pré-registrada: um resultado econômico **não significativo** será classificado como **"inconclusivo (poder
  insuficiente para 2 bps)"** quando o n real ficar abaixo de ≈ 20.300 trades, nunca como "sem edge". Resultados negativos e
  inconclusivos são aceitos como desfechos válidos.
- AUC (com n ≈ 21.000 e A ≈ 0,55): EP ≈ 0,004 sob independência, mais na prática. ΔAUC pareado detectável no nível ajustado
  ≈ **0,011 a 0,016**. As diferenças da ablação do E2 (~0,005) são **indetectáveis** aqui. O resultado esperado de H4 é "inconclusivo", e isso será reportado assim.

### 3.9 Critérios de sucesso (fixados agora)

**Melhoria preditiva (H1):** limite inferior ajustado de ΔAUC(C06 − C03) > 0 **e** Δlog loss calibrado < 0 com limite ajustado.
"Equivalente" se o intervalo ajustado de ΔAUC estiver dentro de ±0,01. Senão, inconclusivo. **AUC maior, sozinho, não aprova nada.**

**Aprovação econômica de uma configuração** (exige **todos** os itens):
1. Limite inferior ajustado (K = 129) do retorno líquido diário médio > 0.
2. Melhoria pareada contra a referência correspondente (C03 para candidatas binárias LightGBM; para as outras, a REF do mesmo modelo):
   limite inferior ajustado de Δ diário > 0.
3. Líquido positivo em ≥ 4 de P1–P5, **incluindo P5** (critério de estabilidade, não substitui o 1).
4. Custo de equilíbrio com sinais congelados > **33 bps** (custo conservador).
5. Amostra: ≥ 300 trades. Execução plausível: média ainda > 0 com entrada atrasada em 15 min **e** +5 bps de slippage por lado.
6. Supera a entrada aleatória com a mesma exposição (p < 0,05).

Abaixo de 100 trades: **"amostra insuficiente"**. Configuração sem nenhum trade: registrada como tal, com as métricas preditivas.
No máximo **uma** configuração aprovada segue adiante: a de maior limite inferior ajustado do item 1. A escolha é mecânica.

**Holdout e paper trading:** só depois de haver uma aprovada, com configuração e código congelados e registrados aqui, e
com data ≥ 2027-01-01. Análise primária em 2025-12-09 → 2026-12-31, uma única vez. Paper trading (≥ 8 semanas, sem
ordens reais) só se o holdout confirmar. Se nada for aprovado, o E3 termina com o resultado documentado.

---

## 4. Limitações dos dados e da reprodução

1. **Partição autorizada ainda não existe.** Lacunas, horas incompletas e volume zero no desenvolvimento são desconhecidos sob
   a regra atual. Os números da v1 foram descartados (1.4). No treino inicial não há lacunas.
2. `close_time` não está no armazenamento atual. Só a partição nova permitirá verificar o fechamento candle a candle.
3. Os dados ficam fora do Git, e a Binance pode revisar dados históricos. Quem reproduzir verá outro fingerprint se a fonte mudar.
   O fingerprint registrado será o da partição.
4. **Resultados do E1/E2 não reproduzíveis sob as regras atuais:** usam short, holding estendido, alvo em log e teste até 2025-12-08.
   C03 e C01–C02 são a versão corrigida mais próxima, não uma reprodução.
5. Spot da Binance ≠ CFD da Mitrade. O custo de 23 bps é suposição, não tarifa medida. Abrir no primeiro preço do candle é otimista.
6. Poder insuficiente para a meta de 2 bps (3.8). Todo o período de teste já foi explorado no E1 (sem independência).
7. Uma série, um ativo, uma exchange: nenhuma generalização para outros mercados.

## 5. Ordem de implementação

1. Partição autorizada (correções 1, 2 e 12) e testes sintéticos do carregador (11). **Não há experimento nesta etapa.**
2. Validação de candles e agregação estrita (4), com o relatório de qualidade só da partição.
3. Splitter mensal com purge e separação de 1h (5) e seus testes.
4. Features natural, memória equivalente e `clv`, sem TF de contexto (6), e alvo simples (7).
5. Backtest de holding fixo long/flat (8): latência, slippage e custo de equilíbrio.
6. Calibração, mapeamento de payoff e seleção automática de `τ` (3.4).
7. Inferência: série diária, bootstrap B = 19.999, Bonferroni K = 129 e tabela de exclusões (9).
8. Manifesto, registro de tentativas e recusa de configurações fora do manifesto (10).
9. **Commit deste pré-registro e do manifesto antes da primeira execução** (o horário do commit serve de prova).
10. Execução de C01–C28. Registro de tudo, inclusive sem trades, inconclusivos e falhas. Respostas às 4 perguntas finais.

---

## Decisões do usuário (2026-12-07, antes de qualquer implementação)

1. O efeito mínimo de interesse de 2 bps é mantido apenas para o cálculo de poder (seção 3.8).
2. Fica autorizado o download da partição 15m `[2021-12-08, 2025-12-01)` UTC para `data/dev/`, limitado na origem
   (`endTime`), sem sobrescrever arquivos existentes.
3. Ficam autorizados o commit e o push deste pré-registro antes da implementação e da execução. O SHA será registrado
   em "Resultados". O commit dá rastreabilidade da ordem dos eventos, mas não prova sozinho que não houve análises anteriores
   (as análises anteriores conhecidas estão listadas na seção 1).

## Resultados (2026-12-07)

### Rastreabilidade

| Item | Valor |
|---|---|
| Pré-registro publicado (antes da implementação) | `683d1054d6941a4a20b4aa8b651e1866326a7166` |
| Implementação congelada antes da 1ª execução real | `d51dbd7c3704936e6db1d489f5af64cf9f9d06a0` (execução `E3_d51dbd7`, 15 falhas; ver D6) |
| Código da execução válida | `399bddbda436aa0eaee809aa93c3497d0111d589` (execução `E3_399bddb`) |
| Manifesto (sha256, LF) | `2ffc789d4401a2bbf8666729a6eed461415f7b5c72245d0cdf341b460a08f4dd` |
| Partição autorizada (fingerprint) | `c44979502a525c5b`: 139.579 candles de 15m, 2021-12-08 00:00 → 2025-11-30 23:45 |
| Registro de tentativas | `docs/E3_attempts.jsonl` (56 linhas: 28 da execução falha + 28 da válida) |
| Resumo numérico | `docs/E3_results_summary.json`; completo em `data/reports/E3/E3_399bddb/` (fora do Git) |

O commit dá rastreabilidade da ordem dos eventos, mas não prova sozinho a ausência de análises anteriores. As
análises anteriores conhecidas estão listadas na seção 1, inclusive a violação 1.4.

**Amostra:** 21.215 decisões hh:00 no teste (2023-07-01 → 2025-11-30 22:00). Exclusões no teste: **0**. As
exclusões por validade (lacuna de 2023-03-24 e aquecimentos) caíram todas antes do teste. No período inteiro, 34.592
de 34.894 decisões hh:00 eram válidas na interseção. As 13 configurações que já tinham terminado em `E3_d51dbd7`
reproduziram **bit a bit** em `E3_399bddb`.

### Resultado econômico: **nenhuma operação em nenhuma das 28 configurações**

- **Custo de 23 bps:** em nenhum dos 29 meses, e em nenhuma configuração, o melhor decil de escore do bloco de
  calibração teve retorno médio realizado acima de 23 bps. O maior `g(s) − c` no teste ficou entre −6 e −12 bps,
  então a regra nunca disparou.
- **Custo de 10 bps (C26, C27):** houve candidatos no bloco de seleção em 2 ou 3 meses (até 259 trades), mas com média
  diária ≤ 0. A seleção automática deixou a política em caixa em todos os 29 meses.
- Consequência: as séries diárias são identicamente zero. Os testes econômicos e as comparações pareadas de P&L ficam
  **degenerados** (sem p-valor, sem limite inferior), e o MDE por trade não existe.
- **Faixas pré-definidas** (retorno simples realizado se tivesse operado; C06):

  | p calibrado | n | bruto (bps) | líquido a 23 bps (bps) |
  |---|---|---|---|
  | < 0,50 | 9.476 | −0,3 | −23,3 |
  | 0,50–0,55 | 6.603 | +0,6 | −22,4 |
  | 0,55–0,60 | 3.713 | +2,2 | −20,8 |
  | ≥ 0,60 | 1.423 | **+3,5** | −19,5 |

  Por tercil de volatilidade, o bruto foi de +0,1, +0,9 e +2,1 bps. A ordenação existe (monotônica), mas o melhor grupo
  rende uma ordem de grandeza menos que o custo. Os 194 instantes com `g − c ≥ 0` a 10 bps (C27) renderam +7,6 e +5,4
  bps brutos, ou −2,4 e −4,6 bps líquidos.

### Métricas preditivas (teste, 21.215 h)

| Config. | AUC | log loss cal. | Brier cal. (base 0,2499) | ECE cal. |
|---|---|---|---|---|
| C01 REF-nat logística | 0,5502 | 0,6894 | 0,2481 | 0,006 |
| C02 REF-nat XGBoost | 0,5531 | 0,6893 | 0,2481 | 0,011 |
| C03 REF-nat LightGBM | 0,5509 | 0,6896 | 0,2482 | 0,010 |
| C04 CAND-nat logística | 0,5519 | 0,6896 | 0,2482 | 0,006 |
| C05 CAND-nat XGBoost | 0,5512 | 0,6896 | 0,2482 | 0,013 |
| **C06 CAND-nat LightGBM** | **0,5516** | 0,6894 | 0,2481 | 0,010 |
| C07 REF-mem logística | 0,5481 | 0,6901 | 0,2485 | 0,003 |
| C08 REF-mem XGBoost | 0,5506 | 0,6896 | 0,2482 | 0,010 |
| C09 REF-mem LightGBM | 0,5484 | 0,6900 | 0,2484 | 0,012 |
| C25 REF-nat todas as linhas | 0,5540 | 0,6891 | 0,2480 | 0,013 |
| C28 CAND + 4h/1d | 0,5525 | 0,6892 | 0,2480 | 0,010 |

**Comparações pareadas** (mesmas horas e mesmos rótulos; bootstrap em blocos de 168 h, B = 9.999; intervalo ajustado
bilateral no nível α = 0,05/129):

| Par | ΔAUC | IC95% | Intervalo ajustado | p unilateral | Δlog loss ×10⁴ (+ = A melhor) | Classificação |
|---|---|---|---|---|---|---|
| **C06 − C03 (primária)** | **+0,0007** | [−0,0041; +0,0055] | [−0,0073; +0,0091] | 0,38 | +1,7 | **equivalente (±0,01)** |
| C04 − C01 | +0,0017 | [−0,0021; +0,0055] | [−0,0046; +0,0085] | 0,18 | −1,7 | equivalente |
| C05 − C02 | −0,0019 | [−0,0063; +0,0025] | [−0,0094; +0,0055] | 0,80 | −3,0 | equivalente |
| C06 − C09 (estudo 2) | +0,0032 | [−0,0013; +0,0077] | [−0,0051; +0,0109] | 0,085 | +6,3 | inconclusivo |
| C04 − C07 (estudo 2) | +0,0039 | [−0,0006; +0,0084] | [−0,0043; +0,0115] | 0,045 | +5,4 | inconclusivo |
| C05 − C08 (estudo 2) | +0,0006 | [−0,0034; +0,0045] | [−0,0061; +0,0072] | 0,38 | +0,8 | equivalente |
| C25 − C03 | +0,0031 | [−0,0007; +0,0069] | [−0,0035; +0,0093] | 0,052 | +4,9 | — |
| C28 − C06 | +0,0009 | [−0,0019; +0,0035] | [−0,0035; +0,0058] | 0,27 | +2,0 | — |

"Equivalente" segue o critério pré-registrado: o intervalo ajustado cabe em ±0,01. Isso **não** significa
igualdade. Uma diferença de até ~0,01 de AUC continua sem resolução.

**H2 (3 classes):** nenhuma operação, igual ao binário. O AUC de P(alta relevante) foi de 0,643 a 0,659, mas isso
reflete sobretudo **volatilidade**: movimentos acima de 23 bps são mais frequentes em horas voláteis. O AUC de direção,
com P(alta) − P(queda), foi de 0,545 a 0,551, sem ganho sobre o binário. Frequência das classes no teste: queda
relevante 21,8%, irrelevante 54,6%, alta relevante 23,6%.

**H3 (magnitude):**

| Modelo | skill MSE vs zero | vs média | IC de Spearman | inclinação r~μ̂ | \|μ̂\| médio (bps) | ΔMSE vs zero (bps², IC95%) |
|---|---|---|---|---|---|---|
| C15 Ridge | +0,0005 | +0,0005 | 0,043 | 0,55 | 2,4 | +1,2 [−3,1; +5,5], p = 0,29 |
| C16 XGBoost | −0,0005 | −0,0005 | 0,044 | 0,46 | 2,4 | −1,2 [−15,6; +11,6], p = 0,55 |
| C17 LightGBM | −0,0033 | −0,0032 | 0,038 | 0,33 | 3,1 | −8,1 [−18,6; +2,1], p = 0,94 |

Nenhum regressor supera a previsão zero ou a média do treino. A ordenação é fraca mas positiva (IC ≈ 0,04). As
magnitudes são **superestimadas**: as inclinações ficam entre 0,33 e 0,55, abaixo de 1. No C17, o decil superior prevê
+9,6 bps e realiza +5,2. O movimento absoluto médio é de 31,8 bps.

**H4 (geometria, LightGBM, pareado):**

| Contraste | ΔAUC | IC95% | intervalo ajustado | p | Leitura |
|---|---|---|---|---|---|
| G0 completo − sem candle (C06 − C18) | +0,0042 | [+0,0010; +0,0074] | [−0,0012; +0,0093] | 0,0048 | nominal; **não** passa α/129 |
| sem candle + pavios − sem candle (C22 − C18) | +0,0045 | [+0,0014; +0,0075] | [−0,0009; +0,0096] | 0,0031 | nominal; não passa |
| sem candle + `clv` − sem candle (C20 − C18) | +0,0035 | [+0,0007; +0,0063] | [−0,0011; +0,0083] | 0,0082 | nominal; não passa |
| sem candle + `body_frac` − sem candle (C21 − C18) | −0,0015 | [−0,0034; +0,0005] | [−0,0047; +0,0019] | 0,93 | sem ganho |
| só candle + `clv` − completo (C19 − C06) | −0,0122 | [−0,0180; −0,0063] | [−0,0224; −0,0027] | 1,00 | só a geometria é **pior** (o intervalo ajustado exclui 0) |

Leitura exploratória: pavios e posição do fechamento (2 graus de liberdade) recuperam quase todo o efeito do grupo, e o
corpo sozinho não recupera nada. Nenhum desses ganhos passa a correção acumulada, então H4 é **inconclusivo**, como previsto em 3.8.

**H5 (estabilidade):** janela móvel de 12 meses × expansiva: ΔAUC −0,0003 (logística) e −0,0026 (LightGBM), Δlog loss
negativo nos dois, ou seja, sem melhora. Tendência do AUC mensal (29 meses, descritiva):
C06 de 0,559 (primeiros 12 meses) para 0,546 (últimos 12), ≈ −0,009/ano. C24 (móvel) de 0,562 para 0,537, ≈ −0,017/ano.
Diagnósticos (D7): o AUC mensal oscila entre 0,52 e 0,58. Ele quase não se relaciona com a deriva média das features
(PSI; r = 0,16), com o movimento absoluto do mês (r = −0,24) ou com a taxa de alta (r = 0,01). A deriva é dominada por
`vol_96` e `atr_pct` (PSI até 9,4 em 2023-07, quando a volatilidade estava muito abaixo do treino). A calibração mensal
ficou estável (ECE de 0,01 a 0,055). O erro absoluto da magnitude (C17) é praticamente igual ao da previsão zero em
todos os meses. **Não há base para atribuir a queda a overfitting ou a uma mudança de regime específica.** Com 29
pontos ruidosos, a própria tendência é incerta.

### Respostas

1. **A base de 1h acrescentou informação em relação à configuração anterior?** Não detectável. Na comparação primária
   (C06 − C03), ΔAUC = +0,0007, com intervalo ajustado [−0,0073; +0,0091]: **equivalente dentro de ±0,01**. Com memória
   equivalente (estudo 2), as diferenças a favor da 1h (+0,003 a +0,004) são nominais e inconclusivas.
2. **Melhoria apenas preditiva ou também econômica?** Nenhuma das duas foi demonstrada. A economia não pôde ser
   avaliada como melhoria porque nenhuma configuração, nem a de 1h nem a de 15m, operou.
3. **Sobreviveu a custos, dependência temporal e múltiplos testes?** Não há melhoria a sobreviver. O sinal direcional
   existe (AUC ≈ 0,55 em todas as variantes, de forma consistente com o E1). Mas, enquanto o retorno horário médio do
   período é ≈ +0,6 bps (drift), o grupo de maior probabilidade rende +3,5 bps brutos, contra um custo de 23 bps. Nenhum contraste passa α/129.
4. **Há evidência suficiente para avançar a paper trading?** **Não.** Nenhuma configuração satisfez o critério 1
   (todas ficaram "sem operações"). Pelo pré-registro, o holdout **não** é aberto e o E3 termina aqui com resultado
   negativo do ponto de vista econômico e inconclusivo ou equivalente do ponto de vista preditivo.

### Limitações específicas deste resultado

- "Sem operações" decorre da política pré-registrada (payoff calibrado no bloco anterior, exigindo retorno > custo).
  Uma regra mais permissiva operaria, mas, pelas faixas acima, com líquido negativo em todas elas.
- O efeito mínimo de interesse (2 bps) não pôde ser testado economicamente. O resultado econômico é "sem operações",
  e não "edge = 0 demonstrado".
- O período de teste é o mesmo já explorado no E1. A equivalência preditiva vale para jul/2023 → nov/2025, numa
  única exchange e com custos supostos, não medidos.

## Desvios

Todos os itens abaixo foram registrados em 2026-12-07, **antes da primeira execução com dados reais**. Até então, o
executor e a análise só tinham rodado sobre séries sintéticas.

- **D1 (correção de descrição; protocolo inalterado).** A seção 3.2 dizia que, na REF-mem, `zscore`, `dist_sma` e
  `vwap_dev` "coincidem" com a candidata em hh:00. Um teste mostrou que só os **retornos** e o `vwap_dev` coincidem.
  `zscore` e `dist_sma` usam médias e desvios de fechamentos amostrados a cada 15m, que diferem dos amostrados a cada 1h.
- **D2 (aplicação da correção 4).** A partição tem 2 candles com fechamento antecipado (incidentes da Binance):
  2021-12-24 04:45, que fechou 5,6 s antes, e 2023-03-24 12:30. Somam-se 5 candles com volume zero (2023-03-24 11:30–12:30)
  e 5 ausentes (2023-03-24 12:45–13:45). Os inválidos são tratados como ausentes. O carregador marca esses candles
  (`valid`), em vez de recusar o arquivo. Continua recusando período reservado, desalinhamento, duplicatas e OHLC
  inconsistente.
- **D3 (correção de descrição; protocolo inalterado).** As features de 1 candle (`range_pct`, geometria e `taker_buy_ratio`)
  continuam com 1 candle na REF-mem, conforme a regra "todas as janelas ×4". A afirmação de que a geometria "não tem
  equivalente" é imprecisa: um agregado de 4 candles de 15m reproduziria exatamente o candle de 1h. Esse agregado
  é a própria representação da candidata, então não foi usado.
- **D4 (detalhes de implementação não fixados no texto e fixados agora):**
  - (a) O conjunto comum de exclusão é a interseção das validades de CAND-nat, REF-nat e REF-mem. A C28 exige também o contexto válido e é comparada à C06 na sua própria interseção.
  - (b) Não há separação entre meses de teste consecutivos, coerente com a seção 3.3.
  - (c) O IC da expectância por trade usa blocos de 24 trades e é descritivo. A decisão usa a série diária.
  - (d) O custo de equilíbrio é aproximado pela expectância bruta média por trade.
  - (e) A C25 treina em todas as decisões de 15m válidas pelo critério da REF-nat.
  - (f) A saída atrasada é o `open` em T+1h15m.
  - (g) As sensibilidades de bloco de 3 e 14 dias usam B = 4.999 e só servem como sensibilidade.
  - (h) Os tercis de volatilidade vêm do `vol_20` horário nas horas válidas anteriores a 2023-01-01.
  - (i) No H2, o AUC é reportado para P(alta relevante) e para P(alta) − P(queda) contra a direção.
  - (j) Na comparação preditiva H1, o ΔAUC usa probabilidades brutas (a calibração monotônica não altera o AUC), e Δlog loss e ΔBrier usam probabilidades calibradas.
- **D5.** As configurações de referência (C01–C03, C07–C09, C25, C26) não têm "referência própria". Para elas, o critério 2
  não se aplica. Se passarem nos critérios 1 e 3–6, o resultado será reportado como "referência passa", não como aprovação da base 1h.
- **D6 (defeito de código; usa a reserva C29), 2026-12-07.** A primeira execução real (`E3_d51dbd7`, commit `d51dbd7`)
  teve **15 de 28 configurações falhando**: todas as que usam LightGBM (C03, C06, C09, C12, C17–C22, C24–C28). O erro foi
  `OSError: access violation reading 0x0` em `LGBM_DatasetSetField`. Causa: no Windows, quando o LightGBM é importado
  antes do sklearn, ele carrega o `msvcp140.dll` do sistema (14.32, de 2022). Esse DLL é incompatível com binários
  MSVC ≥ 17.10. O sklearn traz o 14.51 com o nome original, e o E1 funcionou porque o importava antes. As falhas ocorreram
  na primeira chamada de ajuste, **antes de qualquer previsão**: nenhum resultado dessas configurações existiu ou foi visto.
  As outras 13 configurações terminaram; o executor só imprimiu status, segundos e nº de trades, e todas tiveram 0 trades.
  Nenhuma métrica, gráfico ou análise dessa execução foi calculado ou lido.
  Correção: importar o sklearn antes do LightGBM (`research/e3.py`, `models/registry.py`) e um teste de regressão.
  **Reexecução:** as 28 configurações rodam de novo, num novo `run_id` e no commit da correção, como uma única execução
  coerente. A reexecução consome a reserva C29 e **K continua 129**. As 13 configurações que já tinham terminado são
  determinísticas (mesmas sementes e dados). A igualdade das previsões entre as duas execuções será verificada e reportada.
  A execução `E3_d51dbd7` e suas linhas em `E3_attempts.jsonl` ficam preservadas.
- **D7 (implementação tardia de análise descritiva), 2026-12-07.** Os diagnósticos mensais do H5 previstos em 3.5 (PSI,
  frequência de classes, ECE e erro de magnitude por mês) **não estavam implementados** na análise congelada. Foram
  escritos depois da execução (`research/e3_diagnostics.py`), já com as métricas agregadas vistas. São só
  descritivos e não alteram nenhum critério. A escolha da estatística de deriva (PSI com 10 faixas pelos decis do treino) e
  das correlações reportadas foi feita nesse momento, e por isso merece desconto.
- **D8 (registro), 2026-12-07.** A seção 3.5 previa avaliar, para H1–H5, a "política resultante". Como nenhuma
  configuração operou, todas as comparações econômicas pareadas ficaram degeneradas (diferença diária identicamente
  zero) e foram reportadas assim, sem substituir a regra por outra mais permissiva.

## Histórico

- v1 (2026-12-07): 49 configurações, blocos trimestrais, permitia extensão de posição e usava alvo em log. Nunca executada nem commitada.
  Substituída por esta v2 a pedido do usuário. A v1 contém números de dados obtidos de forma agora proibida (1.4), que foram descartados.
