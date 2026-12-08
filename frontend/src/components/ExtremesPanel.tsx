import { useState } from "react";
import { api } from "../lib/api";
import { brt, usd } from "../lib/format";
import type { Timeframe } from "../lib/manual";
import { Card, EstimateStatus, Notice } from "./ui";

/**
 * Máxima, mínima e fechamento do candle em andamento.
 * 5m: modelo EXPERIMENTAL do E6 (LightGBM quantílico + conformal), sempre com "validação pendente" e as métricas do E6.
 * 15m: o E4 ainda não foi executado → indisponível.
 */

type Q = Record<string, number>;
interface LiveExtremes {
  model_id: string; interval: string; decision_time: string; exit_time: string; open: number; sigma_hat: number;
  quantiles: { u: Q; d: Q; rc: Q };
  touch: Record<string, { price: number; prob: number }>;
  experimental: boolean;
  e6?: { calibrated_all?: boolean; coverage_counts?: Record<string, number>; pinball_bps?: number } | null;
  e6_test?: { skill_vs_b?: number; p?: number; pass_bonferroni_K155?: boolean } | null;
}

const sp = (x: number, d = 2) => `${x > 0 ? "+" : ""}${(x * 100).toFixed(d)}%`;
const pr = (p: number) => (p >= 0.975 ? "> 95%" : p <= 0.025 ? "< 5%" : `${(p * 100).toFixed(0)}%`);

export function ExtremesPanel({ timeframe }: { timeframe: Timeframe }) {
  return (
    <Card title={`Extremos do candle de ${timeframe}`} kind="forecast">
      {timeframe === "5m" ? <Live5m key="5m" /> : <Unavailable15m />}
    </Card>
  );
}

function Unavailable15m() {
  return (
    <div className="space-y-3">
      <p className="rounded border border-ink-600 bg-ink-850 px-3 py-3 text-sm text-ink-100">
        Previsão indisponível: o modelo de extremos de 15m (E4) ainda não foi treinado e validado.
      </p>
      <EstimateStatus method="Nenhum modelo de 15m" validation={{ label: "Pendente (E4)", ok: false }} availability={{ label: "Indisponível", tone: "warn" }}>
        <p>O E4 (extremos de 15m) está pré-registrado em docs/PREREG_E4_EXTREMES.md e não foi executado. O E6 avaliou um modelo de extremos
          de 15m só como referência de comparação (C18); ele não é exibido aqui.</p>
      </EstimateStatus>
    </div>
  );
}

function Live5m() {
  const [x, setX] = useState<LiveExtremes | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function run() {
    setBusy(true);
    try { setX(await api<LiveExtremes>("/predict/extremes?interval=5m")); setErr(null); }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  }
  const cal = x?.e6?.calibrated_all;
  const counts = x?.e6?.coverage_counts;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="rounded border border-hypothetical/40 bg-hypothetical/10 px-2 py-0.5 text-xs font-semibold text-hypothetical">EXPERIMENTAL · VALIDAÇÃO PENDENTE</span>
        <button onClick={run} disabled={busy} className="rounded bg-forecast/20 px-3 py-1.5 text-xs font-medium text-forecast hover:bg-forecast/30 disabled:opacity-40">
          {busy ? "calculando…" : "Prever extremos agora"}
        </button>
      </div>
      <EstimateStatus
        method="Modelo experimental (LightGBM quantílico, 5m)"
        validation={{ label: cal ? "Cobertura calibrada no E6; confirmação prospectiva pendente" : "Pendente: ver resultado do E6", ok: false }}
        availability={x ? { label: "Disponível (experimental)", tone: "warn" } : { label: "Sob demanda", tone: "warn" }}
      >
        <p><strong className="text-ink-300">Método:</strong> 21 modelos LightGBM quantílicos (máxima, mínima e fechamento × 7 quantis), com features só de
          candles fechados (volatilidade em 1h/4h/24h/7d, sazonalidade do horário, contexto). O ajuste de cobertura (conformal) usa os 3 meses antes
          do corte do snapshot (08/12/2026). Treino: os 12 meses anteriores a esse bloco.</p>
        <p><strong className="text-ink-300">Avaliação (E6, walk-forward 07/2023–11/2026):</strong>{" "}
          {x?.e6_test?.skill_vs_b != null ? `skill de pinball vs. baseline de volatilidade (B3) = ${(x.e6_test.skill_vs_b * 100).toFixed(1)}%` : "ver docs/PREREG_E6_5M.md"}
          {counts ? ` · cobertura: ${counts.calibrado ?? 0} calibrados, ${counts.inconclusivo ?? 0} inconclusivos, ${counts.descalibrado ?? 0} descalibrados (24 critérios)` : ""}.</p>
        <p><strong className="text-ink-300">Leitura da probabilidade:</strong> frequência estimada de o candle atingir o nível (máxima ≥ nível ou mínima ≤ nível),
          interpolada entre os quantis; fora da faixa 5–95% aparece como “&lt; 5%” ou “&gt; 95%”. É uma frequência em candles parecidos, não uma
          garantia. Não diz qual nível vem primeiro: se os dois forem tocados, para alvo e stop vale a regra conservadora (o stop conta primeiro).</p>
        <p><strong className="text-ink-300">Escopo:</strong> previsão do candle em andamento, feita com o último candle fechado; os níveis em preço usam a
          abertura observada. Não é uma previsão nova para o tempo restante.</p>
      </EstimateStatus>
      {err && <Notice tone="error">{err}</Notice>}
      {x && (
        <>
          <p className="text-xs text-ink-400">Candle {brt(x.decision_time)} → {brt(x.exit_time).slice(-5)} · abertura {usd(x.open)} · modelo {x.model_id}</p>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="border-b border-ink-700 text-left text-[11px] uppercase tracking-wider text-ink-400">
                <th className="px-2 py-2 font-medium">Nível</th><th className="px-2 py-2 font-medium">Mediana</th>
                <th className="px-2 py-2 font-medium">Intervalo de 80%</th></tr></thead>
              <tbody>
                {([["Máxima", "u", "text-up"], ["Mínima", "d", "text-down"], ["Fechamento", "rc", "text-ink-100"]] as const).map(([label, k, tone]) => (
                  <tr key={k} className="border-b border-ink-800">
                    <td className="px-2 py-2 text-ink-300">{label}</td>
                    <td className={`num px-2 py-2 font-semibold ${tone}`}>{usd(x.open * (1 + x.quantiles[k].q50))} <span className="text-xs text-ink-400">({sp(x.quantiles[k].q50, 3)})</span></td>
                    <td className="num px-2 py-2 text-ink-300">{usd(x.open * (1 + x.quantiles[k].q10))} – {usd(x.open * (1 + x.quantiles[k].q90))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
            {["+10", "+25", "+50", "-10", "-25", "-50"].map((k) => (
              <div key={k} className="rounded border border-ink-700 bg-ink-850 px-2 py-1.5 text-xs">
                <div className="text-ink-400">{k.startsWith("+") ? "Máxima ≥" : "Mínima ≤"} {k} bps</div>
                <div className="num text-ink-100">{usd(x.touch[k].price)}</div>
                <div className={`num font-semibold ${k.startsWith("+") ? "text-up" : "text-down"}`}>{pr(x.touch[k].prob)}</div>
              </div>
            ))}
          </div>
          <p className="text-xs text-ink-400">Os intervalos de máxima e mínima são individuais e não formam uma faixa conjunta de 80%. Com custo de ~0,23% (23 bps)
            de ida e volta, um alvo de +10 bps dá prejuízo líquido mesmo quando é atingido.</p>
        </>
      )}
    </div>
  );
}
