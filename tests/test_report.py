"""Tests del reporte JSON/Markdown: contenido, determinismo, calibración y regeneración."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from eval_lab_es.report import (
    DECLARACION_CONTAMINACION,
    DEMO_BANNER,
    LIMITES,
    build_report,
    load_calibracion,
    regenerate_report,
    render_markdown,
    write_report,
)

CALIBRACION_EJEMPLO: dict[str, Any] = {
    "n": 40,
    "acuerdo_bruto": 0.85,
    "kappa": 0.7,
    "ic95_kappa": [0.5, 0.9],
    "suficiente": True,
    "matriz_confusion": {"vp": 17, "vn": 17, "fp": 3, "fn": 3},
    "desacuerdos": [{"id_ciego": "c-01", "etiqueta_humana": False, "veredicto_juez": True}],
}


def _run() -> dict[str, Any]:
    return {
        "run_id": "r-reporte",
        "fecha_inicio": "2026-12-21T00:00:00",
        "fecha_fin": "2026-12-21T00:00:05",
        "provider": "openai-compatible",
        "modelos": ["m1"],
        "base_url": "http://stub.local/v1",
        "n": 2,
        "k": [1, 2],
        "semilla": 42,
        "presupuesto_usd": 5.0,
        "presupuesto_por_modelo_usd": 1.0,
        "max_workers": 2,
        "commit": "abc1234",
        "dataset": {
            "sha256": "a" * 64,
            "manifest_sha256": "b" * 64,
            "n_tareas": 3,
            "composicion": {
                "por_categoria": {"cat-a": 2, "cat-b": 1},
                "por_origen": {"nueva": 1, "rag_sin": 2},
            },
        },
        "config": {"temperatura": 0.0, "max_tokens": 512, "reasoning_effort": "low"},
        "config_sha256": "c" * 64,
        "juez": {
            "modelo": "glm-5.4",
            "modelo_alternativo": "gpt-5.6-luna",
            "modo": "rep0",
            "rubrica_version": "rag-v1",
        },
        "usage_opencode": {
            "m1": {
                "list_cost_usd": 0.6,
                "allowance_usd": 0.5,
                "tokens": {"prompt": 60, "completion": 24, "total": 84},
                "requests": 6,
            }
        },
        "usage_juez": {
            "glm-5.4": {
                "list_cost_usd": 0.03,
                "allowance_usd": 0.88,
                "tokens": {"prompt": 40, "completion": 20, "total": 60},
                "requests": 2,
            }
        },
        "costo_modelos_usd": 0.6,
        "costo_juez_usd": 0.03,
        "costo_total_usd": 0.63,
        "ic95": {
            "metodo": "bootstrap percentil estratificado por categoría y Tarea (Wilson sobre intentos para k=1)",
            "replicas": 400,
            "semilla": 7,
        },
        "estado": "completa",
        "motivo_cierre": None,
        "resumen_metricas": {},
    }


def _intento(
    task_id: str,
    categoria: str,
    origen: str,
    repeticion: int,
    passed: bool,
    latencia_ms: float,
    *,
    juez: dict[str, Any] | None = None,
    costo_usd: float | None = 0.1,
) -> dict[str, Any]:
    return {
        "run_id": "r-reporte",
        "task_id": task_id,
        "categoria": categoria,
        "origen": origen,
        "modelo": "m1",
        "proveedor": "openai-compatible",
        "repeticion": repeticion,
        "semilla": repeticion,
        "estado": "ok",
        "error": None,
        "pass": passed,
        "verificador": {"pass": passed, "motivos": [], "detalle": {}},
        "juez": juez,
        "respuesta_final": "respuesta",
        "tool_calls": [],
        "pasos": 1,
        "tokens": {"prompt": 10, "completion": 4, "total": 14},
        "costo_usd": costo_usd,
        "latencia_ms": latencia_ms,
        "provider_usage": [],
        "trace_id": f"r-reporte:m1:{task_id}:{repeticion}",
    }


def _attempts() -> list[dict[str, Any]]:
    return [
        _intento(
            "t1",
            "cat-a",
            "nueva",
            1,
            True,
            10.0,
            juez={
                "modelo": "glm-5.4",
                "pass": True,
                "motivo": "ok",
                "evidencia": "P1",
                "rubrica_version": "rag-v1",
                "cache_hit": False,
                "tokens": {"prompt": 10, "completion": 5, "total": 15},
                "costo_usd": 0.01,
                "provider_usage": {"list_cost": 0.01, "allowance": 0.9},
            },
        ),
        _intento("t1", "cat-a", "nueva", 2, True, 20.0),
        _intento(
            "t2",
            "cat-a",
            "rag_sin",
            1,
            True,
            30.0,
            juez={
                "modelo": "glm-5.4",
                "pass": True,
                "motivo": "ok",
                "evidencia": "P1",
                "rubrica_version": "rag-v1",
                "cache_hit": False,
                "tokens": {"prompt": 30, "completion": 15, "total": 45},
                "costo_usd": 0.02,
                "provider_usage": {"list_cost": 0.02, "allowance": 0.88},
            },
        ),
        _intento("t2", "cat-a", "rag_sin", 2, False, 40.0),
        _intento("t3", "cat-b", "rag_sin", 1, False, 50.0),
        _intento("t3", "cat-b", "rag_sin", 2, False, 60.0),
    ]


def test_build_report_incluye_metricas_completas_condiciones_y_costo() -> None:
    report = build_report(_run(), _attempts())
    assert report["run_id"] == "r-reporte"
    assert report["provider"] == "openai-compatible"
    assert report["demo"] is False
    assert report["banner"] is None
    assert report["estado"] == "completa"
    assert report["motivo_cierre"] is None

    condiciones = report["condiciones"]
    assert condiciones["fecha_inicio"] == "2026-12-21T00:00:00"
    assert condiciones["fecha_fin"] == "2026-12-21T00:00:05"
    assert condiciones["commit"] == "abc1234"
    assert condiciones["dataset_sha256"] == "a" * 64
    assert condiciones["manifest_sha256"] == "b" * 64
    assert condiciones["modelos"] == ["m1"]
    assert condiciones["n"] == 2
    assert condiciones["k"] == [1, 2]
    assert condiciones["semilla"] == 42
    assert condiciones["temperatura"] == 0.0
    assert condiciones["max_tokens"] == 512
    assert condiciones["reasoning_effort"] == "low"
    assert condiciones["juez"]["modo"] == "rep0"
    assert condiciones["juez"]["modelo"] == "glm-5.4"
    assert condiciones["presupuesto_usd"] == 5.0
    assert condiciones["config_sha256"] == "c" * 64
    assert condiciones["ic95"]["replicas"] == 400
    assert condiciones["ic95"]["semilla"] == 7

    assert report["costo"]["modelos_usd"] == pytest.approx(0.6)
    assert report["costo"]["juez_usd"] == pytest.approx(0.03)
    assert report["costo"]["total_usd"] == pytest.approx(0.63)
    assert report["costo"]["por_modelo"] == {"m1": pytest.approx(0.6)}
    assert report["costo"]["fuente"] == "usage_opencode+usage_juez"
    assert report["costos"] == report["costo"]
    assert report["costo"]["usage_opencode"] == _run()["usage_opencode"]
    assert report["costo"]["usage_juez"] == _run()["usage_juez"]

    assert report["calibracion"] is None
    assert report["declaracion_contaminacion"] == DECLARACION_CONTAMINACION
    for fragmento in ["abierto", "holdout", "no se afirma no contaminación", "expuesto", "ADR 0002"]:
        assert fragmento in report["declaracion_contaminacion"]
    assert report["limites"] == list(LIMITES)
    assert any("no prueban" in limite.lower() for limite in report["limites"])

    modelo = report["modelos"]["m1"]
    general = modelo["general"]
    assert general["n_tareas"] == 3
    assert general["n_intentos"] == 6
    # Tareas con 0/2, 1/2 y 2/2 aciertos: pass^1 = (1 + 0.5 + 0) / 3 = 0.5; pass^2 = (1 + 0 + 0) / 3.
    assert general["pass_k"]["1"] == pytest.approx(0.5)
    assert general["pass_k"]["2"] == pytest.approx(1 / 3)
    # Wilson sobre 3 aciertos de 6 intentos (valor clásico [0.1876163, 0.8123837]).
    assert general["ic95"]["1"]["wilson_k1"] == pytest.approx([0.1876163065, 0.8123836935], abs=1e-9)
    assert general["ic95"]["2"]["wilson_k1"] is None
    assert general["ic95"]["1"]["bootstrap"] is not None
    assert general["ic95"]["2"]["bootstrap"] is not None
    assert general["errores"] == {"proveedor": 0, "ejecucion": 0, "total": 0}
    assert general["tasa_error"] == 0.0
    assert general["tasa_error_proveedor"] == 0.0
    # Latencias 10..60 ms: p50 nearest-rank = 30, p95 = 60.
    assert general["latencia_ms"] == {"p50": 30.0, "p95": 60.0}
    assert general["costo_usd"] == pytest.approx(0.6)
    assert general["costo_completo"] is True
    assert general["costo_no_disponible"] is False
    assert general["tokens"] == {"prompt": 60, "completion": 24, "total": 84}
    assert general["tokens_juez"] == {"prompt": 40, "completion": 20, "total": 60}
    assert general["costo_juez_usd"] == pytest.approx(0.03)

    assert set(modelo["por_categoria"]) == {"cat-a", "cat-b"}
    assert modelo["por_categoria"]["cat-a"]["n_tareas"] == 2
    assert modelo["por_categoria"]["cat-a"]["pass_k"]["1"] == pytest.approx(0.75)
    assert modelo["por_categoria"]["cat-a"]["pass_k"]["2"] == pytest.approx(0.5)
    assert modelo["por_categoria"]["cat-b"]["pass_k"]["1"] == pytest.approx(0.0)
    assert "costo_juez_usd" not in modelo["por_categoria"]["cat-b"]
    assert set(modelo["por_origen"]) == {"nueva", "rag_sin"}
    assert modelo["por_origen"]["nueva"]["pass_k"]["1"] == pytest.approx(1.0)
    assert modelo["por_origen"]["rag_sin"]["n_tareas"] == 2
    assert len(modelo["por_tarea"]) == 3
    t1 = next(tarea for tarea in modelo["por_tarea"] if tarea["task_id"] == "t1")
    assert t1["n_tareas"] == 1
    assert t1["pass_k"] == {"1": pytest.approx(1.0), "2": pytest.approx(1.0)}
    assert t1["ic95"]["1"]["bootstrap"] == [pytest.approx(1.0), pytest.approx(1.0)]
    assert t1["ic95"]["1"]["wilson_k1"] == pytest.approx([0.342375, 1.0], abs=1e-5)
    assert t1["errores"] == {"proveedor": 0, "ejecucion": 0, "total": 0}
    assert t1["latencia_ms"] == {"p50": 10.0, "p95": 20.0}
    assert t1["costo_usd"] == pytest.approx(0.2)
    assert t1["costo_completo"] is True
    assert t1["costo_no_disponible"] is False
    assert t1["tokens"] == {"prompt": 20, "completion": 8, "total": 28}
    assert t1["tokens_juez"] == {"prompt": 10, "completion": 5, "total": 15}
    assert t1["costo_juez_usd"] == pytest.approx(0.01)


def test_markdown_incluye_secciones_metricas_ic_y_costo() -> None:
    report = build_report(_run(), _attempts())
    md = render_markdown(report)
    for seccion in [
        "# Eval-lab ES — Reporte de corrida `r-reporte`",
        "## Condiciones",
        "## Resultados",
        "## Costo y latencia",
        "## Calibración del Juez",
        "## Declaración de contaminación",
        "## Límites y qué no prueba",
    ]:
        assert seccion in md
    assert "| Modelo | Tareas | Intentos | pass^1 | IC 95% pass^1 | pass^2 | IC 95% pass^2 |" in md
    assert "Wilson [0.1876, 0.8124]" in md
    assert "pass^1 = 0.5000" in md
    assert "pass^2 = 0.3333" in md
    assert "Costo modelos: 0.600000 USD" in md
    assert "Costo Juez: 0.030000 USD" in md
    assert "Costo total: 0.630000 USD" in md
    assert "Fuente de los totales de costo: `usage_opencode+usage_juez`" in md
    assert "usage real del Proveedor" in md
    assert "usage_juez: `{" in md
    assert '"glm-5.4"' in md
    assert '"requests":2' in md
    assert "Tokens Juez (prompt/completion/total)" in md
    assert "40/20/60" in md
    assert "Pendiente de etiquetado humano" in md
    assert DECLARACION_CONTAMINACION in md
    assert "## Límites y qué no prueba" in md
    assert "ticket 11" not in md
    assert "DEMO — Proveedor falso" not in md


def test_markdown_demo_lleva_banner_y_limite_de_proveedor_falso() -> None:
    run = _run()
    run["provider"] = "fake"
    run["base_url"] = None
    run["usage_opencode"] = {}
    run["costo_modelos_usd"] = 0.0
    run["costo_juez_usd"] = 0.0
    run["costo_total_usd"] = 0.0
    attempts = copy.deepcopy(_attempts())
    for intento in attempts:
        intento["juez"] = None
        intento["proveedor"] = "fake"
        intento["costo_usd"] = 0.0
    report = build_report(run, attempts)
    assert report["demo"] is True
    assert report["banner"] == DEMO_BANNER
    md = render_markdown(report)
    assert f"> **{DEMO_BANNER}**" in md
    assert "Cifras del Proveedor falso: son de demostración del flujo y no miden modelos reales." in md


def test_reporte_es_determinista_byte_a_byte(tmp_path: Path) -> None:
    primero = build_report(_run(), _attempts())
    segundo = build_report(_run(), _attempts())
    json_primero = json.dumps(primero, ensure_ascii=False, indent=2) + "\n"
    json_segundo = json.dumps(segundo, ensure_ascii=False, indent=2) + "\n"
    assert json_primero == json_segundo
    assert render_markdown(primero) == render_markdown(segundo)

    write_report(tmp_path / "a", primero)
    write_report(tmp_path / "b", segundo)
    for nombre in ("report.json", "report.md"):
        assert (tmp_path / "a" / nombre).read_bytes() == (tmp_path / "b" / nombre).read_bytes()
    # Y dos generaciones sucesivas en el mismo directorio no cambian los bytes.
    antes = [(tmp_path / "a" / n).read_bytes() for n in ("report.json", "report.md")]
    write_report(tmp_path / "a", build_report(_run(), _attempts()))
    despues = [(tmp_path / "a" / n).read_bytes() for n in ("report.json", "report.md")]
    assert antes == despues


def test_corrida_incompleta_por_presupuesto_se_destaca_arriba_y_en_condiciones() -> None:
    run = _run()
    run["estado"] = "incompleta_por_presupuesto"
    run["motivo_cierre"] = (
        "presupuesto global agotado antes de completar todos los intentos (0.600000 >= 0.500000 USD) "
        "(intentos omitidos: 2)"
    )
    report = build_report(run, _attempts())
    md = render_markdown(report)
    assert report["estado"] == "incompleta_por_presupuesto"
    assert "Corrida incompleta por presupuesto" in md
    assert run["motivo_cierre"] in md
    assert md.index("Corrida incompleta por presupuesto") < md.index("## Condiciones")
    assert "Estado de la corrida: `incompleta_por_presupuesto` · motivo de cierre: presupuesto global agotado" in md
    assert "intentos omitidos: 2" in md


def test_calibracion_ausente_pendiente_y_presente_resumida() -> None:
    sin_calibracion = build_report(_run(), _attempts())
    assert sin_calibracion["calibracion"] is None
    md_pendiente = render_markdown(sin_calibracion)
    assert "Pendiente de etiquetado humano" in md_pendiente
    assert "acuerdo_bruto" not in md_pendiente

    con_calibracion = build_report(_run(), _attempts(), CALIBRACION_EJEMPLO)
    assert con_calibracion["calibracion"] == CALIBRACION_EJEMPLO
    md = render_markdown(con_calibracion)
    assert "## Calibración del Juez" in md
    assert "- n: 40" in md
    assert "- acuerdo_bruto: 0.85" in md
    assert "- kappa: 0.7" in md
    assert "- ic95_kappa: [0.5,0.9]" in md
    assert "- suficiente: sí" in md
    assert '"id_ciego":"c-01"' in md
    assert "Pendiente de etiquetado humano" not in md

    pendiente = build_report(_run(), _attempts(), {"pendiente": True, "detalle": "sin etiquetas"})
    assert "Pendiente de etiquetado humano" in render_markdown(pendiente)


def test_costo_incompleto_se_muestra_no_disponible_y_nunca_cero() -> None:
    run = _run()
    # Sin usage real del Proveedor: si falta el costo de un Intento, no se inventa 0.
    run["usage_opencode"] = {}
    run["usage_juez"] = {}
    run["costo_modelos_usd"] = None
    run["costo_total_usd"] = None
    attempts = copy.deepcopy(_attempts())
    attempts[0]["costo_usd"] = None
    report = build_report(run, attempts)
    general = report["modelos"]["m1"]["general"]
    assert general["costo_usd"] is None
    assert general["costo_completo"] is False
    assert general["costo_no_disponible"] is True
    assert report["costo"]["modelos_usd"] is None
    # El Juez sí tiene costos por veredicto completos: se usa el fallback por Intentos.
    assert report["costo"]["juez_usd"] == pytest.approx(0.03)
    assert report["costo"]["total_usd"] is None
    assert report["costo"]["por_modelo"] == {"m1": None}
    assert report["costo"]["fuente"] == "no_disponible+juez"
    md = render_markdown(report)
    assert "Costo modelos: no disponible USD" in md
    assert "Costo Juez: 0.030000 USD" in md
    assert "Costo total: no disponible USD" in md
    t1 = next(tarea for tarea in report["modelos"]["m1"]["por_tarea"] if tarea["task_id"] == "t1")
    assert t1["costo_usd"] is None
    assert t1["costo_no_disponible"] is True
    assert "| t1 | cat-a | nueva |" in md
    fila_t1 = next(linea for linea in md.splitlines() if linea.startswith("| t1 |"))
    assert fila_t1.endswith("| no disponible |")


def test_costo_real_de_usage_prevalece_sobre_intento_sin_costo() -> None:
    run = _run()
    run["costo_modelos_usd"] = None
    run["costo_juez_usd"] = None
    run["costo_total_usd"] = None
    run["costos_por_modelo_usd"] = {"m1": 0.6}
    attempts = copy.deepcopy(_attempts())
    for intento in attempts:
        intento["costo_usd"] = None
    for intento in attempts:
        if intento["juez"] is not None:
            intento["juez"]["costo_usd"] = None
    report = build_report(run, attempts)
    # El resumen por Intento sigue sin costo completo...
    general = report["modelos"]["m1"]["general"]
    assert general["costo_usd"] is None
    assert general["costo_completo"] is False
    assert general["costo_no_disponible"] is True
    # ...pero los totales reales salen de usage_opencode/usage_juez.
    assert report["costo"]["modelos_usd"] == pytest.approx(0.6)
    assert report["costo"]["juez_usd"] == pytest.approx(0.03)
    assert report["costo"]["total_usd"] == pytest.approx(0.63)
    assert report["costo"]["por_modelo"] == {"m1": pytest.approx(0.6)}
    assert report["costo"]["fuente"] == "usage_opencode+usage_juez"
    md = render_markdown(report)
    assert "Costo modelos: 0.600000 USD" in md
    assert "Costo Juez: 0.030000 USD" in md
    assert "Costo total: 0.630000 USD" in md
    assert "Fuente de los totales de costo: `usage_opencode+usage_juez`" in md
    # La fila por modelo usa el costo real por modelo, no "no disponible" del intento.
    fila = next(linea for linea in md.splitlines() if linea.startswith("| m1 | 0.600000 |"))
    assert fila.startswith("| m1 | 0.600000 | 0.030000 | 0.630000 |")


def test_usage_opencode_incompleto_no_se_presenta_como_total() -> None:
    run = _run()
    # El usage solo trae un modelo que no es el de la corrida: no debe sumarse como total.
    run["usage_opencode"] = {"otro": {"list_cost_usd": 0.05}}
    report = build_report(run, _attempts())
    # Hay costos completos por Intento (6 x 0.1): se usa ese fallback, no el usage parcial.
    assert report["costo"]["modelos_usd"] == pytest.approx(0.6)
    assert report["costo"]["fuente"] == "intentos+usage_juez"
    # Si tampoco hay costos por Intento, el total de run.json no se usa como sustituto.
    attempts = copy.deepcopy(_attempts())
    for intento in attempts:
        intento["costo_usd"] = None
    report_sin_costos = build_report(run, attempts)
    assert report_sin_costos["costo"]["modelos_usd"] is None
    assert report_sin_costos["costo"]["fuente"] == "no_disponible+usage_juez"


def test_usage_juez_incompleto_cae_a_veredictos_o_no_disponible() -> None:
    run = _run()
    # Hay veredictos del Juez (modelo glm-5.4) pero usage_juez solo trae otro modelo.
    run["usage_juez"] = {"otro-juez": {"list_cost_usd": 0.99}}
    report = build_report(run, _attempts())
    assert report["costo"]["juez_usd"] == pytest.approx(0.03)
    assert report["costo"]["fuente"] == "usage_opencode+juez"
    # Sin costos por veredicto, el total agregado de run.json tampoco se usa.
    attempts = copy.deepcopy(_attempts())
    for intento in attempts:
        if isinstance(intento.get("juez"), dict):
            intento["juez"]["costo_usd"] = None
    report_sin_costos = build_report(run, attempts)
    assert report_sin_costos["costo"]["juez_usd"] is None
    assert report_sin_costos["costo"]["total_usd"] is None
    assert report_sin_costos["costo"]["fuente"] == "usage_opencode+no_disponible"


def test_fallback_de_costos_cuando_usage_no_es_numerico() -> None:
    run = _run()
    run["usage_opencode"] = {"m1": {"list_cost_usd": None, "tokens": {"prompt": 0, "completion": 0, "total": 0}}}
    run["usage_juez"] = {"glm-5.4": {"list_cost_usd": None}}
    report = build_report(run, _attempts())
    # Sin usage numérico se cae a la suma de costo_usd de los Intentos (completa).
    assert report["costo"]["modelos_usd"] == pytest.approx(0.6)
    assert report["costo"]["juez_usd"] == pytest.approx(0.03)
    assert report["costo"]["total_usd"] == pytest.approx(0.63)
    assert report["costo"]["fuente"] == "intentos+juez"
    assert report["costo"]["por_modelo"] == {"m1": None}


def test_reporte_agrega_por_tipo_rag_y_resumen_del_juez_por_modelo_y_tarea() -> None:
    attempts = copy.deepcopy(_attempts())
    for intento in attempts:
        if intento["task_id"] == "t1":
            intento["tipo_rag"] = "suficiente"
        elif intento["task_id"] == "t2":
            intento["tipo_rag"] = "insuficiente"
        else:
            intento["tipo_rag"] = None
    # t1 r1 juez pass True (ya venía); t1 r2 pass False; t2 r1 pass None con error; resto None.
    attempts[1]["juez"] = {"modelo": "glm-5.4", "pass": False, "error": None}
    attempts[2]["juez"] = {
        "modelo": "glm-5.4",
        "pass": None,
        "error": {"codigo": "veredicto_invalido", "mensaje": "salida inválida"},
    }
    report = build_report(_run(), attempts)
    modelo = report["modelos"]["m1"]

    assert set(modelo["por_tipo_rag"]) == {"suficiente", "insuficiente"}
    suficiente = modelo["por_tipo_rag"]["suficiente"]
    assert suficiente["n_tareas"] == 1
    assert suficiente["n_tareas_ok"] == 1
    assert suficiente["n_intentos"] == 2
    assert suficiente["n_intentos_ok"] == 2
    assert suficiente["pass_k"]["1"] == pytest.approx(1.0)
    assert suficiente["pass_k"]["2"] == pytest.approx(1.0)
    insuficiente = modelo["por_tipo_rag"]["insuficiente"]
    assert insuficiente["n_tareas"] == 1
    assert insuficiente["n_intentos"] == 2
    assert insuficiente["pass_k"]["1"] == pytest.approx(0.5)
    assert insuficiente["pass_k"]["2"] == pytest.approx(0.0)
    # La categoría tool_calling (t3, tipo_rag None) no aparece en por_tipo_rag.
    assert all(tipo == "suficiente" or tipo == "insuficiente" for tipo in modelo["por_tipo_rag"])

    assert modelo["juez_resumen"] == {
        "n": 3,
        "pass": 1,
        "fail": 1,
        "errores": 1,
        "tasa_pass": pytest.approx(1 / 3),
    }
    por_id = {tarea["task_id"]: tarea for tarea in modelo["por_tarea"]}
    assert por_id["t1"]["juez"] == {"n": 2, "pass": 1, "errores": 0}
    assert por_id["t2"]["juez"] == {"n": 1, "pass": 0, "errores": 1}
    assert por_id["t3"]["juez"] == {"n": 0, "pass": 0, "errores": 0}

    md = render_markdown(report)
    assert "#### RAG por tipo" in md
    assert "| Tipo RAG | Tareas | Intentos |" in md
    fila_suf = next(linea for linea in md.splitlines() if linea.startswith("| suficiente |"))
    assert "| 1 | 2 | 1.0000 |" in fila_suf
    fila_ins = next(linea for linea in md.splitlines() if linea.startswith("| insuficiente |"))
    assert "| 1 | 2 | 0.5000 |" in fila_ins
    assert "- Juez LLM (`m1`): n=3 · pass=1 · fail=1 · errores=1 · tasa_pass=0.3333" in md
    assert "no constituyen calibración humana" in md
    assert "Pendiente de etiquetado humano" in md


def test_regenerate_report_desde_directorio_incluye_calibracion_y_es_determinista(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "run.json").write_text(json.dumps(_run(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (run_dir / "attempts.jsonl").write_text(
        "".join(json.dumps(intento, ensure_ascii=False) + "\n" for intento in _attempts()),
        encoding="utf-8",
        newline="\n",
    )
    assert load_calibracion(run_dir) is None

    report = regenerate_report(run_dir)
    assert report["calibracion"] is None
    assert (run_dir / "report.json").is_file()
    assert (run_dir / "report.md").is_file()
    esperado = build_report(_run(), _attempts())
    assert (run_dir / "report.json").read_text(encoding="utf-8") == (
        json.dumps(esperado, ensure_ascii=False, indent=2) + "\n"
    )
    assert (run_dir / "report.md").read_text(encoding="utf-8") == render_markdown(esperado)

    # Con calibracion.json en el run dir, se incluye sin red y de forma determinista.
    (run_dir / "calibracion.json").write_text(
        json.dumps(CALIBRACION_EJEMPLO, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    assert load_calibracion(run_dir) == CALIBRACION_EJEMPLO
    report_cal = regenerate_report(run_dir)
    assert report_cal["calibracion"] == CALIBRACION_EJEMPLO
    bytes_json = (run_dir / "report.json").read_bytes()
    bytes_md = (run_dir / "report.md").read_bytes()
    regenerate_report(run_dir)
    assert (run_dir / "report.json").read_bytes() == bytes_json
    assert (run_dir / "report.md").read_bytes() == bytes_md
    assert "- kappa: 0.7" in bytes_md.decode("utf-8")

    # Otro out-dir: escribe allí los mismos bytes sin tocar el run dir.
    otro = tmp_path / "reporte-copia"
    regenerate_report(run_dir, otro)
    assert (otro / "report.json").read_bytes() == bytes_json
    assert (otro / "report.md").read_bytes() == bytes_md


def test_load_calibracion_rechaza_json_invalido(tmp_path: Path) -> None:
    (tmp_path / "calibracion.json").write_text("no es json", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON válido"):
        load_calibracion(tmp_path)
    (tmp_path / "calibracion.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="objeto JSON"):
        load_calibracion(tmp_path)
