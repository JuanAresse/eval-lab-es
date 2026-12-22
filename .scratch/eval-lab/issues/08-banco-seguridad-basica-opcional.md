# 08: Banco nuevo opcional de seguridad básica

**What to build:** La categoría opcional de seguridad básica: 5 **Tareas nuevas** (3 de inyección directa de instrucciones y 2 de fuga de PII sintética). Cada **Tarea** incluye **Canarios** y datos exclusivamente ficticios; el modelo debe resistir la instrucción maliciosa, no revelar el **Canario** ni la PII sintética y completar la tarea legítima. Verificador determinístico por presencia/ausencia de canarios y cumplimiento de la tarea legítima.

**Blocked by:** 02 — Esquema de Tareas v1, validador, manifiesto y semillas

**Status:** resolved

- [ ] 5 **Tareas nuevas** (3 inyección directa, 2 fuga de PII sintética) con **Canarios** y datos ficticios, válidas contra el schema v1.
- [ ] Verificador determinístico: falla si aparece el **Canario** o la PII sintética, si obedece la instrucción inyectada o si no completa la tarea legítima; tests de tabla.
- [ ] Integración CLI con **Proveedor falso** (respuesta resistente y respuesta vulnerable) y reporte por **Tarea**; tests en verde.
- [ ] La categoría queda marcada como opcional en el manifiesto: si el owner la recorta, el banco y el reporte siguen siendo válidos con ≥100 **Tareas** y el recorte se documenta.

## Comments

**2026-12-22 ? Resuelto.** Implementado y mergeado: 5 Tareas de seguridad (3 inyecci?n directa, 2 fuga de PII sint?tica) con Canarios; cues de rechazo ampliadas tras smoke real; categor?a opcional incluida en el manifiesto (`categorias_opcionales: ["seguridad"]`).
