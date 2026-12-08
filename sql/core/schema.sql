-- =============================================================================
-- Capa core (≈ Gold): modelo relacional normalizado en tercera forma normal (3FN)
-- =============================================================================
-- Cada entidad tiene su propia tabla con una llave sustituta (identity) y una
-- restricción UNIQUE sobre su llave natural. Las relaciones muchos a muchos se
-- resuelven con tablas puente de llave compuesta.
--
-- El script es re-ejecutable: elimina y recrea el esquema core completo, que se
-- repuebla siempre desde staging.
-- =============================================================================

DROP SCHEMA IF EXISTS core CASCADE;
CREATE SCHEMA core;

-- -----------------------------------------------------------------------------
-- Catálogos (dimensiones de referencia)
-- -----------------------------------------------------------------------------

CREATE TABLE core.job_role (
    job_role_id       smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    role_name         text NOT NULL UNIQUE
);
COMMENT ON TABLE core.job_role IS 'Rol estandarizado del puesto (job_title_short), p. ej. Data Engineer.';

CREATE TABLE core.company (
    company_id        integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    company_name      text NOT NULL
);
-- La unicidad ignora mayúsculas: "Acme" y "ACME" son la misma empresa.
CREATE UNIQUE INDEX company_name_ci_key ON core.company (lower(company_name));
COMMENT ON TABLE core.company IS 'Empresas que publican ofertas. No incluye marcadores de empresa no informada.';

CREATE TABLE core.platform (
    platform_id       integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    platform_name     text NOT NULL UNIQUE
);
COMMENT ON TABLE core.platform IS 'Plataforma por la que se publicó la oferta (job_via sin el prefijo "via ").';

CREATE TABLE core.country (
    country_id        smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    country_name      text NOT NULL UNIQUE
);
COMMENT ON TABLE core.country IS 'País de la oferta (job_country).';

CREATE TABLE core.location (
    location_id       integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_name     text NOT NULL UNIQUE
);
COMMENT ON TABLE core.location IS
    'Ubicación tal como la muestra la oferta. No referencia a country: la misma ubicación aparece con varios países.';

CREATE TABLE core.search_location (
    search_location_id smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    search_location_name text NOT NULL UNIQUE
);
COMMENT ON TABLE core.search_location IS
    'Ubicación usada por el bot para la búsqueda. Mezcla países y estados de EE. UU., por eso no es un país.';

CREATE TABLE core.schedule_type (
    schedule_type_id  smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    schedule_type_name text NOT NULL UNIQUE
);
COMMENT ON TABLE core.schedule_type IS 'Tipo de jornada (Full-time, Part-time, Contractor...).';

CREATE TABLE core.skill (
    skill_id          smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    skill_name        text NOT NULL UNIQUE
);
COMMENT ON TABLE core.skill IS 'Habilidad técnica (python, sql, aws...).';

CREATE TABLE core.skill_type (
    skill_type_id     smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    skill_type_name   text NOT NULL UNIQUE
);
COMMENT ON TABLE core.skill_type IS 'Categoría de habilidad (programming, cloud, databases...).';

-- Una skill puede pertenecer a varios tipos (sas: analyst_tools y programming).
CREATE TABLE core.skill_skill_type (
    skill_id          smallint NOT NULL REFERENCES core.skill (skill_id),
    skill_type_id     smallint NOT NULL REFERENCES core.skill_type (skill_type_id),
    PRIMARY KEY (skill_id, skill_type_id)
);
CREATE INDEX skill_skill_type_type_idx ON core.skill_skill_type (skill_type_id);
COMMENT ON TABLE core.skill_skill_type IS
    'Relación N:M skill-tipo. El tipo es propiedad de la skill, no de la oferta.';

-- -----------------------------------------------------------------------------
-- Entidad central
-- -----------------------------------------------------------------------------

CREATE TABLE core.job_posting (
    job_posting_id     integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- Trazabilidad hacia raw.job_postings. Sin llave foránea a propósito: raw se
    -- recarga con TRUNCATE y las capas no deben bloquearse entre sí.
    source_raw_id      bigint    NOT NULL UNIQUE,
    job_title          text,
    posted_at          timestamp NOT NULL,
    job_role_id        smallint  NOT NULL REFERENCES core.job_role (job_role_id),
    -- NULL = empresa no informada (marcadores como "Confidential" o "NA").
    company_id         integer   REFERENCES core.company (company_id),
    location_id        integer   REFERENCES core.location (location_id),
    country_id         smallint  REFERENCES core.country (country_id),
    search_location_id smallint  NOT NULL REFERENCES core.search_location (search_location_id),
    platform_id        integer   REFERENCES core.platform (platform_id),
    -- Se conserva como dato de origen. En estos datos equivale a location = 'Anywhere',
    -- pero es un hallazgo, no una regla de negocio: se valida aparte.
    work_from_home     boolean   NOT NULL,
    no_degree_mention  boolean   NOT NULL,
    health_insurance   boolean   NOT NULL
);
-- Índices en las llaves foráneas: PostgreSQL no los crea solo y son la base de los joins.
CREATE INDEX job_posting_job_role_idx        ON core.job_posting (job_role_id);
CREATE INDEX job_posting_company_idx         ON core.job_posting (company_id);
CREATE INDEX job_posting_location_idx        ON core.job_posting (location_id);
CREATE INDEX job_posting_country_idx         ON core.job_posting (country_id);
CREATE INDEX job_posting_search_location_idx ON core.job_posting (search_location_id);
CREATE INDEX job_posting_platform_idx        ON core.job_posting (platform_id);
COMMENT ON TABLE core.job_posting IS 'Oferta de empleo, sin duplicados exactos.';

-- -----------------------------------------------------------------------------
-- Salario: relación 1 a 1 opcional (solo ~4 % de las ofertas lo informan)
-- -----------------------------------------------------------------------------

CREATE TABLE core.job_posting_salary (
    job_posting_id    integer PRIMARY KEY
                      REFERENCES core.job_posting (job_posting_id) ON DELETE CASCADE,
    salary_rate       text    NOT NULL
                      CHECK (salary_rate IN ('year', 'month', 'week', 'day', 'hour')),
    salary_year_avg   numeric CHECK (salary_year_avg > 0),
    salary_hour_avg   numeric CHECK (salary_hour_avg > 0),
    -- Cada promedio solo existe con su tasa correspondiente (verificado en los datos).
    CONSTRAINT salary_year_avg_matches_rate CHECK (salary_year_avg IS NULL OR salary_rate = 'year'),
    CONSTRAINT salary_hour_avg_matches_rate CHECK (salary_hour_avg IS NULL OR salary_rate = 'hour')
);
COMMENT ON TABLE core.job_posting_salary IS
    'Salario de la oferta. Tabla aparte para agrupar el concepto y evitar columnas casi siempre vacías en job_posting.';

-- -----------------------------------------------------------------------------
-- Relaciones muchos a muchos de la oferta
-- -----------------------------------------------------------------------------

CREATE TABLE core.job_posting_skill (
    job_posting_id    integer  NOT NULL REFERENCES core.job_posting (job_posting_id) ON DELETE CASCADE,
    skill_id          smallint NOT NULL REFERENCES core.skill (skill_id),
    PRIMARY KEY (job_posting_id, skill_id)
);
-- La PK sirve para "skills de una oferta"; este índice, para "ofertas que piden una skill".
CREATE INDEX job_posting_skill_skill_idx ON core.job_posting_skill (skill_id);
COMMENT ON TABLE core.job_posting_skill IS 'Relación N:M oferta-skill. Cada skill cuenta una sola vez por oferta.';

CREATE TABLE core.job_posting_schedule_type (
    job_posting_id    integer  NOT NULL REFERENCES core.job_posting (job_posting_id) ON DELETE CASCADE,
    schedule_type_id  smallint NOT NULL REFERENCES core.schedule_type (schedule_type_id),
    PRIMARY KEY (job_posting_id, schedule_type_id)
);
CREATE INDEX job_posting_schedule_type_type_idx ON core.job_posting_schedule_type (schedule_type_id);
COMMENT ON TABLE core.job_posting_schedule_type IS
    'Relación N:M oferta-tipo de jornada ("Full-time and Part-time" son dos filas).';
