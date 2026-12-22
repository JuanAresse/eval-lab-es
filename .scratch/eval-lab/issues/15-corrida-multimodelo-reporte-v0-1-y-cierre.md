# 15: Corrida multi-modelo, reporte v0.1 y cierre publicable

**What to build:** La **Corrida** final y el cierre v0.1: banco congelado (100–150 **Tareas**) con **Manifiesto**; corrida con N **Repeticiones** y k definidos contra 3–5 modelos de familias distintas vía OpenCode Go (endpoints OpenAI-compatible, con tope de presupuesto) y **Juez** de familia distinta al evaluado; **Calibración humana** del **Juez** completada; reporte v0.1 (JSON + Markdown) con **pass^k**, N, IC 95 %, costo, latencia, errores, **Declaración de contaminación** y límites; README en español con resumen en inglés (resultados y límites arriba); licencias y atribuciones verificadas; tag local `v0.1.0`. Sin `OPENCODE_API_KEY`, se entrega el comando reproducible y el reporte marcado "pendiente de clave OpenCode Go", sin cifras inventadas. Publicar en GitHub, push, tag remoto o anuncio queda pendiente de OK del owner.

**Blocked by:** 03, 04, 05, 06, 07, 08, 09, 10, 11, 12, 13, 14 — y externos: `OPENCODE_API_KEY` (corrida real) y OK del owner para publicar

**Status:** resolved

- [ ] Banco v0.1 congelado con 100–150 **Tareas**, composición por categoría y origen (40–60 reutilizadas confirmadas y 40–60 nuevas, o contingencia documentada), manifiesto con SHA-256 y verificación offline en verde.
- [ ] Corrida multi-modelo ejecutada o, si falta `OPENCODE_API_KEY`, comando reproducible documentado y reporte marcado "pendiente de clave OpenCode Go"; si se ejecuta, registra fecha, commit, hash de banco y configuración, modelos, N, k, semilla y condiciones.
- [ ] Reporte v0.1 publicable con **pass^k**, N, IC 95 %, costo, latencia, errores, **Calibración humana** del **Juez** (N≥40 real o estado pendiente explícito) y **Declaración de contaminación**.
- [ ] README ES + resumen EN: qué es, cómo se corre en pocos minutos con Docker y **Proveedor falso**, tabla de resultados vigente, límites y qué no prueba; sin promesas de "producción" ni métricas sin fuente.
- [ ] Licencias y atribuciones verificadas (MIT código, CC-BY-4.0 banco y reportes, **Tareas reutilizadas** con origen/hash/licencia); `LICENSE-DATASET` incluido.
- [ ] Tag local `v0.1.0` sobre el commit de cierre; publicación remota solo con OK explícito del owner (dejar checklist de publicación listo).

## Comments

**2026-12-22 ? Resuelto.** Corrida real multi-modelo `v0.1-20261221` ejecutada con OpenCode Go sobre el banco congelado de 112 Tareas (60 nuevas + 45 rag-sin + 7 Vox), 5 modelos, N=3, k=[1,2], semilla 42: estado `completa`, 1680 Intentos (1 error de proveedor de glm-5.4 separado), costo real total USD 2.020965 (modelos 1.950937 + Juez 0.070028), registrado con `usage.opencode`/`usage_juez` por modelo en `docs/reportes/v0.1/run.json`. Reporte JSON/Markdown en `docs/reportes/v0.1/`; README sincronizado con `scripts/actualizar_readme_v01.py` (tabla real por modelo con pass^1/pass^2, IC 95 %, N, costo, latencia y errores). Paquete ciego de calibraci?n humana del Juez generado en `docs/calibracion/v0.1/` (60 Intentos de 264 elegibles, r?brica e instructivo); el etiquetado humano queda pendiente en el ticket 12 (`ready-for-human`). Tag `v0.1.0`, `main` mergeado y pusheado a `github.com/JuanAresse/eval-lab-es`; post/anuncio p?blico pendiente de OK posterior.
