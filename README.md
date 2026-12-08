# data-jobs-pipeline

Pipeline de datos que transforma el archivo crudo `data_jobs.csv` (785.741 ofertas de
empleo del sector de datos) en un modelo relacional normalizado en tercera forma
normal (3FN), pensado como fuente única de verdad para análisis posteriores.

> **Estado:** en construcción. Este README se completará a medida que avance el
> proyecto con las decisiones de diseño, las instrucciones de ejecución y la guía
> de pruebas.

## Arquitectura

El pipeline se organiza en tres capas dentro de PostgreSQL:

| Capa | Equivalente medallón | Contenido |
|------|----------------------|-----------|
| `raw` | Bronze | Copia fiel del CSV, con listas y diccionarios convertidos a tipos nativos (`text[]`, `jsonb`). |
| `staging` | Silver | Datos limpios y estandarizados: tipos, nulos, duplicados y variantes de texto. |
| `core` | Gold | Modelo 3FN: ofertas, empresas, habilidades, ubicaciones y sus relaciones. |

## Stack

- **PostgreSQL** orquestado con **Docker Compose**.
- **Python 3.12** para la ingesta.
- **SQL** para las transformaciones hacia el modelo 3FN.
- **Pandera** para validaciones de calidad de datos.
- **pytest** para pruebas unitarias.
- **logging** de la biblioteca estándar para la trazabilidad.

## Datos

El CSV fuente no se incluye en el repositorio por su tamaño. Las instrucciones para
obtenerlo están en [`data/README.md`](data/README.md).

## Contenido pendiente

- Decisiones de diseño
- Instrucciones de ejecución
- Guía de pruebas
- Diseño conceptual del modelo analítico (esquema en estrella)
