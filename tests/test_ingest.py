"""Pruebas de la lectura y conversión del CSV en la ingesta (sin base de datos)."""

from datetime import datetime

import pytest
from psycopg.types.json import Jsonb

from data_jobs_pipeline.ingest import (
    _COPY_COLUMNS,
    EXPECTED_COLUMNS,
    chunk_to_rows,
    read_csv_chunks,
)


def _row_as_dict(row: tuple) -> dict:
    return dict(zip(_COPY_COLUMNS, row, strict=True))


def test_lee_la_muestra_completa(sample_csv):
    chunks = list(read_csv_chunks(sample_csv))
    assert len(chunks) == 1
    assert len(chunks[0]) == 22
    assert list(chunks[0].columns) == EXPECTED_COLUMNS


def test_na_y_none_se_conservan_como_texto(sample_csv):
    # Con la lectura por defecto de pandas se convertirían en nulos sin avisar.
    companies = set(next(read_csv_chunks(sample_csv))["company_name"])
    assert {"NA", "None"} <= companies


def test_convierte_cada_columna_a_su_tipo(sample_chunk):
    rows = [_row_as_dict(r) for r in chunk_to_rows(sample_chunk, "muestra.csv")]
    assert rows[0]["source_row_number"] == 1
    assert rows[0]["source_file"] == "muestra.csv"

    with_skills = next(r for r in rows if r["job_skills"] is not None)
    assert isinstance(with_skills["job_work_from_home"], bool)
    assert isinstance(with_skills["job_posted_date"], datetime)
    assert isinstance(with_skills["job_skills"], list)
    assert isinstance(with_skills["job_type_skills"], Jsonb)
    assert all(len(r) == len(_COPY_COLUMNS) for r in rows)


def test_el_numero_de_fila_sigue_al_indice_del_lote(sample_chunk):
    # En lotes posteriores, el índice de pandas continúa (50000, 50001...).
    sample_chunk.index = sample_chunk.index + 50_000
    first = next(chunk_to_rows(sample_chunk, "x.csv"))
    assert first[0] == 50_001


def test_vacios_se_convierten_en_none(sample_chunk):
    rows = [_row_as_dict(r) for r in chunk_to_rows(sample_chunk, "x.csv")]
    without_skills = [r for r in rows if r["job_skills"] is None]
    assert without_skills, "la muestra incluye una oferta sin skills"
    assert all(r["job_type_skills"] is None for r in without_skills)
    assert any(r["company_name"] is None for r in rows)


def test_fila_invalida_indica_numero_de_fila(sample_chunk):
    sample_chunk.loc[4, "job_health_insurance"] = "Quizas"
    with pytest.raises(ValueError, match=r"Fila 5 del CSV no válida: Booleano no reconocido"):
        list(chunk_to_rows(sample_chunk, "x.csv"))


def test_csv_invalido_se_rechaza_antes_de_cargar(tmp_path, sample_chunk):
    bad = sample_chunk.copy()
    bad.loc[0, "job_posted_date"] = "16/06/2023"
    path = tmp_path / "malo.csv"
    bad.to_csv(path, index=False)
    with pytest.raises(ValueError, match="fila 1: job_posted_date"):
        list(read_csv_chunks(path))
