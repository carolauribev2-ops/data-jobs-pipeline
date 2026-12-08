-- Capa raw (≈ Bronze): copia fiel del CSV con tipos nativos.
-- No se limpia ni se deduplica aquí: eso ocurre en staging.

CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.job_postings (
    -- El CSV no tiene llave natural: se genera una llave sustituta.
    raw_id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- Número de fila de datos en el archivo (1 = primera fila tras el encabezado),
    -- para rastrear cualquier registro hasta su origen.
    source_row_number     integer      NOT NULL,

    job_title_short       text,
    job_title             text,
    job_location          text,
    job_via               text,
    job_schedule_type     text,
    job_work_from_home    boolean,
    search_location       text,
    -- Sin zona horaria: el origen no la informa y no se debe inventar.
    job_posted_date       timestamp,
    job_no_degree_mention boolean,
    job_health_insurance  boolean,
    job_country           text,
    salary_rate           text,
    -- numeric es exacto (sin errores de redondeo de punto flotante).
    salary_year_avg       numeric,
    salary_hour_avg       numeric,
    company_name          text,
    -- Datos semiestructurados con su tipo nativo de PostgreSQL.
    job_skills            text[],
    job_type_skills       jsonb,

    -- Metadatos de auditoría de la carga.
    source_file           text         NOT NULL,
    loaded_at             timestamptz  NOT NULL DEFAULT now()
);

COMMENT ON TABLE raw.job_postings IS
    'Ofertas de empleo tal como vienen en data_jobs.csv, con listas como text[] y diccionarios como jsonb. Incluye duplicados.';
