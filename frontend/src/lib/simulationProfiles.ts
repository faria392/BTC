export type SimulationProfile = "conservative" | "balanced" | "aggressive";

// UI examples only. These thresholds have never been fitted or validated.
export const simulationProfiles = {
  conservative: { label: "Conservador", description: "Exige maior margem após custos e menor incerteza; filtra mais oportunidades.", minNetPct: 0.30, maxWidthPct: 0.40 },
  balanced: { label: "Equilibrado", description: "Usa exigências intermediárias de margem e incerteza.", minNetPct: 0.15, maxWidthPct: 0.80 },
  aggressive: { label: "Agressivo", description: "Tolera menor margem e maior incerteza, sem dispensar custos ou evidência.", minNetPct: 0.05, maxWidthPct: 1.20 },
} as const;

export function evaluateDemoProfile(profile: SimulationProfile, grossPct: number, costPct: number) {
  const rule = simulationProfiles[profile];
  const valid = Number.isFinite(grossPct) && Number.isFinite(costPct) && costPct >= 0 && costPct <= 100;
  const netPct = valid ? grossPct - costPct : null;
  // Fixed synthetic uncertainty, unrelated to any fitted model or live prediction.
  const widthPct = 0.80;
  return {
    netPct, widthPct,
    marginPassed: netPct !== null && netPct > rule.minNetPct,
    uncertaintyPassed: widthPct <= rule.maxWidthPct,
    costsPassed: valid,
    evidencePassed: false,
    decision: "Não simular entrada" as const,
  };
}
