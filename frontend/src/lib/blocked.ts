/**
 * Período bloqueado 2025-12-01 → 2026-12-31 (regra do usuário, sem exceção). Ver docs/PREREG_E4_EXTREMES.md, seção 0.
 * Enquanto ativo, a interface não consulta dados desse período: nem candles ao vivo, nem previsões ao vivo, nem gráficos.
 */
export const BLOCK_START_MS = Date.UTC(2025, 11, 1); // 2025-12-01T00:00Z, inclusivo
export const BLOCK_END_MS = Date.UTC(2027, 0, 1); // 2027-01-01T00:00Z, exclusivo

export const blockActive = (now: number = Date.now()) => now < BLOCK_END_MS;

export const BLOCK_MESSAGE =
  "Período bloqueado de 01/12/2025 a 31/12/2026: dados ao vivo e previsões ao vivo ficam desativados até 01/01/2027. " +
  "Disponível: reprodução histórica de candles anteriores a 01/12/2025 e demonstrações sintéticas.";

export class BlockedPeriodError extends Error {
  constructor() {
    super(BLOCK_MESSAGE);
  }
}

export function assertLiveAllowed(now: number = Date.now()): void {
  if (blockActive(now)) throw new BlockedPeriodError();
}
