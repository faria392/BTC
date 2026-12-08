# Perfis de simulação da interface

Conservador, Equilibrado e Agressivo são demonstrações experimentais, não políticas validadas.
Revisão de `docs/EXPERIMENTS.md` e `backend/src/btcquant/decision/engine.py` na main
do E3: existem regras de decisão e perfis de custos, mas não estes três perfis aprovados.
O E3 documenta nenhuma configuração aprovada. O painel E4 ainda não consta dessa versão.

O seletor está dentro da calculadora de ForecastWorkspace, preservando seu capital,
movimentos e custos. Alterar perfil não chama APIs nem altera previsões ou exposição.
Resultados favoráveis/desfavoráveis continuam cenários manuais em BRL, sem conversão cambial.

Na demonstração, apenas para tornar a interação verificável:

| Perfil | Margem líquida estritamente maior que | Largura máxima do intervalo |
| --- | --- | --- |
| Conservador | 0,30% | 0,40% |
| Equilibrado | 0,15% | 0,80% |
| Agressivo | 0,05% | 1,20% |

Retorno central sintético fixo +0,45%, largura sintética 0,80%; custo vem do campo
da calculadora. Esses valores não resultam de pesquisa, ajuste ou calibração.
O cenário favorável editável não é usado como expectativa estatística.
Um filtro obrigatório de evidência permanece não atendido em todos os perfis:
a decisão é sempre “Não simular entrada”, inclusive se os critérios ilustrativos passam.

No modo real os limiares fictícios não são mostrados/aplicados; avaliação pendente.
Não existe integração com ordens, backend de decisão ou registro de paper trading.

Validar com `node --test tests/simulationProfiles.test.mjs` (Node 24) e `npm run build`.
Uma futura avaliação exige pré-registro, orçamento e contabilização de múltiplas tentativas.
Esta alteração não executa experimentos nem muda o contador de pesquisa.
Não acessar dados de 01/12/2025 a 31/12/2026 para testes ou validação visual.

## Atualização (2026-12-08)

O modo "Exemplo fictício" foi removido da interface. O painel mostra apenas o perfil e **"Avaliação pendente"**. Nenhum limiar
fictício é aplicado a previsões reais nem ao paper trading (`docs/PAPER_TRADING.md`). `evaluateDemoProfile` continua só nos
testes automatizados.

