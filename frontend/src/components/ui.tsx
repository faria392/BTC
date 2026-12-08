import type { ReactNode } from "react";

/** Tipos de informação — sempre explícitos na interface. */
export type Kind = "observed" | "forecast" | "hypothetical" | "historical";

const KIND: Record<Kind, { label: string; cls: string; title: string }> = {
  observed: { label: "Observado", cls: "text-observed border-ink-600 bg-ink-800", title: "Dado de mercado já ocorrido" },
  forecast: {
    label: "Previsão",
    cls: "text-forecast border-forecast/40 bg-forecast/10",
    title: "Estimativa de um modelo sobre o futuro — incerta",
  },
  hypothetical: {
    label: "Hipotético",
    cls: "text-hypothetical border-hypothetical/40 bg-hypothetical/10",
    title: "Cenário simulado com suposições (custos, capital fictício)",
  },
  historical: {
    label: "Histórico",
    cls: "text-historical border-historical/40 bg-historical/10",
    title: "Resultado de backtest/validação passada — não é previsão do próximo candle",
  },
};

export function KindTag({ kind }: { kind: Kind }) {
  const k = KIND[kind];
  return (
    <span title={k.title} className={`inline-flex items-center rounded border px-1.5 py-px text-[10px] font-medium uppercase tracking-wider ${k.cls}`}>
      {k.label}
    </span>
  );
}

export function Card({ title, kind, actions, children, className = "" }: {
  title?: ReactNode;
  kind?: Kind;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`rounded-lg border border-ink-700 bg-ink-900 ${className}`}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-ink-700 px-4 py-2.5">
          <div className="flex items-center gap-2 text-sm font-semibold text-ink-100">
            {title}
            {kind && <KindTag kind={kind} />}
          </div>
          {actions}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function Stat({ label, value, hint, tone, kind }: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: "up" | "down" | "muted";
  kind?: Kind;
}) {
  const color = tone === "up" ? "text-up" : tone === "down" ? "text-down" : tone === "muted" ? "text-ink-400" : "text-ink-100";
  return (
    <div className="min-w-0">
      <div className="flex items-center gap-1.5 text-[11px] uppercase tracking-wider text-ink-400">
        {label}
        {kind && <KindTag kind={kind} />}
      </div>
      <div className={`num mt-1 truncate text-lg font-semibold ${color}`}>{value}</div>
      {hint && <div className="mt-0.5 text-xs text-ink-400">{hint}</div>}
    </div>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warn" | "error"; children: ReactNode }) {
  const cls =
    tone === "error"
      ? "border-down/40 bg-down/10 text-red-200"
      : tone === "warn"
        ? "border-hypothetical/40 bg-hypothetical/10 text-amber-100"
        : "border-ink-600 bg-ink-850 text-ink-300";
  return <div className={`rounded-md border px-3 py-2 text-sm ${cls}`}>{children}</div>;
}

export function Pending({ title, items }: { title: string; items: string[] }) {
  return (
    <Card title={title}>
      <p className="text-sm text-ink-300">
        Página ainda <strong>não implementada</strong> nesta versão (0.6). Planejado no roadmap:
      </p>
      <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-ink-400">
        {items.map((i) => (
          <li key={i}>{i}</li>
        ))}
      </ul>
    </Card>
  );
}

export function Table({ head, rows }: { head: ReactNode[]; rows: ReactNode[][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-ink-700 text-left text-[11px] uppercase tracking-wider text-ink-400">
            {head.map((h, i) => (
              <th key={i} className="whitespace-nowrap px-2 py-2 font-medium">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-ink-800 hover:bg-ink-850">
              {r.map((c, j) => (
                <td key={j} className="num whitespace-nowrap px-2 py-1.5">
                  {c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}


/** Estado curto de uma previsão (método, validação, disponibilidade) e, recolhida, a explicação completa. */
export function EstimateStatus({ method, validation, availability, children }: {
  method: string;
  validation: { label: string; ok: boolean };
  availability: { label: string; tone: "ok" | "warn" | "blocked" };
  children?: ReactNode;
}) {
  const av = availability.tone === "ok" ? "text-up" : availability.tone === "blocked" ? "text-down" : "text-hypothetical";
  return (
    <div className="space-y-2">
      <dl className="grid grid-cols-1 gap-2 text-sm sm:grid-cols-3">
        <div className="rounded border border-ink-700 bg-ink-850 px-3 py-2"><dt className="text-[11px] uppercase tracking-wider text-ink-400">Método</dt><dd className="mt-0.5 text-ink-100">{method}</dd></div>
        <div className="rounded border border-ink-700 bg-ink-850 px-3 py-2"><dt className="text-[11px] uppercase tracking-wider text-ink-400">Validação</dt><dd className={`mt-0.5 ${validation.ok ? "text-up" : "text-hypothetical"}`}>{validation.label}</dd></div>
        <div className="rounded border border-ink-700 bg-ink-850 px-3 py-2"><dt className="text-[11px] uppercase tracking-wider text-ink-400">Disponibilidade</dt><dd className={`mt-0.5 ${av}`}>{availability.label}</dd></div>
      </dl>
      {children && (
        <details className="rounded border border-ink-700 px-3 py-2 text-xs leading-relaxed text-ink-400">
          <summary className="cursor-pointer text-ink-300">Detalhes da estimativa</summary>
          <div className="mt-2 space-y-2">{children}</div>
        </details>
      )}
    </div>
  );
}
