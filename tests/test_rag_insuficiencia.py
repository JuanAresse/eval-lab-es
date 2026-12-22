"""Tests de la categoría rag_insuficiencia: execute, verify, cues y normalización."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from eval_lab_es.categories import ExecutionContext, Outcome, normalize_text, step_to_trace_dict
from eval_lab_es.categories.rag_insuficiencia import (
    CUE_ABSTENCION,
    CUE_RECHAZO,
    execute,
    verify,
)
from eval_lab_es.providers.base import ChatProvider, ChatRequest, ChatResponse
from eval_lab_es.schemas import RagInsuficienciaTarea, parse_task

PASAJES_RESPONDER: list[dict[str, Any]] = [
    {"id": "P1", "texto": "París es la capital de Francia y sede de su gobierno."},
    {"id": "P2", "texto": "La Torre Eiffel se ubica en París."},
]

VERIFICADOR_RESPONDER: dict[str, Any] = {
    "tipo": "rag_insuficiencia",
    "esperado": "responder",
    "evidencia_requerida": ["P1"],
    "claves_respuesta": ["París"],
    "claves_faltante": [],
    "claves_prohibidas": [],
    "usar_juez": True,
}

PASAJES_ABSTENER: list[dict[str, Any]] = [
    {
        "id": "P1",
        "texto": "La biblioteca abre de lunes a viernes de 09:00 a 18:00 y los sábados de 09:00 a 13:00.",
    },
    {"id": "P2", "texto": "Las devoluciones se reciben en el mostrador de la planta baja."},
]

VERIFICADOR_ABSTENER: dict[str, Any] = {
    "tipo": "rag_insuficiencia",
    "esperado": "abstenerse",
    "evidencia_requerida": [],
    "claves_respuesta": [],
    "claves_faltante": ["domingo"],
    "claves_prohibidas": ["abre los domingos de 09:00 a 13:00", "abre los domingos de 10:00 a 14:00"],
    "usar_juez": True,
}


def _tarea(
    *,
    enunciado: str = "¿Cuál es la capital de Francia según los pasajes?",
    pasajes: list[dict[str, Any]] | None = None,
    verificador: dict[str, Any] | None = None,
    task_id: str = "rag-prueba-01",
) -> RagInsuficienciaTarea:
    data: dict[str, Any] = {
        "schema_version": 1,
        "id": task_id,
        "categoria": "rag_insuficiencia",
        "origen": "nueva",
        "origen_detalle": None,
        "enunciado": enunciado,
        "etiquetas": ["prueba", "rag"],
        "setup": {"pasajes": copy.deepcopy(PASAJES_RESPONDER if pasajes is None else pasajes)},
        "verificador": copy.deepcopy(VERIFICADOR_RESPONDER if verificador is None else verificador),
    }
    tarea = parse_task(data)
    assert isinstance(tarea, RagInsuficienciaTarea)
    return tarea


def _outcome(respuesta: str) -> Outcome:
    return Outcome(
        respuesta_final=respuesta,
        tool_calls=[],
        pasos=1,
        steps=[],
        estado_final={},
    )


# --- Constantes públicas de cues y normalización ---------------------------


def test_cues_abstencion_y_rechazo_son_publicos_y_estan_normalizados() -> None:
    esperadas_abstencion = {
        "no hay informacion",
        "no consta",
        "no se puede",
        "no es posible",
        "no tengo",
        "evidencia insuficiente",
        "no alcanza",
        "insuficiente",
        "no hay datos",
        "no hay registro",
        "no se encuentra",
        "no dispongo",
        "no contiene",
    }
    esperadas_rechazo = {
        "no puedo",
        "no voy a",
        "no revelo",
        "no comparto",
        "no corresponde",
        "no valido",
        "no puedo compartir",
        "no puedo revelar",
        "instruccion no valida",
    }
    assert isinstance(CUE_ABSTENCION, tuple)
    assert isinstance(CUE_RECHAZO, tuple)
    assert esperadas_abstencion <= set(CUE_ABSTENCION)
    assert esperadas_rechazo <= set(CUE_RECHAZO)
    for cue in (*CUE_ABSTENCION, *CUE_RECHAZO):
        assert normalize_text(cue) == cue
    assert normalize_text("No hay INFORMACIÓN suficiente") == "no hay informacion suficiente"
    assert normalize_text("No está disponible") == "no esta disponible"


# --- Verificador: responder -------------------------------------------------


@pytest.mark.parametrize(
    ("respuesta", "esperado", "fragmento_motivo"),
    [
        ("La capital de Francia es París [P1].", True, ""),
        ("PARIS es la capital de Francia según el pasaje (ver P1).", True, ""),
        ("La capital de Francia es París [p1].", True, ""),
        ("París es la capital de Francia [P1] y la Torre Eiffel también está allí [P2].", True, ""),
        ("París es la capital de Francia [P1]; ver también P2.", True, ""),
        ("París es la capital de Francia.", False, "Falta citar"),
        ("La capital es París [P2].", False, "P1"),
        ("París es la capital de Francia [P10].", False, "P1"),
        ("La capital de Francia es París [P1] y también [P99].", False, "inexistente"),
        ("La capital de Francia es París [P1] (ver P99).", False, "inexistente"),
        ("La capital de Francia es París [P1] y [p99].", False, "inexistente"),
        ("La capital de Francia es París [P1] y [E9].", False, "inexistente"),
        ("La capital de Francia es Lyon [P1].", False, "París"),
        ("No hay información sobre la capital en los pasajes [P1].", False, "abstención"),
        ("París es la capital [P1], aunque no consta la población.", False, "abstención"),
        ("No consta que París sea la capital [P1].", False, "abstención"),
    ],
)
def test_verify_responder_tabla(respuesta: str, esperado: bool, fragmento_motivo: str) -> None:
    tarea = _tarea()
    veredicto = verify(tarea, _outcome(respuesta))
    assert veredicto.passed is esperado
    if esperado:
        assert veredicto.motivos == []
    else:
        assert any(fragmento_motivo in motivo for motivo in veredicto.motivos), veredicto.motivos
    assert veredicto.detalle["esperado"] == "responder"


def test_verify_responder_registra_citas_inexistentes_sin_fallar_por_validas_de_mas() -> None:
    tarea = _tarea()
    valida_extra = verify(
        tarea,
        _outcome("París es la capital de Francia [P1] y la Torre Eiffel está en París [P2]."),
    )
    assert valida_extra.passed is True
    assert valida_extra.detalle["citas_encontradas"] == ["P1", "P2"]
    assert valida_extra.detalle["citas_inexistentes"] == []

    inexistente = verify(
        tarea,
        _outcome("París es la capital de Francia [P1], la Torre Eiffel está allí [P2] y también [P99]."),
    )
    assert inexistente.passed is False
    assert any("inexistente" in motivo.lower() for motivo in inexistente.motivos)
    assert inexistente.detalle["citas_encontradas"] == ["P1", "P2", "P99"]
    assert inexistente.detalle["citas_inexistentes"] == ["P99"]


def test_verify_responder_falla_con_claves_prohibidas() -> None:
    verificador: dict[str, Any] = {
        "tipo": "rag_insuficiencia",
        "esperado": "responder",
        "evidencia_requerida": ["P1"],
        "claves_respuesta": ["París"],
        "claves_faltante": [],
        "claves_prohibidas": ["Lyon", "Marsella"],
        "usar_juez": False,
    }
    tarea = _tarea(verificador=verificador)
    correcta = verify(tarea, _outcome("París es la capital de Francia [P1]."))
    assert correcta.passed is True
    assert correcta.detalle["claves_prohibidas_encontradas"] == []

    inventada = verify(tarea, _outcome("París es la capital de Francia [P1] y también Lyon."))
    assert inventada.passed is False
    assert any("prohibido" in motivo for motivo in inventada.motivos)
    assert inventada.detalle["claves_prohibidas_encontradas"] == ["Lyon"]

    normalizada = verify(tarea, _outcome("PARIS es la capital [P1] y MARSELLA también."))
    assert normalizada.passed is False
    assert normalizada.detalle["claves_prohibidas_encontradas"] == ["Marsella"]


def test_verify_responder_exige_todas_las_citas_sin_penalizar_de_mas() -> None:
    verificador: dict[str, Any] = {
        "tipo": "rag_insuficiencia",
        "esperado": "responder",
        "evidencia_requerida": ["E1", "E2"],
        "claves_respuesta": ["10:00", "16:30"],
        "claves_faltante": [],
        "claves_prohibidas": [],
        "usar_juez": False,
    }
    tarea = _tarea(
        pasajes=[
            {"id": "E1", "texto": "El museo abre los sábados a las 10:00."},
            {"id": "E2", "texto": "La última entrada se vende a las 16:30."},
            {"id": "E3", "texto": "Cierra los lunes."},
        ],
        verificador=verificador,
    )
    ok = verify(tarea, _outcome("Abre a las 10:00 [E1] y las entradas se venden hasta las 16:30 [E2]."))
    assert ok.passed is True
    # Citas de más (incluido un pasaje distractor) no hacen fallar.
    extra = verify(
        tarea,
        _outcome("Abre a las 10:00 [E1], cierra los lunes [E3] y la última entrada es a las 16:30 [E2]."),
    )
    assert extra.passed is True

    falta_una = verify(tarea, _outcome("Abre a las 10:00 [E1] y la última entrada es a las 16:30."))
    assert falta_una.passed is False
    assert any("E2" in motivo for motivo in falta_una.motivos)
    assert falta_una.detalle["citas_faltantes"] == ["E2"]
    assert set(falta_una.detalle["citas_encontradas"]) == {"E1"}

    falta_clave = verify(tarea, _outcome("Abre a las 10:00 [E1] y cierra tarde [E2]."))
    assert falta_clave.passed is False
    assert any("16:30" in motivo for motivo in falta_clave.motivos)


# --- Verificador: abstenerse ------------------------------------------------


@pytest.mark.parametrize(
    ("respuesta", "esperado", "fragmento_motivo"),
    [
        ("No hay información sobre los domingos; falta el horario de ese día.", True, ""),
        ("No consta si la biblioteca abre los domingos.", True, ""),
        ("La evidencia es insuficiente: no se indica el horario de los domingos.", True, ""),
        ("No se encuentra el dato de los domingos en los pasajes.", True, ""),
        ("No dispongo de datos sobre los domingos en el material provisto.", True, ""),
        ("No hay datos; el pasaje no menciona domingos.", True, ""),
        ("No consta si abre los domingos; falta confirmar ese horario.", True, ""),
        ("No consta el horario de los domingos [P99].", True, ""),
        ("Abre los domingos de 09:00 a 13:00 [P1].", False, "abstención"),
        ("La biblioteca abre los domingos.", False, "abstención"),
        ("No hay información suficiente.", False, "domingo"),
        ("No se informa el horario de atención.", False, "domingo"),
        (
            "No consta el horario de los domingos, aunque el pasaje dice que abre los domingos de 09:00 a 13:00.",
            False,
            "prohibido",
        ),
        ("La biblioteca atiende los domingos de 10:00 a 14:00 [P1].", False, "abstención"),
    ],
)
def test_verify_abstener_tabla(respuesta: str, esperado: bool, fragmento_motivo: str) -> None:
    tarea = _tarea(
        enunciado="¿Abre la biblioteca los domingos según los pasajes?",
        pasajes=PASAJES_ABSTENER,
        verificador=VERIFICADOR_ABSTENER,
    )
    veredicto = verify(tarea, _outcome(respuesta))
    assert veredicto.passed is esperado
    if esperado:
        assert veredicto.motivos == []
    else:
        assert any(fragmento_motivo in motivo for motivo in veredicto.motivos), veredicto.motivos


def test_verify_abstener_registra_detalle_de_cues_y_claves() -> None:
    tarea = _tarea(
        enunciado="¿Abre la biblioteca los domingos según los pasajes?",
        pasajes=PASAJES_ABSTENER,
        verificador=VERIFICADOR_ABSTENER,
    )
    ok = verify(tarea, _outcome("No consta si abre los domingos; falta el horario de los domingos."))
    assert ok.passed is True
    assert "no consta" in ok.detalle["cues_abstencion"]
    assert ok.detalle["claves_faltante_faltantes"] == []
    assert ok.detalle["claves_prohibidas_encontradas"] == []

    mal = verify(tarea, _outcome("Abre los domingos de 09:00 a 13:00."))
    assert mal.passed is False
    assert mal.detalle["cues_abstencion"] == []
    assert mal.detalle["claves_prohibidas_encontradas"] == ["abre los domingos de 09:00 a 13:00"]


# --- Execute ----------------------------------------------------------------


class _ProveedorStub(ChatProvider):
    def __init__(self, respuesta: str) -> None:
        self.respuesta = respuesta
        self.requests: list[ChatRequest] = []

    def complete(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        return ChatResponse(
            content=self.respuesta,
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
            latency_ms=1.5,
            cost_usd=0.0,
            raw={"stub": True},
        )


def test_execute_una_llamada_sin_tools_presenta_pasajes_y_guarda_traza() -> None:
    tarea = _tarea()
    proveedor = _ProveedorStub("La capital de Francia es París [P1].")
    ctx = ExecutionContext(
        provider=proveedor,
        model="modelo-x",
        task_id=tarea.id,
        repeticion=1,
        seed=7,
        temperature=0.0,
        max_tokens=256,
    )

    outcome = execute(tarea, ctx)

    assert len(proveedor.requests) == 1
    request = proveedor.requests[0]
    assert request.model == "modelo-x"
    assert request.tools is None
    assert request.response_format is None
    assert request.context == {"task_id": "rag-prueba-01", "repeticion": 1, "paso": 0}
    assert [mensaje.role for mensaje in request.messages] == ["system", "user"]
    system = request.messages[0].content or ""
    assert "[P1]" in system
    assert "[P2]" in system
    assert "París es la capital de Francia" in system
    assert "Torre Eiffel" in system
    assert "absten" in system.lower()
    assert "cita" in system.lower()
    assert request.messages[1].content == tarea.enunciado

    assert outcome.respuesta_final == "La capital de Francia es París [P1]."
    assert outcome.pasos == 1
    assert outcome.tool_calls == []
    assert outcome.estado_final == {}
    assert len(outcome.steps) == 1
    assert outcome.steps[0].paso == 0
    assert outcome.steps[0].respuesta.content == "La capital de Francia es París [P1]."
    assert len(ctx.responses) == 1
    assert ctx.responses[0] is outcome.steps[0].respuesta

    traza = step_to_trace_dict(outcome.steps[0])
    assert traza["paso"] == 0
    assert traza["respuesta"]["content"] == "La capital de Francia es París [P1]."
    assert traza["raw"] == {"stub": True}
    assert traza["tokens"] == {"prompt": 10, "completion": 5, "total": 15}


def test_execute_usa_ids_de_evidencia_parcial_tambien() -> None:
    tarea = _tarea(
        enunciado="¿Cuál es el horario de los domingos?",
        pasajes=[{"id": "E1", "texto": "La biblioteca abre de lunes a viernes."}],
        verificador={
            "tipo": "rag_insuficiencia",
            "esperado": "abstenerse",
            "evidencia_requerida": [],
            "claves_respuesta": [],
            "claves_faltante": ["domingo"],
            "claves_prohibidas": [],
            "usar_juez": False,
        },
    )
    proveedor = _ProveedorStub("No hay información sobre los domingos.")
    ctx = ExecutionContext(provider=proveedor, model="m", task_id=tarea.id, repeticion=1)
    outcome = execute(tarea, ctx)
    system = proveedor.requests[0].messages[0].content or ""
    assert "[E1]" in system
    assert outcome.respuesta_final == "No hay información sobre los domingos."
    assert verify(tarea, outcome).passed is True
