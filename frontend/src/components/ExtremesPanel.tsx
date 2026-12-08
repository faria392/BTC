import type { Timeframe } from "../lib/manual";
import { Card, EstimateStatus } from "./ui";

/**
 * Máxima, mínima e fechamento do candle de 15m (plano: docs/PREREG_E4_EXTREMES.md).
 *
 * O modelo do E4 ainda não existe. A estimativa histórica B1b chegou a ser exibida ao vivo (desvio D2, 2026-12-07), mas
 * esse caminho consultava os 672 candles anteriores ao candle atual — todos dentro do período reservado — e foi
 * bloqueado em 2026-12-08 por decisão do usuário. Depois o bloqueio foi retirado do app (D3); a estimativa segue oculta
 * por não estar validada. A função pura continua em lib/extremesBaseline.ts (coberta por testes)
 * e o motor de paper trading usa a versão Python só com dados sintéticos ou da partição autorizada.
 */
export function ExtremesPanel({ timeframe }: { timeframe: Timeframe }) {
  return (
    <Card title={`Extremos do candle de ${timeframe}`} kind="forecast">
      <div className="space-y-3">
        <p className="rounded border border-down/30 bg-down/10 px-3 py-3 text-sm text-ink-100">
          Previsão indisponível: o modelo de extremos de {timeframe} ainda não foi treinado e validado
          ({timeframe === "15m" ? "E4" : "E6, com os alvos do próprio candle de 5m"}).
        </p>
        <EstimateStatus
          method="Estimativa histórica (sem modelo treinado)"
          validation={{ label: "Pendente", ok: false }}
          availability={{ label: "Indisponível", tone: "warn" }}
        >
          <p><strong className="text-ink-300">O que seria mostrado:</strong> máxima, mínima e fechamento estimados para o candle de 15m em curso,
            a partir da abertura, com intervalo de 80% e a variação de um capital fictício se a saída ocorresse em cada nível.</p>
          <p><strong className="text-ink-300">Método disponível hoje:</strong> estimativa histórica B1b — quantis 10/50/90% de máxima, mínima e
            fechamento (em relação à abertura) dos 672 candles fechados anteriores (7 dias). Nada é ajustado aos dados. Não é o modelo do E4.</p>
          <p><strong className="text-ink-300">Calibração:</strong> não testada. O E4 vai verificar se o intervalo de 80% cobre ~80% dos candles
            (tolerância de ±2 p.p.) antes de qualquer exibição como previsão validada.</p>
          <p><strong className="text-ink-300">Por que não aparece:</strong> a estimativa histórica não foi validada. Com o bloqueio retirado (desvio
            D3), ela poderia voltar a ser exibida com o rótulo “não validada”; hoje fica oculta até o E4 avaliar a calibração.</p>
          <p><strong className="text-ink-300">Limitações:</strong> a estimativa descreve o passado recente; não informa se a máxima ou a mínima vem
            primeiro; os intervalos individuais não formam uma faixa conjunta; tocar um nível não garante execução.</p>
          <p><strong className="text-ink-300">Registro de protocolo:</strong> desvios D2 (exibição ao vivo, 07/12/2026), seu bloqueio (08/12/2026)
            e D3 (bloqueio retirado do app, 08/12/2026) estão em docs/PREREG_E4_EXTREMES.md, seção “Desvios”.</p>
        </EstimateStatus>
      </div>
    </Card>
  );
}
