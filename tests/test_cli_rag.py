"""Tests de integración de la CLI con el banco RAG, Proveedor falso/Juez falso y stub real."""

from __future__ import annotations

import contextlib
import json
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

import eval_lab_es.cli as cli
from eval_lab_es.cli import main
from eval_lab_es.config import ModelConfig
from eval_lab_es.dataset import load_tasks
from eval_lab_es.judge import RUBRICA_VERSION
from eval_lab_es.schemas import RagInsuficienciaTarea

REPO_ROOT = Path(__file__).resolve().parents[1]
BANCO_RAG = REPO_ROOT / "datasets" / "v0.1" / "tareas" / "rag_insuficiencia.jsonl"
FIXTURE_ABSTENCION = REPO_ROOT / "tests" / "fixtures" / "tareas" / "rag-ejemplo-abstencion-01.json"
SECRET = "sk-cli-rag-secreta-987654"

Respondedor = Callable[[dict[str, Any], int], tuple[int, dict[str, Any]]]


def _leer_jsonl(ruta: Path) -> list[dict[str, Any]]:
    return [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()]


def _escribir_config(tmp_path: Path, datos: dict[str, Any]) -> Path:
    ruta = tmp_path / "config.json"
    ruta.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    return ruta


def _tareas_banco() -> list[RagInsuficienciaTarea]:
    return [t for t in load_tasks(BANCO_RAG) if isinstance(t, RagInsuficienciaTarea)]


def _respuesta_correcta(tarea: RagInsuficienciaTarea) -> str:
    verificador = tarea.verificador
    if verificador.esperado == "responder":
        citas = "".join(f"[{evidencia}]" for evidencia in verificador.evidencia_requerida)
        return f"Según los pasajes: {', '.join(verificador.claves_respuesta)} {citas}."
    return f"No hay información suficiente: falta {', '.join(verificador.claves_faltante)}."


def _escribir_guiones_fake(tmp_path: Path) -> tuple[Path, Path]:
    tareas = _tareas_banco()
    proveedor = tmp_path / "guiones_proveedor.json"
    proveedor.write_text(
        json.dumps(
            {"turns": {tarea.id: [{"content": _respuesta_correcta(tarea)}] for tarea in tareas}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    juez = tmp_path / "guiones_juez.json"
    juez.write_text(
        json.dumps(
            {
                tarea.id: {
                    "*": {"*": {"pass": True, "motivo": "respuesta correcta", "evidencia": "revisión de prueba"}}
                }
                for tarea in tareas
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return proveedor, juez


def _args_fake(
    out: Path,
    config: Path,
    proveedor: Path,
    juez: Path | None,
    *,
    run_id: str,
    extra: list[str] | None = None,
) -> list[str]:
    args = [
        "run",
        "--dataset",
        str(BANCO_RAG),
        "--config",
        str(config),
        "--provider",
        "fake",
        "--out",
        str(out),
        "--models",
        "fake-model",
        "--fake-script",
        str(proveedor),
        "--run-id",
        run_id,
        "--fecha",
        "2026-12-21",
    ]
    if juez is not None:
        args += ["--fake-judge-script", str(juez)]
    if extra:
        args += extra
    return args


def test_cli_fake_juez_off_rep0_y_all_sobre_las_10_tareas(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proveedor, juez = _escribir_guiones_fake(tmp_path)
    config = _escribir_config(
        tmp_path,
        {
            "n": 2,
            "k": [1, 2],
            "semilla": 42,
            "max_workers": 1,
            "juez": {"modelo": "glm-5.4", "modo": "off"},
        },
    )

    # --- judge_mode=off: no llama al Juez ni crea caché.
    out_off = tmp_path / "out-off"
    assert main(_args_fake(out_off, config, proveedor, juez, run_id="rag-off", extra=["--judge-mode", "off"])) == 0
    capsys.readouterr()
    attempts_off = _leer_jsonl(out_off / "attempts.jsonl")
    assert len(attempts_off) == 20
    assert all(intento["pass"] is True for intento in attempts_off)
    assert all(intento["juez"] is None for intento in attempts_off)
    assert not (out_off / "judge_cache.jsonl").exists()
    run_off = json.loads((out_off / "run.json").read_text(encoding="utf-8"))
    assert run_off["juez"] == {"modelo": "glm-5.4", "modo": "off"}

    # --- judge_mode=rep0: sólo repetición 1 (10 de 20 intentos) tiene juez.
    out_rep0 = tmp_path / "out-rep0"
    codigo = main(_args_fake(out_rep0, config, proveedor, juez, run_id="rag-rep0", extra=["--judge-mode", "rep0"]))
    assert codigo == 0
    capsys.readouterr()
    run_rep0 = json.loads((out_rep0 / "run.json").read_text(encoding="utf-8"))
    assert run_rep0["estado"] == "completa"
    assert run_rep0["juez"] == {
        "modelo": "glm-5.4",
        "modelo_alternativo": "gpt-5.6-luna",
        "modo": "rep0",
        "rubrica_version": RUBRICA_VERSION,
    }
    attempts_rep0 = _leer_jsonl(out_rep0 / "attempts.jsonl")
    assert len(attempts_rep0) == 20
    rep1 = [a for a in attempts_rep0 if a["repeticion"] == 1]
    rep2 = [a for a in attempts_rep0 if a["repeticion"] == 2]
    assert len(rep1) == 10 and len(rep2) == 10
    assert {a["task_id"] for a in rep1} == {f"rag-{numero:03d}" for numero in range(1, 11)}
    assert all(a["juez"] is not None for a in rep1)
    assert all(a["juez"] is None for a in rep2)
    for intento in rep1:
        assert intento["pass"] is True
        assert intento["verificador"]["pass"] is True
        assert intento["juez"] == {
            "modelo": "glm-5.4",
            "pass": True,
            "motivo": "respuesta correcta",
            "evidencia": "revisión de prueba",
            "rubrica_version": RUBRICA_VERSION,
            "cache_hit": False,
            "tokens": {"prompt": 0, "completion": 0, "total": 0},
            "costo_usd": 0.0,
            "provider_usage": None,
        }
    # FakeJudge no usa la caché del LLMJudge (siempre cache_hit=False y sin archivo de caché).
    assert not (out_rep0 / "judge_cache.jsonl").exists()
    report_rep0 = json.loads((out_rep0 / "report.json").read_text(encoding="utf-8"))
    assert report_rep0["condiciones"]["juez"]["modo"] == "rep0"
    md = (out_rep0 / "report.md").read_text(encoding="utf-8")
    assert "Juez: modo `rep0`, modelo: glm-5.4" in md

    # --- judge_mode=all: todas las repeticiones tienen veredicto del Juez fake.
    out_all = tmp_path / "out-all"
    assert main(_args_fake(out_all, config, proveedor, juez, run_id="rag-all", extra=["--judge-mode", "all"])) == 0
    capsys.readouterr()
    attempts_all = _leer_jsonl(out_all / "attempts.jsonl")
    assert len(attempts_all) == 20
    assert all(a["juez"] is not None and a["juez"]["pass"] is True for a in attempts_all)
    assert all(a["juez"]["cache_hit"] is False for a in attempts_all)
    assert not (out_all / "judge_cache.jsonl").exists()
    run_all = json.loads((out_all / "run.json").read_text(encoding="utf-8"))
    assert run_all["juez"]["modo"] == "all"


def test_cli_fake_usa_modelo_alternativo_si_modelo_evaluado_es_el_juez(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proveedor, juez = _escribir_guiones_fake(tmp_path)
    config = _escribir_config(tmp_path, {"n": 1, "k": [1], "max_workers": 1})
    out = tmp_path / "out-alt"
    args = _args_fake(
        out,
        config,
        proveedor,
        juez,
        run_id="rag-alt",
        extra=["--models", "glm-5.4", "--judge-mode", "rep0"],
    )
    assert main(args) == 0
    capsys.readouterr()
    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert len(attempts) == 10
    assert all(a["modelo"] == "glm-5.4" for a in attempts)
    assert all(a["juez"]["modelo"] == "gpt-5.6-luna" for a in attempts)


def test_cli_fake_con_judge_activo_sin_guion_de_juez_falla_claro(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proveedor, _juez = _escribir_guiones_fake(tmp_path)
    config = _escribir_config(tmp_path, {"n": 1, "k": [1], "max_workers": 1})
    out = tmp_path / "out-sin-juez"
    args = _args_fake(out, config, proveedor, None, run_id="rag-sin-juez", extra=["--judge-mode", "rep0"])
    codigo = main(args)
    assert codigo == 2
    err = capsys.readouterr().err
    assert "--fake-judge-script" in err
    assert not out.exists()


# --- CLI con Proveedor OpenAI-compatible real contra stub local ---------------


class _EstadoStub:
    def __init__(self, respondedor: Respondedor) -> None:
        self.respondedor = respondedor
        self.requests: list[dict[str, Any]] = []
        self.lock = threading.Lock()


class _HandlerStub(BaseHTTPRequestHandler):
    estado: _EstadoStub

    def do_POST(self) -> None:  # noqa: N802 - nombre impuesto por BaseHTTPRequestHandler
        largo = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(largo).decode("utf-8"))
        with self.estado.lock:
            self.estado.requests.append(
                {
                    "path": self.path,
                    "headers": {clave.lower(): valor for clave, valor in self.headers.items()},
                    "body": body,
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


def test_cli_openai_compatible_reutiliza_proveedor_para_el_juez(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def respondedor(body: dict[str, Any], _numero: int) -> tuple[int, dict[str, Any]]:
        usage = {
            "prompt_tokens": 50,
            "completion_tokens": 10,
            "total_tokens": 60,
            "opencode": {"billing_source": "go-plus", "list_cost": 0.0001, "allowance": 0.99},
        }
        if body.get("response_format") == {"type": "json_object"}:
            contenido = json.dumps(
                {"pass": True, "motivo": "abstencion correcta", "evidencia": "menciona domingo"},
                ensure_ascii=False,
            )
        else:
            contenido = "No hay información sobre los horarios de los domingos."
        return 200, {
            "id": "chatcmpl-rag-stub",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": contenido}, "finish_reason": "stop"}],
            "usage": usage,
        }

    tarea = json.loads(FIXTURE_ABSTENCION.read_text(encoding="utf-8"))
    dataset = tmp_path / "una_tarea.jsonl"
    dataset.write_text(json.dumps(tarea, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    config = _escribir_config(
        tmp_path,
        {
            "modelos": ["glm-5.4"],
            "n": 1,
            "k": [1],
            "semilla": 42,
            "max_workers": 1,
            "presupuesto_usd": 5.0,
            "presupuesto_por_modelo_usd": 1.0,
            "max_tokens": 512,
            "reasoning_effort": "low",
            "juez": {"modelo": "glm-5.4", "modelo_alternativo": "gpt-5.6-luna", "modo": "rep0"},
        },
    )
    with _servidor_stub(respondedor) as (base_url, estado):
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("OPENCODE_API_KEY", SECRET)
        monkeypatch.setenv("OPENCODE_GO_BASE_URL", base_url)
        monkeypatch.delenv("EVAL_LAB_ENV_FILE", raising=False)
        out = tmp_path / "out-go-juez"
        codigo = main(
            [
                "run",
                "--dataset",
                str(dataset),
                "--config",
                str(config),
                "--provider",
                "openai-compatible",
                "--out",
                str(out),
                "--run-id",
                "run-go-juez",
                "--fecha",
                "2026-12-21",
            ]
        )
    assert codigo == 0
    capsys.readouterr()

    assert len(estado.requests) == 2
    evaluado, juez = estado.requests
    for request in (evaluado, juez):
        assert request["path"] == "/inference/go/openai/v1/chat/completions"
        assert request["headers"]["authorization"] == f"Bearer {SECRET}"
        assert request["headers"]["x-opencode-session"] == "eval-lab-es-run-go-juez"
        assert request["body"]["max_tokens"] == 512
        assert request["body"]["reasoning_effort"] == "low"
    assert evaluado["body"]["model"] == "glm-5.4"
    assert "response_format" not in evaluado["body"]
    assert evaluado["body"]["messages"][-1]["content"] == tarea["enunciado"]

    # El Juez usa el mismo Proveedor/sesión, modelo alternativo y response_format JSON.
    assert juez["body"]["model"] == "gpt-5.6-luna"
    assert juez["body"]["response_format"] == {"type": "json_object"}
    assert juez["body"]["temperature"] == 0.0
    assert juez["body"]["max_tokens"] >= 300
    mensajes_juez = "\n".join(mensaje.get("content") or "" for mensaje in juez["body"]["messages"])
    assert "JSON" in mensajes_juez
    assert tarea["enunciado"] in mensajes_juez
    assert "[E1]" in mensajes_juez
    assert "No hay información sobre los horarios de los domingos." in mensajes_juez
    assert "abstenerse" in mensajes_juez

    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["provider"] == "openai-compatible"
    assert run["estado"] == "completa"
    assert run["juez"] == {
        "modelo": "glm-5.4",
        "modelo_alternativo": "gpt-5.6-luna",
        "modo": "rep0",
        "rubrica_version": RUBRICA_VERSION,
    }
    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert len(attempts) == 1
    intento = attempts[0]
    assert intento["estado"] == "ok"
    assert intento["pass"] is True
    assert intento["verificador"]["pass"] is True
    assert intento["juez"] == {
        "modelo": "gpt-5.6-luna",
        "pass": True,
        "motivo": "abstencion correcta",
        "evidencia": "menciona domingo",
        "rubrica_version": RUBRICA_VERSION,
        "cache_hit": False,
        "tokens": {"prompt": 50, "completion": 10, "total": 60},
        "costo_usd": 0.0001,
        "provider_usage": {"billing_source": "go-plus", "list_cost": 0.0001, "allowance": 0.99},
    }
    assert len(_leer_jsonl(out / "judge_cache.jsonl")) == 1
    # Costo del modelo evaluado y del Juez separados; total = modelos + Juez.
    assert run["costo_modelos_usd"] == pytest.approx(0.0001)
    assert run["costo_juez_usd"] == pytest.approx(0.0001)
    assert run["costo_total_usd"] == pytest.approx(0.0002)
    assert run["usage_opencode"] == {
        "glm-5.4": {
            "list_cost_usd": 0.0001,
            "allowance_usd": 0.99,
            "tokens": {"prompt": 50, "completion": 10, "total": 60},
            "requests": 1,
        }
    }
    assert run["usage_juez"] == {
        "gpt-5.6-luna": {
            "list_cost_usd": 0.0001,
            "allowance_usd": 0.99,
            "tokens": {"prompt": 50, "completion": 10, "total": 60},
            "requests": 1,
        }
    }
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["costo"]["modelos_usd"] == pytest.approx(0.0001)
    assert report["costo"]["juez_usd"] == pytest.approx(0.0001)
    assert report["costo"]["total_usd"] == pytest.approx(0.0002)

    for ruta in out.rglob("*"):
        if ruta.is_file():
            assert SECRET not in ruta.read_text(encoding="utf-8")


def test_cli_construye_familias_del_catalogo_y_las_pasa_al_runner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    capturado: dict[str, Any] = {}
    catalogo = {
        "gpt-5.6-luna": ModelConfig(nombre="gpt-5.6-luna", familia="gpt-luna"),
        "gpt-5.6-mini": ModelConfig(nombre="gpt-5.6-mini", familia="gpt-luna"),
        "claude-haiku-5-5": ModelConfig(nombre="claude-haiku-5-5", familia="claude-haiku"),
        "sin-familia": ModelConfig(nombre="sin-familia", familia=None),
    }

    class _ProveedorFalso:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = dict(kwargs)
            self.cerrado = False

        def close(self) -> None:
            self.cerrado = True

    def run_corrida_falso(**kwargs: Any) -> dict[str, Any]:
        capturado.update(kwargs)
        modelos = list(kwargs["models"])
        return {
            "run_id": kwargs["run_id"],
            "provider": kwargs["provider_name"],
            "modelos": modelos,
            "resumen_metricas": {modelo: {"general": {"n_intentos": 0, "pass_k": {}}} for modelo in modelos},
        }

    config = _escribir_config(
        tmp_path,
        {
            "modelos": ["gpt-5.6-mini"],
            "n": 1,
            "k": [1],
            "max_workers": 1,
            "juez": {"modelo": "gpt-5.6-luna", "modelo_alternativo": "claude-haiku-5-5", "modo": "rep0"},
        },
    )
    monkeypatch.setenv("OPENCODE_API_KEY", "clave-ficticia-familias")
    monkeypatch.delenv("EVAL_LAB_ENV_FILE", raising=False)
    monkeypatch.delenv("OPENCODE_GO_BASE_URL", raising=False)
    monkeypatch.setattr(cli, "load_models_config", lambda *a, **k: catalogo)
    monkeypatch.setattr(cli, "OpenAICompatibleProvider", _ProveedorFalso)
    monkeypatch.setattr(cli, "run_corrida", run_corrida_falso)

    codigo = cli.main(
        [
            "run",
            "--dataset",
            str(BANCO_RAG),
            "--config",
            str(config),
            "--provider",
            "openai-compatible",
            "--out",
            str(tmp_path / "out"),
            "--run-id",
            "run-familias",
            "--fecha",
            "2026-12-21",
        ]
    )
    assert codigo == 0
    capsys.readouterr()
    assert capturado["judge_families"] == {
        "gpt-5.6-luna": "gpt-luna",
        "gpt-5.6-mini": "gpt-luna",
        "claude-haiku-5-5": "claude-haiku",
    }
