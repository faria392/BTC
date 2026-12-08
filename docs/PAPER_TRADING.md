# Paper trading com dinheiro fictício

Implementado em 2026-12-08: `backend/src/btcquant/papersim/`, `backend/src/btcquant/api/sim.py`, `frontend/src/pages/PaperSim.tsx`.
Serve para **validar o funcionamento do sistema**. Não demonstra que exista uma estratégia lucrativa. Não envia ordens reais e não
pede credenciais.

## Modos

| Modo | Dados | Estado |
|---|---|---|
| **Sintético** | Passeio aleatório gerado por semente (σ ≈ 0,25% por candle), datas fictícias a partir de 2000-01-01 | Disponível |
| **Replay histórico** | Partição autorizada `data/dev` (candles de 15m fechados antes de 01/12/2025) | Disponível |
| **Prospectivo** | Binance spot, candles fechados recentes | Exige `BTCQ_PAPER_PROSPECTIVE=1` (o bloqueio de datas foi retirado pelo desvio D3) |

O prospectivo pede candles com `startTime = 2027-01-01` na origem e recusa qualquer linha anterior. O histórico de aquecimento
(672 candles) também precisa ser posterior ao bloqueio, então as primeiras decisões úteis só saem por volta de 08/01/2027. O ledger
prospectivo antigo (`paper.sqlite3`, `/api/paper/*`) continua bloqueado e vazio: ele dependia de um modelo treinado com dados reservados.

## Regras de execução (`papersim-engine-v1`)

- Spot **long/flat**, sem alavancagem, uma posição por vez. O valor por operação precisa caber no caixa; se não couber, a decisão é
  "sem operação: saldo insuficiente". A posição **não** é reduzida para caber.
- Cada passo processa um candle de 15m `i`. A previsão e a política usam só candles anteriores a `i`.
- **Entrada:** abertura de `i` × (1 + s). A taxa `f` sai do valor investido: `qtd = valor·(1−f)/preço`.
- **Saída:** abertura do candle `entrada + holding` × (1 − s); recebido = `qtd·preço·(1−f)`. Se esse candle for inválido, a saída fica
  para o próximo válido. Encerrar a sessão vende no fechamento do último candle processado, com o mesmo custo.
- `s` = slippage + meio spread por lado (padrão 1,5 bps); `f` = taxa por lado (padrão 10 bps). Com esses valores, a ida e volta custa
  ≈ 23 bps, igual ao E3. A abertura só é conhecida depois do primeiro negócio, e `s` também representa essa latência.
- Marcação no fechamento. O resultado não realizado não desconta a taxa de saída.

## Previsão e políticas

- **Previsão registrada:** estimativa histórica B1b (`b1b-empirico-v1`): quantis 10/50/90% de máxima, mínima e fechamento em relação
  à abertura, nos 672 candles anteriores. `validated: false`. Não é um modelo treinado.
- **Gate de evidência (`evidence-gate-v1`, padrão em todos os modos):** só compra com previsão validada. Como nenhuma está validada, toda
  decisão é **"sem operação"**, com o motivo. Isso é o resultado correto, não uma falha. Os critérios não são relaxados para gerar atividade.
- **Teste do motor (`engine-test-v1`, só no sintético):** compra mecânica sempre que está sem posição, para exercitar execução, custos,
  saldo e drawdown. Não é estratégia. A API recusa esta política no replay e no prospectivo.
- Os perfis Conservador, Equilibrado e Agressivo continuam **experimentais, com avaliação pendente**, e não são aplicados.

## Registro e auditoria

Banco `data/papersim.sqlite3`, separado do ledger antigo. Cada decisão grava o horário do candle, o horário do registro, a origem
dos dados, as versões da previsão e da política, a previsão completa e o motivo. O resultado observado (máxima, mínima e fechamento do
candle) vai para uma tabela à parte, e a previsão original não muda. Decisões, previsões, execuções, resultados e patrimônio são
**somente inserção**: triggers impedem UPDATE e DELETE.

**Sem duplicatas:** cada passo roda numa transação. `advance` exige o cursor esperado, então um pedido repetido (atualizar a página,
reenviar ou reiniciar o serviço) não aplica nada, e há chave única por (sessão, candle, tipo). O estado sobrevive ao reinício do backend.

## Limitações (por que isto não é evidência de rentabilidade)

1. No sintético, os preços são inventados. No replay, o período já foi usado em E1, E3 e no desenvolvimento.
2. O teste do motor é mecânico. O gate de evidência não opera. Nenhuma política foi validada.
3. Execução idealizada: preenchimento total na abertura com slippage fixo, sem livro de ofertas nem impacto de mercado.
4. Os custos são suposições (10 + 1,5 bps por lado), não tarifas medidas. Binance spot ≠ CFD da Mitrade.
5. Não houve pré-registro, nem orçamento de tentativas, nem correção para múltiplos testes. Qualquer resultado é descritivo.

## API

`GET /api/sim/config` · `GET|POST /api/sim/sessions` · `GET /api/sim/sessions/{id}` ·
`POST /api/sim/sessions/{id}/advance {expected_cursor, steps}` · `POST /api/sim/sessions/{id}/status {action: start|pause|close}` ·
`GET /api/sim/sessions/{id}/decisions?limit&offset&only_rejected`. Os POSTs exigem o cabeçalho `X-BQL-Client: 1`.

## Simulação manual de entrada (`manual-entry-v2`)

**v2 (2026-12-08):** o timeframe-base vem da previsão (**5m** ou **15m**, horizonte de 1 candle) e é escolhido no seletor da interface.
O candle-alvo e o fechamento seguem esse timeframe, e as estatísticas de 5m e 15m ficam separadas (`GET /api/manual/entries?interval=5m`).
Cada entrada grava o escopo "restante do candle em andamento": a previsão é a da abertura e não vale para o próximo candle completo,
que só é previsto na abertura dele. Bancos da v1 são migrados com `interval = 15m`. Um modelo de 5m só aparece depois de treinado
com candles nativos de 5m (plano em `docs/PREREG_E6_5M.md`); o de 15m nunca o substitui.


Fluxo: **Prever agora** → **Simular entrada** → resultado automático no fechamento do candle. Não pede capital, quantidade nem dados pessoais.

- Toda previsão servida por `/api/predict/latest` é guardada (somente inserção) e recebe um `prediction_id`. A previsão é feita na
  **abertura do candle**, com candles já fechados, e não é refeita para o tempo restante.
- **Entrada:** o primeiro negócio da Binance (`aggTrades`) com horário igual ou posterior ao clique, pelo relógio do servidor da Binance.
  Grava preço, horário, candle-alvo, encerramento e uma cópia da previsão, incluindo a decisão original do modelo (por exemplo, "não operar").
- **Saída:** o fechamento do candle de 15m em que a entrada ocorreu, que é uma aproximação de execução. Entrar às 14:07 num candle que fecha
  às 14:15 dá 8 minutos de simulação, e só conta o movimento depois da entrada. O resultado só é calculado quando o candle fechado estiver
  disponível; até lá aparece "aguardando dados", e nada é inventado.
- **Compra spot, sem alavancagem.** Uma previsão de alta vira compra simulada, com retorno bruto, custos e líquido. Uma previsão de baixa vira
  **acompanhamento**: conta o acerto da direção, sem resultado financeiro (não existe venda a descoberto).
- **Custos:** a mesma convenção do motor, com taxa de 10 bps e slippage de 1,5 bps por lado, multiplicativos (≈ 0,23% ida e volta).
- **Direção:** alta se saída > entrada, baixa se saída < entrada, empate se forem iguais. O acerto da direção é separado do líquido positivo.
- **Resumo:** encerradas e pendentes; acertos, erros e empates; taxa de acerto = acertos ÷ (acertos + erros), sem os empates; retorno líquido
  médio = média simples por compra encerrada. Não é a rentabilidade de uma carteira.
- **Sem duplicatas:** uma simulação por previsão (chave única). Clicar de novo devolve a mesma. O histórico fica em `data/manual_sim.sqlite3`
  e sobrevive a atualizar a página ou reiniciar o serviço.
- Rotas: `POST /api/manual/entries {prediction_id}` (cabeçalho `X-BQL-Client: 1`) e `GET /api/manual/entries`, que fecha as pendentes
  vencidas antes de listar.

