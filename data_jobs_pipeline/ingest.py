"""Fase 1: ingesta de data_jobs.csv a la capa raw de PostgreSQL.

Uso:
    python -m data_jobs_pipeline.ingest

La carga es una recarga completa (full refresh) dentro de una sola transacción:
si algo falla, la tabla conserva la carga anterior intacta.
"""

import logging
import time
from collections.abc import Iterator
from pathlib import Path

import pandas as pd
from psycopg.types.json import Jsonb

from data_jobs_pipeline import parsing
from data_jobs_pipeline.config import PROJECT_ROOT, ConfigError, get_settings
from data_jobs_pipeline.db import connect, run_sql_file
from data_jobs_pipeline.logging_setup import configure_logging
from data_jobs_pipeline.validation import validate_raw_chunk

# Nombre explícito: con "python -m", __name__ valdría "__main__".
logger = logging.getLogger("data_jobs_pipeline.ingest")

RAW_DDL = PROJECT_ROOT / "sql" / "raw" / "create_job_postings.sql"
RAW_TABLE = "raw.job_postings"
CHUNK_SIZE = 50_000

EXPECTED_COLUMNS = [
    "job_title_short",
    "job_title",
    "job_location",
    "job_via",
    "job_schedule_type",
    "job_work_from_home",
    "search_location",
    "job_posted_date",
    "job_no_degree_mention",
    "job_health_insurance",
    "job_country",
    "salary_rate",
    "salary_year_avg",
    "salary_hour_avg",
    "company_name",
    "job_skills",
    "job_type_skills",
]

# Cómo convertir cada columna antes de cargarla.
_CONVERTERS = {
    "job_work_from_home": parsing.parse_bool,
    "job_posted_date": parsing.parse_posted_date,
    "job_no_degree_mention": parsing.parse_bool,
    "job_health_insurance": parsing.parse_bool,
    "job_skills": parsing.parse_skill_list,
    "job_type_skills": lambda v: _as_jsonb(parsing.parse_skills_by_type(v)),
}

_COPY_COLUMNS = ["source_row_number", *EXPECTED_COLUMNS, "source_file"]


def _as_jsonb(value: dict | None) -> Jsonb | None:
    return None if value is None else Jsonb(value)


def read_csv_chunks(path: Path) -> Iterator[pd.DataFrame]:
    """Lee el CSV por lotes y todo como texto.

    keep_default_na=False evita que pandas convierta en nulo textos como 'NA'
    o 'None', que en este archivo son nombres de empresa; solo el campo vacío
    se interpreta como ausencia de dato.
    """
    reader = pd.read_csv(
        path,
        dtype=str,
        keep_default_na=False,
        encoding="utf-8",
        chunksize=CHUNK_SIZE,
    )
    for chunk in reader:
        # Pandera valida columnas, formatos y reglas del lote ANTES de cargarlo.
        validate_raw_chunk(chunk)
        yield chunk


def chunk_to_rows(chunk: pd.DataFrame, source_file: str) -> Iterator[tuple]:
    """Convierte un lote en tuplas listas para COPY, en el orden de _COPY_COLUMNS."""
    converters = [_CONVERTERS.get(col, parsing.empty_to_none) for col in EXPECTED_COLUMNS]
    for index, values in zip(chunk.index, chunk.itertuples(index=False, name=None), strict=True):
        source_row_number = index + 1  # el índice de pandas es continuo entre lotes
        try:
            converted = [convert(value) for convert, value in zip(converters, values, strict=True)]
        except (ValueError, SyntaxError) as exc:
            raise ValueError(f"Fila {source_row_number} del CSV no válida: {exc}") from exc
        yield (source_row_number, *converted, source_file)


def load_raw(csv_path: Path, conn) -> int:
    """Recarga raw.job_postings con el contenido del CSV. Devuelve las filas cargadas."""
    run_sql_file(conn, RAW_DDL)
    conn.execute(f"TRUNCATE {RAW_TABLE} RESTART IDENTITY")

    copy_sql = f"COPY {RAW_TABLE} ({', '.join(_COPY_COLUMNS)}) FROM STDIN"
    loaded = 0
    with conn.cursor() as cur:
        for number, chunk in enumerate(read_csv_chunks(csv_path), start=1):
            with cur.copy(copy_sql) as copy:
                for row in chunk_to_rows(chunk, csv_path.name):
                    copy.write_row(row)
            loaded += len(chunk)
            logger.info("Lote %d cargado: %d filas (acumulado %d)", number, len(chunk), loaded)

        cur.execute(f"SELECT count(*) FROM {RAW_TABLE}")
        in_table = cur.fetchone()[0]
    if in_table != loaded:
        raise RuntimeError(f"Conteo inconsistente: leídas {loaded}, en la tabla {in_table}")
    return loaded


def main() -> int:
    try:
        settings = get_settings()
    except ConfigError as exc:
        configure_logging()
        logger.error("%s", exc)
        return 1

    configure_logging(settings.log_level, settings.log_dir)
    csv_path = settings.data_path
    if not csv_path.is_file():
        logger.error("No se encontró el CSV en %s. Revisa data/README.md.", csv_path)
        return 1

    logger.info("Inicio de la ingesta de %s", csv_path)
    started = time.perf_counter()
    try:
        with connect(settings) as conn:  # confirma al salir; revierte si hay excepción
            loaded = load_raw(csv_path, conn)
    except Exception:
        logger.exception("La ingesta falló; la tabla %s conserva su carga anterior", RAW_TABLE)
        return 1

    elapsed = time.perf_counter() - started
    logger.info("Ingesta completada: %d filas en %s en %.1f s", loaded, RAW_TABLE, elapsed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
