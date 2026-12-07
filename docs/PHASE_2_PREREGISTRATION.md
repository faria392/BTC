# Fase 2 — análise crítica e pré-registro de pesquisa
Data: 2026-12-07. Status: planejamento anterior à implementação; nenhum experimento novo executado.
Referência auditada: commit 7b8cddd36c3f70c288ef70f2dbdb314bf5dd0151.
Escopo exclusivo: backtesting e paper trading; nenhuma ordem real.
Este documento registra hipóteses e critérios propostos. Alterações futuras devem ser datadas antes da execução e preservadas no histórico, sem reescrever resultados negativos.

## 1. Evidência disponível e limites
Fontes internas: docs/EXPERIMENTS.md, docs/METHODOLOGY.md e código de research/experiment.py, validation/splits.py, features/build.py, models/registry.py, decision/engine.py e backtest/engine.py.

Os relatórios JSON e previsões OOS citados no registro não estão na árvore Git examinada. Os números abaixo são os documentados, não resultados reproduzidos nesta análise. Também falta na árvore o pacote backend/src/btcquant/data, importado pelo código: restaurar sua proveniência antes de tentar reproduzir.

- LightGBM h=1: AUC 0,549 [0,545; 0,552]; IC Spearman 0,041; Brier 0,2486 contra 0,2500.
- AUC por fold: 0,557; 0,562; 0,549; 0,539; 0,537. Existe queda descritiva, mas cinco valores não identificam sua causa nem comprovam tendência estrutural.
- Regressão já existe: XGBRegressor e LGBMRegressor treinados sobre retorno logarítmico em bps. R² quase zero em h=1/h=4 e negativo em h=16. A novidade deverá estar no alvo, decisão, incerteza ou treinamento, não em simplesmente adicionar esses estimadores.
- Os 1,47–3,68 bps sem custos são médias de políticas específicas. Não são um teto universal de todas as oportunidades. A regra muda com o custo; logo, os grupos de trades dos cenários de custo não são diretamente comparáveis.
- Exemplo: h=4 com 23 bps apresenta +11,7 bps líquidos, mas IC [-12,6;36,2] e 135 trades. Isso é inconclusivo, não prova de lucro e tampouco prova de ausência de oportunidades.
- Remover candle reduz AUC de 0,5489 para 0,5442 e IC de 0,041 para 0,018. A ablação conjunta não identifica posição do fechamento como causa. Sobreposição de ICs individuais não testa diferença: usar diferença pareada com blocos.
- taker_buy_ratio e sua média de quatro candles já pertencem ao grupo volume. Microestrutura agregada não está inteiramente ausente.
- Calibração extrema documentada: 62,4% previstos versus 58,3% observados. Corrigir escala pode ajudar decisões, mas não cria informação nova nem necessariamente melhora ordenação.
- Há 99 configurações anteriores. O código corrige apenas len(models)*len(cost_profiles) da execução atual, não o histórico acumulado.
- O código constrói rótulos antes de separar o holdout por fração. Não há purge explícito na fronteira dev/holdout. Há risco de rótulos finais de desenvolvimento consultarem preços posteriores à fronteira; confirmar por metadados/código, sem abrir preços reservados.
- O backtest permite short com custos spot; spot sem empréstimo não suporta essa posição. O custo de CFD é placeholder e exclui financiamento. Não há demonstração de execução realista.
- A extensão de posições muda o horizonte econômico em relação ao alvo fixo. Backtest e paper também usam convenções diferentes de cobrança de custos.

Conclusão atual: evidência exploratória de previsão direcional pequena, sem vantagem líquida demonstrada. Não chamar o resultado de confirmação independente após seleção e 99 tentativas.

## 2. Proteção absoluta do período reservado
Adotar fronteira fixa em UTC: 2025-12-01T00:00:00Z. Nenhuma observação a partir dessa data pode entrar em pesquisa, seleção, calibração, diagnóstico, custos estimados ou avaliação desta fase. O intervalo reservado solicitado inclui dezembro/2026 inteiro; não liberar automaticamente em 2027. Seu fim ainda não ocorreu na data deste documento.

O registro anterior informa OOS até 2025-12-08. Portanto, 1–8/dez/2025 já aparecem abrangidos pelo período de avaliação documentado; não é possível tornar essa exposição retroativamente inédita. Não consultamos esse trecho agora. Preservar o registro do incidente e não apresentar dezembro inteiro como historicamente intocado. Verificar a extensão exata somente em metadados já existentes.

Antes de qualquer experimento:
1. Carregar apenas uma partição autorizada, com timestamps estritamente anteriores à fronteira. Não carregar tudo para filtrar depois; não gerar resumos nem fingerprints de valores reservados.
2. Exigir decision_time, entry_time e label_end_time anteriores à fronteira. Saídas de backtest, posições estendidas e dados intrabarra também devem permanecer anteriores a ela.
3. Separar fisicamente a partição reservada e negar seu acesso ao processo de pesquisa; remover a possibilidade de ativá-la por um simples argumento durante esta fase.
4. Verificar o bloqueio usando fixtures sintéticas, inclusive rótulos que atravessam a fronteira. Não usar o holdout real para testar a proteção.
5. Nunca usar dados de dezembro/2026 em paper trading visível para informar esta pesquisa. Coleta eventualmente existente deve permanecer selada. Paper prospectivo de confirmação só a partir de 2027-01-01, com protocolo congelado, sem abrir o holdout.
6. Um holdout de 20% muda quando chegam dados ou muda o horizonte; não atende ao bloqueio por calendário.

O desenvolvimento anterior a dezembro/2025 já foi explorado. Validação aninhada e correção multiplicidade reduzem viés adicional, mas não restauram independência em relação às decisões humanas da fase 1.

## 3. Contrato comum e protocolo temporal proposto
Instrumento primário: BTC/USDT spot long/flat, sem alavancagem. Short apenas como análise diagnóstica separada até existir mercado de margem/perpétuo explicitamente modelado. CFD não pode herdar conclusões de execução da Binance.

Base 15m. Horizonte primário: 4 candles (1h), definido aqui por compromisso entre giro e horizonte, reconhecendo que a escolha foi informada pela fase 1. h=1 e h=16 são sensibilidades registradas; não escolher o vencedor e tratá-lo como primário.

Alvo econômico primário: retorno simples do preço de entrada executável ao preço de saída, por unidade de nocional; retorno logarítmico fica como baseline legado. Custos e retorno devem usar as mesmas unidades. Para derivados, especificar fórmula de P&L, funding e colateral separadamente. Não aproximar exp(E[log retorno])-1 como E[retorno simples].

Decisão após fechamento e disponibilidade efetiva dos dados. Execução no primeiro preço disponível após latência; open[t+1] é apenas aproximação otimista de referência. Política primária mantém por h sem extensão, sem stop/alvo e uma posição por vez. A extensão legada é comparação secundária registrada. Mesma semântica no backtest e no paper.

Folds externos fixos propostos:
- 2023-07-01 a 2024-01-01;
- 2024-01-01 a 2024-07-01;
- 2024-07-01 a 2025-01-01;
- 2025-01-01 a 2025-07-01;
- 2025-07-01 a 2025-12-01.
Intervalos [início,fim). Todos os alvos terminam antes do fim do respectivo bloco. Se o histórico autorizado não comportar uma etapa, marcar inviável; não encurtar silenciosamente.

Antes de cada teste externo:
A. Treino e escolha limitada de parâmetros em walk-forward interno exclusivamente passado.
B. Bloco posterior de 90 dias para calibração, separado do treino.
C. Bloco posterior de 90 dias para escolha de política/limiar e estimativas condicionais.
D. Teste externo, sem ajustes.
Aplicar purge por término real dos rótulos em cada fronteira, mais folga de um candle após maturação. Nenhum shuffle. Imputação, normalização, quantis de bins e seleção de features aprendidos apenas no passado. Manter o modelo associado ao calibrador congelado para o teste; não retreinar em B/C sem refazer o procedimento causal.

Parâmetros de boosters inicialmente iguais ao registro existente, sementes fixas. Nenhuma busca ampla. Cada alteração adaptativa cria nova versão e nova tentativa. Modelo de custos estimado em dados passados do mesmo instrumento, disponível na decisão; custo realizado usado apenas na avaliação.

## 4. Hipóteses registradas, prioridades e critérios
P0 é bloqueador de validade. P1 é o primeiro ciclo científico. P2 depende de evidência ou disponibilidade; não executar todo produto cartesiano.

| ID / prioridade | Hipótese e experimento | Justificativa / risco | Critério objetivo específico |
|---|---|---|---|
| H00 / P0 | Auditoria das fronteiras, dados e P&L; reproduzir resultados somente no desenvolvimento autorizado | Vazamento ou execução inconsistente podem simular vantagem | Nenhum acesso reservado; rótulos e execuções causais; reconciliação do P&L e controles sintéticos aprovados |
| H01 / P1 | Classificação ternária: queda relevante, neutro, alta relevante; comparar à binária legada | Minimizar erro direcional ignora custo; classe neutra pode dominar e esconder falhas | Melhor log loss/Brier multiclasses versus frequências passadas; ganho econômico pareado versus política binária, sujeito ao critério global |
| H02 / P1 | XGBoost/LightGBM estimam retorno simples assinado; comparar zero, média histórica, Ridge e regressores legados | Ordenação positiva com nível mal estimado gera decisões caras; não basta reduzir MAE | Skill de MSE contra zero e média, IC e calibração de magnitude; aprovação econômica exige ganho líquido, mesmo se skill global pequeno |
| H03 / P1 | Quantis 0,10/0,50/0,90 estimam distribuição condicional; LightGBM primário, XGBoost replicação | Incerteza pode selecionar oportunidades; baixa volatilidade também reduz retorno disponível | Pinball loss e interval score melhores que quantis históricos; cobertura 80% com desvio absoluto <=5 pp global, avaliada com IC em blocos; ganho líquido adicional do filtro |
| H04 / P1 | Calibração temporal de probabilidades melhora decisões | Sobreconfiança observada; calibrar não aumenta necessariamente AUC | Redução pareada de Brier e log loss no teste, IC ajustado; comparar líquido com regra idêntica e também sem filtro probabilístico |
| H05 / P2 | Meta-labeling prevê se um sinal base será lucrativo líquido | Filtro pode remover perdas, mas pode apenas repetir magnitude/custo e sobreajustar poucos trades | Melhora versus base e versus filtro simples de magnitude, em cobertura/exposição comparáveis; critério econômico global |
| H06 / P1 | Geometria dos candles contém contribuição incremental; reversão é mecanismo candidato | Ablação de grupo não estabelece causalidade ou superioridade de uma variável | Diferenças pareadas de AUC/IC e P&L; estabilidade temporal; sobrevivência à latência para interpretação operacional |
| H07 / P2 | Microestrutura acrescenta informação além de candle e taker_buy_ratio existentes | Fluxo pode explicar rejeição de preços; livro/funding/OI têm disponibilidade e mercados distintos | Ganho fora da amostra na mesma interseção temporal, além do baseline com dados existentes; histórico suficiente e custo realista |
| H08 / P1 | Janelas móveis reduzem perda por envelhecimento do treinamento | Drift de features, alvo, calibração e custos são mecanismos diferentes; treino curto aumenta variância | Melhor perda e P&L pareados versus expansivo sob calendário de retreino idêntico; sem escolher janela nos folds externos |
| H09 / P0 transversal | Vantagens sobrevivem à multiplicidade acumulada | 99 configurações anteriores e muitos filtros condicionais favorecem falsos positivos | p ajustado <=0,05 e limite inferior simultâneo positivo; registro de todos os candidatos |
| H10 / P1 | Vantagem concentra-se em faixas pré-definidas de probabilidade, magnitude, volatilidade e custos | Médias podem ocultar segmentos; procurar bins vencedores multiplica testes | Monotonicidade e efeitos com bandas simultâneas; qualquer política derivada de bins é escolhida em C, não no teste |
| H11 / P1 | Algumas políticas têm custo de equilíbrio acima do custo executável | Lucro bruto não é custo de equilíbrio de outra política com seleção diferente | Limite inferior do custo máximo suportável acima do custo conservador medido |
| H12 / P0 e P2 | Sinal sobrevive a execução possível e confirma no paper | Reversão curta pode desaparecer antes do preenchimento; candle não prova liquidez | Sobrevive a latência, spread/impacto e restrições; paper congelado, sem ordens, com incerteza e amostra suficientes |

### Especificações para evitar liberdade posterior
H01: para retorno simples r, custo round-trip estimado no instante t igual a c_t e margem fixa delta=0 no primário:
y=+1 se r>c_t; y=-1 se r<-c_t; y=0 caso contrário.
Custos assimétricos requerem barreiras distintas. Sensibilidade delta=2 bps registrada separadamente. Não descartar a classe neutra do treino. Modelo inicial: logística multinomial regularizada; LightGBM é comparação não linear. Peso de classes uniforme no primário; reponderação exigirá novo registro. A probabilidade da classe de alta não substitui a expectativa financeira; converter probabilidades em utilidade usando payoffs condicionais estimados em C.

H02: magnitude significa retorno assinado esperado. Prever |r| isoladamente informa tamanho, não lado; só entra como diagnóstico de volatilidade, não estratégia adicional automática. Comparar regressor sozinho versus concordância com classificador, contabilizando a escolha.

H03: intervalo de previsão de retorno individual não é IC da média esperada. Mediana não é média. Política conservadora pré-definida: long somente se q10>c_t, com comparação ao filtro de média; nenhuma operação é resultado válido. Reportar largura, cobertura por fold/regime e cruzamento de quantis; correção monotônica deve ser definida antes do teste. Não prometer cobertura condicional sob drift.

H04: sigmoid para binário; temperature scaling para ternário, apenas no bloco B. Isotonic fica fora do primeiro ciclo por risco de variância nos extremos. B deve conter todas as classes; caso contrário registrar inviabilidade. Método temporal separado é obrigatório, mesmo que uma API ofereça CV aleatória.

H05: sinais e previsões usados para treinar o meta-modelo devem ser gerados por modelos que nunca viram seus rótulos, via cross-fitting walk-forward interno. Alvo: P&L líquido positivo da política executável base, incluindo a mesma regra de holding. Meta-modelo inicial logístico com score base, magnitude, largura de intervalo, volatilidade e custo. Calibração/meta seleção também anteriores ao teste. Não treinar meta-modelo sobre previsões in-sample ou sobre o teste externo.

H06: range R=H-L; CLV=(C-L)/R; corpo assinado=(C-O)/R; pavio superior=(H-max(O,C))/R; inferior=(min(O,C)-L)/R. Para R=0: flag e valores neutros definidos previamente. CLV=lower_wick+max(body,0): contém informação já representada, portanto reparametrização, não nova fonte independente. Comparações limitadas: baseline completo; sem candle; candle apenas; baseline sem candle + CLV; baseline sem candle + corpo; baseline sem candle + pavios. Interação CLV x fluxo agressor apenas após registro separado. Usar leave-in e leave-out; evitar interpretar importância de árvore como causalidade.

H07: começar por taker buy/sell agregado em 15m e 1h, confrontando o que já existe. Depois, em estudos separados, agressões intrabarra, imbalance de profundidade em distância fixa em bps do mid, funding já publicado e variação de OI. Join por available_at, incluindo latência de publicação; não usar retrospectivamente funding futuro como feature. Funding realizado pode compor custo. Exigir proveniência, timestamps, cobertura >=95% no trecho escolhido e pelo menos 12 meses autorizados com três blocos temporais avaliáveis. Esses mínimos não garantem poder. Comparar modelos na mesma amostra com e sem a fonte; não preencher retrospectivamente livro/OI com dados atuais. Se não houver histórico anterior a dez/2025, classificar estudo inviável nesta fase. O endpoint padrão de OI oferece apenas o último mês: arquivo histórico alternativo precisa ser verificado.

H08: expansivo versus 6, 12 e 24 meses, todos com retreino mensal idêntico. Janela refere-se ao treino A, não inclui B/C. Comparar separadamente modelo congelado para medir envelhecimento. Decompor drift em distribuições de features, frequência de classes, calibração, erro condicional e custos, com faixas aprendidas no treino. Cinco AUCs agregados não bastam para atribuir causalidade; usar trajetória mensal e diferenças pareadas.

H10: tabelas unidimensionais primárias, sem cruzamento cartesiano: probabilidade da ação [0,50;0,55), [0,55;0,60), [0,60;0,70), [0,70;1]; registrar também valores abaixo de 0,50. Magnitude líquida prevista em bps: <=0, (0;2], (2;5], (5;10], >10. Volatilidade em tercis do treino. Custos hipotéticos 0/5/10/15/23/30 bps apenas como sensibilidade, além do cenário medido. Reportar n, trades executados, dias ativos, exposição, ganho bruto/líquido, payoff, turnover, IC e drawdown. Células com menos de 100 trades ou 30 dias ativos são descritivas e não aprovam estratégias. Não fundir bins após observar retorno.

H11: para trades congelados com mesmo nocional e custo constante por round-trip, c*=média do retorno bruto, em bps. Com tamanhos diferentes, usar lucro bruto total dividido pelo nocional total dos round-trips (ou pelo turnover por lado com conversão explícita). Separar custo total suportável de tarifa adicional após spread/impacto/funding. Reportar distribuição por fold e IC em blocos. Quando custos alteram sinais, stops, tamanho ou trajetórias, resolver P&L(c)=0 reexecutando a política congelada; não reotimizar limiares para cada c. Distinguir equilíbrio de lucro médio de equilíbrio de crescimento composto.

H12: spot primário long/flat; taxas historicamente aplicáveis, bid/ask, slippage dependente do tamanho e liquidez. Sem supor maker fill ao tocar preço. Com livro/ticks autorizados: latências 1s/5s/30s, avaliadas como sensibilidades registradas, e tamanhos fixos antes do teste. Sem esses dados, atraso de um candle é diagnóstico de fragilidade, não estimativa de latência real. CFD/perpétuos exigem preços e custos próprios. Falta de evidência de preenchimento resulta em “executabilidade não demonstrada”.

## 5. Inferência, multiplicidade e sucesso global
Hipótese financeira nula: expectativa líquida <=0. Melhoria técnica, resultado econômico e confirmação prospectiva são conclusões diferentes.

Unidade primária: série diária de P&L líquido sobre capital com dias sem operação incluídos. Expectância por trade é secundária; não tratar trades sobrepostos ou candles como observações independentes. Comparações entre modelos usam os mesmos blocos de tempo e diferenças pareadas.

Bootstrap temporal em blocos de dias, comprimento primário 7 dias; sensibilidades 1 e 30 dias publicadas, sem escolher a mais favorável. Examinar dependência apenas no passado para verificar adequação; dependência além de 30 dias invalida a especificação e exige emenda anterior à execução. Usar pelo menos 100.000 reamostragens para testes ajustados, sementes registradas e erro Monte Carlo reportado.

O bootstrap atual usa 2.000 reamostragens: p mínimo=1/2001. Com 99 testes, p ajustado mínimo~0,0495, e com mais de 100 testes nem esse mínimo permite rejeição a 5%. Não reportar “p=0”.

Orçamento inicial proposto: no máximo 60 novas configurações de estratégia avaliadas, além das 99 históricas; teto conservador M=159. Enumerar manifesto exato antes de rodar, incluindo modelos, horizontes, custos escolhidos, filtros, janelas e variantes. Não executar a matriz inteira deste documento: estágios têm gates e o manifesto determina o subconjunto. Diagnósticos ML têm família separada e correção Holm; bins têm bandas simultâneas. Se um diagnóstico for usado para selecionar estratégia, sua alternativa entra no contador financeiro. Se faltar orçamento, registrar novas hipóteses para outro ciclo, sem expandir silenciosamente.

Critério financeiro conservador inicial: Bonferroni sobre M=159 para a família financeira, com limites inferiores simultâneos. As 99 tentativas não desaparecem por iniciar a fase 2. O orçamento não torna testes retrospectivos confirmatórios. DSR pode ser diagnóstico suplementar após recuperar os retornos das tentativas anteriores e sua dependência; não inventar número efetivo de estratégias nem usar DSR como reparo de vazamento.

Candidato apto a paper, ainda exploratório, precisa cumulativamente:
1. P&L médio diário líquido com limite inferior simultâneo >0 e p ajustado <=0,05 sob custo conservador do instrumento.
2. Melhoria pareada sobre baseline simples com exposição comparável; resultado positivo em pelo menos 4/5 folds e no último, sem exigir significância isolada em cada fold.
3. Pelo menos 200 trades encerrados e 100 dias ativos no conjunto externo; além disso poder estimado de 80% para detectar +2 bps por round-trip sob a variância/dependência do treino e alfa ajustado. Se a amostra necessária exceder a disponível, resultado inconclusivo.
4. Limite inferior de custo de equilíbrio acima do custo conservador; sobrevivência a custos +50% como sensibilidade de robustez.
5. Execução causal e instrumento compatível; risco reportado com drawdown e caudas, sem trocar regra para esconder perdas.
6. Nenhum ajuste motivado pelo teste externo ou pelo holdout.

Paper não será iniciado neste turno. Após congelamento e apenas fora do período reservado: mínimo 90 dias e o maior entre 200 trades e a amostra indicada pelo cálculo de poder, avaliação em data fixa, sem parar quando “der significativo”. Se houver desvio de dados/execução, registrar incidente e suspender decisões simuladas, sem apagar o histórico. Não há passagem automática para dinheiro real.

## 6. Ordem de trabalho e regra de parada
1. P0: recuperar artefatos e pacote de dados; fixar partição, proveniência e contrato de execução. Auditar sem acessar holdout.
2. Ciclo P1 inicial: H01/H02/H04/H06, com H09/H10/H11/H12 transversais e pequeno manifesto.
3. H03 e H08: investigar incerteza e envelhecimento com comparações isoladas.
4. H05: somente se existir modelo base OOS com amostra suficiente para treinar filtro.
5. H07: inventário de fontes antes de coleta; estudos incrementais só com histórico adequado.
6. Paper futuro para candidatos que cumpram gates; holdout permanece selado.

Toda execução registra: ID da hipótese, status e data de pré-registro, commit, hash apenas dos dados autorizados, origem, intervalo, label_end máximo, splits, parâmetros, seed, custo, política, contador acumulado, previsões OOS, ledger de trades, métricas/IC/p bruto e ajustado, falhas e desvios.

Estados obrigatórios: não iniciado; inviável por dados; inválido por protocolo; negativo com evidência; inconclusivo por poder; melhoria técnica sem lucro; candidato exploratório a paper. Publicar todos os estados e todas as configurações, inclusive sem trades.

Se resultados continuarem negativos, decompor: ordenação versus escala da magnitude; custo versus retorno bruto; deterioração temporal; baixa potência nas caudas; sensibilidade à latência; incompatibilidade do instrumento. Não acrescentar indicadores ou flexibilizar alfa/holdout para obter lucro. Encerrar o ciclo ao atingir orçamento ou quando nenhum candidato satisfizer os gates; nova hipótese exige novo pré-registro.

## 7. Referências metodológicas e técnicas
- Calibração em dados separados: https://github.com/scikit-learn/scikit-learn/blob/main/doc/modules/calibration.rst
- Quantis e risco de quantile crossing: https://xgboost.readthedocs.io/en/latest/python/examples/prediction_intervals.html
- Bailey e López de Prado, Deflated Sharpe Ratio: https://doi.org/10.2139/ssrn.2460551
- Histórico de OI e limites do endpoint: https://developers.binance.info/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data

As fontes orientam o método; não constituem evidência de rentabilidade do Bitcoin Quant Lab. Versões de bibliotecas e disponibilidade de arquivos históricos deverão ser fixadas no manifesto de execução.
