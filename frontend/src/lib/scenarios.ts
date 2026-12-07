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

/**
 * Variação hipotética de um capital fictício numa compra encerrada exatamente em `level`
 * (convenção de docs/PREREG_E4_EXTREMES.md, seção 9):
 *   h = custo/2 por lado (multiplicativo); entrada E = open·(1+λ)·(1+h); saída X = level·(1−h); R = X/E − 1.
 * `costPct` é o custo nominal de ida e volta (%), `latencyPct` o prêmio adverso de latência λ (%).
 * Condicional: supõe saída no nível, o que tocar o preço não garante. Sem conversão cambial.
 */
export function levelResult(amount: number, open: number, level: number, costPct: number, latencyPct = 0) {
  if (![amount, open, level, costPct, latencyPct].every(Number.isFinite) || amount <= 0 || open <= 0 || level <= 0 ||
      costPct < 0 || costPct >= 100 || latencyPct < 0 || latencyPct >= 100) return null;
  const half = costPct / 200;
  const entry = open * (1 + latencyPct / 100) * (1 + half);
  const exit = level * (1 - half);
  const net = exit / entry - 1;
  return { entry, exit, gross: level / open - 1, net, pnl: amount * net };
}
