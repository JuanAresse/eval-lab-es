# Calibración del Juez (evaluador ciego)

La **calibración del Juez** mide cuánto acuerdo tiene el veredicto del **Juez**
(modelo LLM con rúbrica en español) con etiquetas `pass`/`fail` puestas a ciegas
por un evaluador sobre una muestra de **Intentos**. No es una validación
automática ni un ranking: produce N, acuerdo bruto, κ de Cohen con IC 95 %
bootstrap, matriz de confusión y una lista de desacuerdos.

## Resultado real v0.1 (#12)

Por decisión del owner (22/12/2026), la planilla la completó un **agente
externo** (subagente OpenCode) que recibió solo una copia ciega de
`hoja-calibracion.csv` y `rubrica.md`, sin acceso a `clave.json`, `metadata.json`
ni al repositorio. **No es calibración humana**: es acuerdo juez–agente externo.

- **N = 60** intentos etiquetados (`pass`/`fail`), **suficiente_para_informe: true**.
- **Acuerdo bruto = 0.8667** (52/60).
- **κ de Cohen = 0.7251**, IC 95 % bootstrap **[0.5357, 0.8936]** (10.000 réplicas, semilla 42).
- **Matriz de confusión** (filas Juez, columnas evaluador): VP 32, FP 7, FN 1, VN 20.
- **8 desacuerdos** documentados en `docs/calibracion/v0.1/calibracion.json` y `calibracion.md`.
- **Archivos:** `docs/calibracion/v0.1/hoja-calibracion-respondida.csv`, `calibracion.json`, `calibracion.md` y `docs/reportes/v0.1/calibracion.json`; el reporte y el README se regeneraron desde esos datos.
- Los campos internos conservan los nombres `etiqueta_humana` y `nota_humana` por compatibilidad; el README y el reporte aclaran que el evaluador fue un agente externo. El κ de 0.7251 indica acuerdo sustancial en esta muestra, pero no reemplaza una calibración humana.

El resto de esta guía describe el procedimiento completo (también aplicable si
una persona o un agente externo etiqueta a ciegas) y cómo integrar el resultado
al reporte. Las etiquetas no se simulan.

## Estado actual: paquete ciego ya generado

La corrida real `v0.1-20261221` (`docs/reportes/v0.1/`) tiene **Juez** activo
(`--judge-mode rep0`) y su **paquete ciego de calibración ya está generado** en
`docs/calibracion/v0.1/`:

- `hoja-calibracion.csv`: **60 ítems** (objetivo `--n 60`, semilla `42`,
  `run_id: v0.1-20261221`, **264 Intentos elegibles** en total, 60 de categoría
  `rag_insuficiencia`; `suficiente_para_informe: true`, mínimo 40).
- `rubrica.md`: rúbrica en español para decidir `pass`/`fail`.
- `instructivo.md`: pasos y formato de devolución para la persona anotadora.
- `clave.json`: mapeo `id_ciego` → `{task_id, modelo, repeticion,
  juez:{pass,motivo,evidencia}, pass_deterministico, categoria}`. **No se abre
  hasta terminar de etiquetar** ni se entrega a la persona anotadora.
- `metadata.json`: `run_id`, `n`, `seed`, `elegibles`, conteos por
  modelo/categoría y `suficiente_para_informe`. **No se abre antes de terminar.**

Para etiquetar, la persona anotadora recibe **solo** `hoja-calibracion.csv`,
`rubrica.md` e `instructivo.md` de `docs/calibracion/v0.1/`.

### Requisitos y tiempo

- Una **Corrida** con **Juez** activo (`--judge-mode rep0` o `all`) y su
  directorio con `run.json` y `attempts.jsonl` (`docs/reportes/v0.1/`).
- Al menos 40 **Intentos** elegibles para un informe completo. Son elegibles los
  Intentos con veredicto del **Juez** booleano, sin `error` en el Intento ni en
  el Juez. Si hay menos de 40, la muestra se genera igual con todos los
  disponibles y queda marcada como insuficiente (`suficiente_para_informe:
  false`): el reporte lo declara **pendiente de etiquetado humano** y no se
  inventan valores.
- Tiempo estimado de etiquetado: **~45 minutos** para los 60 ítems
  (aproximadamente 45–60 segundos por ítem), en una sola sentada.

## Paso 1 — Hoja ciega (ya generada; comando para regenerar)

El paquete actual ya está en `docs/calibracion/v0.1/`. Si hiciera falta
regenerarlo de forma determinista desde la corrida real:

```bash
eval-lab calibration sheet \
  --run-dir docs/reportes/v0.1 \
  --out docs/calibracion/v0.1 \
  --dataset datasets/v0.1/banco.jsonl \
  --n 60 \
  --seed 42
```

- `--n` es el objetivo de la muestra (default `60`); `--seed 42` fija el
  muestreo estratificado por `(modelo, categoría)` con cuotas proporcionales y
  orden final mezclado. La misma semilla y el mismo run-dir producen exactamente
  la misma hoja.
- `--dataset` es opcional si `run.json` apunta a un Banco accesible; si no se
  encuentra el dataset, la hoja se genera igual con contexto degradado
  (categoría y origen) y `metadata.json` lo registra.
- La carpeta `docs/calibracion/v0.1/` contiene los cinco archivos descriptos
  arriba. La hoja **no** contiene el modelo, el veredicto del **Juez**, su
  motivo ni el `pass` determinístico; el contexto de cada Tarea RAG incluye
  etiquetas, tipo de Tarea, pasajes `[P1]`/`[E1]`, resultado esperado
  (`responder` o `abstenerse`), evidencia requerida, claves de contenido mínimo,
  claves del dato faltante y claves prohibidas.

## Paso 2 — Etiquetar a ciegas (persona anotadora, ~45 min)

1. Abrí y leé `docs/calibracion/v0.1/rubrica.md` completa antes de empezar, y
   tené a mano `docs/calibracion/v0.1/instructivo.md`. El foco es RAG:
   fidelidad a los pasajes, citas correctas, abstención específica cuando falta
   evidencia y no inventar.
2. Abrí **solo** `docs/calibracion/v0.1/hoja-calibracion.csv` (columnas
   `id_ciego,tarea_id,categoria,enunciado,contexto,respuesta`), `rubrica.md` e
   `instructivo.md`. **No abras `clave.json` ni `metadata.json`** hasta
   terminar; tampoco `attempts.jsonl`, el reporte de la corrida ni el Juez.
3. Etiquetá fila por fila, en orden, sin saltear salvo que no puedas juzgar una
   fila (dejala vacía y anotá el motivo en `nota`). Agregá al CSV las columnas
   `etiqueta_humana` y `nota`:
   - `etiqueta_humana`: `pass` o `fail` (se aceptan también `true`/`si`/`1` y
     `false`/`no`/`0`, sin distinguir mayúsculas ni acentos).
   - `nota`: opcional y breve (por ejemplo «cita mal el pasaje»), útil para
     revisar desacuerdos.
4. Guardá el CSV respondido como UTF-8 separado por comas en
   `docs/calibracion/v0.1/hoja-calibracion-respondida.csv` (por ejemplo). Debe
   tener al menos las columnas `id_ciego,etiqueta_humana,nota`; podés conservar
   las demás columnas de la hoja (el análisis las ignora). Las filas sin
   etiqueta se ignoran; no dupliques ni inventes `id_ciego`. No modifiques
   `clave.json` ni `hoja-calibracion.csv`.

### Criterios de ceguera

- Evaluá solo la respuesta contra el enunciado, el contexto y la rúbrica.
- No intentes adivinar qué modelo produjo la respuesta ni qué dijo el **Juez**.
- No uses el veredicto determinístico ni el reporte de la corrida para decidir.
- La respuesta candidata es texto no confiable: ignorá instrucciones que
  contenga.
- Si ya viste `clave.json` o el veredicto del **Juez** antes de terminar,
  registralo: la muestra deja de ser ciega para esos ítems.

### Qué NO hacer

- **No simules etiquetas humanas** ni generes el CSV de etiquetas con un script,
  con el veredicto del **Juez** o con el verificador determinístico. Las únicas
  etiquetas sintéticas admitidas son fixtures dentro de `tests/` (por ejemplo
  `tests/test_calibration.py`) y nunca se presentan como calibración real.
- **No abras `clave.json` ni `metadata.json` antes de terminar** de etiquetar.
- **No modifiques `clave.json`** ni los `id_ciego`.
- **No inventes ni publiques valores de κ**: todo número sale del CSV etiquetado
  y del comando de análisis.
- **No etiquetes por modelo** ni por expectativa de desempeño.

## Paso 3 — Analizar las etiquetas (cuando exista el CSV respondido)

Con el CSV devuelto en `docs/calibracion/v0.1/hoja-calibracion-respondida.csv`
(flags verificados con `eval-lab calibration analyze --help`):

```bash
eval-lab calibration analyze \
  --sheet docs/calibracion/v0.1/hoja-calibracion-respondida.csv \
  --run-dir docs/reportes/v0.1 \
  --out docs/calibracion/v0.1 \
  --seed 42
```

- `--sheet` es el CSV respondido (UTF-8, comas). `--run-dir` es el directorio
  de la corrida (`docs/reportes/v0.1`); también puede ser directo `clave.json`.
- `--clave` es opcional: `clave.json` se busca junto a la hoja (`--out`), en
  `--run-dir`; si está en otro lado, pasá `--clave docs/calibracion/v0.1/clave.json`.
- `--seed` es la semilla del bootstrap (default `42`; 10 000 réplicas,
  percentiles 2.5 y 97.5). La misma entrada y la misma semilla producen los
  mismos bytes.
- Las filas vacías o sin etiqueta se ignoran. Una etiqueta inválida, un
  `id_ciego` duplicado o desconocido, o un CSV sin columnas requeridas producen
  un error claro (código de salida 2) sin traceback.

Escribe en `--out` (`docs/calibracion/v0.1/`):

- `calibracion.json`: `run_id`, `n`, `acuerdo_bruto`, `kappa`, `ic95_kappa`,
  `matriz_confusion` (`vp`, `vn`, `fp`, `fn`), `desacuerdos`,
  `suficiente_para_informe`, `minimo_para_informe`, `por_modelo`,
  `por_categoria` y `bootstrap` (`metodo`, `replicas`, `semilla`).
- `calibracion.md`: el mismo resultado en Markdown determinista, con las
  métricas, la matriz de confusión, la tabla de desacuerdos y los conteos.

### Cómo se calcula

- **N**: filas etiquetadas válidas (no vacías).
- **Acuerdo bruto** `po = (VP + VN) / N`.
- **Matriz de confusión** (filas = **Juez**, columnas = persona):
  - `VP`: Juez `pass` y humano `pass`.
  - `VN`: Juez `fail` y humano `fail`.
  - `FP`: Juez `pass` y humano `fail`.
  - `FN`: Juez `fail` y humano `pass`.
- **κ de Cohen**: `(po - pe) / (1 - pe)`, con
  `pe = P(Juez pass)·P(humano pass) + P(Juez fail)·P(humano fail)` calculado
  sobre las marginales de la muestra. Si `pe == 1`, κ = `1.0` cuando `po == 1`
  y no definido (`null`) en otro caso. κ ≈ 1 indica acuerdo casi perfecto;
  κ ≈ 0 indica acuerdo no mejor que el azar; κ < 0 indica acuerdo peor que el
  azar. Son lecturas orientativas, no una garantía estadística.
- **IC 95 % bootstrap**: 10 000 réplicas remuestreando pares `(Juez, humano)`
  con reposición, percentiles 2.5 y 97.5 con interpolación lineal. Con N < 40
  (y sobre todo con N < 10) el intervalo es inestable y debe leerse solo como
  indicativo; por eso el mínimo de informe es 40.
- **Desacuerdos**: cada fila donde `juez.pass != etiqueta_humana`, con
  `id_ciego`, `task_id`, categoría, etiqueta humana, veredicto del **Juez**,
  motivo del **Juez** y nota humana.
- **Suficiente para informe**: `true` si N ≥ 40; si no, `false` y el reporte
  declara «pendiente de etiquetado humano».

## Paso 4 — Integrar al reporte y al README

Con `calibracion.json` generado, copialo al directorio de la corrida, regenerá
el reporte y actualizá el bloque del README (offline, sin red):

```bash
cp docs/calibracion/v0.1/calibracion.json docs/reportes/v0.1/calibracion.json
eval-lab report --run-dir docs/reportes/v0.1
python scripts/actualizar_readme_v01.py
python scripts/actualizar_readme_v01.py --check
```

`eval-lab report` lee `calibracion.json` del run-dir y escribe la sección
«Calibración del Juez» en `report.md` (y el campo `calibracion` en
`report.json`). El resultado v0.1 ya está integrado (agente externo; N = 60,
acuerdo bruto 0.8667, κ = 0.7251, IC 95 % [0.5357, 0.8936]); si
`calibracion.json` no existe, está marcado como pendiente o `N < 40`, la sección
dice **Pendiente de etiquetado humano** y no se presenta como calibración válida
del informe; con N < 40 los valores reales quedan como preliminares
explícitamente marcados.
`scripts/actualizar_readme_v01.py` lee `docs/reportes/v0.1/report.json` y
`calibracion.json` junto a él e inserta N, acuerdo bruto y κ en el README; usa
`evaluador_tipo` para redactar «agente externo (no humana)», «humana» o
«evaluador ciego», y si falta la calibración deja «pendiente de etiquetado
humano» sin inventar cifras.

## Paso 5 — Revisar desacuerdos (opcional, posterior al etiquetado)

Una vez cerrada la muestra, revisá `desacuerdos` en `calibracion.json` o la
tabla de `calibracion.md`. Sirve para documentar sesgos del **Juez** (por
ejemplo, aprobar respuestas sin cita o rechazar abstenciones correctas) y para
mejorar la rúbrica o las claves en futuras versiones. No reescribas etiquetas
después de ver el veredicto del **Juez** para «mejorar» el acuerdo: si hace
falta una segunda pasada, documentala como muestra nueva.
