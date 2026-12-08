"""Fixtures compartidas por las pruebas."""

import os
from pathlib import Path

import pandas as pd
import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"
SAMPLE_CSV = FIXTURES_DIR / "sample_jobs.csv"


@pytest.fixture
def sample_csv() -> Path:
    """Muestra de 22 filas reales del CSV, una por cada caso especial conocido."""
    return SAMPLE_CSV


@pytest.fixture
def sample_chunk() -> pd.DataFrame:
    """La muestra leída igual que en la ingesta: todo texto, solo "" es vacío."""
    return pd.read_csv(SAMPLE_CSV, dtype=str, keep_default_na=False)


@pytest.fixture
def isolated_env(monkeypatch):
    """Entorno de variables aislado: lo que una prueba cargue no afecta a las demás.

    load_dotenv escribe en os.environ, así que se sustituye por una copia limpia
    que se descarta al terminar la prueba.
    """
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("POSTGRES_", "LOG_", "DATA_PATH"))
    }
    monkeypatch.setattr(os, "environ", env)
    return env
