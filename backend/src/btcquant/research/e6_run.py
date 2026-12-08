"""E6 — executor. Recusa configurações fora do manifesto e registra toda tentativa (inclusive falhas) em docs/E6_attempts.jsonl.

Uso: ``python -m btcquant.research.e6_run [--only C06 C15 ...]``. Saída: ``data/reports/E6/<run_id>/<Cxx>.parquet``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
import traceback
from datetime import UTC, datetime
from pathlib import Path

from ..config import REPO_ROOT, get_settings
from . import e6_direction as dirm
from . import e6_extremes as ext
from .e6_data import load_tf

MANIFEST = REPO_ROOT / "docs" / "E6_manifest.json"
ATTEMPTS = REPO_ROOT / "docs" / "E6_attempts.jsonl"


def manifest() -> dict:
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    body = {k: v for k, v in m.items() if k != "sha256"}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    if m.get("sha256") != digest:
        raise RuntimeError("manifesto alterado depois do registro (hash não confere)")
    return m


def _commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, text=True).strip()
    except Exception:  # noqa: BLE001
        return "desconhecido"


def _attempt(entry: dict) -> None:
    with ATTEMPTS.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None)
    a = ap.parse_args(argv)
    m = manifest()
    allowed = set(m["configs"])
    wanted = a.only or sorted(allowed)
    bad = [c for c in wanted if c not in allowed]
    if bad:
        raise SystemExit(f"fora do manifesto: {bad}")
    s = get_settings()
    commit = _commit()
    run_id = f"E6_{commit}"
    outdir = s.reports_dir / "E6" / run_id
    outdir.mkdir(parents=True, exist_ok=True)
    print(f"execução {run_id} · configurações {wanted}", flush=True)
    data, exts = {}, {}
    for cid in wanted:
        t0 = time.time()
        entry = {"run_id": run_id, "config": cid, "commit": commit, "started_utc": datetime.now(UTC).isoformat()}
        try:
            if cid in dirm.CONFIGS:
                tf, model, feats = dirm.CONFIGS[cid]
                data.setdefault(tf, load_tf(Path(s.data_dir), tf))
                res = dirm.run_direction(data[tf], model, feats, log=lambda x: print(x, flush=True))
            else:
                tf, method = ext.CONFIGS[cid]
                data.setdefault(tf, load_tf(Path(s.data_dir), tf))
                if tf not in exts:
                    exts[tf] = ext.ext_features(data[tf])
                res = ext.run_extremes(data[tf], method, exts[tf], log=lambda x: print(x, flush=True))
            res.to_parquet(outdir / f"{cid}.parquet")
            entry.update(status="ok", rows=int(len(res)), seconds=round(time.time() - t0, 1))
            print(f"{cid}: ok · {len(res)} linhas · {entry['seconds']} s", flush=True)
        except Exception as exc:  # noqa: BLE001  — falhas também ficam registradas
            entry.update(status="falha", error=f"{type(exc).__name__}: {exc}", trace=traceback.format_exc()[-1500:])
            print(f"{cid}: FALHA {exc}", flush=True)
        _attempt(entry)


if __name__ == "__main__":
    main()
