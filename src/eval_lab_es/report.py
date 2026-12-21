"""Reporte reproducible de una Corrida: JSON crudo + Markdown público."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from eval_lab_es.metrics import sum_cost, sum_tokens, summarize_attempts

DEMO_BANNER = "DEMO — Proveedor falso, cifras no miden modelos reales"
_ESTADOS_ORDEN = ("ok", "error_proveedor", "error_ejecucion")


def _task_pass_k(fila: Sequence[bool], k: int) -> float | None:
    if len(fila) < k:
        return None
    aciertos = sum(1 for outcome in fila if outcome)
    return math.comb(aciertos, k) / math.comb(len(fila), k)


def _resumen_tarea(
    task_id: str,
    intentos: Sequence[Mapping[str, Any]],
    ks: Sequence[int],
) -> dict[str, Any]:
    fila = [bool(intento.get("pass", False)) for intento in intentos]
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

    latencias = [float(intento["latencia_ms"]) for intento in intentos if intento.get("latencia_ms") is not None]
    costos = [intento.get("costo_usd") for intento in intentos]
    costo_completo = bool(intentos) and all(costo is not None for costo in costos)
    return {
        "task_id": task_id,
        "categoria": str(intentos[0].get("categoria", "")),
        "origen": str(intentos[0].get("origen", "")),
        "intentos": len(intentos),
        "pass_1": _task_pass_k(fila, 1),
        "pass_k": {str(k): _task_pass_k(fila, k) for k in ks},
        "estados": estados,
        "latencia_ms_promedio": (sum(latencias) / len(latencias)) if latencias else None,
        "tokens": sum_tokens([intento.get("tokens") or {} for intento in intentos]),
        "costo_usd": sum_cost(costos) if costo_completo else None,
    }


def build_report(run: Mapping[str, Any], attempts: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Construye el reporte JSON determinista a partir de run.json y los Intentos."""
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
        modelos_reporte[modelo] = {
            "general": summarize_attempts(intentos_modelo, n, ks),
            "por_categoria": {
                categoria: summarize_attempts(
                    [intento for intento in intentos_modelo if intento.get("categoria") == categoria],
                    n,
                    ks,
                )
                for categoria in categorias
            },
            "por_origen": {
                origen: summarize_attempts(
                    [intento for intento in intentos_modelo if intento.get("origen") == origen],
                    n,
                    ks,
                )
                for origen in origenes
            },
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
    condiciones = {
        "provider": run.get("provider"),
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
    }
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
        "modelos": modelos_reporte,
        "calibracion": None,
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


def _pass_k_texto(pass_k: Mapping[str, Any], ks: Sequence[int]) -> str:
    return ", ".join(f"pass^{k} = {_fmt(pass_k.get(str(k)))}" for k in ks)


def _fila_resumen(nombre_columna: str, nombre: str, resumen: Mapping[str, Any], ks: Sequence[int]) -> str:
    celdas = [nombre, str(resumen.get("n_tareas", 0)), str(resumen.get("n_intentos", 0))]
    celdas += [_fmt(resumen.get("pass_k", {}).get(str(k))) for k in ks]
    celdas.append(_fmt(resumen.get("tasa_error", 0.0)))
    return "| " + " | ".join(celdas) + " |"


def _encabezado_resumen(nombre_columna: str, ks: Sequence[int]) -> list[str]:
    columnas = [nombre_columna, "Tareas", "Intentos"]
    columnas += [f"pass^{k}" for k in ks]
    columnas.append("Tasa de error")
    return ["| " + " | ".join(columnas) + " |", "| " + " | ".join(["---"] * len(columnas)) + " |"]


def render_markdown(report: Mapping[str, Any]) -> str:
    """Renderiza el reporte Markdown público de forma determinista."""
    condiciones = report.get("condiciones") or {}
    dataset = report.get("dataset") or {}
    ks = [int(k) for k in condiciones.get("k", [1])]
    modelos = [str(modelo) for modelo in condiciones.get("modelos", [])]
    lineas: list[str] = []

    lineas.append(f"# Eval-lab ES — Reporte de corrida `{report.get('run_id')}`")
    lineas.append("")
    banner = report.get("banner")
    if banner:
        lineas.append(f"> **{banner}**")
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
        f"· Max tokens: {condiciones.get('max_tokens')}"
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
    lineas.append(f"- config_sha256: `{condiciones.get('config_sha256')}`")
    lineas.append(
        f"- Estado de la corrida: `{report.get('estado')}` · motivo de cierre: {report.get('motivo_cierre') or '—'}"
    )
    lineas.append("")

    lineas.append("## Resultados")
    lineas.append("")
    modelos_reporte = report.get("modelos") or {}
    if not modelos_reporte:
        lineas.append("(sin modelos registrados)")
        lineas.append("")
    for modelo in modelos:
        datos = modelos_reporte.get(modelo) or {}
        general = datos.get("general") or {}
        lineas.append(f"### `{modelo}`")
        lineas.append("")
        lineas.append(
            f"- Tareas: {general.get('n_tareas', 0)} · Intentos: {general.get('n_intentos', 0)} "
            f"· Tasa de error: {_fmt(general.get('tasa_error', 0.0))} "
            f"· {_pass_k_texto(general.get('pass_k') or {}, ks)}"
        )
        lineas.append("")
        lineas.append("#### Por categoría")
        lineas.append("")
        lineas.extend(_encabezado_resumen("Categoría", ks))
        categorias = datos.get("por_categoria") or {}
        if categorias:
            for categoria, resumen in categorias.items():
                lineas.append(_fila_resumen("Categoría", categoria, resumen, ks))
        else:
            lineas.append("| — | 0 | 0 | " + " | ".join(["—"] * (len(ks) + 1)) + " |")
        lineas.append("")
        lineas.append("#### Por origen")
        lineas.append("")
        lineas.extend(_encabezado_resumen("Origen", ks))
        origenes = datos.get("por_origen") or {}
        if origenes:
            for origen, resumen in origenes.items():
                lineas.append(_fila_resumen("Origen", origen, resumen, ks))
        else:
            lineas.append("| — | 0 | 0 | " + " | ".join(["—"] * (len(ks) + 1)) + " |")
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
    columnas = [
        "Modelo",
        "Costo total (USD)",
        "Costo completo",
        "p50 (ms)",
        "p95 (ms)",
        "Tokens (prompt/completion/total)",
        "Tasa de error",
        "Tasa de error proveedor",
    ]
    lineas.append("| " + " | ".join(columnas) + " |")
    lineas.append("| " + " | ".join(["---"] * len(columnas)) + " |")
    for modelo in modelos:
        general = ((modelos_reporte.get(modelo) or {}).get("general")) or {}
        latencia = general.get("latencia_ms") or {}
        celdas = [
            modelo,
            _fmt_usd(general.get("costo_usd")),
            _fmt(general.get("costo_completo", False)),
            _fmt(latencia.get("p50"), decimales=2),
            _fmt(latencia.get("p95"), decimales=2),
            _fmt_tokens(general.get("tokens") or {}),
            _fmt(general.get("tasa_error", 0.0)),
            _fmt(general.get("tasa_error_proveedor", 0.0)),
        ]
        lineas.append("| " + " | ".join(celdas) + " |")
    lineas.append("")

    lineas.append("## Calibración")
    lineas.append("")
    calibracion = report.get("calibracion")
    if not calibracion:
        lineas.append("Pendiente: sin Juez ni muestra ciega etiquetada por una persona en esta corrida.")
    else:
        for clave, valor in calibracion.items():
            lineas.append(f"- {clave}: {valor}")
    lineas.append("")

    lineas.append("## Declaración de contaminación")
    lineas.append("")
    lineas.append(
        "Este Banco de tareas es abierto y público. No puede descartarse que los modelos evaluados "
        "hayan visto sus Tareas durante entrenamiento o en datos posteriores; las cifras son de "
        "comparación y regresión, no de capacidad no vista, y no deben leerse como ranking definitivo "
        "(ADR 0002)."
    )
    lineas.append("")

    lineas.append("## Límites")
    lineas.append("")
    if report.get("demo"):
        lineas.append("- Cifras del Proveedor falso: son de demostración del flujo y no miden modelos reales.")
    lineas.append(
        "- Con N y k chicos no se afirman diferencias significativas entre modelos; "
        "intervalos de confianza bootstrap y Wilson quedan pendientes (ticket 11)."
    )
    lineas.append("- La calibración humana del Juez está pendiente (ticket 12).")
    lineas.append("- El Banco v0.1 aún no está congelado; la composición definitiva se publica en el ticket 15.")
    lineas.append("- El reporte no prueba capacidades fuera de las Tareas incluidas.")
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
