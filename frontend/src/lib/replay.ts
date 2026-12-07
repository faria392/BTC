/**
 * Reprodução histórica: candles de 15m da partição autorizada (fechamento < 2025-12-01), servidos pelo
 * backend em /api/candles. Nenhuma consulta à Binance. Mesma interface de handlers do KlineFeed.
 */
import { api } from "./api";
import { BLOCK_START_MS } from "./blocked";
import type { Bar, FeedHandlers } from "./binance";

interface ApiBar { time: number; open: number; high: number; low: number; close: number; volume: number; valid: boolean }

export const REPLAY_INTERVALS = ["15m"] as const;
const HISTORY = 4000; // candles carregados
const WARM = 1000; // candles visíveis no início

export class ReplayFeed {
  private bars: Bar[] = [];
  private cursor = 0;
  private timer: number | undefined;
  private stopped = false;
  private playing = false;
  private speedMs = 1000;

  constructor(private h: FeedHandlers) {}

  async start(): Promise<void> {
    this.h.onStatus("connecting", "carregando partição autorizada");
    try {
      const raw = await api<ApiBar[]>(`/candles?interval=15m&limit=${HISTORY}`);
      if (this.stopped) return;
      this.bars = raw
        .filter((b) => b.valid && b.time * 1000 + 900_000 <= BLOCK_START_MS) // defesa extra: só candles fechados antes do bloqueio
        .map((b) => ({ time: b.time * 1000, open: b.open, high: b.high, low: b.low, close: b.close, volume: b.volume, closed: true }));
      if (!this.bars.length) throw new Error("Partição autorizada vazia.");
      this.cursor = Math.min(WARM, this.bars.length);
      this.h.onSnapshot(this.bars.slice(0, this.cursor));
      this.h.onStatus("paused", "reprodução histórica");
    } catch (e) {
      if (!this.stopped) this.h.onStatus("error", e instanceof Error ? e.message : String(e));
    }
  }

  /** Revela o próximo candle fechado. Retorna false no fim da partição. */
  step(): boolean {
    if (this.stopped || this.cursor >= this.bars.length) {
      if (!this.stopped) { this.setPlaying(false); this.h.onStatus("ended", "fim da partição autorizada (30/11/2025)"); }
      return false;
    }
    this.h.onBar(this.bars[this.cursor++]);
    return true;
  }

  setPlaying(on: boolean): void {
    this.playing = on;
    window.clearInterval(this.timer);
    this.timer = undefined;
    if (on && !this.stopped && this.bars.length) {
      this.h.onStatus("replay", "reprodução histórica");
      this.timer = window.setInterval(() => this.step(), this.speedMs);
    } else if (!this.stopped && this.bars.length && this.cursor < this.bars.length) {
      this.h.onStatus("paused", "reprodução histórica");
    }
  }

  setSpeed(ms: number): void {
    this.speedMs = ms;
    if (this.playing) this.setPlaying(true);
  }

  stop(): void {
    this.stopped = true;
    window.clearInterval(this.timer);
    this.h.onStatus("stopped");
  }
}
