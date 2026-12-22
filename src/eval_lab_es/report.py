"""Reporte reproducible de una Corrida: JSON crudo + Markdown público."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from eval_lab_es.metrics import (
    BOOTSTRAP_REPLICAS,
    BOOTSTRAP_SEED,
    WILSON_Z_95,
    costos_por_modelo_usage,
    modelos_con_intentos_ok,
    sum_cost,
    sum_usage_list_cost,
    summarize_attempts,
)

DEMO_BANNER = "DEMO — Proveedor falso, cifras no miden modelos reales"
DECLARACION_CONTAMINACION = (
    "Este Banco de tareas es abierto y público: no es un holdout ciego y no se afirma no contaminación. "
    "No puede descartarse que los modelos evaluados hayan visto sus Tareas durante su entrenamiento o en "
    "datos posteriores; las cifras son de comparación y regresión sobre un banco expuesto, no de capacidad "
    "no vista, y no deben leerse como ranking definitivo (ADR 0002)."
)
LIMITES: tuple[str, ...] = (
    "Las cifras no prueban capacidades fuera de las Tareas incluidas en este Banco de tareas "
    "ni generalización a otros dominios o idiomas.",
    "Con N y k chicos y un banco acotado no se afirman diferencias significativas ni ranking definitivo "
    "entre modelos; los IC 95 % son bootstrap percentil estratificado por categoría y Tarea (Wilson sobre "
    "intentos para k=1).",
    "Los errores del Proveedor se cuentan aparte de las fallas del modelo; una corrida incompleta por "
    "presupuesto no representa el desempeño completo del modelo.",
    "El Juez LLM puede tener sesgos; su acuerdo con etiquetas humanas se reporta aparte en la sección de "
    "calibración y no se inventa si falta.",
    "Los costos dependen de la tabla de precios y del usage informado por el Proveedor; 'no disponible' "
    "significa que faltó el precio y nunca se asume 0.",
)
_ESTADOS_ORDEN = ("ok", "error_proveedor", "error_ejecucion")


def _mapping_or_empty(valor: Any) -> Mapping[str, Any]:
    return valor if isinstance(valor, Mapping) else {}


def _task_pass_k(fila: Sequence[bool], k: int) -> float | None:
    if len(fila) < k:
        return None
    aciertos = sum(1 for outcome in fila if outcome)
    return math.comb(aciertos, k) / math.comb(len(fila), k)


def _es_ok(attempt: Mapping[str, Any]) -> bool:
    return str(attempt.get("estado", "ok")) == "ok"


def _resumen_juez(intentos: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Resumen de veredictos del Juez: n, pass, fail, errores y tasa_pass."""
    n = 0
    pass_count = 0
    fail = 0
    errores = 0
    for intento in intentos:
        juez = intento.get("juez")
        if not isinstance(juez, Mapping):
            continue
        n += 1
        if juez.get("error") is not None or juez.get("pass") is None:
            errores += 1
        elif juez.get("pass") is True:
            pass_count += 1
        elif juez.get("pass") is False:
            fail += 1
        else:
            errores += 1
    return {
        "n": n,
        "pass": pass_count,
        "fail": fail,
        "errores": errores,
        "tasa_pass": (pass_count / n) if n else 0.0,
    }


def _resumen_juez_tarea(intentos: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    resumen = _resumen_juez(intentos)
    return {"n": resumen["n"], "pass": resumen["pass"], "errores": resumen["errores"]}


def _resumen_tarea(
    task_id: str,
    intentos: Sequence[Mapping[str, Any]],
    ks: Sequence[int],
) -> dict[str, Any]:
    fila_ok = [bool(intento.get("pass", False)) for intento in intentos if _es_ok(intento)]
    estados: dict[str, int] = {}
    for estado in _ESTADOS_ORDEN:
        cuenta = sum(1 for intento in intentos if intento.get("estado") == estado)
        if cuenta:
            estados[estado] = cuenta
    otros = sorted({str(intento.get("estado")) for intento in intentos} - set(_ESTADOS_ORDEN))
    for estado in otros:
        cuenta = sum(1 for intento in intentos if str(intento.get("estado")) == estado)
        if cuenta:
            estados[estado] = cuenta

    base = summarize_attempts(intentos, n=len(intentos), ks=ks, bootstrap_replicas=0)
    ic95: dict[str, dict[str, Any]] = {}
    for k in ks:
        valor = base["pass_k"].get(str(k))
        # Para una sola Tarea, cualquier remuestreo con reposición devuelve la misma Tarea.
        ic95[str(k)] = {
            "bootstrap": [valor, valor] if valor is not None else None,
            "wilson_k1": base["ic95"][str(k)].get("wilson_k1") if k == 1 else None,
        }
    latencias = [float(intento["latencia_ms"]) for intento in intentos if intento.get("latencia_ms") is not None]
    resultado: dict[str, Any] = {
        "task_id": task_id,
        "categoria": str(intentos[0].get("categoria", "")),
        "origen": str(intentos[0].get("origen", "")),
        "tipo_rag": intentos[0].get("tipo_rag"),
        "intentos": len(intentos),
        "n_tareas": 1,
        "n_tareas_ok": 1 if fila_ok else 0,
        "n_intentos": len(intentos),
        "n_intentos_ok": len(fila_ok),
        "pass_1": _task_pass_k(fila_ok, 1),
        "pass_k": base["pass_k"],
        "ic95": ic95,
        "estados": estados,
        "errores": base["errores"],
        "tasa_error": base["tasa_error"],
        "tasa_error_proveedor": base["tasa_error_proveedor"],
        "latencia_ms": base["latencia_ms"],
        "latencia_ms_promedio": (sum(latencias) / len(latencias)) if latencias else None,
        "costo_usd": base["costo_usd"],
        "costo_completo": base["costo_completo"],
        "costo_no_disponible": base["costo_no_disponible"],
        "tokens": base["tokens"],
        "juez": _resumen_juez_tarea(intentos),
    }
    if "tokens_juez" in base:
        resultado["tokens_juez"] = base["tokens_juez"]
        resultado["costo_juez_usd"] = base["costo_juez_usd"]
    return resultado


def _resumen_costo_global(
    run: Mapping[str, Any],
    attempts: Sequence[Mapping[str, Any]],
    modelos: Sequence[str],
) -> dict[str, Any]:
    """Costo global: usage real del Proveedor primero, luego costo por Intento completo.

    `modelos_usd` usa `usage_opencode[*].list_cost_usd` solo si el usage cubre
    todos los modelos con al menos un Intento `ok` y todos los valores son
    numéricos; si no, cae a la suma de `costo_usd` de los Intentos si está
    completa; si no, None.
    `juez_usd` es análogo con `usage_juez` (debe cubrir los modelos del Juez que
    emitieron veredictos) y los veredictos del Juez (0.0 si no hay veredictos).
    No se usa el total agregado de `run.json` como sustituto de datos faltantes.
    `por_modelo` es `{modelo: list_cost_usd}` y `fuente` indica de dónde salieron
    los totales.
    """
    usage_opencode = _mapping_or_empty(run.get("usage_opencode"))
    usage_juez = _mapping_or_empty(run.get("usage_juez"))

    modelos_esperados = modelos_con_intentos_ok(attempts, modelos)
    modelos_usage = sum_usage_list_cost(usage_opencode, modelos_esperados)
    modelos_intentos = sum_cost([attempt.get("costo_usd") for attempt in attempts])
    if modelos_usage is not None:
        modelos_usd: float | None = modelos_usage
        fuente_modelos = "usage_opencode"
    elif modelos_intentos is not None:
        modelos_usd = float(modelos_intentos)
        fuente_modelos = "intentos"
    else:
        modelos_usd = None
        fuente_modelos = "no_disponible"

    veredictos = [juez for juez in (attempt.get("juez") for attempt in attempts) if isinstance(juez, Mapping)]
    modelos_juez = {str(veredicto["modelo"]) for veredicto in veredictos if veredicto.get("modelo") is not None}
    cobertura_juez = all(modelo in usage_juez for modelo in modelos_juez)
    juez_usage = sum_usage_list_cost(usage_juez) if cobertura_juez else None
    juez_intentos = sum_cost([veredicto.get("costo_usd") for veredicto in veredictos]) if veredictos else 0.0
    if juez_usage is not None:
        juez_usd: float | None = juez_usage
        fuente_juez = "usage_juez"
    elif not veredictos:
        juez_usd = 0.0
        fuente_juez = "sin_juez"
    elif juez_intentos is not None:
        juez_usd = float(juez_intentos)
        fuente_juez = "juez"
    else:
        juez_usd = None
        fuente_juez = "no_disponible"

    if modelos_usd is None or juez_usd is None:
        total_usd: float | None = None
    else:
        total_usd = float(modelos_usd) + float(juez_usd)

    por_modelo_run = run.get("costos_por_modelo_usd")
    if isinstance(por_modelo_run, Mapping):
        por_modelo = costos_por_modelo_usage(
            {str(modelo): {"list_cost_usd": valor} for modelo, valor in por_modelo_run.items()},
            [str(modelo) for modelo in modelos],
        )
    else:
        por_modelo = costos_por_modelo_usage(usage_opencode, modelos)
    return {
        "modelos_usd": modelos_usd,
        "juez_usd": juez_usd,
        "total_usd": total_usd,
        "por_modelo": por_modelo,
        "fuente": f"{fuente_modelos}+{fuente_juez}",
        "usage_opencode": usage_opencode,
        "usage_juez": usage_juez,
    }


def build_report(
    run: Mapping[str, Any],
    attempts: Sequence[Mapping[str, Any]],
    calibracion: Mapping[str, Any] | None = None,
    *,
    bootstrap_replicas: int | None = None,
    bootstrap_seed: int | None = None,
) -> dict[str, Any]:
    """Construye el reporte JSON determinista a partir de run.json y los Intentos.

    `calibracion` es el contenido de `calibracion.json` si existe (o None).
    """
    ic_run = _mapping_or_empty(run.get("ic95"))
    if bootstrap_replicas is None:
        valor_replicas = ic_run.get("replicas")
        bootstrap_replicas = (
            int(valor_replicas)
            if isinstance(valor_replicas, int) and not isinstance(valor_replicas, bool)
            else BOOTSTRAP_REPLICAS
        )
    if bootstrap_seed is None:
        valor_semilla = ic_run.get("semilla")
        bootstrap_seed = (
            int(valor_semilla)
            if isinstance(valor_semilla, int) and not isinstance(valor_semilla, bool)
            else BOOTSTRAP_SEED
        )

    if calibracion is None:
        calibracion_dict: dict[str, Any] | None = None
    elif isinstance(calibracion, Mapping):
        calibracion_dict = dict(calibracion)
    else:
        raise ValueError("calibracion debe ser un objeto JSON o None")

    modelos = [str(modelo) for modelo in run.get("modelos", [])]
    ks = [int(k) for k in run.get("k", [1])]
    n = int(run["n"])
    config = run.get("config")
    config_dict: Mapping[str, Any] = config if isinstance(config, Mapping) else {}

    modelos_reporte: dict[str, Any] = {}
    for modelo in modelos:
        intentos_modelo = [intento for intento in attempts if intento.get("modelo") == modelo]
        categorias = list(dict.fromkeys(str(intento.get("categoria")) for intento in intentos_modelo))
        origenes = list(dict.fromkeys(str(intento.get("origen")) for intento in intentos_modelo))
        tareas_ids = list(dict.fromkeys(str(intento.get("task_id")) for intento in intentos_modelo))
        tipos_rag = list(
            dict.fromkeys(
                tipo
                for tipo in (intento.get("tipo_rag") for intento in intentos_modelo)
                if isinstance(tipo, str) and tipo
            )
        )

        def resumir(grupo: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
            return summarize_attempts(
                grupo,
                n,
                ks,
                bootstrap_replicas=bootstrap_replicas,
                bootstrap_seed=bootstrap_seed,
            )

        modelos_reporte[modelo] = {
            "general": resumir(intentos_modelo),
            "por_categoria": {
                categoria: resumir([intento for intento in intentos_modelo if intento.get("categoria") == categoria])
                for categoria in categorias
            },
            "por_origen": {
                origen: resumir([intento for intento in intentos_modelo if intento.get("origen") == origen])
                for origen in origenes
            },
            "por_tipo_rag": {
                tipo: resumir([intento for intento in intentos_modelo if intento.get("tipo_rag") == tipo])
                for tipo in tipos_rag
            },
            "juez_resumen": _resumen_juez(intentos_modelo),
            "por_tarea": [
                _resumen_tarea(
                    task_id,
                    [intento for intento in intentos_modelo if intento.get("task_id") == task_id],
                    ks,
                )
                for task_id in tareas_ids
            ],
        }

    demo = run.get("provider") == "fake"
    dataset = _mapping_or_empty(run.get("dataset"))
    condiciones = {
        "run_id": run.get("run_id"),
        "provider": run.get("provider"),
        "fecha_inicio": run.get("fecha_inicio"),
        "fecha_fin": run.get("fecha_fin"),
        "commit": run.get("commit"),
        "dataset": run.get("dataset"),
        "dataset_sha256": dataset.get("sha256"),
        "manifest_sha256": dataset.get("manifest_sha256"),
        "n_tareas": dataset.get("n_tareas"),
        "modelos": modelos,
        "base_url": run.get("base_url"),
        "n": n,
        "k": ks,
        "semilla": run.get("semilla"),
        "temperatura": config_dict.get("temperatura", 0.0),
        "max_tokens": config_dict.get("max_tokens", 1024),
        "reasoning_effort": config_dict.get("reasoning_effort"),
        "presupuesto_usd": run.get("presupuesto_usd"),
        "presupuesto_por_modelo_usd": run.get("presupuesto_por_modelo_usd"),
        "max_workers": run.get("max_workers"),
        "juez": run.get("juez"),
        "config_sha256": run.get("config_sha256"),
        "ic95": {
            "metodo": "bootstrap percentil estratificado por categoría y Tarea (Wilson sobre intentos para k=1)",
            "nivel": 0.95,
            "replicas": bootstrap_replicas,
            "semilla": bootstrap_seed,
            "z_wilson": WILSON_Z_95,
        },
    }
    costo_global = _resumen_costo_global(run, attempts, modelos)
    return {
        "run_id": run.get("run_id"),
        "provider": run.get("provider"),
        "demo": demo,
        "banner": DEMO_BANNER if demo else None,
        "fecha_inicio": run.get("fecha_inicio"),
        "fecha_fin": run.get("fecha_fin"),
        "commit": run.get("commit"),
        "dataset": run.get("dataset"),
        "estado": run.get("estado"),
        "motivo_cierre": run.get("motivo_cierre"),
        "condiciones": condiciones,
        "costo": costo_global,
        "costos": costo_global,
        "modelos": modelos_reporte,
        "calibracion": calibracion_dict,
        "declaracion_contaminacion": DECLARACION_CONTAMINACION,
        "limites": list(LIMITES),
    }


def _fmt(valor: Any, decimales: int = 4) -> str:
    if valor is None:
        return "—"
    if isinstance(valor, bool):
        return "sí" if valor else "no"
    if isinstance(valor, float):
        return f"{valor:.{decimales}f}"
    return str(valor)


def _fmt_usd(valor: Any) -> str:
    if valor is None:
        return "no disponible"
    return f"{float(valor):.6f}"


def _fmt_tokens(tokens: Mapping[str, Any]) -> str:
    prompt = int(tokens.get("prompt", 0))
    completion = int(tokens.get("completion", 0))
    total = int(tokens.get("total", 0))
    return f"{prompt}/{completion}/{total}"


def _fmt_ic_bootstrap(resumen: Mapping[str, Any], k: int) -> str:
    ic = ((resumen.get("ic95") or {}).get(str(k)) or {}) if isinstance(resumen.get("ic95"), Mapping) else {}
    bootstrap = ic.get("bootstrap") if isinstance(ic, Mapping) else None
    if not isinstance(bootstrap, (list, tuple)) or len(bootstrap) != 2:
        return "—"
    return f"[{_fmt(bootstrap[0])}, {_fmt(bootstrap[1])}]"


def _fmt_ic_wilson(resumen: Mapping[str, Any], k: int) -> str:
    if int(k) != 1:
        return "—"
    ic = ((resumen.get("ic95") or {}).get("1") or {}) if isinstance(resumen.get("ic95"), Mapping) else {}
    wilson = ic.get("wilson_k1") if isinstance(ic, Mapping) else None
    if not isinstance(wilson, (list, tuple)) or len(wilson) != 2:
        return "—"
    return f"[{_fmt(wilson[0])}, {_fmt(wilson[1])}]"


def _fmt_ic_cell(resumen: Mapping[str, Any], k: int) -> str:
    bootstrap = _fmt_ic_bootstrap(resumen, k)
    if int(k) == 1:
        wilson = _fmt_ic_wilson(resumen, k)
        if wilson != "—":
            return f"{bootstrap} · Wilson {wilson}"
    return bootstrap


def _pass_k_texto(resumen: Mapping[str, Any], ks: Sequence[int]) -> str:
    pass_k = _mapping_or_empty(resumen.get("pass_k"))
    partes: list[str] = []
    for k in ks:
        valor = _fmt(pass_k.get(str(k)))
        partes.append(f"pass^{k} = {valor} (IC 95% {_fmt_ic_cell(resumen, k)})")
    return ", ".join(partes)


def _encabezado_resumen(nombre_columna: str, ks: Sequence[int]) -> list[str]:
    columnas = [nombre_columna, "Tareas", "Intentos"]
    for k in ks:
        columnas += [f"pass^{k}", f"IC 95% pass^{k}"]
    columnas += ["Tasa error", "Costo (USD)", "p50 (ms)", "p95 (ms)"]
    return ["| " + " | ".join(columnas) + " |", "| " + " | ".join(["---"] * len(columnas)) + " |"]


def _fila_resumen(nombre: str, resumen: Mapping[str, Any], ks: Sequence[int]) -> str:
    celdas = [nombre, str(resumen.get("n_tareas", 0)), str(resumen.get("n_intentos", 0))]
    pass_k = _mapping_or_empty(resumen.get("pass_k"))
    for k in ks:
        celdas.append(_fmt(pass_k.get(str(k))))
        celdas.append(_fmt_ic_cell(resumen, k))
    latencia = _mapping_or_empty(resumen.get("latencia_ms"))
    celdas += [
        _fmt(resumen.get("tasa_error", 0.0)),
        _fmt_usd(resumen.get("costo_usd")),
        _fmt(latencia.get("p50"), decimales=2),
        _fmt(latencia.get("p95"), decimales=2),
    ]
    return "| " + " | ".join(celdas) + " |"


def _fila_resumen_vacia(ks: Sequence[int]) -> str:
    celdas = ["—", "0", "0"] + ["—"] * (2 * len(ks) + 4)
    return "| " + " | ".join(celdas) + " |"


def _json_compacto(valor: Any) -> str:
    return json.dumps(valor, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _fmt_calibracion_valor(valor: Any) -> str:
    if isinstance(valor, (Mapping, list, tuple)):
        return _json_compacto(valor)
    if isinstance(valor, bool):
        return "sí" if valor else "no"
    if valor is None:
        return "—"
    return str(valor)


def _calibracion_pendiente(calibracion: Mapping[str, Any]) -> bool:
    if not calibracion:
        return True
    if calibracion.get("pendiente") is True:
        return True
    estado = calibracion.get("estado")
    return isinstance(estado, str) and estado.lower().startswith("pendiente")


def render_markdown(report: Mapping[str, Any]) -> str:
    """Renderiza el reporte Markdown público de forma determinista."""
    condiciones = report.get("condiciones") or {}
    dataset = report.get("dataset") or {}
    ks = [int(k) for k in condiciones.get("k", [1])]
    modelos = [str(modelo) for modelo in condiciones.get("modelos", [])]
    modelos_reporte = report.get("modelos") or {}
    costo_global = report.get("costo") or report.get("costos") or {}
    por_modelo_costo = _mapping_or_empty(costo_global.get("por_modelo"))

    def costo_modelo_md(modelo: str, general: Mapping[str, Any]) -> float | None:
        """Costo del modelo para mostrar: usage real por modelo si existe; si no, costo por Intentos."""
        valor = por_modelo_costo.get(modelo)
        if isinstance(valor, (int, float)) and not isinstance(valor, bool):
            return float(valor)
        costo_intentos = general.get("costo_usd")
        if isinstance(costo_intentos, (int, float)) and not isinstance(costo_intentos, bool):
            return float(costo_intentos)
        return None

    lineas: list[str] = []

    lineas.append(f"# Eval-lab ES — Reporte de corrida `{report.get('run_id')}`")
    lineas.append("")
    banner = report.get("banner")
    if banner:
        lineas.append(f"> **{banner}**")
        lineas.append("")
    estado = report.get("estado")
    motivo = report.get("motivo_cierre") or "—"
    if estado == "incompleta_por_presupuesto":
        lineas.append(f"> **Corrida incompleta por presupuesto** (`{estado}`): {motivo}")
        lineas.append("")
    elif estado and estado != "completa":
        lineas.append(f"> **Atención — corrida `{estado}`**: {motivo}")
        lineas.append("")

    lineas.append("## Condiciones")
    lineas.append("")
    modelos_texto = ", ".join(f"`{modelo}`" for modelo in modelos) or "—"
    lineas.append(f"- Run ID: `{report.get('run_id')}` · Proveedor: `{report.get('provider')}`")
    lineas.append(f"- Modelos: {modelos_texto}")
    lineas.append(
        f"- N (repeticiones por Tarea): {condiciones.get('n')} · k reportados: {', '.join(str(k) for k in ks)}"
    )
    lineas.append(
        f"- Semilla: {condiciones.get('semilla')} · Temperatura: {_fmt(condiciones.get('temperatura'))} "
        f"· Max tokens: {condiciones.get('max_tokens')} · reasoning_effort: {_fmt(condiciones.get('reasoning_effort'))}"
    )
    lineas.append(f"- Fecha inicio: {report.get('fecha_inicio')} · Fecha fin: {report.get('fecha_fin')}")
    lineas.append(f"- Commit: `{report.get('commit')}`")
    manifest_sha = dataset.get("manifest_sha256") or "—"
    lineas.append(
        f"- Dataset sha256: `{dataset.get('sha256')}` · manifest_sha256: `{manifest_sha}` "
        f"· Tareas: {dataset.get('n_tareas')}"
    )
    composicion = dataset.get("composicion") or {}
    por_categoria = composicion.get("por_categoria") or {}
    por_origen = composicion.get("por_origen") or {}
    lineas.append(
        "- Composición por categoría: "
        + ", ".join(f"{categoria}={conteo}" for categoria, conteo in por_categoria.items())
    )
    lineas.append(
        "- Composición por origen: " + ", ".join(f"{origen}={conteo}" for origen, conteo in por_origen.items())
    )
    juez = condiciones.get("juez") or {}
    lineas.append(
        f"- Presupuesto: {_fmt_usd(condiciones.get('presupuesto_usd'))} USD "
        f"(por modelo: {_fmt_usd(condiciones.get('presupuesto_por_modelo_usd'))}) "
        f"· max_workers: {condiciones.get('max_workers')}"
    )
    lineas.append(f"- Juez: modo `{juez.get('modo', 'off')}`, modelo: {juez.get('modelo') or '—'}")
    ic = condiciones.get("ic95") or {}
    if ic:
        lineas.append(
            f"- IC 95 %: {ic.get('metodo')} · réplicas: {ic.get('replicas')} · semilla bootstrap: {ic.get('semilla')}"
        )
    lineas.append(f"- config_sha256: `{condiciones.get('config_sha256')}`")
    lineas.append(f"- Estado de la corrida: `{report.get('estado')}` · motivo de cierre: {motivo}")
    lineas.append("")

    lineas.append("## Resultados")
    lineas.append("")
    if not modelos_reporte:
        lineas.append("(sin modelos registrados)")
        lineas.append("")
    else:
        columnas = ["Modelo", "Tareas", "Intentos"]
        for k in ks:
            columnas += [f"pass^{k}", f"IC 95% pass^{k}"]
        columnas += ["Tasa error", "Costo (USD)", "p50 (ms)", "p95 (ms)"]
        lineas.append("| " + " | ".join(columnas) + " |")
        lineas.append("| " + " | ".join(["---"] * len(columnas)) + " |")
        for modelo in modelos:
            general = _mapping_or_empty(_mapping_or_empty(modelos_reporte.get(modelo)).get("general"))
            celdas = [
                f"`{modelo}`",
                str(general.get("n_tareas", 0)),
                str(general.get("n_intentos", 0)),
            ]
            pass_k = _mapping_or_empty(general.get("pass_k"))
            for k in ks:
                celdas.append(_fmt(pass_k.get(str(k))))
                celdas.append(_fmt_ic_cell(general, k))
            latencia = _mapping_or_empty(general.get("latencia_ms"))
            celdas += [
                _fmt(general.get("tasa_error", 0.0)),
                _fmt_usd(costo_modelo_md(modelo, general)),
                _fmt(latencia.get("p50"), decimales=2),
                _fmt(latencia.get("p95"), decimales=2),
            ]
            lineas.append("| " + " | ".join(celdas) + " |")
        lineas.append("")

    for modelo in modelos:
        datos = modelos_reporte.get(modelo) or {}
        general = datos.get("general") or {}
        lineas.append(f"### `{modelo}`")
        lineas.append("")
        lineas.append(
            f"- Tareas: {general.get('n_tareas', 0)} · Intentos: {general.get('n_intentos', 0)} "
            f"· Tasa de error: {_fmt(general.get('tasa_error', 0.0))} "
            f"(proveedor: {_fmt(general.get('tasa_error_proveedor', 0.0))}) "
            f"· Costo: {_fmt_usd(costo_modelo_md(modelo, general))} USD"
        )
        lineas.append(f"- {_pass_k_texto(general, ks)}")
        lineas.append("")
        lineas.append("#### Por categoría")
        lineas.append("")
        lineas.extend(_encabezado_resumen("Categoría", ks))
        categorias = datos.get("por_categoria") or {}
        if categorias:
            for categoria, resumen in categorias.items():
                lineas.append(_fila_resumen(categoria, resumen, ks))
        else:
            lineas.append(_fila_resumen_vacia(ks))
        lineas.append("")
        lineas.append("#### Por origen")
        lineas.append("")
        lineas.extend(_encabezado_resumen("Origen", ks))
        origenes = datos.get("por_origen") or {}
        if origenes:
            for origen, resumen in origenes.items():
                lineas.append(_fila_resumen(origen, resumen, ks))
        else:
            lineas.append(_fila_resumen_vacia(ks))
        lineas.append("")
        lineas.append("#### RAG por tipo")
        lineas.append("")
        lineas.extend(_encabezado_resumen("Tipo RAG", ks))
        por_tipo_rag = datos.get("por_tipo_rag") or {}
        if por_tipo_rag:
            for tipo, resumen in por_tipo_rag.items():
                lineas.append(_fila_resumen(tipo, resumen, ks))
        else:
            lineas.append(_fila_resumen_vacia(ks))
        lineas.append("")
        lineas.append("#### Por tarea")
        lineas.append("")
        columnas = ["Tarea", "Categoría", "Origen", "Intentos"]
        if 1 not in ks:
            columnas.append("pass^1")
        columnas += [f"pass^{k}" for k in ks]
        columnas += ["Estados", "Latencia media (ms)", "Tokens (prompt/completion/total)", "Costo (USD)"]
        lineas.append("| " + " | ".join(columnas) + " |")
        lineas.append("| " + " | ".join(["---"] * len(columnas)) + " |")
        por_tarea = datos.get("por_tarea") or []
        if por_tarea:
            for tarea in por_tarea:
                estados = ", ".join(f"{estado}={cuenta}" for estado, cuenta in (tarea.get("estados") or {}).items())
                celdas = [
                    str(tarea.get("task_id")),
                    str(tarea.get("categoria")),
                    str(tarea.get("origen")),
                    str(tarea.get("intentos")),
                ]
                if 1 not in ks:
                    celdas.append(_fmt(tarea.get("pass_1")))
                celdas += [_fmt((tarea.get("pass_k") or {}).get(str(k))) for k in ks]
                celdas += [
                    estados,
                    _fmt(tarea.get("latencia_ms_promedio"), decimales=2),
                    _fmt_tokens(tarea.get("tokens") or {}),
                    _fmt_usd(tarea.get("costo_usd")),
                ]
                lineas.append("| " + " | ".join(celdas) + " |")
        else:
            lineas.append("(sin intentos registrados)")
        lineas.append("")

    lineas.append("## Costo y latencia")
    lineas.append("")
    lineas.append(
        f"- Costo modelos: {_fmt_usd(costo_global.get('modelos_usd'))} USD · "
        f"Costo Juez: {_fmt_usd(costo_global.get('juez_usd'))} USD · "
        f"Costo total: {_fmt_usd(costo_global.get('total_usd'))} USD"
    )
    lineas.append(
        f"- Fuente de los totales de costo: `{costo_global.get('fuente') or 'no_disponible'}` "
        "(usage real del Proveedor cuando está disponible; el costo por Intento puede figurar "
        '"no disponible" si a ese Intento le faltó precio).'
    )
    lineas.append(f"- usage_opencode: `{_json_compacto(costo_global.get('usage_opencode') or {})}`")
    lineas.append(f"- usage_juez: `{_json_compacto(costo_global.get('usage_juez') or {})}`")
    lineas.append("")
    columnas = [
        "Modelo",
        "Costo modelos (USD)",
        "Costo Juez (USD)",
        "Costo total (USD)",
        "Costo completo",
        "p50 (ms)",
        "p95 (ms)",
        "Tokens (prompt/completion/total)",
        "Tokens Juez (prompt/completion/total)",
        "Tasa de error",
        "Tasa de error proveedor",
    ]
    lineas.append("| " + " | ".join(columnas) + " |")
    lineas.append("| " + " | ".join(["---"] * len(columnas)) + " |")
    for modelo in modelos:
        general = _mapping_or_empty(_mapping_or_empty(modelos_reporte.get(modelo)).get("general"))
        latencia = _mapping_or_empty(general.get("latencia_ms"))
        costo_modelo = costo_modelo_md(modelo, general)
        tiene_juez = "costo_juez_usd" in general
        costo_juez_modelo = general.get("costo_juez_usd") if tiene_juez else 0.0
        if costo_juez_modelo is None and len(modelos) == 1:
            juez_global = costo_global.get("juez_usd")
            if isinstance(juez_global, (int, float)) and not isinstance(juez_global, bool):
                costo_juez_modelo = float(juez_global)
        if costo_modelo is None or costo_juez_modelo is None:
            costo_total_modelo: float | None = None
        else:
            costo_total_modelo = float(costo_modelo) + float(costo_juez_modelo)
        celdas = [
            modelo,
            _fmt_usd(costo_modelo),
            _fmt_usd(costo_juez_modelo),
            _fmt_usd(costo_total_modelo),
            _fmt(general.get("costo_completo", False)),
            _fmt(latencia.get("p50"), decimales=2),
            _fmt(latencia.get("p95"), decimales=2),
            _fmt_tokens(general.get("tokens") or {}),
            _fmt_tokens(general.get("tokens_juez") or {}) if tiene_juez else "—",
            _fmt(general.get("tasa_error", 0.0)),
            _fmt(general.get("tasa_error_proveedor", 0.0)),
        ]
        lineas.append("| " + " | ".join(celdas) + " |")
    lineas.append("")

    lineas.append("## Calibración del Juez")
    lineas.append("")
    for modelo in modelos:
        juez_resumen = _mapping_or_empty(_mapping_or_empty(modelos_reporte.get(modelo)).get("juez_resumen"))
        lineas.append(
            f"- Juez LLM (`{modelo}`): n={juez_resumen.get('n', 0)} · pass={juez_resumen.get('pass', 0)} "
            f"· fail={juez_resumen.get('fail', 0)} · errores={juez_resumen.get('errores', 0)} "
            f"· tasa_pass={_fmt(juez_resumen.get('tasa_pass', 0.0))}"
        )
    calibracion = report.get("calibracion")
    tipo_calibracion = calibracion.get("evaluador_tipo") if isinstance(calibracion, Mapping) else None
    if tipo_calibracion == "agente_externo":
        lineas.append(
            "- Los veredictos del Juez LLM por modelo son automáticos y no constituyen calibración humana; "
            "la muestra ciega la etiquetó un agente externo (no una persona) y se reporta abajo."
        )
    elif tipo_calibracion == "persona":
        lineas.append(
            "- Los veredictos del Juez LLM por modelo son automáticos y no constituyen calibración humana; "
            "la muestra ciega etiquetada por una persona se reporta abajo."
        )
    else:
        lineas.append(
            "- Los veredictos del Juez LLM por modelo son automáticos y no constituyen calibración humana; "
            "el acuerdo con un evaluador ciego se reporta abajo."
        )
    lineas.append("")
    if not isinstance(calibracion, Mapping) or _calibracion_pendiente(calibracion):
        lineas.append(
            "Pendiente de etiquetado humano: no hay muestra ciega etiquetada por un evaluador "
            "en esta corrida (`calibracion.json` ausente o pendiente)."
        )
    else:
        insuficiente = calibracion.get("suficiente_para_informe") is False or calibracion.get("suficiente") is False
        if insuficiente:
            n_muestra = calibracion.get("n")
            minimo = calibracion.get("minimo_para_informe", 40)
            lineas.append(
                f"Pendiente de etiquetado humano: muestra insuficiente (N = {n_muestra} < {minimo}); "
                "se muestran valores preliminares y no se usan como calibración del informe."
            )
            lineas.append("")
        evaluador = calibracion.get("evaluador")
        if isinstance(evaluador, str) and evaluador.strip():
            lineas.append(f"- Evaluador: {evaluador} ({tipo_calibracion or 'tipo no especificado'})")
        if tipo_calibracion == "agente_externo":
            lineas.append("- **No es calibración humana:** es acuerdo juez–agente externo.")
        for clave, valor in calibracion.items():
            if clave in ("evaluador", "evaluador_tipo"):
                continue
            lineas.append(f"- {clave}: {_fmt_calibracion_valor(valor)}")
    lineas.append("")

    lineas.append("## Declaración de contaminación")
    lineas.append("")
    declaracion = report.get("declaracion_contaminacion")
    lineas.append(str(declaracion) if declaracion else DECLARACION_CONTAMINACION)
    lineas.append("")

    lineas.append("## Límites y qué no prueba")
    lineas.append("")
    if report.get("demo"):
        lineas.append("- Cifras del Proveedor falso: son de demostración del flujo y no miden modelos reales.")
    limites = report.get("limites")
    if not isinstance(limites, (list, tuple)) or not limites:
        limites = list(LIMITES)
    for limite in limites:
        lineas.append(f"- {limite}")
    return "\n".join(lineas).rstrip("\n") + "\n"


def write_report(out_dir: str | Path, report: dict[str, Any]) -> tuple[Path, Path]:
    """Escribe `report.json` y `report.md` con saltos de línea LF."""
    directorio = Path(out_dir)
    directorio.mkdir(parents=True, exist_ok=True)
    ruta_json = directorio / "report.json"
    ruta_md = directorio / "report.md"
    ruta_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    ruta_md.write_text(render_markdown(report), encoding="utf-8", newline="\n")
    return ruta_json, ruta_md


def load_calibracion(run_dir: str | Path) -> dict[str, Any] | None:
    """Devuelve `calibracion.json` del directorio de corrida si existe; si no, None."""
    ruta = Path(run_dir) / "calibracion.json"
    if not ruta.is_file():
        return None
    try:
        texto = ruta.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"No se pudo leer la calibración {ruta}: {exc}") from exc
    try:
        data = json.loads(texto)
    except json.JSONDecodeError as exc:
        raise ValueError(f"La calibración {ruta} no es JSON válido: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"La calibración {ruta} debe ser un objeto JSON")
    return data


def _leer_attempts(ruta: Path) -> list[dict[str, Any]]:
    try:
        texto = ruta.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"No se pudo leer los Intentos {ruta}: {exc}") from exc
    attempts: list[dict[str, Any]] = []
    for numero, linea in enumerate(texto.splitlines(), start=1):
        if not linea.strip():
            continue
        try:
            item = json.loads(linea)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{ruta} tiene JSON inválido en la línea {numero}: {exc.msg}") from exc
        if not isinstance(item, dict):
            raise ValueError(f"{ruta} debe tener objetos JSON por línea (línea {numero})")
        attempts.append(item)
    return attempts


def regenerate_report(
    run_dir: str | Path,
    out_dir: str | Path | None = None,
    *,
    calibracion: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Regenera `report.json` y `report.md` desde `run.json` + `attempts.jsonl` sin red.

    Si `calibracion` no se pasa, lee `calibracion.json` del `run_dir` cuando existe.
    Por defecto escribe en el mismo `run_dir`.
    """
    origen = Path(run_dir)
    ruta_run = origen / "run.json"
    try:
        run_data = json.loads(ruta_run.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"No se pudo leer {ruta_run}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{ruta_run} no es JSON válido: {exc}") from exc
    if not isinstance(run_data, dict):
        raise ValueError(f"{ruta_run} debe ser un objeto JSON")
    attempts = _leer_attempts(origen / "attempts.jsonl")
    calibracion_efectiva = calibracion if calibracion is not None else load_calibracion(origen)
    report = build_report(run_data, attempts, calibracion_efectiva)
    destino = Path(out_dir) if out_dir is not None else origen
    write_report(destino, report)
    return report
