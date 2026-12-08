# E6 — Timeframe-base de 5 minutos, horizonte de um candle: plano pré-registrado (v1)

**Status: PRÉ-REGISTRO. Nenhum modelo de 5m foi treinado e nenhuma métrica de 5m foi calculada.** Redigido em 2026-12-08.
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

## 5. Configurações (manifesto; K acumulado = 137 + 16 = **153**)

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

## 9. Dados coletados

Coleta em 2026-12-08. **Só metadados:** nenhuma estatística de retorno, volatilidade ou desempenho foi calculada.

| Intervalo | Candles | Período | Ausentes | Volume zero | Fechamento antecipado | Fingerprint | Baixado em |
|---|---|---|---|---|---|---|---|
| 5m | 525.872 | 2021-12-08T00:00Z → 2026-12-07T23:55Z | 16 em 1 lacuna(s): 2023-03-24T12:40Z (16) | 14 | 2 | `a10530d13e9981dd` | 2026-12-08T01:40:41Z |
| 15m | 175.291 | 2021-12-08T00:00Z → 2026-12-07T23:45Z | 5 em 1 lacuna(s): 2023-03-24T12:45Z (5) | 5 | 2 | `5777bab0c0a972fa` | 2026-12-08T01:41:54Z |

As duas séries são estruturalmente válidas: timestamps únicos e alinhados, OHLC coerente, sem NaN. Conferência da contagem de 5m:
525.872 + 16 ausentes = 525.888 = 1.826 dias × 288. Candles com volume zero ou fechamento antecipado são marcados como inválidos.

## Desvios

*(nenhum)*
