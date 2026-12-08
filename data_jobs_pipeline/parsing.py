"""Conversión de los valores de texto del CSV a tipos de Python.

Son funciones puras (sin base de datos ni archivos), para poder probarlas
de forma aislada con pytest.
"""

import ast
from datetime import datetime

POSTED_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def empty_to_none(value: str) -> str | None:
    """Un campo vacío del CSV significa ausencia de dato."""
    return None if value == "" else value


def parse_bool(value: str) -> bool | None:
    """Convierte 'True'/'False' en booleano. Cualquier otro texto es un error."""
    if value == "":
        return None
    if value == "True":
        return True
    if value == "False":
        return False
    raise ValueError(f"Booleano no reconocido: {value!r}")


def parse_posted_date(value: str) -> datetime | None:
    """Valida y convierte la fecha de publicación ('AAAA-MM-DD HH:MM:SS')."""
    if value == "":
        return None
    return datetime.strptime(value, POSTED_DATE_FORMAT)


def parse_skill_list(value: str) -> list[str] | None:
    """Interpreta un literal de lista de Python, p. ej. "['python', 'sql']".

    Se usa ast.literal_eval y no eval: solo acepta literales (listas, textos,
    números...) y nunca ejecuta código, aunque el archivo venga manipulado.
    """
    if value == "":
        return None
    parsed = ast.literal_eval(value)
    if not isinstance(parsed, list) or not all(isinstance(item, str) for item in parsed):
        raise ValueError(f"Se esperaba una lista de textos: {value[:80]!r}")
    return parsed


def parse_skills_by_type(value: str) -> dict[str, list[str]] | None:
    """Interpreta un literal de diccionario, p. ej. "{'programming': ['python']}"."""
    if value == "":
        return None
    parsed = ast.literal_eval(value)
    if not isinstance(parsed, dict):
        raise ValueError(f"Se esperaba un diccionario: {value[:80]!r}")
    for skill_type, skills in parsed.items():
        if not isinstance(skill_type, str) or not isinstance(skills, list):
            raise ValueError(f"Estructura inesperada en el diccionario: {value[:80]!r}")
        if not all(isinstance(skill, str) for skill in skills):
            raise ValueError(f"Se esperaban skills de texto: {value[:80]!r}")
    return parsed
