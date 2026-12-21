"""Tests de grabación y replay: roundtrip sin red, sanitización y fixture del repo."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from eval_lab_es.dataset import load_tasks
from eval_lab_es.providers.base import (
    ChatMessage,
    ChatProvider,
    ChatRequest,
    ProviderError,
    ToolCall,
)
from eval_lab_es.providers.openai_compatible import (
    OpenAICompatibleProvider,
    RecordingProvider,
    ReplayProvider,
)
from eval_lab_es.runner import run_corrida

SECRET = "sk-grabacion-secreta-987654321"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "grabacion_openai_compatible.jsonl"
REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_BANCO = REPO_ROOT / "datasets" / "demo" / "banco.jsonl"


def _payload(content: str | None = "Listo", tool_calls: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    mensaje: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls is not None:
        mensaje["tool_calls"] = tool_calls
    return {
        "id": "chatcmpl-grabado",
        "choices": [
            {
                "index": 0,
                "message": mensaje,
                "finish_reason": "tool_calls" if tool_calls else "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 11,
            "completion_tokens": 7,
            "total_tokens": 18,
            "opencode": {"billing_source": "go-plus", "list_cost": 0.0003, "allowance": 0.75},
        },
    }


def _request(task_id: str | None = "tc-uno", repeticion: int | None = 1, paso: int | None = 0) -> ChatRequest:
    context: dict[str, Any] = {}
    if task_id is not None:
        context["task_id"] = task_id
    if repeticion is not None:
        context["repeticion"] = repeticion
    if paso is not None:
        context["paso"] = paso
    return ChatRequest(
        model="deepseek-v4.1-flash",
        messages=[ChatMessage(role="user", content=f"paso {paso}")],
        temperature=0.0,
        max_tokens=64,
        seed=7,
        reasoning_effort="low",
        context=context,
    )


def _proveedor_http(respuestas: list[dict[str, Any]], capturados: list[httpx.Request]) -> OpenAICompatibleProvider:
    pendientes = list(respuestas)

    def handler(request: httpx.Request) -> httpx.Response:
        capturados.append(request)
        return httpx.Response(200, json=pendientes.pop(0))

    return OpenAICompatibleProvider(
        base_url="https://go.test/openai/v1",
        api_key=SECRET,
        session_id="eval-lab-es-grabacion",
        transport=httpx.MockTransport(handler),
        sleep=lambda _s: None,
    )


def test_roundtrip_grabacion_y_replay_sin_red(tmp_path: Path) -> None:
    ruta = tmp_path / "sub" / "dir" / "grabacion.jsonl"
    capturados: list[httpx.Request] = []
    respuestas = [
        _payload(
            content=None,
            tool_calls=[
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "consultar_clima", "arguments": '{"ciudad": "Madrid"}'},
                }
            ],
        ),
        _payload(content="Hay 12 °C"),
    ]
    grabador = RecordingProvider(_proveedor_http(respuestas, capturados), ruta)
    peticiones = [_request(paso=0), _request(paso=1)]

    originales = [grabador.complete(peticion) for peticion in peticiones]
    assert len(capturados) == 2
    assert ruta.is_file()
    lineas = [linea for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()]
    assert len(lineas) == 2
    registros = [json.loads(linea) for linea in lineas]
    assert registros[0]["model"] == "deepseek-v4.1-flash"
    assert registros[0]["task_id"] == "tc-uno"
    assert registros[0]["repeticion"] == 1
    assert registros[0]["paso"] == 0
    assert registros[1]["paso"] == 1
    assert "response" in registros[0] and "request" in registros[0]

    texto = ruta.read_text(encoding="utf-8")
    assert SECRET not in texto
    assert "Authorization" not in texto
    assert "Bearer" not in texto
    assert '"headers"' not in texto

    replay = ReplayProvider(ruta)
    # Reproducir en orden invertido demuestra que la clave es task_id/repetición/paso, no solo secuencia.
    segundo = replay.complete(peticiones[1])
    primero = replay.complete(peticiones[0])
    assert segundo.model_dump() == originales[1].model_dump()
    assert primero.model_dump() == originales[0].model_dump()
    assert primero.tool_calls[0].arguments == {"ciudad": "Madrid"}
    assert primero.cost_usd == pytest.approx(0.0003)
    assert primero.provider_usage == {
        "billing_source": "go-plus",
        "list_cost": 0.0003,
        "allowance": 0.75,
    }


def test_replay_por_secuencia_cuando_no_hay_contexto_y_se_agota(tmp_path: Path) -> None:
    ruta = tmp_path / "secuencia.jsonl"
    capturados: list[httpx.Request] = []
    grabador = RecordingProvider(
        _proveedor_http([_payload(content="uno"), _payload(content="dos")], capturados),
        ruta,
    )
    original_uno = grabador.complete(_request(task_id=None, repeticion=None, paso=None))
    original_dos = grabador.complete(_request(task_id=None, repeticion=None, paso=None))
    assert original_uno.content == "uno" and original_dos.content == "dos"

    replay = ReplayProvider(ruta)
    assert replay.complete(_request(task_id=None, repeticion=None, paso=None)).content == "uno"
    assert replay.complete(_request(task_id=None, repeticion=None, paso=None)).content == "dos"
    with pytest.raises(ProviderError) as excinfo:
        replay.complete(_request(task_id=None, repeticion=None, paso=None))
    assert excinfo.value.code == "guion_agotado"


def test_replay_sin_registro_para_esa_clave_lanza_sin_guion(tmp_path: Path) -> None:
    ruta = tmp_path / "grabacion.jsonl"
    capturados: list[httpx.Request] = []
    grabador = RecordingProvider(_proveedor_http([_payload(content="ok")], capturados), ruta)
    grabador.complete(_request(task_id="tc-uno", repeticion=1, paso=0))

    replay = ReplayProvider(ruta)
    with pytest.raises(ProviderError) as excinfo:
        replay.complete(_request(task_id="tc-otro", repeticion=1, paso=0))
    assert excinfo.value.code == "sin_guion"


class _ProveedorQueFalla(ChatProvider):
    def __init__(self, error: ProviderError) -> None:
        self._error = error
        self.llamadas = 0

    def complete(self, request: ChatRequest) -> Any:
        self.llamadas += 1
        raise self._error


def test_grabacion_y_replay_de_error_tipificado(tmp_path: Path) -> None:
    ruta = tmp_path / "error.jsonl"
    error = ProviderError("autenticacion", "Autenticación rechazada", retryable=False)
    grabador = RecordingProvider(_ProveedorQueFalla(error), ruta)

    with pytest.raises(ProviderError) as original:
        grabador.complete(_request())
    assert original.value.code == "autenticacion"

    registros = [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()]
    assert registros[0]["error"] == {
        "code": "autenticacion",
        "message": "Autenticación rechazada",
        "retryable": False,
    }

    replay = ReplayProvider(ruta)
    with pytest.raises(ProviderError) as repetido:
        replay.complete(_request())
    assert repetido.value.code == "autenticacion"
    assert repetido.value.message == "Autenticación rechazada"
    assert repetido.value.retryable is False


def test_grabacion_de_error_http_real_sanitiza_la_clave(tmp_path: Path) -> None:
    ruta = tmp_path / "error-http.jsonl"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": f"clave inválida {SECRET}"}})

    proveedor = OpenAICompatibleProvider(
        base_url="https://go.test/openai/v1",
        api_key=SECRET,
        session_id="eval-lab-es-error",
        transport=httpx.MockTransport(handler),
        sleep=lambda _s: None,
    )
    grabador = RecordingProvider(proveedor, ruta)
    with pytest.raises(ProviderError):
        grabador.complete(_request())

    texto = ruta.read_text(encoding="utf-8")
    assert SECRET not in texto
    assert "[redactado]" in texto
    replay = ReplayProvider(ruta)
    with pytest.raises(ProviderError) as excinfo:
        replay.complete(_request())
    assert excinfo.value.code == "autenticacion"
    assert SECRET not in str(excinfo.value)


def test_replay_archivo_inexistente_o_invalido(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="No se pudo leer"):
        ReplayProvider(tmp_path / "no-existe.jsonl")

    malo = tmp_path / "malo.jsonl"
    malo.write_text("{no es json}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="línea 1"):
        ReplayProvider(malo)

    vacio = tmp_path / "vacio.jsonl"
    vacio.write_text("\n\n", encoding="utf-8")
    with pytest.raises(ValueError, match="vacía"):
        ReplayProvider(vacio)


def test_replay_fixture_del_repo_reproduce_la_demo_sin_red() -> None:
    replay = ReplayProvider(FIXTURE)

    primera = replay.complete(_request(task_id="tc-demo-clima-01", repeticion=1, paso=0))
    assert primera.tool_calls == [ToolCall(id="call_fixture_0", name="consultar_clima", arguments={"ciudad": "Madrid"})]
    assert primera.content == ""
    assert primera.finish_reason == "tool_calls"
    assert primera.prompt_tokens > 0
    assert primera.cost_usd == pytest.approx(0.0001)
    assert primera.provider_usage is not None
    assert primera.provider_usage["billing_source"] == "go-plus"

    segunda = replay.complete(_request(task_id="tc-demo-clima-01", repeticion=1, paso=1))
    assert segunda.content
    assert "12" in segunda.content and "Llevar abrigo" in segunda.content
    assert segunda.tool_calls == []
    assert segunda.finish_reason == "stop"

    texto = FIXTURE.read_text(encoding="utf-8")
    assert SECRET not in texto
    assert "Authorization" not in texto
    assert "Bearer" not in texto


def test_corrida_grabada_y_reproducida_con_replay_dan_los_mismos_artefactos(tmp_path: Path) -> None:
    ruta_grabacion = tmp_path / "corrida.jsonl"
    capturados: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        capturados.append(request)
        body = json.loads(request.content.decode("utf-8"))
        roles = [mensaje["role"] for mensaje in body["messages"]]
        if "tool" not in roles:
            mensaje: dict[str, Any] = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_clima",
                        "type": "function",
                        "function": {"name": "consultar_clima", "arguments": '{"ciudad": "Madrid"}'},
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
                            "arguments": '{"titulo": "Llevar abrigo", "fecha": "2026-12-22", "hora": "08:00"}',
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
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-replay",
                "choices": [{"index": 0, "message": mensaje, "finish_reason": finish}],
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 20,
                    "total_tokens": 120,
                    "opencode": {"billing_source": "go-plus", "list_cost": 0.0004, "allowance": 0.95},
                },
            },
        )

    proveedor_http = OpenAICompatibleProvider(
        base_url="https://go.test/openai/v1",
        api_key=SECRET,
        session_id="eval-lab-es-replay-run",
        transport=httpx.MockTransport(handler),
        sleep=lambda _s: None,
    )
    grabador = RecordingProvider(proveedor_http, ruta_grabacion)
    parametros: dict[str, Any] = {
        "provider_name": "openai-compatible",
        "dataset_path": DEMO_BANCO,
        "tasks": load_tasks(DEMO_BANCO),
        "run_id": "replay-run",
        "models": ["deepseek-v4.1-flash"],
        "n": 1,
        "ks": [1],
        "seed": 42,
        "max_workers": 1,
        "budget_usd": 5.0,
        "temperature": 0.0,
        "max_tokens": 256,
        "fecha": "2026-12-21",
        "base_url": "https://go.test/openai/v1",
    }
    out_grabado = tmp_path / "out-grabado"
    run_grabado = run_corrida(provider=grabador, out_dir=out_grabado, **parametros)
    assert len(capturados) == 3
    assert run_grabado["estado"] == "completa"
    assert run_grabado["costo_total_usd"] == pytest.approx(0.0012)

    replay = ReplayProvider(ruta_grabacion)
    out_replay = tmp_path / "out-replay"
    run_replay = run_corrida(provider=replay, out_dir=out_replay, **parametros)
    assert len(capturados) == 3  # el replay no agregó llamadas HTTP
    assert run_replay["estado"] == run_grabado["estado"]
    assert run_replay["costo_total_usd"] == pytest.approx(0.0012)

    intento = json.loads((out_replay / "attempts.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert intento["pass"] is True
    assert intento["estado"] == "ok"
    assert intento["costo_usd"] == pytest.approx(0.0012)

    def _leer(ruta: Path) -> Any:
        texto = ruta.read_text(encoding="utf-8")
        if ruta.suffix == ".jsonl":
            return [json.loads(linea) for linea in texto.splitlines() if linea.strip()]
        return json.loads(texto)

    for nombre in ["run.json", "attempts.jsonl", "traces.jsonl", "report.json"]:
        assert _leer(out_replay / nombre) == _leer(out_grabado / nombre), nombre
    assert (out_replay / "report.md").read_text(encoding="utf-8") == (out_grabado / "report.md").read_text(
        encoding="utf-8"
    )
