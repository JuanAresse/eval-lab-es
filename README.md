# Eval-lab ES

Banco abierto de tareas en español para evaluar agentes y harness reproducible
que reporta pass^k, N, intervalos de confianza, costo y latencia.

**Estado:** Fase A — exploración, especificación, decisiones, glosario y
tickets. El harness todavía no está implementado y **no hay resultados medidos
todavía**. Cualquier número que se publique saldrá de una corrida registrada con
fecha, commit y condiciones.

## Alcance previsto (v0.1)

- **Categorías:** tool calling con APIs simuladas; RAG con evidencia
  insuficiente y abstención; memoria multi-sesión (guardar, actualizar, olvidar,
  contradecir, aislar perfiles); salidas estructuradas con JSON estricto;
  seguridad básica opcional (inyección directa, fuga de PII sintética).
- **Banco:** 100–150 tareas (40–60 reutilizadas de bancos dev/regresión públicos
  de rag-sin y escenarios de Vox con confirmación de P1/P2; 40–60 nuevas).
- **Harness:** Python, proveedores configurables compatibles con OpenAI
  (OpenCode Go) y Proveedor falso determinista; Docker y semillas; reporte
  reproducible JSON + Markdown.
- **Verificación:** determinística primero; Juez LLM con muestra de calibración
  humana; declaración de contaminación explícita (el banco es abierto, no un
  holdout ciego).
- **Licencias:** código MIT; banco de tareas y reportes CC-BY-4.0.

## Documentación

- [Spec](.scratch/eval-lab/spec.md)
- [Tickets](.scratch/eval-lab/issues/)
- [Glosario](GLOSSARY.md)
- [Decisiones (ADRs)](docs/adr/)
- [Convenciones para agentes](AGENTS.md)
- [Issue tracker](docs/agents/issue-tracker.md) y [docs de dominio](docs/agents/domain.md)

## Licencias

- Código: MIT (ver `LICENSE`).
- Banco de tareas, manifiestos y reportes: CC-BY-4.0 (ver
  `docs/adr/0001-licencias-codigo-mit-datos-cc-by-4.md`).
