/** Simulação manual de entrada vinculada à previsão (backend /api/manual). Nenhuma ordem real; nenhum capital. */
import { api } from "./api";

/** Timeframes-base com fluxo de previsão e simulação. Cada um exige um modelo próprio (nunca o de outro timeframe). */
export type Timeframe = "5m" | "15m";
export const TIMEFRAMES: Timeframe[] = ["5m", "15m"];
export const TF_MINUTES: Record<Timeframe, number> = { "5m": 5, "15m": 15 };

export interface ManualEntry {
  id: number;
  status: "em andamento" | "aguardando dados" | "encerrada";
  kind: "compra" | "acompanhamento";
  version: string;
  interval: Timeframe;
  horizon_candles: number;
  /** Sempre "restante do candle em andamento": a previsão é a da abertura, não uma nova para o tempo restante. */
  scope: string;
  next_full_candle_prediction_at: string;
  click_time: string;
  entry_time: string;
  entry_price: number;
  target_open: string;
  exit_time: string;
  duration_s: number;
  predicted_direction: "alta" | "baixa";
  model_decision: "long" | "short" | "flat";
  fee_bps: number;
  slippage_bps: number;
  prediction: { id: number; model_id: string; model_name: string | null; made_at: string; p_up: number; mu: number | null; decision: string; made_at_candle_open: boolean };
  result: null | {
    exit_price: number; observed_direction: "alta" | "baixa" | "empate"; hit: "acerto" | "erro" | "empate";
    gross: number | null; net: number | null; costs: number | null; resolved_at: string;
  };
}

export interface ManualSummary {
  total: number; closed: number; pending: number; in_progress: number; awaiting_data: number;
  hits: number; misses: number; ties: number; hit_rate: number | null;
  buys_closed: number; buys_net_positive: number; mean_net_per_buy: number | null; mean_gross_per_buy: number | null;
  tracking_closed: number;
}

export interface ManualList {
  interval: Timeframe | null;
  entries: ManualEntry[];
  summary: ManualSummary;
  note: string | null;
  conventions: { version: string; fee_bps_per_side: number; slippage_bps_per_side: number };
}

export const manual = {
  list: (interval?: Timeframe) => api<ManualList>(`/manual/entries${interval ? `?interval=${interval}` : ""}`),
  enter: (prediction_id: number) =>
    api<ManualEntry>("/manual/entries", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-BQL-Client": "1" },
      body: JSON.stringify({ prediction_id }),
    }),
};

/** Avisa o histórico de que uma simulação nova foi registrada. */
export const MANUAL_EVENT = "bql:manual-entry";
