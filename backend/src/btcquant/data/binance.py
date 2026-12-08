"""Cliente REST de dados de mercado da Binance (somente leitura, sem chaves).

Usa ``data-api.binance.vision``, endpoint público apenas de dados de mercado.

Garantias:
- Paginação por ``startTime`` com no máximo 1000 candles por requisição.
- Retentativas com backoff exponencial para erros de rede, HTTP 5xx e 429/418
  (respeitando ``Retry-After``).
- Pausa preventiva quando o peso usado no minuto se aproxima do limite.
- **Somente candles fechados** são retornados: o candle cujo ``closeTime`` é
  maior ou igual ao horário do *servidor* da Binance é descartado. Usar o
  relógio local (como a v5 fazia) classifica candles errado quando há
  diferença de relógio.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from dataclasses import dataclass

import httpx
import pandas as pd

from .schema import CANDLE_COLUMNS, interval_ms, normalize_candles, to_epoch_ms

log = logging.getLogger(__name__)

MAX_LIMIT = 1000
WEIGHT_SOFT_LIMIT = 5000  # limite oficial atual: 6000/min por IP


class BinanceError(RuntimeError):
    pass


@dataclass
class BinanceClient:
    base_url: str = "https://data-api.binance.vision"
    timeout: float = 15.0
    max_retries: int = 5
    backoff_base: float = 1.0
    client: httpx.Client | None = None

    def __post_init__(self) -> None:
        if self.client is None:
            self.client = httpx.Client(base_url=self.base_url, timeout=self.timeout)

    def close(self) -> None:
        if self.client is not None:
            self.client.close()

    def __enter__(self) -> BinanceClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------ http
    def _get(self, path: str, params: dict | None = None) -> httpx.Response:
        assert self.client is not None
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                resp = self.client.get(path, params=params)
            except httpx.TransportError as exc:
                last_exc = exc
                wait = self.backoff_base * 2**attempt
                log.warning("Erro de rede na Binance (%s); nova tentativa em %.1fs", exc, wait)
                time.sleep(wait)
                continue
            if resp.status_code in (418, 429):
                wait = float(resp.headers.get("Retry-After", self.backoff_base * 2**attempt))
                log.warning("Limite da Binance atingido (HTTP %s); aguardando %.1fs", resp.status_code, wait)
                time.sleep(wait)
                continue
            if resp.status_code >= 500:
                wait = self.backoff_base * 2**attempt
                log.warning("Binance HTTP %s; nova tentativa em %.1fs", resp.status_code, wait)
                time.sleep(wait)
                continue
            if resp.status_code != 200:
                raise BinanceError(f"Binance HTTP {resp.status_code}: {resp.text[:200]}")
            used = int(resp.headers.get("x-mbx-used-weight-1m", "0") or 0)
            if used > WEIGHT_SOFT_LIMIT:
                log.warning("Peso usado %s/min; pausa preventiva de 10s", used)
                time.sleep(10)
            return resp
        raise BinanceError(f"Falha após {self.max_retries} tentativas: {last_exc}")

    def server_time_ms(self) -> int:
        return int(self._get("/api/v3/time").json()["serverTime"])

    def ticker_price(self, symbol: str) -> float:
        return float(self._get("/api/v3/ticker/price", {"symbol": symbol}).json()["price"])

    def first_trade_after(self, symbol: str, start_ms: int) -> tuple[int, float] | None:
        """Primeiro negócio agregado com horário >= ``start_ms``: (horário em ms, preço). None se ainda não houve."""
        rows = self._get("/api/v3/aggTrades", {"symbol": symbol, "startTime": int(start_ms), "limit": 1}).json()
        if not rows:
            return None
        return int(rows[0]["T"]), float(rows[0]["p"])

    def current_open(self, symbol: str, interval: str) -> tuple[int, float]:
        """Abertura do candle em andamento: (open_time em ms, preço de abertura observado)."""
        now = self.server_time_ms()
        step = interval_ms(interval)
        start = now - now % step
        rows = self._get("/api/v3/klines", {"symbol": symbol, "interval": interval, "startTime": start, "limit": 1}).json()
        if not rows or int(rows[0][0]) != start:
            raise BinanceError("candle em andamento ainda sem negócio")
        return int(rows[0][0]), float(rows[0][1])

    def closed_kline(self, symbol: str, interval: str, open_ms: int) -> dict | None:
        """O candle que abre em ``open_ms``, só se já estiver fechado (close_time < horário do servidor)."""
        now = self.server_time_ms()
        rows = self._get("/api/v3/klines", {"symbol": symbol, "interval": interval, "startTime": int(open_ms), "limit": 1}).json()
        if not rows or int(rows[0][0]) != int(open_ms) or int(rows[0][6]) >= now:
            return None
        k = rows[0]
        return {"open_time": int(k[0]), "open": float(k[1]), "high": float(k[2]), "low": float(k[3]),
                "close": float(k[4]), "close_time": int(k[6])}

    # --------------------------------------------------------------- klines
    def iter_klines(
        self, symbol: str, interval: str, start_ms: int, end_ms: int | None = None
    ) -> Iterator[list]:
        """Itera klines brutos de ``start_ms`` até ``end_ms`` (exclusivo), paginando."""
        step = interval_ms(interval)
        cursor = start_ms
        while True:
            params = {"symbol": symbol, "interval": interval, "startTime": cursor, "limit": MAX_LIMIT}
            if end_ms is not None:
                params["endTime"] = end_ms - 1
            batch = self._get("/api/v3/klines", params).json()
            if not batch:
                return
            yield from batch
            last_open = int(batch[-1][0])
            next_cursor = last_open + step
            if next_cursor <= cursor or len(batch) < MAX_LIMIT:
                return
            if end_ms is not None and next_cursor >= end_ms:
                return
            cursor = next_cursor

    def fetch_closed_klines(
        self, symbol: str, interval: str, start_ms: int, end_ms: int | None = None
    ) -> pd.DataFrame:
        """Baixa candles **fechados** como DataFrame no esquema canônico."""
        server_now = self.server_time_ms()
        rows = list(self.iter_klines(symbol, interval, start_ms, end_ms))
        df = klines_to_frame(rows)
        if df.empty:
            return df
        close_time_ms = to_epoch_ms(df["open_time"]) + interval_ms(interval) - 1
        df = df[close_time_ms < server_now].reset_index(drop=True)
        return df


def klines_to_frame(rows: list[list]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=CANDLE_COLUMNS)
    df = pd.DataFrame(
        {
            "open_time": [int(r[0]) for r in rows],
            "open": [r[1] for r in rows],
            "high": [r[2] for r in rows],
            "low": [r[3] for r in rows],
            "close": [r[4] for r in rows],
            "volume": [r[5] for r in rows],
            "quote_volume": [r[7] for r in rows],
            "trades": [r[8] for r in rows],
            "taker_buy_base": [r[9] for r in rows],
            "taker_buy_quote": [r[10] for r in rows],
        }
    )
    return normalize_candles(df)
