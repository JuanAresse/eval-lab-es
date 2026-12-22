# Reportes v0.1

Este directorio contiene los artefactos publicados de la **corrida real
multi-modelo v0.1** (`v0.1-20261221`, `provider: openai-compatible`, 5 modelos,
N=3, k=[1, 2]), ejecutada con OpenCode Go el 22/12/2026
(`2026-12-22T03:30:01Z` → `2026-12-22T04:06:44Z`, commit `82dec1a`):

- `run.json`: condiciones, hashes del banco y del manifiesto, configuración
  resuelta, `usage_opencode`/`usage_juez`, costos por modelo y estado
  (`completa`).
- `attempts.jsonl`: un registro por **Intento** (1680 = 112 Tareas × 3
  repeticiones × 5 modelos).
- `traces.jsonl`: trazas sanitizadas por Intento (1680): sin claves ni
  cabeceras de autenticación, pero incluyen blobs opacos
  `reasoning.encrypted` devueltos por el proveedor (no son credenciales; se
  conservan para trazabilidad y pueden activar heurísticas de escaneo).
- `report.json` y `report.md`: reporte reproducible con resultados por modelo,
  categoría, origen, tipo RAG y Tarea, costo y latencia, resumen automático del
  Juez, declaración de contaminación y límites.
- `calibracion.json` y `calibracion.md`: incorporados desde el análisis con
  agente externo (no humano; N = 60, acuerdo bruto 0.8667, κ = 0.7251); si
  faltan o N < 40, el reporte declara **pendiente de etiquetado humano**. El
  paquete ciego y el análisis están en `docs/calibracion/v0.1/`.
- `judge_cache.jsonl`: caché de veredictos del Juez; es local y está ignorado
  por git (no se versiona).

**Estado de la corrida:** `completa`, 112 Tareas, 1680 Intentos, 1 error de
proveedor de `glm-5.4` contabilizado aparte, costo real total **USD 2.020965**
(modelos USD 1.950937 + Juez USD 0.070028). Los resultados están en
[`report.md`](report.md) y en la tabla del README.

## Regenerar sin red

El reporte se regenera de forma determinista desde `run.json` +
`attempts.jsonl` (+ `calibracion.json` si existe), sin llamar al Proveedor ni
al Juez:

```bash
eval-lab report --run-dir docs/reportes/v0.1
```

El bloque de resultados del README se actualiza desde `report.json` con:

```bash
python scripts/actualizar_readme_v01.py
# Verificar sincronía sin escribir (CI):
python scripts/actualizar_readme_v01.py --check
```

La calibración del Juez v0.1 ya está integrada (agente externo, **no humana**:
N = 60, acuerdo bruto 0.8667, κ = 0.7251, IC 95 % [0.5357, 0.8936]). Para
regenerar reporte y README desde los JSON:

```bash
cp docs/calibracion/v0.1/calibracion.json docs/reportes/v0.1/calibracion.json
eval-lab report --run-dir docs/reportes/v0.1
python scripts/actualizar_readme_v01.py
```

- Metodología y condiciones: [`docs/evaluacion-v0.1.md`](../../evaluacion-v0.1.md)
- Calibración del Juez (evaluador ciego; agente externo en v0.1): [`docs/calibracion-humana.md`](../../calibracion-humana.md)
- Reproducibilidad: [`docs/reproducibilidad.md`](../../reproducibilidad.md)
