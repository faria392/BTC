import test from 'node:test';
import assert from 'node:assert/strict';
import { evaluateDemoProfile, simulationProfiles } from '../src/lib/simulationProfiles.ts';
import { scenarioResults } from '../src/lib/scenarios.ts';

test('profiles change selectivity, never the synthetic forecast or evidence gate', () => {
  const checks = Object.keys(simulationProfiles).map(p => evaluateDemoProfile(p, 0.45, 0.20));
  assert.deepEqual(checks.map(c => c.marginPassed), [false, true, true]);
  assert.deepEqual(checks.map(c => c.uncertaintyPassed), [false, true, true]);
  for (const result of checks) {
    assert.equal(result.netPct, 0.25);
    assert.equal(result.widthPct, 0.8);
    assert.equal(result.evidencePassed, false);
    assert.equal(result.decision, 'Não simular entrada');
  }
});

test('high or invalid costs cannot be bypassed by the aggressive profile', () => {
  for (const p of Object.keys(simulationProfiles)) {
    assert.equal(evaluateDemoProfile(p, 0.45, 0.50).marginPassed, false);
    for (const cost of [NaN, Infinity, -0.01, 101]) {
      const result = evaluateDemoProfile(p, 0.45, cost);
      assert.equal(result.marginPassed, false);
      assert.equal(result.costsPassed, false);
      assert.equal(result.decision, 'Não simular entrada');
    }
  }
});

test('capital and scenario arithmetic stay independent of profile selection', () => {
  for (const p of Object.keys(simulationProfiles)) {
    evaluateDemoProfile(p, 0.45, 0.20);
    const result = scenarioResults(1000, 0.45, 0.25, 0.20);
    assert.equal(result.win, 2.5);
    assert.ok(Math.abs(result.loss + 4.5) < 1e-12);
    assert.equal(scenarioResults(2000, 0.45, 0.25, 0.20).win, 5);
  }
  assert.equal(scenarioResults(0, 0.45, 0.25, 0.20), null);
});
