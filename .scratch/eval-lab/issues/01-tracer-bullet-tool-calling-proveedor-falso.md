# 01: Tracer bullet: tool calling de punta a punta con Proveedor falso

**What to build:** Un camino vertical completo para una **Tarea** de tool calling que se ejecuta con el **Proveedor falso** y termina en un reporte reproducible. El paquete Python (distribución `eval-lab-es`, CLI `eval-lab`) carga una **Tarea** desde un JSON versionado, corre k **Repeticiones** con **Proveedor falso** guionado, verifica la llamada a una API simulada y su estado final, guarda la traza cruda por **Intento** y emite un reporte JSON + Markdown con N, pass^k, latencia y costo (cero del **Proveedor falso**). Sin red ni claves.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [ ] Paquete instalable en Python ≥3.11 con CLI que corre la demo con **Proveedor falso** sin red ni variables de entorno.
- [ ] Una **Tarea** de tool calling con API simulada se carga, ejecuta y verifica de punta a punta; el **Proveedor falso** consume el guion fijado y es determinista (misma semilla y guion → mismos artefactos).
- [ ] El reporte JSON y Markdown incluye por **Tarea**: intentos, pass^1, estado, latencia y tokens/costo; el Markdown se regenera determinísticamente salvo marcas de tiempo.
- [ ] Se guardan resultados crudos y traza por **Intento** (pasos, tool calls, veredicto, detalle).
- [ ] Tests, lint y typecheck en verde (`pytest`, `ruff`, `mypy`); ninguna llamada de red en tests.
- [ ] README mínimo con el comando de demo (se completa en el ticket 15).

## Comments

**2026-12-22 ? Resuelto.** Implementado y mergeado (commit `d70792b` y merges posteriores): paquete base, Proveedor falso, demo offline y reporte m?nimo; la suite creci? con 02?15 hasta 909+ tests. Verificado con `pytest`, `ruff` y `mypy` en la corrida de cierre.
