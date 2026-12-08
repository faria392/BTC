import { useCallback, useState } from "react";
import type { LivePrediction } from "../lib/api";
import { PredictionPanel } from "./PredictionPanel";
import { MultiTimeframe } from "./MultiTimeframe";
import { ExtremesPanel } from "./ExtremesPanel";
import { ManualEntries } from "./ManualEntries";
import { TIMEFRAMES, type Timeframe } from "../lib/manual";
import { Card } from "./ui";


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
        <PredictionPanel capital={capital} timeframe={timeframe} onPrediction={receive} />
        <ManualEntries timeframe={timeframe} />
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
