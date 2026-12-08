import { useEffect, useState, type ReactNode } from "react";
import { fetchKlines, syncClock } from "../lib/binance";
import { blockActive, liveAllowed } from "../lib/blocked";
import { empiricalExtremes, type EmpiricalExtremes, type Q3 } from "../lib/extremesBaseline";
import { brt, usd } from "../lib/format";
import { levelResult } from "../lib/scenarios";
import { Card, KindTag, Notice, type Kind } from "./ui";

/**
 * Máxima, mínima e fechamento do candle de 15m, congelados após observar a abertura.
 * Plano: docs/PREREG_E4_EXTREMES.md. O modelo do E4 ainda não existe; em "Modelo disponível" o painel mostra a
 * estimativa empírica NÃO VALIDADA B1b (desvio D2), calculada só com candles já fechados.
 */

const UNAVAILABLE = "modelo de extremos ainda não disponível";
const POLL_MS = 15_000;

type Level = { median: number; lo80: number; hi80: number };

// Valores sintéticos, escolhidos à mão para ilustrar o layout. Não vêm de nenhum modelo nem de cotação.
const DEMO = {
  open: 94250,
  high: { median: 94600, lo80: 94330, hi80: 95020 },
  low: { median: 94050, lo80: 93560, hi80: 94200 },
  close: { median: 94400, lo80: 93900, hi80: 94850 },
} as const;

const signedPct = (x: number, digits = 2) =>
  `${x > 0 ? "+" : ""}${(x * 100).toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits })}%`;
const money = (n: number) => n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const parse = (value: string) => (value.trim() === "" ? NaN : Number(value.replace(",", ".")));
const level = (o: number, q: Q3): Level => ({ median: o * (1 + q.q50), lo80: o * (1 + q.q10), hi80: o * (1 + q.q90) });

export function ExtremesPanel({ demo }: { demo: boolean }) {
  const live = !demo && liveAllowed();
  return (
    <Card title="Extremos do candle de 15 minutos" kind={demo ? "hypothetical" : "forecast"}>
      {demo ? <DemoExtremes /> : live ? <LiveEmpiricalExtremes /> : <UnavailableExtremes />}
      <ul className="mt-4 list-disc space-y-1 pl-4 text-xs leading-relaxed text-ink-400">
        <li>Máxima e mínima são os preços <strong>atingidos durante</strong> o candle. Não são um intervalo para o fechamento nem take profit/stop loss sugeridos.</li>
        <li>A estimativa usa só candles já fechados. Os níveis em preço aparecem depois de observada a abertura e ficam congelados até o fim do candle.</li>
        <li>A estimativa não informa se a máxima ou a mínima ocorre primeiro. Nenhum valor é um limite garantido.</li>
        <li>Os intervalos de 80% são individuais: juntos, máxima e mínima <strong>não</strong> formam uma faixa com 80% de cobertura conjunta.</li>
        <li>Uma frequência histórica não é a probabilidade garantida de um candle específico tocar um nível.</li>
      </ul>
    </Card>
  );
}

function UnavailableExtremes() {
  const fields = [
    "Abertura do candle e horário de término", "Máxima estimada e distância até ela", "Mínima estimada e distância até ela",
    "Fechamento estimado e direção", "Incerteza (intervalo de 80%)", "Variação do capital fictício por nível",
  ];
  return (
    <div className="space-y-3">
      <Notice tone="warn">
        <strong>Modelo de extremos ainda não disponível.</strong> O plano científico (E4) está pré-registrado em
        <code className="mx-1">docs/PREREG_E4_EXTREMES.md</code>e ainda não foi executado.
      </Notice>
      <Notice>Exibição ao vivo desativada durante o período bloqueado (01/12/2025 a 31/12/2026).</Notice>
      <dl className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {fields.map((f) => (
          <div key={f} className="rounded border border-ink-700 bg-ink-850 px-3 py-2">
            <dt className="text-[11px] uppercase tracking-wider text-ink-400">{f}</dt>
            <dd className="mt-1 text-sm text-ink-400">{UNAVAILABLE}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function LiveEmpiricalExtremes() {
  const [est, setEst] = useState<EmpiricalExtremes | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    let stopped = false;
    async function poll() {
      try {
        const bars = await fetchKlines("15m", { limit: 700 });
        if (stopped) return;
        const next = empiricalExtremes(bars);
        // Congelada: só é substituída quando começa um candle novo.
        setEst((cur) => (next && (!cur || next.T !== cur.T) ? next : cur));
        setErr(next ? null : "Dados insuficientes: menos de 90% dos últimos 672 candles disponíveis.");
      } catch (e) {
        if (!stopped) setErr(e instanceof Error ? e.message : String(e));
      }
      if (!stopped) setNow(Date.now());
    }
    void syncClock().catch(() => undefined).then(poll);
    const id = window.setInterval(poll, POLL_MS);
    return () => { stopped = true; window.clearInterval(id); };
  }, []);

  const expired = est != null && now >= est.end;
  return (
    <div className="space-y-4">
      <Notice tone="warn">
        <strong>Estimativa empírica não validada</strong> (baseline B1b do E4, desvio D2): quantis de máxima, mínima e fechamento
        dos últimos 672 candles fechados (7 dias), aplicados à abertura atual. <strong>Não é o modelo do E4</strong>, não foi ajustada
        e sua cobertura ainda não foi testada.{blockActive() ? " Usa dados do período reservado (desvio D1)." : ""}
      </Notice>
      {err && <Notice tone="error">{err}</Notice>}
      {!est && !err && <p className="text-sm text-ink-400">Carregando candles…</p>}
      {est && <>
        {expired && <Notice tone="warn">Candle encerrado. A estimativa do próximo candle aparece em até 15 segundos.</Notice>}
        <ExtremesView
          kind="forecast" badge={`ESTIMATIVA EMPÍRICA · ${est.n} CANDLES FECHADOS · NÃO VALIDADA`}
          open={est.open} openKind="observed"
          window={`Candle ${brt(est.T)} → ${brt(est.end)} BRT · congelada na abertura observada`}
          high={level(est.open, est.u)} low={level(est.open, est.d)} close={level(est.open, est.r)}
          footnote={<>Leitura: em metade dos 672 candles anteriores a máxima passou da mediana mostrada; em 80% ela ficou dentro do intervalo.
            Isso descreve o passado recente e pode não valer para o candle atual.</>}
        />
      </>}
    </div>
  );
}

function DemoExtremes() {
  return (
    <ExtremesView
      kind="hypothetical" badge="DEMONSTRAÇÃO SINTÉTICA · NÃO É PREVISÃO DE MODELO NEM COTAÇÃO"
      open={DEMO.open} openKind="hypothetical" window="Candle 10:00 → 10:15 (horário fictício) · previsão congelada após observar a abertura"
      high={DEMO.high} low={DEMO.low} close={DEMO.close}
    />
  );
}

function ExtremesView({ kind, badge, open: o, openKind, window, high, low, close, footnote }: {
  kind: Kind; badge: string; open: number; openKind: Kind; window: string;
  high: Level; low: Level; close: Level; footnote?: ReactNode;
}) {
  const [amount, setAmount] = useState("1000");
  const [cost, setCost] = useState("0.23");
  const [latency, setLatency] = useState("0.02");
  const capital = parse(amount);
  const costPct = parse(cost);
  const latencyPct = parse(latency);
  const closeIntervalHasOpen = close.lo80 <= o && o <= close.hi80;
  const rows: { label: string; lv: Level; tone: string }[] = [
    { label: "Máxima estimada", lv: high, tone: "text-up" },
    { label: "Mínima estimada", lv: low, tone: "text-down" },
    { label: "Fechamento estimado", lv: close, tone: "text-ink-100" },
  ];
  const results = rows.map((r) => levelResult(capital, o, r.lv.median, costPct, latencyPct));
  const valid = results.every((r) => r !== null);

  return (
    <div className="space-y-4">
      <p className={`text-xs font-semibold ${kind === "hypothetical" ? "text-hypothetical" : "text-forecast"}`}>{badge}</p>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="flex items-center gap-1.5 text-[11px] uppercase tracking-wider text-ink-400">Abertura do candle <KindTag kind={openKind} /></div>
          <p className="num mt-1 text-2xl font-semibold">{usd(o)} <span className="text-sm text-ink-400">USDT</span></p>
        </div>
        <p className="text-xs text-ink-400">{window}</p>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-ink-700 text-left text-[11px] uppercase tracking-wider text-ink-400">
              <th className="px-2 py-2 font-medium">Nível</th>
              <th className="px-2 py-2 font-medium">Mediana</th>
              <th className="px-2 py-2 font-medium">Distância da abertura</th>
              <th className="px-2 py-2 font-medium">Intervalo de 80%</th>
              <th className="px-2 py-2 font-medium">Capital fictício se sair aqui</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => {
              const res = results[i];
              return (
                <tr key={r.label} className="border-b border-ink-800">
                  <td className="whitespace-nowrap px-2 py-2 text-ink-300">{r.label}</td>
                  <td className={`num whitespace-nowrap px-2 py-2 font-semibold ${r.tone}`}>{usd(r.lv.median)}</td>
                  <td className="num whitespace-nowrap px-2 py-2">{signedPct(r.lv.median / o - 1)}</td>
                  <td className="num whitespace-nowrap px-2 py-2 text-ink-300">
                    {usd(r.lv.lo80)} – {usd(r.lv.hi80)}
                    <span className="ml-1 text-xs text-ink-400">({signedPct(r.lv.lo80 / o - 1)} a {signedPct(r.lv.hi80 / o - 1)})</span>
                  </td>
                  <td className={`num whitespace-nowrap px-2 py-2 ${res && res.pnl >= 0 ? "text-up" : "text-down"}`}>
                    {res ? <>{money(res.pnl)} <span className="text-xs text-ink-400">({signedPct(res.net, 3)} líq.)</span></> : "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="rounded border border-ink-700 bg-ink-850 p-3 text-sm text-ink-300">
        <strong className="text-ink-100">Direção: {closeIntervalHasOpen ? "sem direção definida" : close.median > o ? "alta" : "baixa"}.</strong>{" "}
        {closeIntervalHasOpen
          ? `A mediana do fechamento fica ${close.median >= o ? "acima" : "abaixo"} da abertura, mas o intervalo de 80% inclui a abertura.`
          : "O intervalo de 80% do fechamento não inclui a abertura."}
        <span className="mt-1 block text-xs text-ink-400">Regra de apresentação: não afirma ausência de sinal direcional e não é regra de entrada.</span>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <label className="text-xs text-ink-300">Capital fictício (R$)
          <input type="number" inputMode="decimal" min="0.01" step="100" value={amount} onChange={(e) => setAmount(e.target.value)}
            className="num mt-1 block w-full rounded-lg border border-ink-600 bg-ink-950 px-3 py-2 text-base text-ink-100 focus:border-forecast focus:outline-none" />
        </label>
        <label className="text-xs text-ink-300">Custo de ida e volta (%)
          <input type="number" inputMode="decimal" min="0" max="99" step="0.01" value={cost} onChange={(e) => setCost(e.target.value)}
            className="num mt-1 block w-full rounded-lg border border-ink-600 bg-ink-950 px-3 py-2 text-base text-ink-100 focus:border-forecast focus:outline-none" />
        </label>
        <label className="text-xs text-ink-300">Latência adversa na entrada (%)
          <input type="number" inputMode="decimal" min="0" max="99" step="0.01" value={latency} onChange={(e) => setLatency(e.target.value)}
            className="num mt-1 block w-full rounded-lg border border-ink-600 bg-ink-950 px-3 py-2 text-base text-ink-100 focus:border-forecast focus:outline-none" />
        </label>
      </div>
      {!valid && <Notice tone="warn">Informe um capital positivo, um custo e uma latência entre 0% e 99%.</Notice>}
      {footnote && <p className="text-xs leading-relaxed text-ink-400">{footnote}</p>}
      <p className="text-xs leading-relaxed text-ink-400">
        Compra fictícia, sem alavancagem. A abertura só é conhecida depois do primeiro negócio, e a entrada ocorre depois disso:
        entrada = abertura × (1 + latência) × (1 + custo/2); saída = nível × (1 − custo/2). Por isso, sair no próprio preço de entrada
        custa −2h/(1+h) (−0,2297% com custo de 0,23%), e não exatamente o custo nominal. Cada valor supõe saída <strong>exatamente</strong> no nível:
        atingir um preço não garante execução nele, e um stop pode sair pior. Os valores são condicionais, não expectativas.
        Os reais representam um capital fictício que sofre o retorno percentual do BTC/USDT: não há conversão cambial, ordem nem execução real.
      </p>
    </div>
  );
}
