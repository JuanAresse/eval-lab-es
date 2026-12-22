# Vox — estado de reutilización y contrato de adaptación

**Última verificación:** 21/12/2026 23:40 (UTC-03:00), tras revisión de código del ticket 10; sincronizada con el cierre del ticket 15 (22/12/2026) cuando el banco v0.1 se reensambló con estas 7 Tareas.
**Repo de origen (solo lectura):** clon local de `https://github.com/JuanAresse/asistente-ia-voz.git`
(licencia MIT, titular `Copyright (c) 2026 Juan Arese`); en los comandos se
indica con `--vox-repo "<ruta-local-a-tu-clon-de-asistente-ia-voz>"` o la
variable `VOX_REPO`.

**Decisión vigente:** **reutilización aplicada con 7 Tareas** en
`datasets/v0.1/tareas/vox.jsonl` (`origen: "vox"`, `origen_detalle` completo):
**2 Tareas de tool calling** (`vx-tc-01`, `vx-tc-02`) y **5 Tareas de memoria**
(`vx-mem-01`…`vx-mem-05`). Las otras **73 candidatas** de los bancos publicados
de Vox se omiten con motivo explícito y reportado. El archivo conserva el nombre
`vox-pendiente-p2.md` porque documenta el bloqueo inicial, cómo se resolvió y el
contrato vigente tras la revisión.

## 1. Estado real de Vox

### Línea de tiempo verificada

- **21/12/2026 21:27:12 -03:00** — `feat/vox-evals` en
  `942b892220fb9ad5664cc7695d0576ef728cb6f8` (`merge: ticket 04 banco y eval de
  memoria (30 escenarios)`): había banco de memoria de 30 escenarios, pero
  `tool_calling.json` seguía siendo **solo el tracer bullet de 3 casos**. Al
  corte de las 21:32 el ticket 10 estaba **pendiente de P2**.
- **21/12/2026 21:40:38 -03:00** — P2 mergeó el ticket 03:
  `feat/vox-evals` pasó a
  `58880fc157257358c8658425bc960ab0deeae083` (`merge: ticket 03 banco y eval de
  tool calling (50 casos)`), con el banco final de 50 casos y la confirmación
  de reutilización actualizada en `backend/evals/README.md`.
- **21/12/2026 21:42** — verificación final de ambos bancos, licencia y
  confirmación: adaptación inicial de 15 Tareas.
- **21/12/2026 23:32–23:40** — revisión de código del ticket 10: se descartan
  casos de tool calling conversacionales/sin herramienta o en inglés, se
  endurecen las expectativas de tool calling y memoria (anclas mínimas,
  respuestas de sesión y no-op obligatorio a fallar), se omiten los escenarios
  de olvido sin expectativa positiva y se regenera **7 Tareas** contra los
  mismos bancos versionados de Vox.

### Snapshot final en `feat/vox-evals` (bancos sin cambios desde `58880fc…`)

| Elemento | Estado verificado |
| --- | --- |
| `LICENSE` | MIT (`MIT License`, `Copyright (c) 2026 Juan Arese`) |
| Confirmación de P2 | `backend/evals/README.md`, sección «Reutilización por P4 (Eval-lab ES)»: «**P2 confirma que P4 (Eval-lab ES) puede reutilizar hasta 20 escenarios de los bancos de tool calling y memoria de Vox con atribución al repositorio (`JuanAresse/asistente-ia-voz`), cita del banco/versión y de su hash SHA-256**, conservando la licencia MIT y sin PII ni secretos.» |
| `backend/evals/bancos/tool_calling.json` | **50 casos** (`n_casos=50`), 7 categorías (`argumentos_invalidos`, `buscar_web_desactivada`, `error_estructurado`, `limite_iteraciones`, `multi_herramienta`, `sin_herramienta`, `una_herramienta`), 20 % en inglés; manifiesto `algoritmo="sha256"`, `sha256=7a786c2ad87983d3e2a03c88bfb3d46d09f8b57dbd8852c48419c5b5d617a0f5`; archivo en disco LF `9e56eb1865b3fc9926ba9e6e5117f099d4c4fd8710df3b4cea2e51b85afc772e` |
| `backend/evals/bancos/memoria.json` | **30 escenarios** (`n_casos=30`), 7 categorías (`actualizar_preferencia`, `aislar_perfiles`, `contradecir`, `fallback_sin_embeddings`, `guardar_automatico`, `guardar_explicito`, `olvidar`); manifiesto `algoritmo="sha256"`, `sha256=c6b4da10ca931d96f113c4ae3ac369d7f03e51a3f8893b90c2fd014caa31a8ce`; archivo en disco LF `916fd57aaf81f53464058f007741cb060515ab9b488c75151a81344a02c99180` |
| Tickets de Vox 03 y 04 | Sus bancos están publicados en `feat/vox-evals` (merges `58880fc`/`942b892`) y el contrato del adaptador se verifica contra README/licencia/manifiestos; el orquestador registra el estado del ticket 10 y los tickets de Vox los cierra P2 |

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
   `9daf5ea`, `962b227`, `3f8de97`) en `feat/vox-evals` (`58880fc`). El banco
   de 50 casos y el de memoria de 30 están en la rama de integración.
2. **Confirmación de P2 y licencia MIT** — resuelto: confirmación explícita en
   `backend/evals/README.md` (con ambos manifiestos SHA-256) y `LICENSE` MIT.
3. **Adaptador y Tareas versionadas** — resuelto y revisado: `scripts/adaptar_vox.py`
   verifica ambos bancos (50 ≥ 20 y 30 ≥ 20), adapta 7 Tareas y genera
   `datasets/v0.1/tareas/vox.jsonl`.
4. **Ensamblado del banco v0.1 (ticket 15):** el banco congelado
   `datasets/v0.1/banco.jsonl`/`manifiesto.json` ya incluye las 7 Tareas Vox
   (2 tool calling + 5 memoria) y suma **112 Tareas** (60 nuevas + 45 rag-sin +
   7 Vox; `categorias_opcionales: ["seguridad"]`). Si P2 publicara una nueva
   versión de los bancos (hash distinto), hay que recalcular el manifiesto y
   revisar la adaptación.

## 2. Resultado adaptado (7 Tareas) y motivos de omisión

Generado con `python scripts/adaptar_vox.py` contra Vox `feat/vox-evals`
(`58880fc…`), `datasets/v0.1/tareas/vox.jsonl` (7 líneas, ordenadas por `id`):

| Tarea | `id_origen` en Vox | Adaptación |
| --- | --- | --- |
| `vx-tc-01` | `tc-004-una-herramienta-clima-madrid` | Caso en español: `clima` → `consultar_clima(Madrid)`, `temperatura_c=14.5`, `condicion="parcialmente nublado"`; `respuesta_contiene=["Madrid","14"]` |
| `vx-tc-02` | `tc-043-error-clima-ciudad-no-encontrada` | Caso en español: `clima` → `consultar_clima(Ciudad Inexistente)` con `mundo.clima={}` y error `ciudad_no_encontrada`; `respuesta_contiene=["Ciudad Inexistente"]` |
| `vx-mem-01` | `mem-001-guardar-explicito-nombre` | 2 sesiones perfil A; recuerdo esperado `"ana"`; respuesta de sesión 1 debe contener `"ana"` |
| `vx-mem-02` | `mem-002-guardar-explicito-alergia` | 2 sesiones perfil A; recuerdo esperado `"cacahuetes"`; respuesta de sesión 1 debe contener `"cacahuetes"` |
| `vx-mem-03` | `mem-003-guardar-explicito-preferencia` | 2 sesiones perfil A; recuerdo esperado `"cafe"`; respuesta de sesión 1 debe contener `"cafe"` |
| `vx-mem-04` | `mem-004-guardar-explicito-trabajo` | 2 sesiones perfil A; recuerdo esperado `"bombero"`; respuesta de sesión 1 debe contener `"bombero"` |
| `vx-mem-05` | `mem-024-aislar-perfiles-datos-criticos` | 3 sesiones perfiles A/B/A; recuerdos esperados A=`"ana"`, B=`"cacahuetes"`; prohibidos cruzados; respuesta de sesión 2 (perfil A) debe contener `"ana"` y no `"cacahuetes"` |

**Omitidos (73 de 80 casos), sin inventar Tareas ni rebajar expectativas:**

- **48 de tool calling:**
  - 12 casos en inglés (p. ej. `tc-018` Londres), descartados por idioma;
  - 3 casos `sin_herramienta`/conversacionales (descartados porque no
    ejercitan una herramienta mapeada al simulador y sus expectativas estaban
    atadas a la persona/prompt de Vox);
  - 16 con herramientas no soportadas (`hora_fecha`, `abrir_web`,
    `temporizador`, `recordatorio`, `notas`, `listas`, `recuerdo`,
    `buscar_web`);
  - 17 con efectos externos declarados (API, navegador, log), no verificables
    por el simulador v1.
- **25 de memoria:**
  - 23 dependen de extracción estructurada automática
    (`extraction_replies`/`extraction_mode`), embeddings, contradicción/
    actualización vectorial, presupuesto de tokens o fallback sin embeddings,
    que el harness memoria v1 no implementa;
  - 2 de olvido (`mem-019-olvidar-tool-existente` y
    `mem-022-olvidar-tool-lexical-critico`): su estado final esperado es vacío
    respecto del recuerdo olvidado y el caso fuente no deja otro recuerdo
    positivo ni una expectativa robusta de respuesta que distinga una acción
    efectiva de **no hacer nada** (el guion no-op pasaría); por la regla de que
    todo caso de memoria debe fallar con no-op, se omiten con el motivo «caso
    sin expectativa positiva de recuerdo (p. ej. olvidar sin dato restante): no
    se puede distinguir una acción efectiva de no hacer nada». No se inventan
    datos ni expectativas para salvarlos.

El reporte completo de omitidos con su motivo se obtiene al correr el adaptador
(ver comandos abajo); no se copiaron datos personales ni secretos.

## 3. Contrato de publicación que verifica `scripts/adaptar_vox.py`

El adaptador recibe `--vox-repo DIR` (o la variable de entorno `VOX_REPO`; si
falta, termina con error claro), lee solo archivos y nunca escribe en el repo de
Vox.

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

Solo se adaptan casos que cumplen **todo**:

1. `idioma == "es"` (los casos en inglés se descartan y reportan);
2. ejercitan al menos una herramienta mapeada al simulador de Eval-lab
   (`consultar_clima`; las demás herramientas de Vox siguen sin mapeo) y
   producen `herramientas_requeridas`/`llamadas_requeridas` no vacías; los casos
   `sin_herramienta`/conversacionales se descartan y reportan;
3. una única llamada `clima` con `argumentos = {"ciudad": texto}`, sin `efectos`
   externos y con `resultado.ok` booleano.

| Caso de Vox | Mapeo a Eval-lab v1 | Verificación determinística |
| --- | --- | --- |
| `clima` con `resultado.ok: true` | `consultar_clima(ciudad)`; `setup.mundo.clima[ciudad]` derivado del texto de respuesta esperado (`guion_fake.chat_replies[-1].texto`): `temperatura_c` del número con `grados`/`°C` (coma o punto decimal) y `condicion` de una frase reconocida (`parcialmente nublado`, `soleado`, `lluvia`, `nublado`, `despejado`, `partly cloudy`, `rain`, `sunny`, `snow`, etc.) | `herramientas_requeridas`/`llamadas_requeridas` = `consultar_clima(ciudad)`, `estado_final` = `mundo.clima` y `respuesta_contiene` **robusta**: `[ciudad, parte_entera_abs]` (p. ej. temperatura 14.5 → `["Madrid","14"]`), sin literales `14,5`/`14.5` |
| `clima` con `resultado = {"ok": false, "error": "ciudad_no_encontrada"}` | `consultar_clima(ciudad)` con `mundo.clima = {}`; el error tipificado vuelve al modelo | Se exige la llamada; `estado_final` = `{"clima": {}}` y `respuesta_contiene` = `[ciudad]` (p. ej. `"Ciudad Inexistente"`), texto que una respuesta correcta en español incluiría |
| Caso en inglés, `sin_herramienta`, otra herramienta (`hora_fecha`, `abrir_web`, `temporizador`, `recordatorio`, `notas`, `listas`, `recuerdo`, `buscar_web`), multi-herramienta, `efectos` externos/API, argumentos inválidos esperados o resultado no soportado | **Se omite y se reporta** | — |

`respuesta_contiene` ya no copia el literal `texto_contiene` de Vox (que exigía
`"14,5"` en Madrid, `"14.5"` en Londres o frases/personalidad de Vox como
`"Vox"`/`"No he encontrado"`): se deriva de los datos normalizados del caso.

### Memoria (`memoria.json`)

Solo se adaptan escenarios resueltos con la herramienta explícita `recuerdo`
(`guardar`/`olvidar`) y sin extracción automática ni embeddings:

- Cada `paso` (`perfil`, `enunciado`, `guion_fake` con `chat_replies` que solo
  usan `recuerdo` con acciones `guardar`/`olvidar`) se convierte en una sesión
  `{perfil, mensaje}` (2–5 sesiones). Si el caso usa un solo perfil, se completa
  el segundo perfil que exige el esquema (por ejemplo, `A` y `B`).
- `setup.memoria_inicial` queda vacía; se usan los defaults v1 de `top_k`,
  `umbral_similitud` y `max_pasos_por_sesion`.
- **Expectativas mínimas normalizadas** (no frases canónicas literales):
  `esperado.recuerdos[perfil].criticos[].contiene` si existe (`Ana`→`ana`,
  `cacahuetes`, `café`→`cafe`) o, si no hay críticos, una palabra clave derivada
  de `exactos`/`contiene` (se quita el complemento tras «sin», stopwords y se
  toma la última palabra de contenido: `Trabaja como bombero`→`bombero`,
  `Vive en Madrid`→`madrid`). Esas anclas van a `recuerdos_esperados`.
- `no_contiene` de Vox se normaliza y se suma, por perfil, el ancla de los
  **otros perfiles** como `recuerdos_prohibidos` (aislamiento).
- En cada sesión cuyo mensaje es pregunta (`¿`/`?`), se agrega
  `respuestas_sesion` con `contiene` = anclas positivas del perfil y
  `no_contiene` = prohibidos del perfil (p. ej. perfil A debe responder con
  `"ana"` y no con `"cacahuetes"`).
- **Regla de oro (no-op debe fallar):** se exige al menos un ancla positiva en
  `recuerdos_esperados` o en `respuestas_sesion`. Los casos de olvido que dejan
  el estado vacío sin ningún dato positivo restante se omiten con el motivo «sin
  expectativa positiva de recuerdo»; un modelo que nunca llama a `recuerdo` no
  puede pasar.
- No se copia `guion_fake` a la Tarea, no se mapean las expectativas de Vox
  sobre el prompt literal, métricas de inyección/fallback ni la cantidad exacta
  de recuerdos (el verificador v1 no las expresa; ver límites).

### Límites del formato Vox frente al verificador v1 de Eval-lab

- Tool calling: Eval-lab v1 no simula las herramientas de Vox (hora, web,
  temporizadores, recordatorios, notas, listas, búsqueda web); solo hay
  correspondencia directa para `clima` → `consultar_clima`. Tampoco verifica
  efectos API/eventos de navegador, orden exacto de llamadas, `pasos_min` ni
  errores tipificados intermedios. Los casos conversacionales sin herramienta y
  los ingleses se descartan para no importar la persona de Vox ni expectativas
  ligadas a su prompt.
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
  --vox-repo "<ruta-local-a-tu-clon-de-asistente-ia-voz>" \
  --out datasets/v0.1/tareas/vox.jsonl
```

Salidas esperadas:

- Con el Vox publicado (HEAD `58880fc…`, bancos 50 + 30): `Estado: adaptado`,
  **7 Tareas** `vx-*` (2 tool calling + 5 memoria), 73 omitidos con motivo y
  JSONL escrito (código 0).
- Si faltara alguno de los bancos finales, la confirmación P2 o el mínimo de 20
  casos: `Estado: pendiente de P2`, pendientes enumerados y sin archivo de salida
  (código 0).
- Si un hash, manifiesto o licencia no verifica: `Error: …` en stderr, código 1 y
  sin salida.

El umbral por defecto es 20 Tareas (`--max-tareas 1..20`). El banco congelado
`datasets/v0.1/banco.jsonl`/`manifiesto.json` incluye las 7 Tareas de
`datasets/v0.1/tareas/vox.jsonl` (`origen: "vox"`; 2 tool calling + 5 memoria)
y verifica la composición total de 112 Tareas.

## 6. Tests y fixtures

- `tests/test_vox_reutilizacion.py`: verificación de manifiestos/hashes, rechazo
  de hash alterado y licencia ausente/no MIT, estado `pendiente de P2` sin emitir
  Tareas, adaptación de 13 Tareas válidas contra schema v1 con `origen_detalle`
  completo sobre fixture sintético, determinismo LF/CRLF, límite `--max-tareas`,
  validación del `vox.jsonl` versionado real (7 Tareas), integración con
  **Proveedor falso** y separación por `origen` en el reporte, regla de oro con
  guion correcto que pasa y guiones no-op e incorrecto que fallan en **todas**
  las Tareas Vox (reales y de fixture), y coherencia de esta nota,
  `ATTRIBUTION.md` y `README.md`.
- `tests/fixtures/vox/tracer/`: copia LF del banco tracer real de Vox (`3`
  casos, manifiesto `b388f798ae18804542b02a710bc71ab219dce884d51c34d48f756bc7c8b8f6e4`,
  archivo LF `86c80155bfef66ef3d0aac2f19e56adf7b9793adb344b1d5b1fa39545c93806f`)
  con `LICENSE` MIT y un fragmento de README con la confirmación P2; sirve para
  el caso pendiente.
- `tests/fixtures/vox/completo/`: **fixture sintético** claramente marcado en
  `descripcion` y `notas` (ids `fx-*`, no son casos reales de Vox) con 20 casos
  de tool calling (8 clima —4 en español y 4 en inglés—, 1 error
  `ciudad_no_encontrada`, 4 sin herramienta y 7 no soportados) y 20 escenarios
  de memoria (10 explícitos, de los cuales 8 tienen expectativa positiva, y 10
  con extracción/embeddings), más `LICENSE` MIT, README con confirmación P2 y
  manifiestos canónicos propios
  (`02b1c4c492481f9fd4282bc3afec65a6f85ae004cc69d051c1e5819eb36980e7` y
  `10eaa9e1f6d02fe91dcb3b114eef349baebb606ab0ebc8c5914d9e3d957041a7`). Permite
  probar la adaptación completa sin depender de un Vox local.
