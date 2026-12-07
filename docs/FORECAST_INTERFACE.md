# Painel de previsão e cenários

Disponível no Dashboard e em Mercado ao vivo. A interface inicia em **Exemplo fictício**: preço 94.250 USDT, probabilidade de alta 72%, complemento 28%, alta hipotética 0,45%, queda 0,25% e custo round-trip 0,20%. Esses valores não são previsões treinadas nem cotações atuais.

O alvo experimental é 94.674,13 USDT e o stop 94.014,38 USDT. Risco/retorno bruto 1:1,8; líquido aproximadamente 1:0,56. O ganho favorável não representa a média esperada de uma distribuição; a probabilidade direcional não é probabilidade de atingir o alvo antes do stop.

A calculadora usa capital próprio fictício em reais, sem conversão cambial ou alavancagem. Com R$ 1.000: ganho condicional R$ 2,50 e perda condicional R$ 4,50. Entradas vazias, negativas, não finitas ou fora dos limites mostram validação. Custos superiores à alta prevista produzem resultado negativo também no cenário favorável.

Em **Modelo disponível**, o painel usa o endpoint existente; não fabrica probabilidades, stop, alvo ou intervalos de previsão. Relatório associado não é tratado como prova de rentabilidade. Mudança de modelo, erro ou troca para exemplo remove a previsão antiga do gráfico. Linhas de referência só aparecem no timeframe compatível e são retiradas após expiração. O modo fictício não desenha sinais no gráfico observado.

A tabela cobre 1m, 5m, 15m, 30m, 1h e 4h. Cada modelo é escolhido explicitamente; Atualizar selecionados consulta em paralelo os artefatos existentes. Ausências e falhas são locais à linha. Horizonte e instante de decisão são exibidos, assim como expiração. A classificação visual de viés usa >55% para alta e <45% para baixa; não implica recomendação nem classe de estabilidade.

A interface não treina novos modelos e não implementa a fusão adicional de features 5m/30m. O backend já contempla contexto de 1h/4h. Candles de 5m exigem fonte própria. Dados e experimentos do período reservado não foram acessados nesta alteração. Nenhuma ordem real nem entrada no ledger é produzida por esses controles.

Validação local: oito verificações executadas com Node 24 para resultados financeiros, entradas inválidas, custo maior que ganho e conversão de horizontes. Instalação de dependências indisponível neste ambiente: tentativa offline sem cache de Vite; tentativa online falhou no npm. Build completo e verificação visual ainda dependem de ambiente com dependências instaladas/CI. Não foram consultadas previsões reais durante a validação.
