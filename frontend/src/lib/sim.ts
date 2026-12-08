/** Cliente do paper trading com dinheiro fictício (backend /api/sim). Nenhuma ordem real. */
import { api } from "./api";

export type SimMode = "synthetic" | "replay" | "prospective";

export interface SimConfig {
  engine_version: string;
  forecast_version: string;
  warmup_candles: number;
  modes: Record<SimMode, { available: boolean; label: string; note: string; first_start?: string | null; last_start?: string | null }>;
  policies: { id: string; version: string; label: string; modes: SimMode[] }[];
  defaults: { initial_cash: number; stake: number; fee_bps: number; slippage_bps: number; hold_candles: number };
}

export interface SimSessionRow {
  id: string; created_at_utc: string; mode: SimMode; policy_id: string; policy_version: string;
  forecast_version: string; engine_version: string; status: "running" | "paused" | "finished" | "closed";
  cursor: number; n_candles: number;
}

export interface SimTrade {
  trade_no: number; entry_time: string; entry_price: number; qty: number;
  exit_time: string | null; exit_price: number | null; costs: number; pnl: number | null;
}

export interface SimSummary {
  session: SimSessionRow & { params: SimConfig["defaults"]; source: Record<string, unknown> };
  equity: number; cash: number;
  position: { qty: number; entry_price: number; entry_time: string; cost: number; mark: number | null } | null;
  realized_pnl: number; unrealized_pnl: number; costs_total: number; fees_total: number; slippage_total: number;
  max_drawdown: number; trades: SimTrade[]; decision_counts: Record<string, number>;
  equity_curve: { t: string; v: number }[];
}

export interface Q3 { q10: number; q50: number; q90: number }
export interface SimDecision {
  seq: number; kind: "candle" | "exit" | "close"; candle_index: number; candle_time: string; recorded_at_utc: string;
  data_source: string; forecast_version: string; policy_version: string; action: string; reason: string;
  ref_price: number | null;
  forecast: { method: string; validated: boolean; window_candles: number; u: Q3; d: Q3; r: Q3 } | null;
  realized: { u: number; d: number; r: number } | null;
}

const POST = { method: "POST", headers: { "Content-Type": "application/json", "X-BQL-Client": "1" } } as const;
const post = <T,>(path: string, body: unknown) => api<T>(path, { ...POST, body: JSON.stringify(body) });

export const sim = {
  config: () => api<SimConfig>("/sim/config"),
  sessions: () => api<SimSessionRow[]>("/sim/sessions"),
  summary: (id: string) => api<SimSummary>(`/sim/sessions/${id}`),
  create: (body: Record<string, unknown>) => post<SimSummary>("/sim/sessions", body),
  advance: (id: string, expected_cursor: number, steps: number) =>
    post<{ applied: number; conflict: boolean; cursor?: number; summary: SimSummary }>(`/sim/sessions/${id}/advance`, { expected_cursor, steps }),
  status: (id: string, action: "start" | "pause" | "close") => post<SimSummary>(`/sim/sessions/${id}/status`, { action }),
  decisions: (id: string, onlyRejected: boolean) =>
    api<SimDecision[]>(`/sim/sessions/${id}/decisions?limit=300&only_rejected=${onlyRejected}`),
};

export const STATUS_LABEL: Record<SimSessionRow["status"], string> = {
  running: "em execução", paused: "pausada", finished: "fim dos dados", closed: "encerrada",
};

export const MODE_LABEL: Record<SimMode, string> = { synthetic: "Sintético", replay: "Replay histórico", prospective: "Prospectivo" };
