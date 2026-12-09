# data-jobs-pipeline

[![CI](https://github.com/carolauribev2-ops/data-jobs-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/carolauribev2-ops/data-jobs-pipeline/actions/workflows/ci.yml)

Pipeline de datos que transforma `data_jobs.csv` (785.741 ofertas de empleo del sector
de datos, 231 MB) en un **modelo relacional normalizado en tercera forma normal (3FN)**
sobre PostgreSQL, pensado como fuente única de verdad para análisis posteriores.

```
CSV (785.741 filas) → raw → staging (785.640 ofertas limpias) → core 3FN (14 tablas) → validación
```

| Resultado | Valor |
|---|---|
| Ofertas en el modelo final | 785.640 (101 duplicados exactos eliminados) |
| Relaciones oferta–skill | 3.594.700 |
| Empresas | 130.338 (desde 139.984 variantes de nombre) |
| Ofertas con empresa no informada | 4.478 |
| Pruebas | 82 (68 unitarias + 14 de integración) |
| Tiempo del pipeline completo | ~5 min (Windows + Docker Desktop) |

## Inicio rápido

Requiere Docker Desktop, Python 3.12 y el archivo `data_jobs.csv` de la prueba.
Comandos para PowerShell:

```powershell
git clone https://github.com/carolauribev2-ops/data-jobs-pipeline.git
cd data-jobs-pipeline
# Copia data_jobs.csv en data\data_jobs.csv
Copy-Item .env.example .env          # luego define POSTGRES_PASSWORD en .env
docker compose up -d --wait          # espera a que PostgreSQL esté listo
py -V:3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m data_jobs_pipeline.pipeline
```

Detalles, equivalentes para Linux/macOS y solución de problemas en
[Instrucciones de ejecución](#instrucciones-de-ejecución).

## Cumplimiento de la prueba

| Punto | Requisito | Dónde se cumple |
|---|---|---|
| 3.1 | Script de Python que lee `data_jobs.csv` y lo carga en una tabla | ✅ [`ingest.py`](data_jobs_pipeline/ingest.py) → `raw.job_postings` ([Ingesta](#ingesta-capa-raw)) |
| 3.1 | PostgreSQL orquestado con Docker Compose | ✅ [`docker-compose.yml`](docker-compose.yml) (PostgreSQL 17) |
| 3.1 | `job_skills` y `job_type_skills` cargados con tipos apropiados | ✅ `text[]` y `jsonb` ([Ingesta](#ingesta-capa-raw)) |
| 3.2 | Tablas separadas por entidad, conectadas por llaves foráneas | ✅ 14 tablas en `core` ([Modelo relacional 3FN](#modelo-relacional-3fn)) |
| 3.2 | Relación muchos a muchos entre ofertas y skills | ✅ `core.job_posting_skill` ([Modelo relacional 3FN](#modelo-relacional-3fn)) |
| 3.2 | Limpieza y estandarización | ✅ [`sql/staging/`](sql/staging) ([Limpieza](#limpieza-capa-staging), [Empresa no informada](#empresa-no-informada)) |
| 3.2 | Diagrama entidad-relación o `schema.sql` con el DDL del modelo 3FN | ✅ Ambos: [diagrama](#modelo-relacional-3fn) y [`sql/core/schema.sql`](sql/core/schema.sql) |
| 4 | Repositorio Git con historial limpio y semántico | ✅ [Flujo de trabajo](#flujo-de-trabajo) |
| 4 | `requirements.txt` | ✅ [`requirements.txt`](requirements.txt) y [`requirements-dev.txt`](requirements-dev.txt) |
| 4 | Pruebas unitarias con pytest | ✅ [`tests/`](tests) ([Guía de pruebas](#guía-de-pruebas)) |
| 4 | Pruebas de calidad de datos (Pandera) antes de cargar | ✅ [`validation.py`](data_jobs_pipeline/validation.py) ([Validación de calidad](#validación-de-calidad-pandera)) |
| 4 | Sin credenciales en el código: variables de entorno (`.env`) | ✅ [`.env.example`](.env.example) ([Variables de entorno](#variables-de-entorno)) |
| 4 | Logging para seguir la ejecución del pipeline | ✅ [`logging_setup.py`](data_jobs_pipeline/logging_setup.py): consola y `logs/pipeline.log` |
| 5 | README: decisiones de diseño | ✅ [Decisiones de diseño](#decisiones-de-diseño) |
| 5 | README: instrucciones de ejecución | ✅ [Inicio rápido](#inicio-rápido) e [Instrucciones de ejecución](#instrucciones-de-ejecución) |
| 5 | README: guía de pruebas | ✅ [Guía de pruebas](#guía-de-pruebas) |
| 6.1 | CI/CD básico con GitHub Actions para linting y pruebas | ✅ [`ci.yml`](.github/workflows/ci.yml) ([Integración continua](#integración-continua-github-actions)) |
| 6.2 | Diseño conceptual del esquema en estrella: hechos, granularidad, dimensiones, medidas, *bridge table* y *junk dimension* | ✅ [Diseño conceptual del modelo analítico](#diseño-conceptual-del-modelo-analítico-olap) |

## Contenido

1. [Inicio rápido](#inicio-rápido)
2. [Cumplimiento de la prueba](#cumplimiento-de-la-prueba)
3. [Arquitectura](#arquitectura)
4. [Modelo relacional 3FN](#modelo-relacional-3fn)
5. [Decisiones de diseño](#decisiones-de-diseño)
6. [Hallazgos de calidad de datos](#hallazgos-de-calidad-de-datos)
7. [Diseño conceptual del modelo analítico (OLAP)](#diseño-conceptual-del-modelo-analítico-olap)
8. [Limitaciones conocidas y posibles mejoras](#limitaciones-conocidas-y-posibles-mejoras)
9. [Instrucciones de ejecución](#instrucciones-de-ejecución)
10. [Guía de pruebas](#guía-de-pruebas)
11. [Estructura del repositorio](#estructura-del-repositorio)
12. [Flujo de trabajo](#flujo-de-trabajo)

---

## Arquitectura

El pipeline sigue una arquitectura por capas, equivalente a la arquitectura medallón
(Bronze / Silver / Gold), con un esquema de PostgreSQL por capa:

```mermaid
flowchart LR
    CSV[data_jobs.csv] -->|"Python: lectura por lotes,<br/>validación Pandera, COPY"| RAW[(raw<br/>job_postings)]
    RAW -->|"SQL: limpieza,<br/>deduplicación, unificación"| STG[(staging<br/>job_postings)]
    STG -->|"SQL: carga con<br/>integridad referencial"| CORE[(core<br/>modelo 3FN)]
    CORE -->|"Pandera: reglas<br/>y hallazgos"| VAL{{validación<br/>de calidad}}
```

| Capa | Equivalente | Qué contiene | Cómo se construye |
|---|---|---|---|
| `raw` | Bronze | Copia fiel del CSV con tipos nativos: listas como `text[]`, diccionarios como `jsonb`. Incluye duplicados. | `data_jobs_pipeline/ingest.py` |
| `staging` | Silver | Ofertas limpias y estandarizadas, una fila por oferta, y las tablas de referencia de la limpieza. | `sql/staging/*.sql` |
| `core` | Gold | Modelo 3FN: 9 catálogos, la oferta, su salario y 3 relaciones N:M. | `sql/core/schema.sql` + `load.sql` |

Cada capa se ejecuta en **su propia transacción** y solo si la anterior terminó bien.
Si una falla, se revierte completa y las demás conservan su último estado válido.

---

## Modelo relacional 3FN

> DDL completo: [`sql/core/schema.sql`](sql/core/schema.sql)

```mermaid
erDiagram
    job_role        ||--o{ job_posting : "clasifica"
    company         |o--o{ job_posting : "publica"
    location        |o--o{ job_posting : "ubica"
    country         |o--o{ job_posting : "localiza"
    search_location ||--o{ job_posting : "origina"
    platform        |o--o{ job_posting : "difunde"

    job_posting     ||--o| job_posting_salary : "informa"
    job_posting     ||--o{ job_posting_skill : "requiere"
    skill           ||--o{ job_posting_skill : "es requerida en"
    job_posting     ||--o{ job_posting_schedule_type : "ofrece"
    schedule_type   ||--o{ job_posting_schedule_type : "aplica a"
    skill           ||--o{ skill_skill_type : "pertenece a"
    skill_type      ||--o{ skill_skill_type : "agrupa"

    job_posting {
        integer job_posting_id PK
        bigint source_raw_id UK "trazabilidad hacia raw"
        text job_title
        timestamp posted_at
        smallint job_role_id FK
        integer company_id FK "NULL = no informada"
        integer location_id FK
        smallint country_id FK
        smallint search_location_id FK
        integer platform_id FK
        boolean work_from_home
        boolean no_degree_mention
        boolean health_insurance
    }
    job_posting_salary {
        integer job_posting_id PK, FK
        text salary_rate "year, month, week, day, hour"
        numeric salary_year_avg "solo si rate = year"
        numeric salary_hour_avg "solo si rate = hour"
    }
    job_posting_skill {
        integer job_posting_id PK, FK
        smallint skill_id PK, FK
    }
    job_posting_schedule_type {
        integer job_posting_id PK, FK
        smallint schedule_type_id PK, FK
    }
    skill_skill_type {
        smallint skill_id PK, FK
        smallint skill_type_id PK, FK
    }
    job_role {
        smallint job_role_id PK
        text role_name UK
    }
    company {
        integer company_id PK
        text company_name UK "único sin distinguir mayúsculas"
    }
    location {
        integer location_id PK
        text location_name UK
    }
    country {
        smallint country_id PK
        text country_name UK
    }
    search_location {
        smallint search_location_id PK
        text search_location_name UK
    }
    platform {
        integer platform_id PK
        text platform_name UK
    }
    schedule_type {
        smallint schedule_type_id PK
        text schedule_type_name UK
    }
    skill {
        smallint skill_id PK
        text skill_name UK
    }
    skill_type {
        smallint skill_type_id PK
        text skill_type_name UK
    }
```

| Tabla | Filas | Descripción |
|---|---:|---|
| `job_posting` | 785.640 | Entidad central: una fila por oferta, sin duplicados exactos. |
| `job_posting_skill` | 3.594.700 | **N:M oferta–skill.** Cada skill cuenta una vez por oferta. |
| `job_posting_schedule_type` | 791.556 | N:M oferta–tipo de jornada ("Full-time and Part-time" son dos filas). |
| `job_posting_salary` | 33.066 | Salario, 1 a 1 opcional (solo el 4,2 % de las ofertas lo informa). |
| `company` | 130.338 | Empresas, sin marcadores de "empresa no informada". |
| `location` | 16.993 | Ubicación tal como la muestra la oferta. |
| `platform` | 7.818 | Plataforma de publicación (`job_via` sin el prefijo "via "). |
| `skill` / `skill_type` | 252 / 10 | Habilidades técnicas y sus categorías. |
| `skill_skill_type` | 256 | N:M skill–tipo (4 skills pertenecen a dos tipos). |
| `search_location` | 173 | Ubicación de búsqueda del bot (países y estados de EE. UU.). |
| `country` | 160 | País de la oferta. |
| `job_role` / `schedule_type` | 10 / 7 | Rol estandarizado y tipo de jornada. |

### Por qué el modelo está en 3FN

- **1FN, valores atómicos.** `job_skills` (lista), `job_type_skills` (diccionario) y
  `job_schedule_type` ("Full-time, Part-time, and Internship") se descomponen en tablas
  puente con una fila por valor. Ninguna columna guarda listas.
- **2FN, sin dependencias parciales.** Las tablas con llave compuesta (`job_posting_skill`,
  `job_posting_schedule_type`, `skill_skill_type`) solo contienen la llave. El resto
  de tablas tiene una llave simple.
- **3FN, sin dependencias transitivas.** Cada atributo descriptivo vive en la tabla de su
  entidad: el nombre de la empresa en `company`, no en `job_posting`. La oferta solo
  guarda las llaves foráneas y sus propios atributos.

#### Por qué `job_title` no tiene tabla propia

`job_posting` guarda el título (`job_title`) y el rol (`job_role_id`). Si el título
determinara el rol, existiría la dependencia transitiva
`job_posting_id → job_title → job_role_id` y habría que separar el título en su propia
tabla. **Se evaluó y se descartó con evidencia:**

- El diccionario de datos dice que `job_title_short` se calcula desde `job_title`, y en
  el CSV crudo cada uno de los 234.673 títulos tiene un único rol.
- Pero al limpiar espacios y caracteres invisibles, **29 títulos quedan con dos roles**
  (1.870 ofertas, de las cuales 40 tienen el rol minoritario). Por ejemplo,
  `Data Engineer SR` aparece como *Data Engineer* y como *Senior Data Engineer*, y la
  única diferencia en el origen era un espacio doble. El cálculo del origen tiene ruido
  o usa algo más que el texto.
- Por eso `job_title → job_role` **no es una dependencia funcional**, no hay dependencia
  transitiva y `job_posting` ya está en 3FN. Separar el título no tendría sustento.
  La prueba `test_job_title_no_determina_job_role` deja documentados los contraejemplos.

---

## Decisiones de diseño

### Herramientas

| Herramienta | Por qué |
|---|---|
| **PostgreSQL 17 con Docker Compose** | Lo pide la prueba y es apropiado: tipos nativos para listas (`text[]`) y documentos (`jsonb`), `COPY` para carga masiva e integridad referencial real. Docker hace el entorno reproducible con un comando. |
| **Python solo para la ingesta** | Leer el CSV, interpretar literales de Python y validar antes de cargar es trabajo de un lenguaje de programación. |
| **SQL puro para transformar** | La limpieza y la carga de 785.000 filas ocurren donde están los datos, sin sacarlos de la base. Cada regla se puede leer en un solo archivo. |
| **Sin dbt** | Con tres capas y un flujo lineal, dbt aportaría un framework más que explicar sin resolver un problema que este proyecto tenga. Los scripts SQL numerados y un script de Python de 60 líneas que los ejecuta en orden cumplen el mismo papel. Si el modelo creciera a decenas de tablas con dependencias cruzadas, dbt sería la siguiente evolución natural. |
| **pandas + psycopg 3** | pandas lee por lotes y alimenta a Pandera; psycopg 3 ofrece `COPY` desde Python. |
| **Pandera** | Valida DataFrames con esquemas declarativos, antes de cargar y sobre el modelo final. |
| **pytest + logging** | Pruebas automatizadas y trazabilidad de cada ejecución en consola y en `logs/pipeline.log`. |
| **ruff + GitHub Actions** | ruff revisa y formatea el código; GitHub Actions ejecuta el lint, las pruebas y el pipeline completo en cada Pull Request. |

### Ingesta (capa raw)

- **Todo se lee como texto y solo el campo vacío es nulo** (`dtype=str`,
  `keep_default_na=False`). Con la lectura por defecto, pandas convierte en nulos valores
  como `NA` o `None` sin avisar. Raw guarda el dato tal como llegó; su interpretación es
  una decisión de staging.
- **`ast.literal_eval`, nunca `eval`.** `job_skills` y `job_type_skills` vienen como
  literales de Python, no como JSON. `literal_eval` solo acepta literales y nunca ejecuta
  código, aunque el archivo venga manipulado. Además se valida la estructura: lista de
  textos y diccionario de listas de textos.
- **Validación antes de cargar.** Cada lote de 50.000 filas pasa por un esquema de Pandera
  antes del `COPY`: columnas exactas y en orden, booleanos, formato de fecha, tasa y
  montos de salario.
- **`COPY` en una sola transacción.** Es la carga masiva nativa de PostgreSQL. Como
  `TRUNCATE` y `COPY` van en la misma transacción, la carga es atómica (si falla una
  fila, la tabla conserva la carga anterior) e idempotente (ejecutarla dos veces da el
  mismo resultado).
- **Trazabilidad.** Cada fila guarda `source_row_number`, `source_file` y `loaded_at`, y
  al final se concilia el número de filas leídas con el de la tabla.

### Limpieza (capa staging)

- **Duplicados exactos:** cuando las 17 columnas del CSV son iguales, se conserva la
  primera aparición y se eliminan las demás (101 filas). No se deduplica por un
  subconjunto de columnas: sin llave natural, eso podría fusionar ofertas distintas.
- **Limpieza de texto (`staging.clean_text`):** elimina caracteres invisibles (espacios de
  ancho cero, BOM, marcas de dirección, guion suave), unifica cualquier espacio en uno
  normal, colapsa repeticiones y recorta. Sin esto, dos empresas iguales a la vista serían
  distintas en la base.
- **Unificación de variantes:** empresas, ubicaciones y plataformas que solo difieren en
  mayúsculas, espacios o caracteres invisibles se unifican por una llave normalizada
  (`staging.normalize_key`). Se conserva como nombre la variante más frecuente.
- **Plataformas:** se quita el prefijo `via ` o `melalui ` ("via" en indonesio). Solo se
  quita el primero: `via Via - Talentify` queda como `Via - Talentify`.
- **Jornadas:** se dividen los valores combinados y se traducen los que llegan en
  indonesio (`Pekerjaan tetap` → `Full-time`, `Kontraktor` → `Contractor`), con la
  traducción definida en una tabla de referencia.
- **Skills:** cada skill se cuenta una vez por oferta. `sas`, `mongodb`, `ruby` y
  `firebase` aparecían repetidas porque pertenecen a dos tipos.
- **Auditable:** staging conserva `company_name_original` y el log registra cuántas filas
  afectó cada regla.

### Empresa no informada

Algunos valores de `company_name` no son empresas sino la **ausencia de una**. Por ejemplo,
"NA" llega sobre todo vía Adecco y Spring Professional (agencias que ocultan al cliente)
y "None" vía Jooble, BeBee y LinkedIn en países sin relación entre sí. Estos marcadores
se convierten en `company_id = NULL`:

- **Lista explícita, en un solo lugar:** la tabla de referencia
  [`staging.company_name_placeholder`](sql/staging/02_reference_data.sql), con 22 valores
  (`na`, `none`, `unknown`, `confidential`, `confidenziale`, `anonymous`, `undisclosed`…)
  más el campo vacío. Un `CHECK` exige guardar cada valor ya normalizado.
- **Coincidencia exacta del valor normalizado** (minúsculas, sin espacios sobrantes),
  **nunca por subcadena**: `Stealth Monitoring, Inc.` es una empresa real y una regla
  basada en "contiene" la marcaría mal.
- **Afecta 4.478 ofertas.** El log detalla las filas de cada marcador.
- **Validado:** Pandera y una prueba de integración comprueban que ningún marcador quedó
  en `core.company`.
- **Casos ambiguos conservados como empresa**, por criterio conservador: `stealth startup`,
  `stealth mode…`, `client of …`, `company` y `confidential jobs`. Pueden ser marcadores,
  pero también nombres reales, y convertirlos en nulo sería perder información sin
  evidencia suficiente.

### Remoto (`work_from_home`)

En estos datos, `work_from_home = true` coincide exactamente con la ubicación "Anywhere"
(69.537 ofertas). En 3FN estricta, eso haría a `work_from_home` dependiente de la
ubicación. Sin embargo, **la equivalencia es un hallazgo de estos datos, no una regla de
negocio**: nada garantiza que una oferta remota no pueda indicar una ciudad. Por eso
`work_from_home` **se conserva en `job_posting`** como dato de origen, y una validación
comprueba la coincidencia: si deja de cumplirse, el pipeline **advierte sin fallar**.

### Salario en tabla aparte

`job_posting_salary` es una relación 1 a 1 opcional. Es una **decisión de diseño, no un
requisito de la 3FN**: tres columnas que permitan nulos en `job_posting` también
cumplirían 3FN. Se eligió la tabla aparte para agrupar el concepto de salario y evitar
columnas vacías en el 95,8 % de las ofertas. Las restricciones `CHECK` garantizan que cada
promedio aparezca solo con su tasa (`salary_year_avg` solo si la tasa es `year`), tal como
ocurre en los datos.

### Ubicación, país y ubicación de búsqueda

- **`location` no referencia a `country`:** la misma ubicación aparece con varios países
  ("Anywhere" con 155), así que el país no depende de la ubicación y se guarda en
  la oferta.
- **`search_location` es una tabla propia y no se trata como país:** mezcla países con
  estados de EE. UU. ("California, United States") e incluye 9 países que nunca aparecen
  como `job_country`.

### Otras decisiones del modelo

- **Llaves sustitutas** (`GENERATED ALWAYS AS IDENTITY`) más `UNIQUE` sobre la llave
  natural: joins con enteros pequeños y sin catálogos duplicados.
- **Skill–tipo N:M:** el tipo es propiedad de la skill, no de la oferta. `sas` es siempre
  `analyst_tools` y `programming` a la vez.
- **`salary_rate` es texto con `CHECK`, no un catálogo:** es un dominio cerrado de 5
  valores (`year`, `month`, `week`, `day`, `hour`) sin atributos propios. Una tabla
  `salary_rate` solo tendría un id y el mismo texto. El `CHECK` garantiza la misma
  integridad (ningún valor fuera del dominio) sin agregar un join. Si la tasa necesitara
  atributos (p. ej., un factor para anualizar el salario), pasaría a ser un catálogo.
- **Índices en todas las llaves foráneas** (PostgreSQL no los crea solo) y un índice
  `(skill_id)` en `job_posting_skill` para la consulta "¿qué ofertas piden Python?".
- **`source_raw_id` sin llave foránea hacia raw:** mantiene la trazabilidad sin impedir
  que raw se recargue con `TRUNCATE`.
- **Carga completa, no incremental:** core se reconstruye en cada ejecución (~1,5–3 min).
  El resultado siempre es consistente con staging y no requiere una llave natural, que
  este CSV no tiene. Con una llave natural o un hash por fila, se podría pasar a una carga
  incremental.
- **Conciliación core–staging:** al terminar se comparan ofertas, salarios, relaciones
  oferta–skill, oferta–jornada y ofertas sin empresa. Si algo no cuadra, la carga se
  revierte.

### Validación de calidad (Pandera)

| Momento | Qué se valida | Si falla |
|---|---|---|
| Antes de cargar cada lote | Columnas exactas y en orden; booleanos; formato de fecha; tasa y montos de salario; listas y diccionarios; skills y diccionario juntos; no hay monto sin tasa | La ingesta se detiene y revierte |
| Sobre `core` (regla) | Ningún marcador en `company`; empresas únicas sin distinguir mayúsculas; fechas y salarios en rangos plausibles | El pipeline falla |
| Sobre `core` (hallazgo) | `work_from_home` = ubicación "Anywhere" | Solo advierte |

---

## Hallazgos de calidad de datos

Problemas detectados en el origen que **se documentan pero no se corrigen**, porque
corregirlos exigiría inventar información:

| Hallazgo | Detalle |
|---|---|
| **País "Sudan" en ofertas de EE. UU.** | 21.780 ofertas tienen `job_country` y `search_location` = "Sudan"; al menos 16.916 tienen una ubicación de EE. UU. ("Dallas, TX", "United States"). El país parece copiado de la búsqueda del bot. |
| **Salario casi siempre ausente** | Solo el 4,2 % de las ofertas informa salario. Las tasas `month`, `week` y `day` (401 ofertas) no traen ningún monto. |
| **`search_location` ≠ `job_country`** | Difieren en 206.336 ofertas: la búsqueda del bot no determina el país de la oferta. |
| **Ubicaciones agregadas** | 1.082 ubicaciones terminan en "(+N others)", tal como las muestra la oferta. |
| **Datos opcionales ausentes** | 116.986 ofertas sin skills, 12.665 sin jornada, 1.045 sin ubicación, 49 sin país y 8 sin plataforma. Se cargan con `NULL` o sin filas en la tabla puente, nunca se descartan. |

---

## Diseño conceptual del modelo analítico (OLAP)

> Diseño propuesto, **no implementado** (punto 6.2 del enunciado). Describe cómo
> derivar del modelo 3FN un esquema en estrella para un dashboard de BI.

El modelo 3FN evita redundancias y protege la integridad, pero para analizar obliga a
encadenar muchos joins. Un esquema en estrella organiza los mismos datos alrededor de
una tabla de hechos con dimensiones desnormalizadas, pensadas para filtrar y agrupar.

```mermaid
erDiagram
    dim_date            ||--o{ fact_job_posting : "fecha de publicación"
    dim_company         ||--o{ fact_job_posting : "empresa"
    dim_location        ||--o{ fact_job_posting : "ubicación"
    dim_country         ||--o{ fact_job_posting : "país"
    dim_role            ||--o{ fact_job_posting : "rol"
    dim_platform        ||--o{ fact_job_posting : "plataforma"
    dim_search_location ||--o{ fact_job_posting : "búsqueda"
    dim_posting_flags   ||--o{ fact_job_posting : "flags (junk)"
    dim_schedule        ||--o{ fact_job_posting : "jornada"
    dim_skill_group     ||--o{ fact_job_posting : "grupo de skills"
    dim_skill_group     ||--o{ bridge_skill_group : "contiene"
    dim_skill           ||--o{ bridge_skill_group : "pertenece a"

    fact_job_posting {
        int date_key FK
        int company_key FK
        int location_key FK
        int country_key FK
        int role_key FK
        int platform_key FK
        int search_location_key FK
        int posting_flags_key FK
        int schedule_key FK
        int skill_group_key FK
        int job_posting_id "dimensión degenerada"
        text job_title "dimensión degenerada"
        text salary_rate "dimensión degenerada"
        int job_posting_count "medida: siempre 1"
        numeric salary_year_avg "medida"
        numeric salary_hour_avg "medida"
        int skill_count "medida"
    }
    dim_date {
        int date_key PK "AAAAMMDD"
        date full_date
        int year
        int quarter
        int month
        text month_name
        int iso_week
        text day_of_week
        boolean is_weekend
    }
    dim_company {
        int company_key PK "-1 = No informada"
        text company_name
    }
    dim_role {
        int role_key PK
        text role_name
        text role_family "Data Engineer, Data Analyst..."
        boolean is_senior
    }
    dim_posting_flags {
        int posting_flags_key PK "8 filas"
        boolean work_from_home
        boolean no_degree_mention
        boolean health_insurance
        text work_mode_label "Remoto / Presencial"
    }
    dim_schedule {
        int schedule_key PK "39 combinaciones + No informada"
        text schedule_combination "Full-time, Part-time"
        boolean is_full_time
        boolean is_part_time
        boolean is_contractor
        boolean is_internship
    }
    dim_skill_group {
        int skill_group_key PK
        int skill_count
    }
    bridge_skill_group {
        int skill_group_key PK, FK
        int skill_key PK, FK
        numeric weighting_factor "1 / skills del grupo"
    }
    dim_skill {
        int skill_key PK
        text skill_name
        text skill_types "p. ej. analyst_tools, programming"
    }
```

### Tabla de hechos: `fact_job_posting`

- **Granularidad: una fila por oferta** (785.640 filas). Es el nivel más fino que tiene
  el origen y responde la mayoría de las preguntas de un dashboard de mercado laboral:
  cuántas ofertas, de qué rol, dónde, cuándo, con qué salario y qué skills piden.
- **Dimensiones degeneradas:** `job_posting_id` (trazabilidad hacia core), `job_title`
  (233.934 valores tras la limpieza, casi uno por oferta: una dimensión propia no
  aportaría nada) y
  `salary_rate`.

### Medidas

| Medida | Tipo | Cómo se agrega |
|---|---|---|
| `job_posting_count` | Aditiva (siempre 1) | `SUM`: número de ofertas por cualquier combinación de dimensiones |
| `salary_year_avg` | No aditiva, nula en el 95,8 % | `AVG` o percentiles, solo sobre ofertas con salario; nunca `SUM` |
| `salary_hour_avg` | No aditiva | Igual que la anterior; no se mezcla con la anual sin convertir unidades |
| `skill_count` | Aditiva | `SUM` o `AVG`: skills pedidas por oferta. La media es **4,58 sobre todas las ofertas** y **5,38 sobre las 668.654 que informan skills**; el `AVG` debe filtrar por `skill_count > 0` si la pregunta es "cuántas skills pide una oferta que sí las especifica" |

### Dimensiones

| Dimensión | Origen en core | Notas |
|---|---|---|
| `dim_date` | `job_posting.posted_at` | Calendario de 2023 con año, trimestre, mes, semana ISO y fin de semana. La hora no se necesita para el dashboard. |
| `dim_company` | `company` | Incluye un miembro **"No informada"** (`company_key = -1`) para los `company_id` NULL, así las 4.478 ofertas aparecen en los filtros en lugar de desaparecer en un join. |
| `dim_location` | `location` | Miembro "Desconocida" para las 1.045 ofertas sin ubicación. |
| `dim_country` | `country` | Miembro "Desconocido" para las 49 ofertas sin país. Admite enriquecerse con región o continente. |
| `dim_role` | `job_role` | Se agregan atributos derivados para filtrar: familia de rol (`Senior Data Engineer` → `Data Engineer`) y si es senior. |
| `dim_platform` | `platform` | Miembro "Desconocida" para las 8 ofertas sin plataforma. |
| `dim_search_location` | `search_location` | Se conserva aparte de `dim_country` porque mezcla países y estados. |
| `dim_schedule` | `job_posting_schedule_type` | Una fila por combinación de jornadas (ver el reto 3) más un miembro **"No informada"** para las 12.665 ofertas sin jornada. |

Usar miembros "No informada" o "Desconocida" en lugar de llaves nulas es una práctica
estándar en modelos dimensionales: ninguna fila del hecho se pierde en un `INNER JOIN` y
el usuario de BI puede filtrar explícitamente por "no informado".

### Retos de diseño

**1. Skills: relación muchos a muchos con *bridge table***

Una oferta pide varias skills, así que no cabe una llave de skill en el hecho. Se
resuelve con un **grupo de skills**:

- `dim_skill_group` representa cada combinación distinta de skills (152.698 grupos para
  785.640 ofertas; las ofertas con las mismas skills comparten grupo). Las 116.986
  ofertas sin skills apuntan a un grupo "Sin skills".
- `bridge_skill_group` une cada grupo con sus skills e incluye un **factor de
  ponderación** = 1 / número de skills del grupo.
- **Sin ponderar**, contar ofertas por skill responde "¿cuántas ofertas piden Python?".
  Una oferta con 5 skills suma una vez en cada una, y eso es lo que se quiere.
- **Ponderando**, las medidas aditivas se reparten entre las skills: si una oferta pide
  5 skills, cada una recibe 0,2. Así, al sumar todas las skills, el total sigue siendo el
  número real de ofertas y no se **sobrecuenta**. Es útil para gráficos de participación
  (porcentaje del total).
- `dim_skill.skill_types` concatena los tipos de cada skill (`sas` → `analyst_tools,
  programming`). Para analizar por tipo de skill se podría agregar un segundo puente
  skill–tipo.

**2. Flags booleanos: *junk dimension***

`work_from_home`, `no_degree_mention` y `health_insurance` tienen muy baja cardinalidad y
ningún atributo propio. Crear tres dimensiones de dos filas llenaría el hecho de llaves,
y dejarlos en el hecho mezclaría atributos descriptivos con medidas. Se agrupan en
**`dim_posting_flags`**, con las **8 combinaciones posibles** precalculadas y etiquetas
legibles para el dashboard ("Remoto" / "Presencial", "Menciona seguro de salud"…).

**3. Jornada multivalor**

Una oferta puede tener varias jornadas ("Full-time, Part-time"). Hay dos opciones:

- **Bridge table**, como en las skills: es exacta, pero agrega complejidad y riesgo de
  sobrecontar.
- **Atributo de una dimensión de combinaciones (elegida):** `dim_schedule` tiene una fila
  por combinación existente (solo **39**, frente a los 152.698 grupos de skills) más el
  miembro **"No informada"** para las 12.665 ofertas sin jornada (con todos sus flags en
  `false`). Cada fila guarda el texto de la combinación y un flag por tipo
  (`is_full_time`, `is_part_time`…). Filtrar "ofertas que incluyen Part-time" es un
  `WHERE is_part_time` sin riesgo de sobrecontar. Con tan pocas combinaciones, un puente
  no se justifica.

---

## Limitaciones conocidas y posibles mejoras

### Del pipeline

| Limitación actual | Posible mejora |
|---|---|
| **Recarga completa** de las tres capas en cada ejecución (~5 min). Es suficiente para este volumen, pero escala mal si el archivo crece o llega con frecuencia. | **Carga incremental con un hash por fila:** calcular un hash de las 17 columnas como llave técnica, cargar solo los hashes nuevos y hacer `MERGE` en core. Reemplaza la llave natural que el CSV no tiene. |
| Las transformaciones son **scripts SQL numerados** ejecutados por Python. | **dbt** si el modelo crece a decenas de tablas con dependencias cruzadas: linaje automático, pruebas declarativas (`dbt test`) y documentación generada. |
| **Sin orquestador:** `pipeline.py` ejecuta las capas en orden, pero no ofrece programación horaria, reintentos ni historial de ejecuciones. | **Prefect o Airflow:** cada capa como tarea, reintentos, alertas y ejecuciones programadas. Las funciones actuales (`load_raw`, `run_staging`, `run_core`, `validate_core`) ya están separadas para envolverlas como tareas. |
| Dependencias con **`venv` + `requirements.txt`** con versiones fijadas, pero sin archivo de bloqueo de las dependencias indirectas. | **uv:** instalación mucho más rápida y un `uv.lock` que fija todo el árbol de dependencias. Puede seguir exportando `requirements.txt`. |
| **Las pruebas de integración no corren en CI:** necesitan el CSV completo (231 MB), que no está en el repositorio. El CI ejecuta el pipeline sobre la muestra de 22 filas. | Guardar el CSV en un almacenamiento externo (un bucket o un *release* del repositorio) y descargarlo en el workflow para ejecutar también las 14 pruebas de integración. |
| La validación de `core` **carga en memoria** las tablas que valida (785.640 ofertas, unos segundos). | Con volúmenes mucho mayores, validar por muestras o empujar las reglas a SQL (o usar el backend de Pandera para bases de datos). |

### De los datos

| Limitación actual | Posible mejora |
|---|---|
| **País "Sudan" mal asignado:** 21.780 ofertas tienen "Sudan" como país, y al menos 16.916 tienen una ubicación de EE. UU. Se documenta pero no se corrige. | Reasignar el país con una regla explícita y auditable (p. ej., ubicaciones con código de estado de EE. UU. → "United States"), validada con el responsable de los datos antes de aplicarla. |
| **Casos ambiguos de empresa** (`stealth startup`, `stealth mode…`, `client of …`, `company`, `confidential jobs`) se conservan como empresas por criterio conservador. | Revisarlos con alguien del negocio y, si corresponde, agregarlos a la tabla de marcadores; el pipeline los tomaría sin cambiar código. |
| **Ubicaciones agregadas "(+N others)"** (1.082 ubicaciones) se guardan tal como las muestra la oferta. | Separar la ubicación principal del número de ubicaciones adicionales en dos atributos. |
| **Ruido en el rol del origen:** 29 títulos idénticos tras la limpieza tienen dos roles distintos (ver [por qué `job_title` no tiene tabla propia](#por-qué-job_title-no-tiene-tabla-propia)). | Reportarlo al proveedor de los datos; mientras tanto, el rol se conserva tal como llega. |

---

## Instrucciones de ejecución

### Requisitos

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (o Docker Engine con Compose)
- Python 3.12
- Git
- El archivo `data_jobs.csv` de la prueba (ver [`data/README.md`](data/README.md))

### Pasos

Los comandos son para PowerShell (Windows). Al final de cada paso se indica el
equivalente para Linux o macOS cuando cambia.

**1. Clonar el repositorio**

```powershell
git clone https://github.com/carolauribev2-ops/data-jobs-pipeline.git
cd data-jobs-pipeline
```

**2. Copiar el CSV** en `data/data_jobs.csv`. El archivo no se versiona por su tamaño;
`data/README.md` explica cómo verificar su integridad con SHA-256.

**3. Configurar las variables de entorno**

```powershell
Copy-Item .env.example .env      # Linux/macOS: cp .env.example .env
```

Edita `.env` y define `POSTGRES_PASSWORD`. Las credenciales nunca se escriben en el
código: se leen del entorno.

**4. Levantar PostgreSQL**

```powershell
docker compose up -d --wait
docker compose ps                # STATUS debe decir (healthy)
```

`--wait` no devuelve el control hasta que el healthcheck (`pg_isready`) confirma que
PostgreSQL acepta conexiones, así el pipeline nunca arranca antes de que la base esté
lista.

**5. Crear el entorno virtual e instalar dependencias**

```powershell
py -V:3.12 -m venv .venv         # Linux/macOS: python3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1     # Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

> **Si PowerShell bloquea `Activate.ps1`** con un error de "la ejecución de scripts está
> deshabilitada", permítela solo para la sesión actual y vuelve a activar:
>
> ```powershell
> Set-ExecutionPolicy -Scope Process RemoteSigned
> .\.venv\Scripts\Activate.ps1
> ```
>
> `-Scope Process` no cambia la configuración del equipo: el permiso desaparece al
> cerrar la terminal.

`requirements.txt` contiene solo lo necesario para ejecutar el pipeline;
`requirements-dev.txt` agrega pytest y ruff.

**6. Ejecutar el pipeline completo**

```powershell
python -m data_jobs_pipeline.pipeline
```

Ejecuta raw → staging → core → validación y termina con `Pipeline completado`. El log
queda también en `logs/pipeline.log`.

### Ejecutar una capa por separado

| Comando | Qué hace |
|---|---|
| `python -m data_jobs_pipeline.ingest` | Carga el CSV en `raw` |
| `python -m data_jobs_pipeline.staging` | Reconstruye `staging` desde `raw` |
| `python -m data_jobs_pipeline.core` | Reconstruye `core` desde `staging` |
| `python -m data_jobs_pipeline.validation` | Valida `core` |

### Variables de entorno

| Variable | Obligatoria | Por defecto | Uso |
|---|---|---|---|
| `POSTGRES_USER` | Sí | — | Usuario de la base |
| `POSTGRES_PASSWORD` | Sí | — | Clave de la base |
| `POSTGRES_DB` | Sí | — | Nombre de la base |
| `POSTGRES_HOST` | No | `localhost` | Host de PostgreSQL |
| `POSTGRES_PORT` | No | `5432` | Puerto (cámbialo si el 5432 está ocupado) |
| `DATA_PATH` | No | `data/data_jobs.csv` | Ruta del CSV |
| `LOG_DIR` | No | `logs` | Carpeta del archivo de log |
| `LOG_LEVEL` | No | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` o `CRITICAL` |

### Consultar el modelo

```powershell
docker exec -it data_jobs_postgres psql -U data_jobs -d data_jobs
```

```sql
-- Skills más pedidas para Data Engineer
SELECT s.skill_name, count(*) AS ofertas
FROM core.job_posting AS jp
JOIN core.job_role AS r USING (job_role_id)
JOIN core.job_posting_skill AS js USING (job_posting_id)
JOIN core.skill AS s USING (skill_id)
WHERE r.role_name = 'Data Engineer'
GROUP BY s.skill_name
ORDER BY ofertas DESC
LIMIT 5;
-- sql 113.118 · python 108.013 · aws 62.046 · azure 60.673 · spark 53.654
```

Para empezar de cero: `docker compose down -v` borra el contenedor **y los datos**.

### Solución de problemas

**Docker no está arrancado**

```
failed to connect to the docker API ...
```

El comando `docker` no encuentra el motor. Abre **Docker Desktop**, espera a que abajo
a la izquierda diga **Engine running** y repite el comando. Para que no vuelva a pasar,
activa en Docker Desktop *Settings → General → Start Docker Desktop when you sign in*.

**El puerto 5432 está ocupado**

```
Bind for 127.0.0.1:5432 failed: port is already allocated
```

Otro PostgreSQL usa ese puerto. Compruébalo con `netstat -ano | findstr :5432`, define
otro puerto en `.env` (por ejemplo `POSTGRES_PORT=5433`) y vuelve a ejecutar
`docker compose up -d --wait`. Docker Compose y el pipeline leen la misma variable, así
que no hay que cambiar nada más.

**PowerShell bloquea `Activate.ps1`**

```
... no se puede cargar porque la ejecución de scripts está deshabilitada en este sistema
```

Permite la ejecución solo para la sesión actual y vuelve a activar el entorno:

```powershell
Set-ExecutionPolicy -Scope Process RemoteSigned
.\.venv\Scripts\Activate.ps1
```

**Las dependencias se instalan en otro Python**

Si la línea de comandos no empieza con `(.venv)`, el entorno virtual no está activo y
`pip` instala en el Python global. Activa el entorno e instala siempre con
`python -m pip`, que usa el mismo Python que ejecutará el pipeline. `python --version`
debe mostrar 3.12.

**`password authentication failed` después de cambiar la clave en `.env`**

PostgreSQL fija la clave solo la primera vez que crea el volumen de datos. Para aplicar
una clave nueva hay que recrearlo con `docker compose down -v` y
`docker compose up -d --wait` (esto **borra los datos**; luego vuelve a ejecutar el
pipeline).

---

## Guía de pruebas

Las pruebas necesitan pytest, que está en `requirements-dev.txt` (junto con ruff). Si instalaste con el
[Inicio rápido](#inicio-rápido) (solo `requirements.txt`), instálalo primero con el
entorno virtual activo:

```powershell
python -m pip install -r requirements-dev.txt
```

Luego:

```powershell
python -m pytest                          # todas las pruebas (82)
python -m pytest -m "not integration"     # solo unitarias (68), sin base de datos
python -m pytest -m integration           # solo integración (14)
```

Las pruebas de integración requieren PostgreSQL levantado y el pipeline ya ejecutado.
**Si no hay conexión, se omiten automáticamente en lugar de fallar** y el resumen de
pytest las muestra como omitidas:

```
68 passed, 14 skipped
```

**"Skipped" no significa que pasaron:** significa que no se ejecutaron. Para validar
el modelo cargado, el resultado debe ser `82 passed`. La opción `-ra` (activada en
`pytest.ini`) muestra al final el motivo de cada prueba omitida.

| Archivo | Tipo | Qué prueba |
|---|---|---|
| `test_parsing.py` | Unitaria | Booleanos estrictos, fechas, listas y diccionarios válidos y rotos, y que `literal_eval` no ejecuta código |
| `test_validation.py` | Unitaria | Cada regla de Pandera rechaza su caso e indica fila y columna; un marcador en `company` falla; "remoto ≠ Anywhere" solo advierte |
| `test_config.py` | Unitaria | Variables faltantes, puerto inválido, la clave no aparece al imprimir, el entorno manda sobre `.env` |
| `test_ingest.py` | Unitaria | `NA` y `None` se conservan como texto, numeración de filas entre lotes, rechazo de un CSV inválido antes de cargar |
| `test_database.py` | Integración | Ningún marcador quedó en `core.company`, casos ambiguos conservados, funciones de limpieza SQL, duplicados eliminados, skills con dos tipos, y que `job_title` no determina `job_role` |

Las pruebas usan [`tests/fixtures/sample_jobs.csv`](tests/fixtures/sample_jobs.csv): 22
filas reales del CSV, elegidas una por cada caso especial (empresas "NA", "None",
"Confidential" y vacía, una empresa con un espacio invisible, una oferta sin skills, una
skill en dos tipos, cada tasa de salario, jornadas combinadas y en indonesio, un
duplicado exacto…).

### Lint y formato

```powershell
ruff check .            # errores, posibles bugs, orden de imports y estilo
ruff format --check .   # formato (ruff format . lo aplica)
```

La configuración está en [`ruff.toml`](ruff.toml): líneas de 100 caracteres y las reglas
`E`, `W`, `F`, `I`, `B` y `UP`.

### Integración continua (GitHub Actions)

El workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) se ejecuta en cada
push a `main` y en cada Pull Request, con tres trabajos en paralelo:

| Trabajo | Qué comprueba |
|---|---|
| **Lint (ruff)** | `ruff check .` y `ruff format --check .` |
| **Pruebas unitarias** | Las 68 pruebas que no necesitan base de datos, con Python 3.12 |
| **Pipeline sobre la muestra** | Levanta PostgreSQL 17 como servicio, ejecuta el pipeline completo (raw → staging → core → validación) sobre la muestra de 22 filas y verifica el resultado: 22 filas en raw, 21 ofertas en core (1 duplicado eliminado), 4 sin empresa, 3 con salario y ningún marcador en `company` |

- **El pipeline real corre en CI, no solo las pruebas:** cada cambio se prueba con el
  mismo SQL contra el mismo PostgreSQL 17 del entorno local.
- **Las 14 pruebas de integración se ejecutan en local**, porque verifican cifras del CSV
  completo, que no está en el repositorio (ver
  [limitaciones](#limitaciones-conocidas-y-posibles-mejoras)).
- **La clave de PostgreSQL del CI no está en el código:** viene del secret
  `CI_POSTGRES_PASSWORD` del repositorio (*Settings → Secrets and variables → Actions*).
  Quien haga un fork debe crear ese secret para que el trabajo del pipeline funcione.

El estado de la última ejecución se ve en la insignia **CI** al principio de este README.

---

## Estructura del repositorio

```
data-jobs-pipeline/
├── data/                       # CSV de entrada (no versionado) y cómo obtenerlo
├── data_jobs_pipeline/
│   ├── config.py               # Configuración desde variables de entorno
│   ├── logging_setup.py        # Logging centralizado (consola + archivo)
│   ├── db.py                   # Conexión a PostgreSQL
│   ├── parsing.py              # Conversión de valores del CSV (funciones puras)
│   ├── ingest.py               # Capa raw
│   ├── staging.py              # Capa staging (ejecuta SQL y registra métricas)
│   ├── core.py                 # Capa core (carga y conciliación)
│   ├── validation.py           # Esquemas de Pandera
│   └── pipeline.py             # Ejecuta en orden: raw → staging → core → validación
├── sql/
│   ├── raw/                    # DDL de la capa raw
│   ├── staging/                # Funciones, datos de referencia y limpieza
│   └── core/                   # DDL del modelo 3FN (schema.sql) y su carga (load.sql)
├── tests/                      # Pruebas y muestra de datos (fixtures)
├── .github/workflows/ci.yml    # Integración continua (GitHub Actions)
├── docker-compose.yml
├── .env.example
├── requirements.txt            # Dependencias del pipeline
├── requirements-dev.txt        # + pytest y ruff
├── ruff.toml                   # Configuración del linter y formateador
└── pytest.ini
```

---

## Flujo de trabajo

- El commit inicial (estructura del proyecto) se creó directamente en `main`.
- A partir de ahí, cada etapa se desarrolló en una rama propia (`chore/…`, `feat/…`,
  `test/…`, `docs/…`) y se integró a `main` mediante un Pull Request con
  *rebase and merge*. Las ramas se eliminan tras la fusión.
- Los mensajes siguen [Conventional Commits](https://www.conventionalcommits.org/es/) en
  español (`feat`, `test`, `docs`, `chore`…).

El resultado es un **historial lineal**, sin commits de merge, que se puede verificar
con:

```powershell
git log --oneline
```

El detalle de cada etapa (qué cambió y cómo se verificó) está en los
[Pull Requests cerrados](https://github.com/carolauribev2-ops/data-jobs-pipeline/pulls?q=is%3Apr+is%3Aclosed)
del repositorio.
