# Eval-lab ES

Banco abierto de tareas en español para evaluar agentes y harness reproducible
que reporta pass^k, N, intervalos de confianza, costo y latencia.

**Estado:** Fase B en curso — harness inicial con demo offline (**Proveedor
falso**) y **Tarea** de tool calling de punta a punta. El **Banco de tareas**
v0.1 y las corridas reales multi-modelo todavía no están; **no hay resultados
medidos de modelos reales**. Cualquier número que se publique saldrá de una
corrida registrada con fecha, commit y condiciones.

## Demo offline (Proveedor falso)

Sin red ni claves, con el **Proveedor falso** guionado (1 **Tarea** de tool
calling, N=3, k=1 y 2; la repetición 2 usa un guion incorrecto a propósito):

```bash
python -m pip install -e .
eval-lab demo --out runs/demo
```

Escribe `run.json`, `attempts.jsonl`, `traces.jsonl`, `report.json` y
`report.md` en `runs/demo`. Equivale a `python -m eval_lab_es demo --out
runs/demo`. Las cifras son de demostración (`DEMO — Proveedor falso, cifras no
miden modelos reales`): con el guion incluido, pass^1 = 2/3 y pass^2 = 1/3.

Para una corrida con dataset, configuración y guion propios:

```bash
eval-lab run --dataset datasets/demo/banco.jsonl --config ruta/config.json \
  --provider fake --out runs/fake --models fake-model --n 3 --k 1,2 --seed 42 \
  --fake-script datasets/demo/guiones_fake.json --run-id demo-fake \
  --fecha 2026-12-21
```

`--manifest` y `--schema` se aceptan para cuando existan el Manifiesto y el JSON
Schema v1 del **Banco de tareas**; la verificación offline de ambos queda para
el ticket 02.

Calidad: `python -m pytest`, `python -m ruff check .`, `python -m ruff format
--check .` y `python -m mypy src`.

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
