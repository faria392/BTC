"""Motor de decisão: transforma previsões em {compra, venda, não operar}.

Separado dos modelos de propósito: o modelo estima; o motor decide considerando
custos e incerteza. "Não operar" é o resultado padrão.

Regra (v0.6, deliberadamente simples e auditável):

    compra  se  mu − custo_ida_e_volta > margem_retorno  e  p_up ≥ 0.5 + margem_prob
    venda   se −mu − custo_ida_e_volta > margem_retorno  e  p_up ≤ 0.5 − margem_prob
    senão   não operar

Exigir concordância entre o classificador (direção) e o regressor (magnitude)
reduz sinais que só um dos modelos "vê". Regime, incerteza quantílica e
desempenho recente entram na fase 2 (ver ROADMAP), após validação.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np


@dataclass(frozen=True)
class CostModel:
    """Custos por lado, em fração do nocional (1 bps = 0.0001).

    Os perfis são **suposições**, não tarifas oficiais. Para a Mitrade (CFD), meça
    o spread real cotado no horário em que você opera e o custo de financiamento
    overnight, que este modelo ainda não inclui.
    """

    fee_per_side: float = 0.0010
    half_spread: float = 0.00005
    slippage_per_side: float = 0.0001

    @property
    def round_trip(self) -> float:
        return 2 * (self.fee_per_side + self.half_spread + self.slippage_per_side)

    def to_dict(self) -> dict:
        return {**asdict(self), "round_trip": self.round_trip}


COST_PROFILES: dict[str, CostModel] = {
    # Binance spot, taxa taker padrão sem desconto (0,10%/lado).
    "binance_spot_taker": CostModel(fee_per_side=0.0010, half_spread=0.00005, slippage_per_side=0.0001),
    # Placeholder genérico de CFD sem comissão: spread de 8 bps + 1 bps de slippage/lado.
    # SUBSTITUA pelos valores medidos na sua corretora.
    "cfd_placeholder": CostModel(fee_per_side=0.0, half_spread=0.0004, slippage_per_side=0.0001),
    "zero_cost": CostModel(fee_per_side=0.0, half_spread=0.0, slippage_per_side=0.0),
}


@dataclass(frozen=True)
class DecisionParams:
    min_edge: float = 0.0  # retorno líquido mínimo esperado além do custo
    prob_margin: float = 0.0  # exige p_up afastado de 0.5
    allow_short: bool = True


def decide(p_up: np.ndarray, mu: np.ndarray, cost_round_trip: float, params: DecisionParams) -> np.ndarray:
    """Retorna array de {-1, 0, +1}."""
    p_up = np.asarray(p_up, dtype=float)
    mu = np.asarray(mu, dtype=float)
    long_ = (mu - cost_round_trip > params.min_edge) & (p_up >= 0.5 + params.prob_margin)
    short = (-mu - cost_round_trip > params.min_edge) & (p_up <= 0.5 - params.prob_margin)
    if not params.allow_short:
        short = np.zeros_like(short)
    out = np.zeros(len(p_up), dtype=np.int8)
    out[long_] = 1
    out[short] = -1
    out[~np.isfinite(p_up) | ~np.isfinite(mu)] = 0
    return out


def explain(p_up: float, mu: float, cost_round_trip: float, params: DecisionParams) -> dict:
    """Decisão de uma única previsão, com o porquê em texto (para a interface)."""
    d = int(decide(np.array([p_up]), np.array([mu]), cost_round_trip, params)[0])
    net_long = mu - cost_round_trip
    net_short = -mu - cost_round_trip
    if d == 1:
        reason = "retorno previsto supera o custo e a direção concorda (compra simulada)"
    elif d == -1:
        reason = "queda prevista supera o custo e a direção concorda (venda simulada)"
    elif max(net_long, net_short) <= params.min_edge:
        reason = "movimento previsto não cobre o custo de ida e volta"
    else:
        reason = "classificador e regressor discordam ou a probabilidade está perto de 50%"
    return {
        "decision": {1: "long", -1: "short", 0: "flat"}[d],
        "reason": reason,
        "expected_gross_return": float(abs(mu)) if d else 0.0,
        "cost_round_trip": cost_round_trip,
        "expected_net_return": float(max(net_long, net_short)) if d else 0.0,
    }
