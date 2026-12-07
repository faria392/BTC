/** Pure hypothetical arithmetic; amounts are BRL, price levels remain USDT. */
export function scenarioResults(amount: number, favorablePct: number, adversePct: number, costPct: number) {
  if (![amount, favorablePct, adversePct, costPct].every(Number.isFinite) ||
      amount <= 0 || favorablePct < 0 || adversePct <= 0 || costPct < 0 ||
      adversePct > 100 || costPct > 100 || favorablePct > 100) return null;
  const netWin = (favorablePct - costPct) / 100;
  const netLoss = -(adversePct + costPct) / 100;
  return { netWin, netLoss, win: amount * netWin, loss: amount * netLoss,
    grossRatio: favorablePct / adversePct,
    netRatio: netWin > 0 ? netWin / -netLoss : null };
}

export function horizonLabel(interval: string, candles: number) {
  const match = /^(\d+)([mhd])$/.exec(interval);
  if (!match || !Number.isFinite(candles) || candles <= 0) return "Horizonte indisponível";
  const units: Record<string, number> = { m: 1, h: 60, d: 1440 };
  const minutes = Number(match[1]) * units[match[2]] * candles;
  return minutes >= 60 && minutes % 60 === 0 ? `${minutes / 60} hora(s)` : `${minutes} minutos`;
}
