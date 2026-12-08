import { useEffect, useRef, useState } from "react";
import { api, type LivePrediction, type ModelMeta } from "../lib/api";
import { brt, bps, pct, usd } from "../lib/format";
import { Card, EstimateStatus, KindTag, Notice, Stat } from "./ui";
import { horizonLabel } from "../lib/scenarios";
import { BLOCK_MESSAGE, blockActive, liveAllowed } from "../lib/blocked";
import { MANUAL_EVENT, PROFILES, TF_MINUTES, manual, type ManualEntry, type Profile, type Timeframe } from "../lib/manual";

const DECISION = {
  long: { label: "COMPRA SIMULADA", cls: "bg-up/15 text-up border-up/40" },
  short: { label: "VENDA SIMULADA", cls: "bg-down/15 text-down border-down/40" },
  flat: { label: "NÃO OPERAR", cls: "bg-ink-800 text-ink-300 border-ink-600" },
} as const;

export function PredictionPanel({ capital, timeframe, onPrediction }: {
  capital: number; timeframe: Timeframe; onPrediction?: (p: LivePrediction | null) => void;
}) {
  const [models, setModels] = useState<ModelMeta[] | null>(null);
  const [modelId, setModelId] = useState<string>("");
  const [pred, setPred] = useState<LivePrediction | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [expired, setExpired] = useState(false);
  const [entry, setEntry] = useState<ManualEntry | null>(null);
  const [entering, setEntering] = useState(false);
  const [profile, setProfile] = useState<Profile>("nenhum");
  const request = useRef<AbortController | null>(null);
  const [now, setNow] = useState(Date.now());
  // Só modelos treinados no timeframe escolhido: o de 15m nunca substitui o de 5m (horizontes e features diferentes).
  const tfModels = models?.filter((m) => m.spec.interval === timeframe) ?? null;
  const current = tfModels?.find((m) => m.model_id === modelId);

  useEffect(() => {
    const controller = new AbortController();
    api<ModelMeta[]>("/models", { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(30000)]) })
      .then((m) => {
        if (controller.signal.aborted) return;
        setModels(m);
      })
      .catch((e: Error) => { if (!controller.signal.aborted) setErr(e.message); });
    return () => { controller.abort(); request.current?.abort(); };
  }, []);

  useEffect(() => { // trocar de timeframe limpa a previsão e escolhe o modelo mais recente daquele timeframe
    setModelId(tfModels?.length ? tfModels[tfModels.length - 1].model_id : "");
    setPred(null);
    setEntry(null);
    onPrediction?.(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [timeframe, models]);

  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1_000); // contagem regressiva por segundo
    return () => window.clearInterval(t);
  }, []);

  useEffect(() => {
    setExpired(false);
    if (!pred) return;
    const delay = Math.max(0, Date.parse(pred.exit_time) - Date.now());
    const timer = window.setTimeout(() => { setExpired(true); onPrediction?.(null); }, Math.min(delay, 2147483647));
    return () => window.clearTimeout(timer);
  }, [pred, onPrediction]);

  const blocked = !liveAllowed();

  async function run() {
    if (!modelId || blocked) return;
    setBusy(true);
    setPred(null);
    setEntry(null);
    onPrediction?.(null);
    const controller = new AbortController();
    request.current?.abort();
    request.current = controller;
    try {
      const fetchPred = () => api<LivePrediction>(`/predict/latest?model_id=${encodeURIComponent(modelId)}`, { method: "POST", headers: { "X-BQL-Client": "1" }, signal: AbortSignal.any([controller.signal, AbortSignal.timeout(30000)]) });
      let p = await fetchPred();
      // Logo após a virada do candle a Binance pode ainda não ter publicado o candle recém-fechado: a resposta
      // seria a previsão do candle que acabou de terminar. Nesse caso, tenta de novo algumas vezes (mesmo pedido).
      for (let i = 0; i < 4 && !controller.signal.aborted && Date.parse(p.exit_time) <= Date.now(); i++) {
        await new Promise((r) => window.setTimeout(r, 2000));
        p = await fetchPred();
      }
      if (controller.signal.aborted) return;
      if (Date.parse(p.exit_time) <= Date.now()) throw new Error("O candle novo ainda não foi publicado pela Binance. Tente “Prever agora” em alguns segundos.");
      if (p.model_id !== modelId || !DECISION[p.decision] || !Number.isFinite(p.p_up) || p.p_up < 0 || p.p_up > 1 || !Number.isFinite(Date.parse(p.exit_time))) throw new Error("Previsão inválida ou incompatível com o modelo selecionado.");
      setPred(p);
      onPrediction?.(p);
      setErr(null);
    } catch (e) {
      if (!controller.signal.aborted) setErr(e instanceof Error ? e.message : String(e));
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  const d = pred ? DECISION[pred.decision] : null;
  const remainingS = pred ? Math.max(0, Math.floor((Date.parse(pred.exit_time) - now) / 1000)) : 0;
  const mmss = `${Math.floor(remainingS / 60)}:${String(remainingS % 60).padStart(2, "0")}`;
  const urgent = remainingS <= 60;
  return (
    <Card
      title={`Previsão do modelo · base ${timeframe}`}
      kind="forecast"
      actions={
        <div className="flex items-center gap-2">
          <select
            aria-label="Modelo de previsão"
            disabled={busy}
            className="max-w-48 rounded border border-ink-600 bg-ink-850 px-2 py-1 text-xs"
            value={modelId}
            onChange={(e) => { setModelId(e.target.value); setPred(null); onPrediction?.(null); }}
          >
            {!tfModels?.length && <option value="">sem modelo de {timeframe}</option>}
            {tfModels?.map((m) => (
              <option key={m.model_id} value={m.model_id}>
                {m.experimental ? "experimental · " : ""}{m.model_name} · {m.spec.interval} h{m.spec.horizon}{m.blocked ? " · treinado com período bloqueado" : ""}
              </option>
            ))}
          </select>
          <button
            onClick={run}
            disabled={!modelId || busy || blocked}
            title={blocked ? BLOCK_MESSAGE : undefined}
            className="rounded bg-forecast/20 px-2.5 py-1 text-xs font-medium text-forecast hover:bg-forecast/30 disabled:opacity-40"
          >
            {busy ? "calculando…" : "Prever agora"}
          </button>
        </div>
      }
    >
      <div className="mb-3">
        <EstimateStatus
          method={tfModels?.length ? `${current?.experimental ? "Modelo experimental" : "Modelo treinado"} (${current?.model_name ?? tfModels[tfModels.length - 1].model_name}, ${timeframe})` : `Nenhum modelo de ${timeframe}`}
          validation={{ label: current?.experimental ? "Pendente: experimental (E6)" : "Pendente: sem vantagem líquida demonstrada", ok: false }}
          availability={!tfModels?.length
            ? { label: "Indisponível", tone: "warn" }
            : blocked
            ? { label: "Bloqueada até 01/01/2027", tone: "blocked" }
            : blockActive()
              ? { label: "Disponível por exceção (desvio D1)", tone: "warn" }
              : { label: "Disponível", tone: "ok" }}
        >
          <p><strong className="text-ink-300">O que estima:</strong> probabilidade de o candle de {timeframe} em andamento fechar acima da abertura e o
            movimento médio previsto, com candles já fechados. Não estima máxima, mínima nem intervalo de previsão.</p>
          {timeframe === "15m" ? <>
            <p><strong className="text-ink-300">Evidência:</strong> AUC ≈ 0,55 nos experimentos E1 e E3; a vantagem por operação (~1–4 bps) fica
              abaixo dos custos (10–23 bps). Uma probabilidade alta ou um relatório associado não comprovam vantagem líquida.</p>
            <p><strong className="text-ink-300">Dados:</strong> o modelo de 15m disponível foi treinado até 07/12/2026. A previsão ao vivo consulta candles atuais.</p>
          </> : <p><strong className="text-ink-300">Evidência (E6, walk-forward 07/2023–11/2026):</strong>{" "}
            {current?.e6?.auc != null
              ? `AUC ${current.e6.auc.toFixed(3)}, ECE ${(current.e6.ece ?? 0).toFixed(3)}; política com 23 bps: ${current.e6.economic?.c23?.trades ?? 0} operações.`
              : "ver docs/PREREG_E6_5M.md."}{" "}
            Modelo treinado com candles nativos de 5m até o corte do snapshot (08/12/2026); o modelo de 15m nunca é usado no lugar dele.</p>}
          <p><strong className="text-ink-300">Registro de protocolo:</strong> {blocked ? BLOCK_MESSAGE
            : "o bloqueio do período reservado foi retirado do app por decisão do usuário (desvios D1 e D3), registrado em docs/PREREG_E4_EXTREMES.md."}</p>
        </EstimateStatus>
      </div>
      {err && <Notice tone="error">{err}</Notice>}
      {tfModels && !tfModels.length && (
        <Notice tone="warn">
          Previsão indisponível: nenhum modelo de {timeframe} foi treinado.
        </Notice>
      )}
      {!pred && !blocked && tfModels?.length ? (
        <div className="flex flex-wrap items-center gap-3 rounded border border-ink-700 bg-ink-850 p-3">
          <button disabled className="rounded bg-hypothetical/20 px-3 py-1.5 text-sm font-medium text-hypothetical opacity-40">Simular entrada</button>
          <span className="text-xs text-ink-400">Primeiro clique em <strong className="text-ink-300">Prever agora</strong> (no topo deste card).
            A simulação fica vinculada à previsão exibida.</span>
        </div>
      ) : null}
      {pred && d && (
        <div className="space-y-4">
          {expired ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-hypothetical/40 bg-hypothetical/10 p-3 text-sm text-amber-100" role="status">
              <span>
                Previsão expirada às {brt(pred.exit_time).slice(-5)}{entry ? " (sua simulação deste candle está salva no histórico)" : " sem simulação registrada"}.
                Os valores abaixo são do candle anterior. Quando quiser, gere a previsão do candle atual.
              </span>
              <button onClick={run} disabled={busy || blocked || !modelId}
                className="rounded bg-forecast/20 px-3 py-1.5 text-sm font-medium text-forecast hover:bg-forecast/30 disabled:opacity-40">
                {busy ? "calculando…" : "Prever o candle atual"}
              </button>
            </div>
          ) : (
            <div className={`flex flex-wrap items-center gap-2 rounded border p-2 text-sm ${urgent ? "border-hypothetical/40 bg-hypothetical/10 text-amber-100" : "border-ink-700 text-ink-300"}`} role="timer" aria-live={urgent ? "polite" : "off"}>
              <strong className="tabular-nums">{mmss}</strong>
              <span>
                {entry
                  ? `para a simulação encerrar (fechamento às ${brt(pred.exit_time).slice(-5)}).`
                  : urgent
                    ? "— menos de 1 minuto: simule agora ou esta previsão vence sem entrada."
                    : `para esta previsão expirar (${brt(pred.exit_time).slice(-5)}). Uma simulação por candle.`}
              </span>
            </div>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className={`rounded border px-3 py-1 text-sm font-bold tracking-wide ${d.cls}`}>{d.label}</span>
            <span className="text-xs text-ink-400">
              {pred.model_name} · base {pred.interval} · previsão de {horizonLabel(pred.interval, pred.horizon)}
            </span>
          </div>
          <p className="text-sm text-ink-300">{pred.reason}.</p>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-1 rounded border border-ink-700 p-3 text-xs sm:grid-cols-3">
            <div><dt className="text-ink-400">Timeframe-base</dt><dd className="text-ink-100">{pred.interval}</dd></div>
            <div><dt className="text-ink-400">Horizonte</dt><dd className="text-ink-100">{pred.horizon} candle ({horizonLabel(pred.interval, pred.horizon)})</dd></div>
            <div><dt className="text-ink-400">Candle-alvo</dt><dd className="text-ink-100">{brt(pred.decision_time)} → {brt(pred.exit_time).slice(-5)}</dd></div>
            <div><dt className="text-ink-400">Previsão feita às</dt><dd className="text-ink-100">{brt(pred.decision_time)} (abertura)</dd></div>
            <div><dt className="text-ink-400">Encerramento</dt><dd className="text-ink-100">{brt(pred.exit_time)}</dd></div>
            <div><dt className="text-ink-400">Próximo candle completo</dt><dd className="text-ink-100">previsto às {brt(pred.exit_time).slice(-5)}</dd></div>
          </dl>
          <p className="text-xs text-ink-400">
            Esta é a previsão do <strong className="text-ink-300">candle em andamento</strong>, feita na abertura dele. Simular agora cobre só os
            ~{Math.max(0, Math.ceil((Date.parse(pred.exit_time) - now) / 60_000))} de {TF_MINUTES[timeframe]} min restantes; não é uma previsão nova
            para esse restante nem a previsão do próximo candle completo.
          </p>
          <div className="flex flex-wrap items-center gap-3 rounded border border-ink-700 bg-ink-850 p-3">
            <button
              disabled={expired || entering || entry != null || !pred.prediction_id}
              onClick={async () => {
                setEntering(true);
                try {
                  const e = await manual.enter(pred.prediction_id, profile);
                  setEntry(e);
                  window.dispatchEvent(new Event(MANUAL_EVENT));
                } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setEntering(false); }
              }}
              className="rounded bg-hypothetical/20 px-3 py-1.5 text-sm font-medium text-hypothetical hover:bg-hypothetical/30 disabled:opacity-40"
            >
              {entering ? "Registrando…" : entry ? "Simulação registrada" : pred.p_up >= 0.5 ? "Simular entrada" : "Acompanhar previsão"}
            </button>
            <label className="text-xs text-ink-400">perfil (experimental){" "}
              <select aria-label="Perfil de simulação" value={profile} disabled={entry != null} onChange={(e) => setProfile(e.target.value as Profile)}
                className="ml-1 rounded border border-ink-600 bg-ink-850 px-1.5 py-1 text-xs text-ink-100">
                {PROFILES.map((p) => <option key={p} value={p}>{p}</option>)}
              </select>
            </label>
            <span className="text-xs text-ink-400">
              {entry
                ? `Entrada às ${brt(entry.entry_time)} a ${usd(entry.entry_price)}; encerra no fechamento às ${brt(entry.exit_time)}.`
                : pred.p_up >= 0.5
                  ? "Compra fictícia ao primeiro preço depois do clique, encerrada no fechamento deste candle. Teste seu, não recomendação do modelo."
                  : "Previsão de baixa: registra só o acerto da direção, sem resultado financeiro (spot não tem venda a descoberto)."}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            <Stat label="Prob. alta" value={pct(pred.p_up, 1)} tone={pred.p_up >= 0.5 ? "up" : "down"} />
            <Stat label="Queda ou estabilidade" value={pct(pred.p_down, 1)} hint="complemento de P(retorno > 0)" />
            <Stat label="Movimento previsto" value={pct(pred.mu, 3, true)} hint={`${bps(pred.mu)} · retorno logarítmico`} />
            <Stat label="Intervalo de previsão" value="indisponível" tone="muted" hint="regressão quantílica: fase 2" />
            <Stat label="Retorno bruto est." value={pct(pred.expected_gross_return, 3)} kind="hypothetical" />
            <Stat label="Custo ida+volta" value={pct(pred.cost_round_trip, 3)} hint={bps(pred.cost_round_trip)} kind="hypothetical" />
            <Stat
              label="Retorno líquido est."
              value={pct(pred.expected_net_return, 3, true)}
              tone={pred.expected_net_return > 0 ? "up" : "muted"}
              kind="hypothetical"
            />
            <Stat
              label={`Resultado estimado (${usd(capital, 0)} USDT fictícios)`}
              value={pred.decision === "flat" ? "0,00" : usd(capital * pred.expected_net_return)}
              hint="aproximação do modelo, não garantida; sem conversão para reais"
              kind="hypothetical"
            />
            <Stat label="Preço de referência" value={`${usd(pred.reference_close)} USDT`} hint="fechamento do candle da decisão" kind="observed" />
            <Stat label="Take profit experimental" value="Não definido" hint="não inferido da média prevista" />
            <Stat label="Stop loss experimental" value="Não definido" hint="sem estimativa de perda máxima" />
            <Stat label="Risco/retorno" value="Indisponível" hint="requer cenários de ganho e perda" />
          </div>
          <div className="grid grid-cols-1 gap-1 text-xs text-ink-400 sm:grid-cols-2">
            <span>Decisão em: {brt(pred.decision_time)} BRT</span>
            <span>Janela termina: {brt(pred.exit_time)} BRT</span>
          </div>
          <div className="rounded border border-ink-700 bg-ink-850 p-3 text-xs text-ink-400">
            <div className="mb-1 flex items-center gap-2 font-semibold text-ink-300">
              Qualidade e limitações <KindTag kind="historical" />
            </div>
            <ul className="list-disc space-y-0.5 pl-4">
              {pred.limitations.map((l) => (
                <li key={l}>{l}</li>
              ))}
              <li>
                {pred.validated_by_report
                  ? `Relatório associado: ${pred.validated_by_report}. A associação não comprova rentabilidade nem validação estatística.`
                  : "Modelo sem relatório de validação associado: trate como não validado."}
              </li>
              <li>Esta consulta não registra uma operação no paper trading e não envia ordens.</li>
            </ul>
          </div>
        </div>
      )}
    </Card>
  );
}

