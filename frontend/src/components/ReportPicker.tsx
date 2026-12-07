import { useEffect, useState } from "react";
import { api, type Report, type ReportListItem } from "../lib/api";
import { useApi } from "../lib/useApi";
import { brt } from "../lib/format";
import { Notice } from "./ui";
import { BLOCK_MESSAGE } from "../lib/blocked";

/** Lista os relatórios de experimento e carrega o selecionado. */
export function useReport() {
  const all = useApi<ReportListItem[]>("/experiments");
  const usable = all.data?.filter((r) => !r.blocked) ?? null;
  const nBlocked = (all.data?.length ?? 0) - (usable?.length ?? 0);
  const list = { ...all, data: usable };
  const [id, setId] = useState<string>("");
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // padrão: o experimento completo mais recente (ablações e testes parciais têm menos modelos)
    if (!id && list.data?.length) setId((list.data.find((r) => r.models.length >= 4) ?? list.data[0]).id);
  }, [list.data, id]);

  useEffect(() => {
    if (!id) return;
    api<Report>(`/experiments/${id}`)
      .then((r) => {
        setReport(r);
        setError(null);
      })
      .catch((e: Error) => setError(e.message));
  }, [id]);

  const picker = (
    <div className="flex flex-wrap items-center gap-2">
      <select className="max-w-md rounded border border-ink-600 bg-ink-850 px-2 py-1 text-xs" value={id} onChange={(e) => setId(e.target.value)}>
        {list.data?.map((r) => (
          <option key={r.id} value={r.id}>
            {r.interval} · h={r.horizon} · {brt(r.created_at_utc)}
            {r.holdout_evaluated ? " · HOLDOUT" : ""}
            {r.notes ? ` · ${r.notes.slice(0, 48)}` : ""}
          </option>
        ))}
      </select>
    </div>
  );
  const notice =
    list.error || error ? (
      <Notice tone="error">{list.error || error}</Notice>
    ) : list.data && !list.data.length && nBlocked ? (
      <Notice tone="warn">
        {nBlocked} relatório(s) ocultado(s): usam dados do período bloqueado (teste até 08/12/2025 no E1/E2). {BLOCK_MESSAGE}
        {" "}Os resultados do E3 estão em <code>docs/PREREG_E3_1H.md</code>.
      </Notice>
    ) : list.data && !list.data.length ? (
      <Notice tone="warn">
        Nenhum experimento. Rode <code>btcquant fetch</code> e <code>btcquant experiment</code>.
      </Notice>
    ) : null;
  return { report, picker, notice };
}
