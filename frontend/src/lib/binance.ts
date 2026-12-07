/**
 * Feed de candles da Binance (BTC/USDT spot) para o gráfico ao vivo.
 *
 * Corrige problemas da v5:
 * - "fechado" vem do campo `x` do WebSocket ou do horário do SERVIDOR (não do relógio local);
 * - reconexão automática com backoff exponencial e backfill REST das lacunas;
 * - cada instância é presa a um intervalo: trocar o timeframe destrói o feed antigo,
 *   então candles de intervalos diferentes nunca se misturam;
 * - detecção de dados parados (sem mensagens por tempo demais).
 */

import { BLOCK_END_MS, BlockedPeriodError, LIVE_DISPLAY_RELEASED, assertLiveAllowed } from "./blocked";

export const INTERVALS = ["1m", "5m", "15m", "30m", "1h", "4h"] as const;
export type Interval = (typeof INTERVALS)[number];

export const INTERVAL_MS: Record<Interval, number> = {
  "1m": 60_000,
  "5m": 300_000,
  "15m": 900_000,
  "30m": 1_800_000,
  "1h": 3_600_000,
  "4h": 14_400_000,
};

const REST = "https://data-api.binance.vision";
const WS = "wss://data-stream.binance.vision/ws";
const SYMBOL = "BTCUSDT";

export interface Bar {
  time: number; // abertura, ms UTC
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  closed: boolean;
}

export type FeedStatus = "connecting" | "live" | "reconnecting" | "stale" | "stopped" | "error" | "replay" | "paused" | "ended";

export interface FeedHandlers {
  onSnapshot: (bars: Bar[]) => void;
  onBar: (bar: Bar) => void;
  onStatus: (status: FeedStatus, detail?: string) => void;
}

type RawKline = [number, string, string, string, string, string, number, ...unknown[]];

function parseRest(k: RawKline, serverNow: number): Bar {
  return {
    time: k[0],
    open: +k[1],
    high: +k[2],
    low: +k[3],
    close: +k[4],
    volume: +k[5],
    closed: k[6] < serverNow,
  };
}

let clockOffsetMs = 0;
/** Horário corrigido pelo relógio da Binance (para contagem regressiva e "fechado"). */
export const serverNow = () => Date.now() + clockOffsetMs;

export async function syncClock(): Promise<void> {
  assertLiveAllowed();
  const t0 = Date.now();
  const r = await fetch(`${REST}/api/v3/time`, { signal: AbortSignal.timeout(8000) });
  const { serverTime } = (await r.json()) as { serverTime: number };
  const t1 = Date.now();
  clockOffsetMs = serverTime - (t0 + t1) / 2;
}

export async function fetchKlines(interval: Interval, opts: { startTime?: number; limit?: number } = {}): Promise<Bar[]> {
  assertLiveAllowed();
  const limit = opts.limit ?? 1000;
  // Sem o desvio D1, nunca pede candles do período bloqueado, nem depois que ele termina.
  const wanted = opts.startTime ?? Date.now() - limit * INTERVAL_MS[interval];
  const start = LIVE_DISPLAY_RELEASED ? wanted : Math.max(wanted, BLOCK_END_MS);
  const params = new URLSearchParams({ symbol: SYMBOL, interval, limit: String(limit), startTime: String(start) });
  const r = await fetch(`${REST}/api/v3/klines?${params}`, { signal: AbortSignal.timeout(15000) });
  if (r.status === 429 || r.status === 418) throw new Error(`Limite da Binance (HTTP ${r.status})`);
  if (!r.ok) throw new Error(`Binance HTTP ${r.status}`);
  const now = serverNow();
  return ((await r.json()) as RawKline[]).map((k) => parseRest(k, now));
}

export class KlineFeed {
  private ws: WebSocket | null = null;
  private stopped = false;
  private attempt = 0;
  private lastBarTime = 0;
  private lastMsgAt = 0;
  private watchdog: number | undefined;
  private retryTimer: number | undefined;

  constructor(private interval: Interval, private h: FeedHandlers) {}

  async start(): Promise<void> {
    this.h.onStatus("connecting");
    try {
      assertLiveAllowed();
      await syncClock().catch(() => undefined); // sem sincronização: usa relógio local
      const bars = await fetchKlines(this.interval);
      if (this.stopped) return;
      this.lastBarTime = bars.at(-1)?.time ?? 0;
      this.h.onSnapshot(bars);
      this.open();
      this.watchdog = window.setInterval(() => this.checkStale(), 5000);
    } catch (e) {
      if (this.stopped) return;
      this.h.onStatus("error", e instanceof Error ? e.message : String(e));
      if (e instanceof BlockedPeriodError) return; // bloqueio: sem novas tentativas
      this.scheduleReconnect(true);
    }
  }

  stop(): void {
    this.stopped = true;
    window.clearInterval(this.watchdog);
    window.clearTimeout(this.retryTimer);
    if (this.ws) {
      this.ws.onclose = null;
      this.ws.close();
    }
    this.ws = null;
    this.h.onStatus("stopped");
  }

  private open(): void {
    assertLiveAllowed();
    const ws = new WebSocket(`${WS}/${SYMBOL.toLowerCase()}@kline_${this.interval}`);
    this.ws = ws;
    ws.onopen = () => {
      this.attempt = 0;
      this.lastMsgAt = Date.now();
      this.h.onStatus("live");
    };
    ws.onmessage = (ev) => {
      this.lastMsgAt = Date.now();
      const msg = JSON.parse(ev.data as string) as { k?: Record<string, unknown> };
      const k = msg.k;
      if (!k || k.i !== this.interval || k.s !== SYMBOL) return; // nunca mistura intervalos
      const bar: Bar = {
        time: k.t as number,
        open: +(k.o as string),
        high: +(k.h as string),
        low: +(k.l as string),
        close: +(k.c as string),
        volume: +(k.v as string),
        closed: k.x as boolean,
      };
      if (bar.time < this.lastBarTime) return; // mensagem atrasada
      this.lastBarTime = bar.time;
      this.h.onBar(bar);
    };
    ws.onerror = () => ws.close();
    ws.onclose = () => {
      if (!this.stopped) this.scheduleReconnect(false);
    };
  }

  private scheduleReconnect(full: boolean): void {
    const delay = Math.min(30_000, 1000 * 2 ** this.attempt++);
    this.h.onStatus("reconnecting", `nova tentativa em ${Math.round(delay / 1000)}s`);
    this.retryTimer = window.setTimeout(async () => {
      if (this.stopped) return;
      if (full || !this.lastBarTime) return void this.start();
      try {
        // backfill: tudo desde o último candle conhecido (inclusive, para fechá-lo)
        const bars = await fetchKlines(this.interval, { startTime: this.lastBarTime });
        if (this.stopped) return;
        for (const b of bars) this.h.onBar(b);
        this.lastBarTime = bars.at(-1)?.time ?? this.lastBarTime;
        this.open();
      } catch {
        this.scheduleReconnect(false);
      }
    }, delay);
  }

  private checkStale(): void {
    if (this.ws?.readyState === WebSocket.OPEN && Date.now() - this.lastMsgAt > 20_000) {
      this.h.onStatus("stale", "sem mensagens há mais de 20s; reconectando");
      this.ws.close(); // dispara reconexão + backfill
    }
  }
}
