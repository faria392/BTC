/**
 * Estimativa empírica NÃO VALIDADA dos extremos do candle de 15m (baseline B1b de docs/PREREG_E4_EXTREMES.md):
 * quantis de u = high/open − 1, d = low/open − 1 e r = close/open − 1 nos últimos 672 candles FECHADOS (7 dias)
 * antes do candle atual. Nada é ajustado aos dados. Não é o modelo do E4; a cobertura ainda não foi testada (desvio D2).
 */
import type { Bar } from "./binance";

export const B1B_WINDOW = 672;
const STEP_MS = 15 * 60_000;

export interface Q3 { q10: number; q50: number; q90: number }
export interface EmpiricalExtremes {
  T: number; // início do candle previsto (ms UTC)
  end: number; // fim do candle previsto
  open: number; // abertura observada
  n: number; // candles usados
  u: Q3; d: Q3; r: Q3;
}

/** Quantil com interpolação linear (tipo 7). `sorted` em ordem crescente, não vazio. */
export function quantile(sorted: number[], p: number): number {
  const h = (sorted.length - 1) * p;
  const lo = Math.floor(h);
  const hi = Math.min(lo + 1, sorted.length - 1);
  return sorted[lo] + (h - lo) * (sorted[hi] - sorted[lo]);
}

const q3 = (xs: number[]): Q3 => {
  const s = [...xs].sort((a, b) => a - b);
  return { q10: quantile(s, 0.1), q50: quantile(s, 0.5), q90: quantile(s, 0.9) };
};

/**
 * `bars`: candles de 15m em ordem crescente; o último, se ainda não fechado, é o candle previsto.
 * Retorna null se não houver candle em formação ou se faltarem dados (menos de 90% da janela).
 */
export function empiricalExtremes(bars: Bar[], window = B1B_WINDOW): EmpiricalExtremes | null {
  const current = bars.at(-1);
  if (!current || current.closed || !(current.open > 0)) return null;
  const since = current.time - window * STEP_MS;
  const past = bars.filter((b) => b.closed && b.time < current.time && b.time >= since &&
    b.open > 0 && b.high >= Math.max(b.open, b.close) && b.low <= Math.min(b.open, b.close)).slice(-window);
  if (past.length < 0.9 * window) return null;
  const u = q3(past.map((b) => b.high / b.open - 1));
  const d = q3(past.map((b) => b.low / b.open - 1));
  const r = q3(past.map((b) => b.close / b.open - 1));
  // Coerência (seção 5.2): u ≥ 0, d ≤ 0 e d ≤ r ≤ u. Valem por construção; a fixação é só defensiva.
  for (const k of ["q10", "q50", "q90"] as const) {
    u[k] = Math.max(u[k], 0);
    d[k] = Math.min(d[k], 0);
    r[k] = Math.min(Math.max(r[k], d[k]), u[k]);
  }
  return { T: current.time, end: current.time + STEP_MS, open: current.open, n: past.length, u, d, r };
}
