-- =============================================================================
-- Carga del modelo core desde staging.job_postings
-- =============================================================================
-- Se ejecuta justo después de schema.sql (que deja core vacío). El orden importa:
-- primero los catálogos, luego la entidad central y al final las tablas que la
-- referencian. Las llaves foráneas garantizan que no quede ninguna fila huérfana:
-- si una referencia no existe, la carga falla en lugar de perder datos.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. Catálogos
-- -----------------------------------------------------------------------------

INSERT INTO core.job_role (role_name)
SELECT DISTINCT role_name FROM staging.job_postings
WHERE role_name IS NOT NULL ORDER BY 1;

INSERT INTO core.company (company_name)
SELECT DISTINCT company_name FROM staging.job_postings
WHERE company_name IS NOT NULL ORDER BY 1;

INSERT INTO core.platform (platform_name)
SELECT DISTINCT platform_name FROM staging.job_postings
WHERE platform_name IS NOT NULL ORDER BY 1;

INSERT INTO core.country (country_name)
SELECT DISTINCT country_name FROM staging.job_postings
WHERE country_name IS NOT NULL ORDER BY 1;

INSERT INTO core.location (location_name)
SELECT DISTINCT location_name FROM staging.job_postings
WHERE location_name IS NOT NULL ORDER BY 1;

INSERT INTO core.search_location (search_location_name)
SELECT DISTINCT search_location_name FROM staging.job_postings
WHERE search_location_name IS NOT NULL ORDER BY 1;

INSERT INTO core.schedule_type (schedule_type_name)
SELECT DISTINCT unnest(schedule_types) FROM staging.job_postings ORDER BY 1;

INSERT INTO core.skill_type (skill_type_name)
SELECT DISTINCT jsonb_object_keys(skills_by_type) FROM staging.job_postings
WHERE skills_by_type IS NOT NULL ORDER BY 1;

-- Las skills salen de la lista y del diccionario: ambas fuentes deben coincidir,
-- pero la unión garantiza que ninguna quede fuera del catálogo.
INSERT INTO core.skill (skill_name)
SELECT skill_name FROM (
    SELECT unnest(skills) AS skill_name FROM staging.job_postings
    UNION
    SELECT jsonb_array_elements_text(v)
    FROM staging.job_postings, jsonb_each(skills_by_type) AS e(k, v)
) AS s
ORDER BY 1;

-- Tipo(s) de cada skill, según el diccionario de las ofertas.
INSERT INTO core.skill_skill_type (skill_id, skill_type_id)
SELECT DISTINCT sk.skill_id, st.skill_type_id
FROM staging.job_postings AS sp
CROSS JOIN LATERAL jsonb_each(sp.skills_by_type) AS e(skill_type_name, skills)
CROSS JOIN LATERAL jsonb_array_elements_text(e.skills) AS x(skill_name)
JOIN core.skill      AS sk ON sk.skill_name      = x.skill_name
JOIN core.skill_type AS st ON st.skill_type_name = e.skill_type_name;

-- -----------------------------------------------------------------------------
-- 2. Entidad central
-- -----------------------------------------------------------------------------
-- INNER JOIN en las columnas obligatorias y LEFT JOIN en las opcionales: una
-- oferta sin empresa, ubicación, país o plataforma se carga con NULL.

INSERT INTO core.job_posting (
    source_raw_id, job_title, posted_at, job_role_id, company_id, location_id,
    country_id, search_location_id, platform_id, work_from_home,
    no_degree_mention, health_insurance
)
SELECT
    sp.raw_id,
    sp.job_title,
    sp.posted_at,
    jr.job_role_id,
    co.company_id,
    lo.location_id,
    ct.country_id,
    sl.search_location_id,
    pl.platform_id,
    sp.work_from_home,
    sp.no_degree_mention,
    sp.health_insurance
FROM staging.job_postings AS sp
JOIN      core.job_role        AS jr ON jr.role_name            = sp.role_name
JOIN      core.search_location AS sl ON sl.search_location_name = sp.search_location_name
LEFT JOIN core.company         AS co ON co.company_name         = sp.company_name
LEFT JOIN core.location        AS lo ON lo.location_name        = sp.location_name
LEFT JOIN core.country         AS ct ON ct.country_name         = sp.country_name
LEFT JOIN core.platform        AS pl ON pl.platform_name        = sp.platform_name
ORDER BY sp.raw_id;

-- -----------------------------------------------------------------------------
-- 3. Tablas que dependen de la oferta
-- -----------------------------------------------------------------------------

INSERT INTO core.job_posting_salary (job_posting_id, salary_rate, salary_year_avg, salary_hour_avg)
SELECT jp.job_posting_id, sp.salary_rate, sp.salary_year_avg, sp.salary_hour_avg
FROM staging.job_postings AS sp
JOIN core.job_posting AS jp ON jp.source_raw_id = sp.raw_id
WHERE sp.salary_rate IS NOT NULL;

INSERT INTO core.job_posting_skill (job_posting_id, skill_id)
SELECT jp.job_posting_id, sk.skill_id
FROM staging.job_postings AS sp
JOIN core.job_posting AS jp ON jp.source_raw_id = sp.raw_id
CROSS JOIN LATERAL unnest(sp.skills) AS x(skill_name)
JOIN core.skill AS sk ON sk.skill_name = x.skill_name;

INSERT INTO core.job_posting_schedule_type (job_posting_id, schedule_type_id)
SELECT jp.job_posting_id, st.schedule_type_id
FROM staging.job_postings AS sp
JOIN core.job_posting AS jp ON jp.source_raw_id = sp.raw_id
CROSS JOIN LATERAL unnest(sp.schedule_types) AS x(schedule_type_name)
JOIN core.schedule_type AS st ON st.schedule_type_name = x.schedule_type_name;
