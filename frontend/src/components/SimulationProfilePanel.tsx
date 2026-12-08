import { useId, useState } from "react";
import { evaluateDemoProfile, simulationProfiles } from "../lib/simulationProfiles";
import type { SimulationProfile } from "../lib/simulationProfiles";
import { Notice } from "./ui";

const pct = (n: number) => `${n.toLocaleString("pt-BR", { maximumFractionDigits: 2 })}%`;

export function SimulationProfilePanel({ demo, costPct }: { demo: boolean; costPct: number }) {
  const [profile, setProfile] = useState<SimulationProfile>("balanced");
  const id = useId();
  const rule = simulationProfiles[profile];
  const evaluation = evaluateDemoProfile(profile, 0.45, costPct);
  const checks = [
    { label: `Margem líquida > ${pct(rule.minNetPct)}`, passed: evaluation.marginPassed,
      detail: evaluation.netPct === null ? "Custo inválido" : `${pct(evaluation.netPct)} no exemplo sintético` },
    { label: `Largura do intervalo ≤ ${pct(rule.maxWidthPct)}`, passed: evaluation.uncertaintyPassed,
      detail: `${pct(evaluation.widthPct)} no exemplo sintético` },
    { label: "Custo total de ida e volta incluído", passed: evaluation.costsPassed,
      detail: evaluation.costsPassed ? pct(costPct) : "Informe um custo válido" },
    { label: "Evidência de qualidade e vantagem líquida validada", passed: false,
      detail: "Ausente: demonstração fictícia, sem validação estatística" },
  ];
  return <section className="mb-5 rounded-lg border border-forecast/25 bg-forecast/5 p-4" aria-label="Perfil de simulação">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <label htmlFor={id} className="text-sm font-semibold">Perfil de simulação</label>
      <select id={id} value={profile} onChange={e => setProfile(e.target.value as SimulationProfile)}
        className="max-w-full rounded-lg border border-ink-600 bg-ink-950 px-3 py-2 text-sm text-ink-100 focus:outline-forecast">
        {Object.entries(simulationProfiles).map(([key, item]) => <option key={key} value={key}>{item.label}</option>)}
      </select>
    </div>
    <p className="mt-2 text-xs font-semibold text-hypothetical">Experimentais — não validados</p>
    <div className="mt-3 space-y-3" aria-live="polite">
      <p className="text-sm text-ink-300">{rule.description}</p>
      {demo ? <>
        <p className="text-xs text-ink-400">Limiares exclusivamente ilustrativos. Retorno central fictício fixo: +0,45%; largura fictícia: 0,80%. Estes valores não são estimativas de um modelo. O custo é o informado na calculadora abaixo.</p>
        <ul className="space-y-2">
          {checks.map(check => <li key={check.label} className="rounded border border-ink-600 p-3 text-xs">
            <div className="flex flex-wrap justify-between gap-2"><span>{check.label}</span>
              <strong className={check.passed ? "text-up" : "text-hypothetical"}>{check.passed ? "Atendido no exemplo" : "Não atendido"}</strong></div>
            <p className="mt-1 text-ink-400">{check.detail}</p>
          </li>)}
        </ul>
      </> : <Notice tone="warn">Avaliação destes perfis pendente. Margem mínima, tolerância à incerteza e filtros de qualidade ainda precisam de validação. Nenhum limiar da demonstração é aplicado à previsão real; critérios atuais não avaliados.</Notice>}
      <Notice tone="warn"><strong>Não simular entrada.</strong> {demo
        ? "Não há evidência validada, mesmo quando os critérios numéricos fictícios são atendidos. O perfil agressivo também mantém esse bloqueio."
        : "Não existe política validada para este perfil. A decisão do modelo exibida em outro painel não aprova estes perfis."}</Notice>
    </div>
    <p className="mt-3 text-xs text-ink-400">O perfil não altera probabilidades, preços previstos, capital ou custos. Os resultados abaixo são cenários manuais, não uma autorização de entrada. Sem alavancagem.</p>
  </section>;
}
