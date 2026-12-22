# Changelog

Todos los cambios relevantes de Eval-lab ES se documentan en este archivo. El
formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el
versionado usa [SemVer](https://semver.org/lang/es/).

## [v0.1.0] — 2026-12-21

Primera versión publicable (local; la publicación remota requiere OK del owner).
La corrida real multi-modelo y la calibración humana del Juez quedan
**pendientes de ejecutar/etiquetar**; no se incluyen métricas inventadas.

### Agregado

- **Harness** `eval-lab` (paquete `eval-lab-es`, Python ≥3.11) con CLI `demo`,
  `run`, `report`, `dataset manifest/verify` y `calibration sheet/analyze`;
  proveedores `fake` (determinista, sin red) y `openai-compatible` (OpenCode
  Go), presupuesto global y por modelo, reintentos acotados, semillas
  derivadas por Intento, concurrencia y trazas por Intento.
- **Banco de tareas v0.1 congelado**: 120 Tareas en cinco categorías — 60
  nuevas (tool calling 20, RAG 10, memoria 15, salida estructurada 10,
  seguridad básica 5 incluida) + 45 reutilizadas de rag-sin v2/v3 (25
  respondibles + 20 insuficiencias) + 15 reutilizadas de Vox (8 tool calling +
  7 memoria) — con JSON Schema v1, manifiesto SHA-256 y verificación offline.
- **Ensamblador reproducible** `scripts/ensamblar_banco_v01.py` (lee los siete
  JSONL, valida schema/Pydantic, rechaza duplicados, ordena por `id`, verifica
  con `dataset verify`) y **configuración de la corrida real**
  `configs/run-v0.1.json` (`v0.1-20261221`, 5 modelos, N=3, k=[1, 2], semilla
  42, presupuesto USD 3/2, max_workers 6, max_retries 3, pacing 18 RPM para
  `glm-5.4`, juez `gpt-5.6-luna`/`claude-haiku-5-5` modo `rep0`).
- **Verificadores determinísticos** para tool calling con APIs simuladas, RAG
  con evidencia insuficiente y abstención, memoria multi-sesión, salida
  estructurada JSON estricta y seguridad básica con canarios/PII sintética.
- **Juez LLM** con rúbrica en español, salida JSON estructurada, selección de
  modelo de otra familia, caché y Juez falso para tests; **calibración humana**
  con hoja ciega, acuerdo bruto, κ de Cohen con IC bootstrap, matriz de
  confusión y desacuerdos.
- **Métricas y reporte reproducible** JSON + Markdown: pass^k con IC 95 %
  (bootstrap estratificado por categoría y Tarea; Wilson para k=1), costo,
  latencia p50/p95, errores del proveedor, calibración, declaración de
  contaminación y límites.
- **Automatización de cierre**: `scripts/eval_real.py` y `make eval` para la
  corrida real v0.1 en `docs/reportes/v0.1` (sin clave falla con «pendiente de
  clave OpenCode Go»), y `scripts/actualizar_readme_v01.py` para insertar de
  forma determinista la tabla real en el README entre marcadores
  `RESULTADOS-V01` (o dejar «pendiente de corrida» sin inventar cifras).
- **Documentación**: README en español con resumen en inglés, evaluación y
  metodología v0.1 (`docs/evaluacion-v0.1.md`), guía de reproducibilidad,
  calibración humana, ADRs 0001–0004, atribución y notas de reutilización de
  rag-sin y Vox.
- **Empaquetado**: Dockerfile multi-stage slim sin root, `docker-compose.yml`,
  `Makefile`, CI de GitHub Actions (tests, lint, formato, tipos, manifiesto,
  README sincronizado, demo offline y Docker), `LICENSE` (MIT),
  `LICENSE-DATASET` (CC-BY-4.0) y `.env.example` sin claves.

### Pendiente para el cierre operativo

- Ejecutar la corrida real multi-modelo con `OPENCODE_API_KEY` y publicar los
  artefactos en `docs/reportes/v0.1/` (el README y este changelog no afirman
  resultados de modelos reales hasta entonces).
- Etiquetar a ciegas la muestra de calibración humana del Juez (40–60 Intentos)
  y analizarla con `eval-lab calibration analyze`.
- Publicación remota (repo público, push, tag remoto, anuncio) solo con OK
  explícito del owner (ADR 0004 del programa).
