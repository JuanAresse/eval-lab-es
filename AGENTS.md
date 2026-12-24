# Eval-lab ES — instrucciones para agentes

Banco abierto de tareas en español para evaluar agentes y harness reproducible
que produce reportes públicos. Repo derivado del programa de portafolio AI de
Juan Arese; sigue el flujo de skills de Matt Pocock.

Router de skills: `~/.config/opencode/skills/engineering/ask-matt/SKILL.md`.

## Agent skills

### Issue tracker

Issues and specs live as local markdown files under `.scratch/`. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context layout: `GLOSSARY.md` at the repo root and ADRs in `docs/adr/`. See `docs/agents/domain.md`.

## Reglas del repo

- **Estándar:** research del programa de portafolio AI
  (`research/portafolio-ai-engineer.md` en el hub; Ficha 4 — Eval-lab ES,
  secciones 5 y 6, anexo A) y ADRs del programa (`docs/adr/0001`–`0006` en el
  hub, más los ADRs locales en `docs/adr/`).
- **Evidencia:** ningún número, URL ni resultado se inventa. Toda cifra sale de
  una corrida o test determinista reproducible con fecha, commit y condiciones.
  Si falta la clave real, el reporte se marca "pendiente de clave OpenCode Go".
- **Presupuesto:** USD 0 en efectivo. Solo `OPENCODE_API_KEY` (OpenCode Go) desde
  `.env.local` o el entorno; nunca se imprime, loguea ni commitea. Sin clave se
  trabaja con el Proveedor falso y fixtures.
- **No quemar rag-sin:** prohibido usar el holdout v4 de rag-sin. Solo se
  reutilizan bancos dev/regresión públicos v2/v3 con confirmación de P1,
  atribución y hashes; escenarios de Vox solo con confirmación de P2 y licencia
  MIT.
- **Publicación:** el repo, `main` y el tag `v0.1.0` ya son públicos con OK del
  owner; anuncios públicos, nuevos tags/releases o cambios de visibilidad
  requieren OK del owner (ADR 0004 del programa). Los cambios a `main` requieren
  `/code-review` aprobado; sin force-push; sin secretos.
- **Git:** commits lógicos en ramas; sin force-push; sin secretos.
- **Verificación:** verificadores determinísticos primero; Juez LLM solo donde
  aporte y calibrado contra etiquetas humanas; tests sin red por defecto.
- **Idioma:** documentación, tareas y rúbricas en español; README con resumen en
  inglés.

## Estado

Fase B v0.1.0: harness implementado, **Banco de tareas** v0.1 congelado (112
**Tareas** = 60 nuevas + 45 rag-sin + 7 Vox; ver `datasets/v0.1/` y
`docs/evaluacion-v0.1.md`), corrida real multi-modelo registrada en
`docs/reportes/v0.1/` y reporte reproducible. La **Calibración del Juez** está
cerrada con un **agente externo** (no humana; ticket 12 `resolved`, PR #2):
N=60, acuerdo bruto 0.8667, κ=0.7251, IC 95 % [0.5357, 0.8936], 8
desacuerdos; ver `docs/calibracion-humana.md`.
