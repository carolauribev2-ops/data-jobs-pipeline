-- Ofertas limpias y estandarizadas, una fila por oferta (sin duplicados exactos).
-- Se recrea completa en cada ejecución a partir de raw.job_postings.

DROP TABLE IF EXISTS staging.job_postings;

CREATE TABLE staging.job_postings AS
WITH deduplicated AS (
    -- Duplicado exacto = las 17 columnas del CSV iguales. Se conserva la primera
    -- aparición en el archivo (menor raw_id).
    SELECT
        r.*,
        row_number() OVER (
            PARTITION BY
                job_title_short, job_title, job_location, job_via, job_schedule_type,
                job_work_from_home, search_location, job_posted_date, job_no_degree_mention,
                job_health_insurance, job_country, salary_rate, salary_year_avg,
                salary_hour_avg, company_name, job_skills, job_type_skills
            ORDER BY raw_id
        ) AS occurrence
    FROM raw.job_postings AS r
),
cleaned AS (
    SELECT
        raw_id,
        source_row_number,
        staging.clean_text(job_title)          AS job_title,
        staging.clean_text(job_title_short)    AS role_name,
        staging.clean_text(company_name)       AS company_name_original,
        staging.clean_text(job_location)       AS location_name_original,
        staging.clean_text(job_country)        AS country_name,
        staging.clean_text(search_location)    AS search_location_name,
        -- "via LinkedIn" / "melalui LinkedIn" (indonesio) -> "LinkedIn"
        staging.clean_text(
            regexp_replace(staging.clean_text(job_via), '^(via|melalui) ', '', 'i')
        )                                      AS platform_name_original,
        job_schedule_type,
        job_work_from_home                     AS work_from_home,
        job_no_degree_mention                  AS no_degree_mention,
        job_health_insurance                   AS health_insurance,
        job_posted_date                        AS posted_at,
        salary_rate,
        salary_year_avg,
        salary_hour_avg,
        job_skills,
        job_type_skills
    FROM deduplicated
    WHERE occurrence = 1
),
-- Nombre canónico de cada empresa, plataforma y ubicación: entre las variantes
-- que solo difieren en mayúsculas, la más frecuente (en empate, la primera en orden).
company_canonical AS (
    SELECT staging.normalize_key(company_name_original) AS name_key,
           mode() WITHIN GROUP (ORDER BY company_name_original) AS canonical_name
    FROM cleaned
    WHERE company_name_original IS NOT NULL
    GROUP BY 1
),
platform_canonical AS (
    SELECT staging.normalize_key(platform_name_original) AS name_key,
           mode() WITHIN GROUP (ORDER BY platform_name_original) AS canonical_name
    FROM cleaned
    WHERE platform_name_original IS NOT NULL
    GROUP BY 1
),
location_canonical AS (
    SELECT staging.normalize_key(location_name_original) AS name_key,
           mode() WITHIN GROUP (ORDER BY location_name_original) AS canonical_name
    FROM cleaned
    WHERE location_name_original IS NOT NULL
    GROUP BY 1
)
SELECT
    c.raw_id,
    c.source_row_number,
    c.job_title,
    c.role_name,
    c.company_name_original,
    -- NULL si la empresa no viene o es un marcador de empresa no informada.
    CASE WHEN p.normalized_name IS NULL THEN cc.canonical_name END AS company_name,
    lc.canonical_name                         AS location_name,
    c.country_name,
    c.search_location_name,
    pc.canonical_name                         AS platform_name,
    -- "Full-time, Part-time, and Internship" -> {Full-time, Internship, Part-time}
    ARRAY(
        SELECT DISTINCT coalesce(t.schedule_type, part)
        FROM regexp_split_to_table(c.job_schedule_type, '\s*,\s*(and\s+)?|\s+and\s+') AS part
        LEFT JOIN staging.schedule_type_translation AS t ON t.source_value = part
        ORDER BY 1
    )                                         AS schedule_types,
    c.work_from_home,
    c.no_degree_mention,
    c.health_insurance,
    c.posted_at,
    c.salary_rate,
    c.salary_year_avg,
    c.salary_hour_avg,
    -- Cada skill una sola vez (sas, mongodb, ruby y firebase venían repetidas).
    ARRAY(SELECT DISTINCT s FROM unnest(c.job_skills) AS s ORDER BY 1) AS skills,
    c.job_type_skills                         AS skills_by_type
FROM cleaned AS c
LEFT JOIN staging.company_name_placeholder AS p
       ON p.normalized_name = staging.normalize_key(c.company_name_original)
LEFT JOIN company_canonical  AS cc ON cc.name_key = staging.normalize_key(c.company_name_original)
LEFT JOIN platform_canonical AS pc ON pc.name_key = staging.normalize_key(c.platform_name_original)
LEFT JOIN location_canonical AS lc ON lc.name_key = staging.normalize_key(c.location_name_original);

ALTER TABLE staging.job_postings ADD PRIMARY KEY (raw_id);

COMMENT ON TABLE staging.job_postings IS
    'Ofertas limpias y estandarizadas, sin duplicados exactos. Fuente única para poblar core.';
