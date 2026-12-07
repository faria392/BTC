import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  TickMarkType,
  createChart,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useRef, useState } from "react";
import { INTERVAL_MS, KlineFeed, serverNow, type Bar, type FeedStatus, type Interval } from "../lib/binance";
import { ReplayFeed } from "../lib/replay";
import { brt, brtDay, brtHM, brtMonth, countdown, usd } from "../lib/format";

const UP = "#26a69a";
const DOWN = "#ef5350";
const FORMING_UP = "rgba(38,166,154,0.45)";
const FORMING_DOWN = "rgba(239,83,80,0.45)";

export interface PlanLines {
  entry: number;
  stop?: number;
  target?: number;
  side: "long" | "short";
}

interface Props {
  interval: Interval;
  /** "replay" = partição autorizada via backend (padrão); "live" = Binance, só fora do período bloqueado. */
  source?: "replay" | "live";
  playing?: boolean;
  speedMs?: number;
  /** Incrementar para revelar um candle na reprodução. */
  stepToken?: number;
  showEma: boolean;
  plan?: PlanLines | null;
  /** bar = candle mais recente; prevClose = fechamento do último candle fechado anterior a ele */
  onTick?: (bar: Bar, status: FeedStatus, prevClose: number | null) => void;
}

const toSec = (ms: number) => Math.floor(ms / 1000) as UTCTimestamp;

/** EMA incremental: só sobre candles FECHADOS (o candle em formação não altera o indicador). */
function emaSeries(bars: Bar[], span: number): { time: UTCTimestamp; value: number }[] {
  const a = 2 / (span + 1);
  const out: { time: UTCTimestamp; value: number }[] = [];
  let e: number | null = null;
  for (const b of bars) {
    if (!b.closed) break;
    e = e == null ? b.close : e + a * (b.close - e);
    out.push({ time: toSec(b.time), value: e });
  }
  return out.slice(span);
}

function candle(b: Bar) {
  const up = b.close >= b.open;
  const c = b.closed ? (up ? UP : DOWN) : up ? FORMING_UP : FORMING_DOWN;
  return { time: toSec(b.time), open: b.open, high: b.high, low: b.low, close: b.close, color: c, wickColor: c, borderColor: c };
}

function prevClosedClose(bs: Bar[]): number | null {
  for (let i = bs.length - 2; i >= 0; i--) if (bs[i].closed) return bs[i].close;
  return null;
}

const volBar = (b: Bar) => ({
  time: toSec(b.time),
  value: b.volume,
  color: b.close >= b.open ? "rgba(38,166,154,0.35)" : "rgba(239,83,80,0.35)",
});

export function PriceChart({ interval, source = "replay", playing = false, speedMs = 1000, stepToken = 0, showEma, plan, onTick }: Props) {
  const replay = useRef<ReplayFeed | null>(null);
  const el = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const series = useRef<{
    c: ISeriesApi<"Candlestick">;
    v: ISeriesApi<"Histogram">;
    e9: ISeriesApi<"Line">;
    e21: ISeriesApi<"Line">;
  } | null>(null);
  const bars = useRef<Bar[]>([]);
  const lines = useRef<IPriceLine[]>([]);
  const onTickRef = useRef(onTick);
  onTickRef.current = onTick;
  const [status, setStatus] = useState<{ s: FeedStatus; d?: string }>({ s: "connecting" });
  const [legend, setLegend] = useState<Bar | null>(null);
  const [left, setLeft] = useState("");
  const statusRef = useRef<FeedStatus>("connecting");

  // criação do gráfico (uma vez)
  useEffect(() => {
    if (!el.current) return;
    const c = createChart(el.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "#0b0e14" }, textColor: "#a3acc0", fontSize: 11 },
      grid: { vertLines: { color: "#161b26" }, horzLines: { color: "#161b26" } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: "#252d40" },
      timeScale: {
        borderColor: "#252d40",
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 6,
        tickMarkFormatter: (t: Time, type: TickMarkType) => {
          const ms = (t as number) * 1000;
          if (type === TickMarkType.Year || type === TickMarkType.Month) return brtMonth(ms);
          if (type === TickMarkType.DayOfMonth) return brtDay(ms);
          return brtHM(ms);
        },
      },
      localization: { locale: "pt-BR", timeFormatter: (t: Time) => brt(t as number) + " BRT" },
    });
    const cs = c.addSeries(CandlestickSeries, { upColor: UP, downColor: DOWN, borderVisible: false, wickUpColor: UP, wickDownColor: DOWN });
    const vs = c.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "vol", lastValueVisible: false, priceLineVisible: false });
    vs.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    const e9 = c.addSeries(LineSeries, { color: "#f5b041", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    const e21 = c.addSeries(LineSeries, { color: "#5dade2", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    c.subscribeCrosshairMove((p) => {
      if (!p.time) return setLegend(null);
      const idx = bars.current.findIndex((b) => toSec(b.time) === p.time);
      setLegend(idx >= 0 ? bars.current[idx] : null);
    });
    chart.current = c;
    series.current = { c: cs, v: vs, e9, e21 };
    return () => {
      c.remove();
      chart.current = null;
      series.current = null;
    };
  }, []);

  // feed por intervalo: snapshot → setData (uma vez), depois update() incremental (preserva zoom)
  useEffect(() => {
    const s = series.current;
    if (!s) return;
    bars.current = [];
    s.c.setData([]);
    s.v.setData([]);
    s.e9.setData([]);
    s.e21.setData([]);
    let first = true;
    const refreshEma = () => {
      s.e9.setData(emaSeries(bars.current, 9));
      s.e21.setData(emaSeries(bars.current, 21));
    };
    const handlers = {
      onSnapshot: (bs: Bar[]) => {
        bars.current = bs;
        s.c.setData(bs.map(candle));
        s.v.setData(bs.map(volBar));
        refreshEma();
        if (first) {
          chart.current?.timeScale().setVisibleLogicalRange({ from: bs.length - 150, to: bs.length + 5 });
          first = false;
        }
        const last = bs.at(-1);
        if (last) onTickRef.current?.(last, statusRef.current, prevClosedClose(bs));
      },
      onBar: (b: Bar) => {
        const arr = bars.current;
        const last = arr.at(-1);
        if (last && b.time === last.time) arr[arr.length - 1] = b;
        else if (!last || b.time > last.time) arr.push(b);
        else return;
        if (arr.length > 5000) arr.splice(0, arr.length - 5000);
        s.c.update(candle(b));
        s.v.update(volBar(b));
        if (b.closed) refreshEma();
        onTickRef.current?.(b, statusRef.current, prevClosedClose(arr));
      },
      onStatus: (st: FeedStatus, d?: string) => {
        statusRef.current = st;
        setStatus({ s: st, d });
      },
    };
    const feed = source === "live" ? new KlineFeed(interval, handlers) : new ReplayFeed(handlers);
    replay.current = feed instanceof ReplayFeed ? feed : null;
    void feed.start();
    return () => { feed.stop(); replay.current = null; };
  }, [interval, source]);

  useEffect(() => { replay.current?.setSpeed(speedMs); }, [speedMs, source, interval]);
  useEffect(() => { replay.current?.setPlaying(playing); }, [playing, source, interval]);
  useEffect(() => { if (stepToken) replay.current?.step(); }, [stepToken]);

  useEffect(() => {
    series.current?.e9.applyOptions({ visible: showEma });
    series.current?.e21.applyOptions({ visible: showEma });
  }, [showEma]);

  // linhas de entrada / stop / alvo (cenário hipotético)
  useEffect(() => {
    const s = series.current;
    if (!s) return;
    lines.current.forEach((l) => s.c.removePriceLine(l));
    lines.current = [];
    if (!plan) return;
    const add = (price: number, color: string, title: string) =>
      lines.current.push(s.c.createPriceLine({ price, color, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title }));
    add(plan.entry, "#a78bfa", `Entrada hipotética (${plan.side === "long" ? "compra" : "venda"})`);
    if (plan.stop) add(plan.stop, DOWN, "Stop");
    if (plan.target) add(plan.target, UP, "Alvo");
  }, [plan]);

  // contagem regressiva para o fechamento do candle (relógio da Binance)
  useEffect(() => {
    if (source !== "live") return setLeft("");
    const step = INTERVAL_MS[interval];
    const id = window.setInterval(() => {
      const now = serverNow();
      setLeft(countdown(step - (now % step)));
    }, 250);
    return () => window.clearInterval(id);
  }, [interval, source]);

  const shown = legend ?? bars.current.at(-1) ?? null;
  const statusText: Record<FeedStatus, string> = {
    connecting: "conectando…",
    live: "ao vivo",
    reconnecting: "reconectando",
    stale: "dados parados",
    stopped: "parado",
    error: "erro",
    replay: "reprodução histórica",
    paused: "reprodução pausada",
    ended: "reprodução encerrada",
  };
  const dot = status.s === "live" ? "bg-up" : status.s === "error" ? "bg-down" : "bg-hypothetical";

  return (
    <div className="relative flex h-full flex-col">
      <div className="pointer-events-none absolute left-3 top-2 z-10 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <span className="flex items-center gap-1.5 text-ink-300">
          <span className={`h-2 w-2 rounded-full ${dot}`} />
          {statusText[status.s]}
          {status.d ? ` · ${status.d}` : ""}
        </span>
        {shown && (
          <span className="num text-ink-300">
            {brt(shown.time)} · A <b className="text-ink-100">{usd(shown.open)}</b> M <b className="text-ink-100">{usd(shown.high)}</b> m{" "}
            <b className="text-ink-100">{usd(shown.low)}</b> F <b className={shown.close >= shown.open ? "text-up" : "text-down"}>{usd(shown.close)}</b>
            {!shown.closed && <span className="ml-1.5 text-hypothetical">(em formação)</span>}
          </span>
        )}
      </div>
      {source === "live" && <div className="pointer-events-none absolute right-16 top-2 z-10 text-xs text-ink-300">
        fecha em <span className="num font-semibold text-ink-100">{left}</span>
      </div>}
      <div ref={el} className="min-h-0 flex-1" />
    </div>
  );
}
