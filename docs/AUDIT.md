# Auditoria técnica e quantitativa — Bitcoin Quant Lab 5.0

Escopo: todos os arquivos recebidos (preservados sem alteração em [`legacy/v5/`](../legacy/v5/)):
`index.html` (587 linhas: HTML + CSS + JS inline), `server.py` (80 linhas), `README.txt`,
`requirements.txt`, `INICIAR_WINDOWS.bat`. Referências no formato `arquivo:linha`.

Data da auditoria: 2026-12-07.

Classificação:

| Nível | Significado |
|---|---|
| **CRÍTICO** | Quebra a funcionalidade ou produz conclusões enganosas sobre lucro/risco |
| **ALTO** | Compromete a confiabilidade dos dados, da validação ou a segurança |
| **MÉDIO** | Inconsistência ou defeito com impacto limitado |
| **BAIXO** | Qualidade de código, manutenção e documentação |

---

## Resumo

A v5 **não pode ser usada para concluir nada sobre lucratividade**. Os cinco motivos principais:

1. O gráfico ao vivo está quebrado pela versão atual da biblioteca, que é carregada sem versão fixada. O erro aparece ao usuário como "falha de API/CORS" (C1).
2. Uma média histórica de backtest é exibida como "Lucro esperado" da próxima entrada, em R$, sobre preços em USDT (C2).
3. O "melhor modelo" é escolhido pelo retorno no mesmo período em que é avaliado (C3).
4. Dois modelos diferentes compartilham o nome "Logística" e se sobrescrevem (C4).
5. O diário prospectivo pode ser apagado, perde previsões silenciosamente e registra um modelo diferente do exibido (C5).

Além disso, ~1000 candles (10 dias em 15m) não têm poder estatístico para distinguir os modelos (A4).

---

## CRÍTICO

### C1. Gráfico quebrado; o erro é atribuído à API
- `index.html:7` carrega `https://unpkg.com/lightweight-charts/...` **sem versão**. Em 2026-12-07 esse
  endereço resolve para **5.3.0** (verificado: redireciona para `lightweight-charts@5.3.0`).
- A v5 da biblioteca removeu `addCandlestickSeries`/`addHistogramSeries` (agora `addSeries(CandlestickSeries)`).
  Verificado no bundle: a string `addCandlestickSeries` não existe.
- `index.html:439` lança `TypeError` em `initChart()`, chamado por `updateMarketChart()` (`:457`) dentro
  de `refresh()` (`:472`). O `catch` do botão Conectar (`:497`) mostra *"Não foi possível acessar a API…
  CORS"*. O diagnóstico está errado e o WebSocket (`:480`) nunca é aberto.
- Mesmo depois de corrigido, `state.chart` já foi atribuído (`:433`) e `state.candleSeries` ficou indefinido, então todas as atualizações seguintes falham.
- Risco adicional: script de terceiros sem versão e sem SRI executa com acesso total à página.

**Correção (v0.6):** `lightweight-charts@5.3.0` instalado via npm com versão exata e empacotado no build, usando a API v5.

### C2. Média histórica apresentada como previsão de lucro
- `index.html:242` ("Lucro esperado" no topo) e `:402-403` exibem `expected_net_trade`, **a média de
  retorno por trade no backtest**, como lucro esperado da próxima entrada.
- `:403` converte o valor para R$ (`fmtMoney`, `:225`, `currency:'BRL'`), embora os preços e retornos sejam
  BTC/USDT, sem câmbio.
- O texto pequeno em `:410` admite que é média histórica, mas a interface principal diz o contrário.

**Correção:** o motor de decisão calcula retorno líquido esperado = previsão do modelo − custo. A interface
rotula cada número como *Observado / Previsão / Hipotético / Histórico*, e as estatísticas de backtest ficam só nas páginas de pesquisa.

### C3. Viés de seleção de modelo e *data snooping*
- `server.py:61` escolhe `best_model` pelo **maior retorno líquido no mesmo período de teste** que reporta.
- `index.html:521` troca o modelo principal automaticamente para esse "melhor", e `:242` exibe o desempenho dele, otimista por construção.
- Limiar (`:152`) e custo (`:155`) são ajustáveis e podem ser reotimizados contra os mesmos dados indefinidamente.
  Não existe período final intocado nem correção para múltiplos testes.

**Correção:** holdout final isolado (só avaliado com `--evaluate-holdout`, e o relatório registra o uso), sem
seleção automática, p-valor por bootstrap em blocos com correção de Bonferroni pelo número de configurações e hiperparâmetros fixados *a priori*.

### C4. Dois modelos diferentes com o mesmo nome "Logística"
- Modelo JS próprio (`index.html:297-306`): gradiente descendente com 180 iterações, lr 0,15, L2 0,01, treino 80%.
- Modelo sklearn (`server.py:16`): `C=1`, treino em 100% dos dados.
- `liveProbs['Logística']` é sobrescrito alternadamente (`:340`, `:506` vs `:520`). `statsForModel` (`:368`)
  prefere as estatísticas do servidor. A probabilidade exibida e o "histórico" ao lado dela podem vir de modelos diferentes.

**Correção:** um único pipeline no backend. O frontend não treina modelos.

### C5. Diário prospectivo (paper trading) não confiável
- Fica em `localStorage` (`:545-546`) e o botão "Limpar diário" (`:577`) apaga a evidência.
- Só registra se a renderização acontecer entre 5s antes e 10s depois da abertura do candle (`:549`). Quando o
  treino demora, previsões são **descartadas silenciosamente**, o que gera viés de sobrevivência no diário.
- O registro é disparado por um *monkeypatch* de `renderForecast` (`:582-583`). A primeira renderização grava
  a probabilidade do modelo JS e a chave de deduplicação (`:548`) impede gravar a do servidor: o diário guarda um modelo diferente do exibido.
- O modelo "principal" muda sozinho (`:521`), então o diário vira uma mistura de modelos.
- O retorno usa como entrada o preço do candle **em formação** no momento do registro (`:550-551`), mas a
  direção usa `c > o` (`:559`). São duas definições de resultado no mesmo registro.
- A liquidação só ocorre para o intervalo selecionado no momento (`:557`).

**Correção:** ledger SQLite append-only (triggers bloqueiam UPDATE/DELETE), cadeia de hashes verificável,
rejeição de previsões atrasadas, preço de entrada = cotação real no instante do registro, saída em horário pré-definido.

### C6. Trocar o intervalo conectado mistura séries
- Mudar o `<select>` não reconecta. `refresh()` lê o intervalo **novo** (`:466`) enquanto o WebSocket continua
  no **antigo** (`:480`). `analyzeClosed` rotula os dados com o novo intervalo (`:503`) e a chave do diário também (`:548`).
- `load()` (`:247`) passa a lançar exceção (passo diferente do esperado) e a análise para.

**Correção:** cada feed fica preso a um intervalo. Trocar o timeframe destrói o feed antigo, e mensagens com `k.i` diferente são descartadas.

---

## ALTO

### A1. "Candle fechado" decidido pelo relógio local
`index.html:471`: `closed: k[6] < Date.now()`. Com o relógio do PC adiantado, o candle em formação entra
no treino como se estivesse fechado. **Correção:** backend usa o `serverTime` da Binance; frontend usa o campo `x` do WS e o offset do relógio do servidor.

### A2. Sem reconexão do WebSocket; uma lacuna congela a análise
- `:494` só exibe uma mensagem e passa a fazer polling REST a cada 30s (`:495`), sem nunca reabrir o WS. Não há `onerror`.
- Se o WS pular um candle, `load()` (`:247`) lança exceção a cada mensagem (`:492`). Como o polling só roda com o WS fechado, a análise fica parada.

**Correção:** backoff exponencial, backfill REST desde o último candle, watchdog de dados parados.

### A3. Zoom destruído a cada mensagem
`:460-462`: `setData` de 240 candles + `fitContent()` a cada mensagem do WS (~1/s). O usuário não consegue
dar zoom nem rolar. **Correção:** `setData` só no snapshot; `series.update()` incremental; sem `fitContent` depois da carga inicial.

### A4. Amostra pequena demais para conclusões
`:467` usa no máximo 1000 candles: 10 dias em 15m, 16 horas em 1m, um único regime. O teste walk-forward
(`server.py:38`) tem ~490 amostras: o erro-padrão do AUC é ≈ 0,026, maior que a diferença típica entre modelos. Os resultados exibidos são indistinguíveis de ruído.
**Correção:** coleta paginada de 5 anos (175 mil candles de 15m), ~84 mil previsões fora da amostra e intervalos de confiança em todas as métricas principais.

### A5. Simulação financeira incompleta
- Apenas compra/caixa (*long/flat*); não há venda, stop, alvo nem limites de risco.
- Custo cobrado integralmente a cada candle sinalizado (`server.py:44`), mesmo em sinais consecutivos que, na prática, manteriam a posição.
- Benchmark `bench` cobra custo **todo candle** (`index.html:330`): bug (o valor nem é exibido).
- Nenhuma métrica de incerteza (IC) nem aviso de amostra pequena (ex.: 6 trades com p ≥ 0,6).

**Correção:** motor de backtest trade a trade, com compra/venda, extensão sem custo extra, stop/alvo
conservadores, limite diário, kill switch, IC por bootstrap em blocos e p-valor.

### A6. Probabilidades e limiar
- Probabilidades não calibradas de boosters comparadas a um limiar fixo de 0,6.
- O "Momentum" (`server.py:27`) devolve 0 ou 1 e a interface o exibe como probabilidade de 0% ou 100%. Brier e AUC calculados sobre ele não têm significado.

**Correção:** baseline de momentum condicional (P(alta|sinal) estimada no treino); calibração medida
(Brier vs. base, ECE, diagrama de confiabilidade). Calibração ativa: fase 2.

### A7. Retreino completo a cada candle, sem versionamento
`:504` e `:508` retreinam o modelo JS e 3 modelos no servidor a cada fechamento (a cada minuto no 1m), na thread do
servidor HTTP. Nenhum modelo é salvo: é impossível saber qual modelo gerou uma previsão. **Correção:**
artefatos `joblib` com metadados (período de treino, fingerprint dos dados, relatório que validou a configuração).

### A8. Segurança do servidor local
- `server.py:71-77` aceita POST de qualquer origem. Uma requisição "simples" (`text/plain`) de qualquer site
  aberto no navegador dispara treino de modelos com payload de até 30 MB (`:75`): DoS local.
- Script de CDN sem versão e sem SRI (C1).
- `str(e)` devolvido ao cliente (`:77`), com baixo impacto.

**Correção:** FastAPI em 127.0.0.1 com CORS restrito às origens configuradas. POSTs exigem um cabeçalho próprio (`X-BQL-Client`), o que força preflight: CORS sozinho bloqueia a leitura da resposta, mas não o disparo de um POST simples. Ids validados por regex; nenhum endpoint aceita dados arbitrários para treino.

---

## MÉDIO

| # | Evidência | Problema | Correção |
|---|---|---|---|
| M1 | `index.html:282` vs `:400`, `:550` | Alvo = open→close do próximo candle; "entrada de referência" = último fechamento; diário usa o preço do candle em formação. Três definições diferentes | Contrato único: decisão no fechamento de t, entrada em `open[t+1]`, saída em `open[t+1+h]` |
| M2 | `index.html:268-287`, `server.py:33` | Features calculadas no navegador; o servidor confia em 7 colunas enviadas pelo cliente; impossível testar | Features no backend, testadas contra vazamento |
| M3 | `index.html:254,259` | CSV: `Date.parse` rejeita timestamps numéricos; intervalo fixo em 15m; `split(',')` ingênuo | Importação via Parquet/CLI |
| M4 | `index.html:325` vs `server.py:38` | "Treino (%)" só vale para o baseline JS; o servidor usa 50% + 5 folds fixos | Configuração única, registrada no relatório |
| M5 | `index.html:242,393` | Mudar limiar/custo não recalcula as estatísticas; `boostEval` de outro intervalo continua exibido | Relatórios imutáveis por experimento |
| M6 | `index.html:364,573` | Horários em UTC (`toISOString`); gráfico em UTC | Todo o frontend em `America/Sao_Paulo` |
| M7 | `README.txt:1,7` | Diz "4.0"; admite que Binance e navegador não foram testados | README novo |
| M8 | `index.html:582-583` | Reatribuição de `renderForecast` com efeitos colaterais ocultos | Removido |

## BAIXO

- `__pycache__/` distribuído junto com o código.
- Arquivo único de 587 linhas com estado global; sem testes, sem logging, sem tipagem.
- `INICIAR_WINDOWS.bat` exige exatamente Python 3.12.
- RSI inicializado com médias zero (`:275`): os primeiros valores ficam enviesados (efeito limitado porque só são usados após 20 candles).

---

## O que estava correto e foi preservado (com melhorias)

- **Walk-forward expansivo com retreino por fold** (`server.py:38-40`): sem vazamento para h=1. Mantido,
  agora com purge baseado em tempo, embargo opcional e holdout.
- **Features causais**: a v5 calculava apenas com dados até t. Mantido, agora com teste automatizado que altera o futuro e confirma que nada muda.
- **Baselines ingênuos** (frequência histórica e momentum): mantidos e corrigidos (C4, A6).
- **Dados sintéticos de passeio aleatório**: viraram o *controle negativo* dos testes.
- **Endpoints `data-api.binance.vision`** (somente dados de mercado, sem chave): mantidos.
- **Servidor apenas em 127.0.0.1**: mantido.
- **Avisos sobre BTC/USDT spot ≠ CFD da Mitrade e sobre custos hipotéticos**: mantidos e reforçados.
- **Ideia do diário prospectivo**: mantida, reimplementada como ledger auditável.

## Bugs encontrados e corrigidos *durante* a reestruturação

O pandas 3.1 (instalado) usa resolução de **microssegundos** em datetimes. Três trechos do código novo
assumiam nanossegundos e foram detectados por testes antes de qualquer resultado ser produzido:

1. `validation/splits.py`: `DatetimeIndex.asi8` (µs) comparado com `Timestamp.value` (ns). Em dados reais,
   o purge deixaria de funcionar e o **treino incluiria o período de teste** (vazamento total). Corrigido para comparação entre Timestamps, com teste de regressão em µs.
2. `data/binance.py`: o filtro de candle em formação não excluía nada (`astype(int64)//1e6`).
3. `data/quality.py`: verificação de alinhamento com unidade errada.

Lição registrada: os dados sintéticos dos testes agora usam a mesma resolução dos dados reais.
