"""Pruebas de los esquemas de Pandera (sin base de datos)."""

import pandas as pd
import pytest
from pandera.errors import SchemaErrors

from data_jobs_pipeline.validation import (
    JOB_POSTING_SCHEMA,
    SALARY_SCHEMA,
    _company_schema,
    validate_raw_chunk,
)

# ---------------------------------------------------------------- lote del CSV


def test_la_muestra_real_es_valida(sample_chunk):
    validate_raw_chunk(sample_chunk)


@pytest.mark.parametrize(
    ("column", "value", "expected"),
    [
        ("job_work_from_home", "Tal vez", "job_work_from_home = 'Tal vez'"),
        ("job_posted_date", "16/06/2023", "job_posted_date = '16/06/2023'"),
        ("salary_rate", "decade", "salary_rate = 'decade'"),
        ("salary_year_avg", "mucho", "salary_year_avg = 'mucho'"),
        ("job_title_short", "", "job_title_short = ''"),
        ("job_skills", "python, sql", "job_skills = 'python, sql'"),
    ],
)
def test_valores_invalidos_indican_fila_y_columna(sample_chunk, column, value, expected):
    sample_chunk.loc[2, column] = value
    with pytest.raises(ValueError, match="fila 3") as exc:
        validate_raw_chunk(sample_chunk)
    assert expected in str(exc.value)


def test_reune_todos_los_errores_del_lote(sample_chunk):
    sample_chunk.loc[0, "job_work_from_home"] = "x"
    sample_chunk.loc[1, "job_health_insurance"] = "y"
    with pytest.raises(ValueError, match="2 fallos de validación"):
        validate_raw_chunk(sample_chunk)


def test_salario_sin_tasa(sample_chunk):
    sample_chunk.loc[0, ["salary_rate", "salary_year_avg"]] = ["", "50000.0"]
    with pytest.raises(ValueError, match="promedio de salario sin salary_rate"):
        validate_raw_chunk(sample_chunk)


def test_skills_sin_diccionario(sample_chunk):
    with_skills = sample_chunk.index[sample_chunk["job_skills"] != ""][0]
    sample_chunk.loc[with_skills, "job_type_skills"] = ""
    with pytest.raises(ValueError, match="ambos o ninguno"):
        validate_raw_chunk(sample_chunk)


def test_columna_de_mas(sample_chunk):
    sample_chunk["columna_nueva"] = "x"
    with pytest.raises(ValueError):
        validate_raw_chunk(sample_chunk)


def test_columnas_en_otro_orden(sample_chunk):
    with pytest.raises(ValueError, match="column_ordered"):
        validate_raw_chunk(sample_chunk[list(reversed(sample_chunk.columns))])


# ---------------------------------------------------------------- core.company

PLACEHOLDERS = ["confidential", "na", "none"]


def _companies(*names: str) -> pd.DataFrame:
    return pd.DataFrame({"company_name": names, "name_key": [n.lower() for n in names]})


def test_empresas_reales_son_validas():
    # "Stealth Monitoring" contiene palabras de un caso ambiguo, pero es una empresa real.
    _company_schema(PLACEHOLDERS).validate(_companies("Acme", "Stealth Monitoring", "NA Holdings"))


@pytest.mark.parametrize("marker", ["Confidential", "NA", "None"])
def test_un_marcador_en_company_falla(marker):
    with pytest.raises(SchemaErrors, match="marcador de empresa no informada"):
        _company_schema(PLACEHOLDERS).validate(_companies("Acme", marker), lazy=True)


def test_variantes_de_mayusculas_duplicadas_fallan():
    frame = pd.DataFrame({"company_name": ["Acme", "ACME"], "name_key": ["acme", "acme"]})
    with pytest.raises(SchemaErrors):
        _company_schema(PLACEHOLDERS).validate(frame, lazy=True)


# ------------------------------------------------------------ core.job_posting


def _postings(work_from_home: list[bool], is_anywhere: list[bool]) -> pd.DataFrame:
    n = len(work_from_home)
    return pd.DataFrame(
        {
            "job_posting_id": range(1, n + 1),
            "posted_at": pd.Series([pd.Timestamp("2023-06-01")] * n).astype("datetime64[us]"),
            "work_from_home": work_from_home,
            "is_anywhere": is_anywhere,
        }
    )


def test_remoto_coincide_con_anywhere():
    JOB_POSTING_SCHEMA.validate(_postings([True, False], [True, False]))


def test_remoto_distinto_de_anywhere_solo_advierte():
    # Es un hallazgo de estos datos, no una regla: advierte pero no falla.
    with pytest.warns(UserWarning, match="Anywhere"):
        JOB_POSTING_SCHEMA.validate(_postings([True, True], [True, False]))


def test_fecha_futura_falla():
    frame = _postings([False], [False])
    frame["posted_at"] = pd.Series([pd.Timestamp("2999-01-01")]).astype("datetime64[us]")
    with pytest.raises(SchemaErrors):
        JOB_POSTING_SCHEMA.validate(frame, lazy=True)


# ------------------------------------------------------- core.job_posting_salary


def test_salario_absurdo_falla():
    frame = pd.DataFrame(
        {"salary_rate": ["year"], "salary_year_avg": [95_000_000.0], "salary_hour_avg": [None]}
    )
    frame["salary_hour_avg"] = frame["salary_hour_avg"].astype(float)
    with pytest.raises(SchemaErrors):
        SALARY_SCHEMA.validate(frame, lazy=True)
