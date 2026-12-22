# 04: Banco nuevo de tool calling con APIs simuladas

**What to build:** El **Banco de tareas** nuevo de tool calling con APIs simuladas: 20 **Tareas nuevas** sobre clima, calendario, pagos y archivos, con estado simulado determinista por **Tarea**, argumentos tipados y respuestas de éxito/error prefijadas. Verificador determinístico que comprueba herramienta(s) elegida(s), validez y normalización de argumentos, estado final simulado, respuesta final del modelo, pasos dentro del límite y llamadas inválidas. Diversidad de dificultad: una llamada, varias llamadas, error recuperable y ambigüedad resuelta.

**Blocked by:** 02 — Esquema de Tareas v1, validador, manifiesto y semillas

**Status:** resolved

- [ ] 20 **Tareas nuevas** con IDs estables, enunciados en español y resultado esperado verificable; todas validan contra el schema v1.
- [ ] Simulador de APIs con estado por **Tarea**, sin red; el estado final y las respuestas de las herramientas dependen solo de la **Tarea** y de las llamadas recibidas.
- [ ] Verificador determinístico con tests de tabla para cada regla: herramienta correcta, argumentos válidos, estado final, límite de pasos, llamada inválida y error recuperable; expectativas tomadas del enunciado, no recalculadas por la implementación.
- [ ] El **Proveedor falso** puede guionar una respuesta correcta y una incorrecta por **Tarea**; el reporte distingue pass^1, fallas y errores del **Proveedor**.
- [ ] Test de integración CLI corre las 20 **Tareas** con **Proveedor falso** y reporte da N=20 y el pass^1 esperado para el guion correcto y para el incorrecto.
- [ ] `ruff` y `mypy` limpios.

## Comments

**2026-12-22 ? Resuelto.** Implementado y mergeado: 20 Tareas tool_calling nuevas con APIs simuladas deterministas y verificador estricto. En el banco v0.1 hay 22 tool_calling (20 nuevas + 2 Vox).
