"""Tests del runner con el Proveedor OpenAI-compatible simulado (sin red real)."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from eval_lab_es.dataset import load_tasks
from eval_lab_es.providers.openai_compatible import OpenAICompatibleProvider
from eval_lab_es.runner import run_corrida

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_BANCO = REPO_ROOT / "datasets" / "demo" / "banco.jsonl"
SECRET = "sk-runner-secreta-555"


def _leer_jsonl(ruta: Path) -> list[dict[str, Any]]:
    return [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()]


def test_runner_openai_compatible_error_de_proveedor_no_rompe_y_registra_usage(
    tmp_path: Path,
) -> None:
    capturados: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        capturados.append({"headers": dict(request.headers), "body": body})
        if body["model"] == "modelo-falla":
            return httpx.Response(401, json={"error": {"message": f"no autorizado {SECRET}"}})
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-ok",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "listo"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                    "total_tokens": 15,
                    "opencode": {"billing_source": "go-plus", "list_cost": 0.0002, "allowance": 2.0},
                },
            },
        )

    proveedor = OpenAICompatibleProvider(
        base_url="http://stub.local/v1",
        api_key=SECRET,
        session_id="eval-lab-es-run-runner",
        transport=httpx.MockTransport(handler),
        presupuesto_usd=1.0,
        presupuesto_por_modelo_usd=0.5,
        precios={"modelo-ok": (0.15, 0.60)},
        sleep=lambda _s: None,
    )
    out = tmp_path / "out"
    run = run_corrida(
        provider_name="openai-compatible",
        provider=proveedor,
        dataset_path=DEMO_BANCO,
        tasks=load_tasks(DEMO_BANCO),
        out_dir=out,
        run_id="run-runner",
        models=["modelo-falla", "modelo-ok"],
        n=1,
        ks=[1],
        seed=42,
        max_workers=1,
        budget_usd=1.0,
        budget_per_model_usd=0.5,
        temperature=0.0,
        max_tokens=256,
        reasoning_effort="low",
        fecha="2026-12-21",
        base_url="http://stub.local/v1",
    )

    assert run["estado"] == "completa"
    assert run["provider"] == "openai-compatible"
    assert run["modelos"] == ["modelo-falla", "modelo-ok"]
    assert run["base_url"] == "http://stub.local/v1"
    assert run["usage_opencode"] == {
        "modelo-ok": {
            "list_cost_usd": 0.0002,
            "allowance_usd": 2.0,
            "tokens": {"prompt": 10, "completion": 5, "total": 15},
            "requests": 1,
        }
    }
    # El intento con 401 no tiene costo_usd, pero el usage real del Proveedor sí:
    # el total usa `usage_opencode` en lugar de devolver None.
    assert run["costo_modelos_usd"] == pytest.approx(0.0002)
    assert run["costo_juez_usd"] == 0.0
    assert run["costo_total_usd"] == pytest.approx(0.0002)
    assert run["costos_por_modelo_usd"] == {"modelo-falla": None, "modelo-ok": pytest.approx(0.0002)}
    assert run["costo_atribuible_intentos_usd"] is None
    # run.json y report.json aplican la misma regla de cobertura de usage.
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["costo"]["modelos_usd"] == pytest.approx(0.0002)
    assert report["costo"]["fuente"] == "usage_opencode+sin_juez"

    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert [a["modelo"] for a in attempts] == ["modelo-falla", "modelo-ok"]
    falla, ok = attempts
    assert falla["estado"] == "error_proveedor"
    assert falla["error"]["codigo"] == "autenticacion"
    assert falla["costo_usd"] is None
    assert SECRET not in falla["error"]["mensaje"]
    assert ok["estado"] == "ok"
    assert ok["pass"] is False
    assert ok["costo_usd"] == 0.0002
    assert ok["provider_usage"][0]["list_cost"] == 0.0002

    assert len(capturados) == 2
    for capturado in capturados:
        assert capturado["headers"]["x-opencode-session"] == "eval-lab-es-run-runner"
        assert capturado["body"]["reasoning_effort"] == "low"
        assert capturado["body"]["max_tokens"] == 256

    traces = _leer_jsonl(out / "traces.jsonl")
    assert traces[0]["n_requests"] == 0
    assert traces[1]["n_requests"] == 1
    assert traces[1]["pasos"][0]["raw"]["id"] == "chatcmpl-ok"

    for ruta in out.rglob("*"):
        if ruta.is_file():
            assert SECRET not in ruta.read_text(encoding="utf-8")
