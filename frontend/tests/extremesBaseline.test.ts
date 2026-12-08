// Estimativa empírica B1b (desvio D2). Rodar: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { empiricalExtremes, quantile } from "../src/lib/extremesBaseline.ts";

const STEP = 15 * 60_000;
type Bar = { time: number; open: number; high: number; low: number; close: number; volume: number; closed: boolean };

function series(n: number, f: (i: number) => [number, number, number, number]): Bar[] {
  return Array.from({ length: n }, (_, i) => {
    const [open, high, low, close] = f(i);
    return { time: Date.UTC(2026, 0, 1) + i * STEP, open, high, low, close, volume: 1, closed: i < n - 1 };
  });
}

test("quantil tipo 7", () => {
  assert.equal(quantile([1, 2, 3, 4, 5], 0.5), 3);
  assert.equal(quantile([0, 10], 0.1), 1);
  assert.equal(quantile([7], 0.9), 7);
});

test("usa só os 672 candles fechados anteriores e congela no candle em formação", () => {
  // u alterna 0,1% e 0,3%; candle atual tem pavio enorme, que não pode influenciar a estimativa
  const bars = series(800, (i) => i === 799 ? [100, 150, 50, 100] : [100, i % 2 ? 100.3 : 100.1, 99.8, 100]);
  const e = empiricalExtremes(bars)!;
  assert.equal(e.n, 672);
  assert.equal(e.T, bars[799].time);
  assert.equal(e.end, bars[799].time + STEP);
  assert.equal(e.open, 100);
  assert.ok(e.u.q90 < 0.0031 && e.u.q10 > 0.0009);
  assert.ok(Math.abs(e.d.q50 + 0.002) < 1e-9);
});

test("coerência: u ≥ 0, d ≤ 0, d ≤ r ≤ u e quantis ordenados", () => {
  const bars = series(700, (i) => {
    const o = 100 + Math.sin(i), c = o * (1 + 0.002 * Math.cos(i * 1.7));
    return [o, Math.max(o, c) * 1.001, Math.min(o, c) * 0.998, c];
  });
  const e = empiricalExtremes(bars)!;
  for (const k of ["q10", "q50", "q90"] as const) {
    assert.ok(e.u[k] >= 0 && e.d[k] <= 0 && e.d[k] <= e.r[k] && e.r[k] <= e.u[k]);
  }
  for (const t of [e.u, e.d, e.r]) assert.ok(t.q10 <= t.q50 && t.q50 <= t.q90);
});

test("sem candle em formação ou com dados insuficientes: null", () => {
  const ok = (i: number): [number, number, number, number] => [100, 100.2, 99.8, 100];
  const closedOnly = series(700, ok).map((b) => ({ ...b, closed: true }));
  assert.equal(empiricalExtremes(closedOnly), null);
  assert.equal(empiricalExtremes(series(500, ok)), null); // < 90% da janela
});
