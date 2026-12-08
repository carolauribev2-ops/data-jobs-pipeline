"""Acceso a PostgreSQL."""

import logging
from pathlib import Path

import psycopg

from data_jobs_pipeline.config import Settings

logger = logging.getLogger(__name__)


def connect(settings: Settings) -> psycopg.Connection:
    """Abre una conexión. El nombre de aplicación la identifica en pg_stat_activity."""
    logger.info(
        "Conectando a PostgreSQL en %s:%s, base %s",
        settings.db_host,
        settings.db_port,
        settings.db_name,
    )
    return psycopg.connect(settings.db_conninfo, application_name="data_jobs_pipeline")


def run_sql_file(conn: psycopg.Connection, path: Path) -> None:
    """Ejecuta un script SQL completo (puede tener varias sentencias)."""
    logger.info("Ejecutando %s", path.name)
    conn.execute(path.read_text(encoding="utf-8"))
