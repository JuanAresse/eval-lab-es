# Reproducibilidad

Guía para generar, verificar y repetir **Corridas** de Eval-lab ES sin red ni
claves (Proveedor falso) y con la corrida real (proveedor OpenAI-compatible de
OpenCode Go). Ningún número de esta guía es una medición de modelos reales: las
cifras de la demo son del **Proveedor falso** y están marcadas como demo.

## Quick start offline (Proveedor falso)

Con Docker (la imagen se construye una vez; después la demo corre sin red ni
claves):

```bash
docker compose build
docker compose run --rm eval-lab demo
docker compose run --rm --entrypoint cat eval-lab runs/demo/report.md
```

La salida queda en el volumen nombrado `eval_runs` (`/app/runs/demo` dentro del
contenedor). La imagen usa Python 3.12 slim, usuario no root y copia `datasets/`,
`configs/` y el paquete instalado desde `pyproject.toml`; `.env`, `.env.local` y
demás secretos quedan excluidos por `.dockerignore`.

En local (Python ≥3.11):

```bash
python -m pip install -e ".[dev]"
eval-lab demo --out runs/demo
```

Equivalente con `make` (Linux, macOS o Windows con Git Bash y `make`):

```bash
make install
make demo
```

Sin `make` en Windows, corré los comandos equivalentes con `python -m ...`
(listados en [Windows sin make](#windows-sin-make)).

`eval-lab demo` es offline y determinista:

- usa `datasets/demo/banco.jsonl` (1 **Tarea** de tool calling) y
  `datasets/demo/guiones_fake.json`;
- usa el **Proveedor falso** (`fake-model`), N=3, k=`[1, 2]`, semilla `42`,
  `max_workers=1` y fecha fija `2026-12-21` (se normaliza a
  `2026-12-21T00:00:00`; se puede cambiar con `--fecha`);
- escribe `run.json`, `attempts.jsonl`, `traces.jsonl`, `report.json` y
  `report.md` en `--out` (default `runs/demo`);
- dos ejecuciones limpias con el mismo `--run-id` y el mismo checkout producen
  los mismos bytes en los cinco artefactos (mismo commit, misma fecha fija,
  mismas semillas). El reporte lleva el banner
  `DEMO — Proveedor falso, cifras no miden modelos reales`.

## Corrida con Proveedor falso

Para usar otro banco, configuración o guion, con fecha fija para reproducir
bytes:

```bash
eval-lab run --dataset datasets/demo/banco.jsonl \
  --config configs/run-openai-compatible.example.json \
  --provider fake --out runs/fake --models fake-model --n 3 --k 1,2 --seed 42 \
  --fake-script datasets/demo/guiones_fake.json --run-id demo-fake \
  --fecha 2026-12-21
```

`--manifest` y `--schema` son opcionales; si se pasa `--manifest`, `--schema` es
obligatorio y el **Manifiesto** se verifica offline antes de ejecutar. El guion
del **Proveedor falso** va por `--fake-script` y el del **Juez** falso por
`--fake-judge-script` cuando `--judge-mode` es `rep0` o `all`.

## Corrida real (OpenCode Go / OpenAI-compatible)

La corrida real necesita `OPENCODE_API_KEY` y el banco v0.1 congelado
(`datasets/v0.1/banco.jsonl` + `datasets/v0.1/manifiesto.json`, ensamblados con
`python -X utf8 scripts/ensamblar_banco_v01.py`). El objetivo `make eval` (o
`python scripts/eval_real.py`) usa `configs/run-v0.1.json` si existe; si no, el
ejemplo `configs/run-openai-compatible.example.json`. Por defecto corre la
v0.1 con salida en `runs/repro-v0.1` (ignorado por git; no sobrescribe la
evidencia publicada en `docs/reportes/v0.1/`), `run_id` `v0.1-20261221` (leído de la
config) y **sin `--fecha`**: la corrida real registra la fecha UTC real de
inicio y fin (los tests usan fechas fijas con `--fecha`). Si falta la clave
imprime `pendiente de clave OpenCode Go` y sale con código distinto de 0
**antes** de tocar la red o el banco.

```bash
# Con la clave en el entorno (o en .env.local en la raíz del repo o hasta 5 padres):
make eval
# Equivalente sin make (mismo default: runs/repro-v0.1):
python scripts/eval_real.py
# Cambiar la salida o pasar flags extra a `eval-lab run`:
make eval EVAL_OUT=runs/eval EVAL_ARGS="--models deepseek-v4.1-flash --n 3 --k 1,2 --seed 42"
```

Comando explícito de la CLI para la v0.1 (salida nueva en `runs/repro-v0.1`):

```bash
eval-lab run --dataset datasets/v0.1/banco.jsonl \
  --manifest datasets/v0.1/manifiesto.json \
  --schema datasets/schema/task.v1.schema.json \
  --config configs/run-v0.1.json \
  --provider openai-compatible --out runs/repro-v0.1 \
  --run-id v0.1-20261221
```

`docs/reportes/v0.1/` es la evidencia publicada de `v0.1-20261221` y no debe
sobrescribirse con una corrida nueva: usa otro directorio y otro `run_id`
(`make eval` ya escribe en `runs/repro-v0.1`). Tampoco uses `--resume` sobre
`docs/reportes/v0.1/` porque reescribe `run.json` con fecha y commit actuales;
para regenerar el reporte publicado, `eval-lab report --run-dir
docs/reportes/v0.1` es offline y no toca `run.json`/`attempts.jsonl`/`traces.jsonl`.

- El presupuesto se acota con `presupuesto_usd` y
  `presupuesto_por_modelo_usd` en la config o con `--budget-usd` /
  `--budget-per-model-usd`; al alcanzarlo la corrida se marca
  `incompleta_por_presupuesto` y escribe artefactos parciales. La config v0.1
  fija `presupuesto_usd: 3.0` (tope de esta corrida; Fase B: USD 5),
  `presupuesto_por_modelo_usd: 2.0` (por el precio de `kimi-k3`),
  `max_retries: 3` y `rate_limit_rpm_por_modelo: {"glm-5.4": 18.0}` (pacing de
  18 RPM para `glm-5.4` por el límite del proveedor, ~20 RPM).
- `--n`, `--k`, `--seed`, `--fecha`, `--models`, `--run-id`, `--resume` y
  `--judge-mode` (`off|rep0|all`) permiten fijar las condiciones de la corrida;
  en la v0.1 todas salen de `configs/run-v0.1.json` y pueden sobrescribirse por
  CLI (salvo `--resume`, que es un flag de reanudación). Esa config fija
  `max_workers: 6` (concurrencia de red) y Juez `gpt-5.6-luna` con alternativo
  `claude-haiku-5-5` en modo `rep0`, eligiendo por **familia** del catálogo
  (`configs/models.json`): si el modelo evaluado es de la familia del Juez (p.
  ej. `gpt-5.6-luna`), el Juez usa `claude-haiku-5-5`; el Juez nunca pertenece
  a la familia del modelo evaluado y su costo consume el tope del modelo Juez
  que responde (USD 2.0 por modelo), no el de `glm-5.4`.
- **Reanudación y persistencia incremental:** cada Intento terminado se agrega
  con **append** (lock + flush) a `attempts.jsonl` y `traces.jsonl`. Con
  `--resume` (también en `scripts/eval_real.py`/`make eval EVAL_ARGS="--resume"`)
  se validan `run_id`, `config_sha256` y `dataset.sha256` previos, se tolera
  una última línea truncada, se deduplican Intentos por
  `(modelo, task_id, repeticion)` conservando el último y se ejecutan solo los
  planes faltantes; al final los artefactos quedan en el mismo orden
  determinista que una corrida completa. Una corrida previa incompatible falla
  con error claro sin mezclar artefactos.
- `docs/reportes/v0.1/` guarda los artefactos versionados de la corrida real
  publicada (`v0.1-20261221`, 1680 Intentos) y su reporte; `runs/` queda
  ignorado por git para corridas locales (incluida la salida por defecto
  `runs/repro-v0.1` de `make eval`).
- `configs/models.json` es la tabla de precios y familias versionada (USD por
  millón de tokens); su `fuente` cita la instantánea verificable
  `docs/catalogo-opencode-go-2026-12-21.json` (`sha256_modelos_canonico`,
  `fecha_consulta_utc`, URL) y los tests comprueban que cada modelo, precio y
  `familia` coincide con la instantánea. Sin precio conocido el costo queda
  "no disponible", nunca 0.
- La clave se lee de `OPENCODE_API_KEY` en el entorno, `EVAL_LAB_ENV_FILE` o
  `.env.local` (directorio actual y hasta 5 padres). La URL base se resuelve de
  `OPENCODE_GO_BASE_URL` o del default de OpenCode Go.
- Para correr la demo/verificación dentro de Docker no hace falta clave; para
  una corrida real dentro de Docker pasá la clave solo en tiempo de ejecución
  (`docker compose run --rm -e OPENCODE_API_KEY ... eval-lab run ...`) o montá
  tu `.env.local` como archivo de solo lectura y apuntá `EVAL_LAB_ENV_FILE`.
  Nunca se copia a la imagen ni se commitea.

## Variables de entorno

| Variable | Uso | Default / notas |
| --- | --- | --- |
| `OPENCODE_API_KEY` | Secreto para `--provider openai-compatible` y `make eval`. | Sin valor en `.env.example`; nunca se imprime, loguea ni guarda en artefactos. Si falta: error `pendiente de clave OpenCode Go`. |
| `EVAL_LAB_ENV_FILE` | Ruta opcional a un archivo `.env` con `OPENCODE_API_KEY`. | Vacío. Si está definido y el archivo no existe o no define la clave, falla con error claro sin buscar `.env.local`. |
| `OPENCODE_GO_BASE_URL` | URL base OpenAI-compatible. | `https://opencode.ai/inference/go/openai/v1` (nunca `/inference/openai/v1`). |

`.env.example` documenta las tres variables sin claves reales. Copiarlo a
`.env.local` (ignorado por git) o exportar las variables en el entorno.

## Semillas

- **Semilla base**: `42` por defecto en la configuración y en la demo; se pasa
  con `--seed` o `semilla` en la config.
- **Semilla por Intento** (repetición 1-based): se deriva de forma determinista
  como `int(sha256(f"{seed}:{task_id}:{rep}").hexdigest()[:8], 16)`
  (`eval_lab_es.runner.derive_seed`). Queda registrada en cada Intento.
- **Bootstrap** de métricas: 10 000 réplicas estratificadas por categoría y
  Tarea con semilla fija por defecto `20261221`; para k=1 se reporta además
  Wilson con `z = 1.959963984540054`. El **Proveedor falso**, las herramientas
  simuladas y el **Juez** falso no usan otra fuente de azar.
- **Fecha**: `eval-lab run` usa UTC actual salvo `--fecha ISO`; `eval-lab demo`
  usa por defecto la fecha fija `2026-12-21` para que el reporte sea
  byte-a-byte reproducible (salvo que cambie el commit del checkout).
- **Reanudación**: `--resume` reutiliza la misma semilla base y la derivación
  por `(seed, task_id, rep)`; los Intentos previos conservan su semilla y los
  faltantes usan exactamente la que les corresponde, sin importar el orden de
  ejecución.

## Hashes y Manifiesto

- **JSON canónico**: claves ordenadas, sin espacios y UTF-8 sin escapar;
  `sha256_canonical` se usa para `config_sha256` y hashes de Tareas.
- **Archivos**: SHA-256 sobre bytes UTF-8 con saltos de línea normalizados a LF
  (`normalizacion: "UTF-8, saltos LF"`); `.gitattributes` fija `eol=lf` para
  que el mismo contenido en LF o CRLF dé el mismo hash.
- **Manifiesto** (`eval-lab dataset manifest`): guarda `sha256_banco`,
  `sha256_schema`, `n_tareas`, `composicion` (por categoría y origen),
  `categorias_opcionales` (categorías de Tareas con etiqueta `opcional`,
  ordenadas y únicas; `[]` si no hay), `fecha_congelamiento`, `commit`, `nota`,
  `normalizacion` y `schema_version`.
- **`run.json`**: registra `dataset.sha256`, `dataset.manifest_sha256`,
  `config_sha256`, commit corto (`git rev-parse --short HEAD` o
  `"desconocido"` fuera de git), modelos, N, k, semilla, fecha, presupuesto,
  `usage_opencode`, `usage_juez`, `costos_por_modelo_usd`,
  `costo_atribuible_intentos_usd` y estado (sin secretos).
- **`attempts.jsonl` / `traces.jsonl`**: un registro por Intento con respuesta
  cruda, tool calls, `estado_final`, `etiquetas`, `tipo_rag`, `veredicto`,
  Juez, tokens, latencia, costo y pasos; las trazas incluyen `veredicto`;
  nunca headers ni claves. Se escriben por **append** (lock + flush) durante la
  corrida y se reordenan de forma determinista al final (modelo → Tarea →
  repetición).
- **Reanudación (`--resume`)**: valida `run_id`, `config_sha256` y
  `dataset.sha256` del `run.json` previo, tolera una última línea truncada,
  omite los Intentos ya hechos y completa solo los faltantes; el resultado
  final es equivalente al de una corrida completa. `--resume` está disponible
  en `eval-lab run` y en `scripts/eval_real.py`/`make eval EVAL_ARGS="--resume"`;
  sin `run_id`/config/banco compatibles falla con error claro sin mezclar
  artefactos.
- **Métricas:** pass^k e IC usan solo Intentos `estado == "ok"` (los errores
  del proveedor y de ejecución se reportan aparte y no cuentan como fallas del
  modelo); se reportan `n_tareas_ok`/`n_intentos_ok` junto a los totales, el
  reporte agrega `por_tipo_rag` y `juez_resumen` por modelo y `juez` por Tarea,
  y los costos preferentemente salen de `usage_opencode`/`usage_juez`
  (`list_cost_usd`) con fallback al costo por Intento solo si está completo.
- **Catálogo:** `configs/models.json` guarda precios por millón y `familia`;
  su `fuente` cita `docs/catalogo-opencode-go-2026-12-21.json` con
  `sha256_modelos_canonico`, fecha de consulta y URL, verificados por tests
  (`tests/test_catalogo_modelos.py`). El Juez usa esas familias para evitar
  evaluar respuestas de su propia familia (`juez_misma_familia` si el
  alternativo comparte familia con el modelo evaluado).

Generar un Manifiesto:

```bash
eval-lab dataset manifest --dataset datasets/v0.1/banco.jsonl \
  --schema datasets/schema/task.v1.schema.json \
  --out datasets/v0.1/manifiesto.json --fecha 2026-12-21 --nota "Banco v0.1"
```

Verificar offline (schema, hashes, recuentos, composición y orden por `id`):

```bash
eval-lab dataset verify --dataset datasets/v0.1/banco.jsonl \
  --manifest datasets/v0.1/manifiesto.json \
  --schema datasets/schema/task.v1.schema.json
```

`dataset manifest` y `dataset verify` fallan con `DatasetError` si los `id` del
archivo no están estrictamente ordenados (orden estricto ascendente por orden
de líneas) o si hay duplicados; `verify` además contrasta `n_tareas`,
`composicion` y `categorias_opcionales` con lo calculado del banco. `load_tasks`
ordena por `id` en memoria, pero el archivo publicado debe estar ordenado. El ensamblador
`scripts/ensamblar_banco_v01.py` exige además la composición objetivo v0.1
(60 nuevas + 45 rag_sin + 7 vox = 112 Tareas, rango 100–150).

### Paridad JSON Schema público vs Pydantic

El JSON Schema público (`datasets/schema/task.v1.schema.json`) fortalece las
reglas expresables: condicionales de `rag_insuficiencia` según
`verificador.esperado`, límites de `setup.perfiles`/`setup.sesiones` y al menos
una expectativa en `memoria`, al menos una comprobación en `seguridad` y listas
de strings. Las validaciones cruzadas no expresables en JSON Schema las aplica
`eval-lab`/`load_tasks` al validar el banco: ids de evidencia existentes en
`setup.pasajes`; perfiles de sesiones, `memoria_inicial` y verificador
existentes en `setup.perfiles`; rango y unicidad de
`respuestas_sesion[].sesion`; subconjuntos de canarios/PII prohibidos respecto
de `setup`; `json_schema` válido (draft 2020-12) y `valores_esperados` conforme
a ese schema; textos no vacíos y longitudes; y detección de ids duplicados.

Mientras el banco v0.1 no esté ensamblado, `make verify-dataset` avisa que
faltan `datasets/v0.1/banco.jsonl` y/o `manifiesto.json` y valida
`datasets/demo/banco.jsonl` contra el schema v1 (exit 0). En este repo el banco
v0.1 ya está congelado y se reensambla de forma reproducible con
`python -X utf8 scripts/ensamblar_banco_v01.py`; el ensamblador valida las
fuentes, rechaza ids duplicados, ordena por `id`, escribe `banco.jsonl` y
`manifiesto.json` y corre `eval-lab dataset verify`. En CI, el workflow
`.github/workflows/ci.yml` verifica el Manifiesto v0.1 (o el de la demo si el
banco no existiera como smoke offline). Condiciones, composición y hashes
vigentes: [`docs/evaluacion-v0.1.md`](evaluacion-v0.1.md).

## Regenerar el reporte sin red

`eval-lab report` lee `run.json` y `attempts.jsonl` del directorio de corrida
(y `calibracion.json` si existe) y reescribe `report.json` y `report.md` de
forma determinista, sin llamar al Proveedor ni al Juez:

```bash
eval-lab report --run-dir runs/demo
eval-lab report --run-dir runs/demo --out-dir runs/demo-regenerado
```

Con el mismo `run.json` y `attempts.jsonl`, los bytes de `report.json` y
`report.md` son idénticos a los originales.

Para insertar los resultados reales en el bloque del README entre
`<!-- RESULTADOS-V01:INICIO -->` y `<!-- RESULTADOS-V01:FIN -->` (lee
`docs/reportes/v0.1/report.json` y `calibracion.json` junto a él si existe):

```bash
python scripts/actualizar_readme_v01.py
# Verificar sin escribir (CI): exit 0 si está sincronizado, 1 si está desactualizado
python scripts/actualizar_readme_v01.py --check
```

Sin `report.json`, el generador deja el bloque marcado explícitamente como
«pendiente de corrida» y no inventa cifras. Con la corrida real y la
calibración humana integrada, la tabla se regenera desde el JSON y es
determinista (mismas entradas → mismos bytes).

## Docker: tests y verificación offline

La imagen incluye las dependencias de desarrollo (`.[dev]`), `tests/`,
`datasets/`, `configs/` y `scripts/`, y corre como usuario `evallab` (UID 10001,
no root). Comandos útiles:

```bash
docker compose run --rm --entrypoint python eval-lab -m pytest -q
docker compose run --rm --entrypoint python eval-lab -m ruff check .
docker compose run --rm --entrypoint python eval-lab -m ruff format --check .
docker compose run --rm --entrypoint python eval-lab -m mypy src
docker compose run --rm --entrypoint sh eval-lab -c "\
  eval-lab dataset manifest --dataset datasets/demo/banco.jsonl \
    --schema datasets/schema/task.v1.schema.json --out /tmp/manifiesto-demo.json \
    --fecha 2026-12-21 --nota demo && \
  eval-lab dataset verify --dataset datasets/demo/banco.jsonl \
    --manifest /tmp/manifiesto-demo.json \
    --schema datasets/schema/task.v1.schema.json"
```

El volumen `eval_runs` persiste `runs/` entre invocaciones de `docker compose
run`; para leer un reporte en el host:

```bash
docker compose run --rm --entrypoint cat eval-lab runs/demo/report.md
```

## Windows sin make

En Windows suele no haber `make` instalado. Los comandos equivalentes (CMD,
PowerShell o Git Bash) son:

| Objetivo `make` | Comando equivalente |
| --- | --- |
| `make install` | `python -m pip install -e ".[dev]"` |
| `make test` | `python -m pytest -q` |
| `make lint` | `python -m ruff check .` |
| `make format-check` | `python -m ruff format --check .` |
| `make typecheck` | `python -m mypy src` |
| `make verify-dataset` | ver receta en `Makefile` (verifica v0.1 si existe o valida la demo) |
| `make demo` | `python -m eval_lab_es demo --out runs/demo` |
| `make eval` | `python scripts/eval_real.py` (default de salida: `runs/repro-v0.1`; no sobrescribe `docs/reportes/v0.1/`) |
| `make ci` | `make test lint format-check typecheck demo` (encadenar los cinco comandos) |

En PowerShell con entorno virtual o paquete instalado, `eval-lab demo --out
runs/demo` equivale a `python -m eval_lab_es demo --out runs/demo`.

## CI (GitHub Actions)

`.github/workflows/ci.yml` corre en `push` y `pull_request`:

- job `calidad`: checkout, Python 3.12, `pip install -e ".[dev]"`, `pytest`,
  `ruff check`, `ruff format --check`, `mypy src`, verificación offline del
  Manifiesto v0.1 (o del Manifiesto de la demo si el banco aún no existe),
  verificación de que el bloque de resultados del README está sincronizado
  (`python scripts/actualizar_readme_v01.py --check`) y smoke de
  `eval-lab demo --out runs/demo` con verificación del banner;
- job `docker`: `docker build` y smoke de la demo offline con `docker compose
  run`.

Ningún test ni la demo requieren secretos ni red (aparte de instalar
dependencias y construir la imagen). El workflow no referencia
`OPENCODE_API_KEY`.

## Qué NO se commitea

`.gitignore` excluye:

- `.env`, `.env.local`, `.env.*.local` y cualquier clave o archivo de entorno
  local;
- `/runs/` (artefactos de corridas: `run.json`, `attempts.jsonl`,
  `traces.jsonl`, reportes, calibración local);
- `judge_cache.jsonl` (caché de veredictos del Juez);
- cachés y temporales (`__pycache__/`, `.pytest_cache/`, `.ruff_cache/`,
  `.mypy_cache/`, `.venv/`, `dist/`, `build/`, `.scratch/tmp/`, `tmp/`).

`docs/reportes/v0.1/` no se ignora: contiene los artefactos y reportes
versionados de la corrida real publicada (`v0.1-20261221`, 1680 Intentos,
estado `completa`). Una corrida nueva escribe por defecto en `runs/repro-v0.1`
(ignorado) para no truncar esa evidencia; si se corre sobre `docs/reportes/v0.1`
sin `--resume`, el runner vacía `attempts.jsonl` y `traces.jsonl`.

Los secretos nunca se escriben en `run.json`, `attempts.jsonl`, `traces.jsonl`,
reportes, logs ni errores; la clave se lee solo en memoria al construir el
cliente OpenAI-compatible.

## Límites

- La reproducibilidad byte-a-byte aplica al **Proveedor falso** con el mismo
  commit, `--run-id`, `--fecha` y datos. En Docker el commit puede figurar como
  `desconocido` porque `.git` no se copia a la imagen.
- Las corridas reales contra modelos no son bit-a-bit reproducibles aunque se
  fijen semilla y temperatura: el proveedor puede cambiar, hay latencia real y
  costos variables. El manifiesto, los hashes y `run.json` permiten auditar las
  condiciones exactas de una corrida registrada.
- Las cifras del Proveedor falso demuestran el flujo y no miden modelos reales;
  no se deben mezclar con resultados de modelos.
