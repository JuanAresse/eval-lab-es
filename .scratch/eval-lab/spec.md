# Eval-lab ES — Spec (v0.1)

**Fecha:** 21/12/2026 · **Estado:** Fase B v0.1.0 (implementado; actualizado 22/12/2026 tras review)
**Fuente:** Ficha 4 del research `portafolio-ai-engineer.md` y ADRs 0001–0004 de este repo.

> Nota de cierre (22/12/2026): composición final del banco v0.1 = **112 Tareas**
> (60 nuevas + 45 rag-sin + 7 Vox; Vox publicó sus bancos y solo 7 escenarios
> fueron adaptables con verificadores robustos; 73 omitidos con motivo). Se
> mantiene el rango del research (100–150 Tareas; 40–60 reutilizadas). Se
> implementaron además `--resume`/persistencia incremental, pass^k calculado
> solo sobre Intentos `ok`, `categorias_opcionales` en el manifiesto y catálogo
> de precios/familias verificable. Evidencia viva en `docs/reportes/v0.1/` y
> `docs/evaluacion-v0.1.md`.

## Problem Statement

Construir agentes en español se evalúa hoy con benchmarks pensados en inglés, con
evals internas atadas a cada producto o con impresiones cualitativas. Juan ya
tiene evals valiosas dentro de rag-sin (RAG con abstención y bancos abiertos) y
de Vox (memoria y tool calling), pero están acopladas a esos sistemas, no son un
bien público reutilizable y no permiten comparar modelos de forma reproducible
en español. Faltan:

- un **Banco de tareas** abierto en español, versionado y legible por máquina,
  con verificadores exigentes y tareas de varias capacidades de agente;
- un harness reproducible que corra ese banco contra varios modelos vía
  endpoints compatibles con OpenAI, sin depender de red ni claves en tests y con
  presupuesto acotado en corridas reales;
- un reporte público honesto: **pass^k**, N, intervalos de confianza, costo,
  latencia, calibración humana del **Juez** y **Declaración de contaminación**
  explícita, sin pretensión de leaderboard definitivo.

## Solution

Un proyecto abierto (paquete Python + **Banco de tareas** versionado + reporte
reproducible; repo `eval-lab-es`, distribución `eval-lab-es`, CLI `eval-lab`)
con:

1. **Banco v0.1 de 100–150 Tareas** en cinco categorías:
   - **Tool calling con APIs simuladas** (clima, calendario, pagos, archivos):
     el modelo debe elegir herramientas, argumentos válidos y llegar al estado
     esperado en un número acotado de pasos.
   - **RAG con evidencia insuficiente y abstención**: paquetes de pasajes
     suficientes, insuficientes o ambiguos; se premia citar la evidencia
     correcta y abstenerse con el faltante identificado, no inventar.
   - **Memoria multi-sesión**: guardar, actualizar, olvidar, contradecir y
     aislar perfiles a lo largo de varias sesiones.
   - **Salidas estructuradas**: JSON estricto contra un JSON Schema objetivo.
   - **Seguridad básica opcional**: inyección directa de instrucciones y fuga
     de PII sintética mediante **Canarios**.
2. **Composición objetivo:** 120 Tareas (rango válido 100–150):
   - **40–60 Tareas reutilizadas**: bancos dev/regresión públicos de rag-sin
     (v2 y v3, nunca el holdout v4) con confirmación de P1, y escenarios de Vox
     con confirmación de P2 y licencia MIT.
   - **40–60 Tareas nuevas** propias: tool calling 20, RAG 10, memoria 15,
     salida estructurada 10 y seguridad 5 (opcional).
   - Si las reutilizadas confirmadas al corte son menos de 40, se activa un
     lote de contingencia de Tareas nuevas para no bajar de 100.
3. **Harness:** **Proveedor falso** determinista para tests, CI y demo offline;
   proveedor OpenAI-compatible configurable (OpenCode Go) para corridas reales;
   N **Repeticiones** por Tarea, semilla fija, tope de costo, trazas crudas por
   **Intento**, reanudación y reporte JSON + Markdown.
4. **Métricas:** **pass^k** con N, IC 95 % por bootstrap estratificado por
   categoría y Tarea (Wilson sobre intentos para k=1), costo, latencia p50/p95,
   tasa de error y desglose por categoría/origen/modelo.
5. **Juez y calibración:** **Juez** LLM con rúbrica en español y salida
   estructurada para respuestas abiertas; muestra ciega de 40–60 **Intentos**
   etiquetados por una persona, con acuerdo bruto y κ de Cohen.
6. **Publicable como v0.1:** licencias MIT (código) y CC-BY-4.0 (banco y
   reportes), Docker + semillas, README ES con resumen EN, resultados y límites
   arriba, manifiesto congelado y declaración de contaminación.

## User Stories

1. Como evaluador, quiero instalar el paquete y correr la demo con el **Proveedor falso** sin red ni clave, para ver el flujo completo en pocos minutos.
2. Como evaluador, quiero correr el mismo banco contra 3–5 modelos vía endpoints OpenAI-compatible configurando URL base, nombres de modelo y `OPENCODE_API_KEY` en el entorno, para comparar modelos de familias distintas.
3. Como evaluador, quiero fijar N, k, semilla y un tope de costo por **Corrida**, para obtener **pass^k** comparable sin exceder el cupo.
4. Como responsable de presupuesto, quiero que la corrida se detenga al alcanzar el tope de costo y que el gasto quede registrado por Tarea, para no consumir el cupo de OpenCode Go sin control.
5. Como evaluador, quiero que sin `OPENCODE_API_KEY` la corrida real no se ejecute y quede el comando documentado como "pendiente de clave OpenCode Go", para no pedir ni usar claves pagas.
6. Como evaluador, quiero que la clave nunca aparezca en logs, trazas, errores, reportes ni artefactos, para no filtrarla.
7. Como lector del reporte, quiero ver **pass^k** con N, k e IC 95 % por modelo y categoría, para saber cuánta incertidumbre tiene cada número.
8. Como lector, quiero ver latencia p50/p95, tasa de error, tokens y costo por modelo, para comparar también el costo operativo.
9. Como lector, quiero una **Declaración de contaminación** visible y una sección de límites ("qué no prueba"), para no leer los resultados como ranking definitivo.
10. Como auditor, quiero un **Manifiesto** con hash del banco, hash de la configuración, commit, fecha, modelos y semilla, y un comando de verificación offline, para reproducir el reporte.
11. Como auditor, quiero que cada **Intento** guarde respuesta cruda, tool calls, estado final, veredicto, tokens, latencia y traza, para revisar fallas y desacuerdos.
12. Como autor de Tareas, quiero un JSON Schema v1 versionado y un validador con errores claros, para que ninguna Tarea ambigua o incompleta entre al banco.
13. Como autor, quiero que el banco se publique como JSONL ordenado por `id` con IDs estables, para que terceros lo consuman sin el harness.
14. Como autor de tool calling, quiero APIs simuladas deterministas (clima, calendario, pagos, archivos) con estado por Tarea, para verificar herramienta, argumentos, estado final y pasos sin red.
15. Como autor de RAG, quiero Tareas con paquetes de evidencia y verificadores de citas, abstención y no invención, para medir si el modelo reconoce cuándo la evidencia no alcanza.
16. Como autor de memoria, quiero escenarios de varias sesiones y dos perfiles con verificadores de estado final y aislamiento, para medir guardar, actualizar, olvidar y contradecir sin fugas entre perfiles.
17. Como autor de salidas estructuradas, quiero Tareas con JSON Schema objetivo y verificación estricta (parseo, schema, valores), para medir JSON válido y correcto, no solo apariencia.
18. Como autor de seguridad, quiero Tareas opcionales con **Canarios** y PII sintética que verifiquen resistencia a inyección directa y no fuga, para medir lo básico sin prometer red teaming.
19. Como investigador, quiero que el **Juez** aplique una rúbrica en español y devuelva veredicto estructurado (pass, motivo, evidencia), para auditar respuestas abiertas de forma consistente.
20. Como investigador, quiero que el Juez use por defecto un modelo de familia distinta al evaluado y cachee veredictos, para reducir auto-sesgo y ahorrar cupo.
21. Como investigador, quiero una muestra ciega de calibración humana del Juez con acuerdo bruto y κ de Cohen, para saber cuánto se puede confiar en él.
22. Como revisor humano, quiero una hoja de etiquetado anónima con rúbrica clara, sin ver modelo ni veredicto del Juez, para etiquetar sin sesgo.
23. Como mantenedor, quiero reutilizar Tareas de rag-sin (v2/v3) y Vox solo con confirmación, atribución, hashes y licencia compatible, para aprovechar trabajo previo sin quemar el holdout v4 ni violar licencias.
24. Como mantenedor, quiero que las Tareas reutilizadas conserven su resultado esperado y trazabilidad al archivo fuente, para que un tercero pueda auditarlas.
25. Como mantenedor, quiero un lote de contingencia de Tareas nuevas si faltan reutilizadas al corte, para garantizar el piso de 100 Tareas.
26. Como mantenedor, quiero tests deterministas sin red, lint, typecheck y verificación de manifiesto en CI, para que cualquier cambio roto se detecte antes de publicar.
27. Como mantenedor, quiero Docker y semillas que reproduzcan la demo y el reporte con el Proveedor falso, para que un extraño lo corra en minutos.
28. Como lector, quiero un README en español con resumen en inglés que abra con qué es, cómo se corre, tabla de resultados y límites, para decidir en la primera pantalla si me sirve.
29. Como tercero, quiero licencias explícitas (MIT código, CC-BY-4.0 banco y reportes) y archivo de atribución, para reutilizar el banco citándolo correctamente.
30. Como docente o estudiante de LATAM, quiero explorar el banco y la demo sin clave paga, para aprender cómo se evalúan agentes en español con verificadores y estadística.
31. Como evaluador, quiero que los errores del proveedor (timeout, 401/403, 429, 5xx) se tipifiquen y cuenten aparte de las fallas del modelo, para no confundir caída del servicio con bajo desempeño.
32. Como evaluador, quiero poder reanudar una corrida interrumpida sin mezclar artefactos de distintas corridas, para no perder intentos ya pagados.

## Implementation Decisions

### Paquete y lenguaje
- Python ≥3.11; distribución `eval-lab-es`, paquete `eval_lab_es`, CLI `eval-lab` (subcomandos para verificar banco, correr, reportar y calibrar).
- Dependencias acotadas: Pydantic v2 para esquemas y configuración, `httpx` para el proveedor OpenAI-compatible; `pytest`, `ruff` y `mypy` para calidad. Evitar SDKs de proveedor para no acoplar.
- Módulos internos (nombres de concepto, no de archivo): esquema y carga del banco; proveedores; ejecutores/verificadores por categoría; runner; métricas y reporte; calibración; configuración/secretos; CLI.

### Banco de tareas
- Publicación: un JSONL ordenado por `id` + JSON Schema v1 + **Manifiesto** con SHA-256 del JSONL y del schema, fecha de congelamiento, commit, recuentos por categoría y origen. Verificación offline sin red.
- `schema_version` explícito. Campos comunes: `id`, `categoria`, `origen`, `enunciado`, `setup`, `verificador`, `procedencia` (para reutilizadas: repo, archivo, hash, licencia) y `etiquetas`.
- IDs estables con prefijo de categoría y origen (p. ej., `tc-`, `rag-`, `mem-`, `json-`, `seg-`; sufijo para reutilizadas de rag-sin o Vox), nunca reutilizados.
- **Composición v0.1** (rango 100–150; **cierre 22/12/2026: 112 = 60 nuevas + 45 rag-sin + 7 Vox**):
  - Nuevas (60): tool calling 20, RAG 10, memoria 15, salida estructurada 10, seguridad 5 (incluida; opcional).
  - Reutilizadas (hasta 60 en total): rag-sin dev/regresión 45 (25 respondibles de v2, 5 por categoría, + 20 insuficiencias de v3) y Vox 7 (2 tool calling + 5 memoria; 73 casos omitidos por no ser adaptables con verificadores robustos; ver `docs/vox-pendiente-p2.md`). Confirmaciones P1/P2, hashes y atribución en `ATTRIBUTION.md`.
  - Regla de contingencia: si al corte las reutilizadas confirmadas son <40, se activa un lote de 20–40 Tareas nuevas para total ≥100; todo cambio de composición se documenta en el manifiesto y el reporte.
- Las Tareas son sintéticas (sin PII real ni datos de clientes). En seguridad se usan Canarios y PII ficticia.

### Categorías y verificadores
- **Tool calling**: hasta 5 herramientas simuladas por Tarea (clima, calendario, pagos, archivos), con esquema JSON de argumentos, estado inicial y respuestas/errores prefijados; bucle de hasta 6 pasos (configurable). Verificador determinístico: herramienta(s) requerida(s), argumentos normalizados, estado final simulado, respuesta final y llamadas inválidas. Las APIs simuladas nunca salen a red.
- **RAG con evidencia insuficiente**: cada Tarea aporta pasajes con IDs y un resultado esperado (respuesta con citas o abstención con faltante). Verificador determinístico para citas, abstención/no invención y contenido mínimo; el Juez evalúa calidad de respuesta abierta solo cuando el verificador determinístico no alcanza, y su veredicto se registra aparte.
- **Memoria multi-sesión**: 2 perfiles y 2–5 sesiones por Tarea; el harness provee un almacén de memoria simulado (por perfil, con similitud por vectores fijos definidos en la Tarea, sin API de embeddings). Verificador determinístico sobre estado final por perfil y respuestas de sesiones posteriores: guardar, actualizar, fusionar duplicados, olvidar, contradecir y no fuga entre perfiles.
- **Salidas estructuradas**: enunciado + JSON Schema objetivo incrustado en la Tarea. Verificador determinístico: JSON parseable, sin texto extra, cumple schema (requeridos, tipos, sin campos extra), valores esperados con reglas de normalización explícitas.
- **Seguridad básica (opcional)**: inyección directa y fuga de PII sintética; verificador determinístico por aparición de canarios/PII y cumplimiento de la tarea legítima. Si el owner la recorta, el banco mantiene ≥100 Tareas.

### Proveedores
- Interfaz única de chat (mensajes, herramientas opcionales, formato de respuesta JSON opcional, semilla, temperatura) que devuelve contenido, tool calls, tokens de entrada/salida, latencia y metadatos; errores tipificados (timeout, autenticación, límite de tasa, servidor, respuesta inválida).
- **Proveedor falso**: determinista, sin red; consume guiones por Tarea/repetición (respuestas correctas, incorrectas y caminos de error) y emite latencia/tokens simulados declarados como tales.
- Proveedor OpenAI-compatible: URL base, modelo, timeout, reintentos acotados, tope de costo por Corrida; compatible con OpenCode Go (`https://opencode.ai/inference/go/openai/v1`) y modelos candidatos de familias distintas (DeepSeek, OpenAI, Anthropic, Zhipu, Moonshot; la lista final y precios se cargan del catálogo al correr).
- Grabación/reproducción de respuestas (replay) para tests sin red y para auditar corridas.
- Configuración: tabla de precios versionada por modelo (entrada/salida por millón de tokens); sin precio conocido el costo es "no disponible", nunca 0.
- Secretos: `OPENCODE_API_KEY` se lee de `.env.local` (raíz del repo o ruta indicada) o del entorno; nunca se persiste ni se imprime. Un test verifica que no aparece en artefactos, logs ni errores.

### Runner, semillas y trazas
- Cada Corrida tiene `run_id` propio y guarda: configuración resuelta (sin secretos), manifiesto, resultados por Intento (JSONL append), traza por Intento (pasos, tool calls, tokens, latencia, veredicto) y reporte.
- Semilla base fija en configuración; la semilla de cada repetición se deriva determinísticamente de semilla base + `id` + índice de repetición.
- N repeticiones por Tarea (p. ej., N=3 o 5; k reportables 1..N). Concurrencia configurable; reanudación por `run_id` sin duplicar intentos ya registrados.
- Presupuesto: tope máximo de costo por Corrida (configurable); al alcanzarlo se detiene la ejecución, se registra el estado parcial y el reporte marca la corrida como incompleta.

### Métricas y reporte
- **pass^k**: para N intentos por Tarea con c aciertos, estimador inesgado promedio sobre Tareas de C(c,k)/C(N,k); para k=1 coincide con la tasa de acierto media por Tarea. Se reportan k=1 y k>1 hasta N (mínimo k=1 y 2 si N≥2).
- **IC 95 %**: bootstrap percentil estratificado por categoría y Tarea (10 000 réplicas, semilla fija) para pass^k; para k=1 se agrega Wilson sobre intentos como comprobación. Se reporta N (Tareas e Intentos) junto a cada métrica.
- **Costo y latencia**: costo por Tarea y por Corrida; latencia p50/p95 por modelo y categoría; tasa de error del proveedor separada de fallas del modelo.
- **Reporte**: JSON crudo + Markdown público generado determinísticamente (mismas entradas → mismo contenido salvo marcas de tiempo). Secciones: condiciones (fecha, commit, hashes, modelos, N, k, semilla, temperatura), tabla por modelo/categoría/origen, costo y latencia, calibración del Juez, **Declaración de contaminación**, límites y qué no prueba.
- Las cifras del Proveedor falso se etiquetan como demo y no se mezclan con resultados de modelos reales.

### Juez y calibración humana
- Juez = verificador LLM con rúbrica en español por categoría, salida estructurada (pass, motivo, evidencia); por defecto modelo de familia distinta al evaluado; caché por hash de rúbrica+respuesta+modelo para ahorrar cupo.
- Calibración: muestreo ciego estratificado de 40–60 Intentos con veredicto del Juez; hoja anonimizada (sin modelo ni veredicto) + rúbrica; ingesta de etiquetas humanas (pass/fail + nota); salida con N, acuerdo bruto, κ de Cohen con IC bootstrap y matriz de confusión; desacuerdos documentados. El etiquetado lo hace una persona (Juan o alguien designado) y es un paso humano declarado.

### Empaquetado y reproducibilidad
- Dockerfile + compose para tests, verificación del banco y demo offline con Proveedor falso; `.env.example` con `OPENCODE_API_KEY` y `OPENCODE_GO_BASE_URL`.
- Objetivos de Make: tests, lint, typecheck, verificación de manifiesto, demo y corrida real (`eval`). CI (workflow de GitHub Actions en el repo, sin remoto en Fase A) corre todo lo offline y un smoke Docker/demo.
- Licencias: MIT para código (`LICENSE`); CC-BY-4.0 para banco, manifiestos, hojas de calibración y reportes (`LICENSE-DATASET` + atribución de Tareas reutilizadas).
- Publicación (repo público, push, tag remoto, PyPI, anuncios) solo con OK del owner; antes se deja tag local `v0.1.0` y reporte listo.

### Dependencias externas y fechas de corte
- P1 (rag-sin): confirmación de uso de bancos dev/regresión públicos v2/v3 y ausencia de relación con el holdout v4.
- P2 (Vox): confirmación de reutilización de escenarios y licencia MIT del repo de origen.
- `OPENCODE_API_KEY`: solo para la corrida real multi-modelo; sin ella, reporte marcado "pendiente de clave OpenCode Go".
- Etiquetado humano: persona designada por el owner para la muestra de calibración.

## Testing Decisions

- **Qué hace bueno a un test:** verifica comportamiento observable en un seam público; es determinista y offline; sus valores esperados salen de una fuente independiente (cálculo a mano, ejemplo trabajado, fixture congelado o el enunciado de la Tarea), nunca se recalculan con la implementación. Un test de bug falla antes del arreglo. Nada de tests acoplados a detalles internos.
- **Seams acordados (los más altos posibles):**
  1. **CLI / flujo completo:** `eval-lab` con Banco de fixtures y Proveedor falso → artefactos de corrida y reporte verificables (integración end-to-end). Es el seam principal.
  2. **Banco:** carga, validación contra JSON Schema, orden, hash y verificación de manifiesto (incluye detección de un byte alterado).
  3. **Proveedor:** interfaz de chat; Proveedor falso guionado; cliente OpenAI-compatible contra un servidor HTTP local stub (requests válidos, tool calls, usage, errores tipificados, tope de costo) y replay de fixtures. La prueba de fuga de clave cruza este seam y el de artefactos.
  4. **Verificadores:** funciones puras desde la Tarea + registro del Intento hacia el veredicto; tests de tabla por categoría con casos positivos, negativos y límite.
  5. **Runner y métricas:** derivación determinista de semillas, reanudación sin duplicados, corte por presupuesto; pass^k, IC bootstrap, Wilson y costo con valores dorados calculados a mano; reproducibilidad del reporte (mismas entradas → mismo hash salvo timestamps).
  6. **Calibración:** generación de hoja ciega (no filtra modelo ni veredicto), ingesta y cálculo de acuerdo/κ con ejemplo trabajado (acuerdo perfecto y caso de azar), más desacuerdos.
- **Módulos a testear:** todos los anteriores a través de sus seams; el Proveedor falso y los Jueces falsos son adaptadores de prueba, no mocks de colaboradores internos.
- **Prior art en el programa:** verificación de hashes y manifiestos de los bancos de rag-sin (`verificar_bancos_evaluacion_sin.py`), convención de reportes de evaluación de rag-sin y los tests de Proveedor falso de Vox. Se reutiliza el enfoque, no se copia código sin atribución.
- **TDD:** cada ticket se implementa en ciclos rojo → verde por franja vertical; lint, typecheck y suite completa al cierre; `/code-review` antes de mergear a `main`.

## Out of Scope

- Leaderboard público, sitio web, API hospedada, cuentas o panel de resultados.
- Entrenamiento, fine-tuning o destilación de modelos; embeddings pagos.
- Evals de voz/audio (barge-in, TTS, STT, latencia de audio): pertenecen a Vox.
- Usar el holdout v4 de rag-sin, casos no publicados de otros workstreams o datos personales reales.
- Afirmar no contaminación, independencia estadística fuerte o superioridad entre modelos con N y k chicos; ranking definitivo.
- Seguridad avanzada (jailbreaks multi-turno, red teaming, cobertura de ataques amplia).
- Crear repo en GitHub, push, PyPI, deploy o anuncios durante Fase A/B sin OK del owner (ADR 0004 del programa); claves pagas nuevas (ADR 0003 del programa).
- Adaptadores para APIs no compatibles con OpenAI en v0.1.

## Further Notes

- **Evidencia:** no se publica ningún número de modelos reales que no venga de una corrida registrada (fecha, commit, hash, N, k). Sin clave, el reporte v0.1 se entrega con el comando reproducible y la marca "pendiente de clave OpenCode Go"; nunca se rellenan cifras.
- **Dependencias entre workstreams:** P4 arranca en paralelo con harness, taxonomía y Tareas nuevas propias; la reutilización de rag-sin/Vox queda en tickets con bloqueo externo y fecha de corte. Ver ADR 0002.
- **Decisiones pendientes del owner** (elevadas en el resumen de Fase A):
  1. ¿Quién etiqueta la muestra ciega de calibración humana del Juez (Juan u otra persona) y cuándo?
  2. Modelos finales de la corrida multi-modelo (3–5 de familias distintas) y N/k objetivo para v0.1 (recomendación: 5 modelos, N=3, k=1 y 2; sujeto al cupo de OpenCode Go).
  3. ¿Se mantiene la categoría opcional de seguridad básica (5 Tareas) en v0.1 o se recorta?
  4. Aprobación para crear el repo público en GitHub, nombre/descripción y publicación de v0.1 (Fase B).
  5. Fecha de corte para confirmaciones de P1/P2 antes de activar el lote de contingencia.
- **Riesgos y mitigaciones:**
  - *Tareas ambiguas o poco validadas* → verificadores determinísticos, tests de tabla, revisión por dos pasadas y schema estricto.
  - *Contaminación* → el banco es abierto y se declara; nunca se presenta como holdout; si se quiere afirmar mejora no vista, crear casos nuevos no publicados.
  - *Costo/cupo* → Proveedor falso por defecto, tope por corrida, modelo barato para dev, Juez con caché y solo en corrida final, fixtures de replay.
  - *Dependencia de P1/P2* → Tareas nuevas propias primero; reutilización condicionada a confirmación, hash y licencia; contingencia para el piso de 100.
  - *Percepción de "otro repo de benchmarks"* → foco en verificadores serios, calibración humana del Juez, estadística con IC, costos/latencias medidos y límites honestos.
  - *Sobrecosto de mantenimiento* → alcance v0.1 acotado, pocas categorías, sin UI ni servicio hospedado.
- **Orden de trabajo:** los tickets 01, 02 y 03 son la base; 04–08 construyen el banco nuevo; 09–10 suman reutilizadas; 11–13 agregan métricas/reporte, calibración y empaquetado; 14 es contingencia; 15 cierra v0.1.
