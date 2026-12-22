# 13: Docker, semillas, CI y reproducibilidad offline

**What to build:** El empaquetado reproducible del harness: Dockerfile y docker-compose para correr tests, verificación del banco y demo con **Proveedor falso** sin red ni claves; `.env.example`; semillas fijas; objetivos de Make (`test`, `lint`, `typecheck`, `verify-dataset`, `demo`, `eval`); workflow de CI (GitHub Actions en el repo, sin remoto todavía) que corre tests, lint, typecheck, verificación de **Manifiesto** y smoke de demo/Docker; y guía breve de reproducibilidad (cómo se genera y repite una **Corrida**).

**Blocked by:** 01 — Tracer bullet: tool calling de punta a punta con Proveedor falso; 02 — Esquema de Tareas v1, validador, manifiesto y semillas; 03 — Proveedor OpenAI-compatible con presupuesto, costos, latencia y replay; 11 — Métricas pass^k, IC, costo, latencia y reporte reproducible

**Status:** resolved

- [ ] Demo offline con **Proveedor falso** corre dentro de Docker (comando documentado) y genera un reporte verificable; la imagen no contiene claves ni secretos.
- [ ] `.env.example` documenta `OPENCODE_API_KEY` y `OPENCODE_GO_BASE_URL`; el objetivo `eval` real usa `.env.local` o el entorno y, si falta la clave, falla con el mensaje "pendiente de clave OpenCode Go".
- [ ] Workflow de CI en el repo corre tests, `ruff`, `mypy`, verificación del manifiesto y smoke de la demo; se ejecuta en verde localmente antes de existir remoto.
- [ ] Dos ejecuciones limpias de la demo producen el mismo reporte (hash) salvo marcas de tiempo gracias a semillas fijas.
- [ ] Guía de reproducibilidad en español y README actualizado con quick start de 3 comandos máximo.

## Comments

**2026-12-22 ? Resuelto.** Implementado y mergeado: Dockerfile/compose (usuario no root, demo offline verificada dentro de Docker), Makefile, CI GitHub Actions offline, `.env.example`, `docs/reproducibilidad.md`; test de `make` real queda skip en Windows sin `make`.
