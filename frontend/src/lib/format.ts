export const TZ = "America/Sao_Paulo";

const dtFmt = new Intl.DateTimeFormat("pt-BR", {
  timeZone: TZ,
  day: "2-digit",
  month: "2-digit",
  year: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});
const timeFmt = new Intl.DateTimeFormat("pt-BR", { timeZone: TZ, hour: "2-digit", minute: "2-digit", second: "2-digit" });
const hmFmt = new Intl.DateTimeFormat("pt-BR", { timeZone: TZ, hour: "2-digit", minute: "2-digit" });
const dayFmt = new Intl.DateTimeFormat("pt-BR", { timeZone: TZ, day: "2-digit", month: "short" });
const monthFmt = new Intl.DateTimeFormat("pt-BR", { timeZone: TZ, month: "short", year: "2-digit" });

/** Data e hora em horário de Brasília. Aceita ms, segundos (<1e11) ou ISO. */
export function brt(t: number | string | Date | null | undefined): string {
  if (t == null) return "—";
  const d = typeof t === "number" ? new Date(t < 1e11 ? t * 1000 : t) : new Date(t);
  return Number.isNaN(d.getTime()) ? "—" : dtFmt.format(d);
}
export const brtTime = (ms: number) => timeFmt.format(new Date(ms));
export const brtHM = (ms: number) => hmFmt.format(new Date(ms));
export const brtDay = (ms: number) => dayFmt.format(new Date(ms));
export const brtMonth = (ms: number) => monthFmt.format(new Date(ms));

export function pct(x: number | null | undefined, digits = 2, signed = false): string {
  if (x == null || !Number.isFinite(x)) return "—";
  const s = (100 * x).toFixed(digits) + "%";
  return signed && x > 0 ? "+" + s : s;
}
export function bps(x: number | null | undefined): string {
  if (x == null || !Number.isFinite(x)) return "—";
  return (x * 10_000).toFixed(1) + " bps";
}
export function num(x: number | null | undefined, digits = 3): string {
  return x == null || !Number.isFinite(x) ? "—" : x.toFixed(digits);
}
export function usd(x: number | null | undefined, digits = 2): string {
  return x == null || !Number.isFinite(x)
    ? "—"
    : x.toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}
export function countdown(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const mm = String(m).padStart(2, "0");
  const ss = String(sec).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}
