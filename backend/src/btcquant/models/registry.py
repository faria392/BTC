"""Modelos de direção (classificação) e magnitude (regressão).

Cada modelo expõe ``fit(X, y_up, fwd_logret)`` e ``predict(X) -> (p_up, mu)``:
- ``p_up``: probabilidade estimada de ``fwd_logret > 0`` (ainda **não calibrada**
  com um conjunto separado — ver ROADMAP fase 2; a calibração é *medida* no relatório).
- ``mu``: retorno logarítmico esperado no horizonte.

Hiperparâmetros fixados *a priori*, conservadores (forte regularização), e **não**
ajustados no conjunto de teste. Busca com Optuna exige validação aninhada e entra
na fase 2.

Baselines (sem eles, nenhum resultado de ML tem significado):
- ``base_rate``: frequência de alta e retorno médio do treino (sem features).
- ``momentum``: P(alta | sinal do retorno de 4 candles) estimada no treino.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

# isort: off
# Windows: o sklearn traz msvcp140.dll >= 14.40 com o nome original. Se o LightGBM for importado antes, ele
# carrega o msvcp140.dll antigo do sistema (14.32) e quebra com "access violation" ao usar std::mutex
# (binários MSVC >= 17.10). Importar o sklearn primeiro garante a DLL nova no processo. Não reordenar.
import sklearn.linear_model  # noqa: F401
import numpy as np
from lightgbm import LGBMClassifier, LGBMRegressor
# isort: on
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier, XGBRegressor

# Alvos de regressão em bps melhoram a estabilidade numérica dos boosters.
TARGET_SCALE = 1e4


class Predictor(Protocol):
    name: str

    def fit(self, X: np.ndarray, y_up: np.ndarray, fwd: np.ndarray) -> Predictor: ...

    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]: ...


def _logistic_clf():
    return make_pipeline(StandardScaler(), LogisticRegression(**LOGISTIC_PARAMS))


def _logistic_reg():
    return make_pipeline(StandardScaler(), Ridge(**RIDGE_PARAMS))


def _xgb_clf():
    return XGBClassifier(**XGB_PARAMS, eval_metric="logloss")


def _xgb_reg():
    return XGBRegressor(**XGB_PARAMS)


def _lgbm_clf():
    return LGBMClassifier(**LGBM_PARAMS)


def _lgbm_reg():
    return LGBMRegressor(**LGBM_PARAMS)


# Funções de módulo (não lambdas): o modelo treinado precisa ser serializável com joblib.
FACTORIES: dict[str, tuple[Callable[[], Any], Callable[[], Any]]] = {
    "logistic": (_logistic_clf, _logistic_reg),
    "xgboost": (_xgb_clf, _xgb_reg),
    "lightgbm": (_lgbm_clf, _lgbm_reg),
}


@dataclass
class SklearnPair:
    """Par classificador + regressor com a mesma matriz de features."""

    name: str
    params: dict = field(default_factory=dict)

    def fit(self, X: np.ndarray, y_up: np.ndarray, fwd: np.ndarray) -> SklearnPair:
        if len(np.unique(y_up)) < 2:
            raise ValueError("Treino com uma única classe")
        make_clf, make_reg = FACTORIES[self.name]
        self.clf_ = make_clf().fit(X, y_up.astype(int))
        self.reg_ = make_reg().fit(X, fwd * TARGET_SCALE)
        return self

    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        p = self.clf_.predict_proba(X)[:, 1]
        mu = self.reg_.predict(X) / TARGET_SCALE
        return p, mu


@dataclass
class BaseRate:
    name: str = "base_rate"

    def fit(self, X: np.ndarray, y_up: np.ndarray, fwd: np.ndarray) -> BaseRate:
        self.p_ = float(np.mean(y_up))
        self.mu_ = float(np.mean(fwd))
        return self

    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        n = len(X)
        return np.full(n, self.p_), np.full(n, self.mu_)


@dataclass
class Momentum:
    """P(alta | sinal de ret_4) e média condicional, estimadas no treino."""

    feature_index: int
    name: str = "momentum"

    def fit(self, X: np.ndarray, y_up: np.ndarray, fwd: np.ndarray) -> Momentum:
        s = X[:, self.feature_index] > 0
        self.p_ = {True: float(np.mean(y_up[s])) if s.any() else 0.5,
                   False: float(np.mean(y_up[~s])) if (~s).any() else 0.5}
        self.mu_ = {True: float(np.mean(fwd[s])) if s.any() else 0.0,
                    False: float(np.mean(fwd[~s])) if (~s).any() else 0.0}
        return self

    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        s = X[:, self.feature_index] > 0
        p = np.where(s, self.p_[True], self.p_[False])
        mu = np.where(s, self.mu_[True], self.mu_[False])
        return p, mu


LOGISTIC_PARAMS = {"C": 0.05, "max_iter": 2000}
RIDGE_PARAMS = {"alpha": 100.0}
XGB_PARAMS = {
    "n_estimators": 300, "max_depth": 3, "learning_rate": 0.03, "subsample": 0.8,
    "colsample_bytree": 0.8, "min_child_weight": 50, "reg_lambda": 10.0,
    "n_jobs": 4, "random_state": 42, "tree_method": "hist",
}
LGBM_PARAMS = {
    "n_estimators": 300, "num_leaves": 15, "max_depth": 4, "learning_rate": 0.03,
    "min_child_samples": 200, "subsample": 0.8, "subsample_freq": 1, "colsample_bytree": 0.8,
    "reg_lambda": 10.0, "n_jobs": 4, "random_state": 42, "verbosity": -1,
}


def make_model(name: str, feature_names: list[str]) -> Predictor:
    if name == "base_rate":
        return BaseRate()
    if name == "momentum":
        return Momentum(feature_index=feature_names.index("ret_4"))
    if name == "logistic":
        return SklearnPair("logistic", {"clf": LOGISTIC_PARAMS, "reg": RIDGE_PARAMS})
    if name == "xgboost":
        return SklearnPair("xgboost", {"clf": XGB_PARAMS, "reg": XGB_PARAMS})
    if name == "lightgbm":
        return SklearnPair("lightgbm", {"clf": LGBM_PARAMS, "reg": LGBM_PARAMS})
    raise ValueError(f"Modelo desconhecido: {name}")


ALL_MODELS = ["base_rate", "momentum", "logistic", "xgboost", "lightgbm"]
