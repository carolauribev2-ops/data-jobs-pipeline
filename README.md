# data-jobs-pipeline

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

## Contenido

1. [Arquitectura](#arquitectura)
2. [Modelo relacional 3FN](#modelo-relacional-3fn)
3. [Decisiones de diseño](#decisiones-de-diseño)
4. [Hallazgos de calidad de datos](#hallazgos-de-calidad-de-datos)
5. [Instrucciones de ejecución](#instrucciones-de-ejecución)
6. [Guía de pruebas](#guía-de-pruebas)
7. [Estructura del repositorio](#estructura-del-repositorio)
8. [Flujo de trabajo](#flujo-de-trabajo)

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
| **Sin dbt** | Con tres capas y un flujo lineal, dbt aportaría un framework más que explicar sin resolver un problema que este proyecto tenga. Los scripts SQL numerados y un orquestador de 60 líneas cumplen el mismo papel. Si el modelo creciera a decenas de tablas con dependencias cruzadas, dbt sería la siguiente evolución natural. |
| **pandas + psycopg 3** | pandas lee por lotes y alimenta a Pandera; psycopg 3 ofrece `COPY` desde Python. |
| **Pandera** | Valida DataFrames con esquemas declarativos, antes de cargar y sobre el modelo final. |
| **pytest + logging** | Pruebas automatizadas y trazabilidad de cada ejecución en consola y en `logs/pipeline.log`. |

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
docker compose up -d
docker compose ps                # esperar a que STATUS diga (healthy)
```

**5. Crear el entorno virtual e instalar dependencias**

```powershell
py -V:3.12 -m venv .venv         # Linux/macOS: python3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1     # Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

`requirements.txt` contiene solo lo necesario para ejecutar el pipeline;
`requirements-dev.txt` agrega pytest.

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

---

## Guía de pruebas

```powershell
python -m pytest                          # todas las pruebas (82)
python -m pytest -m "not integration"     # solo unitarias (68), sin base de datos
python -m pytest -m integration           # solo integración (14)
```

Las pruebas de integración requieren PostgreSQL levantado y el pipeline ya ejecutado.
**Si no hay conexión, se omiten automáticamente en lugar de fallar.**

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
│   └── pipeline.py             # Orquestador: raw → staging → core → validación
├── sql/
│   ├── raw/                    # DDL de la capa raw
│   ├── staging/                # Funciones, datos de referencia y limpieza
│   └── core/                   # DDL del modelo 3FN (schema.sql) y su carga (load.sql)
├── tests/                      # Pruebas y muestra de datos (fixtures)
├── docker-compose.yml
├── .env.example
├── requirements.txt            # Dependencias del pipeline
├── requirements-dev.txt        # + dependencias de pruebas
└── pytest.ini
```

---

## Flujo de trabajo

Cada etapa se desarrolló en una rama propia (`chore/…`, `feat/…`, `test/…`, `docs/…`) y
se integró a `main` mediante un Pull Request con *rebase and merge*, para mantener un
historial lineal con commits semánticos
([Conventional Commits](https://www.conventionalcommits.org/es/)). Las ramas se eliminan
tras la fusión; el detalle de cada etapa queda en los
[Pull Requests](https://github.com/carolauribev2-ops/data-jobs-pipeline/pulls?q=is%3Apr)
del repositorio.
