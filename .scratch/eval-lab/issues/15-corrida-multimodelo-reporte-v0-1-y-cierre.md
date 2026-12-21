# 15: Corrida multi-modelo, reporte v0.1 y cierre publicable

**What to build:** La **Corrida** final y el cierre v0.1: banco congelado (100–150 **Tareas**) con **Manifiesto**; corrida con N **Repeticiones** y k definidos contra 3–5 modelos de familias distintas vía OpenCode Go (endpoints OpenAI-compatible, con tope de presupuesto) y **Juez** de familia distinta al evaluado; **Calibración humana** del **Juez** completada; reporte v0.1 (JSON + Markdown) con **pass^k**, N, IC 95 %, costo, latencia, errores, **Declaración de contaminación** y límites; README en español con resumen en inglés (resultados y límites arriba); licencias y atribuciones verificadas; tag local `v0.1.0`. Sin `OPENCODE_API_KEY`, se entrega el comando reproducible y el reporte marcado "pendiente de clave OpenCode Go", sin cifras inventadas. Publicar en GitHub, push, tag remoto o anuncio queda pendiente de OK del owner.

**Blocked by:** 03, 04, 05, 06, 07, 08, 09, 10, 11, 12, 13, 14 — y externos: `OPENCODE_API_KEY` (corrida real) y OK del owner para publicar

**Status:** ready-for-agent

- [ ] Banco v0.1 congelado con 100–150 **Tareas**, composición por categoría y origen (40–60 reutilizadas confirmadas y 40–60 nuevas, o contingencia documentada), manifiesto con SHA-256 y verificación offline en verde.
- [ ] Corrida multi-modelo ejecutada o, si falta `OPENCODE_API_KEY`, comando reproducible documentado y reporte marcado "pendiente de clave OpenCode Go"; si se ejecuta, registra fecha, commit, hash de banco y configuración, modelos, N, k, semilla y condiciones.
- [ ] Reporte v0.1 publicable con **pass^k**, N, IC 95 %, costo, latencia, errores, **Calibración humana** del **Juez** (N≥40 real o estado pendiente explícito) y **Declaración de contaminación**.
- [ ] README ES + resumen EN: qué es, cómo se corre en pocos minutos con Docker y **Proveedor falso**, tabla de resultados vigente, límites y qué no prueba; sin promesas de "producción" ni métricas sin fuente.
- [ ] Licencias y atribuciones verificadas (MIT código, CC-BY-4.0 banco y reportes, **Tareas reutilizadas** con origen/hash/licencia); `LICENSE-DATASET` incluido.
- [ ] Tag local `v0.1.0` sobre el commit de cierre; publicación remota solo con OK explícito del owner (dejar checklist de publicación listo).
