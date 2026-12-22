# 10: Reutilización de escenarios de Vox (memoria y tool calling)

**What to build:** La adaptación de escenarios de Vox (memoria multi-sesión y tool calling de su spec y tickets) a **Tareas reutilizadas**, hasta 20, solo con confirmación de P2 y licencia MIT verificada del repo de origen. Cada **Tarea** registra origen, hash del documento o archivo fuente, licencia, atribución y transformación; sin copiar datos personales ni secretos.

**Blocked by:** 02 — Esquema de Tareas v1, validador, manifiesto y semillas; 04 — Banco nuevo de tool calling con APIs simuladas; 06 — Banco nuevo de memoria multi-sesión; y externo: confirmación de P2 (escenarios de Vox y licencia MIT)

**Status:** resolved

- [ ] Confirmación de P2 registrada (fecha, escenarios autorizados) y licencia MIT del repo de origen verificada; atribución y procedencia por **Tarea**.
- [ ] Hasta 20 **Tareas reutilizadas** válidas contra el schema v1 (memoria y tool calling) con expectativas equivalentes a los escenarios de Vox; sin PII real ni secretos.
- [ ] Tests de integración con **Proveedor falso**; el reporte las separa por origen.
- [ ] Si P2 no confirma a la fecha de corte, se documenta el bloqueo y el banco sigue siendo válido sin estas **Tareas**; se informa para la composición del ticket 15.

## Comments

**2026-12-22 ? Resuelto.** Implementado y mergeado: adaptador Vox reproducible + 7 Tareas reutilizadas (2 tool calling, 5 memoria) con confirmaci?n P2 y licencia MIT (bancos Vox 50 y 30 casos; manifiestos `7a786c?` y `c6b4da?` verificados). 73 candidatas omitidas con motivo documentado (herramientas no simuladas, ingl?s, extracci?n autom?tica, olvido no verificable sin no-op); el guion "no hacer nada" falla en todas. Ver `docs/vox-pendiente-p2.md`.
