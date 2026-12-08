-- Datos de referencia de la limpieza. Cada regla está definida en UN solo lugar.

-- -----------------------------------------------------------------------------
-- Marcadores de empresa no informada
-- -----------------------------------------------------------------------------
-- Valores que no son una empresa sino la ausencia de ella (agencias que ocultan
-- al cliente, ofertas confidenciales...). Se comparan por coincidencia EXACTA de
-- la llave normalizada (minúsculas, sin espacios sobrantes): "Stealth Monitoring,
-- Inc." es una empresa real y nunca debe marcarse por contener una palabra.
-- El campo vacío llega como NULL desde raw y se trata igual que estos marcadores.
--
-- Casos ambiguos que se dejaron como empresas, por criterio conservador:
-- "stealth startup", "stealth mode...", "client of ...", "company", "confidential jobs".

DROP TABLE IF EXISTS staging.company_name_placeholder;
CREATE TABLE staging.company_name_placeholder (
    normalized_name text PRIMARY KEY
        CHECK (normalized_name = staging.normalize_key(normalized_name))
);

COMMENT ON TABLE staging.company_name_placeholder IS
    'Marcadores de empresa no informada: se convierten en company_id NULL.';

INSERT INTO staging.company_name_placeholder (normalized_name) VALUES
    ('na'),
    ('none'),
    ('unknown'),
    ('confidential'),
    ('confidential.'),
    ('confidencial'),
    ('confidenziale'),
    ('confidentiel'),
    ('confidentielle'),
    ('empresa confidencial'),
    ('empresa: (confidencial)'),
    ('company confidential'),
    ('confidential company'),
    ('confidential company name'),
    ('anonymous'),
    ('anonymous employer'),
    ('anónimo'),
    ('entreprise anonyme'),
    ('recruteur anonyme'),
    ('undisclosed'),
    ('undisclosed company'),
    ('not disclosed');

-- -----------------------------------------------------------------------------
-- Traducción de tipos de jornada
-- -----------------------------------------------------------------------------
-- Algunas ofertas llegan con la jornada en indonesio. Se traducen al valor
-- equivalente del catálogo en inglés.

DROP TABLE IF EXISTS staging.schedule_type_translation;
CREATE TABLE staging.schedule_type_translation (
    source_value    text PRIMARY KEY,
    schedule_type   text NOT NULL
);

COMMENT ON TABLE staging.schedule_type_translation IS
    'Valores de jornada en otro idioma y su equivalente estándar.';

INSERT INTO staging.schedule_type_translation (source_value, schedule_type) VALUES
    ('Pekerjaan tetap', 'Full-time'),   -- "empleo permanente"
    ('Kontraktor',      'Contractor');
