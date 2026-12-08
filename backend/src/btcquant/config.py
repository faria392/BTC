"""Configuração central lida de variáveis de ambiente (ver .env.example).

Sem dependência extra (pydantic-settings): os poucos parâmetros não justificam.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def _env_path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value).expanduser().resolve() if value else default


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: _env_path("BTCQ_DATA_DIR", REPO_ROOT / "data"))
    binance_rest_url: str = field(
        default_factory=lambda: os.environ.get("BTCQ_BINANCE_REST_URL", "https://data-api.binance.vision")
    )
    symbol: str = field(default_factory=lambda: os.environ.get("BTCQ_SYMBOL", "BTCUSDT"))
    api_host: str = field(default_factory=lambda: os.environ.get("BTCQ_API_HOST", "127.0.0.1"))
    api_port: int = field(default_factory=lambda: int(os.environ.get("BTCQ_API_PORT", "8000")))
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            o.strip()
            for o in os.environ.get(
                "BTCQ_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
            ).split(",")
            if o.strip()
        )
    )

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def reports_dir(self) -> Path:
        return self.data_dir / "reports"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "paper.sqlite3"

    @property
    def sim_db_path(self) -> Path:
        """Sessões de simulação (sintético, replay e prospectivo): separado do ledger prospectivo antigo."""
        return self.data_dir / "papersim.sqlite3"

    @property
    def manual_db_path(self) -> Path:
        """Previsões servidas e simulações manuais de entrada."""
        return self.data_dir / "manual_sim.sqlite3"

    @property
    def paper_prospective_enabled(self) -> bool:
        """Ativação explícita da coleta prospectiva (só vale a partir de 2027-01-01). Variável BTCQ_PAPER_PROSPECTIVE=1."""
        return os.environ.get("BTCQ_PAPER_PROSPECTIVE", "") == "1"


def get_settings() -> Settings:
    return Settings()
