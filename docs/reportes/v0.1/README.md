# Reportes v0.1

Este directorio contiene los artefactos de la **corrida real multi-modelo v0.1**
(`provider: openai-compatible`, 5 modelos, N=3, k=[1, 2]):

- `run.json`, `attempts.jsonl`, `traces.jsonl`
- `report.json` y `report.md` (reporte público)
- `calibracion.json` y `calibracion.md` si se integra la calibración humana

Se generan con `make eval` (o `python scripts/eval_real.py`) usando
`configs/run-v0.1.json` y el banco congelado `datasets/v0.1/banco.jsonl` (112
Tareas) con su manifiesto. Si la corrida se interrumpe, se reanuda en el mismo
directorio con `make eval EVAL_ARGS="--resume"` (valida `run_id`, config y hash
del banco, y completa solo los Intentos faltantes; la persistencia es
incremental por append). **Estado actual: pendiente de corrida** — no se
incluyen reportes ni cifras inventadas; el directorio solo contiene esta nota
hasta que el owner ejecute la corrida real con `OPENCODE_API_KEY`.

Cuando exista `report.json`, actualizá el bloque de resultados del README con:

```bash
python scripts/actualizar_readme_v01.py
```

Sin `report.json`, el generador deja el bloque del README marcado como
«pendiente de corrida» y no inventa números.

- Metodología y condiciones: [`docs/evaluacion-v0.1.md`](../../evaluacion-v0.1.md)
- Calibración humana: [`docs/calibracion-humana.md`](../../calibracion-humana.md)
- Reproducibilidad: [`docs/reproducibilidad.md`](../../reproducibilidad.md)
