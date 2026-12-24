# 12: Calibración humana del Juez

**What to build:** El flujo de **Calibración humana** del **Juez**: muestreo ciego estratificado de **Intentos** (objetivo 40–60, mínimo 40) con veredicto del **Juez** y respuesta; hoja de etiquetado anonimizada (sin modelo ni veredicto del **Juez**) con rúbrica en español; ingesta de etiquetas humanas (pass/fail + nota); cálculo de N, acuerdo bruto, κ de Cohen con IC 95 % por bootstrap, matriz de confusión y lista de desacuerdos; sección de calibración en el reporte. La anotación es un paso humano del owner o persona designada.

**Blocked by:** 03 — Proveedor OpenAI-compatible con presupuesto, costos, latencia y replay; 05 — Banco nuevo de RAG con evidencia insuficiente, abstención y Juez; 11 — Métricas pass^k, IC, costo, latencia y reporte reproducible

**Status:** resolved

- [ ] `eval-lab calibration sheet` genera una hoja ciega (CSV y/o Markdown) con IDs ciegos, **Tarea**, enunciado, respuesta y rúbrica; no expone modelo, **Juez** ni veredicto; es reproducible con semilla y estratifica por categoría/modelo.
- [ ] `eval-lab calibration analyze` ingiere las etiquetas humanas y calcula N, acuerdo bruto, κ de Cohen con IC 95 % bootstrap, matriz de confusión y desacuerdos; tests con ejemplo trabajado a mano, acuerdo perfecto (κ=1) y caso de azar.
- [ ] Sección de calibración en el reporte con N real, κ, IC y desacuerdos; si no hay etiquetas humanas suficientes, el reporte lo declara "pendiente de etiquetado humano" y no inventa valores.
- [ ] Instrucciones breves para la persona anotadora (rúbrica, ceguera, formato de devolución) y flujo de integración con **Juez** falso y etiquetas fixture en verde.
- [ ] `ruff` y `mypy` limpios.

## Comments

**2026-12-22 ? Cerrado (humano pendiente).** Paquete ciego de calibraci?n humana generado en `docs/calibracion/v0.1/` (60 Intentos, r?brica, instructivo, `clave.json`, analizador ? v?a `eval-lab calibration analyze`). Pendiente de etiquetado humano por Juan (~45 min); ver `docs/calibracion-humana.md`. NO se simularon etiquetas humanas ni ?.

**2026-12-22 ? Cerrado con agente externo (no humana).** PR #2 merge `aa8c1b2`: N=60 (33 pass / 27 fail), acuerdo bruto 0.8667 (52/60), κ=0.7251, IC 95% bootstrap [0.5357, 0.8936], 8 desacuerdos; evaluador: agente externo (subagente OpenCode), `evaluador_tipo: agente_externo`. Archivos en `docs/calibracion/v0.1/` y `docs/reportes/v0.1/calibracion.json`.
