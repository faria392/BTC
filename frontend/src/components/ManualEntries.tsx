import { useCallback, useEffect, useState } from "react";
import { brt, countdown, usd } from "../lib/format";
import { MANUAL_EVENT, PROFILES, manual, type ManualEntry, type ManualList, type Profile, type Timeframe } from "../lib/manual";
import { Card, Notice, Stat } from "./ui";

const pc = (x: number | null | undefined, d = 3) => (x == null ? "—" : `${x > 0 ? "+" : ""}${(x * 100).toFixed(d)}%`);
const HIT = { acerto: "text-up", erro: "text-down", empate: "text-ink-300" } as const;

/** Histórico das simulações manuais: entradas fictícias encerradas no fechamento do candle-alvo. */
export function ManualEntries({ timeframe }: { timeframe: Timeframe }) {
  const [data, setData] = useState<ManualList | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [now, setNow] = useState(Date.now());
  const [model, setModel] = useState("");
  const [profile, setProfile] = useState<Profile | "">("");

  const load = useCallback(() => manual.list(timeframe, model || undefined, profile || undefined)
    .then((d) => { setData(d); setErr(null); }).catch((e: Error) => setErr(e.message)), [timeframe, model, profile]);
  useEffect(() => { setModel(""); setProfile(""); }, [timeframe]);
  useEffect(() => {
    void load();
    const on = () => void load();
    window.addEventListener(MANUAL_EVENT, on);
    return () => window.removeEventListener(MANUAL_EVENT, on);
  }, [load]);
  const pending = (data?.summary.pending ?? 0) > 0;
  useEffect(() => { // atualiza enquanto houver simulação pendente
    if (!pending) return;
    const t = window.setInterval(() => void load(), 10_000);
    return () => window.clearInterval(t);
  }, [pending, load]);
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, []);

  const s = data?.summary;
  const c = data?.conventions;
  return (
    <Card title={`Simulações de entrada · base ${timeframe}`} kind="hypothetical">
      {err && <Notice tone="error">{err}</Notice>}
      {data?.note && <Notice tone="warn">{data.note}</Notice>}
      {s && s.total === 0 && <p className="text-sm text-ink-400">Nenhuma simulação de {timeframe} ainda. Use “Prever agora” e depois “Simular entrada”.
        As estatísticas de 5m e de 15m ficam separadas.</p>}
      {data && data.groups.length > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-ink-300">
          <span>Filtrar:</span>
          <select aria-label="Modelo" value={model} onChange={(e) => setModel(e.target.value)} className="rounded border border-ink-600 bg-ink-850 px-2 py-1">
            <option value="">todos os modelos</option>
            {[...new Set(data.groups.map((g) => g.model_id))].map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
          <select aria-label="Perfil" value={profile} onChange={(e) => setProfile(e.target.value as Profile | "")} className="rounded border border-ink-600 bg-ink-850 px-2 py-1">
            <option value="">todos os perfis</option>
            {PROFILES.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </div>
      )}
      {data && data.groups.length > 1 && !model && !profile && (
        <details className="mb-3 rounded border border-ink-700 p-2 text-xs">
          <summary className="cursor-pointer text-ink-300">Separado por modelo e perfil ({data.groups.length} grupos)</summary>
          <table className="mt-2 w-full">
            <thead><tr className="text-left text-ink-400"><th className="py-1">Modelo</th><th>Perfil</th><th>Encerradas</th><th>Acertos/erros/empates</th><th>Taxa de acerto</th><th>Líquido médio (compras)</th><th>Líquido &gt; 0</th></tr></thead>
            <tbody>{data.groups.map((g) => (
              <tr key={g.model_id + g.profile} className="border-t border-ink-800">
                <td className="py-1 pr-2">{g.model_id}</td><td>{g.profile}</td><td>{g.summary.closed}</td>
                <td>{g.summary.hits}/{g.summary.misses}/{g.summary.ties}</td>
                <td>{g.summary.hit_rate == null ? "—" : `${(g.summary.hit_rate * 100).toFixed(1)}%`}</td>
                <td>{pc(g.summary.mean_net_per_buy)} (n={g.summary.buys_closed})</td>
                <td>{g.summary.buys_net_positive}/{g.summary.buys_closed}</td>
              </tr>))}</tbody>
          </table>
          <p className="mt-1 text-ink-400">Acerto da direção e líquido positivo são contados separadamente: acertar a alta pode dar prejuízo depois dos custos.</p>
        </details>
      )}
      {s && s.total > 0 && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Stat label="Encerradas" value={s.closed} hint={`${s.pending} pendente(s): ${s.in_progress} em andamento, ${s.awaiting_data} aguardando dados`} />
            <Stat label="Acertos / erros / empates" value={`${s.hits} / ${s.misses} / ${s.ties}`} hint="direção, nas encerradas" />
            <Stat label="Taxa de acerto" value={s.hit_rate == null ? "—" : `${(s.hit_rate * 100).toFixed(1)}%`} hint={`acertos ÷ (acertos + erros) = ${s.hits} ÷ ${s.hits + s.misses}; empates fora`} />
            <Stat label="Retorno líquido médio" value={pc(s.mean_net_per_buy)} tone={s.mean_net_per_buy == null ? "muted" : s.mean_net_per_buy > 0 ? "up" : "down"}
              hint={`média por compra encerrada (n = ${s.buys_closed}); ${s.buys_net_positive} com líquido > 0`} />
          </div>
          <p className="text-xs text-ink-400">
            O retorno médio é a média simples por simulação, não a rentabilidade de uma carteira: os percentuais não são somados nem
            compostos. Acompanhamentos de previsões de baixa ({s.tracking_closed}) entram só na contagem de acertos.
          </p>
          <div className="space-y-2">
            {data!.entries.map((e) => <EntryRow key={e.id} e={e} now={now} />)}
          </div>
        </div>
      )}
      {c && (
        <details className="mt-3 text-xs leading-relaxed text-ink-400">
          <summary className="cursor-pointer text-ink-300">Como a simulação é calculada</summary>
          <div className="mt-2 space-y-1.5">
            <p><strong className="text-ink-300">Entrada:</strong> o primeiro negócio da Binance depois do clique (preço e horário reais da exchange).</p>
            <p><strong className="text-ink-300">Saída:</strong> o fechamento do candle do timeframe-base em que a entrada ocorreu, que é uma aproximação
              de execução. Uma entrada às 14:07 num candle de 15m dura até 14:15, ou seja, oito minutos; num candle de 5m, dura até 14:10. Só conta
              o movimento depois da entrada.</p>
            <p><strong className="text-ink-300">Previsão:</strong> é a do modelo na abertura do candle, copiada no momento da entrada. Ela não é uma nova
              previsão para os minutos restantes e nunca é alterada depois.</p>
            <p><strong className="text-ink-300">Custos:</strong> taxa de {c.fee_bps_per_side} bps e slippage de {c.slippage_bps_per_side} bps por lado,
              multiplicativos (≈ 0,23% ida e volta). Custos = bruto − líquido.</p>
            <p><strong className="text-ink-300">Compra spot, sem alavancagem.</strong> Quando a previsão é de baixa, a simulação vira um acompanhamento:
              registra o acerto da direção, sem resultado financeiro, porque não existe venda a descoberto.</p>
            <p><strong className="text-ink-300">Acerto ≠ lucro:</strong> acertar a alta pode dar prejuízo depois dos custos. A entrada manual é um teste
              escolhido por você, não uma recomendação do modelo. Nenhuma ordem real é enviada. Versão {c.version}.</p>
          </div>
        </details>
      )}
    </Card>
  );
}

function EntryRow({ e, now }: { e: ManualEntry; now: number }) {
  const r = e.result;
  const left = Date.parse(e.exit_time) - now;
  const minutes = Math.round(e.duration_s / 60);
  return (
    <div className="rounded border border-ink-700 bg-ink-850 p-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className={`rounded px-2 py-0.5 text-xs font-semibold ${e.kind === "compra" ? "bg-up/15 text-up" : "bg-ink-700 text-ink-300"}`}>
            {e.kind === "compra" ? "Compra simulada" : "Acompanhamento"}
          </span>
          <span className="text-xs text-ink-300">previsão: <strong>{e.predicted_direction}</strong> ({(e.prediction.p_up * 100).toFixed(1)}% de alta) ·
            modelo decidiu: {e.model_decision === "flat" ? "não operar" : e.model_decision === "long" ? "comprar" : "vender"}</span>
        </div>
        {e.status === "em andamento" && <span className="num text-xs text-hypothetical">Em andamento · encerra em {countdown(Math.max(0, left))}</span>}
        {e.status === "aguardando dados" && <span className="text-xs text-hypothetical">Aguardando dados do candle fechado</span>}
        {r && <span className={`text-xs font-semibold ${HIT[r.hit]}`}>{r.hit === "acerto" ? "Acertou a direção" : r.hit === "erro" ? "Errou a direção" : "Empate (preço igual)"}</span>}
      </div>
      <div className="num mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-4">
        <span>Entrada: {brt(e.entry_time)} · {usd(e.entry_price)}</span>
        <span>Saída: {brt(e.exit_time)} · {r ? usd(r.exit_price) : "—"}</span>
        {e.kind === "compra"
          ? <>
            <span>Bruto: {pc(r?.gross)} · custos: {r ? pc(-(r.costs ?? 0)) : "≈ −0,230%"}</span>
            <span className={r?.net == null ? "" : r.net > 0 ? "text-up" : "text-down"}>Líquido: {pc(r?.net)}</span>
          </>
          : <span className="sm:col-span-2 text-ink-400">Sem resultado financeiro: não existe venda a descoberto em spot.</span>}
      </div>
      <p className="mt-1 text-[11px] text-ink-400">
        base {e.interval} · perfil {e.profile} · {minutes} min simulados (restante do candle em andamento) · previsão #{e.prediction.id} feita na abertura do candle ({brt(e.prediction.made_at)}), não refeita para o
        tempo restante · {e.prediction.model_id} · saída no fechamento do candle (aproximação de execução)
      </p>
    </div>
  );
}
