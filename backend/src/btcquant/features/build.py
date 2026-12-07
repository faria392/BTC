"""Construção do dataset de pesquisa: features causais + rótulos futuros.

Linha do tempo de cada linha ``t`` (candle base com início ``open_time``):

    decision_time = open_time + intervalo   (fechamento do candle t)
    execução      = open[t+1]               (primeiro preço negociável depois da decisão)
    saída         = open[t+1+h]

    fwd_logret_h  = log(open[t+1+h] / open[t+1])

Isso casa exatamente com o motor de backtest (entrada e saída em aberturas),
eliminando a inconsistência da v5 (alvo open→close do próximo candle, mas
"entrada de referência" no fechamento anterior).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..data.schema import interval_ms, interval_timedelta
from . import technical as ta

# Grupos usados para experimentos de ablação.
FEATURE_GROUPS: dict[str, list[str]] = {
    "returns": ["ret_1", "ret_2", "ret_4", "ret_12", "ret_48"],
    "volatility": ["vol_20", "vol_96", "vol_ratio", "atr_pct", "range_pct"],
    "trend": ["ema_9_21", "macd_hist_pct", "zscore_20", "dist_sma_96", "vwap_dev_96"],
    "oscillators": ["rsi_14"],
    "volume": ["rel_volume_20", "taker_buy_ratio", "taker_buy_ratio_4"],
    "candle": ["body_frac", "upper_wick_frac", "lower_wick_frac"],
    "autocorr": ["autocorr_96"],
    "calendar": ["hour_sin", "hour_cos", "dow_sin", "dow_cos"],
}

HTF_FEATURES = ["ret_1", "ret_4", "vol_20", "rsi_14", "ema_9_21", "zscore_20"]

WARMUP_BARS = 100  # maior janela usada (96) + folga


def regularize(candles: pd.DataFrame, interval: str) -> pd.DataFrame:
    """Reindexa para um grid regular; candles ausentes viram NaN (nunca interpolados)."""
    step = interval_timedelta(interval)
    df = candles.set_index("open_time").sort_index()
    grid = pd.date_range(df.index[0], df.index[-1], freq=step, name="open_time")
    return df.reindex(grid)


def _bars_since_gap(missing: pd.Series) -> pd.Series:
    """Número de candles válidos consecutivos até t (0 no candle ausente)."""
    m = missing.to_numpy()
    out = np.zeros(len(m), dtype=np.int64)
    run = 0
    for i, miss in enumerate(m):
        run = 0 if miss else run + 1
        out[i] = run
    return pd.Series(out, index=missing.index)


def base_features(df: pd.DataFrame) -> pd.DataFrame:
    """Features de um único timeframe a partir de um grid regular de candles."""
    o, h, low, c, v = df["open"], df["high"], df["low"], df["close"], df["volume"]
    f = pd.DataFrame(index=df.index)
    r1 = ta.log_return(c)
    for n in (1, 2, 4, 12, 48):
        f[f"ret_{n}"] = ta.log_return(c, n)
    f["vol_20"] = ta.realized_vol(c, 20)
    f["vol_96"] = ta.realized_vol(c, 96)
    f["vol_ratio"] = f["vol_20"] / f["vol_96"]
    f["atr_pct"] = ta.atr(h, low, c, 14) / c
    f["range_pct"] = (h - low) / c
    f["ema_9_21"] = ta.ema(c, 9) / ta.ema(c, 21) - 1
    f["macd_hist_pct"] = ta.macd_hist(c) / c
    f["zscore_20"] = ta.zscore(c, 20)
    f["dist_sma_96"] = c / ta.sma(c, 96) - 1
    f["rsi_14"] = ta.rsi(c, 14)
    rel_vol = v / ta.sma(v, 20)
    f["rel_volume_20"] = np.log(rel_vol.where(rel_vol > 0))
    rng = (h - low).replace(0, np.nan)
    f["body_frac"] = ((c - o) / rng).fillna(0.0)
    f["upper_wick_frac"] = ((h - np.maximum(o, c)) / rng).fillna(0.0)
    f["lower_wick_frac"] = ((np.minimum(o, c) - low) / rng).fillna(0.0)
    f["autocorr_96"] = ta.rolling_autocorr(r1, 96)
    if "taker_buy_base" in df and "quote_volume" in df:
        tbr = (df["taker_buy_base"] / v.replace(0, np.nan)) - 0.5
        f["taker_buy_ratio"] = tbr
        f["taker_buy_ratio_4"] = tbr.rolling(4, min_periods=4).mean()
        f["vwap_dev_96"] = c / ta.rolling_vwap(df["quote_volume"], v, 96) - 1
    return f


def calendar_features(decision_time: pd.DatetimeIndex) -> pd.DataFrame:
    hour = decision_time.hour + decision_time.minute / 60
    dow = decision_time.dayofweek
    return pd.DataFrame(
        {
            "hour_sin": np.sin(2 * np.pi * hour / 24),
            "hour_cos": np.cos(2 * np.pi * hour / 24),
            "dow_sin": np.sin(2 * np.pi * dow / 7),
            "dow_cos": np.cos(2 * np.pi * dow / 7),
        },
        index=decision_time,
    )


def resample_closed(candles: pd.DataFrame, base_interval: str, target_interval: str) -> pd.DataFrame:
    """Agrega candles base em um timeframe maior, mantendo **apenas buckets completos**.

    Um candle de 1h só existe se os 4 candles de 15m que o compõem existirem.
    Assim, nunca há candle maior "parcial" vazando informação do futuro.
    """
    ratio = interval_ms(target_interval) // interval_ms(base_interval)
    if ratio < 1 or interval_ms(target_interval) % interval_ms(base_interval):
        raise ValueError(f"{target_interval} não é múltiplo de {base_interval}")
    df = candles.set_index("open_time").sort_index()
    rule = interval_timedelta(target_interval)
    agg = {
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum",
        "quote_volume": "sum",
        "taker_buy_base": "sum",
    }
    agg = {k: v for k, v in agg.items() if k in df.columns}
    grouped = df.resample(rule, origin="epoch", label="left", closed="left")
    out = grouped.agg(agg)
    counts = grouped["close"].count()
    out = out[counts == ratio]
    out.index.name = "open_time"
    return out


def htf_features(candles: pd.DataFrame, base_interval: str, htf: str) -> pd.DataFrame:
    """Features do timeframe maior, indexadas pelo instante em que ficam disponíveis."""
    res = resample_closed(candles, base_interval, htf)
    grid = res.reindex(pd.date_range(res.index[0], res.index[-1], freq=interval_timedelta(htf)))
    f = base_features(grid)[HTF_FEATURES]
    f = f.add_prefix(f"{htf}_")
    f["available_at"] = f.index + interval_timedelta(htf)  # fechamento do candle maior
    return f.dropna().reset_index(drop=True)


def attach_htf(base: pd.DataFrame, htf: pd.DataFrame, max_staleness: pd.Timedelta) -> pd.DataFrame:
    """Junta features de timeframe maior por *as-of* no ``decision_time`` da linha base.

    ``allow_exact_matches=True``: o candle de 1h que fecha exatamente às 10:00 está
    disponível para a decisão das 10:00 (ambos fechados nesse instante).
    ``max_staleness``: se o último candle maior disponível for mais antigo que isso
    (ex.: lacuna nos dados), a feature fica NaN e a linha é descartada, em vez de
    reutilizar silenciosamente um valor velho.
    """
    left = base.reset_index().sort_values("decision_time")
    right = htf.sort_values("available_at")
    merged = pd.merge_asof(
        left,
        right,
        left_on="decision_time",
        right_on="available_at",
        direction="backward",
        allow_exact_matches=True,
        tolerance=max_staleness,
    )
    return merged.drop(columns=["available_at"]).set_index("open_time")


@dataclass(frozen=True)
class DatasetSpec:
    interval: str = "15m"
    horizon: int = 1
    higher_timeframes: tuple[str, ...] = ("1h", "4h")


def build_dataset(candles: pd.DataFrame, spec: DatasetSpec) -> tuple[pd.DataFrame, list[str]]:
    """Retorna (dataset, lista_de_features).

    Colunas extras: ``decision_time``, ``entry_open``, ``exit_open``,
    ``fwd_logret`` (rótulo de regressão), ``y_up`` (rótulo de classificação).
    Linhas sem features completas ou sem rótulo são mantidas com NaN no rótulo
    apenas quando for a última linha (útil para previsão ao vivo): o chamador
    decide via ``dropna``.
    """
    grid = regularize(candles, spec.interval)
    step = interval_timedelta(spec.interval)
    feats = base_features(grid)
    decision_time = grid.index + step
    feats = feats.join(calendar_features(decision_time).set_axis(grid.index))
    feats["decision_time"] = decision_time
    feats["bars_since_gap"] = _bars_since_gap(grid["close"].isna())

    feature_cols = [c for c in feats.columns if c not in ("decision_time", "bars_since_gap")]
    for htf in spec.higher_timeframes:
        hf = htf_features(candles, spec.interval, htf)
        feats = attach_htf(feats, hf, max_staleness=interval_timedelta(htf))
        feature_cols += [c for c in hf.columns if c != "available_at"]

    h = spec.horizon
    entry_open = grid["open"].shift(-1)
    exit_open = grid["open"].shift(-(1 + h))
    feats["close"] = grid["close"]
    feats["entry_open"] = entry_open
    feats["exit_open"] = exit_open
    feats["fwd_logret"] = np.log(exit_open / entry_open)
    feats["y_up"] = (feats["fwd_logret"] > 0).astype("float64").where(feats["fwd_logret"].notna())

    valid = (feats["bars_since_gap"] >= WARMUP_BARS) & feats[feature_cols].notna().all(axis=1)
    feats = feats[valid]
    return feats, feature_cols
