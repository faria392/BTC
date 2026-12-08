import { useCallback, useState } from "react";
import type { LivePrediction } from "../lib/api";
import { usd } from "../lib/format";
import { scenarioResults } from "../lib/scenarios";
import { PredictionPanel } from "./PredictionPanel";
import { MultiTimeframe } from "./MultiTimeframe";
import { ExtremesPanel } from "./ExtremesPanel";
import { SimulationProfilePanel } from "./SimulationProfilePanel";
import { Card, KindTag, Notice, Stat } from "./ui";

const percent = (n: number, signed = false) => `${signed && n > 0 ? "+" : ""}${(n * 100).toLocaleString("pt-BR", { maximumFractionDigits: 2 })}%`;
const money = (n: number) => n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

export function ForecastWorkspace({ capital, onPrediction }: {
  capital: number; onPrediction?: (p: LivePrediction | null) => void;
}) {
  const [demo, setDemo] = useState(true);
  const receive = useCallback((p: LivePrediction | null) => {
    onPrediction?.(p);
  }, [onPrediction]);
  function changeMode(value: boolean) {
    setDemo(value);
    receive(null);
  }
  return (
    <section className="space-y-4" aria-label="Previsão e simulação">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><p className="text-xs uppercase tracking-widest text-forecast">Laboratório de cenários</p>
          <h2 className="mt-1 text-xl font-semibold">Entenda a previsão antes de simular</h2></div>
        <div className="flex rounded-lg border border-ink-600 p-1" aria-label="Fonte dos valores">
          <button aria-pressed={demo} onClick={() => changeMode(true)} className={`rounded px-3 py-2 text-sm ${demo ? "bg-hypothetical/15 text-hypothetical" : "text-ink-300"}`}>Exemplo fictício</button>
          <button aria-pressed={!demo} onClick={() => changeMode(false)} className={`rounded px-3 py-2 text-sm ${!demo ? "bg-forecast/15 text-forecast" : "text-ink-300"}`}>Modelo disponível</button>
        </div>
      </div>
      <div className="grid items-start gap-4 2xl:grid-cols-2">
        {demo ? <ExampleForecast /> : <div className="space-y-3">
          <PredictionPanel capital={capital} onPrediction={receive} />
          <Notice tone="warn">Evidência suficiente para uma entrada? Ainda não demonstrada. Uma probabilidade alta ou um relatório associado não comprovam vantagem líquida. Risco e intervalos de previsão ainda não estão quantificados.</Notice>
        </div>}
        <OperationCalculator demo={demo} />
      </div>
      <ExtremesPanel demo={demo} />
      <Card title="Análise de múltiplos timeframes" kind={demo ? "hypothetical" : "forecast"}>
        <p className="mb-4 text-sm text-ink-300">{demo ? "Exemplo fictício de leitura simultânea. Nenhum destes percentuais foi calculado por um modelo." : "Disponibilidade por intervalo. Cada previsão precisa de um modelo próprio e de candles já fechados."}</p>
        <MultiTimeframe key={demo ? "demo" : "models"} demo={demo} />
        <p className="mt-3 text-xs text-ink-400">Neutra indica probabilidade entre 45% e 55%, não uma previsão de estabilidade do preço. Os horizontes são diferentes; não se faz média destes percentuais.</p>
        <div className="mt-4 rounded-lg border border-forecast/25 bg-forecast/5 p-4 text-sm text-ink-300">
          <strong className="text-forecast">Contexto para o modelo de 15 minutos</strong>
          <p className="mt-1">5 min · 30 min · 1 hora · 4 horas. A integração desses intervalos é uma hipótese de pesquisa: usar somente candles fechados e disponíveis no instante da decisão. Dados de 5 minutos precisam de histórico próprio; não podem ser reconstruídos a partir de candles de 15 minutos.</p>
          <p className="mt-2 text-xs text-ink-400">O pipeline atual já contempla contexto de 1h e 4h. Esta tela não treina modelos nem implementa a combinação adicional de timeframes.</p>
        </div>
      </Card>
    </section>
  );
}

function ExampleForecast() {
  return <Card title="BTC/USDT · Previsão de 15 minutos" kind="hypothetical">
    <div className="space-y-5">
      <div><p className="text-xs text-hypothetical">EXEMPLO FICTÍCIO · COMPRA SIMULADA</p>
        <p className="num mt-2 text-3xl font-semibold">94.250,00 <span className="text-base text-ink-400">USDT</span></p>
        <p className="mt-1 text-xs text-ink-400">Preço ilustrativo de referência. USDT não é uma cotação cambial em reais.</p></div>
      <div className="grid grid-cols-2 gap-4">
        <Stat label="Probabilidade estimada de alta" value="72%" tone="up" />
        <Stat label="Queda ou estabilidade" value="28%" />
      </div>
      <div className="flex h-2 overflow-hidden rounded-full bg-down/50" role="img" aria-label="Alta 72%, queda ou estabilidade 28%">
        <div className="h-full w-[72%] bg-up" /></div>
      <div className="grid grid-cols-2 gap-4">
        <Stat label="Movimento estimado" value="+0,45%" tone="up" />
        <Stat label="Retorno líquido estimado" value="+0,25%" tone="up" hint="cenário favorável menos custos" />
        <Stat label="Take profit experimental" value={`${usd(94250 * 1.0045)} USDT`} hint="+0,45% bruto" />
        <Stat label="Stop loss experimental" value={`${usd(94250 * 0.9975)} USDT`} hint="−0,25% bruto; execução não garantida" />
        <Stat label="Custo operacional hipotético" value="0,20%" hint="total de entrada e saída" />
        <Stat label="Risco/retorno bruto" value="1:1,8" hint="líquido de custos: 1:0,56" />
      </div>
      <Notice tone="warn"><strong>Evidência insuficiente para simular uma entrada baseada no modelo.</strong> Este exemplo serve apenas para explorar cenários. Não há intervalo de previsão nem probabilidade estimada de atingir o alvo antes do stop.</Notice>
      <p className="text-xs leading-relaxed text-ink-400">Todos os números são ilustrativos. O retorno de +0,25% é condicional ao movimento favorável, não uma expectativa estatística calculada com os 72%. Alvo, stop e eventuais linhas futuras representam cenários hipotéticos, não movimentos conhecidos antecipadamente.</p>
    </div>
  </Card>;
}

function OperationCalculator({ demo }: { demo: boolean }) {
  const [amount, setAmount] = useState("1000");
  const [favorable, setFavorable] = useState("0.45");
  const [adverse, setAdverse] = useState("0.25");
  const [cost, setCost] = useState("0.20");
  const parse = (value: string) => value.trim() === "" ? NaN : Number(value.replace(",", "."));
  const result = scenarioResults(parse(amount), parse(favorable), parse(adverse), parse(cost));
  const inputs = [
    { label: "Valor fictício da operação (R$)", value: amount, set: setAmount, step: "100", min: "0.01", max: undefined },
    { label: "Movimento favorável (%)", value: favorable, set: setFavorable, step: "0.05", min: "0", max: "100" },
    { label: "Custo operacional total (%)", value: cost, set: setCost, step: "0.01", min: "0", max: "100" },
    { label: "Movimento desfavorável (%)", value: adverse, set: setAdverse, step: "0.05", min: "0.01", max: "100" },
  ];
  return <Card title="Simulador de operação" kind="hypothetical">
    <SimulationProfilePanel demo={demo} costPct={parse(cost)} />
    <p className="mb-5 text-sm text-ink-300">Compra fictícia, sem alavancagem e sem dinheiro real. Altere os valores para comparar os dois cenários.</p>
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      {inputs.map((field) => <label key={field.label} className="text-xs text-ink-300">{field.label}
        <input type="number" inputMode="decimal" min={field.min} max={field.max} step={field.step} value={field.value}
          onChange={(e) => field.set(e.target.value)} className="num mt-2 block w-full rounded-lg border border-ink-600 bg-ink-950 px-3 py-3 text-base text-ink-100 focus:border-forecast focus:outline-none" />
      </label>)}
    </div>
    <div className="mt-5 space-y-3" aria-live="polite" aria-atomic="true">
      {!result ? <Notice tone="warn">Informe um capital positivo e percentuais válidos de 0 a 100. O movimento desfavorável deve ser maior que zero.</Notice> : <>
        <div className={`rounded-lg border p-4 ${result.win >= 0 ? "border-up/30 bg-up/10" : "border-down/30 bg-down/10"}`}>
          <p className="text-xs text-ink-300">Resultado no cenário favorável</p>
          <p className={`num mt-2 text-3xl font-semibold ${result.win >= 0 ? "text-up" : "text-down"}`}>{money(result.win)}</p>
          <p className="mt-1 text-xs text-ink-300">{percent(result.netWin, true)} líquido</p></div>
        <div className="rounded-lg border border-down/30 bg-down/10 p-4">
          <p className="text-xs text-ink-300">Resultado no cenário desfavorável</p>
          <p className="num mt-2 text-3xl font-semibold text-down">{money(result.loss)}</p>
          <p className="mt-1 text-xs text-ink-300">{percent(result.netLoss)} líquido</p></div>
        <div className="grid grid-cols-2 gap-3 py-2">
          <Stat label="Risco/retorno bruto" value={`1:${usd(result.grossRatio)}`} />
          <Stat label="Risco/retorno líquido" value={result.netRatio == null ? "Sem ganho líquido" : `1:${usd(result.netRatio)}`} />
        </div>
      </>}
    </div>
    <p className="mt-3 text-xs leading-relaxed text-ink-400">Resultado favorável = capital × (alta − custo). Resultado desfavorável = −capital × (queda + custo). Custos cobrados uma vez por operação completa. Simulação percentual em reais, sem conversão USDT/BRL; câmbio, gaps e slippage adicional podem alterar o resultado. O stop não limita a perda com garantia.</p>
    <div className="mt-4 flex items-center gap-2 text-xs text-ink-400"><KindTag kind="hypothetical" />Não envia ordens nem registra operações no paper trading.</div>
  </Card>;
}
