import { useCallback, useState } from "react";
import type { LivePrediction } from "../lib/api";
import { usd } from "../lib/format";
import { scenarioResults } from "../lib/scenarios";
import { PredictionPanel } from "./PredictionPanel";
import { MultiTimeframe } from "./MultiTimeframe";
import { ExtremesPanel } from "./ExtremesPanel";
import { ManualEntries } from "./ManualEntries";
import { TIMEFRAMES, type Timeframe } from "../lib/manual";
import { SimulationProfilePanel } from "./SimulationProfilePanel";
import { Card, KindTag, Notice, Stat } from "./ui";

const percent = (n: number, signed = false) => `${signed && n > 0 ? "+" : ""}${(n * 100).toLocaleString("pt-BR", { maximumFractionDigits: 2 })}%`;
const money = (n: number) => n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

export function ForecastWorkspace({ capital, onPrediction }: {
  capital: number; onPrediction?: (p: LivePrediction | null) => void;
}) {
  const receive = useCallback((p: LivePrediction | null) => {
    onPrediction?.(p);
  }, [onPrediction]);
  const [timeframe, setTimeframe] = useState<Timeframe>(() => {
    const fromUrl = new URLSearchParams(window.location.search).get("tf"); // ex.: /?tf=5m
    if (fromUrl === "5m" || fromUrl === "15m") return fromUrl;
    try { return localStorage.getItem("bql.timeframe") === "5m" ? "5m" : "15m"; } catch { return "15m"; }
  });
  function pick(tf: Timeframe) {
    setTimeframe(tf);
    try { localStorage.setItem("bql.timeframe", tf); } catch { /* sem armazenamento: só não lembra a escolha */ }
  }
  return (
    <section className="space-y-4" aria-label="Previsão e simulação">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><p className="text-xs uppercase tracking-widest text-forecast">Laboratório de cenários</p>
          <h2 className="mt-1 text-xl font-semibold">Entenda a previsão antes de simular</h2></div>
        <div className="flex items-center gap-2">
          <span className="text-xs text-ink-400">Timeframe-base</span>
          <div className="flex rounded-lg border border-ink-600 p-1" role="group" aria-label="Timeframe-base">
            {TIMEFRAMES.map((tf) => (
              <button key={tf} aria-pressed={timeframe === tf} onClick={() => pick(tf)}
                className={`rounded px-4 py-1.5 text-sm ${timeframe === tf ? "bg-forecast/15 text-forecast" : "text-ink-300"}`}>{tf}</button>
            ))}
          </div>
          <span className="text-xs text-ink-400">horizonte: 1 candle</span>
        </div>
      </div>
      <div className="grid items-start gap-4 2xl:grid-cols-2">
        <div className="space-y-4">
          <PredictionPanel capital={capital} timeframe={timeframe} onPrediction={receive} />
          <ManualEntries timeframe={timeframe} />
        </div>
        <OperationCalculator />
      </div>
      <ExtremesPanel timeframe={timeframe} />
      <Card title="Análise de múltiplos timeframes" kind="forecast">
        <MultiTimeframe />
        <details className="mt-3 text-xs text-ink-400">
          <summary className="cursor-pointer text-ink-300">Como ler esta tabela</summary>
          <p className="mt-2">Cada intervalo precisa de um modelo próprio, treinado com candles já fechados. "Neutra" indica probabilidade entre 45% e 55%,
            não uma previsão de estabilidade do preço. Os horizontes são diferentes; não se faz média destes percentuais. A integração de
            contexto de outros intervalos (5m, 30m, 1h, 4h) é uma hipótese de pesquisa ainda não testada.</p>
        </details>
      </Card>
    </section>
  );
}

function OperationCalculator() {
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
    <SimulationProfilePanel />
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
