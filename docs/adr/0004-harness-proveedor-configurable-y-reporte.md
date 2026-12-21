# 0004 — Harness con Proveedor configurable, presupuesto y reporte reproducible

El programa tiene presupuesto USD 0 en efectivo: solo se usa `OPENCODE_API_KEY`
(OpenCode Go) cuando exista, y los tests no pueden depender de red ni claves.
Todo acceso a modelos pasa por una interfaz de **Proveedor** con dos adaptadores:
**Proveedor falso** determinista y sin red (guiones por **Tarea**, semilla fija;
tests, CI y demo offline) y proveedor OpenAI-compatible configurable por URL
base, modelo, timeout y tope de costo por **Corrida** (OpenCode Go:
`https://opencode.ai/inference/go/openai/v1`). La clave se lee de `.env.local` o
del entorno y nunca se escribe en logs, trazas, artefactos ni reportes. Se
agrega grabación/reproducción de respuestas para tests sin red.

Cada corrida registra modelo, URL base sin secreto, fecha, commit, hash del
banco y de la configuración, semilla, N, k, tokens, costo estimado con tabla de
precios versionada y latencia p50/p95. Sin precio conocido el costo se reporta
"no disponible", nunca 0. La métrica principal es **pass^k** con N
**Repeticiones** por **Tarea**; el reporte incluye IC 95 % (Wilson sobre
intentos para k=1 y bootstrap estratificado por categoría y Tarea con semilla
fija para pass^k), tasa de error del proveedor por separado y desglose por
categoría y origen. El **Juez** usa, cuando hay clave, un modelo de familia
distinta al modelo evaluado y se calibra contra una muestra humana ciega
(acuerdo bruto y κ de Cohen con IC). Sin `OPENCODE_API_KEY`, la corrida real
queda documentada como comando y "pendiente de clave OpenCode Go".

## Alternativas consideradas

- **Acoplarse a un SDK de proveedor**: lock-in y tests dependientes de red.
- **Correr siempre contra APIs reales**: costo, cupo y flakiness innecesarios.

## Consecuencias

La demo y la CI muestran resultados del **Proveedor falso** claramente
marcados; ningún resultado de modelos reales se publica sin corrida registrada.
La lista de modelos candidatos y precios se carga del catálogo vigente al
correr; no se inventan precios.
