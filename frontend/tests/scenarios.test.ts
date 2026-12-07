// Teste numérico da convenção de custos (docs/PREREG_E4_EXTREMES.md, seção 9). Rodar: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { levelResult } from "../src/lib/scenarios.ts";

const close = (a: number, b: number, tol = 1e-12) => assert.ok(Math.abs(a - b) <= tol, `${a} != ${b}`);

test("saída no preço de entrada custa −2h/(1+h), não exatamente −c", () => {
  const r = levelResult(1000, 94250, 94250, 0.23)!;
  const h = 0.0023 / 2;
  close(r.net, -2 * h / (1 + h));
  close(r.net, -0.0022973580382559255, 1e-15);
  assert.notEqual(r.net, -0.0023);
  close(r.pnl, 1000 * r.net);
});

test("nível acima da abertura: fórmula multiplicativa exata", () => {
  const r = levelResult(1000, 94250, 94600, 0.23)!;
  const h = 0.00115;
  close(r.entry, 94250 * (1 + h));
  close(r.exit, 94600 * (1 - h));
  close(r.net, (94600 * (1 - h)) / (94250 * (1 + h)) - 1);
  close(r.gross, 94600 / 94250 - 1);
});

test("latência adversa encarece a entrada", () => {
  const sem = levelResult(1000, 94250, 94600, 0.23, 0)!;
  const com = levelResult(1000, 94250, 94600, 0.23, 0.02)!;
  close(com.entry, 94250 * 1.0002 * 1.00115);
  assert.ok(com.net < sem.net);
});

test("custo zero e latência zero: retorno igual ao bruto", () => {
  const r = levelResult(500, 100, 101, 0)!;
  close(r.net, 0.01);
  close(r.pnl, 5);
});

test("entradas inválidas retornam null", () => {
  for (const args of [[-1, 1, 1, 0], [1, 0, 1, 0], [1, 1, 0, 0], [1, 1, 1, -0.1], [1, 1, 1, 100], [1, 1, 1, NaN], [1, 1, 1, 0, -1]] as const)
    assert.equal(levelResult(...(args as unknown as [number, number, number, number, number?])), null);
});
