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

`--manifest` y `--schema` se aceptan para correr contra un **Banco de tareas**
congelado: si se pasa `--manifest`, `--schema` es obligatorio y el
**Manifiesto** se verifica offline antes de ejecutar la **Corrida**.

## Banco de tareas: schema, manifiesto y verificación offline

El contrato público de **Tarea** v1 (las cinco categorías) está en
`datasets/schema/task.v1.schema.json` (JSON Schema draft 2020-12) y espejado por
los modelos Pydantic de `eval_lab_es.schemas`.

Para congelar un **Banco de tareas** (JSONL) y generar su **Manifiesto**:

```bash
eval-lab dataset manifest --dataset ruta/banco.jsonl \
  --schema datasets/schema/task.v1.schema.json \
  --out ruta/manifiesto.json --fecha 2026-12-21 --nota "Banco v0.1"
```

Para verificarlo offline (schema, hashes, recuentos, composición y orden de
carga por `id`):

```bash
eval-lab dataset verify --dataset ruta/banco.jsonl --manifest ruta/manifiesto.json \
  [--schema datasets/schema/task.v1.schema.json]
```

Los hashes SHA-256 son canónicos: se calculan sobre los bytes UTF-8 con saltos
de línea normalizados a LF (`normalizacion: "UTF-8, saltos LF"`), de modo que el
mismo contenido en LF o CRLF produce el mismo hash. `.gitattributes` fija
`eol=lf` para mantenerlo estable entre sistemas. La carga de Tareas valida
contra Pydantic y contra el JSON Schema, rechaza ids duplicados y devuelve las
Tareas ordenadas por `id`.

Semillas fijas: la semilla base de una **Corrida** se pasa con `--seed`
(la demo usa `42`). La semilla de cada **Intento** se deriva de forma
determinista con repetición 1-based:
`int(sha256(f"{seed}:{task_id}:{rep}").hexdigest()[:8], 16)` (ver
`eval_lab_es.runner.derive_seed`). El muestreo y las APIs simuladas no usan
otras fuentes de azar.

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
- Banco de tareas, schema, manifiestos y reportes: CC-BY-4.0 (texto completo en
  `LICENSE-DATASET` y política de atribución en `ATTRIBUTION.md`; ver
  `docs/adr/0001-licencias-codigo-mit-datos-cc-by-4.md`).
