"""Período bloqueado 2025-12-01 → 2026-12-31 (regra do usuário, sem exceção).

Enquanto o bloqueio estiver ativo (``now < BLOCK_END``), nenhum código do projeto consulta dados desse
período: nada de candles ao vivo, previsões ao vivo, gráficos, normalização, calibração, retreino ou
paper trading. Ver ``docs/PREREG_E4_EXTREMES.md``, seção 0.

Também ficam bloqueados os artefatos que **contêm** dados do período (relatórios com teste depois de
``BLOCK_START`` e modelos treinados depois dele), porque exibi-los também é consultar o período.

Depois do bloqueio, previsões ao vivo ainda exigem que as janelas de features não usem candles do período:
a primeira possível é ``LIVE_FEATURES_EARLIEST`` (28 dias de histórico posterior), salvo nova decisão do usuário.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd

from .data.dev_partition import DEV_CUTOFF, ReservedPeriodError

BLOCK_START = DEV_CUTOFF  # 2025-12-01T00:00Z, inclusivo
BLOCK_END = pd.Timestamp("2027-01-01T00:00:00Z")  # exclusivo
LIVE_FEATURES_EARLIEST = pd.Timestamp("2027-01-29T00:00:00Z")

# Desvio D1 (decisão do usuário, 2026-12-07): liberar a EXIBIÇÃO ao vivo — gráfico da Binance e previsão
# ao vivo do modelo direcional existente — durante o bloqueio. Pesquisa (treino, calibração, normalização,
# seleção, avaliação), relatórios E1/E2, paper trading e comandos da CLI continuam bloqueados.
LIVE_DISPLAY_RELEASED = True

# Desvio D3 (decisão do usuário, 2026-12-08): o bloqueio deixa de valer no APP (dados ao vivo, previsões, gráficos,
# relatórios, paper trading e CLI). O protocolo do E4 NÃO muda: a pesquisa continua lendo só a partição autorizada
# (``data/dev``, < 2025-12-01) por construção do carregador, e o período reservado segue como holdout "visto".
BLOCK_LIFTED = True

MESSAGE = (
    "Período bloqueado de 01/12/2025 a 31/12/2026: esta função consultaria dados desse período e está "
    "desativada até 01/01/2027. Use a reprodução histórica (candles anteriores a 01/12/2025)."
)


class BlockedPeriodError(ReservedPeriodError):
    """Operação que consultaria dados do período bloqueado."""


def _now(now: datetime | pd.Timestamp | None) -> pd.Timestamp:
    t = pd.Timestamp(now if now is not None else datetime.now(UTC))
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def block_active(now: datetime | pd.Timestamp | None = None, lifted: bool | None = None) -> bool:
    """Bloqueio vigente? Com o desvio D3 (``BLOCK_LIFTED``), sempre False; ``lifted=False`` testa a regra original."""
    if BLOCK_LIFTED if lifted is None else lifted:
        return False
    return _now(now) < BLOCK_END


def assert_live_allowed(now: datetime | pd.Timestamp | None = None, lifted: bool | None = None) -> None:
    """Recusa qualquer consulta a dados atuais enquanto o bloqueio estiver ativo."""
    if block_active(now, lifted):
        raise BlockedPeriodError(MESSAGE)


def live_allowed(now: datetime | pd.Timestamp | None = None) -> bool:
    """Exibição ao vivo (gráfico e previsão do modelo existente) permitida? Ver desvio D1."""
    return LIVE_DISPLAY_RELEASED or not block_active(now)


def touches_block(start: object | None, end: object | None) -> bool:
    """O intervalo ``[start, end]`` toca o período bloqueado? Datas ausentes contam como tocando (prudência)."""
    if start is None or end is None:
        return True
    s, e = _now(pd.Timestamp(start)), _now(pd.Timestamp(end))
    return s < BLOCK_END and e >= BLOCK_START
