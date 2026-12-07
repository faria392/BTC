# Roadmap

Princípio: cada fase só começa depois que a anterior produzir **evidência**. Nada é adicionado só para
parecer sofisticado. Status: ✅ feito e testado · 🟡 parcial · ⬜ pendente.

## Fase 1: fundação confiável (v0.6) ✅

- ✅ Auditoria da v5 (`docs/AUDIT.md`)
- ✅ Coleta paginada + qualidade + Parquet com proveniência
- ✅ Features causais, multi-timeframe sem look-ahead (testado)
- ✅ Walk-forward com purge, holdout protegido, baselines, controles negativo/positivo
- ✅ Backtest com custos, compra e venda, stops conservadores, limites de risco
- ✅ Métricas com IC e correção para múltiplos testes
- ✅ Ledger de paper trading imutável + executor
- ✅ API + frontend (Mercado ao vivo, Dashboard, ML, Backtesting, Paper, Dados, Performance)
- ✅ Primeiro experimento real em 3 horizontes (`docs/EXPERIMENTS.md`)

## Fase 2: o sinal pode sobreviver aos custos? (próxima)

A evidência atual: há sinal direcional fraco (AUC ≈ 0,55), mas ~1–4 bps por trade contra 10–23 bps de
custo. As frentes abaixo atacam **essa** lacuna, em ordem de custo/benefício:

1. ⬜ **Medir o custo real do CFD na Mitrade** (spread por horário, financiamento overnight). Sem isso,
   qualquer conclusão sobre o instrumento operado é especulação. *Tarefa sua*: registrar cotações bid/ask ao longo de alguns dias.
2. ⬜ **Seleção de operações por magnitude**: operar só quando |μ| ≫ custo, com limiares definidos no
   treino (validação aninhada) e nunca no teste. Regressão quantílica (LightGBM `objective=quantile`) para intervalos de previsão e uma regra baseada no quantil.
3. ⬜ **Horizontes maiores e timeframes 1h/4h como base**: o movimento cresce com √h e o custo é fixo.
4. ⬜ **Calibração** (Platt/isotônica em bloco temporal separado) e reavaliação do ECE.
5. ⬜ **Ablação formal** com teste de estabilidade por fold; seleção de features dentro do treino.
6. ⬜ **Optuna com validação aninhada** (busca só nos folds de treino internos), número de tentativas registrado para o controle de múltiplos testes.
7. ⬜ **Deflated Sharpe Ratio** e Probability of Backtest Overfitting (CSCV).
8. ⬜ Dados de **1m** para resolver a ordem intrabarra de stop/alvo.
9. ⬜ Executar o **paper trading** continuamente por ≥ 4–8 semanas com a configuração congelada.

**Critério de saída:** uma configuração com expectância líquida > 0 e IC95% acima de zero no walk-forward,
estável em ≥ 4 de 5 folds e confirmada **uma vez** no holdout. Se nenhuma passar, documentar o resultado negativo e as causas.

## Fase 3: novas fontes de informação (só se a fase 2 mostrar que o gargalo é sinal, não custo)

- ⬜ Funding rate e open interest (Binance Futures, públicos): hipótese de posicionamento alavancado.
- ⬜ Desequilíbrio do livro de ofertas (requer coleta própria contínua; não há histórico gratuito).
- ⬜ Coinbase como segunda fonte de preço (prêmio Coinbase, divergência entre exchanges).
- ⬜ Detecção de regime (volatilidade/tendência) como feature e como filtro de operação.
- ⬜ SHAP para explicar previsões individuais na interface.

## Fase 4: operação de pesquisa contínua

- ⬜ Monitor de drift (AUC/IC em janela móvel do paper vs. IC do backtest) com suspensão automática.
- ⬜ Painel de gestão de risco configurável.
- ⬜ Retreino agendado com versionamento e comparação campeão/desafiante.
- ⬜ MLflow, se o número de experimentos justificar.
- ⬜ PostgreSQL, se houver múltiplos processos escrevendo.

## Fora de escopo, por decisão

- Execução de ordens reais e alavancagem.
- Redes neurais profundas antes de existir edge líquido com modelos simples.
