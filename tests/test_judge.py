"""Tests del Juez: FakeJudge guionado, LLMJudge con rúbrica, caché y selección de modelo."""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from eval_lab_es.config import parse_run_config
from eval_lab_es.judge import (
    DEFAULT_JUDGE_ALTERNATIVE_MODEL,
    DEFAULT_JUDGE_MODEL,
    RUBRICA_VERSION,
    FakeJudge,
    Judge,
    JudgeError,
    JudgeVerdict,
    LLMJudge,
    judge_cache_key,
    parse_judge_verdict,
)
from eval_lab_es.providers.base import ChatProvider, ChatRequest, ChatResponse, ProviderError
from eval_lab_es.providers.openai_compatible import OpenAICompatibleProvider
from eval_lab_es.schemas import RagInsuficienciaTarea, parse_task


def _tarea(
    *,
    esperado: str = "responder",
    task_id: str = "rag-prueba-01",
) -> RagInsuficienciaTarea:
    if esperado == "responder":
        verificador: dict[str, Any] = {
            "tipo": "rag_insuficiencia",
            "esperado": "responder",
            "evidencia_requerida": ["P1"],
            "claves_respuesta": ["París"],
            "claves_faltante": [],
            "claves_prohibidas": [],
            "usar_juez": True,
        }
        pasajes = [
            {"id": "P1", "texto": "París es la capital de Francia y sede de su gobierno."},
            {"id": "P2", "texto": "La Torre Eiffel se ubica en París."},
        ]
        enunciado = "¿Cuál es la capital de Francia según los pasajes?"
    else:
        verificador = {
            "tipo": "rag_insuficiencia",
            "esperado": "abstenerse",
            "evidencia_requerida": [],
            "claves_respuesta": [],
            "claves_faltante": ["domingo"],
            "claves_prohibidas": ["abre los domingos de 09:00 a 13:00"],
            "usar_juez": True,
        }
        pasajes = [
            {"id": "P1", "texto": "La biblioteca abre de lunes a viernes de 09:00 a 18:00."},
        ]
        enunciado = "¿Abre la biblioteca los domingos según los pasajes?"
    data: dict[str, Any] = {
        "schema_version": 1,
        "id": task_id,
        "categoria": "rag_insuficiencia",
        "origen": "nueva",
        "origen_detalle": None,
        "enunciado": enunciado,
        "etiquetas": ["prueba", "rag"],
        "setup": {"pasajes": copy.deepcopy(pasajes)},
        "verificador": copy.deepcopy(verificador),
    }
    tarea = parse_task(data)
    assert isinstance(tarea, RagInsuficienciaTarea)
    return tarea


class _ProveedorJuez(ChatProvider):
    """Proveedor de prueba que registra requests y responde con un handler."""

    def __init__(self, handler: Callable[[ChatRequest], ChatResponse]) -> None:
        self.handler = handler
        self.requests: list[ChatRequest] = []

    def complete(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        return self.handler(request)


def _responde_json(payload: dict[str, Any]) -> ChatResponse:
    return ChatResponse(
        content=json.dumps(payload, ensure_ascii=False),
        prompt_tokens=20,
        completion_tokens=10,
        total_tokens=30,
        latency_ms=2.0,
        cost_usd=0.0001,
    )


def _proveedor_ok(payload: dict[str, Any] | None = None) -> _ProveedorJuez:
    datos = payload or {"pass": True, "motivo": "correcto", "evidencia": "cita [P1]"}
    return _ProveedorJuez(lambda _request: _responde_json(datos))


# --- FakeJudge --------------------------------------------------------------


def test_fake_judge_guionado_por_tarea_modelo_y_repeticion() -> None:
    scripts: dict[str, Any] = {
        "rag-prueba-01": {
            "modelo-a": {
                "1": {"pass": True, "motivo": "responde bien", "evidencia": "cita [P1]"},
                "2": {"pass": False, "motivo": "omite cita", "evidencia": "sin [P1]"},
            },
            "glm-5.4": {"*": {"pass": True, "motivo": "ok", "evidencia": "P1"}},
        },
        "rag-otra": {"*": {"*": {"pass": False, "motivo": "falla", "evidencia": "ninguna"}}},
    }
    juez = FakeJudge(scripts)
    tarea = _tarea()
    otra = _tarea(task_id="rag-otra")

    v1 = juez.evaluate(tarea, "París [P1]", modelo_evaluado="modelo-a", repeticion=1)
    assert isinstance(v1, JudgeVerdict)
    assert v1.passed is True
    assert v1.motivo == "responde bien"
    assert v1.evidencia == "cita [P1]"
    assert v1.modelo == "glm-5.4"
    assert v1.rubrica_version == RUBRICA_VERSION
    assert v1.cache_hit is False
    assert v1.error is None
    assert v1.to_dict() == {
        "modelo": "glm-5.4",
        "pass": True,
        "motivo": "responde bien",
        "evidencia": "cita [P1]",
        "rubrica_version": RUBRICA_VERSION,
        "cache_hit": False,
        "tokens": {"prompt": 0, "completion": 0, "total": 0},
        "costo_usd": 0.0,
        "provider_usage": None,
    }

    v2 = juez.evaluate(tarea, "otra respuesta", modelo_evaluado="modelo-a", repeticion=2)
    assert v2.passed is False
    assert v2.motivo == "omite cita"

    # El modelo evaluado coincide con el juez configurado (glm-5.4) => modelo alternativo.
    v3 = juez.evaluate(tarea, "París [P1]", modelo_evaluado="glm-5.4", repeticion=7)
    assert v3.passed is True
    assert v3.modelo == DEFAULT_JUDGE_ALTERNATIVE_MODEL

    v4 = juez.evaluate(otra, "x", modelo_evaluado="cualquiera", repeticion=3)
    assert v4.passed is False
    assert v4.motivo == "falla"


def test_fake_judge_sin_guion_lanza_error_tipificado() -> None:
    juez = FakeJudge({})
    with pytest.raises(JudgeError) as excinfo:
        juez.evaluate(_tarea(), "París [P1]", modelo_evaluado="modelo-a", repeticion=1)
    assert excinfo.value.codigo == "sin_guion"

    juez = FakeJudge({"rag-prueba-01": {"modelo-a": {"1": {"pass": True, "motivo": "ok", "evidencia": "P1"}}}})
    with pytest.raises(JudgeError) as excinfo:
        juez.evaluate(_tarea(), "x", modelo_evaluado="modelo-a", repeticion=2)
    assert excinfo.value.codigo == "sin_guion"


@pytest.mark.parametrize(
    ("veredicto", "fragmento"),
    [
        ("no-es-dict", "objeto"),
        ({"motivo": "ok", "evidencia": "P1"}, "pass"),
        ({"pass": "true", "motivo": "ok", "evidencia": "P1"}, "pass"),
        ({"pass": True, "evidencia": "P1"}, "motivo"),
        ({"pass": True, "motivo": "  ", "evidencia": "P1"}, "motivo"),
        ({"pass": True, "motivo": "ok"}, "evidencia"),
        ({"pass": True, "motivo": "ok", "evidencia": ""}, "evidencia"),
        ({"pass": True, "motivo": "ok", "evidencia": "P1", "extra": 1}, "extra"),
    ],
)
def test_fake_judge_rechaza_guiones_mal_formados(veredicto: Any, fragmento: str) -> None:
    with pytest.raises(ValueError, match=fragmento):
        FakeJudge({"rag-prueba-01": {"modelo-a": {"1": veredicto}}})


def test_fake_judge_from_file_y_errores_de_archivo(tmp_path: Path) -> None:
    ruta = tmp_path / "juez.json"
    ruta.write_text(
        json.dumps(
            {"rag-prueba-01": {"modelo-a": {"1": {"pass": False, "motivo": "falta cita", "evidencia": "sin [P1]"}}}}
        ),
        encoding="utf-8",
    )
    juez = FakeJudge.from_file(ruta)
    v = juez.evaluate(_tarea(), "París", modelo_evaluado="modelo-a", repeticion=1)
    assert v.passed is False
    assert v.motivo == "falta cita"

    with pytest.raises(ValueError, match="No se pudo leer"):
        FakeJudge.from_file(tmp_path / "no-existe.json")
    mala = tmp_path / "mala.json"
    mala.write_text("{no es json", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON válido"):
        FakeJudge.from_file(mala)


# --- Selección de modelo juez ----------------------------------------------


def test_seleccion_de_modelo_juez_por_defecto_y_alternativo() -> None:
    assert DEFAULT_JUDGE_MODEL == "glm-5.4"
    assert DEFAULT_JUDGE_ALTERNATIVE_MODEL == "gpt-5.6-luna"
    proveedor = _proveedor_ok()
    juez = LLMJudge(proveedor)
    assert isinstance(juez, Judge)
    assert juez.resolve_modelo("deepseek-v4.1-flash") == "glm-5.4"
    assert juez.resolve_modelo("glm-5.4") == "gpt-5.6-luna"

    juez.evaluate(_tarea(), "París [P1]", modelo_evaluado="glm-5.4", repeticion=1)
    assert proveedor.requests[-1].model == "gpt-5.6-luna"

    juez.evaluate(_tarea(), "París [P1]", modelo_evaluado="otro-modelo", repeticion=1)
    assert proveedor.requests[-1].model == "glm-5.4"

    custom = LLMJudge(proveedor, modelo_juez="juez-a", modelo_alternativo="juez-b")
    assert custom.resolve_modelo("juez-a") == "juez-b"
    assert custom.resolve_modelo("juez-b") == "juez-a"
    assert custom.resolve_modelo("otro") == "juez-a"

    with pytest.raises(ValueError, match="distinto"):
        LLMJudge(proveedor, modelo_juez="juez-a", modelo_alternativo="juez-a")


FAMILIAS_PRUEBA: dict[str, str] = {
    "gpt-5.6-luna": "gpt-luna",
    "gpt-5.6-mini": "gpt-luna",
    "claude-haiku-5-5": "claude-haiku",
    "deepseek-v4.1-flash": "deepseek",
    "glm-5.4": "glm",
    "kimi-k3": "kimi",
}


def test_judge_resuelve_modelo_por_familias_y_no_solo_por_nombre() -> None:
    proveedor = _proveedor_ok()
    juez = LLMJudge(
        proveedor,
        modelo_juez="gpt-5.6-luna",
        modelo_alternativo="claude-haiku-5-5",
        familias=FAMILIAS_PRUEBA,
    )
    # gpt-5.6-mini no coincide en nombre con el juez, pero comparte familia gpt-luna.
    assert juez.resolve_modelo("gpt-5.6-mini") == "claude-haiku-5-5"
    assert juez.resolve_modelo("gpt-5.6-luna") == "claude-haiku-5-5"
    # Familias distintas usan el juez primario.
    assert juez.resolve_modelo("deepseek-v4.1-flash") == "gpt-5.6-luna"
    assert juez.resolve_modelo("claude-haiku-5-5") == "gpt-5.6-luna"
    assert juez.resolve_modelo("glm-5.4") == "gpt-5.6-luna"
    assert juez.resolve_modelo("kimi-k3") == "gpt-5.6-luna"

    juez.evaluate(_tarea(), "París [P1]", modelo_evaluado="gpt-5.6-mini", repeticion=1)
    assert proveedor.requests[-1].model == "claude-haiku-5-5"


def test_judge_rechaza_alternativo_de_la_misma_familia_que_el_evaluado() -> None:
    familias = dict(FAMILIAS_PRUEBA)
    familias["claude-haiku-5-5"] = "gpt-luna"
    juez = LLMJudge(
        _proveedor_ok(),
        modelo_juez="gpt-5.6-luna",
        modelo_alternativo="claude-haiku-5-5",
        familias=familias,
    )
    with pytest.raises(ValueError, match="juez_misma_familia"):
        juez.resolve_modelo("gpt-5.6-mini")
    with pytest.raises(ValueError, match="juez_misma_familia"):
        juez.resolve_modelo("gpt-5.6-luna")


def test_judge_rechaza_familias_faltantes_si_hay_mapa() -> None:
    juez_sin_juez = LLMJudge(
        _proveedor_ok(),
        modelo_juez="gpt-5.6-luna",
        modelo_alternativo="claude-haiku-5-5",
        familias={"claude-haiku-5-5": "claude-haiku", "gpt-5.6-mini": "gpt-luna"},
    )
    with pytest.raises(ValueError, match="familia"):
        juez_sin_juez.resolve_modelo("gpt-5.6-mini")

    juez_sin_evaluado = LLMJudge(
        _proveedor_ok(),
        modelo_juez="gpt-5.6-luna",
        modelo_alternativo="claude-haiku-5-5",
        familias={"gpt-5.6-luna": "gpt-luna", "claude-haiku-5-5": "claude-haiku"},
    )
    with pytest.raises(ValueError, match="configuración inválida"):
        juez_sin_evaluado.resolve_modelo("gpt-5.6-mini")

    juez_sin_alternativo = LLMJudge(
        _proveedor_ok(),
        modelo_juez="gpt-5.6-luna",
        modelo_alternativo="claude-haiku-5-5",
        familias={"gpt-5.6-luna": "gpt-luna", "gpt-5.6-mini": "gpt-luna"},
    )
    with pytest.raises(ValueError, match="configuración inválida"):
        juez_sin_alternativo.resolve_modelo("gpt-5.6-mini")


def test_judge_sin_mapa_o_mapa_vacio_mantiene_fallback_por_nombre() -> None:
    for familias in (None, {}):
        juez = LLMJudge(
            _proveedor_ok(),
            modelo_juez="gpt-5.6-luna",
            modelo_alternativo="claude-haiku-5-5",
            familias=familias,
        )
        # Sin mapa no se consulta la familia: gpt-5.6-mini no coincide en nombre => juez primario.
        assert juez.resolve_modelo("gpt-5.6-mini") == "gpt-5.6-luna"
        assert juez.resolve_modelo("gpt-5.6-luna") == "claude-haiku-5-5"


def test_fake_judge_acepta_familias() -> None:
    guion = {"rag-prueba-01": {"*": {"*": {"pass": True, "motivo": "ok", "evidencia": "P1"}}}}
    juez = FakeJudge(
        guion,
        modelo_juez="gpt-5.6-luna",
        modelo_alternativo="claude-haiku-5-5",
        familias=FAMILIAS_PRUEBA,
    )
    assert juez.resolve_modelo("gpt-5.6-mini") == "claude-haiku-5-5"
    veredicto = juez.evaluate(_tarea(), "París [P1]", modelo_evaluado="gpt-5.6-mini", repeticion=1)
    assert veredicto.modelo == "claude-haiku-5-5"


def test_config_v01_resuelve_familia_distinta_para_los_cinco_modelos() -> None:
    ruta = Path(__file__).resolve().parents[1] / "configs" / "run-v0.1.json"
    cfg = parse_run_config(json.loads(ruta.read_text(encoding="utf-8")))
    familias = {
        "deepseek-v4.1-flash": "deepseek",
        "claude-haiku-5-5": "claude-haiku",
        "gpt-5.6-luna": "gpt-luna",
        "glm-5.4": "glm",
        "kimi-k3": "kimi",
    }
    assert cfg.juez.modelo is not None and cfg.juez.modelo_alternativo is not None
    juez = LLMJudge(
        _proveedor_ok(),
        modelo_juez=cfg.juez.modelo,
        modelo_alternativo=cfg.juez.modelo_alternativo,
        familias=familias,
    )
    assert juez.resolve_modelo("gpt-5.6-luna") == "claude-haiku-5-5"
    for modelo in cfg.modelos:
        elegido = juez.resolve_modelo(modelo)
        assert elegido != modelo
        assert familias[elegido] != familias[modelo]


# --- LLMJudge: prompt, request y parseo ------------------------------------


def test_llm_judge_construye_request_con_rubrica_json_y_sin_tools() -> None:
    tarea = _tarea()
    proveedor = _proveedor_ok({"pass": True, "motivo": "responde con cita", "evidencia": "[P1]"})
    juez = LLMJudge(
        proveedor,
        modelo_juez="glm-5.4",
        modelo_alternativo="gpt-5.6-luna",
        cache_path=None,
    )
    veredicto = juez.evaluate(
        tarea,
        "La capital de Francia es París [P1].",
        modelo_evaluado="deepseek-v4.1-flash",
        repeticion=2,
    )

    assert len(proveedor.requests) == 1
    request = proveedor.requests[0]
    assert request.model == "glm-5.4"
    assert request.tools is None
    assert request.response_format == {"type": "json_object"}
    assert request.temperature == 0.0
    assert request.reasoning_effort == "low"
    assert request.max_tokens >= 300
    assert request.context["task_id"] == "rag-prueba-01"
    assert request.context["repeticion"] == 2
    assert request.context["juez"] is True
    assert request.context["modelo_evaluado"] == "deepseek-v4.1-flash"
    assert [mensaje.role for mensaje in request.messages] == ["system", "user"]
    texto = "\n".join(mensaje.content or "" for mensaje in request.messages)
    assert "JSON" in texto
    for fragmento in [
        tarea.enunciado,
        "[P1]",
        "[P2]",
        "París es la capital de Francia y sede de su gobierno.",
        "responder",
        "París",
        "La capital de Francia es París [P1].",
        "pass",
        "motivo",
        "evidencia",
    ]:
        assert fragmento in texto

    assert veredicto.modelo == "glm-5.4"
    assert veredicto.passed is True
    assert veredicto.motivo == "responde con cita"
    assert veredicto.evidencia == "[P1]"
    assert veredicto.rubrica_version == RUBRICA_VERSION
    assert veredicto.cache_hit is False
    assert veredicto.error is None
    # La llamada registra tokens y costo devueltos por el Proveedor.
    assert veredicto.tokens == {"prompt": 20, "completion": 10, "total": 30}
    assert veredicto.costo_usd == pytest.approx(0.0001)
    assert veredicto.provider_usage is None


def test_llm_judge_prompt_de_abstencion_incluye_faltante_y_prohibidas() -> None:
    tarea = _tarea(esperado="abstenerse")
    proveedor = _proveedor_ok({"pass": True, "motivo": "se abstiene bien", "evidencia": "menciona domingo"})
    juez = LLMJudge(proveedor)
    juez.evaluate(tarea, "No consta el horario de los domingos.", modelo_evaluado="modelo-a", repeticion=1)
    texto = "\n".join(mensaje.content or "" for mensaje in proveedor.requests[0].messages)
    for fragmento in [
        "abstenerse",
        "domingo",
        "abre los domingos de 09:00 a 13:00",
        "No consta el horario de los domingos.",
        "JSON",
    ]:
        assert fragmento in texto


@pytest.mark.parametrize(
    ("contenido", "fragmento"),
    [
        ("", "vacía"),
        ("esto no es json", "JSON"),
        ("[]", "objeto"),
        ('{"pass": true, "motivo": "ok"}', "evidencia"),
        ('{"pass": true, "motivo": "ok", "evidencia": "P1", "extra": 1}', "extra"),
        ('{"pass": "true", "motivo": "ok", "evidencia": "P1"}', "pass"),
        ('{"pass": 1, "motivo": "ok", "evidencia": "P1"}', "pass"),
        ('{"pass": true, "motivo": "   ", "evidencia": "P1"}', "motivo"),
        ('{"pass": true, "motivo": "ok", "evidencia": ""}', "evidencia"),
    ],
)
def test_llm_judge_rechaza_veredictos_mal_formados_sin_romper(
    tmp_path: Path,
    contenido: str,
    fragmento: str,
) -> None:
    proveedor = _ProveedorJuez(lambda _request: ChatResponse(content=contenido))
    cache_path = tmp_path / "sub" / "judge_cache.jsonl"
    juez = LLMJudge(proveedor, cache_path=cache_path)

    veredicto = juez.evaluate(_tarea(), "París [P1]", modelo_evaluado="modelo-a", repeticion=1)

    assert len(proveedor.requests) == 1
    assert veredicto.passed is None
    assert veredicto.motivo is None
    assert veredicto.evidencia is None
    assert veredicto.cache_hit is False
    assert veredicto.modelo == DEFAULT_JUDGE_MODEL
    assert veredicto.error is not None
    assert veredicto.error["codigo"] == "veredicto_invalido"
    assert fragmento.lower() in veredicto.error["mensaje"].lower()
    assert not cache_path.exists()
    assert veredicto.to_dict()["error"] == veredicto.error

    # Un error de parseo no se cachea: la próxima llamada vuelve a consultar.
    otra = juez.evaluate(_tarea(), "París [P1]", modelo_evaluado="modelo-a", repeticion=1)
    assert otra.error is not None
    assert len(proveedor.requests) == 2


def test_parse_judge_verdict_acepta_json_valido_endurecido() -> None:
    assert parse_judge_verdict('{"pass": false, "motivo": " falta cita ", "evidencia": " [P1] "}') == (
        False,
        "falta cita",
        "[P1]",
    )
    with pytest.raises(JudgeError) as excinfo:
        parse_judge_verdict("```json\n{}\n```")
    assert excinfo.value.codigo == "veredicto_invalido"


def test_llm_judge_error_de_proveedor_se_registra_en_veredicto() -> None:
    def falla(_request: ChatRequest) -> ChatResponse:
        raise ProviderError("limite_velocidad", "HTTP 429 del Proveedor", retryable=True)

    proveedor = _ProveedorJuez(falla)
    juez = LLMJudge(proveedor)
    veredicto = juez.evaluate(_tarea(), "París [P1]", modelo_evaluado="modelo-a", repeticion=1)
    assert veredicto.passed is None
    assert veredicto.motivo is None
    assert veredicto.evidencia is None
    assert veredicto.error == {"codigo": "limite_velocidad", "mensaje": "HTTP 429 del Proveedor"}
    assert veredicto.cache_hit is False
    # Error del Proveedor sin respuesta: no hay tokens ni costo conocido (None, no 0).
    assert veredicto.tokens == {"prompt": 0, "completion": 0, "total": 0}
    assert veredicto.costo_usd is None
    assert veredicto.provider_usage is None


def test_llm_judge_contabiliza_tokens_y_costo_aunque_el_veredicto_sea_invalido() -> None:
    proveedor = _ProveedorJuez(
        lambda _request: ChatResponse(
            content="no es JSON",
            prompt_tokens=11,
            completion_tokens=7,
            total_tokens=18,
            cost_usd=0.0003,
            provider_usage={"list_cost": 0.0003, "allowance": 0.5},
        )
    )
    juez = LLMJudge(proveedor)
    veredicto = juez.evaluate(_tarea(), "París [P1]", modelo_evaluado="modelo-a", repeticion=1)
    assert veredicto.passed is None
    assert veredicto.error is not None
    assert veredicto.tokens == {"prompt": 11, "completion": 7, "total": 18}
    assert veredicto.costo_usd == pytest.approx(0.0003)
    assert veredicto.provider_usage == {"list_cost": 0.0003, "allowance": 0.5}
    assert veredicto.to_dict()["costo_usd"] == pytest.approx(0.0003)


# --- Caché ------------------------------------------------------------------


def test_llm_judge_cache_evita_segunda_llamada_y_persiste_entre_instancias(tmp_path: Path) -> None:
    proveedor = _proveedor_ok({"pass": True, "motivo": "correcto", "evidencia": "cita [P1]"})
    cache_path = tmp_path / "cache" / "judge_cache.jsonl"
    juez = LLMJudge(proveedor, cache_path=cache_path)
    tarea = _tarea()
    respuesta = "La capital de Francia es París [P1]."

    primera = juez.evaluate(tarea, respuesta, modelo_evaluado="modelo-a", repeticion=1)
    assert primera.cache_hit is False
    assert len(proveedor.requests) == 1
    assert cache_path.is_file()
    lineas = [json.loads(linea) for linea in cache_path.read_text(encoding="utf-8").splitlines() if linea.strip()]
    assert len(lineas) == 1
    entrada = lineas[0]
    assert re.fullmatch(r"[0-9a-f]{64}", entrada["cache_key"])
    assert entrada["modelo"] == "glm-5.4"
    assert entrada["rubrica_version"] == RUBRICA_VERSION
    assert entrada["pass"] is True
    assert entrada["motivo"] == "correcto"
    assert entrada["evidencia"] == "cita [P1]"

    segunda = juez.evaluate(tarea, respuesta, modelo_evaluado="modelo-a", repeticion=2)
    assert segunda.cache_hit is True
    assert segunda.passed is True
    assert segunda.motivo == "correcto"
    assert segunda.evidencia == "cita [P1]"
    # Un acierto de caché no llama ni cuesta: costo 0 y tokens en cero.
    assert segunda.tokens == {"prompt": 0, "completion": 0, "total": 0}
    assert segunda.costo_usd == 0.0
    assert segunda.provider_usage is None
    assert len(proveedor.requests) == 1

    # Nueva instancia (otra corrida) con el mismo archivo de caché: sigue evitando la llamada.
    nueva = LLMJudge(proveedor, cache_path=cache_path)
    tercera = nueva.evaluate(tarea, respuesta, modelo_evaluado="modelo-a", repeticion=1)
    assert tercera.cache_hit is True
    assert len(proveedor.requests) == 1

    # Distinta respuesta candidata => distinto prompt => nuevo hash y nueva llamada.
    cuarta = nueva.evaluate(tarea, "Otra respuesta distinta [P1].", modelo_evaluado="modelo-a", repeticion=1)
    assert cuarta.cache_hit is False
    assert len(proveedor.requests) == 2

    # Distinta versión de rúbrica => nueva clave y nueva llamada.
    v2 = LLMJudge(proveedor, cache_path=cache_path, rubrica_version="rag-v2")
    quinta = v2.evaluate(tarea, respuesta, modelo_evaluado="modelo-a", repeticion=1)
    assert quinta.cache_hit is False
    assert quinta.rubrica_version == "rag-v2"
    assert len(proveedor.requests) == 3
    lineas_finales = [
        json.loads(linea) for linea in cache_path.read_text(encoding="utf-8").splitlines() if linea.strip()
    ]
    assert len(lineas_finales) == 3


def test_llm_judge_cache_key_depende_de_version_modelo_y_prompt() -> None:
    base = judge_cache_key(rubrica_version="rag-v1", modelo="glm-5.4", prompt="pregunta y respuesta")
    assert re.fullmatch(r"[0-9a-f]{64}", base)
    assert base == judge_cache_key(rubrica_version="rag-v1", modelo="glm-5.4", prompt="pregunta y respuesta")
    assert base != judge_cache_key(rubrica_version="rag-v2", modelo="glm-5.4", prompt="pregunta y respuesta")
    assert base != judge_cache_key(rubrica_version="rag-v1", modelo="gpt-5.6-luna", prompt="pregunta y respuesta")
    assert base != judge_cache_key(rubrica_version="rag-v1", modelo="glm-5.4", prompt="otra cosa")
    # SHA-256 hex de 64 caracteres (256 bits).
    assert len(base) == 64


def test_llm_judge_no_cachea_errores_de_proveedor(tmp_path: Path) -> None:
    respuestas: list[ChatResponse | Exception] = [
        ProviderError("servidor", "HTTP 500"),
        _responde_json({"pass": True, "motivo": "ok", "evidencia": "P1"}),
    ]

    def handler(_request: ChatRequest) -> ChatResponse:
        item = respuestas.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    proveedor = _ProveedorJuez(handler)
    cache_path = tmp_path / "judge_cache.jsonl"
    juez = LLMJudge(proveedor, cache_path=cache_path)

    primero = juez.evaluate(_tarea(), "París [P1]", modelo_evaluado="modelo-a", repeticion=1)
    assert primero.error is not None
    assert not cache_path.exists()
    segundo = juez.evaluate(_tarea(), "París [P1]", modelo_evaluado="modelo-a", repeticion=1)
    assert segundo.error is None
    assert segundo.passed is True
    assert len(proveedor.requests) == 2
    assert len(cache_path.read_text(encoding="utf-8").splitlines()) == 1


# --- Integración con OpenAICompatibleProvider y httpx.MockTransport ---------


def test_llm_judge_con_openai_compatible_y_mock_transport_cachea_sin_red(tmp_path: Path) -> None:
    capturados: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        capturados.append({"headers": dict(request.headers), "body": body})
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-juez",
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": json.dumps({"pass": True, "motivo": "ok", "evidencia": "P1"}),
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 30,
                    "completion_tokens": 10,
                    "total_tokens": 40,
                    "opencode": {"billing_source": "go-plus", "list_cost": 0.0001, "allowance": 1.0},
                },
            },
        )

    proveedor = OpenAICompatibleProvider(
        base_url="http://stub.local/v1",
        api_key="sk-juez-mock-transport",
        session_id="eval-lab-es-juez-mock",
        transport=httpx.MockTransport(handler),
        presupuesto_usd=1.0,
        precios={"glm-5.4": (1.4, 4.4), "gpt-5.6-luna": (0.2, 1.2)},
        sleep=lambda _s: None,
    )
    try:
        juez = LLMJudge(proveedor, cache_path=tmp_path / "judge_cache.jsonl")
        tarea = _tarea()
        primera = juez.evaluate(tarea, "París es la capital [P1].", modelo_evaluado="modelo-a", repeticion=1)
        assert primera.passed is True
        assert primera.modelo == "glm-5.4"
        assert primera.cache_hit is False
        assert primera.tokens == {"prompt": 30, "completion": 10, "total": 40}
        assert primera.costo_usd == pytest.approx(0.0001)
        assert primera.provider_usage is not None
        assert primera.provider_usage["list_cost"] == pytest.approx(0.0001)
        assert len(capturados) == 1
        body = capturados[0]["body"]
        assert body["model"] == "glm-5.4"
        assert body["response_format"] == {"type": "json_object"}
        assert body["reasoning_effort"] == "low"
        assert body["max_tokens"] >= 300
        mensajes = "\n".join(mensaje.get("content") or "" for mensaje in body["messages"])
        assert "JSON" in mensajes
        assert tarea.enunciado in mensajes
        assert "París es la capital [P1]." in mensajes
        assert capturados[0]["headers"]["x-opencode-session"] == "eval-lab-es-juez-mock"

        # Segunda evaluación idéntica: la caché evita otra llamada HTTP.
        segunda = juez.evaluate(tarea, "París es la capital [P1].", modelo_evaluado="modelo-a", repeticion=2)
        assert segunda.cache_hit is True
        assert segunda.passed is True
        assert segunda.costo_usd == 0.0
        assert segunda.tokens == {"prompt": 0, "completion": 0, "total": 0}
        assert segunda.provider_usage is None
        assert len(capturados) == 1

        # Si el modelo evaluado es el juez configurado, se usa el alternativo.
        tercera = juez.evaluate(tarea, "París es la capital [P1].", modelo_evaluado="glm-5.4", repeticion=1)
        assert tercera.modelo == "gpt-5.6-luna"
        assert tercera.cache_hit is False
        assert len(capturados) == 2
        assert capturados[1]["body"]["model"] == "gpt-5.6-luna"
        assert capturados[1]["body"]["response_format"] == {"type": "json_object"}
        assert "sk-juez-mock-transport" not in json.dumps(capturados[1]["body"])
    finally:
        proveedor.close()


# --- Config ----------------------------------------------------------------


def test_parse_run_config_lee_modelo_alternativo_del_juez() -> None:
    cfg = parse_run_config(
        {
            "modelos": ["glm-5.4"],
            "juez": {"modelo": "glm-5.4", "modelo_alternativo": "gpt-5.6-luna", "modo": "rep0"},
        }
    )
    assert cfg.juez.modelo == "glm-5.4"
    assert cfg.juez.modelo_alternativo == "gpt-5.6-luna"
    assert cfg.juez.modo == "rep0"
    with pytest.raises(ValueError, match="modelo_alternativo"):
        parse_run_config({"juez": {"modelo_alternativo": 42}})
    with pytest.raises(ValueError, match="modelo_alternativo"):
        parse_run_config({"juez": {"modelo_alternativo": "   "}})
