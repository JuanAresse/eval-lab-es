# Calibración humana del Juez

La **calibración humana** mide cuánto acuerdo tiene el veredicto del **Juez**
(modelo LLM con rúbrica en español) con etiquetas `pass`/`fail` puestas a ciegas
por una persona sobre una muestra de **Intentos**. No es una validación
automática ni un ranking: es un paso humano declarado que produce N, acuerdo
bruto, κ de Cohen con IC 95 % bootstrap, matriz de confusión y una lista de
desacuerdos.

Esta guía es el procedimiento completo para la persona anotadora (Juan o quien
el owner designe) y para quien integra el resultado al reporte.

## Requisitos y tiempo

- Una **Corrida** con **Juez** activo (`--judge-mode rep0` o `all`) y su
  directorio con `run.json` y `attempts.jsonl`.
- El **Banco de tareas** JSONL para armar el contexto de cada Tarea (RAG:
  pasajes, resultado esperado y claves). Si `run.json` guarda una ruta
  accesible en `dataset.path`, se usa sola; si no, pasá `--dataset`.
- Al menos 40 **Intentos** elegibles para un informe completo. Son elegibles los
  Intentos con veredicto del **Juez** booleano, sin `error` en el Intento ni en
  el Juez. Si hay menos de 40, la muestra se genera igual con todos los
  disponibles y queda marcada como insuficiente (`suficiente_para_informe:
  false`): el reporte lo declara **pendiente de etiquetado humano** y no se
  inventan valores.
- Tiempo estimado de etiquetado: **~45 minutos** para 40–60 ítems
  (aproximadamente 45–60 segundos por ítem), en una sola sentada.

## Paso 1 — Generar la hoja ciega

Desde la raíz del repo, con el entorno instalado (`python -m pip install -e .`):

```bash
eval-lab calibration sheet \
  --run-dir docs/reportes/v0.1 \
  --out calibracion/v0.1 \
  --dataset datasets/v0.1/banco.jsonl \
  --n 60 \
  --seed 42
```

- `--n` es el objetivo de la muestra (default `60`). Si hay menos elegibles, se
  usan todos.
- `--seed` fija el muestreo estratificado por `(modelo, categoría)` con cuotas
  proporcionales; la misma semilla y el mismo run-dir producen exactamente la
  misma hoja. El muestreo es sin reemplazo y el orden final se mezcla para no
  agrupar por modelo.
- `--dataset` es opcional si `run.json` apunta a un Banco accesible; si no se
  encuentra el dataset, la hoja se genera igual con un contexto degradado
  (categoría y origen) y `metadata.json` lo registra.

La carpeta `--out` queda con cinco archivos:

| Archivo | Qué es | ¿Se entrega a la persona anotadora? |
| --- | --- | --- |
| `hoja-calibracion.csv` | Hoja ciega: `id_ciego,tarea_id,categoria,enunciado,contexto,respuesta` | **Sí** |
| `rubrica.md` | Rúbrica en español: criterios `pass`/`fail` por categoría y ejemplos | **Sí** |
| `instructivo.md` | Pasos y formato de devolución | **Sí** |
| `clave.json` | Mapeo `id_ciego` → `{task_id, modelo, repeticion, juez:{pass,motivo,evidencia}, pass_deterministico, categoria}` | **No** antes de terminar |
| `metadata.json` | `run_id`, `n`, `seed`, `elegibles`, conteos por modelo/categoría, `suficiente_para_informe` | **No** antes de terminar |

La hoja **no** contiene el modelo, el veredicto del **Juez**, su motivo ni el
`pass` determinístico. El contexto de una Tarea RAG incluye etiquetas, tipo de
Tarea, pasajes `[P1]`/`[E1]`, resultado esperado (`responder` o `abstenerse`),
evidencia requerida, claves de contenido mínimo, claves del dato faltante y
claves prohibidas. Para Tareas que no se encuentran en el dataset, el contexto
degrada a categoría y origen disponibles.

## Paso 2 — Etiquetar a ciegas (persona anotadora)

1. Leé `rubrica.md` completa antes de empezar. El foco es RAG: fidelidad a los
   pasajes, citas correctas, abstención específica cuando falta evidencia y no
   inventar.
2. Abrí **solo** `hoja-calibracion.csv`, `rubrica.md` e `instructivo.md`. No
   abras `clave.json`, `metadata.json`, `attempts.jsonl` ni el reporte de la
   corrida hasta terminar.
3. Etiquetá fila por fila, en orden. Agregá al CSV las columnas
   `etiqueta_humana` y `nota`:
   - `etiqueta_humana`: `pass` o `fail` (se aceptan también `true`/`si`/`1` y
     `false`/`no`/`0`, sin distinguir mayúsculas ni acentos).
   - `nota`: opcional y breve (por ejemplo «cita mal el pasaje»), útil para
     revisar desacuerdos.
4. Guardá el CSV como UTF-8 separado por comas. El archivo devuelto debe tener
   al menos las columnas `id_ciego,etiqueta_humana,nota`; conservar las demás
   columnas de la hoja está bien (el análisis las ignora). Las filas sin
   etiqueta se ignoran; no dupliques ni inventes `id_ciego`.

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

## Paso 3 — Analizar las etiquetas

Con el CSV devuelto (por ejemplo `calibracion/v0.1/hoja-calibracion-respondida.csv`):

```bash
eval-lab calibration analyze \
  --sheet calibracion/v0.1/hoja-calibracion-respondida.csv \
  --run-dir docs/reportes/v0.1 \
  --out calibracion/v0.1 \
  --seed 42
```

- `clave.json` se busca junto a la hoja, en `--out` y en `--run-dir`; si está en
  otro lado, pasá `--clave RUTA`. `--run-dir` también puede ser directamente la
  ruta a `clave.json`.
- `--seed` es la semilla del bootstrap (default `42`; 10 000 réplicas,
  percentiles 2.5 y 97.5). La misma entrada y la misma semilla producen los
  mismos bytes.
- Las filas vacías o sin etiqueta se ignoran. Una etiqueta inválida, un
  `id_ciego` duplicado o desconocido, o un CSV sin columnas requeridas producen
  un error claro (código de salida 2) sin traceback.

Escribe en `--out`:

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

## Paso 4 — Integrar al reporte

Copiá `calibracion.json` al directorio de la corrida, regenerá el reporte y
actualizá el bloque de resultados del README (offline, sin red):

```bash
cp calibracion/v0.1/calibracion.json docs/reportes/v0.1/calibracion.json
eval-lab report --run-dir docs/reportes/v0.1
python scripts/actualizar_readme_v01.py
```

`eval-lab report` lee `calibracion.json` del run-dir y escribe la sección
«Calibración del Juez» en `report.md` (y el campo `calibracion` en
`report.json`). Si `calibracion.json` no existe, está marcado como pendiente, o
`N < 40`, la sección dice **Pendiente de etiquetado humano** y no se
presenta como calibración válida del informe; con N < 40 los valores reales
quedan como preliminares explícitamente marcados. `scripts/actualizar_readme_v01.py`
lee `docs/reportes/v0.1/report.json` y `calibracion.json` junto a él e inserta
N, acuerdo bruto y κ en el README.

## Paso 5 — Revisar desacuerdos (opcional, posterior al etiquetado)

Una vez cerrada la muestra, revisá `desacuerdos` en `calibracion.json` o la
tabla de `calibracion.md`. Sirve para documentar sesgos del **Juez** (por
ejemplo, aprobar respuestas sin cita o rechazar abstenciones correctas) y para
mejorar la rúbrica o las claves en futuras versiones. No reescribas etiquetas
después de ver el veredicto del **Juez** para «mejorar» el acuerdo: si hace
falta una segunda pasada, documentala como muestra nueva.
