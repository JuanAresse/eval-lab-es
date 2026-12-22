# 07: Banco nuevo de salidas estructuradas con JSON estricto

**What to build:** El **Banco de tareas** nuevo de salidas estructuradas: 10 **Tareas nuevas** con JSON estricto, cada una con enunciado en español y un JSON Schema objetivo incrustado (por ejemplo, extracción de datos de un recibo, reserva o ficha). Verificador determinístico que exige JSON parseable sin texto extra, cumple schema (requeridos, tipos, sin campos extra) y valores esperados con reglas de normalización explícitas.

**Blocked by:** 02 — Esquema de Tareas v1, validador, manifiesto y semillas

**Status:** resolved

- [ ] 10 **Tareas nuevas** con JSON Schema objetivo versionado dentro de la **Tarea**; cubren objetos anidados, listas, enums, números/fechas y un caso con texto libre alrededor que debe rechazarse.
- [ ] Verificador determinístico distingue JSON inválido, schema incumplido, campo extra, valor incorrecto y acierto, con detalle por campo; tests de tabla.
- [ ] Reglas de normalización documentadas (espacios, mayúsculas, formato de fecha) y aplicadas igual en tests y verificador; expectativas tomadas del enunciado.
- [ ] Integración CLI con **Proveedor falso** (respuestas buenas, schema inválido y JSON roto) y reporte con pass^1 por **Tarea**; tests en verde.
- [ ] `ruff` y `mypy` limpios.

## Comments

**2026-12-22 ? Resuelto.** Implementado y mergeado: 10 Tareas de salida estructurada con JSON Schema objetivo y verificador de parseo estricto, schema y comparaci?n normalizada documentada.
