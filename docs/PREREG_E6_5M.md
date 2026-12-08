# E6 — Timeframe-base de 5 minutos, horizonte de um candle: plano pré-registrado (v2)

**Status: PRÉ-REGISTRO v2.** v1 aprovada pelo usuário em 2026-12-08 com 8 ajustes, incorporados na seção 10, que **prevalece** sobre
as seções 1–8 quando houver conflito. Nenhum modelo de 5m foi treinado e nenhuma métrica de desempenho foi calculada antes do commit desta v2.
A única etapa já feita é a coleta do snapshot (seção 2), cujo relatório traz só contagens, lacunas e fingerprint. Desvios
posteriores vão em "Desvios". Todos os resultados, inclusive negativos e inconclusivos, serão registrados aqui.

Numeração: o E5 continua reservado para "previsões atualizadas durante o candle" (pré-registro do E4, seção 2).

---

## 1. Pergunta e postura

Um modelo com base de **5m** e horizonte de **1 candle (5 min)** tem qualidade preditiva, calibração e resultado líquido de custos
melhores que os baselines e que a configuração equivalente de 15m? **Não se presume que 5m seja melhor por atualizar mais rápido.**
Os custos por operação são fixos (≈ 23 bps de ida e volta) e o movimento esperado em 5 min é menor que em 15 min (da ordem de
√(1/3) do de 15m sob passeio aleatório). Por isso, a hipótese nula econômica é a mais provável, e "inconclusivo" ou "negativo"
são desfechos válidos.

## 2. Dados (o período de dez/2025 a dez/2026 integra o desenvolvimento)

- **Revogação do período reservado (decisão do usuário, 2026-12-08):** "A restrição anterior ao período de dezembro de 2025 a dezembro
  de 2026 foi revogada por mim. Pode usar os dados históricos e atuais disponíveis." Para o E6, **todo o período até o corte é
  desenvolvimento**. Ele não serve como confirmação independente, porque o usuário já viu esses preços ao vivo (desvios D1 a D3 do E4).
- **Snapshot `e6`** (`btcquant snapshot --name e6 --interval 5m 15m --cutoff 2026-12-08T00:00:00Z`): candles **nativos** da Binance spot
  BTC/USDT, de 5m e de 15m, em `[2021-12-08, 2026-12-08)` UTC, com `endTime` limitado na origem. O arquivo nunca é sobrescrito e é
  lido por um carregador que recusa candles depois do corte. **Nenhum candle de 5m é reconstruído a partir de 15m.** O contexto de 1h e 4h é
  agregado do próprio 5m, só com blocos completos e disponível apenas no fechamento do bloco. Contagens e fingerprints vão na seção 9.
- Candle ausente, volume zero ou fechamento antecipado: inválido, sem rótulo. Janelas de feature que o cruzam ficam NaN.
- **Confirmação prospectiva:** os dados com `open_time ≥` data do commit que congelar a configuração (seção 7) são o único teste limpo.

## 3. Contrato de previsão e execução (pesquisa)

- Decisão no fechamento do candle `t` (instante `T`). As features usam só candles fechados até `T`, e o contexto de timeframe maior
  usa só blocos fechados até `T`.
- **Entrada** na abertura de `t+1` (latência zero, otimista); **saída** na abertura de `t+2`. Horizonte de 1 candle (5 min), holding fixo,
  spot long/flat, sem alavancagem e sem extensão. É o contrato de `features/build.py`, com `h=1`.
- Alvos: direção `r > 0` com `r = open[t+2]/open[t+1] − 1` (retorno simples); três classes e payoff como no E3. Máxima, mínima e
  fechamento do **próprio candle de 5m** `t+1`, nos termos do E4 (`u`, `d`, `r` em relação à abertura de `t+1`).
- **Custos:** 23 bps de ida e volta (primário), 33 bps (conservador) e 10 bps (secundário), como no E3.
- **Executabilidade (sensibilidades, não decidem):** entrada atrasada em 1 candle (abertura de `t+2`, saída na de `t+3`); slippage
  extra de +2 e +5 bps por lado; custo de equilíbrio com sinais congelados; giro; fração de candles com `|μ̂| >` custo.
- **Previsão na interface ≠ previsão do próximo candle completo.** Na interface, "Prever agora" devolve a previsão do candle em andamento,
  feita na abertura dele. Uma entrada manual cobre só o restante do candle. A pesquisa avalia o candle completo; a simulação manual é
  um registro à parte, que não entra nas métricas do E6.

## 4. Calendário (UTC, `[início, fim)`) e separação

Atualização mensal, idêntica para 5m e 15m. Para cada mês de teste `M` ∈ {2023-07, …, 2026-11} (41 meses):
- treino `[2021-12-08, M − 6 meses)`, expansivo;
- calibração `[M − 6, M − 3 meses)` (Platt e mapeamento de payoff);
- seleção da política `[M − 3 meses, M)` (escolha de `τ`, como no E3);
- teste `[M, M + 1 mês)`; o último mês termina em 2026-12-01.

Uma decisão `T` só entra num bloco `[a, b)` se `T ≥ a` e o fim do rótulo (`T + 2 candles`) for `≤ b − 1 candle`. Os parâmetros de cada mês
são ajustados só com blocos anteriores a `M`; **cada versão é avaliada apenas em observações posteriores ao seu treino**. Períodos de
relatório: P1 2023-07→2024-01, P2 →2024-07, P3 →2025-01, P4 →2025-07, P5 →2026-01, P6 →2026-12 (só agregações).
A tabela mês a mês será gerada por código e conferida por teste, como no E4.

## 5. Configurações (manifesto; K acumulado: ver seção 10.4 — **155** na v2)

| ID | Base | Modelo | Features | Papel |
|---|---|---|---|---|
| C01 | 5m | taxa-base | — | baseline |
| C02 | 5m | momentum (sinal do último retorno) | — | baseline |
| C03 | 5m | logística | BASE | |
| C04 | 5m | LightGBM | BASE | |
| C05 | 5m | logística | BASE + contexto 1h/4h fechado | |
| **C06** | 5m | **LightGBM** | BASE + contexto 1h/4h fechado | **candidata primária** |
| **C07** | 15m | **LightGBM** | BASE + contexto 1h/4h fechado | **referência primária** |
| C08 | 15m | taxa-base | — | baseline |
| C09–C16 | 5m | B0, B1a (288 candles = 24h), B1b (2016 = 7 dias), B2 (slot de 5m, 28 dias), B3, M1, M2, M2n | conforme o E4 | extremos de 5m |

- BASE = `base_features` + calendário, com janelas em candles de 5m: as mesmas janelas cobrem 1/3 do tempo de relógio do 15m. Isso é
  intencional (representação natural) e está declarado. Não há busca de features nem de hiperparâmetros: logística `C=0,05`; LightGBM
  com os parâmetros de `models/registry.py`.
- C09–C16 usam o protocolo do E4 (quantis, pós-processamento, conformal e critérios de cobertura), com janelas convertidas para 5m.
  Elas só rodam depois que o código do E4 estiver pronto (itens 2 a 5 do E4) e herdam qualquer correção dele.
- **Nenhum modelo de 15m é reutilizado como se fosse de 5m.** C07 é treinado com o snapshot de 15m.

## 6. Hipóteses e métricas

- **H1 — qualidade preditiva (5m):** AUC(C06) > 0,5 com limite inferior ajustado, e log loss calibrado de C06 < log loss de C01 (pareado).
- **H2 — econômica (5m):** retorno líquido diário médio da política de C06 > 0 a 23 bps (limite inferior ajustado). Expectativa: não passa.
- **H3 — 5m × 15m:** diferença pareada do retorno líquido diário, C06 − C07, > 0 nos mesmos dias. As AUCs **não** são comparadas
  entre timeframes, porque os alvos são diferentes.
- **H4 — contexto:** ΔAUC(C06 − C04) > 0, pareado nas mesmas decisões.
- **H5 — calibração (critério):** ECE ≤ 0,02 depois de Platt, no teste inteiro e em ≥ 5 de 6 períodos; inclinação de calibração entre 0,8 e 1,2.
- **H6 — extremos de 5m:** as hipóteses H1 e H3 do E4, aplicadas a C09–C16.

**Métricas reportadas:** AUC, log loss, Brier, ECE (bruto e calibrado), tabela por decis de `p̂`; expectância por operação com IC;
retorno diário; drawdown; giro; nº de operações; custo de equilíbrio; sensibilidades de execução; tudo por mês e por P1–P6.
**Inferência:** bootstrap circular em blocos de 7 dias (B = 19.999 para a economia e 9.999 para a previsão), p = (k+1)/(B+1),
Bonferroni **K = 153** para toda afirmação inferencial do E6. O poder será estimado só com o treino inicial (2021-12 → 2023-01) antes
da execução e registrado aqui.

## 7. Critérios de sucesso (fixados agora)

Aprovação econômica de C06 (todos os itens): H2 aprovado; H3 aprovado contra C07; líquido positivo em ≥ 4 de P1–P6, incluindo P6;
custo de equilíbrio > 33 bps; ≥ 300 operações; média ainda > 0 com a entrada atrasada em 1 candle **e** com +5 bps por lado.
Se aprovado, a configuração é congelada (commit) e passa por **confirmação prospectiva única** com ≥ 30 dias (≥ 8.640 decisões de 5m)
de dados posteriores ao commit, em paper trading. Sem aprovação, o E6 termina com o resultado documentado.

**Modelo de 5m na interface:** depois da execução, um modelo de exibição de 5m (C06 treinado até o corte) pode aparecer na interface
**sempre com "validação pendente"**, a menos que a aprovação e a confirmação prospectiva tenham passado. Os extremos de 5m seguem a
regra da seção 8 do E4.

## 8. Ordem de implementação (depois da aprovação deste plano)

1. Snapshot `e6` (**feito**, seção 9) e teste de que o carregador recusa candles depois do corte.
2. Generalizar o calendário mensal e a política do E3 para um passo de candle qualquer (5m ou 15m), com testes sintéticos
   (separação, causalidade do contexto 1h/4h, contrato de entrada e saída).
3. Manifesto `docs/E6_manifest.json` e registro de tentativas; o executor recusa configurações fora do manifesto.
4. Estimativa de poder com o treino inicial; **commit do manifesto antes da primeira execução**.
5. Execução de C01–C08; relatório. C09–C16 depois do E4.

## 10. Ajustes da v2 (pedido do usuário, 2026-12-08, antes da execução)

### 10.1 Prioridade: máxima, mínima e fechamento do candle de 5m, e probabilidade de atingir níveis

- A família **primária** passa a começar pelos extremos (H6). Alvos do candle `t+1`, relativos à sua abertura: `u = high/open − 1`,
  `d = low/open − 1`, `r = close/open − 1`, com quantis τ ∈ {0,05; 0,10; 0,25; 0,50; 0,75; 0,90; 0,95} e o pós-processamento do E4
  (seção 5.2 do E4: restrição física, reordenação, conformal no bloco de calibração e consistência entre alvos).
- **Probabilidade de atingir um nível** `L = O·(1 + x)`: `P̂(high ≥ L) = 1 − F̂_u(x)`, em que `F̂_u` interpola linearmente τ entre os
  7 quantis conformalizados. Fora de [q05, q95] a probabilidade é reportada como "< 5%" ou "> 95%", sem extrapolação. O mesmo vale para
  `P̂(low ≤ L)` com `F̂_d`. **Níveis fixos:** x ∈ {+10, +25, +50} bps (alta) e {−10, −25, −50} bps (baixa). "Atingir" = `high ≥ L` (empate
  conta). Métricas: Brier e tabela de confiabilidade (faixas de 10 p.p.) contra a probabilidade do baseline B3; só descritivas.
- **Ambos atingidos no mesmo candle:** frequência de `high ≥ O·(1+x)` e `low ≤ O·(1−x)` simultâneos. Para qualquer leitura de
  alvo/stop, vale a regra conservadora da `trader-timemachine` (10.6): **o stop conta primeiro**.
- Re-treino dos modelos de extremos (M1, M2, M2n e os `k_τ` de B3/B0): **trimestral** (janeiro, abril, julho, outubro), com **janela móvel
  de 12 meses** antes do bloco de calibração. O conformal é **mensal**, nos 3 meses anteriores ao mês de teste. Motivo: custo
  computacional (21 modelos por ajuste) e mudança do nível de volatilidade. Windows de features em tempo de relógio do E4:
  1h, 4h, 24h e 7 dias (12, 48, 288 e 2.016 candles de 5m); sazonal no mesmo slot de 5m nos 28 dias anteriores; σ̂ = EWMA com meia-vida de
  4h × fator sazonal.
- **M1** (quantílica linear) é ajustado por IRLS/MM (statsmodels indisponível), implementação própria testada contra um caso sintético.
- **Referência de 15m para extremos:** C17 = B3 (15m) e C18 = M2 (15m), mesmo protocolo e calendário, só para comparação.

### 10.2 Oportunidades condicionadas (análises fixadas agora; família F3)

Para C06 (5m), em todos os meses de teste, com custo de 23 bps e entrada imediata. **Oportunidade** = candle em que o payoff mapeado
`g(s) − c > 0` (política com τ = 0, sem seleção mensal). Estatística = retorno líquido médio por operação no estrato. **11 estratos, e só estes:**
- volatilidade `σ̂`: tercis com cortes do treino inicial (3);
- sessão UTC: [0, 8), [8, 16), [16, 24) h (3);
- margem prevista `g(s) − c`: (0, 5], (5, 20], > 20 bps (3);
- contexto 4h fechado: `4h_ema_9_21` > 0 ou ≤ 0 (2).

Também são reportados, **sem teste**: AUC e cobertura dos extremos por estrato, para 5m e 15m, e a fração de candles com `|r|` > custo por estrato.
Um estrato com resultado positivo **não aprova estratégia**: no máximo vira hipótese de um novo experimento pré-registrado com confirmação prospectiva.

### 10.3 Latência de entrada

| Variante | Entrada | Saída | Leitura |
|---|---|---|---|
| **Imediata (primária)** | abertura de `t+1` (= instante da previsão) | abertura de `t+2` | oportunidade prevista, latência zero (otimista) |
| Latência de 1 min e 2 min (5m); 1 min e 5 min (15m) | abertura do candle de **1m** em `T + L` | abertura de `t+2` | mesma oportunidade, só o restante do candle; usa o snapshot de 1m (`e6`, desde 2023-06-01) |
| Atraso de 1 candle | abertura de `t+2` | abertura de `t+3` | **outra oportunidade**: o sinal envelheceu um candle inteiro; reportada à parte |

Slippage extra de +2 e +5 bps por lado é aplicado à variante imediata. Tudo nesta tabela é descritivo, fora da inferência.

### 10.4 Correção de múltiplos testes (justificativa)

- **Configurações:** o E6 acrescenta 18 configurações (C01–C18) às 137 acumuladas: **K = 155**. Isso conta oportunidades de
  "achado" acumuladas no mesmo ativo e no mesmo período, não o número de testes desta execução.
- **F1, confirmatória (5 testes), Bonferroni com K = 155** (α unilateral = 0,05/155 ≈ 3,2·10⁻⁴), na ordem de prioridade:
  H6 (pinball média de M2 × B3, 5m), H1 (AUC e log loss de C06), H2 (retorno líquido diário de C06), H3 (C06 − C07 diário) e H6b
  (pinball de M2 × B3 no 15m, para a comparação entre timeframes). Usar K = 155, e não 5, é deliberadamente conservador: compensa a
  liberdade acumulada do projeto.
- **Custos:** só o custo primário (23 bps) entra em teste. 10 e 33 bps, slippage extra e latências são **sensibilidades descritivas**,
  sem p-valor, para não multiplicar os testes.
- **F2, secundária (Holm, FWER 5%):** H4 (contexto, ΔAUC C06 − C04); pinball M2 × B3 por alvo `u`, `d`, `r` no 5m; M2n × B3 e M1 × B3 no
  5m; total de 6. Nada em F2 aprova uma configuração.
- **F3, condicional (Holm, FWER 5%):** os 11 estratos de 10.2. Também se reporta se algum sobrevive a K = 155.
- **Comparações 5m × 15m:** só as de F1 são inferenciais. AUC, calibração, cobertura, custo de equilíbrio e estabilidade entre
  timeframes são descritivos, porque os alvos e os horizontes diferem.
- **Calibração (H5)** e cobertura são critérios de equivalência (IC dentro da tolerância), em interseção, sem correção.

### 10.5 Poder estatístico com dependência temporal (só o treino inicial, 2021-12-08 → 2023-01-01)

| | σ por candle (open→open) | \|r\| médio | P(\|r\| > 23 bps) | autocorr. r (lag 1) | autocorr. \|r\| (lag 1) | VIF da média (Bartlett, 1 dia) |
|---|---|---|---|---|---|---|
| 5m | 20,3 bps | 12,4 bps | 0,139 | −0,021 | 0,318 | 0,90 |
| 15m | 34,1 bps | 21,3 bps | 0,303 | 0,008 | 0,287 | 0,96 |

- O retorno quase não tem autocorrelação (VIF ≤ 1), mas o **módulo** tem (≈ 0,3): a volatilidade se agrupa. Operações selecionadas por um
  modelo tendem a se concentrar nos dias voláteis, então a unidade de inferência econômica é o **dia**, com bootstrap em blocos de 7 dias.
  O cálculo abaixo usa `max(VIF, 1)` e o σ do candle **incondicional**. Esse σ é um limite inferior, porque operações em regime volátil têm σ maior.
- MDE por operação, com z = 3,42 (α = 3,2·10⁻⁴ unilateral) e poder de 80%: `δ = 4,26·σ/√n`.
  5m: 2 bps exigem n ≈ 1.870 operações; 5 bps, ≈ 300. 15m: 2 bps exigem ≈ 5.280; 5 bps, ≈ 845.
- **Leitura antecipada:** o movimento médio do 5m (12 bps) é metade do custo (23 bps), e só 14% dos candles se movem mais que o custo. A
  política só opera quando `g(s) > c`. É provável que opere pouco ou nada, e então os testes econômicos ficam **degenerados ou
  inconclusivos**, como no E3. Esse resultado é aceito e será registrado assim.

### 10.6 Avaliação prospectiva (mínimos)

Uma configuração aprovada só é confirmada com **≥ 30 dias** de dados posteriores ao commit que a congelar **e**:
≥ 8.640 previsões direcionais (30 dias de 5m); ≥ **1.067** operações (taxa de acerto com IC95% de ±3 p.p.); e IC95% do retorno líquido médio
por operação com meia-largura ≤ 3 bps (n ≥ (1,96·σ/3)²·max(VIF, 1), com o σ das operações observado no E6).
Se esses números não forem atingidos em **180 dias**, o desfecho é "inconclusivo (amostra insuficiente)".

### 10.7 Referências complementares

- **`data-analysis-prompter`**: a skill **não está instalada** neste ambiente (não está em `~/.claude/skills` nem nos plugins). Não foi usada.
- **`Jakeschincariol/day-trader-skill`** (README e SKILL.md de entry, exit, timemachine e risk, lidos em 2026-12-08; código não auditado).
  Foco em ações americanas e breakouts, sem custos modelados. **Aproveitado:** a regra conservadora de ordem intrabarra ("um candle
  que toca os dois conta como stop"), o ponto de equilíbrio `1/(1+R)` para leituras de alvo/stop e a ideia de amostragem pelo mesmo
  horário (já presente no B2). **Não aproveitado:** envio de ordens (Alpaca), regras de breakout de abertura de pregão e simulações sem
  custos. O gate de risco (perda diária, operações por dia, duplicatas) fica como melhoria futura do paper trading.

### 10.8 Interface e estatísticas

- Modelos experimentais de 5m na interface: direção (C06, LightGBM com contexto 1h/4h) e extremos (M2 de 5m, com o conformal do último
  bloco), treinados com **todo** o snapshot até o corte. Sempre rotulados "experimental · validação pendente" e acompanhados das
  métricas do E6, mesmo que reprovados. Os níveis e probabilidades de toque usam a regra de 10.1.
- A simulação manual de entrada passa a separar as estatísticas por **timeframe, modelo e perfil de simulação**. O perfil é só um rótulo
  experimental e não altera a entrada. Acerto direcional e resultado líquido positivo são contados à parte.

## 9. Dados coletados

Coleta em 2026-12-08. **Só metadados:** nenhuma estatística de retorno, volatilidade ou desempenho foi calculada.

| Intervalo | Candles | Período | Ausentes | Volume zero | Fechamento antecipado | Fingerprint | Baixado em |
|---|---|---|---|---|---|---|---|
| 5m | 525.872 | 2021-12-08T00:00Z → 2026-12-07T23:55Z | 16 em 1 lacuna(s): 2023-03-24T12:40Z (16) | 14 | 2 | `a10530d13e9981dd` | 2026-12-08T01:40:41Z |
| 15m | 175.291 | 2021-12-08T00:00Z → 2026-12-07T23:45Z | 5 em 1 lacuna(s): 2023-03-24T12:45Z (5) | 5 | 2 | `5777bab0c0a972fa` | 2026-12-08T01:41:54Z |

As duas séries são estruturalmente válidas: timestamps únicos e alinhados, OHLC coerente, sem NaN. Conferência da contagem de 5m:
525.872 + 16 ausentes = 525.888 = 1.826 dias × 288. Candles com volume zero ou fechamento antecipado são marcados como inválidos.

## Resultados (execução `E6_6e4aee3`, 2026-12-08)

**Rastreabilidade:** pré-registro v2, manifesto (`sha256 41530878…`) e código commitados em `6e4aee3` **antes** da execução. As 18 configurações
rodaram sem falhas (`docs/E6_attempts.jsonl`). Os números estão em `docs/E6_results_summary.json`, e as previsões por linha em
`data/reports/E6/E6_6e4aee3/` (fora do git). Teste: 2023-07-01 → 2026-12-01, com 359.630 decisões de 5m e 119.822 de 15m em 1.249 dias.
Só a análise `post_hoc_top_bin` (marcada abaixo) não estava pré-registrada.

### Veredito por hipótese

| Hipótese | Resultado | Decisão |
|---|---|---|
| **H6 (F1)** — extremos de 5m, M2 (C15) × B3 (C13) | pinball 2,031 × 2,149 bps; skill **5,5%**; limite ajustado de Δ > 0 (p ≈ 1·10⁻⁴) | **Aprovada** (≥ 2% e significativa com K = 155) |
| **H6b (F1)** — extremos de 15m, C18 × C17 | pinball 3,574 × 3,718 bps; skill **3,9%**; p ≈ 1·10⁻⁴ | **Aprovada** |
| **H1 (F1)** — direção de 5m, C06 | AUC **0,526** (limite ajustado 0,524); log loss melhor que a taxa-base em 0,0009 nats (p ≈ 1·10⁻⁴) | **Aprovada** (sinal real, pequeno) |
| **H2 (F1)** — líquido diário de C06 a 23 bps | **0 operações** em 41 meses; a política ficou em caixa em todos os meses, mesmo a 10 bps | **Não aprovada (degenerada)** |
| **H3 (F1)** — C06 − C07 | as duas com 0 operações | **Não aprovada (degenerada)** |
| H4 (F2) — contexto 1h/4h, ΔAUC C06 − C04 | +0,00003 (p = 0,40) | Não significativa |
| H5 — calibração direcional de C06 | ECE 0,0065 (≤ 0,02; 5 de 6 períodos ≤ 0,02, P1 = 0,025); inclinação **0,71** | **Reprovada** (inclinação fora de [0,8; 1,2]) |
| F2 — pinball de C15 × C13 por alvo | `u` 7,2%, `d` 6,9%, `rc` 3,4% de skill; C16 × C13 5,3%; C14 × C13 0,5% | Todas passam Holm |
| F3 — 11 estratos de oportunidade | nenhuma oportunidade (`g − c > 0` nunca ocorreu) | **Amostra insuficiente em todos** |

### Calibração dos extremos (critério do E4, 7.1)

| Config | Critérios calibrados / inconclusivos / descalibrados (de 24) | Descalibrados | Intervalo de 80% (u / d / r) | Subgrupos descalibrados (int80) |
|---|---|---|---|---|
| C15 (M2, 5m) | 21 / 0 / **3** | q05 e q10 da máxima; q95 da mínima | 79,9% / 80,3% / 80,0% | **nenhum** (P1–P6, 10 decis de σ̂, 3 sessões) |
| C16 (M2n, 5m) | 21 / 0 / 3 | idem | 80,0% / 80,3% / 80,0% | — |
| C13 (B3, 5m) | 22 / 0 / 2 | q05 da máxima; q95 da mínima | 81,3% / 80,9% / 79,9% | 12 (cobertura de 74% a 90% conforme σ̂) |
| C18 (M2, 15m) | 23 / 0 / **1** | q05 da máxima | 79,6% / 79,8% / 79,8% | 1 (σ̂ decil 10, fechamento 76,7%) |
| C17 (B3, 15m) | **24** / 0 / 0 | — | 79,9% / 79,8% / 79,8% | 10 |

**Leitura:** os quantis que falham ficam colados na abertura (5–10% da máxima, 95% da mínima). É o efeito da massa em zero (máxima = abertura)
previsto no E4 (7.3). Pela regra fixada, **nenhum modelo de extremos está "validado"**: a calibração global exige os 24 critérios. C15 passa em
todas as outras exigências e é estável no tempo. Skill de C15 sobre B3 por período: P1 7,6%, P2 5,6%, P3 5,1%, P4 5,6%, P5 4,9%, P6 4,9%.

**Probabilidade de atingir níveis (C15, 5m; descritivo):**

| Nível | Prevista (média) | Observada | Brier C15 | Brier B3 |
|---|---|---|---|---|
| máxima ≥ +10 bps | 28,1% | 27,4% | 0,162 | 0,172 |
| máxima ≥ +25 bps | 7,1% | 6,2% | 0,049 | 0,053 |
| máxima ≥ +50 bps | 3,0% | **1,1%** | 0,010 | 0,011 |
| mínima ≤ −10 bps | 28,4% | 27,7% | 0,163 | 0,172 |

Em ±50 bps a probabilidade é superestimada porque a interpolação fixa as caudas em 2,5%. **Os dois níveis de ±10 bps são tocados no
mesmo candle em 5,4%** dos candles de 5m (19,0% no 15m), e a ordem é desconhecida com dados de 5m.

### Direção e economia

| | AUC | log loss | ECE | Inclinação | Operações (10/23/33 bps) |
|---|---|---|---|---|---|
| C01 taxa-base 5m | 0,499 | 0,69318 | 0,002 | — | 0/0/0 |
| C02 momentum 5m | 0,489 | — | — | — | 0/0/0 |
| C03 logística 5m | 0,523 | 0,69259 | 0,007 | 0,67 | 0/0/0 |
| C04 LightGBM 5m | 0,526 | 0,69229 | 0,006 | 0,72 | 0/0/0 |
| C05 logística 5m + ctx | 0,523 | 0,69257 | 0,006 | 0,68 | 0/0/0 |
| **C06 LightGBM 5m + ctx** | **0,526** | 0,69229 | 0,007 | 0,71 | 0/0/0 |
| **C07 LightGBM 15m + ctx** | **0,546** | 0,69006 | 0,006 | 0,84 | 0/0/0 |
| C08 taxa-base 15m | 0,502 | 0,69320 | 0,003 | — | 0/0/0 |

AUC de C06 por período: 0,526 / 0,533 / 0,521 / 0,524 / 0,524 / 0,529. AUC de C07: 0,552 / 0,561 / 0,547 / 0,538 / 0,541 / 0,540, um pouco em queda.

**Pós-hoc, descritivo (não pré-registrado; acrescentado porque não houve nenhuma operação):** compra sempre que o escore cai na faixa mais
alta do mapeamento de payoff (≈ 10% dos candles):

| | Bruto médio | Acerto direcional | Líquido a 23 bps | Líquido a 10 bps | Bruto com latência de 1 min | Atraso de 1 candle (outra oportunidade) |
|---|---|---|---|---|---|---|
| 5m (C06) | **+0,13 bps** | 52,5% | −22,8 bps | −9,9 bps | −0,03 bps (2 min: −0,07) | +0,26 bps |
| 15m (C07) | **+0,82 bps** | 55,5% | −22,2 bps | −9,2 bps | +0,40 bps (5 min: +0,35) | +0,32 bps |

O custo de equilíbrio com sinais congelados é ≈ 0,13 bps (5m) e ≈ 0,82 bps (15m) de ida e volta. Isso fica duas ordens de grandeza
abaixo de qualquer custo realista. Acertar a direção em 52–56% das vezes não gera resultado líquido.

### Comparação 5m × 15m (resumo)

| Dimensão | 5m | 15m |
|---|---|---|
| Previsão direcional | AUC 0,526, estável | AUC 0,546, melhor, levemente decrescente |
| Calibração direcional | ECE 0,007, inclinação 0,71 (reprovada) | ECE 0,006, inclinação 0,84 (dentro) |
| Extremos (skill vs B3) | **5,5%**, estável de 4,9% a 7,6% por período | 3,9%, de 3,3% a 5,3% |
| Calibração dos extremos | 21/24; nenhum subgrupo descalibrado | 23/24; 1 subgrupo descalibrado |
| Rentabilidade líquida | nenhuma operação; melhor faixa −22,8 bps | nenhuma operação; melhor faixa −22,2 bps |
| Custos | movimento médio de 12 bps < custo de 23 bps; 14% dos candles passam o custo | movimento médio de 21 bps; 30% passam |
| Latência | 1–2 min eliminam o bruto | 1–5 min reduzem o bruto pela metade |

### Decisões

1. **Nenhuma configuração aprovada economicamente.** Não há configuração para confirmação prospectiva econômica.
2. Os modelos de exibição de 5m (direção C06 e extremos M2) ficam **congelados como "E6-congelado"** (`docs/E6_frozen_models.json`), só para
   acompanhamento prospectivo, sempre como **experimentais e não validados**.
3. A correção da calibração perto da abertura e o comportamento intrabarra ficam para o **E7**, com versões independentes. Os critérios
   do E6 **não** são alterados retroativamente.

## Desvios

- **E6-D1 (2026-12-08, só registro de saída):** depois do commit `6e4aee3` e antes de executar C01–C08, a coluna `4h_ema_9_21` foi
  incluída na saída gravada da direção. Ela é necessária para o estrato "contexto 4h" da F3 (10.2). Nenhum modelo, regra, alvo ou
  estatística muda; a execução usa o mesmo `run_id` (`E6_6e4aee3`).
- **E6-D2 (2026-12-08, snapshot de 1m):** a latência de 1–2 min (10.3) usa o snapshot `e6/1m` (2023-06-01 → 2026-12-08, 1.851.840 candles,
  sem lacunas, fingerprint `55d242336892ec3e`), baixado depois da v1, como previsto na v2.
