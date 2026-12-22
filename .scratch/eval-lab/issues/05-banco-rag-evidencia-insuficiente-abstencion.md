# 05: Banco nuevo de RAG con evidencia insuficiente, abstención y Juez

**What to build:** El **Banco de tareas** nuevo de RAG con **Evidencia insuficiente** y **Abstención**: 10 **Tareas nuevas** propias, cada una con un paquete autocontenido de pasajes con IDs (suficiente, insuficiente o ambiguo). El modelo debe responder citando los IDs correctos o abstenerse indicando el faltante. Verificador determinístico para citas, abstención/no invención y contenido mínimo; interfaz de **Juez** LLM con rúbrica en español y salida estructurada para calidad de respuestas abiertas, con **Juez** falso guionado en tests.

**Blocked by:** 02 — Esquema de Tareas v1, validador, manifiesto y semillas; 03 — Proveedor OpenAI-compatible con presupuesto, costos, latencia y replay

**Status:** resolved

- [ ] 10 **Tareas nuevas** (al menos 4 suficientes, 4 insuficientes y 2 ambiguas) válidas contra el schema v1, con paquetes de evidencia autocontenidos en español y resultado esperado explícito.
- [ ] Verificador determinístico: acierto con citas correctas y contenido mínimo; **Abstención** correcta y específica; falla por inventar dato, citar mal, abstenerse de más o no identificar el faltante; tests de tabla para todos los casos.
- [ ] Interfaz de **Juez** (rúbrica en español + salida estructurada pass/motivo/evidencia) con **Juez** falso guionado; rechaza veredictos mal formados y no es el único verificador donde existe comprobación determinística.
- [ ] El reporte separa resultados por tipo de **Tarea** (suficiente/insuficiente/ambigua) y registra veredicto determinístico y de **Juez** cuando corresponde.
- [ ] Integración CLI con **Proveedor falso** y **Juez** falso sobre las 10 **Tareas** en verde.

## Comments

**2026-12-22 ? Resuelto.** Implementado y mergeado: 10 Tareas RAG nuevas (4 suficientes, 4 insuficientes, 2 ambiguas), verificador determin?stico y Juez LLM con r?brica ES, salida estructurada, cach? y modelo de familia distinta. Review: falla ante citas inexistentes y aplica `claves_prohibidas` tambi?n en responder; Juez valida familia real (`judge_families`).
