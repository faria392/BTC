# E4 — Máxima, mínima e fechamento do candle de 15m: plano pré-registrado (v2)

**Status: PRÉ-REGISTRO. Nada do E4 foi implementado, treinado ou executado. Nenhum dado foi lido para redigir este plano.**
A v2 foi redigida em 2026-12-07 e substitui a v1 do mesmo dia, que nunca foi commitada (ver "Histórico"). Desvios posteriores vão
na seção "Desvios", com data e motivo. Todos os resultados, inclusive negativos, inconclusivos e falhas, serão registrados aqui.

Legenda: **[verificado]** conferido no código · **[hipótese]** a testar · **[suposição]** hipótese de trabalho, não medida.

---

## 0. Período bloqueado (regra do usuário, sem exceção)

**2025-12-01T00:00Z → 2026-12-31T23:59:59Z.** Até o fim do bloqueio, o E4 **não consulta** dados desse período para nenhuma
finalidade: treino, calibração, normalização, seleção, avaliação, retreino, previsões ao vivo ou gráficos. A interface do E4 usa
**somente** (a) demonstração sintética identificada como tal ou (b) reprodução histórica de candles da partição autorizada
(fechamento < 2025-12-01). Esta regra não será flexibilizada por desvio.

Consequências fixadas agora:
- Janelas de features também contam como consulta. Uma previsão "ao vivo" em 2027 não pode usar candles do período bloqueado como
  entrada. Sem nova decisão do usuário, a primeira previsão ao vivo possível é **2027-01-29T00:00Z** (28 dias de histórico posterior
  ao bloqueio, a maior janela do E4).
- Qualquer avaliação do E4 no período bloqueado (holdout) exige data ≥ 2027-01-01, configuração congelada e decisão do usuário,
  e é feita **uma única vez**.

---

## 1. Pergunta

No início de um candle de 15m de BTC/USDT spot, o quanto o preço sobe e desce **durante** o candle, e onde ele fecha?
Expressa como **distribuição** (quantis). A pergunta testável é se modelos melhoram essa distribuição prevista em relação a
baselines construídos só com candles anteriores, em especial o baseline de volatilidade (B3).

| Não confundir | Por quê |
|---|---|
| Máxima/mínima **atingidas durante** o candle × intervalo para o **fechamento** | Os extremos descrevem o caminho; o intervalo do fechamento, o ponto final. |
| Máxima/mínima estimadas × **take profit / stop loss** | TP/SL são escolhas de execução. O E4 estima distribuições, não recomenda ordens. |
| Extremos × **ordem** em que ocorrem | Candles de 15m não informam se a máxima veio antes da mínima. O E4 não estima isso. |

---

## 2. Alvos e contrato temporal

Candle previsto `t`, com início `T = open_time[t]` e fim `T + 15min`. `O = open[t]`.

```text
u = high[t]  / O − 1     excursão superior        (u ≥ 0 por construção)
d = low[t]   / O − 1     excursão inferior        (d ≤ 0 por construção)
r = close[t] / O − 1     retorno de fechamento    (d ≤ r ≤ u por construção)
```

**Contrato (fixado agora):**
1. **Conjunto de informação `I_T`:** somente candles com `close_time < T` (o último é `t−1`) [linha do tempo verificada em
   `features/build.py`]. Os quantis de `u`, `d` e `r` são calculados **só com `I_T`** e não usam `O`.
2. **A abertura `O` só existe depois de observada.** É o preço do primeiro negócio após `T`, em um instante `T + δ_O` desconhecido nos
   dados de 15m. Os níveis em preço (`O·(1 + q)`) só podem ser exibidos depois que `O` foi observado.
3. **Não se supõe** observar `O`, calcular a previsão e executar em `O`. Uma entrada hipotética ocorre depois, a um preço
   `P_e = O·(1 + λ)`, em que `λ` é um prêmio adverso de latência [suposição]: **primário 2 bps**, sensibilidades 0, 5 e 10 bps.
   Dados de 15m não permitem medir `λ`.
4. **Defasagem dos rótulos:** `u` e `d` cobrem o candle inteiro, inclusive o trecho `[T, T + δ_O + latência]` anterior a qualquer
   entrada possível. Parte da excursão pode ter ocorrido antes da entrada. Isso é uma limitação declarada, não corrigida.
5. `high[t]`, `low[t]`, `close[t]` e o resto do candle `t` são **rótulos**. Nunca entram em features, normalizações, escalas ou
   filtros de amostra. Teste sintético obrigatório: alterar o OHLCV do candle `t` não muda nenhuma feature nem `σ̂` da linha `t`.
6. A previsão é **congelada**: emitida uma vez por candle e avaliada contra o candle fechado. Previsões atualizadas durante o
   candle (alvo = excursão no tempo restante) são **outro experimento (E5)**.
7. Sensibilidade descritiva: referência `close[t−1]` (conhecida em `T`) no lugar de `O`.

---

## 3. Dados e calendário (datas exatas, UTC, intervalos `[início, fim)`)

- Fonte: **somente** `data/dev/binance_spot/BTCUSDT/15m.parquet`, via `load_dev_candles`, que recusa candles com fechamento
  ≥ 2025-12-01 [verificado em `data/dev_partition.py`]. **Nada de `data/raw`.**
- Candle ausente, volume zero ou OHLC incoerente: não é rótulo; janelas que o cruzam ficam NaN (regra do E3).
- **Aquecimento:** a maior janela é de 28 dias (SAZONAL). Primeiro rótulo elegível: **2022-01-05T00:00Z**.
- **Separação nas fronteiras:** um candle `t` entra num bloco `[a, b)` só se `T ≥ a` e `T + 15min ≤ b − 15min`. Assim, há sempre um
  candle de 15m descartado entre blocos consecutivos.
- **Uso de histórico dentro do mês de teste:** features e baselines móveis (B1, B2, B3) usam candles anteriores a `T`, inclusive candles
  já fechados do próprio mês de teste (histórico observado). **Nenhum parâmetro** (pesos, `k_τ`, deslocamentos conformais) é ajustado
  com dados do bloco avaliado. Modelos não são retreinados dentro do mês.

**Papéis dos blocos em cada mês de teste `M`:**
- **Treino:** `[2022-01-05, M − 3 meses)`, expansivo. Ajusta modelos e os `k_τ` de B0/B3.
- **Calibração:** `[M − 3 meses, M)`. Ajusta **somente** os deslocamentos de cobertura (5.2, passo 4). É anterior e separado do mês avaliado.
- **Teste:** `[M, M + 1 mês)`.

**Janelas de teste agregadas:**
- **S (seleção):** meses 1–18, `[2023-07-01, 2025-01-01)`. Usada **apenas** para escolher a configuração exibida na interface (seção 8).
- **A (avaliação da escolha):** meses 19–29, `[2025-01-01, 2025-12-01)`. Usada para confirmar a configuração escolhida em S.
- **Teste completo S ∪ A:** `[2023-07-01, 2025-12-01)`. Usado nas hipóteses pré-especificadas (6), que não envolvem seleção.

| # | Mês `M` | Treino | Calibração | Teste | Janela |
|---|---|---|---|---|---|
| 1 | 2023-07 | [2022-01-05, 2023-04-01) | [2023-04-01, 2023-07-01) | [2023-07-01, 2023-08-01) | S |
| 2 | 2023-08 | [2022-01-05, 2023-05-01) | [2023-05-01, 2023-08-01) | [2023-08-01, 2023-09-01) | S |
| 3 | 2023-09 | [2022-01-05, 2023-06-01) | [2023-06-01, 2023-09-01) | [2023-09-01, 2023-10-01) | S |
| 4 | 2023-10 | [2022-01-05, 2023-07-01) | [2023-07-01, 2023-10-01) | [2023-10-01, 2023-11-01) | S |
| 5 | 2023-11 | [2022-01-05, 2023-08-01) | [2023-08-01, 2023-11-01) | [2023-11-01, 2023-12-01) | S |
| 6 | 2023-12 | [2022-01-05, 2023-09-01) | [2023-09-01, 2023-12-01) | [2023-12-01, 2024-01-01) | S |
| 7 | 2024-01 | [2022-01-05, 2023-10-01) | [2023-10-01, 2024-01-01) | [2024-01-01, 2024-02-01) | S |
| 8 | 2024-02 | [2022-01-05, 2023-11-01) | [2023-11-01, 2024-02-01) | [2024-02-01, 2024-03-01) | S |
| 9 | 2024-03 | [2022-01-05, 2023-12-01) | [2023-12-01, 2024-03-01) | [2024-03-01, 2024-04-01) | S |
| 10 | 2024-04 | [2022-01-05, 2024-01-01) | [2024-01-01, 2024-04-01) | [2024-04-01, 2024-05-01) | S |
| 11 | 2024-05 | [2022-01-05, 2024-02-01) | [2024-02-01, 2024-05-01) | [2024-05-01, 2024-06-01) | S |
| 12 | 2024-06 | [2022-01-05, 2024-03-01) | [2024-03-01, 2024-06-01) | [2024-06-01, 2024-07-01) | S |
| 13 | 2024-07 | [2022-01-05, 2024-04-01) | [2024-04-01, 2024-07-01) | [2024-07-01, 2024-08-01) | S |
| 14 | 2024-08 | [2022-01-05, 2024-05-01) | [2024-05-01, 2024-08-01) | [2024-08-01, 2024-09-01) | S |
| 15 | 2024-09 | [2022-01-05, 2024-06-01) | [2024-06-01, 2024-09-01) | [2024-09-01, 2024-10-01) | S |
| 16 | 2024-10 | [2022-01-05, 2024-07-01) | [2024-07-01, 2024-10-01) | [2024-10-01, 2024-11-01) | S |
| 17 | 2024-11 | [2022-01-05, 2024-08-01) | [2024-08-01, 2024-11-01) | [2024-11-01, 2024-12-01) | S |
| 18 | 2024-12 | [2022-01-05, 2024-09-01) | [2024-09-01, 2024-12-01) | [2024-12-01, 2025-01-01) | S |
| 19 | 2025-01 | [2022-01-05, 2024-10-01) | [2024-10-01, 2025-01-01) | [2025-01-01, 2025-02-01) | A |
| 20 | 2025-02 | [2022-01-05, 2024-11-01) | [2024-11-01, 2025-02-01) | [2025-02-01, 2025-03-01) | A |
| 21 | 2025-03 | [2022-01-05, 2024-12-01) | [2024-12-01, 2025-03-01) | [2025-03-01, 2025-04-01) | A |
| 22 | 2025-04 | [2022-01-05, 2025-01-01) | [2025-01-01, 2025-04-01) | [2025-04-01, 2025-05-01) | A |
| 23 | 2025-05 | [2022-01-05, 2025-02-01) | [2025-02-01, 2025-05-01) | [2025-05-01, 2025-06-01) | A |
| 24 | 2025-06 | [2022-01-05, 2025-03-01) | [2025-03-01, 2025-06-01) | [2025-06-01, 2025-07-01) | A |
| 25 | 2025-07 | [2022-01-05, 2025-04-01) | [2025-04-01, 2025-07-01) | [2025-07-01, 2025-08-01) | A |
| 26 | 2025-08 | [2022-01-05, 2025-05-01) | [2025-05-01, 2025-08-01) | [2025-08-01, 2025-09-01) | A |
| 27 | 2025-09 | [2022-01-05, 2025-06-01) | [2025-06-01, 2025-09-01) | [2025-09-01, 2025-10-01) | A |
| 28 | 2025-10 | [2022-01-05, 2025-07-01) | [2025-07-01, 2025-10-01) | [2025-10-01, 2025-11-01) | A |
| 29 | 2025-11 | [2022-01-05, 2025-08-01) | [2025-08-01, 2025-11-01) | [2025-11-01, 2025-12-01) | A |

O último candle avaliado começa em **2025-11-30T23:30Z** e fecha às 23:45. A tabela será gerada por código e conferida por teste
contra este documento.

**Sem independência:** `[2023-07-01, 2025-12-01)` já foi teste no E1 e no E3 (outro alvo, mesmas features). Os blocos de calibração
de um mês coincidem com meses de teste anteriores; isso é legítimo porque o procedimento está congelado, mas nada aqui é confirmação
independente. A única confirmação independente possível é o holdout (seção 0).

---

## 4. Features (fixadas agora)

Todas calculadas só com `I_T`.

| Grupo | Features |
|---|---|
| **BASE** | `base_features` + calendário de `features/build.py` [verificado], janelas naturais de 15m |
| **RANGE** | log do range `(high−low)/close` de `t−1`; média do range em 4, 16, 96 e 672 candles; vol de Parkinson em 16 e 96; `u` e `d` realizados em `t−1` e suas médias em 4 e 96; log da razão range 4/96 |
| **SAZONAL** | mediana do range no mesmo slot de 15m nos 28 dias anteriores; razão entre o range recente (média de 4) e essa mediana |

`EXT = BASE + RANGE + SAZONAL`. Sem fontes externas, sem TF de contexto, sem busca de features.
**Escala de volatilidade `σ̂_t`:** EWMA (meia-vida de 16 candles) do range passado × fator sazonal do slot (razão entre a mediana do
slot e a mediana de todos os slots, nos 28 dias anteriores). Calculada só com `I_T`.

---

## 5. Quantis, modelos e coerência

Quantis por alvo: **τ ∈ {0,05; 0,10; 0,25; 0,50; 0,75; 0,90; 0,95}** (21 previsões por candle).
Estimativa central = mediana. Incerteza exibida = intervalo central de 80% `[q0,10; q0,90]`.

### 5.1 Manifesto (8 configurações; K acumulado = 129 + 8 = **137**)

| ID | Ordem de simplicidade | Descrição |
|---|---|---|
| **B0** | 1 | Quantis empíricos incondicionais do treino |
| **B1a** | 2 | Quantis empíricos dos últimos 96 candles (24h) |
| **B1b** | 2 | Quantis empíricos dos últimos 672 candles (7 dias) |
| **B2** | 3 | Quantis empíricos do mesmo slot de 15m nos 28 dias anteriores (28 observações) |
| **B3** | 4 | `q_τ = σ̂_t · k_τ`; `k_τ` = quantil empírico de `alvo/σ̂` no treino |
| **M1** | 5 | Regressão quantílica linear (HAR): logs dos ranges médios de 1, 4, 16, 96 e 672 candles + fator sazonal + seno/cosseno da hora |
| **M2** | 6 | LightGBM `objective=quantile`, features EXT, um modelo por (alvo, τ) |
| **M2n** | 7 | M2 com alvo `alvo/σ̂_t`, reescalado por `σ̂_t` na previsão |

LightGBM com os hiperparâmetros de `models/registry.py`, sem busca: `n_estimators=300`, `num_leaves=15`, `max_depth=4`,
`learning_rate=0,03`, `min_child_samples=200`, `subsample=0,8` (freq 1), `colsample_bytree=0,8`, `reg_lambda=10`,
`random_state=42`, `alpha=τ`. Importar sklearn antes do LightGBM (desvio D6 do E3).

### 5.2 Pós-processamento (idêntico para todas as configurações, nesta ordem)

1. **Restrição física:** `q(u) ← max(q, 0)`, `q(d) ← min(q, 0)`. Garante máxima estimada ≥ abertura e mínima estimada ≤ abertura.
2. **Cruzamento de quantis:** reordenação crescente dos 7 valores de cada alvo (rearranjo monótono, Chernozhukov, Fernández-Val e
   Galichon, 2010). Não se descartam nem se interpolam previsões.
3. **Escala:** todas as operações seguintes em unidades de `σ̂_t`.
4. **Ajuste de cobertura (conformal unilateral por quantil):** no bloco de **calibração** do mês, `δ_τ` = quantil τ empírico de
   `(y − q̂_τ)/σ̂` e `q̃_τ = q̂_τ + σ̂·δ_τ`. Nada do mês de teste entra nesse cálculo.
5. Repetição dos passos 1 e 2 (o ajuste pode reintroduzir violações).
6. **Consistência entre alvos**, para cada τ: `q_τ(r) ← min(max(q_τ(r), q_τ(d)), q_τ(u))`. Como `d ≤ r ≤ u` vale em cada candle, essa
   ordem vale também para os quantis verdadeiros. O recorte preserva a monotonia em τ. Com τ = 0,5, isso garante
   `mínima mediana ≤ fechamento mediano ≤ máxima mediana`.

A versão com o passo 4 é a **primária**. A versão sem ele é descritiva. Para cada configuração e passo, o relatório traz a fração de
pares (candle, quantil) alterados. **Regra fixada:** configuração com > 10% dos candles alterados no passo 2 ou no passo 6 é
**inelegível para a interface**. Séries temporais não são permutáveis: o passo 4 **não garante** cobertura, por isso ela é testada (7).

---

## 6. Métrica primária, famílias de teste e análises

### 6.1 Métrica primária

**Pinball média por candle:** `L_i = (1/21) · Σ_{alvo ∈ {u,d,r}} Σ_{τ} ρ_τ(y_alvo,i − q̃_τ,alvo,i)`, em bps de `O`, com pesos iguais
para os 3 alvos e os 7 quantis. `L̄` = média de `L_i` nos candles do teste.

Justificativa: os três alvos estão na mesma unidade (bps da abertura) e a pinball é uma regra de pontuação estritamente própria para
cada quantil; a soma preserva essa propriedade. Os pesos iguais na grade escolhida **não** reproduzem exatamente o CRPS: dão mais peso
às caudas que uma grade uniforme. Isso foi decidido agora e não será trocado.

### 6.2 Família confirmatória F1 (um teste)

- **H1 [hipótese]:** M2 tem `L̄` menor que B3 no teste completo `[2023-07-01, 2025-12-01)`. Diferença pareada `Δ = L̄(M2) − L̄(B3)` nos
  mesmos candles (interseção das amostras válidas).
- Bootstrap circular em blocos de **7 dias (672 candles)**, B = 9.999, semente 20261207, p unilateral = (k+1)/(B+1).
- **Nível:** α = 0,05/137 ≈ 3,6·10⁻⁴, unilateral. **Justificativa:** F1 tem um único teste, então nenhuma correção seria necessária
  dentro do E4. Aplica-se K = 137 por convenção conservadora do projeto: o mesmo conjunto de dados já sustentou 129 configurações, e
  isso compensa parte da liberdade acumulada de pesquisa. **K = 137 não controla** comparações entre alvos, quantis, subgrupos ou
  períodos. Essas comparações estão em F2 (com correção própria) ou são descritivas (sem afirmação inferencial).
- **Aprovação de H1** (todos): limite superior ajustado de Δ < 0; skill `1 − L̄(M2)/L̄(B3)` ≥ **2%** (relevância prática); e nenhum alvo
  com skill individual < −1% (salvaguarda descritiva contra uma melhora agregada que esconde uma piora).
- Desfechos: "melhora relevante", "melhora estatística sem relevância prática" (significativa, skill < 2%), "não superior" ou
  "melhora agregada com piora no alvo X". Todos são registrados.

### 6.3 Família secundária F2 (6 testes, Holm, FWER 5% unilateral)

Mesmo bootstrap, teste completo, métrica `L̄` restrita ao(s) alvo(s) indicado(s):
S1–S3: M2 × B3 em `u`, `d` e `r`, separadamente · S4: M1 × B3 · S5: M2n × B3 · S6: B2 × B1a (efeito da sazonalidade intradiária).
Expectativa declarada para S3: estudos anteriores indicam centro de `r` pouco previsível (AUC ≈ 0,55). Se houver ganho em `r`, ele
deve vir da dispersão e não da mediana. Nenhum resultado de F2 aprova configuração.

### 6.4 Análises descritivas (sem afirmação inferencial; IC sem correção, rotulados "descritivos")

Pinball por alvo e por τ; skill de todos contra B0 e B3; **largura média** dos intervalos de 80% e 90%; cobertura por quantil e por
subgrupo (decis de `σ̂` com cortes do treino inicial, hora UTC, dia da semana, mês, P1–P5); Kupiec e Christoffersen; versão sem ajuste
conformal; referência `close[t−1]`; sensibilidades de `λ`; frequências de toque (7.3); cobertura conjunta (7.4); acerto do sinal de
`q̃0,50(r)`; taxas de alteração do pós-processamento.

---

## 7. Cobertura, toque e cobertura conjunta

### 7.1 Classificação de calibração (tolerância ±2 p.p.)

Para cada (alvo, τ): erro de cobertura `e = P̂(y ≤ q̃_τ) − τ`. Para cada intervalo de 80%: `e = cobertura − 0,80`.
IC de 90% de `e` por bootstrap circular em blocos de 7 dias (B = 9.999), que incorpora a dependência temporal das violações.

| Classe | Regra |
|---|---|
| **Calibrado** | IC de 90% inteiro dentro de [−2; +2] p.p. (equivalência TOST a 5%) |
| **Descalibrado** | IC de 90% inteiro fora de [−2; +2] p.p. |
| **Inconclusivo** | qualquer outro caso |
| **Amostra insuficiente** | < 2.000 candles ou < 10 blocos de 7 dias no grupo; não classificado |

- **Calibração global de uma configuração (numa janela):** todos os 21 quantis e os 3 intervalos de 80% "calibrados". Como é
  uma interseção de testes de equivalência, não precisa de correção de multiplicidade.
- **Subgrupos** (decis de `σ̂`, hora UTC, P1–P5): exigência mais fraca, porque o IC fica largo: **nenhum** subgrupo "descalibrado" no
  intervalo de 80% de cada alvo. "Inconclusivo" e "amostra insuficiente" são reportados, não reprovam.
- **Calibração não basta:** entre configurações calibradas, a comparação é feita pela pinball (6) e pela largura (6.4). Um
  intervalo calibrado e largo é pior que um calibrado e estreito.

### 7.2 O que a cobertura não diz

A cobertura é **marginal**: frequência média sobre muitos candles. Ela não é a probabilidade individual de um candle específico, e não
é garantida para o próximo. A interface nunca usa "probabilidade garantida". Depois de validada, a forma permitida é: "em candles
históricos com previsão comparável, a frequência observada foi X%".

### 7.3 Atingir × ultrapassar

Níveis arredondados ao tick (0,01 USDT): `L = O·(1 + q)`, arredondado para cima nos níveis superiores e para baixo nos inferiores.
- **Atingir:** `high ≥ L` (superior) ou `low ≤ L` (inferior). **Ultrapassar:** `high > L` ou `low < L`.
- Os dois são reportados. Empates (`high = L`) contam como atingir e não como ultrapassar.
- **Massa em zero:** `u = 0` quando a máxima é a própria abertura (e `d = 0`, de forma análoga). Um nível igual a `O` é sempre
  atingido. Por isso, `P(atingir q_τ(u))` não é `1 − τ` quando há massa no ponto: vale `1 − P(u < q_τ)`. O relatório traz `P(u = 0)`
  e `P(d = 0)` do treino e as frequências de atingir e ultrapassar por τ.
- A frequência de toque é validada **nos regimes**: decis de `σ̂`, decis da largura prevista `(q̃0,90 − q̃0,10)/σ̂` e hora UTC, com a
  classificação de 7.1.

### 7.4 Cobertura conjunta

Dois intervalos individuais de 80% (máxima e mínima) **não** formam uma faixa conjunta de 80%. O relatório traz a frequência de "máxima
e mínima ambas dentro dos seus intervalos" e de "ambos os níveis medianos atingidos no mesmo candle". A interface **não exibe faixa
conjunta**; uma faixa conjunta calibrada exigiria outro procedimento, fora do E4.

---

## 8. Escolha da configuração exibida na interface (mecânica, uma vez)

1. **Elegíveis:** configurações "calibradas" (7.1) na janela **S**, sem nenhum subgrupo descalibrado e dentro da regra de 5.2.
2. **Escolha em S:** menor `L̄` em S. **Parcimônia:** se a vantagem sobre uma elegível mais simples (ordem de 5.1) não tiver limite
   superior de 95% (bootstrap, sem correção, pois é regra de decisão e não afirmação) de `Δ` < 0, fica a mais simples.
3. **Confirmação em A:** a escolhida precisa ser "calibrada" em A e ter skill ≥ 0 contra B3 em A. Se falhar, a interface mostra
   "modelo de extremos ainda não disponível". Não há segunda escolha.
4. Se nenhuma configuração for elegível em S, idem.
5. Uma baseline vencedora (por exemplo, B3) é resultado legítimo. A interface então diz "estimativa por volatilidade recente", e não "modelo de IA".
6. Até 2027-01-01, e sem violar a seção 0, a configuração escolhida só aparece em **reprodução histórica** (candles com fechamento
   < 2025-12-01), identificada como tal.

---

## 9. Interface e resultado financeiro

**Campos:** abertura do candle e horário de término; máxima, mínima e fechamento estimados (mediana) com a distância percentual da
abertura; intervalo de 80% de cada um; direção; capital fictício e variação por nível. Avisos fixos: valores não são limites garantidos;
tocar um preço não garante execução nele; a ordem máxima/mínima é desconhecida; os intervalos individuais não formam uma faixa conjunta.

**Direção (regra de apresentação, não de decisão):** quando o intervalo de 80% de `r` contém zero, a interface mostra
**"sem direção definida"**. Isso **não** afirma ausência de sinal direcional (o E1 e o E3 indicam sinal fraco, AUC ≈ 0,55); só diz que a
mediana não se separa da abertura no intervalo exibido. Essa regra **não é política de entrada** e não será usada como tal.

**Convenção de custos (fixada agora):**
- `c` = custo nominal de ida e volta, em fração. Primário: **0,23%** = 23 bps (taxa de 10 bps + meio spread de 0,5 bps + slippage
  de 1 bps, por lado; suposição herdada do E3, **não** tarifa medida).
- Metade por lado, **multiplicativo**: `h = c/2`.
- Entrada: `E = O·(1 + λ)·(1 + h)`. Saída no nível `L`: `X = L·(1 − h)`.
- Retorno líquido: `R = X/E − 1`. Variação do capital fictício: `capital × R`.
- No preço de saída igual ao de entrada (`L = O`, `λ = 0`): `R = (1 − h)/(1 + h) − 1 = −2h/(1 + h)`. Com c = 0,23%, isso dá
  **−0,22974%**, e não exatamente −0,23%. A diferença vem da convenção multiplicativa e é esperada.
- **Valores em R$:** capital **fictício** que sofre o retorno percentual do BTC/USDT. Não há conversão cambial USDT/BRL, não há
  execução real e não há ordem.
- Resultados por nível são **condicionais** (supõem saída exatamente no nível) e não expectativas.

**Previsão congelada:** cada previsão guarda a versão da configuração, o hash das features e os 21 quantis, e não muda até o fechamento.

---

## 10. Limitações

1. Spot da Binance ≠ CFD da Mitrade (spread, horário, financiamento). O custo de 23 bps e `λ` são suposições.
2. `O` é observado depois de `T`; parte da excursão pode ocorrer antes de qualquer entrada (2, item 4).
3. Máxima e mínima vêm de negócios: um toque de um único negócio conta, mas não seria executável em tamanho.
4. Sem dados de 1m: a ordem dos extremos é desconhecida, e nenhuma regra de TP/SL é avaliável aqui.
5. Período de teste já explorado no E1/E3. Uma série, um ativo, uma exchange.
6. Conformal sob não-estacionariedade: a cobertura pode falhar em mudanças de regime (7.1 mede isso por subgrupo).
7. Poder não calculado, para não ler dados antes do commit. Com ~83 mil candles e alvos ligados à volatilidade, o risco principal é
   relevância prática, tratado pelo limiar de 2% de skill.

---

## 11. Ordem de implementação

1. Rótulos `u`, `d`, `r`; teste de vazamento (2, item 5); teste de que o carregador recusa candles do período bloqueado. **Sem experimento.**
2. Features RANGE e SAZONAL e `σ̂`, com testes de causalidade.
3. Splitter mensal com a tabela de 3, separação de 15 min e teste contra este documento.
4. B0–B3, M1, M2, M2n; pós-processamento de 5.2 com testes sintéticos de cada passo.
5. Métricas, classificação de 7.1, bootstrap, F1, F2 (Holm); manifesto `docs/E4_manifest.json` e `docs/E4_attempts.jsonl` (o executor
   recusa configurações fora do manifesto e registra toda execução, inclusive as falhas).
6. **Commit do manifesto antes da primeira execução.**
7. Execução única das 8 configurações; relatório completo, inclusive resultados negativos.
8. Só então: reprodução histórica na interface, segundo a seção 8.

---

## Decisões do usuário

**2026-12-07 (revisão da v1):** a direção do E4 foi aprovada, condicionada aos ajustes incorporados nesta v2: (1) bloqueio integral de
2025-12-01 a 2026-12-31, sem flexibilização, inclusive para previsões ao vivo, gráficos, normalização, calibração e retreino;
(2) previsibilidade dos extremos tratada como hipótese; (3) datas exatas, com o ajuste de cobertura em bloco anterior e separado;
(4) métrica primária, agregação e famílias de testes; (5) tolerância de ±2 p.p. com IC, dependência temporal e amostra insuficiente,
além de largura e pinball; (6) coerência e cruzamento; (7) cobertura marginal × toque individual, atingir × ultrapassar, empates,
validação por regime e cobertura conjunta; (8) contrato temporal da abertura; (9) convenção de custos e teste numérico; (10) "sem direção
definida" como regra de apresentação; (11) revisão visual com dados sintéticos e commit antes dos experimentos.

## Progresso da implementação (sem experimentos)

- **2026-12-07, item 1 da seção 11:** `research/e4.py` com rótulos `u`, `d`, `r` (erro em vez de correção para OHLC incoerente),
  features BASE alinhadas em `T` (só `close_time < T`), janela elegível `[2022-01-05, 2025-11-30T23:30]` e carregamento só pela
  partição autorizada. `tests/test_e4.py` (11 testes, dados sintéticos): constantes do contrato, fórmulas e restrições físicas,
  massa em `u = 0`, candle inválido sem rótulo, vazamento (alterar o candle `t`, ou `t` e todos os seguintes, não muda as
  features de `T`), controle positivo (alterar `t−1` muda), fronteira e recusa do carregador. **Nenhum dado real foi lido.**
- **Antes disso (mesmo dia):** o bloqueio da seção 0 foi aplicado também ao app existente (API, CLI e interface; ver `docs/API.md`).

## Resultados

*(vazio: nada executado)*

## Desvios

### D1 — Exibição ao vivo liberada durante o bloqueio (2026-12-07, decisão do usuário)

- **O que mudou:** o usuário decidiu liberar o **gráfico ao vivo** (Binance) e a **previsão ao vivo do modelo direcional existente**
  ("Prever agora" e "Atualizar selecionados"), dentro do período de 2025-12-01 a 2026-12-31. Isso contraria a seção 0 ("não será
  flexibilizada"); a decisão posterior do usuário prevalece e fica registrada aqui. Implementação: `LIVE_DISPLAY_RELEASED` em
  `btcquant/blocked.py` e `frontend/src/lib/blocked.ts`.
- **O que continua bloqueado:** qualquer uso do período no E4 (treino, calibração, normalização, seleção, avaliação, retreino); relatórios
  do E1/E2; paper trading (registraria e avaliaria operações no período); `fetch`, `quality`, `experiment`, `train` e `paper` na CLI.
  O código do E4 continua lendo só a partição autorizada.
- **Consequência:** o usuário passa a ver preços e previsões do período reservado. Ele deixa de ser um teste "nunca visto" para quem decide.
  A avaliação única do E4 nesse período (seção 0) vira **confirmação com ressalva** e será reportada assim. **[decisão pendente]** designar
  um período de confirmação limpo, por exemplo a partir de 2027-01-01, antes de qualquer avaliação.
- O modelo usado no "Prever agora" (`logistic_15m_h1_20261207T034202Z`) foi treinado até 2026-12-07 e não tem vantagem líquida demonstrada
  (E1/E3). A interface mantém esse aviso.

### D2 — Estimativa empírica B1b exibida antes do E4 (2026-12-07, decisão do usuário)

- **O que mudou:** a pedido do usuário ("libera isso aqui"), o painel de extremos em "Modelo disponível" passou a exibir ao vivo o baseline
  **B1b**: quantis 10/50/90% de `u`, `d` e `r` nos 672 candles de 15m **fechados** anteriores ao candle atual, multiplicados pela abertura
  observada (`frontend/src/lib/extremesBaseline.ts`). Isso contraria a seção 8, que só permitia exibir uma configuração depois de passar na
  calibração (7.1). Nenhum parâmetro é ajustado. Os dados de entrada vêm da Binance ao vivo, sob o desvio D1.
- **Rotulagem obrigatória na interface:** "estimativa empírica não validada", "não é o modelo do E4" e "cobertura ainda não testada".
- **Efeito no experimento:** nenhum. Não é avaliação nem seleção. Nada é registrado, e o E4 continua lendo só a partição autorizada.
  O contador K não muda, porque B1b já está no manifesto. Quando o E4 rodar, a seção 8 decide o que substitui esta estimativa,
  inclusive se B1b fica reprovada na calibração.
- **Bloqueado em 2026-12-08 (decisão do usuário).** Verificação feita pelo código e pelos metadados, sem consultar preços de novo:
  `ExtremesPanel` chamava `fetchKlines("15m", {limit: 700})`, ou seja, os ~7 dias anteriores ao candle atual, **todos dentro do
  período reservado**. A verificação manual de 2026-12-07, registrada na conversa, exibiu os quantis do candle 2026-12-08T00:30Z.
  **Confirmado.** O caminho ao vivo foi removido da interface, que agora mostra "Previsão indisponível: fonte de dados bloqueada pelo
  protocolo de pesquisa". A função pura (`lib/extremesBaseline.ts`) e os testes continuam. O motor de paper trading usa uma versão em
  Python da mesma estimativa, só com dados sintéticos ou com a partição autorizada. Este registro do D2 fica preservado.
- **Exposição já ocorrida (não reversível):** quantis de máxima, mínima e fechamento de 2026-12-01 → 2026-12-08, e uma previsão do
  modelo direcional (2026-12-07 16:45Z). Isso se soma à exposição do D1. A avaliação do E4 no período reservado continua como
  "confirmação com ressalva". **[decisão pendente]** período de confirmação limpo a partir de 2027-01-01.

### D3 — Bloqueio retirado do app (2026-12-08, decisão do usuário)

- **O que mudou:** o usuário decidiu não manter o bloqueio de 2025-12-01 a 2026-12-31 no aplicativo: "Tira a restrição de dados.
  Não mantenha o bloqueio". Com `BLOCK_LIFTED = True` (`btcquant/blocked.py`, `frontend/src/lib/blocked.ts`), voltam a funcionar
  sem restrição: gráfico e previsões ao vivo, relatórios E1/E2, ledger e comandos da CLI, o modo prospectivo do paper trading
  (ainda com ativação explícita) e a **simulação manual de entrada** (`docs/PAPER_TRADING.md`). A regra original continua no código,
  coberta por testes com `lifted=False`.
- **O que NÃO muda (protocolo do E4):** o E4 continua lendo **só** a partição autorizada (`data/dev`, fechamento < 2025-12-01), porque
  é assim que o carregador está construído e foi pré-registrado. Nenhum treino, calibração ou seleção do E4 usa dados do período.
- **Consequência:** o período 2025-12-01 → 2026-12-31 fica plenamente "visto" pelo usuário no dia a dia. Uma avaliação do E4 nele não é
  confirmação independente e será reportada assim. A recomendação de um período de confirmação limpo (decidido antes de olhar) continua
  **[decisão pendente]**.

### D4 — Período reservado revogado; passa a integrar o desenvolvimento (2026-12-08, decisão do usuário)

- "A restrição anterior ao período de dezembro de 2025 a dezembro de 2026 foi revogada por mim. Pode usar os dados históricos e atuais
  disponíveis, documentando que esse período agora integra o desenvolvimento."
- **Efeito no E4:** o período deixa de ser holdout. O protocolo de dados do E4 (treino, calibração e teste em `[2022-01-05, 2025-12-01)`)
  **não é alterado retroativamente**. Estender o E4 até 2026 exigiria uma nova versão do pré-registro, com os meses e o K recontados,
  antes da execução. A confirmação do E4 passa a ser **prospectiva**: dados posteriores ao commit que congelar a configuração.
- **Novos experimentos** (como o E6, `docs/PREREG_E6_5M.md`) podem usar dados até o presente, com o período inteiro tratado como desenvolvimento.

## Histórico

- **v1 (2026-12-07, não commitada):** primeira versão do plano. Problemas apontados pelo usuário e corrigidos na v2: permitia exibir
  previsões ao vivo no período bloqueado; afirmava que os extremos "devem ser bem previsíveis"; não definia datas exatas nem bloco de
  seleção (a escolha da interface usava o próprio teste); não definia métrica primária nem família de testes; tratava cobertura
  marginal como probabilidade de toque; supunha previsão e execução na abertura.
