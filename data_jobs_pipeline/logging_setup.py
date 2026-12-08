"""Configuración centralizada del logging del pipeline.

Cada módulo obtiene su logger con logging.getLogger(__name__), y este módulo
define una sola vez a dónde van los mensajes y con qué formato.
"""

import logging
import sys
from pathlib import Path

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
LOG_FILENAME = "pipeline.log"


def configure_logging(level: str = "INFO", log_dir: Path | None = None) -> None:
    """Envía los logs a la consola y, si se indica log_dir, también a un archivo.

    Es idempotente: si se llama dos veces no duplica los mensajes.
    """
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    root.addHandler(console)

    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_dir / LOG_FILENAME, encoding="utf-8")
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
