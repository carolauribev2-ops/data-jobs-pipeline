"""Fase 2a: limpieza y estandarización de raw.job_postings en la capa staging.

Uso:
    python -m data_jobs_pipeline.staging

Las reglas viven en SQL (sql/staging/), donde se aplican. Este módulo las ejecuta
en orden, dentro de una transacción, y registra en el log cuántas filas afectó
cada regla, para que la limpieza sea auditable.
"""

import logging
import time

import psycopg

from data_jobs_pipeline.config import PROJECT_ROOT, ConfigError, get_settings
from data_jobs_pipeline.db import connect, run_sql_file
from data_jobs_pipeline.logging_setup import configure_logging

logger = logging.getLogger("data_jobs_pipeline.staging")

STAGING_SQL_DIR = PROJECT_ROOT / "sql" / "staging"


def run_staging(conn: psycopg.Connection) -> None:
    """Ejecuta los scripts de staging en orden alfabético (01_, 02_, 03_...)."""
    scripts = sorted(STAGING_SQL_DIR.glob("*.sql"))
    if not scripts:
        raise FileNotFoundError(f"No hay scripts SQL en {STAGING_SQL_DIR}")
    for script in scripts:
        run_sql_file(conn, script)


def log_metrics(conn: psycopg.Connection) -> None:
    """Registra el efecto de cada regla de limpieza."""

    def scalar(sql: str) -> int:
        return conn.execute(sql).fetchone()[0]

    raw_rows = scalar("SELECT count(*) FROM raw.job_postings")
    staging_rows = scalar("SELECT count(*) FROM staging.job_postings")
    logger.info(
        "Duplicados exactos eliminados: %d (raw %d -> staging %d)",
        raw_rows - staging_rows,
        raw_rows,
        staging_rows,
    )

    # Empresa no informada, detallada por marcador.
    rows = conn.execute(
        """
        SELECT p.normalized_name, count(*)
        FROM staging.job_postings AS s
        JOIN staging.company_name_placeholder AS p
          ON p.normalized_name = staging.normalize_key(s.company_name_original)
        GROUP BY p.normalized_name
        ORDER BY count(*) DESC, p.normalized_name
        """
    ).fetchall()
    empty = scalar(
        "SELECT count(*) FROM staging.job_postings WHERE company_name_original IS NULL"
    )
    for marker, count in rows:
        logger.info("Empresa no informada por marcador %r: %d filas", marker, count)
    logger.info("Empresa no informada por campo vacío: %d filas", empty)
    logger.info(
        "Total de ofertas con empresa no informada: %d", sum(c for _, c in rows) + empty
    )

    # Unificación de variantes que solo difieren en mayúsculas, espacios o
    # caracteres invisibles (en empresas, además, sin los marcadores).
    for label, raw_column, staging_column in (
        ("Empresas", "company_name", "company_name"),
        ("Ubicaciones", "job_location", "location_name"),
        ("Plataformas", "job_via", "platform_name"),
    ):
        before = scalar(f"SELECT count(DISTINCT {raw_column}) FROM raw.job_postings")
        after = scalar(f"SELECT count(DISTINCT {staging_column}) FROM staging.job_postings")
        logger.info("%s: %d valores distintos en raw -> %d en staging", label, before, after)

    translated = scalar(
        """
        SELECT count(*) FROM raw.job_postings AS r
        WHERE EXISTS (
            SELECT 1 FROM staging.schedule_type_translation AS t
            WHERE r.job_schedule_type ~ t.source_value
        )
        """
    )
    logger.info("Ofertas con jornada traducida del indonesio: %d", translated)

    # Hallazgo observado (no regla de negocio): remoto equivale a "Anywhere".
    mismatches = scalar(
        """
        SELECT count(*) FROM staging.job_postings
        WHERE work_from_home <> (location_name IS NOT DISTINCT FROM 'Anywhere')
        """
    )
    if mismatches:
        logger.warning(
            "%d ofertas no cumplen la equivalencia work_from_home = (ubicación 'Anywhere')",
            mismatches,
        )
    else:
        logger.info("Equivalencia work_from_home = (ubicación 'Anywhere'): se cumple en todas")


def main() -> int:
    try:
        settings = get_settings()
    except ConfigError as exc:
        configure_logging()
        logger.error("%s", exc)
        return 1

    configure_logging(settings.log_level, settings.log_dir)
    logger.info("Inicio de la capa staging")
    started = time.perf_counter()
    try:
        with connect(settings) as conn:  # confirma al salir; revierte si hay excepción
            run_staging(conn)
            log_metrics(conn)
    except Exception:
        logger.exception("La capa staging falló; no se aplicó ningún cambio")
        return 1

    logger.info("Capa staging completada en %.1f s", time.perf_counter() - started)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
