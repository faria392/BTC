import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { LineChart } from "../components/LineChart";
import { Card, Notice, Stat, Table } from "../components/ui";
import { brt, pct, usd } from "../lib/format";
import { MODE_LABEL, STATUS_LABEL as STATUS, sim, type SimConfig, type SimDecision, type SimMode, type SimSessionRow, type SimSummary } from "../lib/sim";

const MODE_STYLE: Record<SimMode, string> = {
  synthetic: "border-hypothetical/50 bg-hypothetical/15 text-hypothetical",
  replay: "border-historical/50 bg-historical/15 text-historical",
  prospective: "border-forecast/50 bg-forecast/15 text-forecast",
};
const signed = (x: number, d = 2) => `${x > 0 ? "+" : ""}${usd(x, d)}`;
const bp = (x: number | undefined) => (x == null ? "—" : `${x > 0 ? "+" : ""}${(x * 100).toFixed(2)}%`);
const input = "num mt-1 block w-full rounded-lg border border-ink-600 bg-ink-950 px-3 py-2 text-sm text-ink-100 focus:border-forecast focus:outline-none";

function ModeBadge({ mode }: { mode: SimMode }) {
  return <span className={`rounded border px-2 py-0.5 text-xs font-semibold uppercase tracking-wider ${MODE_STYLE[mode]}`}>{MODE_LABEL[mode]}</span>;
}

export function PaperSim() {
  const [cfg, setCfg] = useState<SimConfig | null>(null);
  const [rows, setRows] = useState<SimSessionRow[]>([]);
  const [id, setId] = useState("");
  const [sm, setSm] = useState<SimSummary | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const reloadList = useCallback(() => sim.sessions().then(setRows).catch((e: Error) => setErr(e.message)), []);
  useEffect(() => {
    sim.config().then(setCfg).catch((e: Error) => setErr(e.message));
    void reloadList();
  }, [reloadList]);
  useEffect(() => { if (!id && rows.length) setId(rows[0].id); }, [rows, id]);
  useEffect(() => {
    if (!id) return setSm(null);
    sim.summary(id).then(setSm).catch((e: Error) => setErr(e.message));
  }, [id]);

  return (
    <div className="space-y-4">
      <Notice>
        Paper trading com <strong>dinheiro fictício</strong>: nenhuma ordem real, nenhuma credencial. Spot long/flat, sem alavancagem.
        Simular não prova que exista estratégia lucrativa.
      </Notice>
      {err && <Notice tone="error">{err}</Notice>}
      <div className="grid items-start gap-4 xl:grid-cols-[360px_minmax(0,1fr)]">
        {cfg && <NewSession cfg={cfg} onCreated={(s) => { setId(s.session.id); setSm(s); void reloadList(); }} onError={setErr} />}
        <div className="min-w-0 space-y-4">
          <Card title="Sessão" actions={rows.length > 0 && (
            <select aria-label="Sessão" value={id} onChange={(e) => setId(e.target.value)} className="max-w-72 rounded border border-ink-600 bg-ink-850 px-2 py-1 text-xs">
              {rows.map((r) => <option key={r.id} value={r.id}>{MODE_LABEL[r.mode]} · {r.policy_version} · {brt(r.created_at_utc)} · {STATUS[r.status]}</option>)}
            </select>)}>
            {!sm ? <p className="text-sm text-ink-400">Nenhuma sessão. Crie uma ao lado.</p>
              : <SessionView key={sm.session.id} initial={sm} onChange={(s) => { setSm(s); void reloadList(); }} onError={setErr} />}
          </Card>
          <Card title="Perfis Conservador, Equilibrado e Agressivo">
            <p className="text-sm text-ink-300"><strong className="text-hypothetical">Avaliação pendente.</strong> Os perfis são experimentais e
              não são aplicados às decisões da simulação: seus limiares eram só de demonstração e nunca foram validados.</p>
          </Card>
        </div>
      </div>
    </div>
  );
}

function NewSession({ cfg, onCreated, onError }: { cfg: SimConfig; onCreated: (s: SimSummary) => void; onError: (e: string) => void }) {
  const d = cfg.defaults;
  const [mode, setMode] = useState<SimMode>("synthetic");
  const [policy, setPolicy] = useState("evidence_gate_v1");
  const [f, setF] = useState({ initial_cash: String(d.initial_cash), stake: String(d.stake), fee_bps: String(d.fee_bps),
    slippage_bps: String(d.slippage_bps), hold_candles: String(d.hold_candles), n_candles: "2000", seed: "42",
    replay_start: (cfg.modes.replay.first_start ?? "").slice(0, 10) });
  const [busy, setBusy] = useState(false);
  const policies = cfg.policies.filter((p) => p.modes.includes(mode));
  useEffect(() => { if (!policies.some((p) => p.id === policy)) setPolicy("evidence_gate_v1"); }, [mode, policies, policy]);
  const num = (k: keyof typeof f) => Number(f[k].replace(",", "."));
  const field = (k: keyof typeof f, label: string, hint?: string, type = "number") => (
    <label className="text-xs text-ink-300">{label}
      <input type={type} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} className={input} />
      {hint && <span className="mt-0.5 block text-[11px] text-ink-400">{hint}</span>}
    </label>
  );
  async function create() {
    setBusy(true);
    try {
      const body: Record<string, unknown> = { mode, policy_id: policy, initial_cash: num("initial_cash"), stake: num("stake"),
        fee_bps: num("fee_bps"), slippage_bps: num("slippage_bps"), hold_candles: num("hold_candles"), n_candles: num("n_candles") };
      if (mode === "synthetic") body.seed = num("seed");
      if (mode === "replay") body.replay_start = `${f.replay_start}T00:00:00Z`;
      onCreated(await sim.create(body));
    } catch (e) { onError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  }
  const m = cfg.modes[mode];
  return (
    <Card title="Nova sessão">
      <div className="space-y-3">
        <div className="grid grid-cols-3 gap-1 rounded-lg border border-ink-600 p-1" role="group" aria-label="Modo">
          {(Object.keys(cfg.modes) as SimMode[]).map((k) => (
            <button key={k} aria-pressed={mode === k} disabled={!cfg.modes[k].available} title={cfg.modes[k].note} onClick={() => setMode(k)}
              className={`rounded px-2 py-1.5 text-xs disabled:cursor-not-allowed disabled:opacity-40 ${mode === k ? "bg-ink-700 text-ink-100" : "text-ink-300"}`}>
              {cfg.modes[k].label}
            </button>
          ))}
        </div>
        <p className="text-xs text-ink-400">{m.note}</p>
        {!cfg.modes.prospective.available && <p className="text-[11px] text-ink-400">Prospectivo: {cfg.modes.prospective.note}</p>}
        <label className="text-xs text-ink-300">Política
          <select value={policy} onChange={(e) => setPolicy(e.target.value)} className={input}>
            {policies.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
          <span className="mt-0.5 block text-[11px] text-ink-400">{policy === "engine_test_v1"
            ? "Compra mecânica para testar execução, custos e saldo. Não é estratégia."
            : "Só compra com previsão validada. Hoje nenhuma previsão está validada: o esperado é “sem operação”."}</span>
        </label>
        <div className="grid grid-cols-2 gap-3">
          {field("initial_cash", "Saldo inicial (USDT fictícios)")}
          {field("stake", "Valor por operação", "sem alavancagem")}
          {field("fee_bps", "Taxa (bps por lado)")}
          {field("slippage_bps", "Slippage + spread (bps/lado)")}
          {field("hold_candles", "Holding (candles de 15m)")}
          {field("n_candles", "Candles a simular")}
          {mode === "synthetic" && field("seed", "Semente")}
          {mode === "replay" && field("replay_start", "Início do replay", `entre ${(m.first_start ?? "").slice(0, 10)} e ${(m.last_start ?? "").slice(0, 10)}`, "date")}
        </div>
        <button disabled={busy || !m.available} onClick={create}
          className="w-full rounded-lg bg-forecast/20 px-3 py-2 text-sm font-medium text-forecast hover:bg-forecast/30 disabled:opacity-40">
          {busy ? "Criando…" : "Criar sessão"}
        </button>
      </div>
    </Card>
  );
}

function SessionView({ initial, onChange, onError }: { initial: SimSummary; onChange: (s: SimSummary) => void; onError: (e: string) => void }) {
  const [sm, setSm] = useState(initial);
  const [speed, setSpeed] = useState(4);
  const [onlyRejected, setOnlyRejected] = useState(false);
  const [ds, setDs] = useState<SimDecision[]>([]);
  const inflight = useRef(false);
  const s = sm.session;
  const sid = s.id;
  const done = s.status === "closed" || s.status === "finished";

  const loadDecisions = useCallback(() => sim.decisions(sid, onlyRejected).then(setDs).catch(() => undefined), [sid, onlyRejected]);
  useEffect(() => { void loadDecisions(); }, [loadDecisions]);

  const apply = useCallback((next: SimSummary) => { setSm(next); onChange(next); }, [onChange]);
  const step = useCallback(async (n: number) => {
    if (inflight.current) return;
    inflight.current = true;
    try {
      const r = await sim.advance(sid, sm.session.cursor, n); // cursor esperado: repetir o pedido não duplica
      apply(r.summary);
      void loadDecisions();
    } catch (e) { onError(e instanceof Error ? e.message : String(e)); } finally { inflight.current = false; }
  }, [sid, sm.session.cursor, apply, loadDecisions, onError]);

  useEffect(() => {
    if (s.status !== "running") return;
    const t = window.setInterval(() => void step(speed), 700);
    return () => window.clearInterval(t);
  }, [s.status, speed, step]);

  async function act(a: "start" | "pause" | "close") {
    try { apply(await sim.status(sid, a)); void loadDecisions(); } catch (e) { onError(e instanceof Error ? e.message : String(e)); }
  }

  const curve = useMemo(() => {
    const data: { t: number; v: number }[] = [];
    for (const p of sm.equity_curve) { // o encerramento repete o horário do último candle: fica o valor final
      const t = Math.floor(Date.parse(p.t.split("#")[0]) / 1000);
      if (data.length && data[data.length - 1].t >= t) data[data.length - 1] = { t: data[data.length - 1].t, v: p.v };
      else data.push({ t, v: p.v });
    }
    return [{ name: "Patrimônio", color: "#a78bfa", data }];
  }, [sm.equity_curve]);
  const p0 = s.params.initial_cash;
  const ret = sm.equity / p0 - 1;
  const rejected = sm.decision_counts["sem operação"] ?? 0;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <ModeBadge mode={s.mode} />
          <span className="text-xs text-ink-300">{STATUS[s.status]} · candle {s.cursor} de {s.n_candles}</span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {s.status === "running"
            ? <button onClick={() => act("pause")} className="rounded border border-ink-600 px-3 py-1.5 text-xs">Pausar</button>
            : <button disabled={done} onClick={() => act("start")} className="rounded bg-forecast/20 px-3 py-1.5 text-xs text-forecast disabled:opacity-40">Iniciar</button>}
          <button disabled={done || s.status === "running"} onClick={() => step(1)} className="rounded border border-ink-600 px-3 py-1.5 text-xs disabled:opacity-40">+1 candle</button>
          <select aria-label="Velocidade" value={speed} onChange={(e) => setSpeed(Number(e.target.value))} className="rounded border border-ink-600 bg-ink-850 px-2 py-1.5 text-xs">
            <option value={1}>1 candle/passo</option><option value={4}>4 candles/passo</option><option value={16}>16 candles/passo</option>
          </select>
          <button disabled={s.status === "closed"} onClick={() => act("close")} className="rounded border border-down/40 px-3 py-1.5 text-xs text-down disabled:opacity-40">Encerrar</button>
        </div>
      </div>
      <p className="break-words text-[11px] text-ink-400">
        Origem: {String(s.source.seed != null ? `semente ${s.source.seed}` : s.source.start ?? s.source.since)} · previsão {s.forecast_version} ·
        política {s.policy_version} · motor {s.engine_version} · taxa {s.params.fee_bps} bps + slippage {s.params.slippage_bps} bps por lado ·
        holding {s.params.hold_candles} candle(s){s.mode === "synthetic" ? " · datas fictícias" : ""}
      </p>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Stat label="Patrimônio" value={usd(sm.equity)} hint={`${pct(ret, 2, true)} sobre ${usd(p0, 0)}`} tone={ret >= 0 ? "up" : "down"} />
        <Stat label="Caixa" value={usd(sm.cash)} />
        <Stat label="Resultado realizado" value={signed(sm.realized_pnl)} tone={sm.realized_pnl >= 0 ? "up" : "down"} />
        <Stat label="Não realizado" value={signed(sm.unrealized_pnl)} hint="sem a taxa de saída" tone={sm.unrealized_pnl >= 0 ? "up" : "down"} />
        <Stat label="Custos acumulados" value={usd(sm.costs_total)} hint={`taxas ${usd(sm.fees_total)} · slippage ${usd(sm.slippage_total)}`} />
        <Stat label="Drawdown máximo" value={pct(sm.max_drawdown, 2)} tone={sm.max_drawdown < 0 ? "down" : undefined} />
        <Stat label="Operações" value={sm.trades.length} />
        <Stat label="Sem operação" value={rejected} hint="decisões rejeitadas" />
      </div>
      {sm.position
        ? <Notice>Posição aberta: {sm.position.qty.toFixed(6)} BTC comprados a {usd(sm.position.entry_price)} em {brt(sm.position.entry_time)} · marcação {usd(sm.position.mark)}</Notice>
        : <p className="text-xs text-ink-400">Sem posição aberta.</p>}
      {sm.equity_curve.length > 1 && <LineChart series={curve} height={200} />}

      {sm.trades.length > 0 && (
        <details className="rounded border border-ink-700 p-3">
          <summary className="cursor-pointer text-sm font-semibold">Operações ({sm.trades.length})</summary>
          <div className="mt-2"><Table head={["#", "Entrada", "Preço", "Saída", "Preço", "Custos", "Resultado"]}
            rows={[...sm.trades].reverse().slice(0, 200).map((t) => [t.trade_no, brt(t.entry_time), usd(t.entry_price),
              t.exit_time ? brt(t.exit_time) : "aberta", t.exit_price == null ? "—" : usd(t.exit_price), usd(t.costs),
              t.pnl == null ? "—" : <span className={t.pnl >= 0 ? "text-up" : "text-down"}>{signed(t.pnl)}</span>])} /></div>
        </details>
      )}

      <div>
        <div className="mb-2 flex items-center justify-between gap-2">
          <h3 className="text-sm font-semibold">Histórico de decisões</h3>
          <label className="flex items-center gap-1.5 text-xs text-ink-300">
            <input type="checkbox" checked={onlyRejected} onChange={(e) => setOnlyRejected(e.target.checked)} /> só oportunidades rejeitadas
          </label>
        </div>
        {ds.length === 0 ? <p className="text-sm text-ink-400">Nenhuma decisão ainda. Clique em Iniciar ou +1 candle.</p> : (
          <Table head={["Candle", "Ação", "Motivo", "Previsão (mediana máx/mín/fech)", "Observado (máx/mín/fech)", "Fonte · versões"]}
            rows={ds.map((d) => [
              brt(d.candle_time),
              <span className={d.action === "compra" ? "text-up" : d.action === "venda" ? "text-down" : "text-ink-300"}>{d.action}</span>,
              <span className="block min-w-[22rem] whitespace-normal font-sans text-xs text-ink-300">{d.reason}</span>,
              d.forecast ? `${bp(d.forecast.u.q50)} / ${bp(d.forecast.d.q50)} / ${bp(d.forecast.r.q50)}` : "—",
              d.realized ? `${bp(d.realized.u)} / ${bp(d.realized.d)} / ${bp(d.realized.r)}` : "—",
              <span className="text-[11px] text-ink-400">{d.data_source} · {d.forecast_version} · {d.policy_version}</span>,
            ])} />
        )}
      </div>
    </div>
  );
}
