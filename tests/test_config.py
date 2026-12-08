"""Pruebas de la configuración por variables de entorno."""

import os

import pytest

from data_jobs_pipeline.config import PROJECT_ROOT, ConfigError, get_settings

VALID_ENV = (
    "POSTGRES_USER=usuario\n"
    "POSTGRES_PASSWORD=clave-super-secreta\n"
    "POSTGRES_DB=base\n"
)


@pytest.fixture
def env_file(tmp_path, isolated_env):
    path = tmp_path / ".env"
    path.write_text(VALID_ENV, encoding="utf-8")
    return path


def test_valores_por_defecto(env_file):
    settings = get_settings(env_file)
    assert settings.db_host == "localhost"
    assert settings.db_port == 5432
    assert settings.log_level == "INFO"
    assert settings.data_path == PROJECT_ROOT / "data" / "data_jobs.csv"


def test_la_clave_no_aparece_al_imprimir(env_file):
    settings = get_settings(env_file)
    assert "clave-super-secreta" not in repr(settings)
    assert "clave-super-secreta" not in str(settings)
    # Pero sí está disponible para conectarse.
    assert "password=clave-super-secreta" in settings.db_conninfo


def test_variables_obligatorias_faltantes(tmp_path, isolated_env):
    path = tmp_path / ".env"
    path.write_text("POSTGRES_USER=usuario\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="POSTGRES_PASSWORD, POSTGRES_DB"):
        get_settings(path)


def test_puerto_no_numerico(env_file):
    env_file.write_text(VALID_ENV + "POSTGRES_PORT=abc\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="POSTGRES_PORT"):
        get_settings(env_file)


def test_nivel_de_log_invalido(env_file):
    env_file.write_text(VALID_ENV + "LOG_LEVEL=MUCHO\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="LOG_LEVEL"):
        get_settings(env_file)


def test_nivel_de_log_sin_distinguir_mayusculas(env_file):
    env_file.write_text(VALID_ENV + "LOG_LEVEL=debug\n", encoding="utf-8")
    assert get_settings(env_file).log_level == "DEBUG"


def test_el_entorno_tiene_prioridad_sobre_el_archivo(env_file):
    # Así en CI o en un servidor se inyectan valores sin tocar el .env.
    os.environ["POSTGRES_HOST"] = "servidor-ci"
    env_file.write_text(VALID_ENV + "POSTGRES_HOST=localhost\n", encoding="utf-8")
    assert get_settings(env_file).db_host == "servidor-ci"


def test_rutas_relativas_y_absolutas(env_file, tmp_path):
    absolute = tmp_path / "otro.csv"
    env_file.write_text(VALID_ENV + f"DATA_PATH={absolute}\nLOG_DIR=mis_logs\n", encoding="utf-8")
    settings = get_settings(env_file)
    assert settings.data_path == absolute
    assert settings.log_dir == PROJECT_ROOT / "mis_logs"


def test_la_configuracion_es_inmutable(env_file):
    settings = get_settings(env_file)
    with pytest.raises(AttributeError):
        settings.db_port = 9999
