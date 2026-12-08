-- Capa staging (≈ Silver): funciones de limpieza de texto reutilizadas por todo el esquema.

CREATE SCHEMA IF NOT EXISTS staging;

-- Limpia un texto para mostrarlo:
--   1. elimina caracteres invisibles (espacios de ancho cero, marcas de dirección,
--      BOM, guion suave), que hacen que dos textos iguales a la vista sean distintos;
--   2. convierte cualquier otro espacio (tabulador, salto de línea, espacio
--      ideográfico, espacio fino...) en un espacio normal y colapsa las repeticiones;
--   3. recorta los extremos y convierte el texto vacío en NULL.
CREATE OR REPLACE FUNCTION staging.clean_text(value text)
RETURNS text
LANGUAGE sql
IMMUTABLE
PARALLEL SAFE
RETURN nullif(
    btrim(
        regexp_replace(
            regexp_replace(value, '[​-‏⁠﻿­]', '', 'g'),
            '[\s   -     　]+', ' ', 'g'
        )
    ),
    ''
);

COMMENT ON FUNCTION staging.clean_text(text) IS
    'Quita caracteres invisibles, unifica y colapsa espacios, recorta y convierte el vacío en NULL.';

-- Llave de comparación: el texto limpio en minúsculas.
-- Dos valores son "el mismo" si su llave coincide EXACTAMENTE (nunca por subcadena).
CREATE OR REPLACE FUNCTION staging.normalize_key(value text)
RETURNS text
LANGUAGE sql
IMMUTABLE
PARALLEL SAFE
RETURN lower(staging.clean_text(value));

COMMENT ON FUNCTION staging.normalize_key(text) IS
    'Texto limpio en minúsculas, usado para unificar variantes y comparar contra listas de referencia.';
