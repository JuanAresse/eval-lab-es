"""Tests de integración end-to-end de la CLI: demo offline y run con Proveedor falso."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from eval_lab_es.cli import main
from eval_lab_es.dataset import file_sha256, sha256_canonical

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_BANCO = REPO_ROOT / "datasets" / "demo" / "banco.jsonl"
DEMO_GUIONES = REPO_ROOT / "datasets" / "demo" / "guiones_fake.json"
BANNER = "DEMO — Proveedor falso, cifras no miden modelos reales"


def _leer_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(linea) for linea in path.read_text(encoding="utf-8").splitlines() if linea.strip()]


def test_demo_end_to_end_escribe_artefactos_y_reporte(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "demo-out"
    codigo = main(["demo", "--out", str(out), "--run-id", "demo-prueba"])
    assert codigo == 0

    salida = capsys.readouterr().out
    assert "demo-prueba" in salida
    assert "DEMO — Proveedor falso" in salida

    for nombre in ["run.json", "attempts.jsonl", "traces.jsonl", "report.json", "report.md"]:
        assert (out / nombre).is_file(), f"falta {nombre}"

    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["run_id"] == "demo-prueba"
    assert run["provider"] == "fake"
    assert run["modelos"] == ["fake-model"]
    assert run["n"] == 3
    assert run["k"] == [1, 2]
    assert run["semilla"] == 42
    assert run["estado"] == "completa"
    assert run["motivo_cierre"] is None
    assert run["max_workers"] == 1
    assert run["presupuesto_usd"] == 5.0
    assert run["presupuesto_por_modelo_usd"] is None
    assert run["dataset"]["n_tareas"] == 1
    assert run["dataset"]["sha256"] == file_sha256(DEMO_BANCO)
    assert run["dataset"]["manifest_sha256"] is None
    assert run["dataset"]["composicion"]["por_categoria"] == {
        "tool_calling": 1,
        "rag_insuficiencia": 0,
        "memoria": 0,
        "salida_estructurada": 0,
        "seguridad": 0,
    }
    assert run["dataset"]["composicion"]["por_origen"] == {"nueva": 1, "rag_sin": 0, "vox": 0}
    assert run["costo_total_usd"] == 0.0
    assert run["juez"] == {"modelo": None, "modo": "off"}
    assert run["usage_opencode"] == {}
    assert run["config_sha256"] == sha256_canonical(run["config"])
    assert run["commit"]
    assert run["fecha_inicio"] <= run["fecha_fin"]

    general = run["resumen_metricas"]["fake-model"]["general"]
    assert general["n_tareas"] == 1
    assert general["n_intentos"] == 3
    assert general["pass_k"]["1"] == pytest.approx(2 / 3)
    assert general["pass_k"]["2"] == pytest.approx(1 / 3)
    assert general["costo_usd"] == 0.0
    assert general["errores"] == {"proveedor": 0, "ejecucion": 0, "total": 0}

    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert len(attempts) == 3
    assert [a["repeticion"] for a in attempts] == [1, 2, 3]
    assert [a["pass"] for a in attempts] == [True, False, True]
    assert all(a["estado"] == "ok" for a in attempts)
    assert all(a["error"] is None for a in attempts)
    assert all(a["run_id"] == "demo-prueba" for a in attempts)
    assert all(a["task_id"] == "tc-demo-clima-01" for a in attempts)
    assert all(a["categoria"] == "tool_calling" and a["origen"] == "nueva" for a in attempts)
    assert all(a["modelo"] == "fake-model" and a["proveedor"] == "fake" for a in attempts)
    assert all(a["juez"] is None for a in attempts)
    assert all(a["costo_usd"] == 0.0 for a in attempts)
    assert all(a["latencia_ms"] == 0.0 for a in attempts)
    assert all(a["provider_usage"] == [] for a in attempts)
    assert all(a["tokens"]["total"] > 0 for a in attempts)

    # Semilla derivada: int(sha256("42:tc-demo-clima-01:rep").hexdigest()[:8], 16)
    for intento in attempts:
        esperada = int(hashlib.sha256(f"42:tc-demo-clima-01:{intento['repeticion']}".encode()).hexdigest()[:8], 16)
        assert intento["semilla"] == esperada

    primero, segundo, tercero = attempts
    assert primero["verificador"]["pass"] is True
    assert primero["verificador"]["motivos"] == []
    assert primero["verificador"]["detalle"]["llamadas_requeridas_cumplidas"] == 2
    assert primero["respuesta_final"].startswith("En Madrid hay 12 °C")
    assert [tc["name"] for tc in primero["tool_calls"]] == ["consultar_clima", "crear_evento"]
    assert primero["pasos"] == 3
    assert primero["trace_id"].startswith("demo-prueba:fake-model:tc-demo-clima-01:1")

    assert segundo["verificador"]["pass"] is False
    assert segundo["verificador"]["motivos"]
    assert segundo["tool_calls"][0]["name"] == "consultar_clima"
    assert len(segundo["tool_calls"]) == 1
    assert segundo["pasos"] == 2
    assert tercero["pass"] is True
    assert tercero["trace_id"].endswith(":3")

    traces = _leer_jsonl(out / "traces.jsonl")
    assert len(traces) == 3
    assert [t["trace_id"] for t in traces] == [a["trace_id"] for a in attempts]
    campos_traza = {
        "trace_id",
        "task_id",
        "modelo",
        "repeticion",
        "pasos",
        "n_requests",
        "latencia_ms",
        "tokens",
        "veredicto",
    }
    assert all(set(t) == campos_traza for t in traces)
    assert [t["veredicto"] for t in traces] == [
        {
            "pass": a["verificador"]["pass"],
            "motivos": a["verificador"]["motivos"],
        }
        for a in attempts
    ]
    # El Intento guarda estado_final, etiquetas y tipo_rag.
    assert all(isinstance(a["estado_final"], dict) for a in attempts)
    assert "calendario" in primero["estado_final"]
    assert any(evento.get("titulo") == "Llevar abrigo" for evento in primero["estado_final"]["calendario"])
    assert all(a["etiquetas"] == ["demo", "clima", "calendario"] for a in attempts)
    assert all(a["tipo_rag"] is None for a in attempts)
    assert traces[0]["n_requests"] == 3
    assert [p["paso"] for p in traces[0]["pasos"]] == [0, 1, 2]
    assert traces[0]["pasos"][0]["respuesta"]["tool_calls"][0]["name"] == "consultar_clima"
    assert traces[0]["pasos"][0]["raw"]["fake"] is True
    assert traces[0]["pasos"][0]["resultados_tool"][0]["ok"] is True
    assert traces[0]["pasos"][0]["resultados_tool"][0]["resultado"]["temperatura_c"] == 12
    assert traces[0]["pasos"][1]["resultados_tool"][0]["resultado"]["creado"] is True
    assert traces[0]["pasos"][2]["resultados_tool"] == []
    assert traces[1]["n_requests"] == 2
    assert traces[1]["pasos"][1]["respuesta"]["content"] == "En Madrid hay 12 °C y está nublado."
    assert traces[1]["tokens"]["total"] > 0

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["run_id"] == "demo-prueba"
    assert report["provider"] == "fake"
    assert report["demo"] is True
    assert report["banner"] == BANNER
    assert report["calibracion"] is None
    assert report["condiciones"]["n"] == 3
    assert report["condiciones"]["k"] == [1, 2]
    assert report["condiciones"]["modelos"] == ["fake-model"]
    modelo = report["modelos"]["fake-model"]
    assert modelo["general"]["pass_k"]["1"] == pytest.approx(2 / 3)
    assert modelo["general"]["pass_k"]["2"] == pytest.approx(1 / 3)
    assert modelo["por_categoria"]["tool_calling"]["n_intentos"] == 3
    assert modelo["por_origen"]["nueva"]["n_tareas"] == 1
    por_tarea = modelo["por_tarea"]
    assert len(por_tarea) == 1
    tarea = por_tarea[0]
    assert tarea["task_id"] == "tc-demo-clima-01"
    assert tarea["categoria"] == "tool_calling"
    assert tarea["origen"] == "nueva"
    assert tarea["intentos"] == 3
    assert tarea["pass_1"] == pytest.approx(2 / 3)
    assert tarea["pass_k"] == {"1": pytest.approx(2 / 3), "2": pytest.approx(1 / 3)}
    assert tarea["estados"] == {"ok": 3}
    assert tarea["latencia_ms_promedio"] == 0.0
    assert tarea["tokens"]["total"] > 0
    assert tarea["costo_usd"] == 0.0

    md = (out / "report.md").read_text(encoding="utf-8")
    for seccion in [
        "## Condiciones",
        "## Resultados",
        "## Costo y latencia",
        "## Calibración",
        "## Declaración de contaminación",
        "## Límites",
    ]:
        assert seccion in md
    assert BANNER in md
    assert "tc-demo-clima-01" in md
    assert "0.6667" in md
    assert "0.3333" in md
    assert "pendiente" in md.lower()
    assert "| pass^1 | pass^1 |" not in md
    assert "| Tarea | Categoría | Origen | Intentos | pass^1 | pass^2 |" in md
    assert "manifest_sha256: `—`" in md


def _escribir_config(tmp_path: Path, datos: dict[str, Any]) -> Path:
    ruta = tmp_path / "config.json"
    ruta.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    return ruta


def _base_run_args(out: Path, config: Path) -> list[str]:
    return [
        "run",
        "--dataset",
        str(DEMO_BANCO),
        "--config",
        str(config),
        "--provider",
        "fake",
        "--out",
        str(out),
        "--models",
        "fake-model",
        "--fake-script",
        str(DEMO_GUIONES),
        "--run-id",
        "run-test",
        "--fecha",
        "2026-12-21",
    ]


def test_run_fake_es_determinista_y_respeta_fecha(tmp_path: Path) -> None:
    config = _escribir_config(tmp_path, {"n": 3, "k": [1, 2], "semilla": 42, "max_workers": 2})
    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"
    assert main(_base_run_args(out1, config) + ["--max-workers", "2"]) == 0
    assert main(_base_run_args(out2, config) + ["--max-workers", "2"]) == 0

    for nombre in ["run.json", "attempts.jsonl", "traces.jsonl", "report.json", "report.md"]:
        assert (out1 / nombre).read_bytes() == (out2 / nombre).read_bytes()

    run = json.loads((out1 / "run.json").read_text(encoding="utf-8"))
    assert run["run_id"] == "run-test"
    assert run["fecha_inicio"] == "2026-12-21T00:00:00"
    assert run["fecha_fin"] == "2026-12-21T00:00:00"
    assert run["n"] == 3
    assert run["k"] == [1, 2]
    assert run["max_workers"] == 2
    assert run["estado"] == "completa"
    assert run["config"]["temperatura"] == 0.0
    assert run["config"]["max_tokens"] == 1024
    assert run["config"]["modelos"] == ["fake-model"]
    assert run["config_sha256"] == sha256_canonical(run["config"])

    attempts = _leer_jsonl(out1 / "attempts.jsonl")
    assert [a["repeticion"] for a in attempts] == [1, 2, 3]
    assert [a["pass"] for a in attempts] == [True, False, True]
    traces = _leer_jsonl(out1 / "traces.jsonl")
    assert [t["trace_id"] for t in traces] == [a["trace_id"] for a in attempts]
    md = (out1 / "report.md").read_text(encoding="utf-8")
    assert "2026-12-21T00:00:00" in md


def test_run_usa_defaults_de_config_y_flags_como_override(tmp_path: Path) -> None:
    config = _escribir_config(tmp_path, {"seed": 7, "n": 1})
    out = tmp_path / "out"
    args = _base_run_args(out, config)
    # Quita --models para probar el default de fake; agrega --n 2 y k por defecto [1, 2].
    indice = args.index("--models")
    del args[indice : indice + 2]
    args += ["--n", "2"]
    assert main(args) == 0
    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["n"] == 2
    assert run["k"] == [1, 2]
    assert run["semilla"] == 7
    assert run["presupuesto_usd"] == 5.0
    assert run["max_workers"] == 2
    assert run["modelos"] == ["fake-model"]
    general = run["resumen_metricas"]["fake-model"]["general"]
    # Repetición 1 correcta, repetición 2 incorrecta: pass^1 = 0.5, pass^2 = 0.0.
    assert general["pass_k"]["1"] == pytest.approx(0.5)
    assert general["pass_k"]["2"] == pytest.approx(0.0)


def test_run_k_mayor_que_n_falla_con_error_claro(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = _escribir_config(tmp_path, {"n": 1})
    out = tmp_path / "out"
    codigo = main(_base_run_args(out, config) + ["--k", "2"])
    assert codigo == 2
    assert "k=2" in capsys.readouterr().err
    assert not out.exists()


def test_run_sin_flag_provider_usa_fake_por_defecto(tmp_path: Path) -> None:
    config = _escribir_config(tmp_path, {"n": 1, "k": [1]})
    out = tmp_path / "out"
    args = _base_run_args(out, config)
    indice = args.index("--provider")
    del args[indice : indice + 2]
    assert main(args) == 0
    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["provider"] == "fake"
    assert run["estado"] == "completa"


def test_run_proveedor_openai_compatible_sin_clave_falla_con_mensaje_claro(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _escribir_config(tmp_path, {"n": 1})
    out = tmp_path / "out"
    args = _base_run_args(out, config)
    indice = args.index("fake")
    args[indice] = "openai-compatible"
    args += ["--models", "deepseek-v4.1-flash"]
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENCODE_API_KEY", raising=False)
    monkeypatch.delenv("EVAL_LAB_ENV_FILE", raising=False)
    monkeypatch.delenv("OPENCODE_GO_BASE_URL", raising=False)

    codigo = main(args)
    assert codigo != 0
    err = capsys.readouterr().err
    assert "pendiente de clave OpenCode Go" in err
    assert "Traceback" not in err
    assert "ticket 03" not in err
    assert not out.exists()


def test_run_presupuesto_cero_escribe_artefactos_incompletos(tmp_path: Path) -> None:
    config = _escribir_config(tmp_path, {"n": 2, "k": [1, 2]})
    out = tmp_path / "out"
    assert main(_base_run_args(out, config) + ["--budget-usd", "0.0"]) == 0
    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["estado"] == "incompleta_por_presupuesto"
    assert "presupuesto" in (run["motivo_cierre"] or "")
    assert run["costo_total_usd"] is None
    assert run["resumen_metricas"]["fake-model"]["general"]["n_intentos"] == 0
    assert (out / "attempts.jsonl").read_text(encoding="utf-8") == ""
    assert (out / "traces.jsonl").read_text(encoding="utf-8") == ""
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["banner"] == BANNER
    assert report["estado"] == "incompleta_por_presupuesto"
    assert report["modelos"]["fake-model"]["general"]["pass_k"] == {"1": None, "2": None}
    assert "## Resultados" in (out / "report.md").read_text(encoding="utf-8")


def test_modulo_main_ejecuta_demo(tmp_path: Path) -> None:
    out = tmp_path / "sub"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    env["PYTHONIOENCODING"] = "utf-8"
    resultado = subprocess.run(
        [sys.executable, "-m", "eval_lab_es", "demo", "--out", str(out), "--run-id", "sub"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert resultado.returncode == 0, resultado.stderr
    assert (out / "report.md").is_file()
    assert (out / "run.json").is_file()
