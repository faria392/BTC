/**
 * Período bloqueado 2025-12-01 → 2026-12-31 (regra do usuário, sem exceção). Ver docs/PREREG_E4_EXTREMES.md, seção 0.
 * Enquanto ativo, a interface não consulta dados desse período: nem candles ao vivo, nem previsões ao vivo, nem gráficos.
 */
export const BLOCK_START_MS = Date.UTC(2025, 11, 1); // 2025-12-01T00:00Z, inclusivo
export const BLOCK_END_MS = Date.UTC(2027, 0, 1); // 2027-01-01T00:00Z, exclusivo

/** Desvio D3 (decisão do usuário, 2026-12-08): bloqueio retirado do app. A pesquisa do E4 segue só com a partição autorizada. */
export const BLOCK_LIFTED = true;
export const blockActive = (now: number = Date.now(), lifted: boolean = BLOCK_LIFTED) => !lifted && now < BLOCK_END_MS;

/**
 * Desvio D1 (decisão do usuário, 2026-12-07): gráfico ao vivo e previsão ao vivo do modelo existente liberados
 * durante o bloqueio. Pesquisa, relatórios E1/E2 e paper trading continuam bloqueados.
 */
export const LIVE_DISPLAY_RELEASED = true;
export const liveAllowed = (now: number = Date.now(), released: boolean = LIVE_DISPLAY_RELEASED, lifted: boolean = BLOCK_LIFTED) =>
  released || !blockActive(now, lifted);

export const LIVE_DEVIATION_NOTE =
  "Ao vivo por exceção (desvio D1): estes dados estão no período reservado. Detalhes no painel de previsão.";

export const BLOCK_MESSAGE =
  "Período bloqueado de 01/12/2025 a 31/12/2026: dados ao vivo e previsões ao vivo ficam desativados até 01/01/2027. " +
  "Disponível: reprodução histórica de candles anteriores a 01/12/2025 e demonstrações sintéticas.";

export class BlockedPeriodError extends Error {
  constructor() {
    super(BLOCK_MESSAGE);
  }
}

export function assertLiveAllowed(now: number = Date.now(), released: boolean = LIVE_DISPLAY_RELEASED, lifted: boolean = BLOCK_LIFTED): void {
  if (!liveAllowed(now, released, lifted)) throw new BlockedPeriodError();
}
