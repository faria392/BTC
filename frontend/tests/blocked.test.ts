// Período bloqueado 2025-12-01 → 2026-12-31 no frontend. Rodar: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { BLOCK_END_MS, BLOCK_START_MS, BlockedPeriodError, LIVE_DISPLAY_RELEASED, assertLiveAllowed, blockActive, liveAllowed } from "../src/lib/blocked.ts";

test("limites do bloqueio", () => {
  assert.equal(new Date(BLOCK_START_MS).toISOString(), "2025-12-01T00:00:00.000Z");
  assert.equal(new Date(BLOCK_END_MS).toISOString(), "2027-01-01T00:00:00.000Z");
  assert.ok(blockActive(Date.parse("2026-12-07T12:00:00Z")));
  assert.ok(blockActive(Date.parse("2026-12-31T23:59:59Z")));
  assert.ok(!blockActive(BLOCK_END_MS));
});

test("sem o desvio D1, consulta ao vivo é recusada durante o bloqueio", () => {
  assert.throws(() => assertLiveAllowed(Date.parse("2026-06-01T00:00:00Z"), false), BlockedPeriodError);
  assert.doesNotThrow(() => assertLiveAllowed(Date.parse("2027-01-02T00:00:00Z"), false));
});

test("desvio D1: exibição ao vivo liberada, bloqueio de pesquisa mantido", () => {
  const now = Date.parse("2026-12-07T12:00:00Z");
  assert.equal(LIVE_DISPLAY_RELEASED, true);
  assert.ok(liveAllowed(now));
  assert.ok(blockActive(now));
});
