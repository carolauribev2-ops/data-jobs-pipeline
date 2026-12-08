"""Pipeline completo: CSV -> raw -> staging -> core.

Uso:
    python -m data_jobs_pipeline.pipeline

Cada capa se ejecuta en su propia transacción y solo si la anterior terminó bien.
Si una capa falla, el pipeline se detiene y las capas siguientes conservan su
último estado válido.
"""

import logging
import time

from data_jobs_pipeline.config import ConfigError, get_settings
from data_jobs_pipeline.core import reconcile, run_core
from data_jobs_pipeline.db import connect
from data_jobs_pipeline.ingest import load_raw
from data_jobs_pipeline.logging_setup import configure_logging
from data_jobs_pipeline.staging import log_metrics, run_staging
from data_jobs_pipeline.validation import validate_core

logger = logging.getLogger("data_jobs_pipeline.pipeline")


def main() -> int:
    try:
        settings = get_settings()
    except ConfigError as exc:
        configure_logging()
        logger.error("%s", exc)
        return 1

    configure_logging(settings.log_level, settings.log_dir)
    if not settings.data_path.is_file():
        logger.error("No se encontró el CSV en %s. Revisa data/README.md.", settings.data_path)
        return 1

    steps = (
        ("raw", lambda conn: load_raw(settings.data_path, conn)),
        ("staging", lambda conn: (run_staging(conn), log_metrics(conn))),
        ("core", lambda conn: (run_core(conn), reconcile(conn))),
        ("validación de calidad", validate_core),
    )

    logger.info("Inicio del pipeline")
    started = time.perf_counter()
    for name, step in steps:
        step_started = time.perf_counter()
        logger.info("=== Capa %s ===", name)
        try:
            with connect(settings) as conn:  # una transacción por capa
                step(conn)
        except Exception:
            logger.exception("La capa %s falló; el pipeline se detiene", name)
            return 1
        logger.info("Capa %s completada en %.1f s", name, time.perf_counter() - step_started)

    logger.info("Pipeline completado en %.1f s", time.perf_counter() - started)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
