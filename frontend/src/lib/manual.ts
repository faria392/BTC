/** Simulação manual de entrada vinculada à previsão (backend /api/manual). Nenhuma ordem real; nenhum capital. */
import { api } from "./api";

export interface ManualEntry {
  id: number;
  status: "em andamento" | "aguardando dados" | "encerrada";
  kind: "compra" | "acompanhamento";
  version: string;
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
  entries: ManualEntry[];
  summary: ManualSummary;
  note: string | null;
  conventions: { version: string; fee_bps_per_side: number; slippage_bps_per_side: number };
}

export const manual = {
  list: () => api<ManualList>("/manual/entries"),
  enter: (prediction_id: number) =>
    api<ManualEntry>("/manual/entries", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-BQL-Client": "1" },
      body: JSON.stringify({ prediction_id }),
    }),
};

/** Avisa o histórico de que uma simulação nova foi registrada. */
export const MANUAL_EVENT = "bql:manual-entry";
