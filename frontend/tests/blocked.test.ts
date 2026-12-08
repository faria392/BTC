// Período bloqueado 2025-12-01 → 2026-12-31 no frontend. Rodar: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { BLOCK_END_MS, BLOCK_START_MS, BlockedPeriodError, LIVE_DISPLAY_RELEASED, assertLiveAllowed, blockActive, liveAllowed } from "../src/lib/blocked.ts";

test("limites do bloqueio", () => {
  assert.equal(new Date(BLOCK_START_MS).toISOString(), "2025-12-01T00:00:00.000Z");
  assert.equal(new Date(BLOCK_END_MS).toISOString(), "2027-01-01T00:00:00.000Z");
  assert.ok(blockActive(Date.parse("2026-12-07T12:00:00Z"), false));
  assert.ok(blockActive(Date.parse("2026-12-31T23:59:59Z"), false));
  assert.ok(!blockActive(BLOCK_END_MS, false));
  assert.ok(!blockActive(Date.parse("2026-12-08T12:00:00Z"))); // desvio D3: bloqueio retirado do app
});

test("sem os desvios D1 e D3, consulta ao vivo é recusada durante o bloqueio", () => {
  assert.throws(() => assertLiveAllowed(Date.parse("2026-06-01T00:00:00Z"), false, false), BlockedPeriodError);
  assert.doesNotThrow(() => assertLiveAllowed(Date.parse("2027-01-02T00:00:00Z"), false, false));
  assert.doesNotThrow(() => assertLiveAllowed(Date.parse("2026-06-01T00:00:00Z"), false)); // D3: bloqueio retirado
});

test("desvio D1: exibição ao vivo liberada, bloqueio de pesquisa mantido", () => {
  const now = Date.parse("2026-12-07T12:00:00Z");
  assert.equal(LIVE_DISPLAY_RELEASED, true);
  assert.ok(liveAllowed(now));
  assert.ok(blockActive(now, false));
});
