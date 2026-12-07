import { ColorType, LineSeries, createChart, type UTCTimestamp } from "lightweight-charts";
import { useEffect, useRef } from "react";
import { brt } from "../lib/format";

export interface LinePoint {
  t: number; // segundos UTC
  v: number;
}

/** Gráfico de linhas simples (curvas de capital), com múltiplas séries. */
export function LineChart({ series, height = 260 }: { series: { name: string; color: string; data: LinePoint[] }[]; height?: number }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!el.current) return;
    const c = createChart(el.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "#10141c" }, textColor: "#a3acc0", fontSize: 11 },
      grid: { vertLines: { visible: false }, horzLines: { color: "#1a2030" } },
      rightPriceScale: { borderColor: "#252d40" },
      timeScale: { borderColor: "#252d40" },
      localization: { locale: "pt-BR", timeFormatter: (t: unknown) => brt(t as number) },
    });
    for (const s of series) {
      const ls = c.addSeries(LineSeries, { color: s.color, lineWidth: 2, priceLineVisible: false, title: s.name });
      const seen = new Set<number>();
      ls.setData(
        s.data
          .filter((p) => (seen.has(p.t) ? false : (seen.add(p.t), true)))
          .map((p) => ({ time: p.t as UTCTimestamp, value: p.v })),
      );
    }
    c.timeScale().fitContent();
    return () => c.remove();
  }, [series]);
  return <div ref={el} style={{ height }} />;
}
