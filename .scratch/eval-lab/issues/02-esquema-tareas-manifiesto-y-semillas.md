# 02: Esquema de Tareas v1, validador, manifiesto y semillas

**What to build:** El esquema público de **Tareas** v1: contrato JSON Schema versionado para las cinco categorías (`tool_calling`, `rag_insuficiencia`, `memoria`, `salida_estructurada`, `seguridad`), con identidad, origen/procedencia, enunciado en español, setup por categoría y verificador declarativo. Incluye validador con errores legibles, formato de publicación del **Banco de tareas** (JSONL ordenado por `id` + JSON Schema + **Manifiesto** con SHA-256, fecha de congelamiento, commit y recuentos por categoría y origen), comando de verificación offline (`eval-lab dataset verify`), semillas fijas y la licencia del banco (`LICENSE-DATASET` CC-BY-4.0) con archivo de atribución.

**Blocked by:** 01 — Tracer bullet: tool calling de punta a punta con Proveedor falso

**Status:** resolved

- [ ] JSON Schema v1 versionado cubre las cinco categorías; una **Tarea** de ejemplo válida por categoría lo valida.
- [ ] El validador rechaza IDs duplicados o mal formados, campos faltantes, categorías desconocidas y campos extra, con mensajes claros; tests con casos inválidos y válidos.
- [ ] El **Manifiesto** registra SHA-256 del banco y del schema, fecha de congelamiento, commit, recuento por categoría y origen; `verify` detecta la alteración de un byte y funciona offline.
- [ ] El orden de carga es estable por `id`; el mismo banco produce el mismo hash y el mismo orden; semillas fijas documentadas.
- [ ] `LICENSE` (MIT) y `LICENSE-DATASET` (texto completo CC-BY-4.0) presentes; toda **Tarea reutilizada** exige procedencia, hash y licencia de origen en el schema.
- [ ] Tests de schema, validador, manifiesto y verificación en verde; `ruff` y `mypy` limpios.

## Comments

**2026-12-22 ? Resuelto.** Implementado y mergeado: JSON Schema v1, modelos Pydantic estrictos, validador, manifiesto con hashes LF y `dataset verify/manifest` offline. Arreglos de review: paridad JSON Schema/Pydantic, orden estricto por `id`, `categorias_opcionales: ["seguridad"]` y cat?logo de precios/familias verificable contra `docs/catalogo-opencode-go-2026-12-21.json`.
