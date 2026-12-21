# Eval-lab ES — instrucciones para agentes

Banco abierto de tareas en español para evaluar agentes y harness reproducible
que produce reportes públicos. Repo derivado del programa de portafolio AI de
Juan Arese; sigue el flujo de skills de Matt Pocock.

Router de skills: `C:\Users\juana\.config\opencode\skills\engineering\ask-matt\SKILL.md`.

## Agent skills

### Issue tracker

Issues and specs live as local markdown files under `.scratch/`. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context layout: `GLOSSARY.md` at the repo root and ADRs in `docs/adr/`. See `docs/agents/domain.md`.

## Reglas del repo

- **Estándar:** research `C:\Users\juana\Documents\portafolio-ai\research\portafolio-ai-engineer.md`
  (Ficha 4 — Eval-lab ES, secciones 5 y 6, anexo A) y ADRs del programa
  (`C:\Users\juana\Documents\portafolio-ai\docs\adr\0001`–`0005`).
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
- **Publicación:** crear repo público, push, tag remoto, PyPI o anuncios
  requiere OK del owner (ADR 0004 del programa). Hasta entonces se trabaja en
  git local.
- **Git:** commits lógicos en `main` local; sin force-push; sin secretos.
- **Verificación:** verificadores determinísticos primero; Juez LLM solo donde
  aporte y calibrado contra etiquetas humanas; tests sin red por defecto.
- **Idioma:** documentación, tareas y rúbricas en español; README con resumen en
  inglés.

## Estado

Fase A: setup, glosario, ADRs, spec y tickets. El harness no está implementado
todavía (ver `.scratch/eval-lab/spec.md` e issues en `.scratch/eval-lab/issues/`).
