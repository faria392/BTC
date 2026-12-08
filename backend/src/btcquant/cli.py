"""Linha de comando: ``btcquant <comando>`` (ou ``python -m btcquant.cli``)."""

from __future__ import annotations

import argparse
import json
import logging
import sys

import pandas as pd

from .blocked import MESSAGE, block_active
from .config import get_settings
from .data.binance import BinanceClient
from .data.ingest import SOURCE, sync_series
from .data.quality import quality_report
from .data.store import CandleStore, SeriesKey


def _store():
    s = get_settings()
    return s, CandleStore(s.raw_dir)


def cmd_fetch(a: argparse.Namespace) -> None:
    s, store = _store()
    with BinanceClient(s.binance_rest_url) as client:
        for iv in a.interval:
            df = sync_series(store, client, s.symbol, iv, a.days)
            rep = quality_report(df, iv)
            print(f"{iv}: {rep['rows']} candles, {rep['first_open_time']} → {rep['last_open_time']}, "
                  f"cobertura {rep['coverage']:.4%}, problemas: {rep['issues'] or 'nenhum'}")


def cmd_quality(a: argparse.Namespace) -> None:
    s, store = _store()
    df = store.load(SeriesKey(SOURCE, s.symbol, a.interval))
    print(json.dumps(quality_report(df, a.interval), indent=2, ensure_ascii=False))


def cmd_experiment(a: argparse.Namespace) -> None:
    from .backtest.engine import RiskLimits
    from .decision.engine import DecisionParams
    from .research.experiment import ExperimentConfig, run_experiment, save_report, summarize

    s, store = _store()
    candles = store.load(SeriesKey(SOURCE, s.symbol, a.interval))
    if a.last_days:
        candles = candles[candles["open_time"] >= candles["open_time"].iloc[-1] - pd.Timedelta(days=a.last_days)]
    cfg = ExperimentConfig(
        interval=a.interval,
        horizon=a.horizon,
        higher_timeframes=tuple(a.htf) if a.htf else (),
        models=tuple(a.models),
        n_folds=a.folds,
        holdout_frac=a.holdout,
        evaluate_holdout=a.evaluate_holdout,
        decision=DecisionParams(min_edge=a.min_edge, prob_margin=a.prob_margin, allow_short=not a.long_only),
        risk=RiskLimits(stop_loss=a.stop_loss, take_profit=a.take_profit),
        drop_groups=tuple(a.drop_groups),
        notes=a.notes,
    )
    report, preds = run_experiment(candles, cfg, s.symbol)
    path = save_report(report, preds, s.reports_dir)
    pd.set_option("display.width", 200)
    print(summarize(report).round(4).to_string(index=False))
    print(f"\nRelatório: {path}")


def cmd_train(a: argparse.Namespace) -> None:
    from .decision.engine import DecisionParams
    from .features.build import DatasetSpec
    from .models.artifact import save_artifact, train_artifact
    from .research.experiment import data_fingerprint

    s, store = _store()
    candles = store.load(SeriesKey(SOURCE, s.symbol, a.interval))
    art = train_artifact(
        candles, a.model, DatasetSpec(a.interval, a.horizon, tuple(a.htf) if a.htf else ()),
        a.cost_profile, DecisionParams(min_edge=a.min_edge, prob_margin=a.prob_margin),
        data_fingerprint(candles), a.report,
    )
    print(f"Modelo salvo: {save_artifact(art, s.models_dir)}")


def cmd_paper(a: argparse.Namespace) -> None:
    from .models.artifact import load_artifact
    from .paper.ledger import Ledger
    from .paper.runner import run_forever, step_once

    s = get_settings()
    art = load_artifact(a.model_path)
    ledger = Ledger(s.db_path)
    with BinanceClient(s.binance_rest_url) as client:
        if a.once:
            print(json.dumps(step_once(art, ledger, client, s.symbol), indent=2, default=str, ensure_ascii=False))
        else:
            run_forever(art, ledger, client, s.symbol)


def cmd_serve(a: argparse.Namespace) -> None:
    import uvicorn

    s = get_settings()
    uvicorn.run("btcquant.api.main:app", host=s.api_host, port=a.port or s.api_port, reload=a.reload)


def cmd_snapshot(a: argparse.Namespace) -> None:
    from .data.snapshot import fetch_snapshot

    s = get_settings()
    cutoff = pd.Timestamp(a.cutoff)
    cutoff = cutoff.tz_localize("UTC") if cutoff.tzinfo is None else cutoff.tz_convert("UTC")
    for iv in a.interval:
        meta = fetch_snapshot(s.data_dir, a.name, iv, cutoff, s.symbol, pd.Timestamp(a.start, tz="UTC"))
        v = meta["validation"]
        print(f"{a.name}/{iv}: {v['rows']} candles, {v['first_open_time']} → {v['last_open_time']}, "
              f"ausentes {v['missing_candles']}, volume zero {v['zero_volume_candles']}, fingerprint {meta['fingerprint']}")


# Comandos que baixam dados atuais ou leem data/raw inteiro (que contém o período bloqueado).
BLOCKED_COMMANDS = frozenset({"fetch", "quality", "experiment", "train", "paper"})


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="btcquant", description="Bitcoin Quant Lab — pesquisa quantitativa")
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fetch", help="baixa/atualiza candles fechados da Binance")
    f.add_argument("--interval", nargs="+", default=["15m"])
    f.add_argument("--days", type=int, default=1095)
    f.set_defaults(func=cmd_fetch)

    q = sub.add_parser("quality", help="relatório de qualidade de uma série")
    q.add_argument("--interval", default="15m")
    q.set_defaults(func=cmd_quality)

    e = sub.add_parser("experiment", help="experimento walk-forward completo")
    e.add_argument("--interval", default="15m")
    e.add_argument("--horizon", type=int, default=1)
    e.add_argument("--htf", nargs="*", default=["1h", "4h"])
    e.add_argument("--models", nargs="+", default=["base_rate", "momentum", "logistic", "xgboost", "lightgbm"])
    e.add_argument("--folds", type=int, default=5)
    e.add_argument("--holdout", type=float, default=0.2)
    e.add_argument("--evaluate-holdout", action="store_true",
                   help="avalia o período final intocado (use UMA vez, ao final da pesquisa)")
    e.add_argument("--min-edge", type=float, default=0.0)
    e.add_argument("--prob-margin", type=float, default=0.0)
    e.add_argument("--long-only", action="store_true")
    e.add_argument("--stop-loss", type=float, default=None)
    e.add_argument("--take-profit", type=float, default=None)
    e.add_argument("--last-days", type=int, default=None)
    e.add_argument("--drop-groups", nargs="*", default=[],
                   help="ablação: remove grupos de features (returns volatility trend oscillators volume candle autocorr calendar)")
    e.add_argument("--notes", default="")
    e.set_defaults(func=cmd_experiment)

    t = sub.add_parser("train", help="treina modelo final para paper trading")
    t.add_argument("--model", default="logistic")
    t.add_argument("--interval", default="15m")
    t.add_argument("--horizon", type=int, default=1)
    t.add_argument("--htf", nargs="*", default=["1h", "4h"])
    t.add_argument("--cost-profile", default="binance_spot_taker")
    t.add_argument("--min-edge", type=float, default=0.0)
    t.add_argument("--prob-margin", type=float, default=0.0)
    t.add_argument("--report", default=None, help="id do relatório que validou esta configuração")
    t.set_defaults(func=cmd_train)

    pp = sub.add_parser("paper", help="paper trading prospectivo")
    pp.add_argument("--model-path", required=True)
    pp.add_argument("--once", action="store_true")
    pp.set_defaults(func=cmd_paper)

    sn = sub.add_parser("snapshot", help="baixa um snapshot congelado (corte exclusivo, nunca sobrescreve)")
    sn.add_argument("--name", required=True)
    sn.add_argument("--interval", nargs="+", required=True)
    sn.add_argument("--cutoff", required=True, help="corte exclusivo, ISO UTC (ex.: 2026-12-08T00:00:00Z)")
    sn.add_argument("--start", default="2021-12-08")
    sn.set_defaults(func=cmd_snapshot)

    sv = sub.add_parser("serve", help="inicia a API FastAPI")
    sv.add_argument("--port", type=int, default=None)
    sv.add_argument("--reload", action="store_true")
    sv.set_defaults(func=cmd_serve)
    return p


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):  # console do Windows (cp1252) não imprime "→"
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    if args.cmd in BLOCKED_COMMANDS and block_active():
        print(f"btcquant {args.cmd}: recusado. {MESSAGE}", file=sys.stderr)
        raise SystemExit(2)
    args.func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
