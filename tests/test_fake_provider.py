"""Tests del Proveedor falso: guiones deterministas, tokens y errores tipificados."""

import json
from pathlib import Path

import pytest

from eval_lab_es.providers.base import ChatMessage, ChatRequest, ProviderError, ToolSpec
from eval_lab_es.providers.fake import FakeProvider

SCRIPTS = {
    "turns": {
        "tc-uno": [
            {"content": None, "tool_calls": [{"name": "consultar_clima", "arguments": {"ciudad": "Madrid"}}]},
            {"content": "Hace sol", "tool_calls": []},
        ],
        "tc-uso": [
            {
                "content": "ok",
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
                "delay_ms": 12.5,
            }
        ],
        "tc-error": [
            {"error": {"code": "limite_velocidad", "message": "Demasiadas peticiones", "retryable": True}},
        ],
    },
    "por_repeticion": {
        "tc-uno": {
            "2": [{"content": "respuesta repeticion 2"}],
        }
    },
}


def _request(
    task_id: str = "tc-uno",
    repeticion: int = 1,
    paso: int = 0,
    messages: list[ChatMessage] | None = None,
    model: str = "fake-model",
) -> ChatRequest:
    return ChatRequest(
        model=model,
        messages=messages or [ChatMessage(role="user", content="hola")],
        tools=[ToolSpec(name="consultar_clima", description="Clima", parameters={"type": "object"})],
        context={"task_id": task_id, "repeticion": repeticion, "paso": paso},
    )


def test_fake_provider_avanza_turnos_dentro_del_intento() -> None:
    provider = FakeProvider(SCRIPTS)

    primero = provider.complete(_request(paso=0))
    assert primero.content == ""
    assert [tc.name for tc in primero.tool_calls] == ["consultar_clima"]
    assert primero.tool_calls[0].arguments == {"ciudad": "Madrid"}
    assert primero.tool_calls[0].id == "call_0_0"
    assert primero.finish_reason == "tool_calls"
    # Tokens estimados a mano: "hola" (4 chars) -> 4 // 4 + 1 = 2; completion 0 // 4 + 1 tool call = 1.
    assert primero.prompt_tokens == 2
    assert primero.completion_tokens == 1
    assert primero.total_tokens == 3
    assert primero.cost_usd == 0.0
    assert primero.latency_ms == 0.0
    assert primero.provider_usage is None

    segundo = provider.complete(_request(paso=1))
    assert segundo.content == "Hace sol"
    assert segundo.tool_calls == []
    assert segundo.finish_reason == "stop"
    # completion: len("Hace sol") = 8 -> 8 // 4 + 0 = 2; total = 2 + 2.
    assert segundo.prompt_tokens == 2
    assert segundo.completion_tokens == 2
    assert segundo.total_tokens == 4


def test_fake_provider_reinicia_turno_al_empezar_otro_intento() -> None:
    provider = FakeProvider(SCRIPTS)
    provider.complete(_request(paso=0))
    provider.complete(_request(paso=1))

    nuevo_intento = provider.complete(_request(paso=0))
    assert [tc.name for tc in nuevo_intento.tool_calls] == ["consultar_clima"]


def test_fake_provider_por_repeticion_tiene_prioridad_sobre_turns() -> None:
    provider = FakeProvider(SCRIPTS)
    respuesta = provider.complete(_request(repeticion=2, paso=0))
    assert respuesta.content == "respuesta repeticion 2"
    assert respuesta.tool_calls == []

    # La repetición 1 sigue usando "turns".
    otra = provider.complete(_request(repeticion=1, paso=0))
    assert [tc.name for tc in otra.tool_calls] == ["consultar_clima"]


def test_fake_provider_usa_usage_y_delay_del_turno() -> None:
    provider = FakeProvider(SCRIPTS)
    respuesta = provider.complete(_request(task_id="tc-uso"))
    assert respuesta.content == "ok"
    assert respuesta.prompt_tokens == 10
    assert respuesta.completion_tokens == 5
    assert respuesta.total_tokens == 15
    assert respuesta.latency_ms == 12.5
    assert respuesta.finish_reason == "stop"


def test_fake_provider_turno_con_error_lanza_provider_error() -> None:
    provider = FakeProvider(SCRIPTS)
    with pytest.raises(ProviderError) as excinfo:
        provider.complete(_request(task_id="tc-error"))
    assert excinfo.value.code == "limite_velocidad"
    assert excinfo.value.retryable is True
    assert "Demasiadas peticiones" in excinfo.value.message


def test_fake_provider_sin_guion_lanza_provider_error() -> None:
    provider = FakeProvider(SCRIPTS)
    with pytest.raises(ProviderError) as excinfo:
        provider.complete(_request(task_id="tc-desconocido"))
    assert excinfo.value.code == "sin_guion"
    assert "tc-desconocido" in excinfo.value.message


def test_fake_provider_guion_agotado_lanza_provider_error() -> None:
    provider = FakeProvider(SCRIPTS)
    provider.complete(_request(paso=0))
    provider.complete(_request(paso=1))
    with pytest.raises(ProviderError) as excinfo:
        provider.complete(_request(paso=2))
    assert excinfo.value.code == "guion_agotado"


def test_fake_provider_acepta_tool_call_sin_arguments() -> None:
    provider = FakeProvider({"turns": {"tc-sin-args": [{"tool_calls": [{"name": "listar_archivos"}]}]}})
    respuesta = provider.complete(_request(task_id="tc-sin-args"))
    assert respuesta.tool_calls[0].arguments == {}


def test_fake_provider_rechaza_guion_mal_formado() -> None:
    with pytest.raises(ValueError, match="tool_calls"):
        FakeProvider({"turns": {"tc-malo": [{"tool_calls": "no-es-lista"}]}})
    with pytest.raises(ValueError, match="turns"):
        FakeProvider({"turns": []})


def test_fake_provider_es_determinista() -> None:
    primera = FakeProvider(SCRIPTS).complete(_request(paso=0))
    segunda = FakeProvider(SCRIPTS).complete(_request(paso=0))
    assert primera.model_dump() == segunda.model_dump()


def test_fake_provider_carga_desde_archivo(tmp_path: Path) -> None:
    ruta = tmp_path / "guiones.json"
    ruta.write_text(json.dumps(SCRIPTS, ensure_ascii=False), encoding="utf-8")
    provider = FakeProvider.from_file(ruta)
    respuesta = provider.complete(_request(task_id="tc-uso"))
    assert respuesta.content == "ok"


def test_chat_request_serializa_herramientas() -> None:
    req = _request()
    datos = req.model_dump()
    assert datos["tools"][0]["name"] == "consultar_clima"
    assert datos["context"] == {"task_id": "tc-uno", "repeticion": 1, "paso": 0}


def test_chat_request_temperature_y_reasoning_effort_son_opcionales() -> None:
    req = ChatRequest(model="m", messages=[ChatMessage(role="user", content="hola")])
    assert req.temperature is None
    assert req.reasoning_effort is None
    assert req.seed is None

    con_opciones = ChatRequest(
        model="m",
        messages=[ChatMessage(role="user", content="hola")],
        temperature=0.25,
        reasoning_effort="low",
    )
    assert con_opciones.temperature == 0.25
    assert con_opciones.reasoning_effort == "low"
