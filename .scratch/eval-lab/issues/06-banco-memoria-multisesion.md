# 06: Banco nuevo de memoria multi-sesión

**What to build:** El **Banco de tareas** nuevo de memoria multi-sesión: 15 **Tareas nuevas**, cada una con dos **Perfiles**, sesiones encadenadas y operaciones de guardar, actualizar, fusionar duplicados, olvidar y contradecir **Recuerdos**. El harness provee un almacén de memoria simulado por **Perfil** (similitud con vectores fijos definidos en la **Tarea**, sin servicios de embeddings) y el verificador determinístico comprueba el estado final por **Perfil**, el **Recuerdo** recuperado en sesiones posteriores, la resolución de contradicciones, el olvido efectivo y el aislamiento entre perfiles.

**Blocked by:** 02 — Esquema de Tareas v1, validador, manifiesto y semillas

**Status:** resolved

- [ ] 15 **Tareas nuevas** válidas contra el schema v1, con sesiones encadenadas, dos **Perfiles** y resultado esperado por sesión; cubren guardar, actualizar, fusionar duplicados, olvidar, contradecir y aislar perfiles.
- [ ] Simulador de memoria determinista con estado inspeccionable por **Perfil**; mismo guion y semilla → mismo estado; sin red ni servicios externos.
- [ ] Verificador determinístico sobre estado final y respuestas de sesiones posteriores; detecta fuga entre perfiles, **Recuerdo** olvidado que reaparece y contradicción no resuelta; tests de tabla.
- [ ] Integración CLI con **Proveedor falso** guionado que guarda, olvida y contradice, con reporte por **Tarea**; tests en verde.
- [ ] `ruff` y `mypy` limpios.

## Comments

**2026-12-22 ? Resuelto.** Implementado y mergeado: 15 Tareas de memoria multi-sesi?n, simulador de almac?n por Perfil con Jaccard/top-k, fusi?n por umbral, olvido, contradicci?n y aislamiento. En el banco v0.1 hay 20 memoria (15 nuevas + 5 Vox).
