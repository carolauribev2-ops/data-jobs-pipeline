"""Validaciones de calidad de datos con Pandera.

Dos momentos:

1. Antes de cargar (RAW_CHUNK_SCHEMA): cada lote del CSV se valida antes del
   COPY. Si un lote no cumple, la ingesta se detiene y la transacción revierte.
2. Después de cargar core (validate_core): se comprueba la calidad del modelo
   final. Hay dos niveles:
   - reglas: si fallan, el pipeline falla;
   - hallazgos observados en estos datos (no reglas de negocio): si dejan de
     cumplirse, solo se emite una advertencia.

Uso (solo la validación de core):
    python -m data_jobs_pipeline.validation
"""

import logging
import warnings

import pandas as pd
import pandera.pandas as pa
import psycopg
from pandera.errors import SchemaErrors

from data_jobs_pipeline.config import ConfigError, get_settings
from data_jobs_pipeline.db import connect
from data_jobs_pipeline.logging_setup import configure_logging

logger = logging.getLogger("data_jobs_pipeline.validation")

MAX_FAILURES_IN_LOG = 10

# -----------------------------------------------------------------------------
# 1. Validación de cada lote del CSV antes de cargarlo
# -----------------------------------------------------------------------------
# El CSV se lee todo como texto y el vacío ("") es la ausencia de dato, así que
# las reglas se expresan sobre el texto tal como llega.

_BOOL_TEXT = pa.Check.isin(["True", "False"])
_NOT_EMPTY = pa.Check.str_length(min_value=1)
_DECIMAL_OR_EMPTY = pa.Check.str_matches(r"^(\d+(\.\d+)?)?$")


def _text(*checks: pa.Check) -> pa.Column:
    return pa.Column(str, checks=list(checks), nullable=False)


RAW_CHUNK_SCHEMA = pa.DataFrameSchema(
    columns={
        "job_title_short": _text(_NOT_EMPTY),
        "job_title": _text(),
        "job_location": _text(),
        "job_via": _text(),
        "job_schedule_type": _text(),
        "job_work_from_home": _text(_BOOL_TEXT),
        "search_location": _text(_NOT_EMPTY),
        "job_posted_date": _text(pa.Check.str_matches(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")),
        "job_no_degree_mention": _text(_BOOL_TEXT),
        "job_health_insurance": _text(_BOOL_TEXT),
        "job_country": _text(),
        "salary_rate": _text(pa.Check.isin(["", "year", "month", "week", "day", "hour"])),
        "salary_year_avg": _text(_DECIMAL_OR_EMPTY),
        "salary_hour_avg": _text(_DECIMAL_OR_EMPTY),
        "company_name": _text(),
        "job_skills": _text(pa.Check.str_matches(r"^(\[.*\])?$")),
        "job_type_skills": _text(pa.Check.str_matches(r"^(\{.*\})?$")),
    },
    checks=[
        # La lista y el diccionario de skills vienen juntos o no vienen.
        pa.Check(
            lambda df: (df["job_skills"] == "") == (df["job_type_skills"] == ""),
            error="job_skills y job_type_skills deben venir ambos o ninguno",
        ),
        # Un promedio de salario solo tiene sentido si se informa la tasa.
        pa.Check(
            lambda df: (
                (df["salary_rate"] != "")
                | ((df["salary_year_avg"] == "") & (df["salary_hour_avg"] == ""))
            ),
            error="hay un promedio de salario sin salary_rate",
        ),
    ],
    strict=True,  # ninguna columna de más
    ordered=True,  # y en el orden esperado
    name="lote del CSV",
)


def validate_raw_chunk(chunk: pd.DataFrame) -> None:
    """Valida un lote del CSV. Lanza ValueError con los primeros fallos."""
    try:
        RAW_CHUNK_SCHEMA.validate(chunk, lazy=True)  # lazy: reúne todos los fallos
    except SchemaErrors as exc:
        raise ValueError(_describe_failures(exc, row_offset=1)) from exc


# -----------------------------------------------------------------------------
# 2. Validación del modelo core ya cargado
# -----------------------------------------------------------------------------


def _company_schema(placeholders: list[str]) -> pa.DataFrameSchema:
    return pa.DataFrameSchema(
        columns={
            "company_name": pa.Column(str, _NOT_EMPTY),
            "name_key": pa.Column(
                str,
                checks=pa.Check(
                    lambda s: ~s.isin(placeholders),
                    error="la empresa es un marcador de empresa no informada",
                ),
                unique=True,  # variantes de mayúsculas ya unificadas
            ),
        },
        name="core.company",
    )


JOB_POSTING_SCHEMA = pa.DataFrameSchema(
    columns={
        "job_posting_id": pa.Column(int, unique=True),
        "posted_at": pa.Column(
            "datetime64[us]",
            pa.Check.in_range(pd.Timestamp("2000-01-01"), pd.Timestamp.now()),
        ),
        "work_from_home": pa.Column(bool),
        "is_anywhere": pa.Column(bool),
    },
    checks=[
        # Hallazgo, no regla de negocio: en estos datos, remoto equivale a
        # ubicación "Anywhere". Si deja de cumplirse, se advierte sin fallar.
        pa.Check(
            lambda df: df["work_from_home"] == df["is_anywhere"],
            error="work_from_home no coincide con ubicación 'Anywhere'",
            raise_warning=True,
        ),
    ],
    name="core.job_posting",
)

SALARY_SCHEMA = pa.DataFrameSchema(
    columns={
        "salary_rate": pa.Column(str, pa.Check.isin(["year", "month", "week", "day", "hour"])),
        # Rango amplio pero acotado: detecta montos absurdos (p. ej. un cero de más).
        "salary_year_avg": pa.Column(float, pa.Check.in_range(1_000, 5_000_000), nullable=True),
        "salary_hour_avg": pa.Column(float, pa.Check.in_range(1, 2_000), nullable=True),
    },
    name="core.job_posting_salary",
)


def _read(conn: psycopg.Connection, sql: str) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql)
        columns = [col.name for col in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=columns)


def validate_core(conn: psycopg.Connection) -> None:
    """Valida core. Lanza ValueError si alguna regla falla."""
    placeholders = [
        row[0]
        for row in conn.execute(
            "SELECT normalized_name FROM staging.company_name_placeholder"
        ).fetchall()
    ]

    companies = _read(
        conn,
        "SELECT company_name, staging.normalize_key(company_name) AS name_key FROM core.company",
    )
    postings = _read(
        conn,
        """
        SELECT jp.job_posting_id, jp.posted_at, jp.work_from_home,
               coalesce(lo.location_name = 'Anywhere', false) AS is_anywhere
        FROM core.job_posting AS jp
        LEFT JOIN core.location AS lo USING (location_id)
        """,
    )
    salaries = _read(
        conn,
        """
        SELECT salary_rate, salary_year_avg::float8 AS salary_year_avg,
               salary_hour_avg::float8 AS salary_hour_avg
        FROM core.job_posting_salary
        """,
    )
    postings["posted_at"] = postings["posted_at"].astype("datetime64[us]")

    failures = []
    for schema, frame in (
        (_company_schema(placeholders), companies),
        (JOB_POSTING_SCHEMA, postings),
        (SALARY_SCHEMA, salaries),
    ):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                schema.validate(frame, lazy=True)
                logger.info("Validación de %s: OK (%d filas)", schema.name, len(frame))
            except SchemaErrors as exc:
                logger.error("Validación de %s: FALLÓ\n%s", schema.name, _describe_failures(exc))
                failures.append(schema.name)
        if caught and schema is JOB_POSTING_SCHEMA:
            mismatches = int((frame["work_from_home"] != frame["is_anywhere"]).sum())
            logger.warning(
                "Hallazgo en %s: %d ofertas con work_from_home distinto de "
                "(ubicación = 'Anywhere'). Revisar si la equivalencia sigue siendo válida.",
                schema.name,
                mismatches,
            )
        elif caught:
            logger.warning(
                "Hallazgo en %s: %d advertencias de validación", schema.name, len(caught)
            )

    if failures:
        raise ValueError(f"Validaciones de calidad fallidas: {', '.join(failures)}")


# -----------------------------------------------------------------------------


def _describe_failures(exc: SchemaErrors, row_offset: int = 0) -> str:
    """Resume los fallos de Pandera en texto legible para el log."""
    cases = exc.failure_cases
    # Una regla de DataFrame (que mira varias columnas) genera un caso por columna
    # de la fila: se agrupan en una sola línea por fila y regla.
    is_frame_check = cases["schema_context"] == "DataFrameSchema"
    cases = cases.assign(column=cases["column"].where(~is_frame_check, None))
    cases = cases.drop_duplicates(subset=["index", "check", "column"])

    lines = [f"{len(cases)} fallos de validación. Primeros {MAX_FAILURES_IN_LOG}:"]
    for case in cases.head(MAX_FAILURES_IN_LOG).itertuples():
        row = "" if pd.isna(case.index) else f"fila {int(case.index) + row_offset}: "
        if pd.isna(case.column):
            # Regla de fila (multi-columna) o de estructura (p. ej. orden de columnas).
            detail = "" if row else f": {case.failure_case!r}"
            lines.append(f"  - {row}{case.check}{detail}")
        else:
            lines.append(f"  - {row}{case.column} = {case.failure_case!r} ({case.check})")
    return "\n".join(lines)


def main() -> int:
    try:
        settings = get_settings()
    except ConfigError as exc:
        configure_logging()
        logger.error("%s", exc)
        return 1

    configure_logging(settings.log_level, settings.log_dir)
    try:
        with connect(settings) as conn:
            validate_core(conn)
    except Exception:
        logger.exception("La validación de core falló")
        return 1
    logger.info("Validación de core completada")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
