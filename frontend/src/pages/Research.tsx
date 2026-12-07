import { useMemo, useState } from "react";
import { LineChart } from "../components/LineChart";
import { useReport } from "../components/ReportPicker";
import { Card, KindTag, Notice, Table } from "../components/ui";
import type { CI, Report } from "../lib/api";
import { brt, bps, num, pct } from "../lib/format";

const MODEL_COLORS: Record<string, string> = {
  base_rate: "#5b6478",
  momentum: "#a3acc0",
  logistic: "#a78bfa",
  xgboost: "#5dade2",
  lightgbm: "#f5b041",
};
const colorOf = (m: string) => MODEL_COLORS[m] ?? "#26a69a";
const ci = (c: CI, f: (x: number | null) => string) => (c[0] == null ? "" : ` [${f(c[0])}; ${f(c[1])}]`);

function Verdict({ r, prof }: { r: Report; prof: string }) {
  const sig = r.models.filter((m) => (m.by_cost[prof]?.pvalue_bonferroni ?? 1) < 0.05 && (m.by_cost[prof]?.expectancy_net ?? 0) > 0);
  const aucSig = r.models.filter((m) => (m.classification.roc_auc_ci95[0] ?? 0) > 0.5);
  return (
    <Notice tone={sig.length ? "info" : "warn"}>
      <b>Leitura honesta:</b>{" "}
      {sig.length
        ? `${sig.map((m) => m.model).join(", ")} com expectância líquida > 0 significativa após Bonferroni neste período. Ainda exige confirmação no holdout e em paper trading.`
        : `nenhum modelo apresentou expectância líquida positiva estatisticamente significativa (Bonferroni, α=5%) com o perfil de custo "${prof}".`}{" "}
      {aucSig.length
        ? `AUC com IC95% acima de 0,5: ${aucSig.map((m) => m.model).join(", ")} — capacidade de ordenação existe, mas é pequena perto dos custos.`
        : "Nenhum AUC com IC95% acima de 0,5."}
    </Notice>
  );
}

export function MachineLearning() {
  const { report: r, picker, notice } = useReport();
  return (
    <div className="space-y-3">
      <Card title="Avaliação fora da amostra (walk-forward)" kind="historical" actions={picker}>
        {notice}
        {r && (
          <>
            <p className="mb-3 text-xs text-ink-400">
              {r.config.interval} · horizonte {r.config.horizon} · teste {brt(r.data.oos_start)} → {brt(r.data.oos_end)} ·{" "}
              {r.data.oos_rows.toLocaleString("pt-BR")} previsões · {r.features.length} features · dados {r.data.fingerprint}
            </p>
            <Table
              head={["Modelo", "AUC [IC95]", "Brier", "Brier base", "Log loss", "ECE", "Acurácia", "Bal. acc.", "F1 alta", "IC Spearman [IC95]", "R² oos vs 0", "MAE (bps)"]}
              rows={r.models.map((m) => [
                m.model,
                num(m.classification.roc_auc) + ci(m.classification.roc_auc_ci95, (x) => num(x)),
                num(m.classification.brier, 4),
                num(m.classification.brier_base_rate, 4),
                num(m.classification.log_loss, 4),
                num(m.classification.ece, 4),
                pct(m.classification.accuracy, 1),
                pct(m.classification.balanced_accuracy, 1),
                num(m.classification.f1_up),
                num(m.regression.information_coefficient, 4) + ci(m.regression.ic_ci95, (x) => num(x, 3)),
                num(m.regression.r2_oos_vs_zero, 4),
                ((m.regression.mae ?? NaN) * 1e4).toFixed(1),
              ])}
            />
            <p className="mt-3 text-xs text-ink-400">
              AUC 0,5 = sem capacidade de ordenação. Brier menor que o "Brier base" indica ganho sobre prever sempre a frequência histórica.
              R² oos &lt; 0 significa que a previsão de retorno erra mais que prever zero.
            </p>
          </>
        )}
      </Card>
      {r && (
        <Card title="Estabilidade por fold" kind="historical">
          <Table
            head={["Modelo", ...r.models[0].per_fold.map((f) => `Fold ${f.fold} (${brt(f.test_start).slice(0, 8)})`)]}
            rows={r.models.map((m) => [m.model, ...m.per_fold.map((f) => `AUC ${num(f.roc_auc)} · IC ${num(f.ic, 3)}`)])}
          />
        </Card>
      )}
      {r && (
        <Card title="Calibração (diagrama de confiabilidade)" kind="historical">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {r.models.map((m) => (
              <div key={m.model}>
                <div className="mb-1 text-xs font-semibold text-ink-300">{m.model}</div>
                <Table
                  head={["Prob. prevista", "Freq. observada", "n"]}
                  rows={m.classification.reliability.map((b) => [pct(b.mean_pred, 1), pct(b.observed_freq, 1), b.n.toLocaleString("pt-BR")])}
                />
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

export function Backtesting() {
  const { report: r, picker, notice } = useReport();
  const [prof, setProf] = useState<string>("");
  const p = prof || r?.config.primary_cost_profile || "";
  const curves = useMemo(
    () =>
      r
        ? r.models
            .map((m) => ({ name: m.model, color: colorOf(m.model), data: m.by_cost[r.config.primary_cost_profile]?.equity_curve ?? [] }))
            .filter((s) => s.data.length)
        : [],
    [r],
  );
  return (
    <div className="space-y-3">
      <Card
        title="Backtest walk-forward"
        kind="historical"
        actions={
          <div className="flex items-center gap-2">
            {r && (
              <select className="rounded border border-ink-600 bg-ink-850 px-2 py-1 text-xs" value={p} onChange={(e) => setProf(e.target.value)}>
                {r.config.cost_profiles.map((c) => (
                  <option key={c} value={c}>
                    {c} ({bps(r.config.cost_profiles_detail[c].round_trip)})
                  </option>
                ))}
              </select>
            )}
            {picker}
          </div>
        }
      >
        {notice}
        {r && (
          <div className="space-y-3">
            <Verdict r={r} prof={p} />
            <Table
              head={["Modelo", "Trades", "Sinais", "Exposição", "Retorno líq.", "Sharpe [IC95]", "Sortino", "Máx. DD", "Acerto", "Expectância líq. [IC95]", "Exp. bruta", "Profit factor", "p (Bonf.)"]}
              rows={[
                ...r.models.map((m) => {
                  const f = m.by_cost[p];
                  return [
                    m.model,
                    f.n_trades.toLocaleString("pt-BR"),
                    pct(f.signal_rate, 1),
                    pct(f.exposure, 1),
                    <span className={(f.total_return_net ?? 0) >= 0 ? "text-up" : "text-down"}>{pct(f.total_return_net, 1)}</span>,
                    num(f.sharpe, 2) + ci(f.sharpe_ci95, (x) => num(x, 1)),
                    num(f.sortino, 2),
                    pct(f.max_drawdown, 1),
                    pct(f.win_rate, 1),
                    bps(f.expectancy_net) + ci(f.expectancy_net_ci95, (x) => ((x ?? NaN) * 1e4).toFixed(1)),
                    bps(f.expectancy_gross),
                    num(f.profit_factor, 2),
                    num(f.pvalue_bonferroni, 3),
                  ];
                }),
                [
                  "buy & hold",
                  "1",
                  "—",
                  "100%",
                  pct(r.benchmark_buy_and_hold[p]?.total_return_net, 1),
                  num(r.benchmark_buy_and_hold[p]?.sharpe, 2),
                  "—",
                  pct(r.benchmark_buy_and_hold[p]?.max_drawdown, 1),
                  "—",
                  "—",
                  "—",
                  "—",
                  "—",
                ],
              ]}
            />
            <p className="text-xs text-ink-400">
              Testadas {r.multiple_testing.configs_tested_in_this_run} configurações nesta execução ({r.multiple_testing.method}). Entrada na
              abertura seguinte à decisão; custos aplicados nos dois lados; sem alavancagem.
            </p>
          </div>
        )}
      </Card>
      {r && (
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
          <Card title={`Curva de capital (${r.config.primary_cost_profile})`} kind="historical">
            <LineChart series={curves} />
            <div className="mt-2 flex flex-wrap gap-3 text-xs">
              {curves.map((c) => (
                <span key={c.name} className="flex items-center gap-1.5">
                  <span className="h-2 w-3 rounded-sm" style={{ background: c.color }} /> {c.name}
                </span>
              ))}
            </div>
          </Card>
          <Card title="O movimento compensa o custo?" kind="historical">
            <p className="mb-3 text-sm text-ink-300">
              Movimento absoluto típico no horizonte de {r.config.horizon} candle(s) de {r.config.interval}: média{" "}
              <b className="num">{bps(r.target_stats.mean_abs_fwd_return)}</b>, mediana{" "}
              <b className="num">{bps(r.target_stats.median_abs_fwd_return)}</b>.
            </p>
            <Table
              head={["Perfil de custo", "Ida + volta", "% dos movimentos maiores que o custo"]}
              rows={r.config.cost_profiles.map((c) => [
                c,
                bps(r.config.cost_profiles_detail[c].round_trip),
                pct(r.target_stats.share_moves_exceeding_cost[c], 1),
              ])}
            />
            <p className="mt-3 text-xs text-ink-400">
              Mesmo uma previsão de direção perfeita só lucraria nos movimentos maiores que o custo. Quanto menor essa fração, maior a
              precisão necessária. <KindTag kind="hypothetical" />
            </p>
          </Card>
          <Card title="Retorno por fold (estabilidade)" kind="historical">
            <Table
              head={["Modelo", ...(r.models[0].by_cost[r.config.primary_cost_profile]?.per_fold_return ?? []).map((f) => `Fold ${f.fold}`)]}
              rows={r.models.map((m) => [
                m.model,
                ...(m.by_cost[r.config.primary_cost_profile]?.per_fold_return ?? []).map((f) => (
                  <span className={(f.return_net ?? 0) >= 0 ? "text-up" : "text-down"}>{pct(f.return_net, 1)}</span>
                )),
              ])}
            />
          </Card>
          <Card title="Por regime de volatilidade" kind="historical">
            <Table
              head={["Modelo", "Regime", "AUC", "Trades", "Expectância líq.", "Acerto"]}
              rows={r.models.flatMap((m) =>
                ["baixa", "media", "alta"].map((g) => {
                  const x = m.by_vol_regime[g] ?? {};
                  return [m.model, g, num(x.roc_auc), x.n_trades ?? 0, bps(x.expectancy_net), pct(x.win_rate, 1)];
                }),
              )}
            />
          </Card>
        </div>
      )}
    </div>
  );
}
