import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { Market } from "./pages/Market";
import { Backtesting, MachineLearning } from "./pages/Research";
import { Dashboard, Data, Performance, Risk, Settings } from "./pages/Other";
import { PaperSim } from "./pages/PaperSim";

const NAV = [
  { to: "/", label: "Dashboard" },
  { to: "/mercado", label: "Mercado" },
  { to: "/ml", label: "Machine Learning" },
  { to: "/backtesting", label: "Backtesting" },
  { to: "/paper", label: "Paper Trading" },
  { to: "/risco", label: "Gestão de risco" },
  { to: "/performance", label: "Performance" },
  { to: "/dados", label: "Dados" },
  { to: "/config", label: "Configurações" },
];

export default function App() {
  const [capital, setCapital] = useState<number>(() => Number(localStorage.getItem("bql.capital")) || 10_000);
  useEffect(() => localStorage.setItem("bql.capital", String(capital)), [capital]);

  return (
    <div className="flex h-full">
      <aside className="hidden w-52 shrink-0 flex-col border-r border-ink-700 bg-ink-900 md:flex">
        <div className="border-b border-ink-700 px-4 py-4">
          <div className="text-sm font-bold tracking-tight">Bitcoin Quant Lab</div>
          <div className="text-[11px] text-ink-400">v0.6 · pesquisa, sem ordens reais</div>
        </div>
        <nav className="flex-1 space-y-0.5 p-2">
          {NAV.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.to === "/"}
              className={({ isActive }) =>
                `block rounded px-3 py-1.5 text-sm ${isActive ? "bg-ink-700 text-ink-100" : "text-ink-300 hover:bg-ink-800 hover:text-ink-100"}`
              }
            >
              {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="space-y-1 border-t border-ink-700 p-3 text-[10px] leading-snug text-ink-400">
          <div><span className="text-observed">■</span> observado · <span className="text-forecast">■</span> previsão</div>
          <div><span className="text-hypothetical">■</span> hipotético · <span className="text-historical">■</span> histórico</div>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <nav className="flex gap-1 overflow-x-auto border-b border-ink-700 bg-ink-900 p-2 md:hidden">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/"} className={({ isActive }) => `whitespace-nowrap rounded px-2 py-1 text-xs ${isActive ? "bg-ink-700" : "text-ink-400"}`}>
              {n.label}
            </NavLink>
          ))}
        </nav>
        <main className="min-h-0 flex-1 overflow-y-auto p-3">
          <Routes>
            <Route path="/" element={<Dashboard capital={capital} />} />
            <Route path="/mercado" element={<Market capital={capital} />} />
            <Route path="/ml" element={<MachineLearning />} />
            <Route path="/backtesting" element={<Backtesting />} />
            <Route path="/paper" element={<PaperSim />} />
            <Route path="/risco" element={<Risk />} />
            <Route path="/performance" element={<Performance />} />
            <Route path="/dados" element={<Data />} />
            <Route path="/config" element={<Settings capital={capital} setCapital={setCapital} />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}
