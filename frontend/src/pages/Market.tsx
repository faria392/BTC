import { useCallback, useState } from "react";
import { PriceChart, type PlanLines } from "../components/PriceChart";
import { ForecastWorkspace } from "../components/ForecastWorkspace";
import { Card, Notice, Stat } from "../components/ui";
import { INTERVALS, type Bar, type FeedStatus, type Interval } from "../lib/binance";
import { brtTime, pct, usd } from "../lib/format";
import type { LivePrediction } from "../lib/api";

export function Market({ capital }: { capital: number }) {
  const [interval, setInterval] = useState<Interval>("15m");
  const [showEma, setShowEma] = useState(true);
  const [last, setLast] = useState<{ bar: Bar; at: number; prevClose?: number } | null>(null);
  const [plan, setPlan] = useState<PlanLines | null>(null);
  const [predInterval, setPredInterval] = useState<string | null>(null);

  const onTick = useCallback((bar: Bar, _s: FeedStatus, prevClose: number | null) => {
    setLast({ bar, at: Date.now(), prevClose: prevClose ?? undefined });
  }, []);

  const onPrediction = useCallback((p: LivePrediction | null) => {
    setPredInterval(p?.interval ?? null);
    setPlan(p && p.decision !== "flat" ? { entry: p.reference_close, side: p.decision } : null);
  }, []);

  const chg = last?.prevClose ? last.bar.close / last.prevClose - 1 : null;
  return (
    <div className="space-y-5">
    <div className="grid min-h-0 grid-cols-1 gap-3 xl:grid-cols-[1fr_320px]">
      <div className="flex min-h-[560px] flex-col rounded-lg border border-ink-700 bg-ink-950">
        <div className="flex flex-wrap items-center gap-3 border-b border-ink-700 px-3 py-2">
          <span className="font-semibold">BTC/USDT</span>
          <span className="text-xs text-ink-400">Binance spot</span>
          <div className="flex rounded border border-ink-700">
            {INTERVALS.map((iv) => (
              <button
                key={iv}
                onClick={() => { setInterval(iv); setLast(null); }}
                className={`px-2.5 py-1 text-xs ${iv === interval ? "bg-ink-700 text-ink-100" : "text-ink-400 hover:text-ink-100"}`}
              >
                {iv}
              </button>
            ))}
          </div>
          <label className="flex items-center gap-1.5 text-xs text-ink-300">
            <input type="checkbox" checked={showEma} onChange={(e) => setShowEma(e.target.checked)} />
            EMA 9 / 21
          </label>
          <span className="ml-auto text-xs text-ink-400">Horário de Brasília · candle translúcido = em formação</span>
        </div>
        <div className="min-h-0 flex-1">
          <PriceChart interval={interval} showEma={showEma} plan={predInterval === interval ? plan : null} onTick={onTick} />
        </div>
      </div>
      <div className="space-y-3 overflow-y-auto">
        <Card title="Mercado" kind="observed">
          <div className="grid grid-cols-2 gap-4">
            <Stat label="Cotação" value={last ? usd(last.bar.close) : "—"} hint="USDT" />
            <Stat
              label="Var. desde último fechamento"
              value={pct(chg, 3, true)}
              tone={chg == null ? undefined : chg >= 0 ? "up" : "down"}
            />
            <Stat label="Timeframe" value={interval} />
            <Stat label="Última atualização" value={last ? brtTime(last.at) : "—"} hint="horário local de recebimento" />
          </div>
        </Card>
        {predInterval && predInterval !== interval && (
          <Notice tone="warn">
            A previsão foi feita no timeframe {predInterval}; o gráfico mostra {interval}.
          </Notice>
        )}
        <Notice>
          Este gráfico mostra BTC/USDT spot da Binance. O CFD de Bitcoin da Mitrade é outro instrumento: preço, spread, financiamento
          overnight e execução diferem.
        </Notice>
      </div>
    </div>
    <ForecastWorkspace capital={capital} onPrediction={onPrediction} />
    </div>
  );
}

