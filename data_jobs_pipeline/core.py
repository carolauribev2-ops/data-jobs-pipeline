"""Fase 2b: población del modelo 3FN (esquema core) desde staging.

Uso:
    python -m data_jobs_pipeline.core

Recrea el esquema core (schema.sql), lo puebla (load.sql) y concilia los conteos
contra staging. Todo ocurre en una transacción: si la conciliación falla, core
queda como estaba antes de la ejecución.
"""

import logging
import time

import psycopg

from data_jobs_pipeline.config import PROJECT_ROOT, ConfigError, get_settings
from data_jobs_pipeline.db import connect, run_sql_file
from data_jobs_pipeline.logging_setup import configure_logging

logger = logging.getLogger("data_jobs_pipeline.core")

CORE_SQL_DIR = PROJECT_ROOT / "sql" / "core"
CORE_SCRIPTS = (CORE_SQL_DIR / "schema.sql", CORE_SQL_DIR / "load.sql")

CORE_TABLES = (
    "job_role",
    "company",
    "platform",
    "country",
    "location",
    "search_location",
    "schedule_type",
    "skill",
    "skill_type",
    "skill_skill_type",
    "job_posting",
    "job_posting_salary",
    "job_posting_skill",
    "job_posting_schedule_type",
)

# Cada fila de core debe corresponder exactamente a lo que hay en staging.
RECONCILIATION_CHECKS = (
    (
        "ofertas",
        "SELECT count(*) FROM core.job_posting",
        "SELECT count(*) FROM staging.job_postings",
    ),
    (
        "ofertas con salario",
        "SELECT count(*) FROM core.job_posting_salary",
        "SELECT count(*) FROM staging.job_postings WHERE salary_rate IS NOT NULL",
    ),
    (
        "relaciones oferta-skill",
        "SELECT count(*) FROM core.job_posting_skill",
        "SELECT coalesce(sum(cardinality(skills)), 0) FROM staging.job_postings",
    ),
    (
        "relaciones oferta-jornada",
        "SELECT count(*) FROM core.job_posting_schedule_type",
        "SELECT coalesce(sum(cardinality(schedule_types)), 0) FROM staging.job_postings",
    ),
    (
        "ofertas sin empresa",
        "SELECT count(*) FROM core.job_posting WHERE company_id IS NULL",
        "SELECT count(*) FROM staging.job_postings WHERE company_name IS NULL",
    ),
)


def run_core(conn: psycopg.Connection) -> None:
    for script in CORE_SCRIPTS:
        run_sql_file(conn, script)


def reconcile(conn: psycopg.Connection) -> None:
    """Registra el tamaño de cada tabla y verifica que core cuadre con staging."""
    for table in CORE_TABLES:
        count = conn.execute(f"SELECT count(*) FROM core.{table}").fetchone()[0]
        logger.info("core.%s: %d filas", table, count)

    failures = []
    for label, core_sql, staging_sql in RECONCILIATION_CHECKS:
        in_core = conn.execute(core_sql).fetchone()[0]
        expected = conn.execute(staging_sql).fetchone()[0]
        if in_core == expected:
            logger.info("Conciliación de %s: %d = %d", label, in_core, expected)
        else:
            logger.error("Conciliación de %s: core %d, staging %d", label, in_core, expected)
            failures.append(label)
    if failures:
        raise RuntimeError(f"La conciliación core-staging falló en: {', '.join(failures)}")


def main() -> int:
    try:
        settings = get_settings()
    except ConfigError as exc:
        configure_logging()
        logger.error("%s", exc)
        return 1

    configure_logging(settings.log_level, settings.log_dir)
    logger.info("Inicio de la carga del modelo core")
    started = time.perf_counter()
    try:
        with connect(settings) as conn:  # confirma al salir; revierte si hay excepción
            run_core(conn)
            reconcile(conn)
    except Exception:
        logger.exception("La carga de core falló; no se aplicó ningún cambio")
        return 1

    logger.info("Modelo core cargado en %.1f s", time.perf_counter() - started)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
