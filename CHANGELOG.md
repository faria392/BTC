# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [0.6.0] — 2026-12-07

Reestruturação completa a partir da v5 (preservada em `legacy/v5/`). Ver `docs/AUDIT.md`.

### Corrigido (problemas críticos da v5)
- Gráfico ao vivo quebrado pela Lightweight Charts v5 carregada sem versão; erro exibido como falha de API (AUDIT C1).
- Média de backtest exibida como "Lucro esperado" da próxima entrada, em R$ sobre preços em USDT (C2).
- Seleção do "melhor modelo" no próprio período de teste; ausência de holdout e de correção para múltiplos testes (C3).
- Dois modelos diferentes com o nome "Logística" (C4).
- Diário prospectivo apagável, com perdas silenciosas e modelo trocado (C5).
- Troca de intervalo misturando séries (C6).
- Candle "fechado" decidido pelo relógio local; WebSocket sem reconexão; zoom perdido a cada mensagem; servidor aceitando POST de qualquer origem (A1–A3, A8).

### Adicionado
- Pacote `btcquant`: coleta paginada com retries e controle de peso, armazenamento Parquet com proveniência, relatório de qualidade.
- Features causais com timeframes 1h/4h por as-of join; ablação por grupo (`--drop-groups`).
- Walk-forward com purge temporal, embargo e holdout final protegido.
- Modelos com saída dupla (probabilidade + retorno esperado): baselines, logística/ridge, XGBoost, LightGBM.
- Motor de decisão separado (compra / venda / não operar) com custos explícitos.
- Backtest por eventos: compra e venda, stops conservadores, limite diário, kill switch, sem alavancagem.
- Métricas de ML e financeiras com IC por bootstrap em blocos e p-valor com Bonferroni.
- Paper trading com ledger SQLite append-only, cadeia de hashes e rejeição de previsões atrasadas.
- API FastAPI e CLI.
- Frontend React + TypeScript + Tailwind + Lightweight Charts 5.3.0: 9 páginas, horário de Brasília, etiquetas Observado/Previsão/Hipotético/Histórico.
- 35 testes automatizados (vazamento, purge, backtest, ledger, cliente Binance, controles negativo/positivo, API); CI no GitHub Actions.

### Corrigido durante o desenvolvimento
- Unidade de tempo do pandas 3 (µs vs ns) que anularia o purge do walk-forward e o filtro de candle em formação (ver AUDIT, seção final).
- Modelos não serializáveis (lambdas) e gravação não atômica de artefatos.
