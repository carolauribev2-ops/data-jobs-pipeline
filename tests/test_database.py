"""Pruebas de integración contra PostgreSQL.

Requieren la base levantada (docker compose up -d) y el pipeline ya ejecutado.
Si no hay conexión, se omiten en lugar de fallar, para que las pruebas unitarias
puedan correr en cualquier máquina.

    pytest -m integration
"""

import psycopg
import pytest

from data_jobs_pipeline.config import ConfigError, get_settings

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def conn():
    try:
        settings = get_settings()
        connection = psycopg.connect(settings.db_conninfo, connect_timeout=3)
    except (ConfigError, psycopg.OperationalError) as exc:
        pytest.skip(f"PostgreSQL no disponible: {exc}")
    yield connection
    connection.close()


def _scalar(conn, sql: str, *params):
    return conn.execute(sql, params).fetchone()[0]


def _require(conn, table: str) -> None:
    if _scalar(conn, "SELECT to_regclass(%s)", table) is None:
        pytest.skip(f"{table} no existe: ejecuta primero el pipeline")


# ------------------------------------------------- funciones de limpieza (SQL)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Acme   Corp ", "Acme Corp"),
        ("Acme\u200b Corp", "Acme Corp"),  # espacio de ancho cero
        ("\ufeffAcme\tCorp\n", "Acme Corp"),  # BOM, tabulador y salto de línea
        ("Acme\u3000Corp", "Acme Corp"),  # espacio ideográfico
        ("Ac\u00adme", "Acme"),  # guion suave
        ("   ", None),
        ("", None),
    ],
)
def test_clean_text(conn, raw, expected):
    _require(conn, "staging.job_postings")
    assert _scalar(conn, "SELECT staging.clean_text(%s)", raw) == expected


def test_normalize_key_ignora_mayusculas_y_tildes_se_conservan(conn):
    _require(conn, "staging.job_postings")
    assert _scalar(conn, "SELECT staging.normalize_key(%s)", "  ANÓNIMO ") == "anónimo"


# ------------------------------------------------------- marcadores de empresa


def test_ningun_marcador_quedo_en_company(conn):
    _require(conn, "core.company")
    leaked = conn.execute(
        """
        SELECT c.company_name
        FROM core.company AS c
        JOIN staging.company_name_placeholder AS p
          ON p.normalized_name = staging.normalize_key(c.company_name)
        """
    ).fetchall()
    assert leaked == [], f"Marcadores presentes en core.company: {leaked}"


def test_casos_ambiguos_se_conservan_como_empresa(conn):
    _require(conn, "core.company")
    kept = {
        row[0]
        for row in conn.execute(
            """
            SELECT staging.normalize_key(company_name) FROM core.company
            WHERE staging.normalize_key(company_name) IN
                  ('stealth startup', 'company', 'confidential jobs', 'stealth monitoring')
            """
        ).fetchall()
    }
    assert kept == {"stealth startup", "company", "confidential jobs", "stealth monitoring"}


# ------------------------------------------------------- integridad del modelo


def test_sin_duplicados_exactos_en_core(conn):
    _require(conn, "core.job_posting")
    raw = _scalar(conn, "SELECT count(*) FROM raw.job_postings")
    core = _scalar(conn, "SELECT count(*) FROM core.job_posting")
    assert raw - core == 101


def test_cada_skill_una_vez_por_oferta(conn):
    _require(conn, "core.job_posting_skill")
    # La PK compuesta lo garantiza; la prueba documenta la intención.
    duplicated = _scalar(
        conn,
        """
        SELECT count(*) FROM (
            SELECT 1 FROM core.job_posting_skill
            GROUP BY job_posting_id, skill_id HAVING count(*) > 1
        ) AS t
        """,
    )
    assert duplicated == 0


def test_job_title_no_determina_job_role(conn):
    """Documenta por qué el título no se separó en su propia tabla.

    El diccionario de datos dice que job_title_short se calcula desde job_title, y
    en el CSV crudo cada título tiene un único rol. Pero al limpiar espacios y
    caracteres invisibles hay títulos idénticos con roles distintos, por ejemplo:

        "Data Engineer SR"                -> Data Engineer / Senior Data Engineer
        "Data Scientist / Data Engineer"  -> Data Engineer / Data Scientist
        "AVEVA Engineer ( Electrical & Instrument )"
                                          -> Business Analyst / Cloud Engineer

    Por tanto job_title -> job_role NO es una dependencia funcional, no hay
    dependencia transitiva en job_posting y el modelo ya está en 3FN.
    """
    _require(conn, "core.job_posting")
    counterexamples = dict(
        conn.execute(
            """
            SELECT jp.job_title, array_agg(DISTINCT r.role_name ORDER BY r.role_name)
            FROM core.job_posting AS jp
            JOIN core.job_role AS r USING (job_role_id)
            WHERE jp.job_title IS NOT NULL
            GROUP BY jp.job_title
            HAVING count(DISTINCT r.role_name) > 1
            """
        ).fetchall()
    )
    # Basta un contraejemplo para refutar la dependencia; no se fija el número exacto.
    assert counterexamples, "Ningún título tiene más de un rol: revisar la decisión de diseño"
    assert counterexamples.get("Data Engineer SR") == ["Data Engineer", "Senior Data Engineer"]


def test_skills_con_dos_tipos(conn):
    _require(conn, "core.skill_skill_type")
    multi_type = {
        row[0]
        for row in conn.execute(
            """
            SELECT s.skill_name FROM core.skill_skill_type
            JOIN core.skill AS s USING (skill_id)
            GROUP BY s.skill_name HAVING count(*) > 1
            """
        ).fetchall()
    }
    assert multi_type == {"sas", "mongodb", "ruby", "firebase"}
