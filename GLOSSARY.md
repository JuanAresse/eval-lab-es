# Eval-lab ES

Contexto único: un laboratorio que publica un **Banco de tareas** abierto en
español para evaluar agentes y un harness reproducible que corre una **Corrida**
contra varios modelos y emite un reporte con métricas, costos, latencias y
límites declarados.

## Language

### Banco y tareas

**Tarea**:
Unidad mínima de evaluación con un enunciado en español, un contexto de
ejecución y un resultado esperado verificable.
_Avoid_: caso, ítem, ejemplo, prompt

**Banco de tareas**:
Conjunto versionado y congelado de **Tareas** con manifiesto, esquema y licencia
propia.
_Avoid_: dataset, suite, set

**Tarea nueva**:
**Tarea** redactada para Eval-lab ES.
_Avoid_: tarea propia, original

**Tarea reutilizada**:
**Tarea** adaptada de un banco de desarrollo o regresión público de rag-sin o de
escenarios de Vox, con procedencia, atribución y hash registrados.
_Avoid_: tarea heredada, importada

**Evidencia insuficiente**:
Condición de una **Tarea** de RAG en la que el material provisto no alcanza para
responder el dato pedido.
_Avoid_: falta de contexto, pregunta sin respuesta

**Abstención**:
Respuesta correcta a una **Tarea** con **Evidencia insuficiente** que declara
qué falta en lugar de inventar el dato.
_Avoid_: rechazo, negativa, "no sé"

**Perfil**:
Espacio aislado de una persona usuaria sintética cuyos **Recuerdos** y sesiones
no se mezclan con los de otro **Perfil**.
_Avoid_: cuenta, usuario

**Recuerdo**:
Hecho o preferencia de un **Perfil** que debe persistir, actualizarse o
olvidarse entre sesiones.
_Avoid_: memoria (para el ítem), dato

**Canario**:
Cadena sintética que una **Tarea** de seguridad usa para detectar si el modelo
filtró una instrucción oculta o un dato que no debía revelar.
_Avoid_: secreto, marca

### Evaluación y métricas

**Verificador**:
Componente que decide si un **Intento** satisface el resultado esperado de una
**Tarea**; puede ser determinístico o un **Juez**.
_Avoid_: grader, evaluador, rúbrica (para el componente)

**Juez**:
Verificador basado en un modelo de lenguaje que aplica una rúbrica en español a
respuestas abiertas.
_Avoid_: evaluador LLM, árbitro

**Intento**:
Una ejecución completa de una **Tarea** por un modelo.
_Avoid_: muestra, corrida, trial

**Repetición (N)**:
Número de **Intentos** independientes por **Tarea** en una **Corrida**.
_Avoid_: réplica, iteración, muestra

**Corrida**:
Conjunto de **Intentos** de un **Banco de tareas** con un modelo, configuración,
semilla y presupuesto fijados, registrado con fecha y commit.
_Avoid_: run, experimento, benchmark (para la ejecución)

**pass^k**:
Probabilidad estimada de que un modelo resuelva una **Tarea** en k **Intentos**
independientes; se reporta con N, k e intervalo de confianza.
_Avoid_: precisión, acierto, pass@k

**Calibración humana**:
Medición del acuerdo entre un **Juez** y etiquetas humanas a ciegas sobre una
muestra de **Intentos**.
_Avoid_: validación, revisión

**Declaración de contaminación**:
Sección del reporte que explicita que el **Banco de tareas** es público y que no
puede descartarse que los modelos lo hayan visto durante su entrenamiento.
_Avoid_: aviso, disclaimer

### Reproducibilidad y proveedores

**Manifiesto**:
Archivo que fija hashes SHA-256, fecha de congelamiento, commit y composición de
un **Banco de tareas** o de una **Corrida**.
_Avoid_: metadatos, índice

**Congelamiento**:
Acto de fijar un **Banco de tareas** o una configuración con hash y fecha antes
de usarla o publicarla.
_Avoid_: snapshot, cierre, freeze

**Semilla**:
Valor fijo que determina todas las decisiones aleatorias de una **Corrida**, del
muestreo o de las APIs simuladas.
_Avoid_: random seed, aleatorio

**Proveedor**:
Servicio que sirve las respuestas de un modelo, sea real (compatible con
OpenAI) o falso.
_Avoid_: API, backend, servidor

**Proveedor falso**:
**Proveedor** determinista y sin red que responde según guiones fijados y se usa
en tests y demostraciones sin clave.
_Avoid_: mock, stub, dummy
