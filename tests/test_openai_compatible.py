"""Tests del Proveedor OpenAI-compatible contra un transporte HTTP simulado (sin red real)."""

import json
import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from eval_lab_es.dataset import load_tasks
from eval_lab_es.providers.base import (
    ChatMessage,
    ChatRequest,
    ProviderError,
    ToolCall,
    ToolSpec,
)
from eval_lab_es.providers.openai_compatible import USER_AGENT, OpenAICompatibleProvider
from eval_lab_es.runner import run_corrida

SECRET = "sk-prueba-secreta-0123456789"
BASE_URL = "https://go.test/openai/v1"
DEMO_BANCO = Path(__file__).resolve().parents[1] / "datasets" / "demo" / "banco.jsonl"


def _request(**overrides: Any) -> ChatRequest:
    datos: dict[str, Any] = {
        "model": "deepseek-v4.1-flash",
        "messages": [
            ChatMessage(role="system", content="Sos útil"),
            ChatMessage(role="user", content="Consultá el clima"),
            ChatMessage(
                role="assistant",
                content=None,
                tool_calls=[ToolCall(id="call_a", name="consultar_clima", arguments={"ciudad": "Madrid"})],
            ),
            ChatMessage(
                role="tool",
                tool_call_id="call_a",
                name="consultar_clima",
                content='{"temperatura_c": 12}',
            ),
        ],
        "tools": [
            ToolSpec(
                name="consultar_clima",
                description="Consulta el clima",
                parameters={"type": "object", "properties": {"ciudad": {"type": "string"}}},
            )
        ],
        "temperature": 0.0,
        "max_tokens": 256,
        "seed": 42,
        "reasoning_effort": "low",
        "context": {"task_id": "tc-uno", "repeticion": 1, "paso": 0},
    }
    datos.update(overrides)
    return ChatRequest(**datos)


def _respuesta(
    content: str | None = "Listo",
    *,
    tool_calls: list[dict[str, Any]] | None = None,
    usage: dict[str, Any] | None = None,
    finish_reason: str = "stop",
) -> dict[str, Any]:
    mensaje: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls is not None:
        mensaje["tool_calls"] = tool_calls
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "choices": [{"index": 0, "message": mensaje, "finish_reason": finish_reason}],
        "usage": usage
        or {
            "prompt_tokens": 120,
            "completion_tokens": 30,
            "total_tokens": 150,
        },
    }


def _proveedor(handler: Callable[[httpx.Request], httpx.Response], **overrides: Any) -> OpenAICompatibleProvider:
    opciones: dict[str, Any] = {
        "base_url": BASE_URL,
        "api_key": SECRET,
        "session_id": "eval-lab-es-run-1",
        "transport": httpx.MockTransport(handler),
        "retry_backoff_s": 0.0,
        "sleep": lambda _segundos: None,
    }
    opciones.update(overrides)
    return OpenAICompatibleProvider(**opciones)


def test_arma_request_valido_y_parsea_tool_calls_usage_y_list_cost() -> None:
    capturado: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        capturado.append(request)
        return httpx.Response(
            200,
            json=_respuesta(
                content=None,
                finish_reason="tool_calls",
                tool_calls=[
                    {
                        "id": "call_b",
                        "type": "function",
                        "function": {
                            "name": "crear_evento",
                            "arguments": '{"titulo": "Llevar abrigo", "hora": "08:00"}',
                        },
                    }
                ],
                usage={
                    "prompt_tokens": 120,
                    "completion_tokens": 30,
                    "total_tokens": 150,
                    "cost": 0,
                    "opencode": {
                        "billing_source": "go-plus",
                        "list_cost": 0.00042,
                        "allowance": 0.99,
                        "prompt_tokens": 120,
                        "completion_tokens": 30,
                    },
                },
            ),
        )

    proveedor = _proveedor(handler)
    respuesta = proveedor.complete(_request())

    assert len(capturado) == 1
    request = capturado[0]
    assert request.method == "POST"
    assert str(request.url) == f"{BASE_URL}/chat/completions"
    assert request.headers["authorization"] == f"Bearer {SECRET}"
    assert request.headers["content-type"] == "application/json"
    assert request.headers["user-agent"] == USER_AGENT == "eval-lab-es/0.1"
    assert request.headers["x-opencode-session"] == "eval-lab-es-run-1"

    body = json.loads(request.content.decode("utf-8"))
    assert body["model"] == "deepseek-v4.1-flash"
    assert body["max_tokens"] == 256
    assert body["temperature"] == 0.0
    assert body["seed"] == 42
    assert body["reasoning_effort"] == "low"
    assert "response_format" not in body
    assert body["messages"][0] == {"role": "system", "content": "Sos útil"}
    assert body["messages"][1] == {"role": "user", "content": "Consultá el clima"}
    asistente = body["messages"][2]
    assert asistente["role"] == "assistant"
    assert asistente["content"] is None
    assert asistente["tool_calls"][0]["id"] == "call_a"
    assert asistente["tool_calls"][0]["type"] == "function"
    assert asistente["tool_calls"][0]["function"]["name"] == "consultar_clima"
    assert json.loads(asistente["tool_calls"][0]["function"]["arguments"]) == {"ciudad": "Madrid"}
    tool = body["messages"][3]
    assert tool == {
        "role": "tool",
        "tool_call_id": "call_a",
        "content": '{"temperatura_c": 12}',
    }
    assert "name" not in tool
    assert body["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "consultar_clima",
                "description": "Consulta el clima",
                "parameters": {"type": "object", "properties": {"ciudad": {"type": "string"}}},
            },
        }
    ]

    assert respuesta.content == ""
    assert len(respuesta.tool_calls) == 1
    assert respuesta.tool_calls[0] == ToolCall(
        id="call_b", name="crear_evento", arguments={"titulo": "Llevar abrigo", "hora": "08:00"}
    )
    assert respuesta.finish_reason == "tool_calls"
    assert respuesta.prompt_tokens == 120
    assert respuesta.completion_tokens == 30
    assert respuesta.total_tokens == 150
    assert respuesta.cost_usd == pytest.approx(0.00042)
    assert respuesta.provider_usage == {
        "billing_source": "go-plus",
        "list_cost": 0.00042,
        "allowance": 0.99,
        "prompt_tokens": 120,
        "completion_tokens": 30,
    }
    assert respuesta.raw["id"] == "chatcmpl-1"
    assert respuesta.latency_ms >= 0.0


def test_mensaje_tool_con_name_no_incluye_name_en_el_json_enviado() -> None:
    capturado: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        capturado.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json=_respuesta(content="ok"))

    proveedor = _proveedor(handler)
    proveedor.complete(
        _request(
            messages=[
                ChatMessage(role="system", content="Sos útil"),
                ChatMessage(role="user", content="Consultá el clima"),
                ChatMessage(
                    role="assistant",
                    content=None,
                    tool_calls=[ToolCall(id="call_1", name="consultar_clima", arguments={"ciudad": "Madrid"})],
                ),
                ChatMessage(
                    role="tool",
                    tool_call_id="call_1",
                    name="consultar_clima",
                    content='{"temperatura_c": 12}',
                ),
            ]
        )
    )

    assert len(capturado) == 1
    mensajes = capturado[0]["messages"]
    tool = mensajes[3]
    assert tool == {
        "role": "tool",
        "tool_call_id": "call_1",
        "content": '{"temperatura_c": 12}',
    }
    assert "name" not in tool
    # El contrato de assistant con tool_calls conserva function.name.
    asistente = mensajes[2]
    assert asistente["tool_calls"][0]["function"]["name"] == "consultar_clima"
    assert asistente["tool_calls"][0]["id"] == "call_1"


def test_flujo_tool_calling_completo_con_stub_estilo_anthropic_que_rechaza_name(tmp_path: Path) -> None:
    capturados: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        capturados.append(body)
        for indice, mensaje in enumerate(body["messages"]):
            if mensaje["role"] == "tool" and "name" in mensaje:
                return httpx.Response(
                    400,
                    json={
                        "error": {
                            "message": (
                                f"messages[{indice}].name: anthropic-messages cannot preserve "
                                "named conversation participants"
                            )
                        }
                    },
                )
        roles = [mensaje["role"] for mensaje in body["messages"]]
        if "tool" not in roles:
            mensaje_respuesta: dict[str, Any] = {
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
            mensaje_respuesta = {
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
            mensaje_respuesta = {
                "role": "assistant",
                "content": "En Madrid hay 12 °C. Creé el evento «Llevar abrigo» el 2026-12-22 a las 08:00.",
            }
            finish = "stop"
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-anthropic-stub",
                "choices": [{"index": 0, "message": mensaje_respuesta, "finish_reason": finish}],
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 20,
                    "total_tokens": 120,
                    "opencode": {"billing_source": "go-plus", "list_cost": 0.0004, "allowance": 0.95},
                },
            },
        )

    proveedor = OpenAICompatibleProvider(
        base_url="https://go.test/openai/v1",
        api_key="clave-falsa-de-prueba",
        session_id="eval-lab-es-anthropic-stub",
        transport=httpx.MockTransport(handler),
        sleep=lambda _s: None,
    )
    out = tmp_path / "out"
    run = run_corrida(
        provider_name="openai-compatible",
        provider=proveedor,
        dataset_path=DEMO_BANCO,
        tasks=load_tasks(DEMO_BANCO),
        out_dir=out,
        run_id="anthropic-stub",
        models=["claude-haiku-5-5"],
        n=1,
        ks=[1],
        seed=42,
        max_workers=1,
        budget_usd=1.0,
        temperature=0.0,
        max_tokens=512,
        reasoning_effort="low",
        fecha="2026-12-21",
        base_url="https://go.test/openai/v1",
    )

    assert run["estado"] == "completa"
    assert len(capturados) == 3
    intento = json.loads((out / "attempts.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert intento["estado"] == "ok"
    assert intento["pass"] is True
    assert intento["error"] is None
    assert [call["name"] for call in intento["tool_calls"]] == ["consultar_clima", "crear_evento"]

    for body in capturados:
        for mensaje in body["messages"]:
            if mensaje["role"] == "tool":
                assert "name" not in mensaje
                assert mensaje["tool_call_id"]
                assert "content" in mensaje
    tool_calls = [m for m in capturados[2]["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_calls] == ["call_clima", "call_evento"]
    assert json.loads(tool_calls[0]["content"])["temperatura_c"] == 12


def test_omite_campos_opcionales_none_y_envia_response_format() -> None:
    capturado: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        capturado.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json=_respuesta(
                content='{"ok": true}',
                usage={"prompt_tokens": 2000, "completion_tokens": 1000, "total_tokens": 3000},
            ),
        )

    proveedor = _proveedor(handler, precios={"deepseek-v4.1-flash": (0.15, 0.60)})
    respuesta = proveedor.complete(
        _request(
            model="deepseek-v4.1-flash",
            messages=[ChatMessage(role="user", content="Devolvé JSON")],
            tools=None,
            temperature=None,
            reasoning_effort=None,
            seed=None,
            response_format={"type": "json_object"},
            max_tokens=128,
        )
    )

    body = capturado[0]
    assert body["messages"] == [{"role": "user", "content": "Devolvé JSON"}]
    assert body["response_format"] == {"type": "json_object"}
    assert body["max_tokens"] == 128
    for campo in ("temperature", "reasoning_effort", "seed", "tools"):
        assert campo not in body

    assert respuesta.content == '{"ok": true}'
    assert respuesta.tool_calls == []
    assert respuesta.finish_reason == "stop"
    assert respuesta.provider_usage is None
    # 2000 * 0.15 / 1e6 + 1000 * 0.60 / 1e6 = 0.0003 + 0.0006 = 0.0009.
    assert respuesta.cost_usd == pytest.approx(0.0009)


def test_tools_vacio_se_omite_del_body() -> None:
    capturado: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        capturado.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json=_respuesta())

    _proveedor(handler).complete(_request(tools=[]))
    assert "tools" not in capturado[0]


def test_precio_por_tabla_en_dict_y_list_cost_tiene_prioridad() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_respuesta(
                usage={
                    "prompt_tokens": 100,
                    "completion_tokens": 50,
                    "total_tokens": 150,
                    "opencode": {"billing_source": "go-plus", "list_cost": 0.001, "allowance": 1.0},
                }
            ),
        )

    proveedor = _proveedor(
        handler,
        precios={"deepseek-v4.1-flash": {"entrada_por_millon": 100.0, "salida_por_millon": 200.0}},
    )
    respuesta = proveedor.complete(_request())
    assert respuesta.cost_usd == pytest.approx(0.001)
    assert respuesta.provider_usage is not None
    assert respuesta.provider_usage["list_cost"] == 0.001


def test_sin_precio_configurado_ni_list_cost_el_costo_es_none_no_cero() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_respuesta(
                usage={
                    "prompt_tokens": 100,
                    "completion_tokens": 50,
                    "total_tokens": 150,
                    "cost": 0,
                    "opencode": {"billing_source": "go-plus", "allowance": 1.0},
                }
            ),
        )

    proveedor = _proveedor(handler, precios=None)
    respuesta = proveedor.complete(_request())
    assert respuesta.cost_usd is None
    assert respuesta.provider_usage == {"billing_source": "go-plus", "allowance": 1.0}


def test_precio_con_dict_parcial_no_es_invalido_si_ambos_estan() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_respuesta(usage={"prompt_tokens": 1000, "completion_tokens": 500, "total_tokens": 1500}),
        )

    proveedor = _proveedor(
        handler,
        precios={"deepseek-v4.1-flash": {"precio_entrada_por_millon_usd": 1.0, "precio_salida_por_millon_usd": 2.0}},
    )
    # 1000 * 1.0 / 1e6 + 500 * 2.0 / 1e6 = 0.001 + 0.001 = 0.002.
    assert proveedor.complete(_request()).cost_usd == pytest.approx(0.002)


@pytest.mark.parametrize(
    ("status", "codigo", "retryable"),
    [
        (401, "autenticacion", False),
        (403, "autenticacion", False),
        (429, "limite_velocidad", True),
        (500, "servidor", True),
        (503, "servidor", True),
        (400, "peticion_invalida", False),
        (404, "http_error", False),
        (402, "http_error", False),
    ],
)
def test_errores_http_tipificados_y_sin_filtrar_la_clave(
    status: int, codigo: str, retryable: bool, caplog: pytest.LogCaptureFixture
) -> None:
    llamadas = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        llamadas["n"] += 1
        return httpx.Response(status, json={"error": {"message": f"rechazado con clave {SECRET}"}})

    proveedor = _proveedor(handler)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(ProviderError) as excinfo:
            proveedor.complete(_request())

    exc = excinfo.value
    assert exc.code == codigo
    assert exc.retryable is retryable
    assert llamadas["n"] == (2 if retryable else 1)
    assert SECRET not in str(exc)
    assert SECRET not in exc.message
    assert SECRET not in repr(proveedor)
    assert SECRET not in caplog.text
    assert "Bearer" not in str(exc)


def test_respuesta_con_json_roto_es_respuesta_invalida_sin_reintento() -> None:
    llamadas = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        llamadas["n"] += 1
        return httpx.Response(200, text="esto no es json")

    proveedor = _proveedor(handler, max_retries=3)
    with pytest.raises(ProviderError) as excinfo:
        proveedor.complete(_request())
    assert excinfo.value.code == "respuesta_invalida"
    assert excinfo.value.retryable is False
    assert llamadas["n"] == 1


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"choices": []},
        {"choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}]},
    ],
)
def test_respuestas_estructuradas_invalidas(payload: dict[str, Any]) -> None:
    if "choices" in payload and payload["choices"]:
        # Simula tool_calls con argumentos que no son JSON válido.
        payload = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {"id": "call_x", "type": "function", "function": {"name": "x", "arguments": "{roto"}}
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    with pytest.raises(ProviderError) as excinfo:
        _proveedor(handler).complete(_request())
    assert excinfo.value.code == "respuesta_invalida"


def test_tool_call_sin_arguments_usa_objeto_vacio() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_respuesta(
                content=None,
                finish_reason="tool_calls",
                tool_calls=[{"id": "call_z", "type": "function", "function": {"name": "listar_archivos"}}],
            ),
        )

    respuesta = _proveedor(handler).complete(_request())
    assert respuesta.tool_calls == [ToolCall(id="call_z", name="listar_archivos", arguments={})]


def test_timeout_se_tipifica_y_reintenta_solo_hasta_max_retries() -> None:
    llamadas = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        llamadas["n"] += 1
        raise httpx.ReadTimeout("demasiado lento", request=request)

    dormidas: list[float] = []
    proveedor = _proveedor(handler, max_retries=1, retry_backoff_s=0.25, sleep=dormidas.append)
    with pytest.raises(ProviderError) as excinfo:
        proveedor.complete(_request())
    assert excinfo.value.code == "tiempo_agotado"
    assert excinfo.value.retryable is True
    assert llamadas["n"] == 2
    assert dormidas == [0.25]
    assert SECRET not in str(excinfo.value)


def test_reintentos_acotados_con_backoff_exponencial_para_429_y_5xx() -> None:
    llamadas = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        llamadas["n"] += 1
        if llamadas["n"] == 1:
            return httpx.Response(429, json={"error": {"message": "lento"}})
        if llamadas["n"] == 2:
            return httpx.Response(503, text="caído")
        return httpx.Response(200, json=_respuesta(content="al fin"))

    dormidas: list[float] = []
    proveedor = _proveedor(handler, max_retries=2, retry_backoff_s=0.25, sleep=dormidas.append)
    respuesta = proveedor.complete(_request())
    assert respuesta.content == "al fin"
    assert llamadas["n"] == 3
    assert dormidas == [0.25, 0.5]


def test_timeout_luego_exito_y_error_no_retryable_no_reintenta() -> None:
    estado = {"n": 0}

    def handler_timeout(request: httpx.Request) -> httpx.Response:
        estado["n"] += 1
        if estado["n"] == 1:
            raise httpx.ReadTimeout("timeout", request=request)
        return httpx.Response(200, json=_respuesta(content="recuperado"))

    dormidas: list[float] = []
    proveedor = _proveedor(handler_timeout, max_retries=1, retry_backoff_s=0.1, sleep=dormidas.append)
    assert proveedor.complete(_request()).content == "recuperado"
    assert estado["n"] == 2
    assert dormidas == [0.1]

    llamadas = {"n": 0}

    def handler_400(request: httpx.Request) -> httpx.Response:
        llamadas["n"] += 1
        return httpx.Response(400, json={"error": {"message": "falta json"}})

    proveedor2 = _proveedor(handler_400, max_retries=5, sleep=dormidas.append)
    with pytest.raises(ProviderError) as excinfo:
        proveedor2.complete(_request())
    assert excinfo.value.code == "peticion_invalida"
    assert llamadas["n"] == 1
    assert dormidas == [0.1]


def test_error_de_conexion_es_http_error_no_retryable() -> None:
    llamadas = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        llamadas["n"] += 1
        raise httpx.ConnectError("sin ruta", request=request)

    with pytest.raises(ProviderError) as excinfo:
        _proveedor(handler, max_retries=2).complete(_request())
    assert excinfo.value.code == "http_error"
    assert excinfo.value.retryable is False
    assert llamadas["n"] == 1


def test_latencia_se_mide_con_reloj_inyectado_sobre_perf_counter() -> None:
    tiempos = iter([10.0, 10.25])

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_respuesta(content="ok"))

    proveedor = _proveedor(handler, clock=lambda: next(tiempos))
    respuesta = proveedor.complete(_request())
    assert respuesta.latency_ms == pytest.approx(250.0)


def test_presupuesto_global_agotado_detiene_antes_del_siguiente_request() -> None:
    llamadas = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        llamadas["n"] += 1
        return httpx.Response(
            200,
            json=_respuesta(
                usage={
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                    "total_tokens": 15,
                    "opencode": {"billing_source": "go-plus", "list_cost": 0.0006, "allowance": 0.5},
                }
            ),
        )

    proveedor = _proveedor(handler, presupuesto_usd=0.001)
    assert proveedor.complete(_request()).cost_usd == pytest.approx(0.0006)
    assert proveedor.complete(_request()).cost_usd == pytest.approx(0.0006)
    with pytest.raises(ProviderError) as excinfo:
        proveedor.complete(_request())
    assert excinfo.value.code == "presupuesto_agotado"
    assert excinfo.value.retryable is False
    assert llamadas["n"] == 2
    assert "Presupuesto global agotado" in excinfo.value.message


def test_presupuesto_por_modelo_agotado_solo_bloquea_ese_modelo() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_respuesta(
                usage={
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                    "total_tokens": 15,
                    "opencode": {"billing_source": "go-plus", "list_cost": 0.001, "allowance": 0.5},
                }
            ),
        )

    proveedor = _proveedor(handler, presupuesto_usd=None, presupuesto_por_modelo_usd=0.001)
    assert proveedor.complete(_request(model="modelo-a")).cost_usd == pytest.approx(0.001)
    with pytest.raises(ProviderError) as excinfo:
        proveedor.complete(_request(model="modelo-a"))
    assert excinfo.value.code == "presupuesto_agotado"
    assert "modelo-a" in excinfo.value.message
    assert proveedor.complete(_request(model="modelo-b")).cost_usd == pytest.approx(0.001)


def test_presupuesto_cero_bloquea_sin_llamar_al_transporte() -> None:
    llamadas = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        llamadas["n"] += 1
        return httpx.Response(200, json=_respuesta())

    proveedor = _proveedor(handler, presupuesto_usd=0.0)
    with pytest.raises(ProviderError) as excinfo:
        proveedor.complete(_request())
    assert excinfo.value.code == "presupuesto_agotado"
    assert llamadas["n"] == 0


def test_register_cost_acumula_y_none_no_cuenta() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_respuesta())

    proveedor = _proveedor(handler, presupuesto_usd=1.0)
    proveedor.register_cost("modelo-a", None)
    proveedor.register_cost("modelo-a", 0.4)
    proveedor.register_cost("modelo-a", 0.3)
    # 0.7 < 1.0 todavía permite un request; registrar 0.3 más bloquea.
    assert proveedor.complete(_request(model="modelo-a")).content == "Listo"
    proveedor.register_cost("modelo-a", 0.3)
    with pytest.raises(ProviderError) as excinfo:
        proveedor.complete(_request(model="modelo-a"))
    assert excinfo.value.code == "presupuesto_agotado"


def test_resumen_usage_opencode_por_modelo() -> None:
    respuestas = iter(
        [
            {
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "total_tokens": 15,
                "opencode": {"billing_source": "go-plus", "list_cost": 0.0002, "allowance": 1.0},
            },
            {
                "prompt_tokens": 20,
                "completion_tokens": 10,
                "total_tokens": 30,
                "opencode": {"billing_source": "go-plus", "list_cost": 0.0003, "allowance": 0.8},
            },
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_respuesta(usage=next(respuestas)))

    proveedor = _proveedor(handler)
    proveedor.complete(_request(model="modelo-a"))
    proveedor.complete(_request(model="modelo-a"))
    assert proveedor.usage_opencode == {
        "modelo-a": {
            "list_cost_usd": pytest.approx(0.0005),
            "allowance_usd": pytest.approx(0.8),
            "tokens": {"prompt": 30, "completion": 15, "total": 45},
            "requests": 2,
        }
    }


def test_construccion_valida_parametros_y_no_expone_la_clave() -> None:
    with pytest.raises(ProviderError) as excinfo:
        OpenAICompatibleProvider(base_url=BASE_URL, api_key="", session_id="s")
    assert excinfo.value.code == "sin_clave"

    with pytest.raises(ValueError, match="session_id"):
        OpenAICompatibleProvider(base_url=BASE_URL, api_key=SECRET, session_id="")

    with pytest.raises(ValueError, match="max_retries"):
        OpenAICompatibleProvider(base_url=BASE_URL, api_key=SECRET, session_id="s", max_retries=-1)

    with pytest.raises(ValueError, match="timeout_s"):
        OpenAICompatibleProvider(base_url=BASE_URL, api_key=SECRET, session_id="s", timeout_s=0)

    with pytest.raises(ValueError, match="presupuesto_usd"):
        OpenAICompatibleProvider(base_url=BASE_URL, api_key=SECRET, session_id="s", presupuesto_usd=-1.0)

    proveedor = OpenAICompatibleProvider(base_url=BASE_URL + "/", api_key=SECRET, session_id="s")
    assert SECRET not in repr(proveedor)
    assert SECRET not in str(proveedor)
    assert proveedor.base_url == BASE_URL


class _RelojFalso:
    """Reloj monotónico y sleep falsos, thread-safe, para tests de pacing."""

    def __init__(self, inicio: float = 100.0) -> None:
        self.tiempo = inicio
        self.dormidas: list[float] = []
        self._lock = threading.Lock()

    def monotonic(self) -> float:
        with self._lock:
            return self.tiempo

    def sleep(self, segundos: float) -> None:
        with self._lock:
            self.dormidas.append(segundos)
            self.tiempo += segundos


def _handler_ok(llamadas: list[dict[str, Any]] | None = None) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        if llamadas is not None:
            body = json.loads(request.content.decode("utf-8"))
            llamadas.append({"model": body["model"]})
        return httpx.Response(200, json=_respuesta(content="ok"))

    return handler


def test_rate_limit_mismo_modelo_espera_intervalo_entre_requests() -> None:
    reloj = _RelojFalso(inicio=100.0)
    llamadas: list[dict[str, Any]] = []
    proveedor = _proveedor(
        _handler_ok(llamadas),
        monotonic=reloj.monotonic,
        sleep=reloj.sleep,
        rate_limit_rpm_por_modelo={"modelo-a": 600.0},  # 0.1 s por request
    )

    assert proveedor.complete(_request(model="modelo-a")).content == "ok"
    assert reloj.dormidas == []
    assert reloj.tiempo == pytest.approx(100.0)

    assert proveedor.complete(_request(model="modelo-a")).content == "ok"
    assert reloj.dormidas == [pytest.approx(0.1)]
    assert reloj.tiempo == pytest.approx(100.1)

    # Si ya pasó parte del intervalo (por latencia/backoff), solo espera lo restante.
    reloj.tiempo += 0.04
    assert proveedor.complete(_request(model="modelo-a")).content == "ok"
    assert reloj.dormidas == [pytest.approx(0.1), pytest.approx(0.06)]
    assert reloj.tiempo == pytest.approx(100.2)
    assert len(llamadas) == 3


@pytest.mark.parametrize(
    "limites",
    [None, {}, {"modelo-a": 0.0}, {"otro-modelo": 600.0}],
)
def test_rate_limit_sin_limite_no_duerme(limites: dict[str, float] | None) -> None:
    reloj = _RelojFalso(inicio=50.0)
    llamadas: list[dict[str, Any]] = []
    proveedor = _proveedor(
        _handler_ok(llamadas),
        monotonic=reloj.monotonic,
        sleep=reloj.sleep,
        rate_limit_rpm_por_modelo=limites,
    )

    proveedor.complete(_request(model="modelo-a"))
    proveedor.complete(_request(model="modelo-a"))

    assert len(llamadas) == 2
    assert reloj.dormidas == []
    assert reloj.tiempo == pytest.approx(50.0)


def test_rate_limit_hilos_concurrentes_serializan_por_modelo() -> None:
    reloj = _RelojFalso(inicio=100.0)
    llamadas: list[dict[str, Any]] = []
    handler = _handler_ok(llamadas)
    contador_lock = threading.Lock()
    peticiones = {"n": 0}

    def handler_con_conteo(request: httpx.Request) -> httpx.Response:
        with contador_lock:
            peticiones["n"] += 1
        return handler(request)

    proveedor = _proveedor(
        handler_con_conteo,
        monotonic=reloj.monotonic,
        sleep=reloj.sleep,
        rate_limit_rpm_por_modelo={"modelo-a": 600.0},
    )
    barrera = threading.Barrier(3)
    resultados: list[Any] = []
    errores: list[BaseException] = []
    resultados_lock = threading.Lock()

    def tarea() -> None:
        try:
            barrera.wait(timeout=2)
            respuesta = proveedor.complete(_request(model="modelo-a"))
            with resultados_lock:
                resultados.append(respuesta.content)
        except BaseException as exc:  # noqa: BLE001 - se reporta al final del test
            with resultados_lock:
                errores.append(exc)

    hilos = [threading.Thread(target=tarea) for _ in range(3)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join(timeout=5)
        assert not hilo.is_alive()

    assert errores == []
    assert resultados == ["ok", "ok", "ok"]
    assert peticiones["n"] == 3
    # Tres requests al mismo modelo: la 1ª no espera; 2ª y 3ª esperan 0.1 s cada una.
    assert reloj.dormidas == [pytest.approx(0.1), pytest.approx(0.1)]
    assert reloj.tiempo == pytest.approx(100.2)


def test_rate_limit_no_bloquea_a_otros_modelos() -> None:
    durmiendo = threading.Event()
    soltar = threading.Event()
    dormidas: list[float] = []
    llamadas: list[str] = []
    llamadas_lock = threading.Lock()

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        with llamadas_lock:
            llamadas.append(body["model"])
        return httpx.Response(200, json=_respuesta(content="ok"))

    def dormir(segundos: float) -> None:
        dormidas.append(segundos)
        durmiendo.set()
        assert soltar.wait(timeout=2)

    def monotonic() -> float:
        return 50.0

    proveedor = _proveedor(
        handler,
        monotonic=monotonic,
        sleep=dormir,
        rate_limit_rpm_por_modelo={"modelo-a": 600.0},
    )
    # Primer request de modelo-a: sin espera; deja su último inicio en 50.0.
    proveedor.complete(_request(model="modelo-a"))

    # Segundo request de modelo-a queda durmiendo 0.1 s bajo el lock de modelo-a.
    hilo_a = threading.Thread(target=proveedor.complete, args=(_request(model="modelo-a"),))
    hilo_a.start()
    assert durmiendo.wait(timeout=2)

    # Mientras tanto, modelo-b (sin límite) debe poder completar sin quedar bloqueado.
    resultado_b: list[Any] = []

    def correr_b() -> None:
        resultado_b.append(proveedor.complete(_request(model="modelo-b")))

    hilo_b = threading.Thread(target=correr_b)
    hilo_b.start()
    hilo_b.join(timeout=1.0)
    termino_b = not hilo_b.is_alive()

    soltar.set()
    hilo_a.join(timeout=2)
    hilo_b.join(timeout=2)

    assert termino_b is True, "modelo-b quedó bloqueado por el pacing de modelo-a"
    assert not hilo_a.is_alive()
    assert resultado_b and resultado_b[0].content == "ok"
    assert sorted(llamadas) == ["modelo-a", "modelo-a", "modelo-b"]
    assert dormidas == [pytest.approx(0.1)]


def test_rate_limit_se_aplica_tambien_a_reintentos() -> None:
    reloj = _RelojFalso(inicio=10.0)
    llamadas = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        llamadas["n"] += 1
        if llamadas["n"] == 1:
            return httpx.Response(429, json={"error": {"message": "lento"}})
        return httpx.Response(200, json=_respuesta(content="recuperado"))

    proveedor = _proveedor(
        handler,
        max_retries=1,
        retry_backoff_s=0.04,
        monotonic=reloj.monotonic,
        sleep=reloj.sleep,
        rate_limit_rpm_por_modelo={"modelo-a": 600.0},  # 0.1 s de intervalo
    )
    respuesta = proveedor.complete(_request(model="modelo-a"))

    assert respuesta.content == "recuperado"
    assert llamadas["n"] == 2
    # Backoff de 0.04 s y luego pacing del reintento: 0.1 - 0.04 = 0.06 s.
    assert reloj.dormidas == [pytest.approx(0.04), pytest.approx(0.06)]
    assert reloj.tiempo == pytest.approx(10.1)


def test_rate_limit_no_duerme_si_el_presupuesto_ya_esta_agotado() -> None:
    reloj = _RelojFalso(inicio=20.0)
    llamadas: list[dict[str, Any]] = []
    proveedor = _proveedor(
        _handler_ok(llamadas),
        monotonic=reloj.monotonic,
        sleep=reloj.sleep,
        presupuesto_usd=0.0,
        rate_limit_rpm_por_modelo={"modelo-a": 600.0},
    )

    with pytest.raises(ProviderError) as excinfo:
        proveedor.complete(_request(model="modelo-a"))
    assert excinfo.value.code == "presupuesto_agotado"
    assert reloj.dormidas == []
    assert llamadas == []


def test_rate_limit_valida_valores_y_cero_deshabilita() -> None:
    with pytest.raises(ValueError, match="rate_limit_rpm_por_modelo"):
        OpenAICompatibleProvider(
            base_url=BASE_URL,
            api_key=SECRET,
            session_id="s",
            rate_limit_rpm_por_modelo={"modelo-a": -1.0},
        )
    with pytest.raises(ValueError, match="rate_limit_rpm_por_modelo"):
        OpenAICompatibleProvider(
            base_url=BASE_URL,
            api_key=SECRET,
            session_id="s",
            rate_limit_rpm_por_modelo={"": 10.0},
        )
    proveedor = OpenAICompatibleProvider(
        base_url=BASE_URL,
        api_key=SECRET,
        session_id="s",
        rate_limit_rpm_por_modelo={"modelo-a": 0.0, "modelo-b": 30.0},
    )
    assert proveedor.rate_limit_rpm_por_modelo == {"modelo-b": 30.0}
