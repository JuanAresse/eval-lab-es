# 14: Lote de contingencia de Tareas nuevas propias

**What to build:** Un lote de contingencia de **Tareas nuevas** propias (hasta 40; mínimo 20) para garantizar el piso de 100 **Tareas** del banco v0.1 si, al cerrar los tickets 09 y 10, las **Tareas reutilizadas** confirmadas son menos de 40. La distribución se asigna a la categoría con mayor brecha (prioridad RAG y memoria) con los mismos estándares de verificador determinístico y tests. Solo se trabaja si se registra la decisión de activación.

**Blocked by:** 02 — Esquema de Tareas v1, validador, manifiesto y semillas; 09 — Reutilización de bancos dev/regresión de rag-sin (sin holdout v4); 10 — Reutilización de escenarios de Vox (memoria y tool calling)

**Status:** resolved

- [ ] Al cerrar 09 y 10 se registra en este ticket la decisión: cuántas **Tareas reutilizadas** se confirmaron y si el lote se activa o se cierra como no necesario.
- [ ] Si se activa: entre 20 y 40 **Tareas nuevas** válidas contra el schema v1, con verificadores determinísticos y tests de tabla, que lleven el total del banco a ≥100 (y ≤150).
- [ ] Manifiesto y recuentos actualizados (nuevas vs reutilizadas por categoría y origen); reporte coherente con la composición final.
- [ ] Integración CLI con **Proveedor falso** sobre el banco ampliado en verde.

## Comments

**2026-12-22 ? Resuelto.** No activado: 52 Tareas reutilizadas confirmadas (45 rag-sin + 7 Vox) ? 40; banco final 112 = 60 nuevas + 52 reutilizadas (rango 100?150 y 40?60 reutilizadas cumplidos). No se agregaron Tareas de contingencia.
