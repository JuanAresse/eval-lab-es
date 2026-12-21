# 0001 — Licencias: código MIT y banco de tareas CC-BY-4.0

Eval-lab ES publica un harness y un banco abierto de tareas en español. Para
que terceros puedan usar, citar y comparar el banco sin fricción legal pero con
atribución, el código (paquete Python, harness, scripts, tests, Docker) queda
bajo **MIT** y el banco de tareas (JSONL, JSON Schema, manifiestos, hojas de
calibración anonimizadas y reportes) bajo **CC-BY-4.0**, con titular Juan Arese
(2026). Cada **Tarea reutilizada** conserva procedencia (repo, archivo, hash,
licencia de origen) y atribución; solo se reutiliza material con licencia
compatible verificada (rag-sin y Vox son MIT). Las tareas son sintéticas: no se
incluyen datos personales reales.

## Alternativas consideradas

- **CC0 para el banco**: evita obligaciones, pero pierde la trazabilidad de
  autoría que exige el research para bancos abiertos curación con licencias.
- **Una sola licencia para todo**: MIT sobre los datos simplifica, pero CC-BY-4.0
  es la convención para datasets y deja explícita la atribución del banco.

## Consecuencias

En Fase B deben existir `LICENSE` (MIT) y `LICENSE-DATASET` (texto completo de
CC-BY-4.0) y un archivo de atribución para las **Tareas reutilizadas**. La
publicación del repo y del banco no ocurre hasta que el owner lo apruebe.
