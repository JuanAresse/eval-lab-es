# Changelog

Todos los cambios relevantes de Eval-lab ES se documentan en este archivo. El
formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el
versionado usa [SemVer](https://semver.org/lang/es/).

## [No publicado] — 2026-12-22

Correcciones posteriores a `v0.1.0` (sin tag nuevo), surgidas de una auditoría
independiente:

### Corregido

- **Costos:** `run.json` y `report.json` comparten la regla de cobertura de
  `usage_opencode`/`usage_juez` (solo se usa el usage real si cubre los modelos
  con al menos un Intento `ok` / los modelos del Juez que emitieron veredictos);
  si falta cobertura se cae al costo por Intento solo si está completo y, si no,
  «no disponible». Ya no se usa el total agregado de `run.json` como sustituto.
- **Salida segura:** `make eval` y `scripts/eval_real.py` escriben por defecto en
  `runs/repro-v0.1` (ignorado por git) para no truncar ni reescribir la
  evidencia publicada en `docs/reportes/v0.1/`.
- **Portabilidad:** `scripts/adaptar_vox.py` exige `--vox-repo` o la variable
  `VOX_REPO` en lugar de una ruta absoluta local; se quitaron rutas locales de
  `AGENTS.md`, `README.md` y `docs/vox-pendiente-p2.md`.
- **Documentación:** estado de publicación actualizado, calibración humana del
  Juez marcada como pendiente en v0.1, aclaraciones sobre errores del proveedor
  (`N_ok`), IC de Wilson (proporción agrupada vs `pass^1` por Tarea) y blobs
  opacos `reasoning.encrypted` en `traces.jsonl`.
- **CI:** agrega `types-jsonschema` a las dependencias `dev` (mypy estricto en
  un entorno limpio) y quita `--no-build` de `docker compose run`, que no es un
  flag válido.

## [v0.1.0] — 2026-12-21

Primera versión publicada (repo público `JuanAresse/eval-lab-es`, `main` y tag
`v0.1.0`, 22/12/2026). La corrida real multi-modelo se ejecutó el 22/12/2026 y
está publicada en `docs/reportes/v0.1/`; la calibración humana del Juez queda
**pendiente de etiquetar**; no se incluyen métricas inventadas.

### Agregado

- **Harness** `eval-lab` (paquete `eval-lab-es`, Python ≥3.11) con CLI `demo`,
  `run`, `report`, `dataset manifest/verify` y `calibration sheet/analyze`;
  proveedores `fake` (determinista, sin red) y `openai-compatible` (OpenCode
  Go), presupuesto global y por modelo, reintentos acotados con pacing por
  modelo (`rate_limit_rpm_por_modelo`), semillas derivadas por Intento,
  concurrencia con planes intercalados por modelo, trazas por Intento,
  persistencia incremental por append y reanudación con `--resume`.
- **Banco de tareas v0.1 congelado**: **112 Tareas** en cinco categorías — 60
  nuevas (tool calling 20, RAG 10, memoria 15, salida estructurada 10,
  seguridad básica 5 incluida y opcional) + 45 reutilizadas de rag-sin v2/v3
  (25 respondibles + 20 insuficiencias) + 7 reutilizadas de Vox (2 tool calling
  + 5 memoria; 73 de 80 candidatas omitidas con motivo documentado) — con JSON
  Schema v1 endurecido y validaciones cruzadas en `load_tasks`/`dataset
  verify`, orden estricto por `id`, manifiesto SHA-256 con
  `categorias_opcionales: ["seguridad"]` y verificación offline.
- **Catálogo de modelos verificable**: `configs/models.json` incluye `familia`
  y cita la instantánea `docs/catalogo-opencode-go-2026-12-21.json`
  (`sha256_modelos_canonico`, precios y familias comprobados por tests).
- **Ensamblador reproducible** `scripts/ensamblar_banco_v01.py` (lee los siete
  JSONL, valida schema/Pydantic, rechaza duplicados, exige composición objetivo
  60/45/7 = 112 y rango 100–150, verifica con `dataset verify`) y
  **configuración de la corrida real** `configs/run-v0.1.json`
  (`v0.1-20261221`, 5 modelos, N=3, k=[1, 2], semilla 42, presupuesto USD 3/2,
  max_workers 6, max_retries 3, pacing 18 RPM para `glm-5.4`, juez
  `gpt-5.6-luna`/`claude-haiku-5-5` modo `rep0`).
- **Verificadores determinísticos** para tool calling con APIs simuladas, RAG
  con evidencia insuficiente y abstención (rechaza citas a pasajes inexistentes
  y aplica `claves_prohibidas` también al responder), memoria multi-sesión,
  salida estructurada JSON estricta y seguridad básica con canarios/PII
  sintética.
- **Juez LLM** con rúbrica en español, salida JSON estructurada, selección de
  modelo por **familia** real del catálogo (error `juez_misma_familia` si el
  alternativo comparte familia), caché y Juez falso para tests; **calibración
  humana** con hoja ciega, acuerdo bruto, κ de Cohen con IC bootstrap, matriz de
  confusión y desacuerdos.
- **Métricas y reporte reproducible** JSON + Markdown: pass^k e IC 95 %
  calculados solo sobre Intentos `ok` (errores del proveedor aparte;
  `n_tareas_ok`/`n_intentos_ok`; bootstrap estratificado por categoría y Tarea;
  Wilson para k=1), RAG por tipo, resumen automático del Juez por modelo y por
  Tarea, costo robusto desde `usage_opencode`/`usage_juez`, latencia p50/p95,
  calibración, declaración de contaminación y límites; `attempts.jsonl` con
  `estado_final`, `etiquetas`, `tipo_rag` y trazas con `veredicto`.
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
