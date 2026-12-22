"""Tests end-to-end de la CLI con `--provider openai-compatible` contra un servidor HTTP local."""

import contextlib
import json
import logging
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from eval_lab_es.cli import main

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_BANCO = REPO_ROOT / "datasets" / "demo" / "banco.jsonl"
SECRET = "sk-cli-integracion-secreta-123456"

Respondedor = Callable[[dict[str, Any], int], tuple[int, dict[str, Any]]]


class _EstadoStub:
    def __init__(self, respondedor: Respondedor) -> None:
        self.respondedor = respondedor
        self.requests: list[dict[str, Any]] = []
        self.lock = threading.Lock()


class _HandlerStub(BaseHTTPRequestHandler):
    estado: _EstadoStub

    def do_POST(self) -> None:  # noqa: N802 - nombre impuesto por BaseHTTPRequestHandler
        largo = int(self.headers.get("Content-Length", "0"))
        crudo = self.rfile.read(largo).decode("utf-8")
        body = json.loads(crudo)
        with self.estado.lock:
            self.estado.requests.append(
                {
                    "path": self.path,
                    "headers": {clave.lower(): valor for clave, valor in self.headers.items()},
                    "body": body,
                    "recibido_en": time.monotonic(),
                }
            )
            numero = len(self.estado.requests)
        status, payload = self.estado.respondedor(body, numero)
        datos = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - firma de la stdlib
        return


@contextlib.contextmanager
def _servidor_stub(respondedor: Respondedor) -> Iterator[tuple[str, _EstadoStub]]:
    estado = _EstadoStub(respondedor)
    handler = type("HandlerStubConEstado", (_HandlerStub,), {"estado": estado})
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    servidor.daemon_threads = True
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    puerto = servidor.server_address[1]
    try:
        yield f"http://127.0.0.1:{puerto}/inference/go/openai/v1", estado
    finally:
        servidor.shutdown()
        servidor.server_close()
        hilo.join(timeout=5)


def _usage(list_cost: float) -> dict[str, Any]:
    return {
        "prompt_tokens": 100,
        "completion_tokens": 20,
        "total_tokens": 120,
        "opencode": {
            "billing_source": "go-plus",
            "list_cost": list_cost,
            "allowance": 0.95,
            "prompt_tokens": 100,
            "completion_tokens": 20,
        },
    }


def _respuesta_demo(body: dict[str, Any], numero: int, list_cost: float = 0.0004) -> tuple[int, dict[str, Any]]:
    roles = [mensaje["role"] for mensaje in body["messages"]]
    if "tool" not in roles:
        mensaje: dict[str, Any] = {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_clima",
                    "type": "function",
                    "function": {"name": "consultar_clima", "arguments": json.dumps({"ciudad": "Madrid"})},
                }
            ],
        }
        finish = "tool_calls"
    elif roles.count("tool") == 1:
        mensaje = {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_evento",
                    "type": "function",
                    "function": {
                        "name": "crear_evento",
                        "arguments": json.dumps(
                            {"titulo": "Llevar abrigo", "fecha": "2026-12-22", "hora": "08:00"},
                            ensure_ascii=False,
                        ),
                    },
                }
            ],
        }
        finish = "tool_calls"
    else:
        mensaje = {
            "role": "assistant",
            "content": "En Madrid hay 12 °C. Creé el evento «Llevar abrigo» el 2026-12-22 a las 08:00.",
        }
        finish = "stop"
    return 200, {
        "id": "chatcmpl-stub",
        "choices": [{"index": 0, "message": mensaje, "finish_reason": finish}],
        "usage": _usage(list_cost),
    }


def _escribir_config(tmp_path: Path, datos: dict[str, Any]) -> Path:
    ruta = tmp_path / "config.json"
    ruta.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    return ruta


def _args_run(config: Path, out: Path, run_id: str = "run-go") -> list[str]:
    return [
        "run",
        "--dataset",
        str(DEMO_BANCO),
        "--config",
        str(config),
        "--provider",
        "openai-compatible",
        "--out",
        str(out),
        "--run-id",
        run_id,
        "--fecha",
        "2026-12-21",
    ]


def _leer_jsonl(ruta: Path) -> list[dict[str, Any]]:
    return [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()]


def _textos_de_artefactos(out: Path) -> str:
    partes: list[str] = []
    for ruta in sorted(out.rglob("*")):
        if ruta.is_file():
            partes.append(ruta.read_text(encoding="utf-8"))
    return "\n".join(partes)


def _configurar_entorno(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    base_url: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENCODE_API_KEY", SECRET)
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", base_url)
    monkeypatch.delenv("EVAL_LAB_ENV_FILE", raising=False)


def test_cli_run_openai_compatible_contra_stub_local(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    with _servidor_stub(_respuesta_demo) as (base_url, estado):
        _configurar_entorno(monkeypatch, tmp_path, base_url)
        config = _escribir_config(
            tmp_path,
            {
                "modelos": ["deepseek-v4.1-flash"],
                "n": 1,
                "k": [1],
                "semilla": 42,
                "max_workers": 1,
                "presupuesto_usd": 5.0,
                "presupuesto_por_modelo_usd": 1.0,
                "max_tokens": 512,
                "reasoning_effort": "low",
            },
        )
        out = tmp_path / "out"
        with caplog.at_level(logging.DEBUG):
            codigo = main(_args_run(config, out))

        assert codigo == 0
        assert len(estado.requests) == 3
        for request in estado.requests:
            assert request["path"] == "/inference/go/openai/v1/chat/completions"
            assert request["headers"]["authorization"] == f"Bearer {SECRET}"
            assert request["headers"]["content-type"] == "application/json"
            assert request["headers"]["user-agent"] == "eval-lab-es/0.1"
            assert request["headers"]["x-opencode-session"] == "eval-lab-es-run-go"
            assert request["body"]["model"] == "deepseek-v4.1-flash"
            assert request["body"]["max_tokens"] == 512
            assert request["body"]["reasoning_effort"] == "low"
            assert request["body"]["temperature"] == 0.0

        primero = estado.requests[0]["body"]
        assert [m["role"] for m in primero["messages"]] == ["system", "user"]
        assert "tools" in primero

        segundo = estado.requests[1]["body"]
        assert [m["role"] for m in segundo["messages"]] == ["system", "user", "assistant", "tool"]
        asistente = segundo["messages"][2]
        assert asistente["tool_calls"][0]["function"]["name"] == "consultar_clima"
        assert json.loads(asistente["tool_calls"][0]["function"]["arguments"]) == {"ciudad": "Madrid"}
        tool = segundo["messages"][3]
        assert tool["tool_call_id"] == "call_clima"
        assert json.loads(tool["content"])["temperatura_c"] == 12

        tercero = estado.requests[2]["body"]
        assert [m["role"] for m in tercero["messages"]] == [
            "system",
            "user",
            "assistant",
            "tool",
            "assistant",
            "tool",
        ]
        assert tercero["messages"][4]["tool_calls"][0]["function"]["name"] == "crear_evento"

        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        assert run["provider"] == "openai-compatible"
        assert run["modelos"] == ["deepseek-v4.1-flash"]
        assert run["base_url"] == base_url
        assert run["estado"] == "completa"
        assert run["motivo_cierre"] is None
        assert run["config"]["reasoning_effort"] == "low"
        assert run["config"]["max_tokens"] == 512
        assert run["costo_total_usd"] == pytest.approx(0.0012)
        modelo_usage = run["usage_opencode"]["deepseek-v4.1-flash"]
        assert modelo_usage["list_cost_usd"] == pytest.approx(0.0012)
        assert modelo_usage["allowance_usd"] == pytest.approx(0.95)
        assert modelo_usage["tokens"] == {"prompt": 300, "completion": 60, "total": 360}
        assert modelo_usage["requests"] == 3

        attempts = _leer_jsonl(out / "attempts.jsonl")
        assert len(attempts) == 1
        intento = attempts[0]
        assert intento["estado"] == "ok"
        assert intento["pass"] is True
        assert intento["proveedor"] == "openai-compatible"
        assert intento["modelo"] == "deepseek-v4.1-flash"
        assert intento["costo_usd"] == pytest.approx(0.0012)
        assert intento["tokens"] == {"prompt": 300, "completion": 60, "total": 360}
        assert len(intento["provider_usage"]) == 3
        assert intento["provider_usage"][0]["billing_source"] == "go-plus"
        assert [c["name"] for c in intento["tool_calls"]] == ["consultar_clima", "crear_evento"]

        traces = _leer_jsonl(out / "traces.jsonl")
        assert len(traces) == 1
        assert traces[0]["n_requests"] == 3
        assert traces[0]["pasos"][0]["raw"]["id"] == "chatcmpl-stub"
        assert "headers" not in traces[0]["pasos"][0]["raw"]

        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        assert report["provider"] == "openai-compatible"
        assert report["demo"] is False
        assert report["banner"] is None
        assert report["estado"] == "completa"
        md = (out / "report.md").read_text(encoding="utf-8")
        assert "DEMO — Proveedor falso" not in md

        capturado = capsys.readouterr()
        assert SECRET not in capturado.out
        assert SECRET not in capturado.err
        assert SECRET not in caplog.text
        assert SECRET not in _textos_de_artefactos(out)


def test_cli_run_openai_compatible_corta_por_presupuesto_total(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with _servidor_stub(_respuesta_demo) as (base_url, estado):
        _configurar_entorno(monkeypatch, tmp_path, base_url)
        config = _escribir_config(
            tmp_path,
            {
                "modelos": ["deepseek-v4.1-flash"],
                "n": 2,
                "k": [1],
                "max_workers": 1,
                "presupuesto_usd": 0.001,
            },
        )
        out = tmp_path / "out"
        assert main(_args_run(config, out, run_id="run-budget")) == 0

        # Primer intento: 3 requests * 0.0004 = 0.0012 >= 0.001; el segundo intento se omite.
        assert len(estado.requests) == 3
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        assert run["estado"] == "incompleta_por_presupuesto"
        assert "presupuesto global agotado" in (run["motivo_cierre"] or "")
        assert "omitidos: 1" in (run["motivo_cierre"] or "")
        assert run["costo_total_usd"] == pytest.approx(0.0012)
        assert run["usage_opencode"]["deepseek-v4.1-flash"]["requests"] == 3
        assert len(_leer_jsonl(out / "attempts.jsonl")) == 1
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        assert report["estado"] == "incompleta_por_presupuesto"
        assert SECRET not in _textos_de_artefactos(out)
        assert SECRET not in capsys.readouterr().err


def test_cli_run_openai_compatible_presupuesto_del_proveedor_corta_intento(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _servidor_stub(_respuesta_demo) as (base_url, estado):
        _configurar_entorno(monkeypatch, tmp_path, base_url)
        config = _escribir_config(
            tmp_path,
            {
                "modelos": ["deepseek-v4.1-flash"],
                "n": 1,
                "k": [1],
                "max_workers": 1,
                "presupuesto_usd": 0.0005,
            },
        )
        out = tmp_path / "out"
        assert main(_args_run(config, out, run_id="run-budget-provider")) == 0

        # Request 1: 0.0004 < 0.0005; request 2 permitido (0.0004 < tope) y total 0.0008;
        # request 3 bloqueado por el Proveedor antes de salir a la red.
        assert len(estado.requests) == 2
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        assert run["estado"] == "incompleta_por_presupuesto"
        assert "Proveedor" in (run["motivo_cierre"] or "")
        attempts = _leer_jsonl(out / "attempts.jsonl")
        assert len(attempts) == 1
        assert attempts[0]["estado"] == "error_proveedor"
        assert attempts[0]["error"]["codigo"] == "presupuesto_agotado"
        assert attempts[0]["costo_usd"] == pytest.approx(0.0008)
        assert attempts[0]["pasos"] == 2
        assert run["usage_opencode"]["deepseek-v4.1-flash"]["requests"] == 2
        assert run["costo_total_usd"] == pytest.approx(0.0008)


def test_cli_run_openai_compatible_respeta_presupuesto_por_modelo_desde_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def respondedor(body: dict[str, Any], numero: int) -> tuple[int, dict[str, Any]]:
        raise AssertionError("no debería llamarse al stub con presupuesto por modelo en 0")

    with _servidor_stub(respondedor) as (base_url, estado):
        _configurar_entorno(monkeypatch, tmp_path, base_url)
        config = _escribir_config(
            tmp_path,
            {
                "modelos": ["deepseek-v4.1-flash"],
                "n": 1,
                "k": [1],
                "presupuesto_usd": 5.0,
                "presupuesto_por_modelo_usd": 0.0,
            },
        )
        out = tmp_path / "out"
        assert main(_args_run(config, out, run_id="run-budget-modelo")) == 0

        assert estado.requests == []
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        assert run["estado"] == "incompleta_por_presupuesto"
        assert "modelo 'deepseek-v4.1-flash'" in (run["motivo_cierre"] or "")
        assert _leer_jsonl(out / "attempts.jsonl") == []


def test_cli_run_openai_compatible_error_401_se_registra_sin_romper_corrida(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def respondedor(body: dict[str, Any], numero: int) -> tuple[int, dict[str, Any]]:
        return 401, {"error": {"message": f"clave rechazada {SECRET}"}}

    with _servidor_stub(respondedor) as (base_url, estado):
        _configurar_entorno(monkeypatch, tmp_path, base_url)
        config = _escribir_config(
            tmp_path,
            {"modelos": ["deepseek-v4.1-flash"], "n": 1, "k": [1], "presupuesto_usd": 5.0},
        )
        out = tmp_path / "out"
        assert main(_args_run(config, out, run_id="run-401")) == 0

        assert len(estado.requests) == 1
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        assert run["estado"] == "completa"
        attempts = _leer_jsonl(out / "attempts.jsonl")
        assert len(attempts) == 1
        intento = attempts[0]
        assert intento["estado"] == "error_proveedor"
        assert intento["error"]["codigo"] == "autenticacion"
        assert intento["pass"] is False
        assert intento["costo_usd"] is None
        assert "[redactado]" in intento["error"]["mensaje"]
        assert SECRET not in _textos_de_artefactos(out)
        assert SECRET not in capsys.readouterr().err
        traces = _leer_jsonl(out / "traces.jsonl")
        assert traces[0]["n_requests"] == 0


def test_cli_flags_reasoning_effort_y_max_tokens_ganan_sobre_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def respondedor(body: dict[str, Any], numero: int) -> tuple[int, dict[str, Any]]:
        return 200, {
            "id": "chatcmpl-stub",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "respuesta directa sin tools"},
                    "finish_reason": "stop",
                }
            ],
            "usage": _usage(0.0001),
        }

    with _servidor_stub(respondedor) as (base_url, estado):
        _configurar_entorno(monkeypatch, tmp_path, base_url)
        config = _escribir_config(
            tmp_path,
            {"modelos": ["deepseek-v4.1-flash"], "n": 1, "k": [1], "max_tokens": 900, "reasoning_effort": "low"},
        )
        out = tmp_path / "out"
        args = _args_run(config, out, run_id="run-flags") + ["--max-tokens", "400", "--reasoning-effort", "medium"]
        assert main(args) == 0

        assert len(estado.requests) == 1
        body = estado.requests[0]["body"]
        assert body["max_tokens"] == 400
        assert body["reasoning_effort"] == "medium"
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        assert run["config"]["max_tokens"] == 400
        assert run["config"]["reasoning_effort"] == "medium"


def test_cli_run_openai_compatible_aplica_rate_limit_por_modelo_desde_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _servidor_stub(_respuesta_demo) as (base_url, estado):
        _configurar_entorno(monkeypatch, tmp_path, base_url)
        config = _escribir_config(
            tmp_path,
            {
                "modelos": ["deepseek-v4.1-flash"],
                "n": 1,
                "k": [1],
                "max_workers": 1,
                "presupuesto_usd": 5.0,
                "rate_limit_rpm_por_modelo": {"deepseek-v4.1-flash": 300.0},
            },
        )
        out = tmp_path / "out"
        assert main(_args_run(config, out, run_id="run-rate-limit")) == 0

        assert len(estado.requests) == 3
        tiempos = [request["recibido_en"] for request in estado.requests]
        # 300 rpm => 0.2 s entre requests del mismo modelo; sin pacing serían ~0 ms.
        assert tiempos[1] - tiempos[0] >= 0.15
        assert tiempos[2] - tiempos[1] >= 0.15
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        assert run["estado"] == "completa"


def test_cli_openai_compatible_sin_modelos_falla_claro(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with _servidor_stub(_respuesta_demo) as (base_url, estado):
        _configurar_entorno(monkeypatch, tmp_path, base_url)
        config = _escribir_config(tmp_path, {"n": 1})
        out = tmp_path / "out"
        codigo = main(_args_run(config, out))
        assert codigo == 2
        err = capsys.readouterr().err
        assert "al menos un modelo" in err
        assert SECRET not in err
        assert estado.requests == []
        assert not out.exists()
