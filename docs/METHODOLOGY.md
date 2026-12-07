# Metodologia de pesquisa

## Pergunta

> Existe, nos dados de BTC/USDT, uma vantagem estatística **líquida de custos** que seja estável ao longo do
> tempo e que se confirme em dados que ainda não existiam quando o modelo foi definido?

A hipótese nula padrão é **não**. O sistema é desenhado para que "não operar" seja o resultado normal.

## Dados

- Binance spot BTC/USDT, candles fechados, 5 anos (dez/2021 → dez/2026): bear market de 2022, recuperação em 2023, ciclo de alta em 2024–2025 e 2026.
- Qualidade verificada (`btcquant quality`): 175.196 candles de 15m, 1 lacuna (24/03/2023, 5 candles, interrupção da Binance), 0 duplicatas, 0 OHLC inconsistente.
- **Instrumento diferente do operado**: o CFD da Mitrade tem preço próprio, spread variável e
  financiamento overnight. Resultados aqui são, no máximo, um limite superior otimista para o CFD.

## Protocolo de validação

1. **Holdout final** (últimos 20%, ~dez/2025 → dez/2026): não é usado em nenhuma decisão. Só é avaliado com
   `--evaluate-holdout`, e o relatório registra `holdout_evaluated: true`. Use uma única vez, com a configuração congelada.
2. **Walk-forward expansivo** nos 80% iniciais: 40% para o primeiro treino e 5 folds de teste contíguos (~jul/2023 → dez/2025, ~84 mil previsões).
3. **Purge** baseado em tempo: um exemplo de treino só entra se o rótulo dele terminou antes da decisão do
   primeiro exemplo de teste (`open_time_i ≤ open_time_s − h·intervalo`). **Embargo** opcional.
4. **Hiperparâmetros fixados a priori** (forte regularização; ver `models/registry.py`). Nenhum ajuste olhando o teste.
5. **Baselines obrigatórios**: frequência histórica (`base_rate`) e momentum condicional. Um modelo que não os supera não tem valor.
6. **Controles automatizados**: passeio aleatório não pode produzir significância (controle negativo) e um sinal plantado precisa ser detectado (controle positivo).

## Métricas e incerteza

- ML: AUC (IC95% por bootstrap em blocos), Brier vs. Brier da frequência base, log loss, ECE e
  diagrama de confiabilidade, acurácia balanceada, F1, matriz de confusão; regressão: IC de Spearman (IC95%), R² fora da amostra contra previsão zero, MAE.
- Financeiras: retorno líquido, Sharpe (IC95%), Sortino, drawdown máximo, expectância líquida por trade (IC95%), acerto, payoff, profit factor, exposição, retorno por fold e por mês, por regime de volatilidade.
- **Significância**: p-valor unilateral por bootstrap em blocos circular (bloco ≈ n^(1/3)) para a
  expectância líquida > 0, com **correção de Bonferroni** pelo número de configurações testadas na execução.
  Bonferroni é conservador; o Deflated Sharpe Ratio entra no roadmap.
- **Múltiplos testes entre execuções**: cada execução é registrada em `docs/EXPERIMENTS.md`. O número total de configurações testadas deve ser considerado ao interpretar qualquer resultado positivo.

## Simulação de execução

- Decisão no fechamento de t, **entrada na abertura de t+1**: nunca no preço que gerou o sinal.
- Custos por lado: taxa + meio spread + slippage (perfis em `decision/engine.py`; o perfil de CFD é um **placeholder** a ser medido).
- Compra e venda, uma posição por vez, **sem alavancagem** (`position_fraction ≤ 1`).
- Sinal do mesmo lado no fim do horizonte **estende** a posição sem novo custo.
- Stop e alvo verificados com high/low; abertura além do stop executa na abertura (pior preço). Stop e alvo no mesmo candle contam como **stop** (conservador), e o número desses casos é reportado.
- Limite de perda diária e kill switch por drawdown disponíveis.

## Limitações conhecidas (v0.6)

- Probabilidades **não calibradas** em conjunto separado (calibração medida, não corrigida).
- Sem intervalo de previsão (regressão quantílica): fase 2.
- Ordem intrabarra de stop/alvo resolvida de forma conservadora, sem dados de 1m.
- Slippage fixo, sem modelo de impacto em função de volume/volatilidade.
- Financiamento overnight de CFD não modelado.
- O paper trading cobra custo a cada previsão não-flat. O backtest estende posições sem novo custo: o paper é mais conservador.
- Funding rate, open interest e livro de ofertas ainda não avaliados.
