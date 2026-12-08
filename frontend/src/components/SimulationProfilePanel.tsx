import { useId, useState } from "react";
import { simulationProfiles } from "../lib/simulationProfiles";
import type { SimulationProfile } from "../lib/simulationProfiles";

/**
 * Perfis experimentais. Os limiares de `simulationProfiles` eram só de demonstração (nunca ajustados nem validados) e
 * NÃO são aplicados a previsões reais nem ao paper trading. Continuam cobertos pelos testes automatizados.
 */
export function SimulationProfilePanel() {
  const [profile, setProfile] = useState<SimulationProfile>("balanced");
  const id = useId();
  return (
    <section className="mb-5 rounded-lg border border-ink-700 p-3" aria-label="Perfil de simulação">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label htmlFor={id} className="text-sm font-semibold">Perfil de simulação</label>
        <select id={id} value={profile} onChange={(e) => setProfile(e.target.value as SimulationProfile)}
          className="max-w-full rounded-lg border border-ink-600 bg-ink-950 px-3 py-2 text-sm text-ink-100 focus:outline-forecast">
          {Object.entries(simulationProfiles).map(([key, item]) => <option key={key} value={key}>{item.label}</option>)}
        </select>
      </div>
      <p className="mt-2 text-sm text-ink-300">{simulationProfiles[profile].description}</p>
      <p className="mt-1 text-xs"><strong className="text-hypothetical">Avaliação pendente.</strong>{" "}
        <span className="text-ink-400">Experimental: nenhum critério deste perfil é aplicado às previsões, e ele não autoriza entradas.</span></p>
    </section>
  );
}
