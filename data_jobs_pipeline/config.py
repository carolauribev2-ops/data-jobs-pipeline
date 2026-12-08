"""Configuración del pipeline a partir de variables de entorno.

Las credenciales y rutas nunca se escriben en el código: se leen del entorno,
y en desarrollo se cargan desde el archivo .env de la raíz del proyecto.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_REQUIRED_VARS = ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB")
_VALID_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


class ConfigError(Exception):
    """La configuración del entorno está incompleta o no es válida."""


@dataclass(frozen=True)
class Settings:
    """Parámetros de ejecución del pipeline. Inmutable una vez creada."""

    db_user: str
    db_password: str = field(repr=False)  # nunca aparece al imprimir o registrar
    db_name: str
    db_host: str
    db_port: int
    data_path: Path
    log_level: str
    log_dir: Path

    @property
    def db_conninfo(self) -> str:
        """Cadena de conexión para psycopg. Contiene la clave: no registrarla."""
        return (
            f"host={self.db_host} port={self.db_port} dbname={self.db_name} "
            f"user={self.db_user} password={self.db_password}"
        )


def get_settings(env_file: Path | None = None) -> Settings:
    """Lee la configuración del entorno y la valida.

    Las variables ya definidas en el entorno tienen prioridad sobre el .env,
    para que en CI o en producción se puedan inyectar sin tocar archivos.
    """
    load_dotenv(env_file or PROJECT_ROOT / ".env", override=False)

    missing = [name for name in _REQUIRED_VARS if not os.getenv(name)]
    if missing:
        raise ConfigError(
            "Faltan variables de entorno obligatorias: "
            + ", ".join(missing)
            + ". Copia .env.example como .env y complétalo."
        )

    port_raw = os.getenv("POSTGRES_PORT", "5432")
    try:
        port = int(port_raw)
    except ValueError as exc:
        raise ConfigError(f"POSTGRES_PORT debe ser un número entero: {port_raw!r}") from exc

    log_level = os.getenv("LOG_LEVEL", "INFO").upper()
    if log_level not in _VALID_LOG_LEVELS:
        raise ConfigError(
            f"LOG_LEVEL no válido: {log_level!r}. Usa uno de: {', '.join(_VALID_LOG_LEVELS)}"
        )

    return Settings(
        db_user=os.environ["POSTGRES_USER"],
        db_password=os.environ["POSTGRES_PASSWORD"],
        db_name=os.environ["POSTGRES_DB"],
        db_host=os.getenv("POSTGRES_HOST", "localhost"),
        db_port=port,
        data_path=_resolve(os.getenv("DATA_PATH", "data/data_jobs.csv")),
        log_level=log_level,
        log_dir=_resolve(os.getenv("LOG_DIR", "logs")),
    )


def _resolve(path_str: str) -> Path:
    """Convierte rutas relativas en rutas desde la raíz del proyecto."""
    path = Path(path_str)
    return path if path.is_absolute() else PROJECT_ROOT / path
