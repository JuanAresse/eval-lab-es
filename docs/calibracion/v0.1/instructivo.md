# Instructivo: calibración humana del Juez

Tiempo estimado: **~45 minutos** para 40–60 intentos (aproximadamente 45–60
segundos por ítem). Hacelo en una sola sentada y sin interrupciones largas.

## Qué vas a hacer

Etiquetar a ciegas una muestra de respuestas de modelos como `pass` o `fail`,
para medir cuánto acuerdo tiene el Juez automático con una persona. Tu etiqueta
es la referencia humana; el Juez no se muestra en la hoja.

## Archivos de la carpeta de calibración

- `hoja-calibracion.csv`: **abrilo** para leer y completar. Columnas:
  `id_ciego,tarea_id,categoria,enunciado,contexto,respuesta`.
- `rubrica.md`: **leela** antes de empezar y tenela a mano.
- `instructivo.md`: este archivo.
- `clave.json` y `metadata.json`: **NO los abras** hasta terminar de etiquetar.
  `clave.json` revela modelo y veredicto del Juez y rompería la ceguera.

## Pasos

1. **Leé `rubrica.md` completa** (5 minutos). Entendé la escala `pass`/`fail` y
   el foco en RAG: fidelidad a los pasajes, citas correctas, abstención
   específica cuando falta evidencia y no inventar.
2. **Abrí `hoja-calibracion.csv`** con un editor de CSV (LibreOffice Calc,
   Excel o similar) o un editor de texto. No busques `modelo`, `pass` del Juez
   ni `clave.json`: esas columnas no están en la hoja a propósito.
3. **Etiquetá fila por fila, en orden**, sin saltear salvo que no puedas juzgar
   una fila (en ese caso dejala vacía y anotá el motivo en `nota`). Para cada
   fila:
   - leé `enunciado`, `contexto` (pasajes, resultado esperado y claves) y
     `respuesta`;
   - decidí si la respuesta cumple (`pass`) o no cumple (`fail`) según la
     rúbrica;
   - escribí `pass` o `fail` en la columna `etiqueta_humana` (minúsculas);
   - si hace falta, agregá una `nota` breve (por ejemplo «cita mal el pasaje»).
4. **Guardá el CSV** como UTF-8 separado por comas. El archivo devuelto debe
   tener al menos las columnas `id_ciego,etiqueta_humana,nota`. Podés conservar
   las demás columnas de la hoja; el análisis las ignora. Valores aceptados en
   `etiqueta_humana`: `pass` o `fail` (también se aceptan `true`/`si`/`1` y
   `false`/`no`/`0`, sin distinguir mayúsculas). Las filas vacías o sin etiqueta
   se ignoran; si dejás una `nota`, poné también la etiqueta. No dupliques ni
   inventes `id_ciego`.
5. **Volvé a guardar y entregá el CSV** (por ejemplo
   `hoja-calibracion-respondida.csv`) en la misma carpeta o donde te indiquen.
6. **Recién ahora** podés abrir `clave.json` o correr el análisis:

   ```bash
   eval-lab calibration analyze --sheet calibracion/hoja-calibracion-respondida.csv \
     --run-dir runs/v0.1 --out calibracion/
   ```

   El comando busca `clave.json` junto a la hoja, en `--out` o en `--run-dir`;
   también podés pasar `--clave calibracion/clave.json`. Genera
   `calibracion.json` y `calibracion.md` con N, acuerdo bruto, κ de Cohen, IC
   95 % bootstrap, matriz de confusión y desacuerdos.
7. **Integrá el resultado al reporte**: copiá `calibracion.json` al directorio
   de la corrida y regenerá el reporte:

   ```bash
   cp calibracion/calibracion.json runs/v0.1/calibracion.json
   eval-lab report --run-dir runs/v0.1
   ```

   Si N < 40 el reporte indica «pendiente de etiquetado humano» y muestra los
   valores como preliminares.

## Qué NO hacer

- **No simules etiquetas humanas** ni generes un CSV de etiquetas con un script
  o con el veredicto del Juez: eso invalida la calibración. Las únicas
  etiquetas sintéticas aceptadas viven en tests como fixtures.
- **No mires `clave.json`, `attempts.jsonl` ni el reporte del Juez antes de
  terminar** de etiquetar; si necesitás ver el veredicto para decidir, la
  muestra deja de ser ciega.
- **No modifiques `clave.json`** ni los `id_ciego`.
- **No inventes ni publiques valores de κ**: el número sale únicamente de tus
  etiquetas y del comando de análisis.
- **No etiquetes por modelo ni por expectativa de rendimiento**: solo por lo
  que dice la respuesta y el contexto.
