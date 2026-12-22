# 09: Reutilización de bancos dev/regresión de rag-sin (sin holdout v4)

**What to build:** La adaptación de **Tareas reutilizadas** desde los bancos dev/regresión públicos de rag-sin (v2: respondibles e insuficiencias; v3: 20 insuficiencias nuevas) al esquema v1 de Eval-lab ES, hasta 60 **Tareas** (mínimo confirmado 40), conservando pregunta, resultado esperado, contenido mínimo, evidencia requerida y faltante. Cada **Tarea** registra procedencia (archivo, hash SHA-256 verificado contra el manifiesto de rag-sin, licencia MIT, atribución) y transformación aplicada. Excluye explícitamente el holdout v4 y cualquier caso no publicado. Requiere confirmación de P1.

**Blocked by:** 02 — Esquema de Tareas v1, validador, manifiesto y semillas; 05 — Banco nuevo de RAG con evidencia insuficiente, abstención y Juez; y externo: confirmación de P1 (bancos dev/regresión públicos de rag-sin)

**Status:** resolved

- [ ] Confirmación de P1 registrada (fecha, bancos y hashes autorizados); se verifica que ningún caso proviene del holdout v4 ni de material no publicado, y se documenta la comprobación.
- [ ] Entre 40 y 60 **Tareas reutilizadas** válidas contra el schema v1, con `origen` rag-sin, archivo fuente, hash verificado contra el manifiesto de origen, licencia MIT y atribución; evidencia empaquetada como pasajes autocontenidos o referencia verificable.
- [ ] La adaptación no cambia el resultado esperado ni el faltante; las transformaciones de formato están documentadas y cubiertas por un test de integridad.
- [ ] El verificador de citas/abstención del ticket 05 funciona sobre estas **Tareas** con **Proveedor falso**; el reporte las separa por origen.
- [ ] Si la confirmación no llega a la fecha de corte, se documenta el bloqueo en el ticket y no se incorpora material no autorizado; se informa para activar el ticket 14.

## Comments

**2026-12-22 ? Resuelto.** Implementado y mergeado: 45 Tareas reutilizadas de rag-sin (25 respondibles v2, 5 por categor?a SIN, + 20 insuficiencias v3), hashes LF verificados contra manifiestos (`234944?` v2, `ec429d?` v3), P1 confirmado por el owner (21/12/2026), sin holdout v4; ver `ATTRIBUTION.md` y `datasets/v0.1/tareas/rag_sin_trazabilidad.json`.
