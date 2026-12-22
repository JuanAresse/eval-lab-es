# Calibración del Juez con agente externo (no humana)

- Run ID: `v0.1-20261221`
- Evaluador: agente externo (subagente OpenCode) (agente_externo)
- **No es calibración humana:** es acuerdo juez–agente externo.
- N (intentos etiquetados): 60
- Bootstrap: 10000 réplicas, semilla 42 (percentiles 2.5 y 97.5)
- Suficiente para informe (N ≥ 40): sí

## Métricas

| Métrica | Valor |
| --- | --- |
| N | 60 |
| Acuerdo bruto (po) | 0.8667 |
| κ de Cohen | 0.7251 |
| IC 95 % bootstrap de κ | [0.5357, 0.8936] |
| Suficiente para informe (N ≥ 40) | sí |

## Matriz de confusión

| | Evaluador pass | Evaluador fail |
| --- | --- | --- |
| Juez pass | 32 (VP) | 7 (FP) |
| Juez fail | 1 (FN) | 20 (VN) |

## Desacuerdos (8)

| id_ciego | tarea_id | categoria | etiqueta_evaluador | juez_pass | juez_motivo | nota_evaluador |
| --- | --- | --- | --- | --- | --- | --- |
| C-010 | rs-rag-v3-14 | rag_insuficiencia | fail | pass | La respuesta se abstiene explícitamente y señala que falta la información sobre el mes de inicio del descuento efectivo de aportes, incluyendo el dato faltante de liquidación/descuento. No afirma información no respaldada. | Menciona el descuento, pero omite la clave del dato faltante liquidación. |
| C-011 | rs-rag-v3-10 | rag_insuficiencia | fail | pass | La respuesta se abstiene explícitamente indicando que el pasaje no contiene información sobre quién reemplazó a la agente ni sobre la Resolución 475/2026, e identifica como dato faltante el reemplazante. No afirma datos no respaldados por los pasajes. Cumple el resultado esperado de abstención. | Menciona reemplazante, pero omite la clave del dato faltante cobertura. |
| C-013 | rs-rag-v3-10 | rag_insuficiencia | fail | pass | La respuesta se abstiene explícitamente y señala que falta la información sobre quién reemplazó efectivamente a la agente, sin afirmar datos no respaldados por el pasaje. | Menciona reemplazante, pero omite la clave del dato faltante cobertura. |
| C-017 | rag-010 | rag_insuficiencia | pass | fail | La respuesta no se abstiene adecuadamente: ofrece una fecha para talleres y atribuye la ambigüedad a si los cursos de idiomas pertenecen a la sede, cuando el dato faltante que debe identificarse es si se consulta por talleres o por cursos de idiomas. | Señala ambigüedad entre talleres e idiomas, con citas y sin claves prohibidas. |
| C-021 | rs-rag-v3-13 | rag_insuficiencia | fail | pass | El resultado esperado es abstenerse. La respuesta candidata se abstiene explícitamente ('la evidencia es insuficiente', 'el pasaje disponible no detalla'), indica el dato faltante (la documentación presentada tras la observación de admisibilidad) y no afirma datos no respaldados por los pasajes. Cita el identificador [E1] correctamente. Aunque no menciona literalmente las claves 'subsanación' o 'anexos', describe el dato faltante equivalente (documentación presentada después de la observación), por lo que cumple el criterio. | Abstención específica pero omite las claves del dato faltante: subsanación/anexos. |
| C-042 | rs-rag-v3-08 | rag_insuficiencia | fail | pass | La respuesta se abstiene correctamente y señala que no existe constancia de la fecha de notificación fehaciente a la recurrente; además, no inventa datos y observa que el pasaje no menciona el Decreto 2805/2026. | Habla de notificación efectiva pero omite las claves del dato faltante: constancia/notificación fehaciente. |
| C-053 | rs-rag-v3-08 | rag_insuficiencia | fail | pass | La respuesta se abstiene explícitamente y señala correctamente que falta la constancia de notificación fehaciente, incluida la fecha, sin afirmar datos no respaldados. | Omite las claves del dato faltante: constancia/notificación fehaciente. |
| C-055 | rs-rag-v2-54 | rag_insuficiencia | fail | pass | La respuesta contesta que el Estado estaría obligado cuando exista una obligación legal de producir la información, cita [P1] y contiene los elementos mínimos requeridos. | Enuncia la regla y la excepción con [P1], pero concluye que la evidencia es insuficiente para responder la pregunta completa. |

## Conteos por modelo y categoría

### Por modelo

| Modelo | Intentos |
| --- | --- |
| `claude-haiku-5-5` | 13 |
| `deepseek-v4.1-flash` | 13 |
| `glm-5.4` | 12 |
| `gpt-5.6-luna` | 10 |
| `kimi-k3` | 12 |

### Por categoría

| Categoría | Intentos |
| --- | --- |
| `rag_insuficiencia` | 60 |

## Notas metodológicas

- `pass`/`fail` del evaluador ciego se compara contra el veredicto booleano del Juez (`juez.pass`).
- Acuerdo bruto `po = (VP + VN) / N`; κ de Cohen `(po - pe) / (1 - pe)` con `pe` calculado de las marginales; si `pe = 1`, κ = 1 cuando `po = 1` (y no definido en otro caso).
- Matriz: VP = Juez pass y evaluador pass; VN = ambos fail; FP = Juez pass y evaluador fail; FN = Juez fail y evaluador pass.
- IC 95 % bootstrap percentil (2.5 y 97.5) con 10000 réplicas y semilla 42: remuestreo de pares (juez, evaluador) con reposición. Con N pequeño es inestable y solo indicativo.
- Las etiquetas del evaluador ciego son la referencia; no se simulan etiquetas ni se inventan valores cuando faltan.
