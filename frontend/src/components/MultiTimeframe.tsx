import { useEffect, useRef, useState } from "react";
import { api, type LivePrediction, type ModelMeta } from "../lib/api";
import { brt } from "../lib/format";
import { horizonLabel } from "../lib/scenarios";
import { Notice, Table } from "./ui";
import { BLOCK_MESSAGE, LIVE_DEVIATION_NOTE, blockActive, liveAllowed } from "../lib/blocked";

const frames = ["1m", "5m", "15m", "30m", "1h", "4h"];
const examples = [0.55, 0.68, 0.72, 0.61, 0.48, 0.38];

export function MultiTimeframe({ demo }: { demo: boolean }) {
  const [models, setModels] = useState<ModelMeta[]>([]);
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [results, setResults] = useState<Record<string, LivePrediction>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(Date.now());
  const request = useRef<AbortController | null>(null);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 10000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    if (!demo) {
      setError("");
      api<ModelMeta[]>("/models", { signal: controller.signal }).then((items) => {
        if (controller.signal.aborted) return;
        setModels(items);
        // The user chooses the artifact; never pick a model by observed performance.
      }).catch(() => { if (!controller.signal.aborted) setError("Não foi possível carregar os modelos. O exemplo fictício continua disponível."); });
    }
    return () => { controller.abort(); request.current?.abort(); request.current = null; };
  }, [demo]);

  const blocked = !liveAllowed();

  async function update() {
    if (blocked) return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true); setResults({}); setErrors({});
    const timeout = window.setTimeout(() => controller.abort(), 30000);
    try {
      const pairs = Object.entries(selected).filter(([, id]) => id);
      const settled = await Promise.allSettled(pairs.map(async ([frame, id]) => {
        const prediction = await api<LivePrediction>(`/predict/latest?model_id=${encodeURIComponent(id)}`, {
          method: "POST", headers: { "X-BQL-Client": "1" }, signal: controller.signal,
        });
        if (prediction.interval !== frame || prediction.model_id !== id || !Number.isFinite(prediction.p_up) ||
          prediction.p_up < 0 || prediction.p_up > 1 || !Number.isFinite(Date.parse(prediction.exit_time))) {
          throw new Error("Previsão incompatível com o intervalo ou modelo selecionado.");
        }
        return prediction;
      }));
      if (request.current !== controller) return;
      const next: Record<string, LivePrediction> = {};
      const failed: Record<string, string> = {};
      settled.forEach((result, i) => {
        const frame = pairs[i][0];
        if (result.status === "fulfilled") next[frame] = result.value;
        else failed[frame] = "Previsão indisponível. Tente novamente.";
      });
      setResults(next); setErrors(failed); setNow(Date.now());
    } finally {
      window.clearTimeout(timeout);
      if (request.current === controller) setBusy(false);
    }
  }

  return <div className="space-y-3">
    {!demo && <>
      {blocked && <Notice tone="warn">{BLOCK_MESSAGE}</Notice>}
      {!blocked && blockActive() && <Notice tone="warn">{LIVE_DEVIATION_NOTE}</Notice>}
      {error && <Notice tone="warn">{error}</Notice>}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-2xl text-xs text-ink-400">Selecione um modelo para cada intervalo disponível. O cálculo usa o endpoint de candles fechados; não treina modelos, não consulta o holdout de pesquisa e não combina probabilidades.</p>
        <button disabled={blocked || busy || !Object.values(selected).some(Boolean)} onClick={update}
          className="rounded-lg bg-forecast/20 px-4 py-2 text-sm text-forecast disabled:opacity-40">{busy ? "Calculando intervalos…" : "Atualizar selecionados"}</button>
      </div>
    </>}
    <Table head={["Timeframe", "Prob. alta", "Viés direcional", "Horizonte", "Modelo / origem", "Atualização"]}
      rows={frames.map((frame, index) => {
        const prediction = results[frame];
        const expired = prediction && Date.parse(prediction.exit_time) <= now;
        const probability = demo ? examples[index] : prediction?.p_up;
        const bias = probability == null ? "Indisponível" : probability > 0.55 ? "Alta" : probability < 0.45 ? "Baixa" : "Neutra";
        const available = models.filter(m => m.spec.interval === frame);
        return [<span className={frame === "15m" ? "font-bold text-forecast" : ""}>{frame}{frame === "15m" ? " · principal" : ""}</span>,
          probability == null ? "—" : `${(probability * 100).toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%${!demo && expired ? " (expirada)" : ""}`,
          <span className={bias === "Alta" ? "text-up" : bias === "Baixa" ? "text-down" : "text-ink-300"}>{bias}</span>,
          demo ? horizonLabel(frame, 1) : prediction ? horizonLabel(prediction.interval, prediction.horizon) : "—",
          demo ? "Ilustrativo" : <select aria-label={`Modelo para ${frame}`} disabled={busy || !available.length}
            className="max-w-52 rounded border border-ink-600 bg-ink-850 p-2 text-xs" value={selected[frame] ?? ""}
            onChange={e => { setSelected(s => ({ ...s, [frame]: e.target.value })); setResults(r => { const copy = { ...r }; delete copy[frame]; return copy; }); setErrors(r => ({ ...r, [frame]: "" })); }}>
            <option value="">{available.length ? "Selecione um modelo" : "Sem modelo disponível"}</option>
            {available.map(m => <option key={m.model_id} value={m.model_id}>{m.model_name} · h{m.spec.horizon} · {m.model_id}</option>)}
          </select>,
          demo ? "Exemplo fictício" : errors[frame] || (prediction ? `${brt(prediction.decision_time)} BRT` : busy && selected[frame] ? "Calculando…" : "Sem previsão carregada")];
      })} />
    {!demo && <p className="text-xs text-ink-400">Previsões calculadas em paralelo podem ter instantes de decisão diferentes. Confira a atualização e o horizonte de cada linha. Uma previsão expirada não é um sinal atual.</p>}
  </div>;
}
