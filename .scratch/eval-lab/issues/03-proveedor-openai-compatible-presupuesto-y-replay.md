# 03: Proveedor OpenAI-compatible con presupuesto, costos, latencia y replay

**What to build:** El adaptador real OpenAI-compatible del harness: configuración por modelo (nombre, URL base, timeout, precios por millón de tokens de entrada/salida cuando existan), lectura de `OPENCODE_API_KEY` desde el entorno o `.env.local` (nunca impresa ni persistida), chat con herramientas y formato JSON, captura de tokens y latencia, reintentos acotados con errores tipificados, tope de costo por **Corrida** que detiene la ejecución y modo grabación/reproducción (replay) de respuestas para tests sin red. Configuración de ejemplo para OpenCode Go (`https://opencode.ai/inference/go/openai/v1`).

**Blocked by:** 01 — Tracer bullet: tool calling de punta a punta con Proveedor falso

**Status:** resolved

- [ ] Cliente OpenAI-compatible contra un servidor HTTP local de prueba: arma requests válidos (modelo, mensajes, herramientas, formato JSON, semilla), interpreta contenido, tool calls y `usage`, y registra tokens, latencia y costo con la tabla de precios configurada.
- [ ] Sin precio configurado el costo se reporta "no disponible" (nunca 0); al alcanzar el tope de costo de la **Corrida** la ejecución se detiene y queda registrada como incompleta.
- [ ] `OPENCODE_API_KEY` se lee del entorno o de `.env.local`; un test falla si la clave aparece en logs, trazas, errores, reportes o artefactos.
- [ ] Errores del **Proveedor** (timeout, 401/403, 429, 5xx, respuesta inválida) se tipifican con código estable y se registran como **Intentos** fallidos sin romper la corrida completa.
- [ ] El modo replay reproduce una corrida grabada sin red con los mismos resultados; hay fixture de grabación en el repo.
- [ ] `.env.example` documenta `OPENCODE_API_KEY` y `OPENCODE_GO_BASE_URL`; configuración de modelos candidatos sin claves; tests en verde con servidor stub.

## Comments

**2026-12-22 ? Resuelto.** Implementado y mergeado: proveedor OpenAI-compatible con `x-opencode-session`, `usage.opencode`/`list_cost`, costos, presupuesto global y por modelo, errores tipificados, replay; luego pacing por modelo (`rate_limit_rpm_por_modelo`, glm a 18 RPM) y fix para omitir `name` en mensajes tool (Claude v?a OpenCode Go). Tests con stub HTTP local, sin red.
