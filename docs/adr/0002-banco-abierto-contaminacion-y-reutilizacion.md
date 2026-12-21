# 0002 — Banco abierto: contaminación declarada y reutilización acotada

Publicar un banco de evaluación lo vuelve parte del material que los modelos
pueden haber visto en entrenamiento o en datos posteriores. Además, rag-sin v4
prepara un holdout ciego que no debe quemarse y Vox mantiene escenarios propios
en su repo. Eval-lab ES se declara **banco abierto de comparación y regresión**,
no holdout ciego: cada versión se congela con **Manifiesto** (SHA-256, fecha,
commit) antes de correrse, cada reporte incluye una **Declaración de
contaminación** explícita y no se afirma independencia ni novedad frente a los
modelos evaluados.

Reglas de reutilización:

- Nunca se usa el holdout v4 de rag-sin ni casos no publicados de otros
  workstreams.
- Solo se reutilizan bancos dev/regresión públicos de rag-sin (v2/v3, citados
  por hash y manifiesto) con confirmación de P1, y escenarios de Vox con
  confirmación de P2 y licencia compatible.
- Cada **Tarea reutilizada** registra fuente, archivo de origen, hash y
  transformación; las **Tareas nuevas** se marcan como propias.
- Cualquier comparación entre modelos o configuraciones se presenta como
  comparación expuesta; afirmar generalización exigiría casos nuevos no
  publicados, que quedan fuera de alcance.

## Consecuencias

El banco sirve para comparar modelos y detectar regresiones, no para afirmar
"no contaminación" ni ranking definitivo. Si P1 o P2 no confirman a tiempo, se
documenta el bloqueo y se activa el lote de contingencia de **Tareas nuevas**.
