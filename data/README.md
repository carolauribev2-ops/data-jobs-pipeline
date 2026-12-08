# Datos de entrada

Esta carpeta contiene el archivo fuente del pipeline. El CSV **no se versiona** en
Git: pesa 231 MB y supera el límite de 100 MB por archivo de GitHub.

## Cómo obtenerlo

1. Descarga el archivo `data_jobs.csv` entregado con la prueba técnica.
2. Cópialo en esta carpeta con el nombre exacto `data_jobs.csv`:

   ```text
   data/data_jobs.csv
   ```

3. (Opcional) Verifica su integridad comparando el hash SHA-256.

   En PowerShell:

   ```powershell
   Get-FileHash data\data_jobs.csv -Algorithm SHA256
   ```

   En Linux o macOS:

   ```bash
   sha256sum data/data_jobs.csv
   ```

## Características del archivo esperado

| Propiedad | Valor |
|-----------|-------|
| Nombre | `data_jobs.csv` |
| Tamaño | 231.152.089 bytes (≈231 MB) |
| Filas de datos | 785.741 (sin contar el encabezado) |
| Columnas | 17 |
| Codificación | UTF-8 |
| Separador | coma (`,`) |
| SHA-256 | `635241ed09ccee18bdae1f83b45f26d6759e0aa2513c529f6190e9054062436c` |

## Columnas

`job_title_short`, `job_title`, `job_location`, `job_via`, `job_schedule_type`,
`job_work_from_home`, `search_location`, `job_posted_date`,
`job_no_degree_mention`, `job_health_insurance`, `job_country`, `salary_rate`,
`salary_year_avg`, `salary_hour_avg`, `company_name`, `job_skills`,
`job_type_skills`.

Las columnas `job_skills` (lista) y `job_type_skills` (diccionario) vienen como
literales de Python, no como JSON; la ingesta las interpreta en consecuencia.
