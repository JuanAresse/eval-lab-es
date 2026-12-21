# 0003 — Esquema de tareas versionado y verificación determinística primero

El banco debe ser legible por máquina, versionado, reutilizable por terceros y
calificable sin ambigüedad, pero cada categoría necesita un contexto de
ejecución distinto (APIs simuladas, paquetes de evidencia, perfiles y sesiones,
JSON Schema objetivo, canarios). Se adopta un **Banco de tareas** publicado como
JSONL ordenado por `id` + JSON Schema versionado (versión de esquema v1) +
**Manifiesto**. Cada **Tarea** es un registro con: `schema_version`, `id`
estable con prefijo de categoría y origen, `categoria` (`tool_calling`,
`rag_insuficiencia`, `memoria`, `salida_estructurada`, `seguridad`), `origen`
(`nueva`, `rag_sin`, `vox`) con procedencia y licencia cuando aplica,
`enunciado` en español, `setup` propio de la categoría (herramientas
simuladas y estado inicial; pasajes con IDs; perfiles y sesiones; JSON Schema
objetivo; canarios y PII sintética) y un `verificador` declarativo.

La verificación es determinística siempre que sea posible (estado final,
argumentos, citas, abstención, JSON, canarios). El **Juez** LLM se reserva para
contenido abierto y nunca sustituye una comprobación determinística disponible;
su veredicto es estructurado (pass, motivo, evidencia) y se calibra contra
etiquetas humanas. Los verificadores son funciones puras sobre el **Intento**
respuesta + tool calls + estado final + traza y no dependen del **Proveedor**.
Cada intento guarda salida cruda, veredicto, detalle y traza.

## Alternativas consideradas

- **YAML/texto plano con scripts ad-hoc**: difícil de validar y de reutilizar
  por terceros.
- **Confiar todo al Juez LLM**: caro, sesgado y no reproducible; el research
  pide separar efecto del modelo de efecto del eval.

## Consecuencias

El esquema v1 es contrato público: todo cambio incompatible sube la versión del
esquema y se documenta. Los campos exactos de cada categoría se fijan en el
JSON Schema del ticket 02.
