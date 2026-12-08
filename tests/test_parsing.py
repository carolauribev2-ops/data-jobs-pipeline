"""Pruebas de la conversión de valores de texto del CSV."""

from datetime import datetime

import pytest

from data_jobs_pipeline import parsing


class TestEmptyToNone:
    def test_vacio_es_none(self):
        assert parsing.empty_to_none("") is None

    @pytest.mark.parametrize("value", ["NA", "None", "null", " "])
    def test_textos_parecidos_a_nulo_se_conservan(self, value):
        # Decidir si "NA" es un marcador corresponde a staging, no a la lectura.
        assert parsing.empty_to_none(value) == value


class TestParseBool:
    @pytest.mark.parametrize(("value", "expected"), [("True", True), ("False", False), ("", None)])
    def test_valores_validos(self, value, expected):
        assert parsing.parse_bool(value) is expected

    @pytest.mark.parametrize("value", ["true", "1", "yes", "Tal vez"])
    def test_cualquier_otro_texto_es_error(self, value):
        with pytest.raises(ValueError, match="Booleano no reconocido"):
            parsing.parse_bool(value)


class TestParsePostedDate:
    def test_formato_valido(self):
        assert parsing.parse_posted_date("2023-06-16 13:44:15") == datetime(2023, 6, 16, 13, 44, 15)

    def test_vacio(self):
        assert parsing.parse_posted_date("") is None

    @pytest.mark.parametrize("value", ["16/06/2023", "2023-06-16", "2023-13-01 00:00:00"])
    def test_formato_invalido(self, value):
        with pytest.raises(ValueError):
            parsing.parse_posted_date(value)


class TestParseSkillList:
    def test_lista_valida(self):
        assert parsing.parse_skill_list("['python', 'sql']") == ["python", "sql"]

    def test_lista_vacia_y_campo_vacio(self):
        assert parsing.parse_skill_list("[]") == []
        assert parsing.parse_skill_list("") is None

    def test_conserva_repetidos(self):
        # La deduplicación es una regla de staging; la lectura es fiel al origen.
        assert parsing.parse_skill_list("['sas', 'sas']") == ["sas", "sas"]

    def test_no_ejecuta_codigo(self):
        # literal_eval solo acepta literales: un archivo manipulado no puede ejecutar nada.
        with pytest.raises(ValueError):
            parsing.parse_skill_list("__import__('os').system('echo hackeado')")

    @pytest.mark.parametrize("value", ["{'a': ['b']}", "'python'", "['python', 3]"])
    def test_estructura_incorrecta(self, value):
        with pytest.raises(ValueError, match="lista de textos"):
            parsing.parse_skill_list(value)

    def test_sintaxis_rota(self):
        with pytest.raises(SyntaxError):
            parsing.parse_skill_list("['python', 'sql'")


class TestParseSkillsByType:
    def test_diccionario_valido(self):
        value = "{'programming': ['python', 'sas'], 'analyst_tools': ['sas']}"
        assert parsing.parse_skills_by_type(value) == {
            "programming": ["python", "sas"],
            "analyst_tools": ["sas"],
        }

    def test_vacio(self):
        assert parsing.parse_skills_by_type("") is None

    @pytest.mark.parametrize(
        ("value", "message"),
        [
            ("['python']", "diccionario"),
            ("{'programming': 'python'}", "Estructura inesperada"),
            ("{1: ['python']}", "Estructura inesperada"),
            ("{'programming': ['python', 2]}", "skills de texto"),
        ],
    )
    def test_estructura_incorrecta(self, value, message):
        with pytest.raises(ValueError, match=message):
            parsing.parse_skills_by_type(value)
