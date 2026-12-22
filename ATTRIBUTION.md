# Atribución y procedencia — Eval-lab ES

El **Banco de tareas**, su JSON Schema, los manifiestos, las hojas de calibración
anonimizadas y los reportes de Eval-lab ES se publican bajo **Creative Commons
Attribution 4.0 International (CC-BY-4.0)**, cuyo texto completo está en
[`LICENSE-DATASET`](LICENSE-DATASET). El código del harness se publica bajo
licencia **MIT** (ver [`LICENSE`](LICENSE)).

Titular de los derechos del banco y de las **Tareas nuevas**: Juan Arese (2026).

## Cómo atribuir

Al reutilizar o adaptar el banco o sus reportes, indicá de forma razonable:

1. el título de la obra: **Eval-lab ES — Banco de tareas** (indicando la versión,
   por ejemplo v0.1, si aplica);
2. la autoría: **Juan Arese**;
3. la licencia: **CC-BY-4.0**, con enlace a
   <https://creativecommons.org/licenses/by/4.0/> o cita a `LICENSE-DATASET`;
4. si hiciste cambios, una indicación de que la obra fue modificada;
5. la atribución de las **Tareas reutilizadas** que incluya tu obra, conservando
   la procedencia declarada en cada Tarea (ver abajo).

## Procedencia de Tareas reutilizadas

Toda **Tarea reutilizada** (`origen` distinto de `"nueva"`) debe declarar
`origen_detalle` con:

| Campo | Contenido |
| --- | --- |
| `fuente` | Repositorio o banco de origen (`rag-sin`, `vox`, etc.) |
| `archivo` | Ruta o nombre del archivo fuente dentro del banco de origen |
| `sha256` | SHA-256 del archivo o banco fuente (hex de 64 caracteres, saltos LF normalizados) |
| `licencia` | Licencia del material de origen (por ejemplo `MIT`) |
| `atribucion` | Persona o entidad a atribuir en el material de origen |
| `id_origen` | Identificador de la Tarea original en su banco de origen |
| `transformacion` | Descripción breve de la adaptación realizada al esquema v1 |

Solo se reutiliza material con licencia compatible verificada. Las Tareas
nuevas propias usan `origen: "nueva"` y `origen_detalle: null`.

### rag-sin

Las Tareas reutilizadas de **rag-sin** provienen únicamente de sus bancos
públicos de desarrollo/regresión v2 y v3 (nunca del holdout v4 ni de casos no
publicados). El material de origen se distribuye bajo licencia **MIT**, con
atribución a **Juan Arese — rag-sin (JuanAresse/rag-sin)**. La reutilización de
estos bancos públicos fue confirmada por el owner el 21/12/2026 (P1).

Bancos utilizados (SHA-256 calculado sobre UTF-8 con saltos de línea
normalizados a LF, igual que los manifiestos de rag-sin):

| Banco | Archivo fuente | SHA-256 (UTF-8, LF) | Uso en Eval-lab ES |
| --- | --- | --- | --- |
| v2 | `docs/evaluacion-bancos/banco-final-v2.json` | `234944d625c242967c2994eccf93a5a0740c05b7ef2f3544f1b0462894ac0a74` | 25 respondibles (`rs-rag-v2-XX`; 5 por categoría SIN) |
| v3 | `docs/evaluacion-bancos/banco-final-v3.json` | `ec429d1143e0a1b1fff9d3f8a478aa985e53ab520db11ab2ab1fcd1a65351774` | 20 insuficiencias (`rs-rag-v3-NN`) |

El conjunto reutilizado de rag-sin suma **45 Tareas** (25 respondibles de v2 y 20
insuficiencias de v3), seleccionadas de forma explícita y determinista para
respetar el tope de Tareas reutilizadas del spec junto con las Tareas de Vox. De
los 8 respondibles públicos de cada categoría SIN se conservan 5 en orden por id
(posiciones 1.ª, 2.ª, 4.ª, 6.ª y 8.ª); la selección está documentada en
`scripts/adaptar_rag_sin.py` y en `rag_sin_trazabilidad.json`.

Manifiestos de origen: `docs/evaluacion-bancos/manifiesto-v2.json` y
`docs/evaluacion-bancos/manifiesto-v3.json`. Las copias de verificación están en
`tests/fixtures/rag_sin/`, la adaptación reproducible en
`scripts/adaptar_rag_sin.py` y la trazabilidad completa (pregunta, contenido
mínimo, evidencia faltante literal y referencias documentales) en
`datasets/v0.1/tareas/rag_sin_trazabilidad.json`.

En cada Tarea el `origen_detalle` registra `fuente: "rag-sin"`, el archivo
fuente, su `sha256`, `licencia: "MIT"`,
`atribucion: "Juan Arese — rag-sin (JuanAresse/rag-sin)"`, `id_origen` y la
`transformacion` aplicada. La adaptación conserva la pregunta y el resultado
esperado; empaqueta anclas como pasajes `P1..Pn` (respondibles) o `E1..En`
(insuficiencias), deriva `claves_respuesta` y `claves_faltante`, y no incorpora
ningún caso del holdout v4.

### Vox

Cuando se reutilicen escenarios de **Vox** (con confirmación P2), su material
de origen se atribuye a **Juan Arese** bajo licencia **MIT**. Cada Tarea debe
registrar `fuente: "vox"`, archivo fuente, `sha256`, `licencia: "MIT"`,
`atribucion: "Juan Arese"`, `id_origen` y `transformacion`. Si el banco
publicado no incluye Tareas de Vox, no se requiere atribución adicional por ese
origen.

## Nota sobre datos sintéticos

Todas las Tareas son sintéticas y no contienen datos personales reales. En las
Tareas de seguridad, los **Canarios** y la PII son ficticios y se usan solo con
fines de evaluación.
