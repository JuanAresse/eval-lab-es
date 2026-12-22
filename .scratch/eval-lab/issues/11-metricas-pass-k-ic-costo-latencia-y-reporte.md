# 11: Métricas pass^k, IC, costo, latencia y reporte reproducible

**What to build:** El cálculo y reporte reproducible de métricas: **pass^k** con N **Repeticiones** por **Tarea** (estimador inesgado C(c,k)/C(N,k) promediado por **Tarea**; k=1 y k>1 hasta N), IC 95 % por bootstrap estratificado por categoría y **Tarea** con semilla fija (Wilson sobre intentos como comprobación para k=1), costo por **Tarea** y por **Corrida**, latencia p50/p95, tasa de error del **Proveedor** separada de fallas del modelo, y desglose por modelo, categoría y origen. Genera reporte JSON + Markdown con condiciones (fecha, commit, hash del banco y de la configuración, modelos, N, k, semilla), **Declaración de contaminación** (ADR 0002) y sección de límites y qué no prueba. Las cifras del **Proveedor falso** se etiquetan como demo.

**Blocked by:** 01 — Tracer bullet: tool calling de punta a punta con Proveedor falso; 02 — Esquema de Tareas v1, validador, manifiesto y semillas; 03 — Proveedor OpenAI-compatible con presupuesto, costos, latencia y replay

**Status:** resolved

- [ ] Funciones puras de métricas con tests de valores dorados calculados a mano (por ejemplo, **Tareas** con 0/2, 1/2 y 2/2 aciertos para k=1 y k=2; costo y p50/p95 con valores conocidos) e IC verificables; el bootstrap con la misma semilla es determinista.
- [ ] Reporte JSON y Markdown generado desde resultados crudos de una **Corrida**; las mismas entradas producen el mismo contenido salvo marcas de tiempo.
- [ ] El reporte incluye N (Tareas e Intentos), k, pass^k, IC 95 %, costo, latencia p50/p95, errores del **Proveedor**, desglose por categoría y origen, condiciones, **Declaración de contaminación** y límites; costo sin precio se muestra "no disponible".
- [ ] **Proveedor falso** con guiones correcto e incorrecto produce el reporte de integración esperado; corridas incompletas por tope de presupuesto se marcan como tales.
- [ ] `ruff` y `mypy` limpios.

## Comments

**2026-12-22 ? Resuelto.** Implementado y mergeado: pass^k inesegado con N variable, IC 95 % bootstrap estratificado + Wilson k=1, costo, latencia p50/p95, errores; review: `--resume` y persistencia incremental, pass^k/IC solo sobre Intentos `ok` (errores del proveedor aparte), trazas con veredicto, `estado_final`/`etiquetas`/`tipo_rag`, `por_tipo_rag`, `juez_resumen`, costos robustos desde `usage_opencode`/`usage_juez`.
