import { useMemo, useState } from "react";
import { LineChart } from "../components/LineChart";
import { ForecastWorkspace } from "../components/ForecastWorkspace";
import { useReport } from "../components/ReportPicker";
import { Card, Notice, Pending, Stat, Table } from "../components/ui";
import type { PaperRow, PaperSummary, QualityResponse } from "../lib/api";
import { useApi } from "../lib/useApi";
import { brt, bps, num, pct, usd } from "../lib/format";

export function Dashboard({ capital }: { capital: number }) {
  const { report: r } = useReport();
  const paper = useApi<PaperSummary>(`/paper/summary?starting_capital=${capital}`);
  const prof = r?.config.primary_cost_profile ?? "";
  const best = r ? [...r.models].sort((a, b) => (b.classification.roc_auc ?? 0) - (a.classification.roc_auc ?? 0))[0] : null;
  const anySig = r?.models.some((m) => (m.by_cost[prof]?.pvalue_bonferroni ?? 1) < 0.05 && (m.by_cost[prof]?.expectancy_net ?? 0) > 0);
  return (
    <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
      <div className="xl:col-span-2"><ForecastWorkspace capital={capital} /></div>
      <div className="space-y-3">
        <Card title="Estado da pesquisa (último experimento)" kind="historical">
          {!r ? (
            <p className="text-sm text-ink-400">Sem experimentos ainda.</p>
          ) : (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                <Stat label="Timeframe / horizonte" value={`${r.config.interval} · h${r.config.horizon}`} />
                <Stat label="Maior AUC" value={num(best?.classification.roc_auc)} hint={best?.model} />
                <Stat label="Custo (perfil)" value={bps(r.config.cost_profiles_detail[prof]?.round_trip)} hint={prof} />
                <Stat label="Edge líquido significativo?" value={anySig ? "sim*" : "não"} tone={anySig ? "up" : "down"} />
              </div>
              <Notice tone={anySig ? "info" : "warn"}>
                {anySig
                  ? "*Significativo neste período de validação; ainda precisa de confirmação no holdout final e em paper trading."
                  : "Nenhum modelo demonstrou vantagem estatística líquida de custos neste experimento. 'Não operar' é a conclusão atual."}
              </Notice>
            </div>
          )}
        </Card>
        <Card title="Paper trading" kind="hypothetical">
          {paper.error && <Notice tone="error">{paper.error}</Notice>}
          {paper.data && !Object.keys(paper.data.models).length && <p className="text-sm text-ink-400">Nenhuma previsão registrada ainda.</p>}
          {paper.data && Object.keys(paper.data.models).length > 0 && (
            <Table
              head={["Modelo", "Previsões", "Liquidadas", "Trades", "Expectância", "Capital"]}
              rows={Object.entries(paper.data.models).map(([k, m]) => [k, m.predictions, m.settled, m.trades, bps(m.expectancy_net), usd(m.capital)])}
            />
          )}
        </Card>
      </div>
    </div>
  );
}

export function Paper({ capital }: { capital: number }) {
  const summary = useApi<PaperSummary>(`/paper/summary?starting_capital=${capital}`);
  const rows = useApi<PaperRow[]>("/paper/predictions?limit=300");
  const curves = useMemo(
    () =>
      Object.entries(summary.data?.models ?? {}).map(([k, m], i) => ({
        name: k,
        color: ["#a78bfa", "#5dade2", "#f5b041", "#26a69a"][i % 4],
        data: m.equity.map((e) => ({ t: Math.floor(new Date(e.t).getTime() / 1000), v: e.capital })),
      })),
    [summary.data],
  );
  return (
    <div className="space-y-3">
      <Notice>
        Previsões registradas <b>antes</b> do resultado, em ledger SQLite append-only com cadeia de hashes. Gerar registros:{" "}
        <code>btcquant paper --model-path data/models/&lt;id&gt;.joblib</code>.
      </Notice>
      {summary.error && <Notice tone="error">{summary.error}</Notice>}
      {summary.data && (
        <Card
          title="Resumo prospectivo"
          kind="hypothetical"
          actions={
            <span className={`text-xs ${summary.data.chain.ok ? "text-up" : "text-down"}`}>
              integridade do ledger: {summary.data.chain.ok ? "OK" : "FALHOU"} ({summary.data.chain.predictions.rows} previsões)
            </span>
          }
        >
          <Table
            head={["Modelo", "Previsões", "Liquidadas", "Trades", "Acurácia dir.", "Acerto", "Expectância líq.", "Capital fictício", "Aviso"]}
            rows={Object.entries(summary.data.models).map(([k, m]) => [
              k,
              m.predictions,
              m.settled,
              m.trades,
              pct(m.directional_accuracy, 1),
              pct(m.win_rate, 1),
              bps(m.expectancy_net),
              usd(m.capital),
              m.sample_warning ?? "",
            ])}
          />
          {curves.some((c) => c.data.length > 1) && (
            <div className="mt-3">
              <LineChart series={curves} height={220} />
            </div>
          )}
        </Card>
      )}
      {rows.data && (
        <Card title="Registro de previsões" kind="forecast">
          <Table
            head={["#", "Registrada", "Decisão (BRT)", "Modelo", "P(alta)", "μ previsto", "Decisão", "Entrada", "Saída", "Realizado", "Líquido"]}
            rows={rows.data.map((p) => [
              p.id,
              brt(p.created_at_utc),
              brt(p.decision_time_utc),
              p.model_id.split("_")[0],
              pct(p.p_up, 1),
              bps(p.mu),
              p.decision,
              usd(p.entry_price),
              p.exit_price == null ? "pendente" : usd(p.exit_price),
              p.realized_logret == null ? "—" : bps(p.realized_logret),
              p.net_return == null ? "—" : <span className={p.net_return >= 0 ? "text-up" : "text-down"}>{bps(p.net_return)}</span>,
            ])}
          />
        </Card>
      )}
    </div>
  );
}

export function Data() {
  const [iv, setIv] = useState("15m");
  const q = useApi<QualityResponse>(`/data/quality?interval=${iv}`);
  return (
    <Card
      title="Qualidade dos dados armazenados"
      kind="observed"
      actions={
        <select className="rounded border border-ink-600 bg-ink-850 px-2 py-1 text-xs" value={iv} onChange={(e) => setIv(e.target.value)}>
          {["1m", "5m", "15m", "30m", "1h", "4h"].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      }
    >
      {q.error && <Notice tone="warn">{q.error}</Notice>}
      {q.data && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Stat label="Candles" value={q.data.report.rows.toLocaleString("pt-BR")} />
            <Stat label="Cobertura" value={pct(q.data.report.coverage, 3)} />
            <Stat label="Ausentes" value={q.data.report.missing_candles} hint={`${q.data.report.gap_count} lacunas`} />
            <Stat label="Duplicatas" value={q.data.report.duplicates} />
            <Stat label="Início" value={brt(q.data.report.first_open_time)} />
            <Stat label="Fim" value={brt(q.data.report.last_open_time)} />
            <Stat label="OHLC inconsistente" value={q.data.report.inconsistent_high_low} />
            <Stat label="Volume zero" value={q.data.report.zero_volume_candles} />
          </div>
          <Notice tone={q.data.report.ok ? "info" : "warn"}>
            {q.data.report.ok ? "Nenhum problema encontrado." : q.data.report.issues.join(" · ")} — Fonte: Binance spot (somente candles
            fechados). Última coleta: {brt(String(q.data.meta?.last_ingested_at_utc ?? ""))}.
          </Notice>
          {q.data.report.gaps.length > 0 && (
            <Table head={["Lacuna início", "fim", "candles"]} rows={q.data.report.gaps.map((g) => [brt(g.start), brt(g.end), g.missing_candles])} />
          )}
        </div>
      )}
    </Card>
  );
}

export function Risk() {
  return (
    <Pending
      title="Gestão de risco"
      items={[
        "Já implementado no motor de backtest (backend): fração da posição sem alavancagem, stop/alvo, limite de perda diária e kill switch por drawdown.",
        "Pendente: painel para configurar limites e ver seu efeito em backtest.",
        "Pendente: monitor de degradação do modelo (drift de AUC/IC em janela móvel do paper trading).",
        "Pendente: suspensão automática do paper trading em situações anormais (dados parados, volatilidade extrema).",
      ]}
    />
  );
}

export function Performance() {
  const { report: r, picker } = useReport();
  const prof = r?.config.primary_cost_profile ?? "";
  return (
    <div className="space-y-3">
      <Card title="Retornos mensais do backtest" kind="historical" actions={picker}>
        {r && (
          <Table
            head={["Mês", ...r.models.map((m) => m.model)]}
            rows={(r.models[0].by_cost[prof]?.monthly ?? []).map((row, i) => [
              row.month,
              ...r.models.map((m) => {
                const v = m.by_cost[prof]?.monthly[i]?.return ?? null;
                return <span className={v == null ? "" : v >= 0 ? "text-up" : "text-down"}>{pct(v, 2)}</span>;
              }),
            ])}
          />
        )}
      </Card>
      <Pending
        title="Comparação backtest × paper"
        items={["Comparar expectância do paper trading com o intervalo de confiança do backtest (detecção de degradação)."]}
      />
    </div>
  );
}

export function Settings({ capital, setCapital }: { capital: number; setCapital: (n: number) => void }) {
  return (
    <div className="space-y-3">
      <Card title="Preferências locais">
        <label className="flex items-center gap-3 text-sm">
          Capital fictício (US$)
          <input
            type="number"
            min={1}
            value={capital}
            onChange={(e) => setCapital(Math.max(1, Number(e.target.value) || 1))}
            className="num w-40 rounded border border-ink-600 bg-ink-850 px-2 py-1"
          />
        </label>
        <p className="mt-2 text-xs text-ink-400">Usado apenas para converter retornos em valores ilustrativos. Nenhuma ordem real é enviada.</p>
      </Card>
      <Notice>
        Perfis de custo, horizonte, timeframes e modelos são configurados na linha de comando (<code>btcquant experiment --help</code>) para
        que cada experimento fique registrado com sua configuração completa no relatório.
      </Notice>
    </div>
  );
}

