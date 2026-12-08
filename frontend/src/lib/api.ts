/** Cliente do backend FastAPI (via proxy do Vite em /api). */

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`/api${path}`, { ...init, signal: init?.signal ?? AbortSignal.timeout(30000) });
  } catch {
    throw new ApiError(0, "Backend indisponível. Inicie com: btcquant serve");
  }
  if (!r.ok) {
    let detail = `HTTP ${r.status}`;
    try {
      const body = (await r.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      /* corpo não-JSON */
    }
    throw new ApiError(r.status, detail);
  }
  return (await r.json()) as T;
}

export type CI = [number | null, number | null];

export interface FinMetrics {
  total_return_net: number | null;
  sharpe: number | null;
  sharpe_ci95: CI;
  sortino: number | null;
  max_drawdown: number | null;
  n_trades: number;
  n_long: number;
  n_short: number;
  win_rate: number | null;
  expectancy_net: number | null;
  expectancy_net_ci95: CI;
  expectancy_gross: number | null;
  avg_win: number | null;
  avg_loss: number | null;
  payoff_ratio: number | null;
  profit_factor: number | null;
  exposure: number | null;
  signal_rate: number;
  pvalue_expectancy_gt0: number | null;
  pvalue_bonferroni: number | null;
  equity_curve?: { t: number; v: number }[];
  per_fold_return?: { fold: number; return_net: number | null }[];
  monthly: { month: string; return: number | null }[];
}

export interface ModelResult {
  model: string;
  classification: {
    n: number;
    base_rate_up: number;
    accuracy: number | null;
    balanced_accuracy: number | null;
    precision_up: number | null;
    recall_up: number | null;
    f1_up: number | null;
    roc_auc: number | null;
    roc_auc_ci95: CI;
    brier: number | null;
    brier_base_rate: number | null;
    log_loss: number | null;
    ece: number | null;
    reliability: { bin: number; mean_pred: number; observed_freq: number; n: number }[];
    confusion_matrix: number[][];
  };
  regression: {
    mae: number | null;
    rmse: number | null;
    mae_zero_forecast: number | null;
    r2_oos_vs_zero: number | null;
    information_coefficient: number | null;
    ic_ci95: CI;
    sign_accuracy: number | null;
  };
  per_fold: { fold: number; test_start: string; test_end: string; roc_auc: number | null; ic: number | null }[];
  by_cost: Record<string, FinMetrics>;
  by_vol_regime: Record<string, { n_trades?: number; expectancy_net?: number; win_rate?: number; roc_auc?: number | null }>;
}

export interface Report {
  id: string;
  created_at_utc: string;
  instrument_note: string;
  config: {
    interval: string;
    horizon: number;
    higher_timeframes: string[];
    primary_cost_profile: string;
    cost_profiles: string[];
    cost_profiles_detail: Record<string, { round_trip: number }>;
    notes: string;
  };
  data: { first: string; last: string; oos_start: string; oos_end: string; oos_rows: number; holdout_start: string | null; holdout_rows: number; fingerprint: string };
  features: string[];
  target_stats: { mean_abs_fwd_return: number; median_abs_fwd_return: number; share_moves_exceeding_cost: Record<string, number> };
  multiple_testing: { configs_tested_in_this_run: number; method: string };
  models: ModelResult[];
  benchmark_buy_and_hold: Record<string, { total_return_net: number | null; sharpe: number | null; max_drawdown: number | null }>;
  holdout_evaluated: boolean;
}

export interface ReportListItem {
  id: string;
  /** Relatório que usa dados do período bloqueado: o backend não serve o conteúdo. */
  blocked?: boolean;
  created_at_utc: string;
  interval: string;
  horizon: number;
  oos_start: string;
  oos_end: string;
  holdout_evaluated: boolean;
  notes: string;
  models: { model: string; auc: number | null; expectancy_net: number | null; total_return_net: number | null }[];
}

export interface QualityResponse {
  partition: "dev";
  cutoff: string;
  report: {
    rows: number;
    first_open_time: string;
    last_open_time: string;
    duplicates: number;
    misaligned: number;
    missing_candles: number;
    gaps: { start: string; missing_candles: number }[];
    inconsistent_ohlc: number;
    nan_rows: number;
    zero_volume_candles: number;
    close_time_mismatch: number;
    structurally_ok: boolean;
  };
}

export interface PaperSummary {
  models: Record<
    string,
    {
      predictions: number;
      settled: number;
      trades: number;
      directional_accuracy: number | null;
      mae_return: number | null;
      expectancy_net: number | null;
      win_rate: number | null;
      starting_capital: number;
      capital: number;
      equity: { t: string; capital: number }[];
      sample_warning: string | null;
    }
  >;
  chain: { ok: boolean; predictions: { rows: number; ok: boolean }; outcomes: { rows: number; ok: boolean } };
}

export interface PaperRow {
  id: number;
  created_at_utc: string;
  model_id: string;
  interval: string;
  decision_time_utc: string;
  exit_time_utc: string;
  entry_price: number;
  p_up: number;
  mu: number;
  decision: "long" | "short" | "flat";
  cost_round_trip: number;
  reason: string;
  exit_price: number | null;
  net_return: number | null;
  realized_logret: number | null;
}

export interface ModelMeta {
  model_id: string;
  /** Modelo de exibição do E6 (base 5m): sempre "experimental · validação pendente". */
  experimental?: boolean;
  e6?: { auc?: number; ece?: number; economic?: Record<string, { trades?: number; mean_net_per_trade?: number }> } | null;
  /** Treinado com dados do período bloqueado. */
  blocked?: boolean;
  model_name: string;
  spec: { interval: string; horizon: number };
  trained_at_utc: string;
  train_start: string;
  train_end: string;
  cost_profile: string;
  validated_by_report: string | null;
}

export interface LivePrediction {
  /** Id da previsão guardada no backend (somente inserção), usado pela simulação manual de entrada. */
  prediction_id: number;
  model_id: string;
  model_name: string;
  interval: string;
  horizon: number;
  decision_time: string;
  exit_time: string;
  reference_close: number;
  p_up: number;
  p_down: number;
  mu: number;
  decision: "long" | "short" | "flat";
  reason: string;
  expected_gross_return: number;
  cost_round_trip: number;
  expected_net_return: number;
  limitations: string[];
  validated_by_report: string | null;
}
