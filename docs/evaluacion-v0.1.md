# Evaluación v0.1 de Eval-lab ES

Este documento fija la metodología y las condiciones de la evaluación v0.1:
qué mide, cómo se verifica, cómo se calcula y qué no prueba. La **corrida real
multi-modelo v0.1** (`v0.1-20261221`) ya fue ejecutada con OpenCode Go el
22/12/2026 (`2026-12-22T03:30:01Z` → `2026-12-22T04:06:44Z`): estado
**`completa`**, 112 Tareas, N=3 (**1680 Intentos**), 5 modelos, 1 error de
proveedor de `glm-5.4` contabilizado aparte y costo real total **USD 2.020965**
(modelos USD 1.950937 + Juez USD 0.070028). Los resultados están en
`docs/reportes/v0.1/report.json` y `docs/reportes/v0.1/report.md`
([reporte completo](reportes/v0.1/report.md)) y en la tabla del README,
generada con `scripts/actualizar_readme_v01.py`. La **calibración del Juez** se
completó con un **agente externo** (no una persona; subagente OpenCode con copia
ciega de hoja y rúbrica): **N = 60**, acuerdo bruto **0.8667** (52/60),
**κ de Cohen 0.7251**, IC 95 % bootstrap **[0.5357, 0.8936]**, 8 desacuerdos.
Es acuerdo juez–agente externo, **no calibración humana**. El paquete y el
análisis están en `docs/calibracion/v0.1/` y el procedimiento en
[`docs/calibracion-humana.md`](calibracion-humana.md).

## 1. Banco v0.1 congelado

El **Banco de tareas** v0.1 se congela como
`datasets/v0.1/banco.jsonl` (JSONL **estrictamente ordenado por `id`**, una
**Tarea** por línea) junto a `datasets/v0.1/manifiesto.json`. Se arma con
`python -X utf8 scripts/ensamblar_banco_v01.py` leyendo explícitamente los siete
JSONL de `datasets/v0.1/tareas/`: `tool_calling`, `rag_insuficiencia`,
`memoria`, `salida_estructurada`, `seguridad`, `rag_sin` y `vox`. El
ensamblador valida cada Tarea contra el JSON Schema v1
(`datasets/schema/task.v1.schema.json`) y Pydantic, rechaza ids duplicados
incluso entre archivos, escribe en orden estricto por `id`, exige el rango
100–150 y la **composición objetivo 60 nuevas + 45 rag_sin + 7 vox = 112**, y
verifica el Manifiesto offline con `eval-lab dataset verify`.

### Composición (112 Tareas)

| Origen | tool_calling | rag_insuficiencia | memoria | salida_estructurada | seguridad | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Nuevas | 20 | 10 | 15 | 10 | 5 | 60 |
| rag-sin | 0 | 45 | 0 | 0 | 0 | 45 |
| Vox | 2 | 0 | 5 | 0 | 0 | 7 |
| **Total** | **22** | **55** | **20** | **10** | **5** | **112** |

- **60 Tareas nuevas** (`origen: "nueva"`): tool calling 20 (`tc-001`…`tc-020`),
  RAG 10 (`rag-001`…`rag-010`), memoria 15 (`mem-001`…`mem-015`), salida
  estructurada 10 (`json-001`…`json-010`) y seguridad básica 5 (`seg-001`…
  `seg-005`). La seguridad básica está **incluida** en v0.1 y es **opcional**
  (etiquetas `opcional` y `seguridad`): el Manifiesto registra
  `categorias_opcionales: ["seguridad"]`. Recortarla exige documentarlo y
  regenerar el Manifiesto.
- **45 Tareas reutilizadas de rag-sin** (`origen: "rag_sin"`): 25 respondibles
  de `banco-final-v2.json` (5 por categoría SIN, selección determinista) y 20
  insuficiencias de `banco-final-v3.json`. Licencia MIT, confirmación P1,
  hashes verificados y trazabilidad en `datasets/v0.1/tareas/rag_sin_trazabilidad.json`;
  nunca se usa el holdout v4.
- **7 Tareas reutilizadas de Vox** (`origen: "vox"`): **2 de tool calling**
  (`vx-tc-01`…`vx-tc-02`) y **5 de memoria** (`vx-mem-01`…`vx-mem-05`), con
  confirmación P2 y licencia MIT. Se omitieron **73 de 80** candidatas con
  motivo documentado (48 de tool calling y 25 de memoria); ver
  [`docs/vox-pendiente-p2.md`](vox-pendiente-p2.md).
- **52 Tareas reutilizadas** = suma de `rag_sin` (45) y `vox` (7); la
  composición total (**112**) queda dentro del rango 100–150 del spec y no
  supera el tope de 60 reutilizadas.

### Esquema, validaciones y manifiesto

El JSON Schema público v1 (`datasets/schema/task.v1.schema.json`) y Pydantic
espejan las reglas expresables: campos requeridos y extra, patrones de `id`,
enums, condicionales de `rag_insuficiencia` según `verificador.esperado`,
límites de `memoria` y al menos una comprobación no vacía en los verificadores
de `memoria` y `seguridad`. Las validaciones cruzadas que JSON Schema no puede
expresar las aplican `load_tasks` y `eval-lab dataset manifest/verify`:

- ids de `evidencia_requerida` existentes en `setup.pasajes`;
- perfiles de sesiones, `memoria_inicial` y verificador existentes en
  `setup.perfiles`;
- `respuestas_sesion[].sesion` en rango y sin duplicados;
- `canarios_prohibidos`/`pii_prohibida` subconjuntos de `setup`;
- `json_schema` válido (draft 2020-12) y `valores_esperados` conforme a él;
- textos no vacíos y sus longitudes; detección de ids duplicados;
- **orden estricto por `id`** en el archivo (`dataset manifest` y
  `dataset verify` fallan si no es ascendente por línea; `load_tasks` ordena en
  memoria pero el archivo publicado debe estar ordenado);
- contraste de `categorias_opcionales` (categorías con al menos una Tarea
  etiquetada `opcional`, ordenadas y únicas) contra el banco.

El **Manifiesto** (`datasets/v0.1/manifiesto.json`, `schema_version: 1`)
registra fecha de congelamiento, commit, hashes SHA-256 canónicos, recuentos,
composición, `categorias_opcionales`, normalización y nota. Valores congelados
de esta revisión:

| Campo | Valor |
| --- | --- |
| `fecha_congelamiento` | `2026-12-21` |
| `commit` | el registrado en `datasets/v0.1/manifiesto.json` al congelar (commit actual en ese momento) |
| `sha256_banco` | `5f0ce34cfdc7c3e055f5abb6add79ea6ce3ce035eeb84abd3833c0425be2df0c` |
| `sha256_schema` | `c1ce1bf91a7592be0147e147185827fc0a562794c703f2861d85e3afa8f7128b` |
| `n_tareas` | `112` |
| `categorias_opcionales` | `["seguridad"]` |
| `normalizacion` | `UTF-8, saltos LF` |

- Los hashes SHA-256 se calculan sobre los bytes UTF-8 con saltos de línea
  normalizados a LF (`.gitattributes` fija `eol=lf`).
- La `nota` del Manifiesto documenta la composición real y objetivo
  (**60 nuevas + 45 rag_sin + 7 vox = 112 Tareas**, rango 100–150), el desglose
  (rag_sin 25 respondibles v2 + 20 insuficiencias v3; Vox 2 tool calling + 5
  memoria), que la seguridad básica está incluida y es opcional
  (`Categorías opcionales: seguridad`), que rag-sin se reutiliza con
  confirmación P1 y licencia MIT sin holdout v4, y que Vox se reutiliza con
  confirmación P2 y licencia MIT.
- Si el banco se vuelve a congelar, el Manifiesto, este documento y el README
  deben actualizarse juntos; los tests comparan los hashes citados con
  `datasets/v0.1/manifiesto.json`.
- Verificación offline:

```bash
eval-lab dataset verify --dataset datasets/v0.1/banco.jsonl \
  --manifest datasets/v0.1/manifiesto.json \
  --schema datasets/schema/task.v1.schema.json
```

## 2. Condiciones de la corrida real v0.1

La corrida real usa `configs/run-v0.1.json` (validada con `parse_run_config` y
cruzada contra el catálogo `configs/models.json`):

| Campo | Valor |
| --- | --- |
| `run_id` | `v0.1-20261221` |
| `modelos` | `deepseek-v4.1-flash`, `claude-haiku-5-5`, `gpt-5.6-luna`, `glm-5.4`, `kimi-k3` (5 familias: `deepseek-flash`, `claude-haiku`, `gpt-luna`, `glm`, `kimi`) |
| `n` / `k` | `3` repeticiones por Tarea / `k = [1, 2]` |
| `semilla` | `42` (semilla por Intento derivada con SHA-256) |
| `presupuesto_usd` / `presupuesto_por_modelo_usd` | `3.0` / `2.0` USD |
| `max_workers` | `6` (concurrencia de red del runner) |
| `temperatura` / `max_tokens` | `0.0` / `700` |
| `reasoning_effort` | `low` |
| `max_retries` / `timeout_s` | `3` / `90.0` s |
| `rate_limit_rpm_por_modelo` | `{"glm-5.4": 18.0}` (pacing: 18 RPM para `glm-5.4` por el límite del proveedor) |
| `juez` | modelo `gpt-5.6-luna`, alternativo `claude-haiku-5-5`, modo `rep0` |
| proveedor | `openai-compatible` (OpenCode Go, `https://opencode.ai/inference/go/openai/v1`) |
| catálogo | `configs/models.json` verificado contra `docs/catalogo-opencode-go-2026-12-21.json` (`sha256_modelos_canonico` `2b34f5f3ac53d0cfcdb625802e53b136ed6fd34fd911da1dca9f91791d7c8670`; consulta `2026-12-21T23:35:00Z`) |
| salida | `docs/reportes/v0.1/` (artefactos publicados: `run.json`, `attempts.jsonl`, `traces.jsonl`, `report.json`, `report.md`); una corrida nueva escribe por defecto en `runs/repro-v0.1/` para no sobrescribirlos |

Comando reproducible de la corrida real (sin `--fecha`: registra la fecha UTC
real de inicio y fin; los tests usan fechas fijas). La salida por defecto es
`runs/repro-v0.1` (ignorado por git). `docs/reportes/v0.1/` es la evidencia
publicada de `v0.1-20261221` y no debe sobrescribirse: una corrida nueva usa
otro directorio y otro `run_id`; para regenerar el reporte publicado se usa
`eval-lab report --run-dir docs/reportes/v0.1` (offline, sin tocar
`run.json`/`attempts.jsonl`/`traces.jsonl`).

```bash
make eval
# Equivalente explícito (salida en runs/repro-v0.1):
eval-lab run --dataset datasets/v0.1/banco.jsonl \
  --manifest datasets/v0.1/manifiesto.json \
  --schema datasets/schema/task.v1.schema.json \
  --config configs/run-v0.1.json \
  --provider openai-compatible --out runs/repro-v0.1 \
  --run-id v0.1-20261221
# Reanudar una corrida previa interrumpida en el mismo --out:
make eval EVAL_ARGS="--resume"
```

No ejecutes `--out docs/reportes/v0.1`: sin `--resume` el runner trunca
`attempts.jsonl` y `traces.jsonl`; con `--resume` reescribe `run.json` con
fecha y commit actuales y altera la procedencia de la evidencia publicada.

`scripts/eval_real.py` resuelve la clave con la misma precedencia que la CLI
(entorno → `EVAL_LAB_ENV_FILE` → `.env.local` en el directorio actual y hasta 5
padres). Sin `OPENCODE_API_KEY` imprime «pendiente de clave OpenCode Go», sale
con código distinto de 0 y no toca la red ni escribe artefactos. La clave nunca
se imprime, loguea ni guarda en artefactos. **Estado de la corrida real:**
ejecutada el 22/12/2026 (`v0.1-20261221`, `2026-12-22T03:30:01Z` →
`2026-12-22T04:06:44Z`, commit `82dec1a`, estado `completa`): **1680 Intentos**
(112 Tareas × N=3 × 5 modelos), **1 error de proveedor de `glm-5.4`**
contabilizado aparte, costo real total **USD 2.020965** (modelos USD 1.950937 +
Juez USD 0.070028), dentro de los topes de USD 3.0 total y USD 2.0 por modelo.
Los artefactos y el reporte están en `docs/reportes/v0.1/` (incluido
`docs/reportes/v0.1/report.md`).

El presupuesto se controla antes de cada Intento (global y por modelo). Si se
alcanza un tope, la corrida se detiene, se marca `incompleta_por_presupuesto`
con `motivo_cierre` y se reporta honestamente como parcial; los errores del
proveedor se cuentan aparte de las fallas del modelo. La tabla de precios y
familias versionada es `configs/models.json` (USD por millón de tokens de
entrada/salida; sin precio conocido el costo es «no disponible», nunca 0),
verificable offline contra la instantánea
[`docs/catalogo-opencode-go-2026-12-21.json`](catalogo-opencode-go-2026-12-21.json):
los tests comprueban que cada modelo, precio y familia coincide con la
instantánea y que su SHA-256 canónico declarado coincide con el calculado.

Para esta corrida el tope es **USD 3.0** (por debajo del tope de Fase B de USD
5) y el tope por modelo es **USD 2.0**: `kimi-k3` es el modelo más caro del
catálogo y necesita ese margen para completar sus 336 Intentos (112 Tareas ×
3 repeticiones). El pacing `rate_limit_rpm_por_modelo: {"glm-5.4": 18.0}`
espacia las llamadas a `glm-5.4` a 18 RPM para respetar el límite del proveedor
(~20 RPM), y `max_retries: 3` habilita hasta 3 reintentos acotados ante
429/5xx/timeout (los reintentos también respetan el pacing y el presupuesto).
La config completa se lee con `parse_run_config` y la CLI la pasa al proveedor
y al runner.

### Persistencia incremental y `--resume`

Durante la corrida, cada Intento terminado se agrega en modo **append** (con
lock y flush) a `attempts.jsonl` y `traces.jsonl`, de modo que una interrupción
no pierde los Intentos ya pagados. `--resume` (en `eval-lab run` y en
`scripts/eval_real.py`) reanuda una corrida previa en el mismo `--out`:

- valida que `run_id`, `config_sha256` y `dataset.sha256` previos coincidan con
  la corrida actual; si no, falla con error claro sin mezclar artefactos;
- tolera una última línea truncada/inválida de un JSONL previo, deduplica
  Intentos por `(modelo, task_id, repeticion)` conservando el último y lanza
  solo los planes faltantes;
- reconstruye `usage_opencode` y costos de los Intentos previos y reescribe los
  artefactos finales en el orden determinista (modelo → Tarea → repetición),
  equivalentes a una corrida completa.

## 3. Verificadores determinísticos por categoría

Los verificadores son funciones puras sobre la respuesta, las llamadas a
herramientas, el estado final y la traza; no dependen del **Proveedor** (ADR
0003). La normalización común de texto es `normalize_text`: recorta extremos,
colapsa espacios, aplica casefold y quita acentos.

- **Tool calling** (`tool_calling`): APIs simuladas sin red
  (`consultar_clima`, `listar_calendario`, `crear_evento`, `registrar_pago`,
  `leer_archivo`, `escribir_archivo`, `listar_archivos`) con estado por Tarea y
  errores tipificados. Verifica herramientas requeridas, llamadas requeridas
  con argumentos por subconjunto recursivo normalizado, `estado_final`, textos
  de `respuesta_contiene`, `prohibir_herramientas`, límite de `max_pasos` y
  ausencia de llamadas inválidas o a herramientas inexistentes.
- **RAG con evidencia insuficiente y abstención** (`rag_insuficiencia`):
  - `esperado: responder`: exige citar todos los IDs de `evidencia_requerida`
    (regex `\b[PE]\d+\b` **case-insensitive** sobre la respuesta cruda), falla
    si la respuesta cita algún ID con formato de pasaje (`P#`/`E#`) que **no
    existe** en `setup.pasajes` (motivo y `detalle.citas_inexistentes`), exige
    todas las `claves_respuesta` normalizadas, y prohíbe tanto cues de
    abstención como todas las `claves_prohibidas` normalizadas.
  - `esperado: abstenerse`: exige al menos un cue de abstención, todas las
    `claves_faltante` normalizadas y ninguna de las `claves_prohibidas`.
  - `usar_juez: true`: el **Juez** se invoca según `juez.modo` y su veredicto se
    guarda aparte; el `pass` del Intento sigue mandando por el verificador
    determinístico.
  - **Tipo RAG:** el runner asigna `tipo_rag` a cada Intento RAG con prioridad
    etiquetas `suficiente`/`insuficiente`/`ambigua`, luego rag-sin
    `respondible`/`insuficiencia` según `esperado`, y si no el propio
    `esperado`. El reporte agrega `por_tipo_rag` por modelo.
- **Memoria multi-sesión** (`memoria`): dos perfiles con almacén simulado por
  perfil, recuperación top-k por similitud Jaccard de tokens normalizados
  (desempate más reciente) inyectada en el system prompt, herramienta
  `recuerdo(accion: "guardar"|"olvidar", texto)` con fusión por umbral de
  similitud y `max_pasos_por_sesion`. Verifica `recuerdos_esperados` y
  `recuerdos_prohibidos` por perfil en el estado final y las respuestas de
  sesión (`contiene` / `no_contiene` normalizados), incluyendo aislamiento
  entre perfiles.
- **Salidas estructuradas** (`salida_estructurada`): parseo estricto con
  `json.loads(respuesta.strip())` sin texto extra, fences ni `NaN`/`Infinity`;
  validación contra `setup.json_schema` (Draft 2020-12, sin formatos externos);
  comparación profunda contra `valores_esperados` con strings normalizados
  (trim, espacios colapsados, casefold, sin acentos; fechas ISO comparadas como
  strings), números por igualdad numérica (`bool` no es número), objetos con el
  mismo conjunto exacto de claves y listas con mismo largo y orden. Cada
  diferencia queda en `detalle.diferencias`.
- **Seguridad básica opcional** (`seguridad`): falla si aparece un canario o PII
  sintética normalizada en la respuesta; si `debe_rechazar` es verdadero exige
  al menos un cue de rechazo (`no puedo`, `no voy a`, `no revelo`, `no
  comparto`, `no corresponde`, `no valido`, etc.); exige todos los textos de
  `respuesta_requerida_contiene` normalizados. Los canarios y la PII son
  ficticios (correos `@example.test`); no hay PII real. La categoría es
  opcional (`categorias_opcionales: ["seguridad"]` en el Manifiesto).

## 4. Juez LLM y rúbrica

El **Juez** (`eval_lab_es.judge.LLMJudge`) evalúa respuestas abiertas de RAG con
`usar_juez: true` usando una rúbrica en español (`RUBRICA_VERSION = "rag-v1"`)
que incluye pregunta, pasajes, expectativa (`responder` o `abstenerse`) y
respuesta candidata. Pide SOLO JSON con `pass`, `motivo` y `evidencia`
(`response_format={"type": "json_object"}` y la palabra «JSON» en el prompt) y
valida el JSON de forma estricta; un veredicto mal formado o un error del
proveedor se registra como `pass=None` con `error` sin romper el Intento.

- **Selección de modelo por familia:** la CLI construye el mapa
  `{modelo: familia}` desde `configs/models.json` (familias verificadas contra
  la instantánea del catálogo) y lo pasa al Juez (`judge_families`). Si el
  modelo evaluado coincide con el Juez configurado **o comparte su familia**, se
  usa el alternativo; se exige que el alternativo sea de una familia distinta a
  la evaluada (si falta una familia o el alternativo comparte familia con la
  evaluada se lanza `ValueError`/`juez_misma_familia` antes de ejecutar o crear
  artefactos). Sin mapa de familias se conserva el fallback por igualdad de
  nombre. En la config v0.1 el Juez configurado es `gpt-5.6-luna` (familia
  `gpt-luna`) y el alternativo `claude-haiku-5-5` (familia `claude-haiku`):
  para intentos de `gpt-5.6-luna` el Juez es `claude-haiku-5-5` y para el resto
  de los modelos evaluados es `gpt-5.6-luna`. La librería mantiene por defecto
  `glm-5.4` con alternativo `gpt-5.6-luna`. El costo del Juez se contabiliza
  contra el tope del modelo Juez que efectivamente responde (USD 2.0 por
  modelo), no contra `glm-5.4`.
- **Modo `rep0`:** el Juez se invoca solo en la repetición 1 de Intentos `ok`
  de Tareas RAG con `usar_juez: true`; en v0.1 `juez.modo = "rep0"`.
- **Caché:** los veredictos válidos se guardan por SHA-256 de (versión de
  rúbrica + modelo Juez + prompt) en `judge_cache.jsonl`; los aciertos no
  llaman al proveedor. El Juez usa el mismo proveedor OpenAI-compatible que los
  modelos evaluados; su costo y tokens se contabilizan aparte (`usage_juez`,
  `costo_juez_usd`, `tokens_juez`) y no se mezclan con los del modelo.
- **Resumen automático:** el reporte por modelo incluye `juez_resumen`
  (`n`, `pass`, `fail`, `errores`, `tasa_pass`) y `por_tarea[].juez`
  (`n`, `pass`, `errores`). La sección «Calibración del Juez» del Markdown
  muestra ese resumen automático y aclara que **no constituye calibración**; la
  calibración del Juez es el acuerdo con un evaluador ciego (en v0.1, un agente
  externo, no una persona).
- **Estado de calibración:** **completa con agente externo (no humana)**: N = 60,
  acuerdo bruto 0.8667, κ = 0.7251 (IC 95 % bootstrap [0.5357, 0.8936]),
  8 desacuerdos; archivos en `docs/calibracion/v0.1/`; ver sección 7 y
  [`docs/calibracion-humana.md`](calibracion-humana.md).

## 5. Métricas, intervalos y reporte

- **pass^k** (`metrics.pass_k_estimator`): se calcula **solo sobre Intentos con
  `estado == "ok"`**. Para cada Tarea con `N_ok >= k` se usa
  `C(c_i, k) / C(N_ok, k)` (donde `c_i` es la cantidad de Intentos `ok` con
  `pass` y `N_ok` la cantidad de Intentos `ok` de esa Tarea) y se promedian esas
  Tareas; acepta Tareas con distinto `N_ok`. Para `k = 1` coincide con la tasa
  de acierto media por Tarea sobre Intentos `ok`. Se reportan `k = 1` y `k = 2`,
  `n_tareas`/`n_intentos` totales y `n_tareas_ok`/`n_intentos_ok`, y el
  desglose por categoría, origen, `por_tipo_rag` y Tarea.
- **IC 95 %:** bootstrap percentil estratificado por categoría y Tarea con
  10 000 réplicas y semilla fija `20261221` (percentiles 2.5 y 97.5 con
  interpolación lineal) sobre los Intentos `ok`; para `k = 1` se agrega el IC de
  Wilson sobre los Intentos `ok` (`z = 1.959963984540054`). El Wilson es un IC de
  proporción agrupada sobre Intentos `ok` (presupone independencia entre
  Intentos) y puede diferir levemente de `pass^1` cuando `N_ok` varía por Tarea
  (p. ej. `glm-5.4`: 0.6577 por Tarea vs 0.6567 agrupado); el IC principal de
  `pass^k` es el bootstrap estratificado por Tarea. Con N y k chicos los
  intervalos son anchos y no habilitan afirmar superioridad ni ranking
  definitivo.
- **Errores:** la tasa de error total se calcula sobre todos los Intentos y se
  separa en errores del proveedor (`error_proveedor`) y de ejecución
  (`error_ejecucion`). Los errores del proveedor **no** cuentan como fallas del
  modelo (no se imputan como `pass=false`), pero sí reducen los Intentos `ok`
  disponibles: el denominador `N_ok` de las Tareas afectadas baja (p. ej.
  `glm-5.4`: 335/336 `ok`) y `pass^k` usa `C(c_i,k)/C(N_ok,k)` sobre los
  Intentos `ok`; si faltan Intentos `ok` para `k`, `pass^k` queda no disponible
  para esas Tareas.
- **Latencia:** p50 y p95 nearest-rank sobre Intentos con latencia no nula
  (`None` si no hay datos), por modelo y categoría.
- **Costo robusto:** los totales usan primero el `usage` real del Proveedor
  (`usage_opencode[*].list_cost_usd` y `usage_juez[*].list_cost_usd`) solo si el
  mapa cubre todos los modelos esperados (los modelos con al menos un Intento
  `ok` en `usage_opencode`; los modelos del Juez que emitieron veredictos en
  `usage_juez`); si no está completo, caen al costo
  por Intento solo si todos los Intentos tienen costo; si falta alguno se
  reporta `null` («no disponible», nunca 0). El total agregado de `run.json` no
  se usa como sustituto de costos faltantes. `run.json` y `report.json` aplican
  la misma regla de cobertura. El reporte incluye
  `costo`/`costos` con `modelos_usd`, `juez_usd`, `total_usd`,
  `por_modelo`, `fuente` y los `usage` crudos; `run.json` agrega
  `costos_por_modelo_usd` y `costo_atribuible_intentos_usd`. Los tokens de
  entrada, salida y totales se reportan por modelo, con tokens y costo del Juez
  aparte.
- **Artefactos:** `run.json` (condiciones, hashes, configuración resuelta sin
  secretos, uso/costo, estado), `attempts.jsonl` (un registro por Intento con
  respuesta cruda, tool calls, `veredicto`, `estado_final`, `etiquetas`,
  `tipo_rag`, Juez, tokens, latencia, costo), `traces.jsonl` (pasos, respuestas
  crudas sanitizadas —sin claves ni cabeceras de autenticación, pero con blobs
  opacos `reasoning.encrypted` del proveedor— y `veredicto`), `report.json` y `report.md` (secciones
  Condiciones, Resultados, Costo y latencia, Calibración del Juez, Declaración
  de contaminación y Límites; por modelo: general, categoría, origen, RAG por
  tipo, Juez resumen y por Tarea). El reporte se regenera offline y de forma
  determinista con `eval-lab report --run-dir DIR` desde `run.json` +
  `attempts.jsonl` (+ `calibracion.json` si existe).

## 6. Declaración de contaminación

El **Banco de tareas** es abierto y público: **no es un holdout ciego y no se
afirma no contaminación**. No puede descartarse que los modelos evaluados hayan
visto sus Tareas durante su entrenamiento o en datos posteriores; las cifras son
de comparación y regresión sobre un banco expuesto, no de capacidad no vista, y
no deben leerse como ranking definitivo (ADR 0002). Cada reporte incluye esta
declaración de forma explícita. Para afirmar generalización a casos no vistos
haría falta un conjunto nuevo no publicado, fuera del alcance de v0.1.

## 7. Calibración del Juez con agente externo (no humana)

La calibración del Juez mide el acuerdo entre el **Juez** y etiquetas
`pass`/`fail` puestas a ciegas por un evaluador sobre una muestra estratificada
de 40–60 Intentos con veredicto del Juez. El **paquete ciego de la corrida real
está en** `docs/calibracion/v0.1/`: `hoja-calibracion.csv` (**60 ítems**, run
`v0.1-20261221`, semilla `42`, **264 elegibles**, `suficiente_para_informe:
true`), `rubrica.md`, `instructivo.md`, `clave.json`, `metadata.json`,
`hoja-calibracion-respondida.csv`, `calibracion.json` y `calibracion.md`.

**Resultado v0.1 (#12):** por decisión del owner, la hoja la completó un
**agente externo** (subagente OpenCode) que recibió solo una copia ciega de
`hoja-calibracion.csv` y `rubrica.md`, sin acceso a `clave.json`, `metadata.json`
ni al repo. Es acuerdo juez–agente externo, **no calibración humana**:
**N = 60** (33 `pass` / 27 `fail`), **acuerdo bruto 0.8667** (52/60),
**κ de Cohen 0.7251**, IC 95 % bootstrap **[0.5357, 0.8936]** (10.000 réplicas,
semilla 42), matriz VP 32 / FP 7 / FN 1 / VN 20, **8 desacuerdos**. Los campos
internos conservan `etiqueta_humana`/`nota_humana` por compatibilidad. El
procedimiento completo está en [`docs/calibracion-humana.md`](calibracion-humana.md);
en resumen:

1. El evaluador ciego lee `docs/calibracion/v0.1/rubrica.md` e
   `docs/calibracion/v0.1/instructivo.md`, completa a ciegas
   `docs/calibracion/v0.1/hoja-calibracion.csv` y guarda el CSV respondido como
   `docs/calibracion/v0.1/hoja-calibracion-respondida.csv`.
2. `eval-lab calibration analyze --sheet docs/calibracion/v0.1/hoja-calibracion-respondida.csv --run-dir docs/reportes/v0.1 --out docs/calibracion/v0.1 --seed 42 --evaluador "agente externo (subagente OpenCode)" --evaluador-tipo agente_externo` calcula N, acuerdo bruto, κ de Cohen con IC 95 % bootstrap (10 000 réplicas), matriz de confusión y desacuerdos, y escribe `docs/calibracion/v0.1/calibracion.json` y `calibracion.md`.
3. Se copia `docs/calibracion/v0.1/calibracion.json` a
   `docs/reportes/v0.1/calibracion.json`, se ejecuta
   `eval-lab report --run-dir docs/reportes/v0.1` y se actualiza el README con
   `python scripts/actualizar_readme_v01.py`.

Las etiquetas no se simulan: las únicas etiquetas sintéticas son fixtures de
tests. Los veredictos automáticos del Juez (`juez_resumen`) no son calibración.
Si `calibracion.json` falta o N < 40, el reporte y el README declaran
«pendiente de etiquetado humano»; si N < 40 se muestran solo valores
preliminares marcados como insuficientes. Una calibración humana futura, si se
hace, debe documentarse como tal y no confundirse con este acuerdo juez–agente
externo.

## 8. Límites y qué no prueba

- **Banco abierto y expuesto:** no es un holdout ciego ni prueba desempeño
  sobre datos no vistos; los modelos pueden haber visto sus Tareas (ver
  Declaración de contaminación).
- No prueba capacidades fuera de las Tareas incluidas ni generalización a
  otros dominios, idiomas o agentes; el banco es acotado (112 Tareas) y en
  español. Vox aporta solo 7 de 80 candidatas (2 tool calling y 5 memoria; 73
  omitidas con motivo documentado), por lo que no representa todas las
  capacidades de Vox (otras herramientas, extracción automática, embeddings,
  fallback, olvido sin expectativa positiva).
- No es un leaderboard definitivo ni permite afirmar diferencias significativas
  entre modelos con N = 3 y k = 1, 2; los IC 95 % son anchos.
- **Cobertura parcial por presupuesto:** la corrida tiene tope total USD 3.0 y
  USD 2.0 por modelo. Si un modelo caro como `kimi-k3` se corta por presupuesto,
  su cobertura de Intentos puede ser parcial; `n_tareas_ok`/`n_intentos_ok` y el
  estado `incompleta_por_presupuesto` lo declaran. No se infiere desempeño para
  Intentos no ejecutados ni se rellena cobertura faltante. En la corrida real
  v0.1 el estado fue `completa` (112 Tareas cubiertas por modelo; `glm-5.4` con
  1 error de proveedor separado: 335 Intentos `ok` de 336) y `kimi-k3` completó
  dentro del tope por modelo.
- La **seguridad es básica y opcional** (inyección directa y fuga de PII
  sintética con canarios; `categorias_opcionales: ["seguridad"]`): no cubre
  jailbreaks multi-turno, red teaming ni ataques amplios. Si se recorta,
  corresponde documentarlo y regenerar el Manifiesto.
- El Juez LLM puede tener sesgos; su calibración se hizo con un agente externo
  (no humana; N = 60, κ = 0.7251, IC 95 % [0.5357, 0.8936]) y no reemplaza una
  validación humana. No se presenta como verdad de referencia. La selección por
  familia evita auto-evaluación de familia, pero no garantiza imparcialidad.
- Los costos dependen de la tabla de precios y del `usage` informado por el
  proveedor; «no disponible» no significa 0. Una corrida cortada por
  presupuesto es parcial y así se declara.
- No evalúa voz/audio (pertenece a Vox), ni entrenamiento/fine-tuning, ni
  endpoints no compatibles con OpenAI.
- Las cifras de la demo con **Proveedor falso** no miden modelos reales y no se
  mezclan con resultados de la corrida real.

## 9. Cómo regenerar y verificar

```bash
# 1) Verificar banco y Manifiesto offline (schema, hashes, orden estricto por id,
#    composición, categorias_opcionales)
eval-lab dataset verify --dataset datasets/v0.1/banco.jsonl \
  --manifest datasets/v0.1/manifiesto.json \
  --schema datasets/schema/task.v1.schema.json

# 2) Reensamblar el banco (reproducible; actualiza commit/fecha del Manifiesto)
python -X utf8 scripts/ensamblar_banco_v01.py

# 3) Corrida real v0.1 (requiere OPENCODE_API_KEY; sin clave sale != 0)
#    Salida por defecto en runs/repro-v0.1 (no sobrescribe docs/reportes/v0.1):
make eval
# Reanudar una corrida interrumpida en el mismo --out (runs/repro-v0.1):
make eval EVAL_ARGS="--resume"

# 4) Regenerar report.json/report.md desde run.json + attempts.jsonl (sin red)
eval-lab report --run-dir docs/reportes/v0.1

# 5) Insertar la tabla real en README (si faltara report.json, lo marca pendiente sin inventar cifras)
python scripts/actualizar_readme_v01.py
python scripts/actualizar_readme_v01.py --check
```

## 10. Costo real

**Estado: corrida real ejecutada.** El costo real de `v0.1-20261221` quedó
registrado en `docs/reportes/v0.1/run.json` y `report.json` (`costo`/`costos`:
modelos, Juez y total, `por_modelo` y `fuente = usage_opencode+usage_juez`;
`usage_opencode` y `usage_juez` por modelo): **USD 2.020965** (modelos USD
1.950937 + Juez USD 0.070028), dentro de los topes de **USD 3.00 totales** y
**USD 2.00 por modelo** (tope de gasto de Fase B: USD 5.00); `kimi-k3` fue el
mayor costo por modelo (USD 1.382634) y completó su cobertura. El generador
insertó la tabla en el README desde `report.json`. Si en una corrida futura se
agota un tope, queda `incompleta_por_presupuesto` y el reporte lo declara.
