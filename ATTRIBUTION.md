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
públicos de desarrollo/regresión v2 y v3 (nunca del holdout v4). El material de
origen se distribuye bajo licencia **MIT**, con atribución a **Juan Arese**. En
cada Tarea el `origen_detalle` debe registrar `fuente: "rag-sin"`, el archivo
fuente, su `sha256`, `licencia: "MIT"`, `atribucion: "Juan Arese"`,
`id_origen` y la `transformacion` aplicada.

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
