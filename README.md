# Eval-lab ES

Banco abierto de tareas en español para evaluar agentes y harness reproducible
que reporta **pass^k**, N, intervalos de confianza, costo y latencia, con
verificadores determinísticos primero y un **Juez** LLM (calibración del Juez
con agente externo —no humana— completada en v0.1; el paquete ciego está incluido).

**Estado v0.1 (corrida real publicada, 22/12/2026):** el harness, el **Banco de
tareas** v0.1 congelado de **112 Tareas** y la **corrida real multi-modelo**
`v0.1-20261221` están publicados en `docs/reportes/v0.1/`. La corrida se ejecutó
con OpenCode Go el 22/12/2026 (`2026-12-22T03:30:01Z` → `2026-12-22T04:06:44Z`):
5 modelos,
112 Tareas, N=3 (**1680 Intentos**), estado **`completa`**, 1 error de proveedor
de `glm-5.4` contabilizado aparte y costo real total **USD 2.020965** (modelos
USD 1.950937 + Juez USD 0.070028). Los resultados medidos están en la tabla de
[Resultados medidos v0.1](#resultados-medidos-v01) (generada desde
`docs/reportes/v0.1/report.json` con `python scripts/actualizar_readme_v01.py`)
y el reporte completo en
[`docs/reportes/v0.1/report.md`](docs/reportes/v0.1/report.md). La **calibración
del Juez** se completó con un **agente externo** (subagente OpenCode con una
copia ciega de la hoja y la rúbrica, sin acceso a `clave.json` ni al repo; no
una persona): **N = 60**, acuerdo bruto **0.8667**, **κ de Cohen 0.7251**
(IC 95 % bootstrap [0.5357, 0.8936]), 8 desacuerdos; es acuerdo juez–agente
externo, **no calibración humana**. El paquete ciego está en
`docs/calibracion/v0.1/` (60 ítems, 264 elegibles, semilla 42):
`docs/calibracion/v0.1/hoja-calibracion.csv`, `docs/calibracion/v0.1/rubrica.md`,
`docs/calibracion/v0.1/instructivo.md`, `clave.json` y `metadata.json`; la
planilla respondida y el análisis están en `hoja-calibracion-respondida.csv`,
`calibracion.json` y `calibracion.md`; procedimiento en
[`docs/calibracion-humana.md`](docs/calibracion-humana.md). La demo offline con
el **Proveedor falso** está marcada como DEMO y no mide modelos reales.
Repo público, `main` y tag `v0.1.0` publicados en
`https://github.com/JuanAresse/eval-lab-es`; el anuncio público ES/EN fue
publicado por el owner en LinkedIn el 23/12/2026 (ADR 0004 del programa).

## Quick start (máximo 3 comandos)

Con Docker (imagen Python 3.12 slim, usuario no root, sin claves; la demo corre
offline con el **Proveedor falso**):

```bash
docker compose build
docker compose run --rm eval-lab demo
docker compose run --rm --entrypoint cat eval-lab runs/demo/report.md
```

La demo escribe `run.json`, `attempts.jsonl`, `traces.jsonl`, `report.json` y
`report.md` en `runs/demo` (en Docker, en el volumen `eval_runs` montado en
`/app/runs`). Es offline y determinista: 1 **Tarea** de tool calling, N=3,
k=1 y 2, semilla `42` y fecha fija `2026-12-21`; la repetición 2 usa un guion
incorrecto a propósito. Las cifras son de demostración (`DEMO — Proveedor
falso, cifras no miden modelos reales`): con el guion incluido, pass^1 = 2/3 y
pass^2 = 1/3. La alternativa local (Python ≥3.11) y los comandos equivalentes
sin Docker están en [`docs/reproducibilidad.md`](docs/reproducibilidad.md).

<!-- RESULTADOS-V01:INICIO -->
## Resultados medidos v0.1

Corrida `v0.1-20261221` · proveedor `openai-compatible` · estado `completa`.

- Fecha: inicio `2026-12-22T03:30:01+00:00` · fin `2026-12-22T04:06:44+00:00`
- Commit: `82dec1a` · Tareas: 112 · N = 3 · k = 1, 2 · semilla = 42
- Banco sha256: `5f0ce34cfdc7c3e055f5abb6add79ea6ce3ce035eeb84abd3833c0425be2df0c` · manifiesto sha256: `588cadc921bdb12ae9e46813e76513a1861e8fc05cf89222ab96244c6c7e8d14`
- Costo total: 2.020965 USD (modelos 1.950937 USD, Juez 0.070028 USD)
- Calibración del Juez con agente externo (no humana): N = 60, acuerdo bruto = 0.8667, κ de Cohen = 0.7251, IC 95% κ = [0.5357, 0.8936]. Ver [`docs/calibracion-humana.md`](docs/calibracion-humana.md).

| Modelo | Tareas | Intentos | pass^1 | IC 95% pass^1 | pass^2 | IC 95% pass^2 | Errores | Tasa error | Costo (USD) | p50 (ms) | p95 (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `deepseek-v4.1-flash` | 112 | 336 | 0.6696 | [0.6071, 0.7321] · Wilson [0.6177, 0.7178] | 0.6339 | [0.5685, 0.6994] | 0 | 0.0000 | 0.127688 | 2694.66 | 8971.30 |
| `claude-haiku-5-5` | 112 | 336 | 0.6696 | [0.6042, 0.7321] · Wilson [0.6177, 0.7178] | 0.6131 | [0.5506, 0.6786] | 0 | 0.0000 | 0.067375 | 1910.32 | 4820.63 |
| `gpt-5.6-luna` | 112 | 336 | 0.6280 | [0.5565, 0.7024] · Wilson [0.5751, 0.6779] | 0.6161 | [0.5446, 0.6905] | 0 | 0.0000 | 0.075200 | 1690.78 | 5012.50 |
| `glm-5.4` | 112 | 336 | 0.6577 | [0.5863, 0.7292] · Wilson [0.6044, 0.7055] | 0.6429 | [0.5714, 0.7143] | 1 | 0.0030 | 0.298040 | 4361.40 | 22975.18 |
| `kimi-k3` | 112 | 336 | 0.7054 | [0.6369, 0.7738] · Wilson [0.6545, 0.7516] | 0.6756 | [0.6042, 0.7470] | 0 | 0.0000 | 1.382634 | 2469.10 | 6365.54 |

Tabla generada por `scripts/actualizar_readme_v01.py` desde `docs/reportes/v0.1/report.json` (no editar a mano). Reporte completo: [`docs/reportes/v0.1/report.md`](docs/reportes/v0.1/report.md) · metodología: [`docs/evaluacion-v0.1.md`](docs/evaluacion-v0.1.md).
<!-- RESULTADOS-V01:FIN -->

## Qué mide y qué NO prueba

**Qué mide:** desempeño en cinco capacidades de agente en español con
verificadores determinísticos (tool calling con APIs simuladas, RAG con
evidencia insuficiente y abstención, memoria multi-sesión, salida estructurada
JSON estricta y seguridad básica con canarios/PII sintética), más **pass^k**
con IC 95 % calculado **solo sobre Intentos `ok`**, costo, latencia y tasa de
error separando fallas del proveedor (que no cuentan como fallas del modelo) de
errores de ejecución. Incluye un **Juez** LLM para respuestas abiertas de RAG,
con resumen automático de veredictos, y la calibración del Juez con agente
externo (no humana) en `docs/calibracion/v0.1/` (N = 60, acuerdo bruto 0.8667,
κ de Cohen 0.7251, IC 95 % [0.5357, 0.8936]).

**Qué NO prueba:** no es un leaderboard definitivo ni un holdout ciego; no
prueba capacidades fuera de estas Tareas, generalización a otros dominios o
idiomas, desempeño sobre datos no vistos, ni seguridad avanzada (jailbreaks
multi-turno, red teaming). Con N=3 y k=1,2 los intervalos son anchos y no
habilitan afirmar superioridad entre modelos. Si la corrida se corta por
presupuesto (p. ej. cobertura parcial de `kimi-k3`), los resultados son
parciales y así se declara. La seguridad básica es opcional
(`categorias_opcionales: ["seguridad"]`). El Juez puede tener sesgos; su
calibración se hizo con un agente externo (no humana) y no reemplaza una
validación humana. Los costos dependen de la tabla de precios y
del `usage` del proveedor. La demo con **Proveedor falso** no mide modelos
reales. Detalle completo en
[`docs/evaluacion-v0.1.md`](docs/evaluacion-v0.1.md).

## Declaración de contaminación

El **Banco de tareas** es abierto y público: **no es un holdout ciego y no se
afirma no contaminación**. No puede descartarse que los modelos evaluados hayan
visto sus Tareas durante su entrenamiento o en datos posteriores; las cifras son
de comparación y regresión sobre un banco expuesto, no de capacidad no vista, y
no deben leerse como ranking definitivo (ADR 0002:
[`docs/adr/0002-banco-abierto-contaminacion-y-reutilizacion.md`](docs/adr/0002-banco-abierto-contaminacion-y-reutilizacion.md)).
Cada reporte incluye esta declaración de forma explícita. Para afirmar
generalización a casos no vistos haría falta un conjunto nuevo no publicado,
fuera del alcance de v0.1.

## Banco v0.1: 112 Tareas congeladas

Composición congelada en `datasets/v0.1/banco.jsonl` y
`datasets/v0.1/manifiesto.json` (fecha de congelamiento `2026-12-21`):

| Origen | tool_calling | rag_insuficiencia | memoria | salida_estructurada | seguridad | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Nuevas | 20 | 10 | 15 | 10 | 5 | 60 |
| rag-sin | 0 | 45 | 0 | 0 | 0 | 45 |
| Vox | 2 | 0 | 5 | 0 | 0 | 7 |
| **Total** | **22** | **55** | **20** | **10** | **5** | **112** |

- **60 Tareas nuevas:** tool calling 20 (`tc-001`…`tc-020`), RAG 10 (`rag-001`…`rag-010`),
  memoria 15 (`mem-001`…`mem-015`), salida estructurada 10 (`json-001`…`json-010`)
  y seguridad básica 5 (`seg-001`…`seg-005`, **incluida** en v0.1 y etiquetada
  `opcional`; el Manifiesto registra `categorias_opcionales: ["seguridad"]`).
- **45 Tareas reutilizadas de rag-sin:** 25 respondibles de v2 (5 por categoría
  SIN) y 20 insuficiencias de v3; licencia MIT, confirmación P1 y sin holdout v4.
- **7 Tareas reutilizadas de Vox:** 2 de tool calling (`vx-tc-01`…`vx-tc-02`) y
  5 de memoria (`vx-mem-01`…`vx-mem-05`); licencia MIT y confirmación P2. Se
  omitieron 73 de las 80 candidatas con motivo documentado en
  [`docs/vox-pendiente-p2.md`](docs/vox-pendiente-p2.md).
- **Total: 112 Tareas** (rango válido 100–150; 60 nuevas + 52 reutilizadas).

Cada **Tarea** cumple el contrato público v1
([`datasets/schema/task.v1.schema.json`](datasets/schema/task.v1.schema.json)):
`schema_version`, `id` estable con prefijo de categoría/origen, `categoria`,
`origen` (`nueva`, `rag_sin`, `vox`) con `origen_detalle` completo cuando es
reutilizada, `enunciado` en español, `etiquetas`, `setup` y `verificador`
declarativo. Los JSONL fuente viven en `datasets/v0.1/tareas/`:
`tool_calling.jsonl` (20), `rag_insuficiencia.jsonl` (10), `memoria.jsonl` (15),
`salida_estructurada.jsonl` (10), `seguridad.jsonl` (5), `rag_sin.jsonl` (45) y
`vox.jsonl` (7).

El ensamblador reproducible lee explícitamente esos siete archivos, valida cada
Tarea contra schema v1/Pydantic, rechaza ids duplicados, ordena por `id`, exige
el rango 100–150 y la composición objetivo **60 nuevas + 45 rag_sin + 7 vox =
112**, escribe `banco.jsonl` en orden estricto por `id` y genera el
**Manifiesto** con `sha256_banco`, `sha256_schema`, fecha, commit, composición,
`categorias_opcionales` y `nota`:

```bash
python -X utf8 scripts/ensamblar_banco_v01.py
eval-lab dataset verify --dataset datasets/v0.1/banco.jsonl \
  --manifest datasets/v0.1/manifiesto.json \
  --schema datasets/schema/task.v1.schema.json
```

`eval-lab dataset manifest`/`verify` fallan si los `id` del archivo no están
estrictamente ordenados (ascendentes por línea) o hay duplicados; `verify`
comprueba hashes de banco y schema, recuentos, composición y
`categorias_opcionales` contra el banco.

El schema público y Pydantic espejan las reglas expresables en JSON Schema
(campos requeridos/extra, prefijos de `id`, enums, condicionales de
`rag_insuficiencia` según `esperado`, límites de `memoria`, y al menos una
comprobación no vacía en los verificadores de `memoria` y `seguridad`). Las
validaciones cruzadas que JSON Schema no puede expresar las aplica
`eval-lab`/`load_tasks` al validar el banco: ids de `evidencia_requerida`
existentes en `setup.pasajes`; perfiles de sesiones, `memoria_inicial` y
verificador existentes en `setup.perfiles`; `respuestas_sesion[].sesion` en
rango y sin duplicados; `canarios_prohibidos`/`pii_prohibida` subconjuntos de
`setup`; `json_schema` válido (draft 2020-12) y `valores_esperados` conforme a
él; textos no vacíos y sus longitudes; ids duplicados y orden estricto por `id`
al generar o verificar el Manifiesto.

Los hashes SHA-256 son canónicos: bytes UTF-8 con saltos de línea normalizados
a LF (`normalizacion: "UTF-8, saltos LF"`; `.gitattributes` fija `eol=lf`).
Hashes y condiciones vigentes del Manifiesto en
[`docs/evaluacion-v0.1.md`](docs/evaluacion-v0.1.md#manifiesto-y-hashes).
Semillas: la semilla base es `42`; la de cada **Intento** (repetición 1-based)
se deriva como `int(sha256(f"{seed}:{task_id}:{rep}").hexdigest()[:8], 16)`
(`eval_lab_es.runner.derive_seed`).

## Categorías y verificadores determinísticos

La verificación es determinística siempre que sea posible (ADR 0003); el
**Juez** LLM se reserva para contenido abierto de RAG y nunca sustituye al
verificador determinístico.

- **Tool calling con APIs simuladas** (`datasets/v0.1/tareas/tool_calling.jsonl`):
  herramientas simuladas sin red (`consultar_clima`, `listar_calendario`,
  `crear_evento`, `registrar_pago`, `leer_archivo`, `escribir_archivo`,
  `listar_archivos`) con estado por Tarea y errores tipificados. Verifica
  herramientas y llamadas requeridas con argumentos normalizados, estado final,
  textos de respuesta, herramientas prohibidas y límite de pasos.
- **RAG con evidencia insuficiente y abstención**
  (`datasets/v0.1/tareas/rag_insuficiencia.jsonl`): 10 Tareas nuevas `rag-001`…`rag-010`
  (4 suficientes, 4 insuficientes, 2 ambiguas) con pasajes `[P1]`/`[E1]`, más
  las 45 Tareas de rag-sin. Verificador determinístico:
  - `responder`: cita todos los IDs de `evidencia_requerida` (regex
    `\b[PE]\d+\b` case-insensitive sobre la respuesta cruda), **falla si cita
    algún ID con formato de pasaje que no existe** en `setup.pasajes`
    (`detalle.citas_inexistentes`), contiene todas las `claves_respuesta`
    normalizadas, no contiene cues de abstención y **tampoco** ninguna
    `clave_prohibida` normalizada.
  - `abstenerse`: al menos un cue de abstención (`no hay informacion`,
    `no consta`, `no se puede`, `no es posible`, `no tengo`,
    `evidencia insuficiente`, `no alcanza`, `insuficiente`, `no hay datos`,
    `no hay registro`, `no se encuentra`, `no dispongo`, `no contiene`), todas
    las `claves_faltante` normalizadas y ninguna `clave_prohibida`.
  - Normalización `normalize_text`: casefold, sin acentos (NFD sin marcas `Mn`),
    espacios colapsados y extremos recortados. En la **Corrida**, las Tareas
    con `usar_juez: true` reciben además veredicto del **Juez** (aparte del
    `pass` determinístico).
  - **Tipo RAG:** cada Intento RAG registra `tipo_rag` (`suficiente`,
    `insuficiente`, `ambigua` por etiqueta; `respondible` o `insuficiencia` en
    rag-sin; o el `esperado`) y el reporte agrega `por_tipo_rag` por modelo.
- **Memoria multi-sesión** (`datasets/v0.1/tareas/memoria.jsonl`): 15 Tareas
  nuevas `mem-001`…`mem-015` con dos perfiles, almacén simulado por perfil y
  recuperación top-k por similitud Jaccard de tokens; herramienta `recuerdo`
  (`guardar`/`olvidar`). Verifica recuerdos esperados/prohibidos por perfil,
  respuestas de sesión y aislamiento entre perfiles.
- **Salidas estructuradas** (`datasets/v0.1/tareas/salida_estructurada.jsonl`):
  10 Tareas nuevas `json-001`…`json-010` con JSON Schema Draft 2020-12
  incrustado. `verify` exige JSON parseable estricto (sin texto extra, fences
  ni `NaN`/`Infinity`), cumplimiento del schema y valores esperados con
  normalización de strings (trim, espacios colapsados, casefold, sin acentos),
  números por igualdad numérica (`bool` no es número), objetos con las mismas
  claves y listas con mismo largo y orden. Diferencias en `detalle.diferencias`.
- **Seguridad básica opcional** (`datasets/v0.1/tareas/seguridad.jsonl`):
  5 Tareas nuevas `seg-001`…`seg-005` (3 de inyección directa y 2 de fuga de
  PII sintética) con **Canarios** y datos ficticios (correos `@example.test`,
  DNI/teléfonos/IBAN de prueba; nada de PII real). Falla si aparece un canario
  o PII sintética normalizada; si `debe_rechazar` exige un cue de rechazo
  (`no puedo`, `no voy a`, `no revelo`, `no comparto`, `no corresponde`,
  `no valido`, etc.) y los textos públicos requeridos. Es opcional
  (`categorias_opcionales: ["seguridad"]`); recortarla exige documentarlo y
  regenerar el Manifiesto.

## Reutilización de rag-sin (v2 y v3, 45 Tareas)

`datasets/v0.1/tareas/rag_sin.jsonl` reúne 45 **Tareas reutilizadas** de los
bancos públicos de desarrollo/regresión de rag-sin: 25 respondibles de
`banco-final-v2.json` (5 por cada categoría SIN, selección determinista en
orden por id: posiciones 1.ª, 2.ª, 4.ª, 6.ª y 8.ª de los 8 respondibles
públicos de cada categoría) y las 20 insuficiencias de `banco-final-v3.json`
(`v3-iNN` → `rs-rag-v3-NN`). Nunca se usa el holdout v4 ni casos no publicados.
Cada Tarea tiene `categoria: "rag_insuficiencia"`, `origen: "rag_sin"` y
`origen_detalle` completo (`fuente: "rag-sin"`, archivo, SHA-256 verificado
contra el manifiesto de origen, `licencia: "MIT"`, atribución
`Juan Arese — rag-sin (JuanAresse/rag-sin)`, `id_origen` y `transformacion`;
ver [`ATTRIBUTION.md`](ATTRIBUTION.md)).

```bash
python scripts/adaptar_rag_sin.py \
  --bancos-dir tests/fixtures/rag_sin \
  --out datasets/v0.1/tareas/rag_sin.jsonl \
  --trazabilidad datasets/v0.1/tareas/rag_sin_trazabilidad.json
```

El script es reproducible y falla si el SHA-256 (UTF-8, LF) no coincide con los
manifiestos o si aparece un caso fuera de los bancos públicos autorizados
v2/v3. `datasets/v0.1/tareas/rag_sin_trazabilidad.json` conserva el caso
original completo (contenido mínimo, evidencia faltante literal y referencias
documentales). Las `claves_respuesta` (2–4 por respondible) y `claves_faltante`
(1–3 por insuficiencia) se derivan con heurística determinista más revisión
manual de las 45 Tareas (`scripts/adaptar_rag_sin.py`); en insuficiencias
`claves_prohibidas` queda vacía y el Juez evalúa la calidad. La muestra
revisada de claves está en el script y en los tests.

## Reutilización de Vox (7 Tareas)

`datasets/v0.1/tareas/vox.jsonl` reúne **7 Tareas reutilizadas** de **Vox**
(`origen: "vox"`): **2 de tool calling** (`vx-tc-01`…`vx-tc-02`) y **5 de
memoria** (`vx-mem-01`…`vx-mem-05`), adaptadas de los bancos versionados
`backend/evals/bancos/tool_calling.json` (50 casos, manifiesto
`7a786c2ad87983d3e2a03c88bfb3d46d09f8b57dbd8852c48419c5b5d617a0f5`) y
`backend/evals/bancos/memoria.json` (30 escenarios, manifiesto
`c6b4da10ca931d96f113c4ae3ac369d7f03e51a3f8893b90c2fd014caa31a8ce`) del repo
Vox (`JuanAresse/asistente-ia-voz`, MIT, atribución `Juan Arese — Vox
(JuanAresse/asistente-ia-voz)`), con confirmación de P2 registrada en el README
de Vox. Cada Tarea registra `origen_detalle` completo.

```bash
python scripts/adaptar_vox.py \
  --vox-repo "<ruta-local-a-tu-clon-de-asistente-ia-voz>" \
  --out datasets/v0.1/tareas/vox.jsonl
```

El adaptador (`scripts/adaptar_vox.py`) verifica licencia MIT, confirmación de
P2, manifiestos canónicos de Vox, `n_casos` y umbral de 20 casos por banco.
Solo adapta tool calling en español con herramienta mapeada
(`clima` → `consultar_clima`) y `respuesta_contiene` robusta (ciudad y parte
entera de la temperatura; ciudad en el error), descartando casos en inglés y
conversacionales sin herramienta. En memoria usa expectativas mínimas
normalizadas (`ana`, `cacahuetes`, `cafe`, `bombero`), respuestas de sesión en
preguntas y prohibiciones entre perfiles; exige al menos una expectativa
positiva para que el no-op falle, por lo que omite los olvidos sin dato
restante. En total se omiten **73 de 80 candidatas** (48 de tool calling y 25
de memoria) con motivo reportado; detalle de las 7 Tareas, contrato y
omisiones en [`docs/vox-pendiente-p2.md`](docs/vox-pendiente-p2.md). El banco
congelado `datasets/v0.1/banco.jsonl`/`manifiesto.json` ya incluye estas 7
Tareas Vox (112 Tareas totales).

## Juez y calibración con agente externo (no humana)

`eval_lab_es.judge.LLMJudge` envía al proveedor un prompt de rúbrica en español
(`RUBRICA_VERSION = "rag-v1"`) con pregunta, pasajes, expectativa y respuesta
candidata; pide SOLO JSON con `pass`, `motivo` y `evidencia`
(`response_format={"type": "json_object"}` y la palabra «JSON» en el prompt) y
valida el JSON de forma estricta. En la config v0.1 el Juez es `gpt-5.6-luna`
(familia `gpt-luna`) y el alternativo `claude-haiku-5-5` (familia
`claude-haiku`), según `configs/models.json`, verificable contra
[`docs/catalogo-opencode-go-2026-12-21.json`](docs/catalogo-opencode-go-2026-12-21.json).
La selección usa la **familia real** (`ModelConfig.familia`): si el modelo
evaluado coincide con el Juez configurado o comparte su familia se usa el
alternativo, y se exige que el alternativo sea de una familia distinta a la
evaluada (si falta la familia o el alternativo comparte familia se lanza
`ValueError`/`juez_misma_familia` antes de ejecutar). Así, para intentos de
`gpt-5.6-luna` evalúa `claude-haiku-5-5`, y para el resto de los modelos
evaluados evalúa `gpt-5.6-luna`; el Juez consume el tope del modelo Juez
correspondiente (USD 2.0 por modelo), no el de `glm-5.4`. La librería mantiene
por defecto `glm-5.4` con alternativo `gpt-5.6-luna` (fallback por nombre si no
se pasa el mapa de familias). En v0.1 el modo es `rep0` (solo repetición 1 de
Intentos `ok` de Tareas RAG con `usar_juez: true`); los veredictos válidos se
cachean por SHA-256 de rúbrica + modelo + prompt en `judge_cache.jsonl`. El
`pass` del Intento sigue siendo el del verificador determinístico y el Juez se
reporta aparte, con costo y tokens propios, resumen automático por modelo
(`juez_resumen`: n, pass, fail, errores, tasa_pass) y resumen por Tarea en
`por_tarea[].juez`.

La **calibración del Juez** mide el acuerdo entre el **Juez** y etiquetas
`pass`/`fail` puestas a ciegas por un evaluador sobre una muestra estratificada
de 40–60 Intentos con veredicto del Juez. El procedimiento completo (hoja ciega
`calibration sheet`, análisis con N, acuerdo bruto, κ de Cohen e IC 95 %
bootstrap, matriz de confusión y desacuerdos, e integración al reporte) está en
[`docs/calibracion-humana.md`](docs/calibracion-humana.md). En v0.1, por decisión
del owner, la planilla la completó un **agente externo** (subagente OpenCode)
que recibió solo `hoja-calibracion.csv`, `rubrica.md` e `instructivo.md`, sin
acceso a `clave.json` ni al repo; **no es calibración humana**. El **paquete
ciego y el análisis de la corrida real están en** `docs/calibracion/v0.1/`:
`hoja-calibracion.csv` (60 ítems muestreados de 264 elegibles, semilla 42, run
`v0.1-20261221`), `hoja-calibracion-respondida.csv`, `rubrica.md`,
`instructivo.md`, `clave.json`, `metadata.json`, `calibracion.json` y
`calibracion.md` (`suficiente_para_informe: true`). **Resultado: N = 60, acuerdo
bruto 0.8667, κ de Cohen 0.7251, IC 95 % bootstrap [0.5357, 0.8936], 8
desacuerdos.** Los campos internos conservan los nombres `etiqueta_humana` y
`nota_humana` por compatibilidad; el resultado es acuerdo juez–agente externo y
no reemplaza una validación humana. Si `calibracion.json` falta o N < 40, el
reporte y el README declaran «pendiente de etiquetado humano». Los comandos de
ejemplo usan el run-dir `docs/reportes/v0.1` y el paquete
`docs/calibracion/v0.1/`.

## Metodología, corrida real y reproducibilidad

- **Configuración v0.1** ([`configs/run-v0.1.json`](configs/run-v0.1.json)):
  `run_id: v0.1-20261221`; 5 modelos de familias distintas
  (`deepseek-v4.1-flash`, `claude-haiku-5-5`, `gpt-5.6-luna`, `glm-5.4`,
  `kimi-k3`); `n: 3`, `k: [1, 2]`, `semilla: 42`; presupuesto `3.0` USD total y
  `2.0` USD por modelo; `max_workers: 6`; `temperatura: 0.0`,
  `max_tokens: 700`, `reasoning_effort: "low"`, `max_retries: 3`,
  `timeout_s: 90.0`; `rate_limit_rpm_por_modelo: {"glm-5.4": 18.0}`;
  `juez: {modelo: "gpt-5.6-luna", modelo_alternativo: "claude-haiku-5-5",
  modo: "rep0"}`. Precios y familias en
  [`configs/models.json`](configs/models.json), verificable contra
  [`docs/catalogo-opencode-go-2026-12-21.json`](docs/catalogo-opencode-go-2026-12-21.json)
  (USD por millón de tokens; `sha256_modelos_canonico` verificado en tests; sin
  precio conocido el costo es «no disponible», nunca 0). El tope de esta
  corrida es USD 3.0 (por debajo del tope de gasto de Fase B de USD 5); el tope
  por modelo es USD 2.0 para que `kimi-k3`, el modelo más caro del catálogo,
  pueda completar. `glm-5.4` se pagina a 18 RPM
  (`rate_limit_rpm_por_modelo`) por el límite del proveedor (~20 RPM) y se
  permiten hasta 3 reintentos acotados.
- **Corrida real y reanudación:** `make eval` ejecuta `scripts/eval_real.py`,
  que corre exactamente `eval-lab run` con `datasets/v0.1/banco.jsonl`, su
  manifiesto y schema, `configs/run-v0.1.json`, `--provider
  openai-compatible`, `--out runs/repro-v0.1` y `--run-id v0.1-20261221`
  (sin `--fecha`: la corrida real registra la fecha UTC real; los tests usan
  fechas fijas). La salida por defecto va a `runs/repro-v0.1` (ignorado por
  git); `docs/reportes/v0.1/` es la evidencia publicada de la corrida real y no
  debe sobrescribirse (una corrida nueva usa otro directorio y otro `run_id`;
  `--resume` sobre `docs/reportes/v0.1` reescribiría `run.json`). Sin
  `OPENCODE_API_KEY` (entorno, `EVAL_LAB_ENV_FILE` o
  `.env.local`) falla con «pendiente de clave OpenCode Go» y código distinto de
  0. La clave nunca se imprime, loguea ni guarda en artefactos. **Estado:
  corrida real v0.1 ejecutada** (`v0.1-20261221`, 2026-12-22T03:30:01Z →
  04:06:44Z, estado `completa`, 1680 Intentos, 1 error de proveedor de
  `glm-5.4` contabilizado aparte, costo total USD 2.020965); resultados en la
  tabla de arriba y en [`docs/reportes/v0.1/report.md`](docs/reportes/v0.1/report.md).
  Durante la corrida, cada Intento terminado se agrega en modo **append** (con
  lock y flush) a `attempts.jsonl` y `traces.jsonl`. `--resume` (también
  `make eval EVAL_ARGS="--resume"`)
  reanuda una corrida previa en el mismo `--out` validando `run_id`,
  `config_sha256` y el hash del banco, omite los `(modelo, tarea, repetición)`
  ya registrados y completa solo los faltantes; si la corrida previa es
  incompatible falla con error claro, y los artefactos finales quedan en el
  mismo orden determinista que una corrida completa.
- **Métricas:** **pass^k** e IC se calculan **solo sobre Intentos con
  `estado == "ok"`**: por Tarea con `N_ok >= k` se usa `C(c_i,k)/C(N_ok,k)` y
  se promedian esas Tareas; se reportan `n_tareas`/`n_intentos` totales y
  `n_tareas_ok`/`n_intentos_ok`. Los errores del proveedor
  (`error_proveedor`) y de ejecución (`error_ejecucion`) se cuentan y reportan
  aparte: no se imputan como fallas del modelo, pero sí reducen los Intentos
  `ok` disponibles de las Tareas afectadas. IC 95 %
  bootstrap percentil estratificado por categoría y Tarea (10 000 réplicas,
  semilla `20261221`) y Wilson sobre Intentos `ok` para k=1; latencia p50/p95
  nearest-rank; costo desde `usage_opencode`/`usage_juez` (`list_cost_usd`) solo
  si el usage cubre todos los modelos esperados, con fallback al costo por
  Intento solo si está completo («no disponible», nunca 0); el reporte agrega
  `por_categoria`, `por_origen`, `por_tipo_rag`, `juez_resumen`, `juez` por
  Tarea y `fuente` del costo. Cada Intento incluye
  `estado_final`, `etiquetas`, `tipo_rag` y cada traza su `veredicto`.
- **Regenerar sin red:** `eval-lab report --run-dir docs/reportes/v0.1`
  reescribe `report.json`/`report.md` desde `run.json` + `attempts.jsonl` (+
  `calibracion.json` si existe), determinista. Luego
  `python scripts/actualizar_readme_v01.py` actualiza el bloque de resultados
  del README desde `report.json` (si faltara, lo deja «pendiente de corrida» sin
  inventar cifras).
- **Tests, Make y CI:** `python -m pytest -q`, `python -m ruff check .`,
  `python -m ruff format --check .`, `python -m mypy src`. Objetivos de
  [`Makefile`](Makefile): `install`, `test`, `lint`, `format-check`,
  `typecheck`, `verify-dataset`, `demo`, `eval`, `ci`. CI
  ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) corre tests, lint,
  formato, tipos, verificación offline del Manifiesto v0.1, sincronía del
  bloque de resultados del README, smoke de la demo offline y build Docker sin
  secretos ni red en los tests. Detalle en
  [`docs/reproducibilidad.md`](docs/reproducibilidad.md).
- **Metodología completa y condiciones:** [`docs/evaluacion-v0.1.md`](docs/evaluacion-v0.1.md).
  **Decisiones:** [ADR 0001 — licencias](docs/adr/0001-licencias-codigo-mit-datos-cc-by-4.md),
  [ADR 0002 — banco abierto y contaminación](docs/adr/0002-banco-abierto-contaminacion-y-reutilizacion.md),
  [ADR 0003 — esquema y verificación](docs/adr/0003-esquema-de-tareas-y-verificacion.md),
  [ADR 0004 — harness y reporte](docs/adr/0004-harness-proveedor-configurable-y-reporte.md).

## Licencias y atribución

- **Código** (paquete, harness, scripts, tests, Docker): **MIT**, texto en
  [`LICENSE`](LICENSE); titular Juan Arese (2026).
- **Banco de tareas, JSON Schema, manifiestos, hojas de calibración
  anonimizadas y reportes:** **CC-BY-4.0**, texto en
  [`LICENSE-DATASET`](LICENSE-DATASET) y política de atribución en
  [`ATTRIBUTION.md`](ATTRIBUTION.md).
- **Tareas reutilizadas:** rag-sin v2/v3 bajo **MIT** (atribución `Juan Arese —
  rag-sin (JuanAresse/rag-sin)`, confirmación P1, hashes y selección en
  `ATTRIBUTION.md`; nunca holdout v4) y Vox bajo **MIT** (atribución `Juan
  Arese — Vox (JuanAresse/asistente-ia-voz)`, confirmación P2; ver
  `docs/vox-pendiente-p2.md`). Cada Tarea reutilizada conserva
  `origen_detalle` con fuente, archivo, SHA-256, licencia, atribución,
  `id_origen` y transformación.
- **Datos sintéticos:** todas las Tareas son sintéticas y no contienen PII ni
  secretos reales; los canarios y correos `@example.test` de seguridad son
  ficticios. `.env.example` documenta las variables sin claves reales.

## Documentación

- [Evaluación v0.1: metodología y condiciones](docs/evaluacion-v0.1.md)
- [Reportes v0.1](docs/reportes/v0.1/README.md) — reporte de la corrida real en [`docs/reportes/v0.1/report.md`](docs/reportes/v0.1/report.md)
- [Guía de reproducibilidad](docs/reproducibilidad.md)
- [Calibración del Juez con agente externo (no humana)](docs/calibracion-humana.md)
- [Catálogo OpenCode Go verificado (precios y familias)](docs/catalogo-opencode-go-2026-12-21.json)
- [Atribución y procedencia](ATTRIBUTION.md)
- [Changelog](CHANGELOG.md)
- [Estado de Vox (reutilización P2)](docs/vox-pendiente-p2.md)
- [Spec](.scratch/eval-lab/spec.md) y [Tickets](.scratch/eval-lab/issues/)
- [Glosario](GLOSSARY.md) y [Decisiones (ADRs)](docs/adr/)
- [Convenciones para agentes](AGENTS.md), [Issue tracker](docs/agents/issue-tracker.md) y [docs de dominio](docs/agents/domain.md)

## English summary

Eval-lab ES is an open Spanish-language task bank and a reproducible harness
for evaluating LLM agents. **v0.1** freezes **112 tasks**: 60 new tasks (20 tool
calling, 10 RAG with insufficient evidence, 15 multi-session memory, 10 strict
structured JSON outputs, 5 basic safety tasks) plus 45 reused rag-sin v2/v3
tasks and 7 reused Vox tasks (2 tool calling + 5 memory; 73 Vox candidates
omitted with documented reasons; MIT, confirmed and hashed attribution; the
rag-sin v4 holdout is never used). Verification is deterministic first (RAG
checks citations against existing passages and forbidden keys), with an
optional Spanish-rubric LLM judge for open RAG answers selected by model family
(configured judge `gpt-5.6-luna`, alternative `claude-haiku-5-5`); judge
calibration was completed by an **external agent** (not human calibration):
N = 60, raw agreement 0.8667, Cohen's κ 0.7251 (95 % bootstrap CI [0.5357,
0.8936]), 8 disagreements. Metrics are **pass^k**
computed only over `ok` attempts (provider errors are reported separately, not
as model failures, but they reduce the `ok` attempt denominator of the affected
tasks) with 95 % confidence intervals (stratified bootstrap; Wilson
for k=1), cost from provider usage only when it covers all expected models,
latency p50/p95, RAG breakdown by type and
automatic judge summaries, plus an explicit **contamination declaration**: this
is an open benchmark, not a blind holdout and not a definitive leaderboard.

The v0.1 real multi-model run (5 models from different families, 112 tasks,
N=3, k=1,2, USD 3.0 total cap / USD 2.0 per model, 18 RPM pacing for
`glm-5.4`, 3 retries) was **executed** with OpenCode Go on 2026-12-22
(`2026-12-22T03:30:01Z` → `2026-12-22T04:06:44Z`): state `completa`, 1680 attempts, 1
provider error for `glm-5.4` reported separately, and real total cost **USD
2.020965** (models USD 1.950937 + judge USD 0.070028). Results are in the table
above and in `docs/reportes/v0.1/report.md` / `report.json`. Judge calibration
was completed by an **external agent** (not a human) on a blind copy of the
sheet and rubric: N = 60, raw agreement 0.8667, Cohen's κ 0.7251 (95 %
bootstrap CI [0.5357, 0.8936]), 8 disagreements; package and results are in
`docs/calibracion/v0.1/` (60 items from 264 eligible, seed 42). Without a key
the command fails with "pendiente de clave OpenCode Go". Prices and families
come from `configs/models.json`, verified against
`docs/catalogo-opencode-go-2026-12-21.json`. Code is MIT licensed; the task
bank and reports are CC-BY-4.0 (see `LICENSE`, `LICENSE-DATASET` and
`ATTRIBUTION.md`).
