import { ForecastWorkspace } from "../components/ForecastWorkspace";
import { useReport } from "../components/ReportPicker";
import { Card, Notice, Pending, Stat, Table } from "../components/ui";
import type { QualityResponse } from "../lib/api";
import { MODE_LABEL, STATUS_LABEL, type SimSessionRow } from "../lib/sim";
import { useApi } from "../lib/useApi";
import { brt, bps, num, pct } from "../lib/format";

export function Dashboard({ capital }: { capital: number }) {
  const { report: r } = useReport();
  const sessions = useApi<SimSessionRow[]>("/sim/sessions");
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
        <Card title="Paper trading (dinheiro fictício)" kind="hypothetical">
          {!sessions.data?.length ? <p className="text-sm text-ink-400">Nenhuma sessão de simulação. Crie uma em Paper Trading.</p> : (
            <Table head={["Sessão", "Modo", "Política", "Estado", "Candles"]}
              rows={sessions.data.slice(0, 5).map((x) => [brt(x.created_at_utc), MODE_LABEL[x.mode], x.policy_version, STATUS_LABEL[x.status], `${x.cursor}/${x.n_candles}`])} />
          )}
        </Card>
      </div>
    </div>
  );
}

export function Data() {
  const q = useApi<QualityResponse>("/data/quality?interval=15m");
  const r = q.data?.report;
  return (
    <Card title="Dados da partição autorizada (15m)" kind="observed">
      {q.error && <Notice tone="warn">{q.error}</Notice>}
      {r && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Stat label="Candles" value={r.rows.toLocaleString("pt-BR")} />
            <Stat label="Ausentes" value={r.missing_candles} hint={`${r.gaps.length} lacuna(s)`} />
            <Stat label="Duplicatas" value={r.duplicates} />
            <Stat label="OHLC inconsistente" value={r.inconsistent_ohlc} />
            <Stat label="Início" value={brt(r.first_open_time)} />
            <Stat label="Fim" value={brt(r.last_open_time)} />
            <Stat label="Volume zero" value={r.zero_volume_candles} hint="tratados como ausentes" />
            <Stat label="Fechamento antecipado" value={r.close_time_mismatch} hint="tratados como ausentes" />
          </div>
          <Notice tone={r.structurally_ok ? "info" : "warn"}>
            {r.structurally_ok ? "Estrutura válida." : "A partição tem problemas estruturais."} Fonte: Binance spot, candles fechados antes de{" "}
            {brt(q.data!.cutoff)}. O período de 01/12/2025 a 31/12/2026 não é lido.
          </Notice>
          {r.gaps.length > 0 && (
            <Table head={["Lacuna (início)", "Candles ausentes"]} rows={r.gaps.slice(0, 200).map((g) => [brt(g.start), g.missing_candles])} />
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

