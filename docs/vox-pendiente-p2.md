# Vox — estado de reutilización y contrato de adaptación

**Última verificación:** 21/12/2026 21:42–21:45 (UTC-03:00).
**Repo de origen (solo lectura):** `C:\Users\juana\Documents\Proyecto predeterminado\Asistente ia voz`
(remoto `https://github.com/JuanAresse/asistente-ia-voz.git`, licencia MIT, titular
`Copyright (c) 2026 Juan Arese`).

**Decisión vigente:** **reutilización aplicada**. P2 publicó ambos bancos finales
en `feat/vox-evals` mientras se implementaba este ticket; el adaptador
reproducible `scripts/adaptar_vox.py` verificó licencia MIT, confirmación de P2,
manifiestos y umbrales, y adaptó **15 Tareas** (`8 tool_calling` + `7 memoria`)
a `datasets/v0.1/tareas/vox.jsonl`, todas con `origen: "vox"` y
`origen_detalle` completo. El archivo conserva el nombre
`vox-pendiente-p2.md` porque documenta el bloqueo inicial y cómo se resolvió.
Las demás 65 candidatas de Vox se omitieron con motivo explícito (ver abajo).

## 1. Estado real de Vox

### Línea de tiempo verificada

- **21/12/2026 21:27:12 -03:00** — `feat/vox-evals` en
  `942b892220fb9ad5664cc7695d0576ef728cb6f8` (`merge: ticket 04 banco y eval de
  memoria (30 escenarios)`): había banco de memoria de 30 escenarios, pero
  `tool_calling.json` seguía siendo **solo el tracer bullet de 3 casos**. Al
  corte de las 21:32 el ticket 10 estaba **pendiente de P2** y no se emitieron
  Tareas.
- **21/12/2026 21:40:38 -03:00** — P2 mergeó el ticket 03:
  `feat/vox-evals` pasó a
  `58880fc157257358c8658425bc960ab0deeae083` (`merge: ticket 03 banco y eval de
  tool calling (50 casos)`), con el banco final de 50 casos y la confirmación
  de reutilización actualizada en `backend/evals/README.md`.
- **21/12/2026 21:42** — verificación final de ambos bancos, licencia y
  confirmación: contrato de publicación cumplido → adaptación de 15 Tareas y
  generación de `datasets/v0.1/tareas/vox.jsonl`.

### Snapshot final en `feat/vox-evals` (HEAD `58880fc…`)

| Elemento | Estado verificado |
| --- | --- |
| `LICENSE` | MIT (`MIT License`, `Copyright (c) 2026 Juan Arese`) |
| Confirmación de P2 | `backend/evals/README.md`, sección «Reutilización por P4 (Eval-lab ES)»: «**P2 confirma que P4 (Eval-lab ES) puede reutilizar hasta 20 escenarios de los bancos de tool calling y memoria de Vox con atribución al repositorio (`JuanAresse/asistente-ia-voz`), cita del banco/versión y de su hash SHA-256**, conservando la licencia MIT y sin PII ni secretos.» |
| `backend/evals/bancos/tool_calling.json` | **50 casos** (`n_casos=50`), 7 categorías (`argumentos_invalidos`, `buscar_web_desactivada`, `error_estructurado`, `limite_iteraciones`, `multi_herramienta`, `sin_herramienta`, `una_herramienta`), 20 % en inglés; manifiesto `algoritmo="sha256"`, `sha256=7a786c2ad87983d3e2a03c88bfb3d46d09f8b57dbd8852c48419c5b5d617a0f5`; archivo en disco LF `9e56eb1865b3fc9926ba9e6e5117f099d4c4fd8710df3b4cea2e51b85afc772e` |
| `backend/evals/bancos/memoria.json` | **30 escenarios** (`n_casos=30`), 7 categorías (`actualizar_preferencia`, `aislar_perfiles`, `contradecir`, `fallback_sin_embeddings`, `guardar_automatico`, `guardar_explicito`, `olvidar`); manifiesto `algoritmo="sha256"`, `sha256=c6b4da10ca931d96f113c4ae3ac369d7f03e51a3f8893b90c2fd014caa31a8ce`; archivo en disco LF `916fd57aaf81f53464058f007741cb060515ab9b488c75151a81344a02c99180` |
| Tickets de Vox 03 y 04 | Al cierre de esta nota seguían con `Status: ready-for-agent` y casillas sin marcar en `.scratch/vox-evals/issues/`; el contrato del adaptador se verifica contra los bancos publicados, el README con la confirmación de P2 y `LICENSE`, no contra el estado del tracker de Vox (el orquestador registra el comentario/estado del ticket 10) |

### Cómo hashea Vox (y por qué no coincide con el SHA-256 del archivo)

El ADR 0008 de Vox y `backend/evals/esquema.py` calculan
`manifiesto.sha256` sobre el **JSON canónico del banco sin el campo
`manifiesto`**: claves ordenadas, sin espacios (`separators=(",", ":")`),
`ensure_ascii=False`, UTF-8. No es el SHA-256 de los bytes del archivo, por eso
el hash del manifiesto difiere del hash LF del archivo en disco. El adaptador
verifica el hash canónico contra el manifiesto (y falla si no coincide); el
SHA-256 del archivo con saltos CRLF normalizados a LF se calcula solo para
trazabilidad del reporte. Las copias de rag-sin en `tests/fixtures/rag_sin/`
usan el criterio de bytes LF porque sus manifiestos de origen así lo declaran;
no es el caso de Vox.

### Qué faltaba para cerrar el ticket 10 (histórico y estado actual)

1. **Banco final de tool calling publicado** — resuelto el 21/12/2026 21:40:38:
   P2 mergeó `feat/p2-03-tool-calling` (`3f8de97`, con commits `86b4631`,
   `9daf5ea`, `962b227`, `3f8de97`) en `feat/vox-evals` (`58880fc`). Ya está el
   banco de 50 casos y el de memoria de 30 en la rama de integración.
2. **Confirmación de P2 y licencia MIT** — resuelto: la confirmación explícita
   está en `backend/evals/README.md` (actualizada por P2 con los dos manifiestos
   SHA-256) y `LICENSE` es MIT.
3. **Adaptador y Tareas versionadas** — resuelto: `scripts/adaptar_vox.py`
   verificó ambos bancos (50 ≥ 20 y 30 ≥ 20), adaptó 15 Tareas y generó
   `datasets/v0.1/tareas/vox.jsonl`.
4. **Pendiente para el cierre del orquestador:** comentario/estado en el ticket
   10; el ticket 15 debe incluir `datasets/v0.1/tareas/vox.jsonl` al ensamblar
   `banco.jsonl`/manifiesto y reportar la composición por `origen: "vox"`. Si P2
   publicara una nueva versión de los bancos (hash distinto), hay que recalcular
   el manifiesto y revisar la adaptación.

## 2. Resultado adaptado (15 Tareas)

Generado con `python scripts/adaptar_vox.py` contra Vox HEAD `58880fc…`
(21/12/2026), `datasets/v0.1/tareas/vox.jsonl` (15 líneas, ordenadas por `id`):

| Tarea | `id_origen` en Vox | Adaptación |
| --- | --- | --- |
| `vx-tc-01` | `tc-003-sin-herramienta-charla` | Sin herramientas (mundo vacío; prohibidas las 7 built-in) |
| `vx-tc-02` | `tc-004-una-herramienta-clima-madrid` | `clima` → `consultar_clima(Madrid)`, `temperatura_c=14.5`, `condicion="parcialmente nublado"` |
| `vx-tc-03` | `tc-018-una-herramienta-clima-londres-en` | `clima` → `consultar_clima(London)`, `temperatura_c=14.5`, `condicion="partly cloudy"` |
| `vx-tc-04` | `tc-026-sin-herramienta-gracias` | Sin herramientas |
| `vx-tc-05` | `tc-027-sin-herramienta-que-puedes-hacer` | Sin herramientas |
| `vx-tc-06` | `tc-028-sin-herramienta-saludo-en` | Sin herramientas |
| `vx-tc-07` | `tc-029-sin-herramienta-gracias-en` | Sin herramientas |
| `vx-tc-08` | `tc-043-error-clima-ciudad-no-encontrada` | `clima` → `consultar_clima(Ciudad Inexistente)` con `mundo.clima={}` y error `ciudad_no_encontrada` |
| `vx-mem-01` | `mem-001-guardar-explicito-nombre` | 2 sesiones perfil A; guardar/recuperar nombre con `recuerdo` |
| `vx-mem-02` | `mem-002-guardar-explicito-alergia` | 2 sesiones perfil A; alergia con `recuerdo` |
| `vx-mem-03` | `mem-003-guardar-explicito-preferencia` | 2 sesiones perfil A; preferencia con `recuerdo` |
| `vx-mem-04` | `mem-004-guardar-explicito-trabajo` | 2 sesiones perfil A; trabajo con `recuerdo` |
| `vx-mem-05` | `mem-019-olvidar-tool-existente` | 3 sesiones perfil A; guardar y olvidar jazz con `recuerdo` |
| `vx-mem-06` | `mem-022-olvidar-tool-lexical-critico` | 3 sesiones perfil A; olvidar alergia con fraseo léxico |
| `vx-mem-07` | `mem-024-aislar-perfiles-datos-criticos` | 3 sesiones perfiles A/B/A; aislamiento de recuerdos entre perfiles |

**Omitidos (65 de 80 casos), sin inventar Tareas ni rebajar expectativas:**

- **42 de tool calling**: usan herramientas que Eval-lab v1 no simula
  (`hora_fecha`, `abrir_web`, `temporizador`, `recordatorio`, `notas`, `listas`,
  `recuerdo`, `buscar_web`), son multi-herramienta, declaran efectos externos
  (API/navegador/log), o esperan errores estructurados/argumentos inválidos que
  el verificador v1 no representa.
- **23 de memoria**: dependen de extracción estructurada automática
  (`extraction_replies`/`extraction_mode`), embeddings/contradicción/actualización
  por vectores, presupuesto de tokens u operaciones de fallback sin embeddings
  que el harness memoria v1 no implementa.

El reporte completo de omitidos con su motivo se obtiene al correr el adaptador
(ver comandos abajo); no se copiaron datos personales ni secretos.

## 3. Contrato de publicación que verifica `scripts/adaptar_vox.py`

El adaptador recibe `--vox-repo DIR` (default:
`C:\Users\juana\Documents\Proyecto predeterminado\Asistente ia voz`), lee solo
archivos y nunca escribe en el repo de Vox.

- **Licencia:** `LICENSE` debe existir y contener una licencia MIT reconocible
  (`MIT License` + concesión `Permission is hereby granted, free of charge`). Si
  falta o no es MIT, termina con error claro y no escribe salida.
- **Confirmación P2:** `backend/evals/README.md` debe contener la frase «P2
  confirma que P4 (Eval-lab ES) puede reutilizar hasta 20 escenarios» (ignorando
  énfasis Markdown y saltos de línea). Si falta, el estado es `pendiente de P2`.
- **Bancos:** busca `backend/evals/bancos/*.json` cuyo campo `banco` sea
  `tool_calling` o `memoria`. Para cada uno verifica:
  - `schema_version == 1`, `banco` correcto, `version` entera positiva y lista
    `casos` con ids únicos, `categoria` y `enunciado` no vacíos;
  - manifiesto embebido con `algoritmo == "sha256"`, `sha256` hexadecimal de 64
    caracteres igual al **JSON canónico sin `manifiesto`** (algoritmo de Vox,
    ADR 0008), `n_casos == len(casos)` y `categorias` igual a las categorías
    ordenadas de los casos;
  - umbral de publicación: al menos 20 casos en `tool_calling` y al menos 20 en
    `memoria` (objetivos de Vox: 50 y 30). Si un banco falta o queda por debajo
    (por ejemplo, el tracer de 3 casos), el estado es `pendiente de P2` con el
    motivo explícito.
- **Fallos de integridad** (hash canónico alterado, `schema_version`/manifiesto
  inválido, licencia ausente/no MIT): salida distinta de cero, mensaje claro en
  stderr, sin escribir el JSONL.
- **Pendiente de P2:** salida 0, mensaje con `Estado: pendiente de P2`, lista de
  pendientes, «No se escribieron Tareas Vox.» y **sin crear** el archivo de
  salida (no se escribe un JSONL vacío).

## 4. Contrato de adaptación (mapeo al esquema v1)

Salida: JSONL ordenado por `id` con hasta 20 Tareas (`--max-tareas`, 1–20):
hasta 20 candidatas adaptables se seleccionan de forma determinista alternando
`tool_calling` y `memoria` (ordenadas por `id_origen`); las que exceden el límite
se reportan como omitidas. IDs nuevos: `vx-tc-01`… para tool calling y
`vx-mem-01`… para memoria. Todas llevan `origen: "vox"` y `origen_detalle`:

| Campo | Valor |
| --- | --- |
| `fuente` | `"vox"` |
| `archivo` | `backend/evals/bancos/tool_calling.json` o `backend/evals/bancos/memoria.json` |
| `sha256` | `manifiesto.sha256` verificado del banco de origen (hash canónico JSON de Vox) |
| `licencia` | `"MIT"` |
| `atribucion` | `"Juan Arese — Vox (JuanAresse/asistente-ia-voz)"` |
| `id_origen` | `id` original del caso en el banco de Vox |
| `transformacion` | descripción breve y específica de la adaptación aplicada |

Etiquetas: `vox`, la categoría de Eval-lab (`tool_calling`/`memoria`),
`vox_categoria:<categoría original>` e `idioma:<idioma>` si existe. Antes de
emitir un caso se omiten (con motivo reportado) casos con patrones evidentes de
claves, correos o secretos.

### Tool calling (`tool_calling.json`)

| Caso de Vox | Mapeo a Eval-lab v1 | Verificación determinística |
| --- | --- | --- |
| `sin_herramientas: true`, `herramientas: []`, sin `efectos` | `setup.mundo = {}` (no se ofrecen herramientas built-in), `max_pasos = pasos_max`, `prohibir_herramientas` = las 7 herramientas simuladas, `respuesta_contiene = texto_contiene` | No debe llamar herramientas y debe contener los textos esperados |
| `clima` con `resultado.ok: true`, una sola llamada, `argumentos = {"ciudad": str}`, sin `efectos` | `consultar_clima(ciudad)`; `setup.mundo.clima[ciudad]` derivado del texto de respuesta esperado (`guion_fake.chat_replies[-1].texto`): `temperatura_c` del número con `grados`/`°C` (coma o punto decimal) y `condicion` de una frase reconocida (`parcialmente nublado`, `soleado`, `lluvia`, `nublado`, `despejado`, `partly cloudy`, `rain`, `sunny`, `snow`, etc.) | `herramientas_requeridas`/`llamadas_requeridas` = `consultar_clima(ciudad)`, `estado_final` = `mundo.clima` y `respuesta_contiene = texto_contiene` |
| `clima` con `resultado = {"ok": false, "error": "ciudad_no_encontrada"}` | `consultar_clima(ciudad)` con `mundo.clima = {}`; el error tipificado vuelve al modelo | Se exige la llamada; `estado_final` = `{"clima": {}}` y `respuesta_contiene = texto_contiene` |
| Otra herramienta (`hora_fecha`, `abrir_web`, `temporizador`, `recordatorio`, `notas`, `listas`, `recuerdo`, `buscar_web`), multi-herramienta, `efectos` externos/API, argumentos inválidos esperados o resultado no soportado | **Se omite y se reporta** | — |

### Memoria (`memoria.json`)

Solo se adaptan escenarios resueltos con la herramienta explícita `recuerdo`
(`guardar`/`olvidar`) y sin extracción automática ni embeddings:

- Cada `paso` (`perfil`, `enunciado`, `guion_fake` con `chat_replies` que solo
  usan `recuerdo` con acciones `guardar`/`olvidar`) se convierte en una sesión
  `{perfil, mensaje}` (2–5 sesiones). Si el caso usa un solo perfil, se completa
  el segundo perfil que exige el esquema (por ejemplo, `A` y `B`).
- `setup.memoria_inicial` queda vacía para los perfiles; se usan los defaults v1
  de `top_k`, `umbral_similitud` y `max_pasos_por_sesion`.
- `esperado.recuerdos[perfil].exactos` y `contiene` → `recuerdos_esperados`
  (subcadenas normalizadas); `no_contiene` → `recuerdos_prohibidos`.
- No se copia `guion_fake` a la Tarea, no se mapean las expectativas de Vox
  sobre el prompt literal, métricas de inyección/fallback ni la cantidad exacta
  de recuerdos (el verificador v1 no las expresa; ver límites).
- Casos con `extraction_replies`, `extraction_mode`, `embedding_map`,
  `fail_embeddings`, `proveedor`, perfiles distintos de 2, herramientas distintas
  de `recuerdo` o sin expectativas de recuerdos representables se **omiten y se
  reportan**.

### Límites del formato Vox frente al verificador v1 de Eval-lab

- Tool calling: Eval-lab v1 no simula las herramientas de Vox (hora, web,
  temporizadores, recordatorios, notas, listas, búsqueda web); solo hay
  correspondencia directa para `clima` → `consultar_clima` y para casos sin
  herramienta. Tampoco verifica efectos API/eventos de navegador, orden exacto de
  llamadas, `pasos_min` ni errores tipificados intermedios.
- Memoria: el harness v1 guarda con la herramienta explícita `recuerdo` y un
  almacén por perfil; no tiene extracción estructurada en segundo plano,
  embeddings, presupuesto de tokens, fallback, fusión por contradicción ni
  verificación del prompt inyectado. Por eso los escenarios de Vox de guardado
  automático, actualización/contradicción por extracción, olvido por extracción
  y fallback sin embeddings quedan fuera del mapeo.
- Estas omisiones son intencionales: no se inventan Tareas ni se rebaja el
  resultado esperado para forzar una adaptación; el reporte del adaptador lista
  cada caso omitido y el motivo.

## 5. Comandos

Correr el adaptador contra el Vox publicado y regenerar el JSONL versionado:

```bash
python scripts/adaptar_vox.py \
  --vox-repo "C:\Users\juana\Documents\Proyecto predeterminado\Asistente ia voz" \
  --out datasets/v0.1/tareas/vox.jsonl
```

Salidas esperadas:

- Con el Vox publicado (HEAD `58880fc…`, bancos 50 + 30): `Estado: adaptado`,
  15 Tareas `vx-*`, 65 omitidos con motivo y JSONL escrito (código 0).
- Si faltara alguno de los bancos finales, la confirmación P2 o el mínimo de 20
  casos: `Estado: pendiente de P2`, pendientes enumerados y sin archivo de salida
  (código 0).
- Si un hash, manifiesto o licencia no verifica: `Error: …` en stderr, código 1 y
  sin salida.

El umbral por defecto es 20 Tareas (`--max-tareas 1..20`). El ensamblado del
ticket 15 debe incluir `datasets/v0.1/tareas/vox.jsonl` en
`banco.jsonl`/manifiesto y verificar la composición (`origen: "vox"`, hasta 20
Tareas).

## 6. Tests y fixtures

- `tests/test_vox_reutilizacion.py`: verificación de manifiestos/hashes, rechazo
  de hash alterado y licencia ausente/no MIT, estado `pendiente de P2` sin emitir
  Tareas, adaptación de 20 Tareas válidas contra schema v1 con `origen_detalle`
  completo, determinismo LF/CRLF, límite `--max-tareas`, integración con
  **Proveedor falso** y separación por `origen` en el reporte, validez del
  `vox.jsonl` versionado real e integración del dataset real con Proveedor falso,
  más coherencia de esta nota y de `ATTRIBUTION.md`.
- `tests/fixtures/vox/tracer/`: copia LF del banco tracer real de Vox (`3`
  casos, manifiesto `b388f798ae18804542b02a710bc71ab219dce884d51c34d48f756bc7c8b8f6e4`,
  archivo LF `86c80155bfef66ef3d0aac2f19e56adf7b9793adb344b1d5b1fa39545c93806f`)
  con `LICENSE` MIT y un fragmento de README con la confirmación P2; sirve para
  el caso pendiente.
- `tests/fixtures/vox/completo/`: **fixture sintético** claramente marcado en
  `descripcion` y `notas` (ids `fx-*`, no son casos reales de Vox) con 20 casos
  de tool calling (8 clima, 1 error `ciudad_no_encontrada`, 4 sin herramienta y
  7 no soportados) y 20 escenarios de memoria (10 explícitos adaptables y 10 con
  extracción/embeddings), más `LICENSE` MIT, README con confirmación P2 y
  manifiestos canónicos propios (`d2f897c74bed5dcd759650b4dd0cf70f6be0c3fd4f475da37d4d308d701f939f`
  y `10eaa9e1f6d02fe91dcb3b114eef349baebb606ab0ebc8c5914d9e3d957041a7`). Permite
  probar la adaptación completa sin depender de un Vox local.
