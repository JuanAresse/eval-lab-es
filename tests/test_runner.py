"""Tests del runner: derivación de semillas, errores de proveedor y presupuesto."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from eval_lab_es.dataset import load_tasks
from eval_lab_es.providers.fake import FakeProvider
from eval_lab_es.runner import derive_seed, run_corrida

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_BANCO = REPO_ROOT / "datasets" / "demo" / "banco.jsonl"


def test_derive_seed_sigue_formula_sha256() -> None:
    esperado = int(hashlib.sha256(b"42:tc-demo-clima-01:1").hexdigest()[:8], 16)
    assert derive_seed(42, "tc-demo-clima-01", 1) == esperado
    assert derive_seed(42, "tc-demo-clima-01", 2) != esperado
    assert derive_seed(43, "tc-demo-clima-01", 1) != esperado
    assert derive_seed(42, "tc-demo-clima-02", 1) != esperado
    assert 0 <= esperado < 2**32


def _correr(tmp_path: Path, scripts: dict[str, Any], **overrides: Any) -> tuple[dict[str, Any], Path]:
    if "tasks" in overrides:
        tasks = overrides.pop("tasks")
    else:
        tasks = load_tasks(DEMO_BANCO)
    parametros: dict[str, Any] = {
        "provider_name": "fake",
        "provider": FakeProvider(scripts),
        "dataset_path": DEMO_BANCO,
        "tasks": tasks,
        "out_dir": tmp_path / "run",
        "run_id": "r1",
        "models": ["fake-model"],
        "n": 1,
        "ks": [1],
        "seed": 42,
        "max_workers": 1,
        "budget_usd": 5.0,
        "fecha": "2026-12-21",
    }
    parametros.update(overrides)
    run = run_corrida(**parametros)
    return run, parametros["out_dir"]


def _leer_jsonl(ruta: Path) -> list[dict[str, Any]]:
    return [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()]


def test_intento_con_sin_guion_se_registra_como_error_proveedor(tmp_path: Path) -> None:
    run, out = _correr(tmp_path, {"turns": {"otra-tarea": [{"content": "x"}]}})
    assert run["estado"] == "completa"
    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert len(attempts) == 1
    intento = attempts[0]
    assert intento["estado"] == "error_proveedor"
    assert intento["error"]["codigo"] == "sin_guion"
    assert "tc-demo-clima-01" in intento["error"]["mensaje"]
    assert intento["pass"] is False
    assert intento["verificador"]["pass"] is False
    assert intento["verificador"]["motivos"]
    assert intento["respuesta_final"] == ""
    assert intento["tool_calls"] == []
    assert intento["pasos"] == 0
    assert intento["tokens"] == {"prompt": 0, "completion": 0, "total": 0}
    assert intento["latencia_ms"] is None
    assert intento["costo_usd"] is None
    assert intento["provider_usage"] == []
    assert intento["juez"] is None

    traces = _leer_jsonl(out / "traces.jsonl")
    assert len(traces) == 1
    assert traces[0]["trace_id"] == intento["trace_id"]
    assert traces[0]["n_requests"] == 0
    assert traces[0]["pasos"] == []
    assert traces[0]["latencia_ms"] is None
    assert traces[0]["tokens"] == {"prompt": 0, "completion": 0, "total": 0}


def test_guion_agotado_a_mitad_de_intento_conserva_traza_parcial(tmp_path: Path) -> None:
    scripts = {
        "turns": {
            "tc-demo-clima-01": [
                {"content": None, "tool_calls": [{"name": "consultar_clima", "arguments": {"ciudad": "Madrid"}}]}
            ]
        }
    }
    run, out = _correr(tmp_path, scripts)
    intento = _leer_jsonl(out / "attempts.jsonl")[0]
    assert run["estado"] == "completa"
    assert intento["estado"] == "error_proveedor"
    assert intento["error"]["codigo"] == "guion_agotado"
    assert intento["pass"] is False
    assert intento["pasos"] == 1
    assert intento["tokens"]["prompt"] > 0
    assert intento["costo_usd"] == 0.0
    assert intento["latencia_ms"] == 0.0

    trace = _leer_jsonl(out / "traces.jsonl")[0]
    assert trace["trace_id"] == intento["trace_id"]
    assert trace["n_requests"] == 1
    assert trace["pasos"][0]["respuesta"]["tool_calls"][0]["name"] == "consultar_clima"
    assert trace["pasos"][0]["raw"]["fake"] is True


def test_presupuesto_cero_marca_incompleta_y_escribe_artefactos(tmp_path: Path) -> None:
    scripts = {"turns": {"tc-demo-clima-01": [{"content": "no", "tool_calls": []}]}}
    run, out = _correr(tmp_path, scripts, n=2, ks=[1, 2], budget_usd=0.0, max_workers=2)
    assert run["estado"] == "incompleta_por_presupuesto"
    assert "presupuesto" in (run["motivo_cierre"] or "")
    assert "omitidos: 2" in (run["motivo_cierre"] or "")
    assert run["resumen_metricas"]["fake-model"]["general"]["n_intentos"] == 0
    assert run["costo_total_usd"] is None
    assert (out / "run.json").is_file()
    assert (out / "attempts.jsonl").read_text(encoding="utf-8") == ""
    assert (out / "traces.jsonl").read_text(encoding="utf-8") == ""
    assert (out / "report.json").is_file()
    assert (out / "report.md").is_file()


def test_presupuesto_por_modelo_agotado(tmp_path: Path) -> None:
    scripts = {"turns": {"tc-demo-clima-01": [{"content": "no", "tool_calls": []}]}}
    run, _out = _correr(tmp_path, scripts, budget_usd=None, budget_per_model_usd=0.0)
    assert run["estado"] == "incompleta_por_presupuesto"
    assert "modelo 'fake-model'" in (run["motivo_cierre"] or "")


@pytest.mark.parametrize(
    ("overrides", "fragmento"),
    [
        ({"tasks": []}, "Banco de tareas está vacío"),
        ({"models": []}, "al menos un modelo"),
        ({"models": ["a", "a"]}, "duplicados"),
        ({"n": 0}, "n debe ser"),
        ({"n": 1, "ks": [2]}, "k=2"),
        ({"ks": []}, "al menos un valor de k"),
        ({"max_workers": 0}, "max_workers"),
        ({"budget_usd": -1.0}, "budget_usd"),
        ({"judge_mode": "siempre"}, "judge_mode"),
        ({"provider_name": "otro"}, "Proveedor desconocido"),
        ({"fecha": "21/12/2026"}, "Fecha ISO inválida"),
    ],
)
def test_run_corrida_valida_parametros(tmp_path: Path, overrides: dict[str, Any], fragmento: str) -> None:
    scripts = {"turns": {"tc-demo-clima-01": [{"content": "no", "tool_calls": []}]}}
    with pytest.raises(ValueError, match=fragmento):
        _correr(tmp_path, scripts, **overrides)
    assert not (tmp_path / "run").exists()
