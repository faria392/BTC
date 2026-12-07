import { useCallback, useState } from "react";
import { PriceChart, type PlanLines } from "../components/PriceChart";
import { ForecastWorkspace } from "../components/ForecastWorkspace";
import { Card, Notice, Stat } from "../components/ui";
import { INTERVALS, type Bar, type FeedStatus, type Interval } from "../lib/binance";
import { brt, brtTime, pct, usd } from "../lib/format";
import { BLOCK_MESSAGE, LIVE_DEVIATION_NOTE, blockActive, liveAllowed as liveAllowedNow } from "../lib/blocked";
import { REPLAY_INTERVALS } from "../lib/replay";
import type { LivePrediction } from "../lib/api";

export function Market({ capital }: { capital: number }) {
  const [interval, setInterval] = useState<Interval>("15m");
  const [showEma, setShowEma] = useState(true);
  const [last, setLast] = useState<{ bar: Bar; at: number; prevClose?: number } | null>(null);
  const [plan, setPlan] = useState<PlanLines | null>(null);
  const [predInterval, setPredInterval] = useState<string | null>(null);
  const liveAllowed = liveAllowedNow();
  const [source, setSource] = useState<"replay" | "live">(liveAllowed ? "live" : "replay");
  const [playing, setPlaying] = useState(false);
  const [speedMs, setSpeedMs] = useState(1000);
  const [stepToken, setStepToken] = useState(0);
  const live = source === "live" && liveAllowed;
  const allowed: readonly Interval[] = live ? INTERVALS : REPLAY_INTERVALS;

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
          <div className="flex rounded border border-ink-700" aria-label="Fonte dos candles">
            <button aria-pressed={!live} onClick={() => { setSource("replay"); setInterval("15m"); setLast(null); }}
              className={`px-2.5 py-1 text-xs ${!live ? "bg-historical/15 text-historical" : "text-ink-400 hover:text-ink-100"}`}>Reprodução histórica</button>
            <button aria-pressed={live} disabled={!liveAllowed} title={liveAllowed ? undefined : BLOCK_MESSAGE}
              onClick={() => { setSource("live"); setPlaying(false); setLast(null); }}
              className={`px-2.5 py-1 text-xs disabled:cursor-not-allowed disabled:opacity-40 ${live ? "bg-ink-700 text-ink-100" : "text-ink-400 hover:text-ink-100"}`}>Ao vivo</button>
          </div>
          <div className="flex rounded border border-ink-700">
            {INTERVALS.map((iv) => (
              <button
                key={iv}
                disabled={!allowed.includes(iv)}
                title={allowed.includes(iv) ? undefined : "A partição autorizada só tem candles de 15m."}
                onClick={() => { setInterval(iv); setLast(null); }}
                className={`px-2.5 py-1 text-xs disabled:cursor-not-allowed disabled:opacity-30 ${iv === interval ? "bg-ink-700 text-ink-100" : "text-ink-400 hover:text-ink-100"}`}
              >
                {iv}
              </button>
            ))}
          </div>
          {!live && <div className="flex items-center gap-1.5">
            <button onClick={() => setPlaying((p) => !p)} className="rounded border border-ink-700 px-2.5 py-1 text-xs text-ink-100 hover:bg-ink-800">{playing ? "Pausar" : "Reproduzir"}</button>
            <button onClick={() => setStepToken((t) => t + 1)} disabled={playing} className="rounded border border-ink-700 px-2.5 py-1 text-xs text-ink-100 hover:bg-ink-800 disabled:opacity-40">+1 candle</button>
            <select aria-label="Velocidade da reprodução" value={speedMs} onChange={(e) => setSpeedMs(Number(e.target.value))}
              className="rounded border border-ink-700 bg-ink-850 px-1.5 py-1 text-xs">
              <option value={3000}>1 candle / 3 s</option>
              <option value={1000}>1 candle / s</option>
              <option value={250}>4 candles / s</option>
            </select>
          </div>}
          <label className="flex items-center gap-1.5 text-xs text-ink-300">
            <input type="checkbox" checked={showEma} onChange={(e) => setShowEma(e.target.checked)} />
            EMA 9 / 21
          </label>
          <span className="ml-auto text-xs text-ink-400">Horário de Brasília{live ? " · candle translúcido = em formação" : " · candles fechados antes de 01/12/2025"}</span>
        </div>
        <div className="min-h-0 flex-1">
          <PriceChart interval={live ? interval : "15m"} source={live ? "live" : "replay"} playing={playing} speedMs={speedMs} stepToken={stepToken}
            showEma={showEma} plan={live && predInterval === interval ? plan : null} onTick={onTick} />
        </div>
      </div>
      <div className="space-y-3 overflow-y-auto">
        <Card title={live ? "Mercado" : "Reprodução histórica"} kind={live ? "observed" : "historical"}>
          <div className="grid grid-cols-2 gap-4">
            <Stat label={live ? "Cotação" : "Fechamento do candle"} value={last ? usd(last.bar.close) : "—"} hint="USDT" />
            <Stat
              label="Var. desde último fechamento"
              value={pct(chg, 3, true)}
              tone={chg == null ? undefined : chg >= 0 ? "up" : "down"}
            />
            <Stat label="Timeframe" value={interval} />
            {live
              ? <Stat label="Última atualização" value={last ? brtTime(last.at) : "—"} hint="horário local de recebimento" />
              : <Stat label="Candle reproduzido" value={last ? brt(last.bar.time) : "—"} hint="início do candle, BRT" />}
          </div>
        </Card>
        {predInterval && predInterval !== interval && (
          <Notice tone="warn">
            A previsão foi feita no timeframe {predInterval}; o gráfico mostra {interval}.
          </Notice>
        )}
        {!liveAllowed && <Notice tone="warn">{BLOCK_MESSAGE}</Notice>}
        {live && blockActive() && <Notice tone="warn">{LIVE_DEVIATION_NOTE}</Notice>}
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

