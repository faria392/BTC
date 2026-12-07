"""E3 — base 1h × base 15m, horizonte de 1 hora (protocolo em docs/PREREG_E3_1H.md).

Contrato temporal (todas as configurações):
    decisão em T (hora cheia, hh:00 UTC), após o fechamento do último candle que termina em T;
    entrada = open do candle de 15m que começa em T; saída = open do candle de 15m que começa em T+1h;
    alvo = retorno SIMPLES r = open(T+1h)/open(T) − 1; holding fixo, long/flat, sem extensão.

Só lê a partição autorizada (``data/dev``), já validada por ``load_dev_candles``.
"""

from __future__ import annotations

from dataclasses import dataclass

# isort: off
# Windows: o sklearn traz msvcp140.dll >= 14.40 com o nome original. Se o LightGBM for importado antes, ele
# carrega o msvcp140.dll antigo do sistema (14.32) e quebra com "access violation" ao usar std::mutex
# (binários MSVC >= 17.10). Importar o sklearn primeiro garante a DLL nova no processo. Não reordenar.
import sklearn.linear_model  # noqa: F401
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier, LGBMRegressor
# isort: on
from scipy.optimize import minimize_scalar
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier, XGBRegressor

from ..data.dev_partition import DEV_CUTOFF, ReservedPeriodError
from ..features import technical as ta
from ..features.build import HTF_FEATURES, calendar_features
from ..models.registry import LGBM_PARAMS, LOGISTIC_PARAMS, RIDGE_PARAMS, XGB_PARAMS

H = pd.Timedelta("1h")
Q = pd.Timedelta("15min")
LAST_DECISION = DEV_CUTOFF - 2 * H  # T + 1h (fim do rótulo) + 1h de separação <= fronteira
CANDLE_GROUP = ["body_frac", "upper_wick_frac", "lower_wick_frac"]


# =============================================================================== dados
def grid_15m(dev: pd.DataFrame) -> pd.DataFrame:
    """Grid regular de 15m; candles ausentes ou inválidos (volume 0, fechamento antecipado) viram NaN."""
    df = dev.set_index("open_time").sort_index()
    cols = ["open", "high", "low", "close", "volume", "quote_volume", "trades", "taker_buy_base"]
    df = df[cols].where(dev.set_index("open_time")["valid"], np.nan)
    grid = pd.date_range(df.index[0], df.index[-1], freq=Q, name="open_time")
    return df.reindex(grid)


def aggregate_strict(g15: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Agrega o grid de 15m exigindo TODOS os sub-candles válidos, nas posições exatas do grid.

    Como o grid é regular (timestamps únicos e alinhados, garantidos pelo carregador), "todas as
    posições presentes" ⇔ count == número esperado de sub-candles no balde.
    """
    step = pd.Timedelta(rule.upper() if rule.endswith("d") else rule)
    n_sub = int(step / Q)
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum",
           "quote_volume": "sum", "trades": "sum", "taker_buy_base": "sum"}
    gr = g15.resample(step, origin="epoch", label="left", closed="left")
    out = gr.agg(agg)
    complete = gr["close"].count() == n_sub
    # "first"/"last" do pandas pulam NaN: só é seguro porque exigimos o balde completo
    out = out.where(complete, np.nan)
    out.index.name = "open_time"
    return out


def bars_since_gap(missing: np.ndarray) -> np.ndarray:
    out = np.zeros(len(missing), dtype=np.int64)
    run = 0
    for i, m in enumerate(missing):
        run = 0 if m else run + 1
        out[i] = run
    return out


def scaled_features(df: pd.DataFrame, k: int = 1) -> pd.DataFrame:
    """``base_features`` com todas as janelas multiplicadas por ``k`` (k=1 reproduz o original).

    Sem janela (1 candle) e, portanto, mantidos: ``range_pct``, geometria do candle, ``taker_buy_ratio``.
    """
    o, h, low, c, v = df["open"], df["high"], df["low"], df["close"], df["volume"]
    f = pd.DataFrame(index=df.index)
    r1 = ta.log_return(c)
    for n in (1, 2, 4, 12, 48):
        f[f"ret_{n}"] = ta.log_return(c, n * k)
    f["vol_20"] = ta.realized_vol(c, 20 * k)
    f["vol_96"] = ta.realized_vol(c, 96 * k)
    f["vol_ratio"] = f["vol_20"] / f["vol_96"]
    f["atr_pct"] = ta.atr(h, low, c, 14 * k) / c
    f["range_pct"] = (h - low) / c
    f["ema_9_21"] = ta.ema(c, 9 * k) / ta.ema(c, 21 * k) - 1
    f["macd_hist_pct"] = ta.macd_hist(c, 12 * k, 26 * k, 9 * k) / c
    f["zscore_20"] = ta.zscore(c, 20 * k)
    f["dist_sma_96"] = c / ta.sma(c, 96 * k) - 1
    f["rsi_14"] = ta.rsi(c, 14 * k)
    rel_vol = v / ta.sma(v, 20 * k)
    f["rel_volume_20"] = np.log(rel_vol.where(rel_vol > 0))
    rng = (h - low).replace(0, np.nan)
    f["body_frac"] = ((c - o) / rng).fillna(0.0)
    f["upper_wick_frac"] = ((h - np.maximum(o, c)) / rng).fillna(0.0)
    f["lower_wick_frac"] = ((np.minimum(o, c) - low) / rng).fillna(0.0)
    f["clv"] = ((c - low) / rng).fillna(0.5)
    f["autocorr_96"] = ta.rolling_autocorr(r1, 96 * k)
    tbr = (df["taker_buy_base"] / v.replace(0, np.nan)) - 0.5
    f["taker_buy_ratio"] = tbr
    f["taker_buy_ratio_4"] = tbr.rolling(4 * k, min_periods=4 * k).mean()
    f["vwap_dev_96"] = c / ta.rolling_vwap(df["quote_volume"], v, 96 * k) - 1
    # NaN em candle ausente (fillna acima não pode "inventar" geometria de candle inexistente)
    f.loc[c.isna(), ["body_frac", "upper_wick_frac", "lower_wick_frac", "clv"]] = np.nan
    return f


BASE_FEATURES = [
    "ret_1", "ret_2", "ret_4", "ret_12", "ret_48", "vol_20", "vol_96", "vol_ratio", "atr_pct", "range_pct",
    "ema_9_21", "macd_hist_pct", "zscore_20", "dist_sma_96", "rsi_14", "rel_volume_20", "body_frac",
    "upper_wick_frac", "lower_wick_frac", "autocorr_96", "taker_buy_ratio", "taker_buy_ratio_4", "vwap_dev_96",
]
CAL_FEATURES = ["hour_sin", "hour_cos", "dow_sin", "dow_cos"]


def _base_frame(bars: pd.DataFrame, step: pd.Timedelta, k: int) -> pd.DataFrame:
    """Features indexadas pelo instante de decisão (fechamento do candle)."""
    f = scaled_features(bars, k)
    f["bars_since_gap"] = bars_since_gap(bars["close"].isna().to_numpy())
    f.index = f.index + step  # decision_time
    f.index.name = "decision_time"
    cal = calendar_features(pd.DatetimeIndex(f.index))
    return f.join(cal)


def _td(tf: str) -> pd.Timedelta:
    return pd.Timedelta(tf.upper() if tf.endswith("d") else tf)


def _context(g15: pd.DataFrame, tf: str) -> pd.DataFrame:
    bars = aggregate_strict(g15, tf)
    f = scaled_features(bars, 1)[HTF_FEATURES].add_prefix(f"{tf}_")
    f["available_at"] = f.index + _td(tf)
    return f.dropna().reset_index(drop=True)


@dataclass
class E3Data:
    labels: pd.DataFrame  # índice = decisões hh:00; colunas r, r_delay, entry_time, exit_time, ...
    features: dict[str, pd.DataFrame]  # base -> features no índice das decisões hh:00 (ou 15m para all)
    valid: dict[str, pd.Series]  # base -> máscara de validade por decisão hh:00
    feature_cols: dict[str, list[str]]
    ref_all: pd.DataFrame  # features + rótulo de todas as decisões de 15m (C25)


def _labels_at(g15: pd.DataFrame, decisions: pd.DatetimeIndex) -> pd.DataFrame:
    o = g15["open"]
    def px(t):
        return o.reindex(t).to_numpy()
    lab = pd.DataFrame(index=decisions)
    lab.index.name = "decision_time"
    e, x = px(decisions), px(decisions + H)
    ed, xd = px(decisions + Q), px(decisions + H + Q)
    lab["entry_open"], lab["exit_open"] = e, x
    lab["r"] = x / e - 1
    lab["entry_open_delay"], lab["exit_open_delay"] = ed, xd
    lab["r_delay"] = xd / ed - 1
    lab["exit_time"] = decisions + H
    return lab


def build_e3_data(dev: pd.DataFrame, context_tfs: tuple[str, ...] = ("4h", "1d")) -> E3Data:
    g15 = grid_15m(dev)
    g1h = aggregate_strict(g15, "1h")

    cand = _base_frame(g1h, H, 1)
    ref_nat = _base_frame(g15, Q, 1)
    ref_mem = _base_frame(g15, Q, 4)

    decisions = cand.index[(cand.index.minute == 0) & (cand.index <= LAST_DECISION)]
    labels = _labels_at(g15, decisions)
    if (labels["exit_time"] + Q >= DEV_CUTOFF + Q).any() or labels.index.max() > LAST_DECISION:
        raise ReservedPeriodError("rótulo terminaria na fronteira ou depois")

    feats, valid, cols = {}, {}, {}
    warm = {"cand_nat": 100, "ref_nat": 100, "ref_mem": 400}
    for name, fr in (("cand_nat", cand), ("ref_nat", ref_nat), ("ref_mem", ref_mem)):
        fr = fr.reindex(decisions)
        c = BASE_FEATURES + CAL_FEATURES + ["clv"]
        feats[name] = fr[c]
        cols[name] = BASE_FEATURES + CAL_FEATURES
        valid[name] = (fr["bars_since_gap"] >= warm[name]) & fr[c].notna().all(axis=1)

    # contexto 4h/1d (C28) sobre a candidata
    ctx = feats["cand_nat"].reset_index()
    ctx_cols = []
    for tf in context_tfs:
        cf = _context(g15, tf)
        ctx = pd.merge_asof(ctx.sort_values("decision_time"), cf.sort_values("available_at"),
                            left_on="decision_time", right_on="available_at", direction="backward",
                            allow_exact_matches=True, tolerance=_td(tf)).drop(columns="available_at")
        ctx_cols += [c for c in cf.columns if c != "available_at"]
    ctx = ctx.set_index("decision_time")
    feats["cand_ctx"] = ctx
    cols["cand_ctx"] = cols["cand_nat"] + ctx_cols
    valid["cand_ctx"] = valid["cand_nat"] & ctx[ctx_cols].notna().all(axis=1)

    label_ok = labels[["r", "r_delay"]].notna().all(axis=1)
    for k in valid:
        valid[k] = valid[k] & label_ok

    # C25: todas as decisões de 15m (rótulo de 1h sobreposto), com o mesmo contrato
    all_dec = ref_nat.index[ref_nat.index <= LAST_DECISION]
    lab_all = _labels_at(g15, all_dec)
    ra = ref_nat.reindex(all_dec)
    ok_all = (ra["bars_since_gap"] >= 100) & ra[BASE_FEATURES + CAL_FEATURES].notna().all(axis=1) & lab_all["r"].notna()
    ref_all = ra.loc[ok_all, BASE_FEATURES + CAL_FEATURES].join(lab_all.loc[ok_all, ["r"]])

    return E3Data(labels=labels, features=feats, valid=valid, feature_cols=cols, ref_all=ref_all)


def feature_list(data: E3Data, base: str, variant: str) -> list[str]:
    cols = list(data.feature_cols["cand_ctx" if base == "cand_ctx" else base])
    no_candle = [c for c in cols if c not in CANDLE_GROUP]
    return {
        "full": cols,
        "no_candle": no_candle,
        "candle_only_plus_clv": CANDLE_GROUP + ["clv"],
        "no_candle_plus_clv": no_candle + ["clv"],
        "no_candle_plus_body": no_candle + ["body_frac"],
        "no_candle_plus_wicks": no_candle + ["upper_wick_frac", "lower_wick_frac"],
    }[variant]


# =============================================================================== calendário
def add_months(t: pd.Timestamp, m: int) -> pd.Timestamp:
    return t + pd.DateOffset(months=m)


def test_months() -> list[pd.Timestamp]:
    return list(pd.date_range("2023-07-01", "2025-11-01", freq="MS", tz="UTC"))


def block_mask(times: pd.DatetimeIndex, a: pd.Timestamp | None, b: pd.Timestamp) -> np.ndarray:
    """Decisão T em [a, b) se T >= a e T + 1h (fim do rótulo) + 1h (separação) <= b."""
    t = pd.DatetimeIndex(times)
    m = (t + 2 * H) <= b
    if a is not None:
        m &= t >= a
    return np.asarray(m)


@dataclass(frozen=True)
class MonthBlocks:
    month: pd.Timestamp
    train: tuple[pd.Timestamp | None, pd.Timestamp]
    cal: tuple[pd.Timestamp, pd.Timestamp]
    sel: tuple[pd.Timestamp, pd.Timestamp]
    test: tuple[pd.Timestamp, pd.Timestamp]


def month_blocks(m: pd.Timestamp, window: str) -> MonthBlocks:
    train_end = add_months(m, -6)
    train_start = None if window == "expanding" else add_months(m, -18)
    test_end = min(add_months(m, 1), DEV_CUTOFF)
    return MonthBlocks(m, (train_start, train_end), (train_end, add_months(m, -3)), (add_months(m, -3), m), (m, test_end))


# =============================================================================== modelos
def _clf(model: str, n_classes: int = 2):
    if model == "logistic":
        return make_pipeline(StandardScaler(), LogisticRegression(**LOGISTIC_PARAMS))
    if model == "xgboost":
        extra = {"objective": "multi:softprob", "num_class": 3} if n_classes == 3 else {}
        return XGBClassifier(**XGB_PARAMS, **extra, eval_metric="mlogloss" if n_classes == 3 else "logloss")
    if model == "lightgbm":
        return LGBMClassifier(**LGBM_PARAMS)
    raise ValueError(model)


def _reg(model: str):
    if model == "ridge":
        return make_pipeline(StandardScaler(), Ridge(**RIDGE_PARAMS))
    if model == "xgboost":
        return XGBRegressor(**XGB_PARAMS)
    if model == "lightgbm":
        return LGBMRegressor(**LGBM_PARAMS)
    raise ValueError(model)


def three_class(r: np.ndarray, c: float) -> np.ndarray:
    return np.where(r > c, 2, np.where(r < -c, 0, 1))


@dataclass
class Fitted:
    """Modelo ajustado no treino; ``score`` é o escore bruto da política, ``proba`` para métricas."""

    target: str
    model: str
    est: object = None
    class_means: np.ndarray | None = None
    const: float | None = None

    def proba(self, X: np.ndarray) -> np.ndarray | None:
        if self.target == "regression":
            return None
        return self.est.predict_proba(X)

    def score(self, X: np.ndarray) -> np.ndarray:
        if self.target == "binary":
            return self.est.predict_proba(X)[:, 1]
        if self.target == "three_class":
            return self.est.predict_proba(X) @ self.class_means
        if self.const is not None:
            return np.full(len(X), self.const)
        return self.est.predict(X) / 1e4


def fit_model(target: str, model: str, X: np.ndarray, r: np.ndarray, c: float) -> Fitted:
    if target == "binary":
        y = (r > 0).astype(int)
        return Fitted(target, model, _clf(model).fit(X, y))
    if target == "three_class":
        y = three_class(r, c)
        if len(np.unique(y)) < 3:
            raise ValueError("treino sem as 3 classes")
        means = np.array([r[y == k].mean() for k in (0, 1, 2)])
        return Fitted(target, model, _clf(model, 3).fit(X, y), class_means=means)
    if target == "regression":
        if model == "zero":
            return Fitted(target, model, const=0.0)
        if model == "train_mean":
            return Fitted(target, model, const=float(np.mean(r)))
        return Fitted(target, model, _reg(model).fit(X, r * 1e4))
    raise ValueError(target)


# ---------------------------------------------------------------- calibração (só métricas)
def _logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def platt(p_cal: np.ndarray, y_cal: np.ndarray):
    lr = LogisticRegression(C=1e6, max_iter=1000).fit(_logit(p_cal)[:, None], y_cal)
    return lambda p: lr.predict_proba(_logit(p)[:, None])[:, 1]


def temperature(P_cal: np.ndarray, y_cal: np.ndarray):
    L = np.log(np.clip(P_cal, 1e-9, 1))

    def nll(T):
        z = L / T
        z = z - z.max(axis=1, keepdims=True)
        lp = z - np.log(np.exp(z).sum(axis=1, keepdims=True))
        return -lp[np.arange(len(y_cal)), y_cal].mean()

    T = minimize_scalar(nll, bounds=(0.05, 20), method="bounded").x

    def apply(P):
        z = np.log(np.clip(P, 1e-9, 1)) / T
        z = z - z.max(axis=1, keepdims=True)
        e = np.exp(z)
        return e / e.sum(axis=1, keepdims=True)

    return apply, float(T)


# =============================================================================== política
@dataclass(frozen=True)
class Costs:
    fee: float  # por lado
    spread_slip: float  # meio spread + slippage por lado

    @property
    def round_trip(self) -> float:
        return 2 * (self.fee + self.spread_slip)


COSTS = {
    23: Costs(0.0010, 0.00015),
    10: Costs(0.00035, 0.00015),
    33: Costs(0.0010, 0.00065),
}


def net_trade_return(entry: np.ndarray, exit_: np.ndarray, costs: Costs, extra_slip: float = 0.0) -> np.ndarray:
    s = costs.spread_slip + extra_slip
    return (1 - costs.fee) ** 2 * (exit_ * (1 - s)) / (entry * (1 + s)) - 1


def payoff_map(s_cal: np.ndarray, r_cal: np.ndarray, n_bins: int = 10):
    """g(s): retorno simples médio realizado por faixa de escore (decis do bloco de calibração)."""
    edges = np.unique(np.quantile(s_cal, np.linspace(0, 1, n_bins + 1)[1:-1]))
    bins_cal = np.digitize(s_cal, edges)
    overall = float(np.mean(r_cal))
    g = np.array([r_cal[bins_cal == b].mean() if np.any(bins_cal == b) else overall for b in range(len(edges) + 1)])
    return lambda s: g[np.digitize(s, edges)]


def daily_returns(times: pd.DatetimeIndex, net: np.ndarray, trade: np.ndarray, days: pd.DatetimeIndex) -> pd.Series:
    """Retorno diário sobre capital (dia UTC da decisão); dias sem trade = 0."""
    s = pd.Series(np.where(trade, np.log1p(net), 0.0), index=pd.DatetimeIndex(times))
    d = s.groupby(s.index.floor("D")).sum()
    return np.expm1(d.reindex(days, fill_value=0.0))


def block_days(a: pd.Timestamp, b: pd.Timestamp) -> pd.DatetimeIndex:
    return pd.date_range(a.floor("D"), (b - pd.Timedelta("1ns")).floor("D"), freq="D")


def select_tau(g_sel, r_entry_exit, times, costs: Costs, c: float, days, tau_grid=(0, 5, 10, 20), min_trades=30):
    entry, exit_ = r_entry_exit
    net = net_trade_return(entry, exit_, costs)
    best = None
    table = []
    for tau in tau_grid:
        trade = g_sel - c - tau / 1e4 > 0
        n = int(trade.sum())
        mean = float(daily_returns(times, net, trade, days).mean()) if n else 0.0
        table.append({"tau_bps": tau, "trades": n, "mean_daily": mean})
        if n >= min_trades and mean > 0 and (best is None or mean >= best[1]):
            best = (tau, mean)  # >= com grade crescente ⇒ empate vai para o maior tau
    return (best[0] if best else None), table
