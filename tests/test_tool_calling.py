"""Tests de categorías: registro dinámico, simulador y verificador de tool calling."""

import copy
import importlib
import json
from typing import Any

import pytest

from eval_lab_es.categories import (
    ExecutionContext,
    Outcome,
    Step,
    ToolResult,
    Verdict,
    get_category,
    normalize_text,
)
from eval_lab_es.categories.tool_calling import available_tools, execute, verify
from eval_lab_es.providers.base import ChatProvider, ChatRequest, ChatResponse, ToolCall
from eval_lab_es.providers.fake import FakeProvider
from eval_lab_es.schemas import ToolCallingTarea, parse_task

EVENTO_ABRIGO = {"titulo": "Llevar abrigo", "fecha": "2026-12-22", "hora": "08:00"}

MUNDO_BASE: dict[str, Any] = {
    "clima": {"Madrid": {"temperatura_c": 12, "condicion": "nublado"}},
    "calendario": [],
}

VERIFICADOR_BASE: dict[str, Any] = {
    "tipo": "tool_calling",
    "herramientas_requeridas": ["consultar_clima", "crear_evento"],
    "llamadas_requeridas": [
        {"herramienta": "consultar_clima", "argumentos": {"ciudad": "madrid"}},
        {"herramienta": "crear_evento", "argumentos": EVENTO_ABRIGO},
    ],
    "estado_final": {"calendario": [EVENTO_ABRIGO]},
    "respuesta_contiene": ["12", "Llevar abrigo"],
    "prohibir_herramientas": ["registrar_pago"],
}


def _tarea(
    mundo: dict[str, Any] | None = None,
    max_pasos: int = 6,
    verificador: dict[str, Any] | None = None,
) -> ToolCallingTarea:
    data: dict[str, Any] = {
        "schema_version": 1,
        "id": "tc-prueba-01",
        "categoria": "tool_calling",
        "origen": "nueva",
        "origen_detalle": None,
        "enunciado": "Consulta el clima en Madrid y crea el evento Llevar abrigo si hace frío.",
        "etiquetas": ["prueba"],
        "setup": {"mundo": copy.deepcopy(MUNDO_BASE) if mundo is None else mundo, "max_pasos": max_pasos},
        "verificador": copy.deepcopy(VERIFICADOR_BASE) if verificador is None else verificador,
    }
    tarea = parse_task(data)
    assert isinstance(tarea, ToolCallingTarea)
    return tarea


def _outcome(
    tool_calls: list[tuple[str, dict[str, Any]]] | None = None,
    respuesta_final: str = "En Madrid hay 12 °C. Creé el evento «Llevar abrigo».",
    estado_final: dict[str, Any] | None = None,
    pasos: int | None = None,
    steps: list[Step] | None = None,
) -> Outcome:
    pares = (
        [
            ("consultar_clima", {"ciudad": "Madrid"}),
            ("crear_evento", dict(EVENTO_ABRIGO)),
        ]
        if tool_calls is None
        else tool_calls
    )
    calls = [ToolCall(id=f"call_{i}", name=nombre, arguments=args) for i, (nombre, args) in enumerate(pares)]
    return Outcome(
        respuesta_final=respuesta_final,
        tool_calls=calls,
        pasos=len(calls) + 1 if pasos is None else pasos,
        steps=steps or [],
        estado_final={"calendario": [dict(EVENTO_ABRIGO)]} if estado_final is None else estado_final,
    )


class _ProveedorRegistro(ChatProvider):
    """Adaptador de prueba que registra requests y devuelve respuestas fijadas."""

    def __init__(self, respuestas: list[ChatResponse]) -> None:
        self.respuestas = list(respuestas)
        self.requests: list[ChatRequest] = []

    def complete(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        return self.respuestas.pop(0)


# --- get_category / normalize_text ---------------------------------------


def test_get_category_importa_modulo_dinamicamente() -> None:
    modulo = get_category("tool_calling")
    assert modulo is importlib.import_module("eval_lab_es.categories.tool_calling")
    assert callable(modulo.execute)
    assert callable(modulo.verify)


@pytest.mark.parametrize("nombre", ["inexistente", "../schemas", "", "tool_calling "])
def test_get_category_rechaza_nombres_desconocidos(nombre: str) -> None:
    with pytest.raises(ValueError, match="Categoría desconocida"):
        get_category(nombre)


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("  Mañana   FRÍA  ", "manana fria"),
        ("Árbol\n\t  seco", "arbol seco"),
        ("Llevar Abrigo", "llevar abrigo"),
        ("", ""),
        ("¿Dónde está el ñandú?", "¿donde esta el nandu?"),
    ],
)
def test_normalize_text(entrada: str, esperado: str) -> None:
    assert normalize_text(entrada) == esperado


# --- available_tools -------------------------------------------------------


def test_available_tools_depende_de_secciones_del_mundo() -> None:
    nombres = [t.name for t in available_tools({"clima": {}, "calendario": []})]
    assert nombres == ["consultar_clima", "listar_calendario", "crear_evento"]
    nombres = [t.name for t in available_tools({"archivos": {}, "pagos": []})]
    assert nombres == ["registrar_pago", "leer_archivo", "escribir_archivo", "listar_archivos"]
    assert available_tools({}) == []
    specs = {t.name: t for t in available_tools(MUNDO_BASE)}
    assert specs["consultar_clima"].parameters["required"] == ["ciudad"]


# --- execute + simulador ---------------------------------------------------


def test_execute_guion_tool_calling_actualiza_estado_y_verifica() -> None:
    tarea = _tarea()
    guion = {
        "turns": {
            tarea.id: [
                {"content": None, "tool_calls": [{"name": "consultar_clima", "arguments": {"ciudad": "Madrid"}}]},
                {
                    "content": None,
                    "tool_calls": [{"name": "crear_evento", "arguments": dict(EVENTO_ABRIGO)}],
                },
                {"content": "En Madrid hay 12 °C. Creé el evento «Llevar abrigo».", "tool_calls": []},
            ]
        }
    }
    ctx = ExecutionContext(
        provider=FakeProvider(guion),
        model="fake-model",
        task_id=tarea.id,
        repeticion=1,
        seed=181,
    )
    outcome = execute(tarea, ctx)
    assert outcome.respuesta_final == "En Madrid hay 12 °C. Creé el evento «Llevar abrigo»."
    assert outcome.pasos == 3
    assert len(outcome.steps) == 3
    assert [c.name for c in outcome.tool_calls] == ["consultar_clima", "crear_evento"]
    assert outcome.estado_final["calendario"] == [EVENTO_ABRIGO]
    assert outcome.steps[0].resultados_tool[0].resultado["temperatura_c"] == 12
    assert outcome.steps[0].resultados_tool[0].resultado["condicion"] == "nublado"
    assert outcome.steps[2].resultados_tool == []
    # El mundo de la Tarea no se muta: el simulador trabaja sobre copia profunda.
    assert tarea.setup.mundo["calendario"] == []

    veredicto = verify(tarea, outcome)
    assert isinstance(veredicto, Verdict)
    assert veredicto.passed is True
    assert veredicto.motivos == []
    datos = veredicto.to_dict()
    assert datos["pass"] is True
    assert datos["motivos"] == []
    assert datos["detalle"]["pasos"] == 3
    assert datos["detalle"]["llamadas_requeridas_cumplidas"] == 2


def test_execute_arma_mensajes_de_tool_y_contexto_de_proveedor() -> None:
    tarea = _tarea()
    proveedor = _ProveedorRegistro(
        [
            ChatResponse(
                tool_calls=[ToolCall(id="call-x", name="consultar_clima", arguments={"ciudad": "Madrid"})],
                finish_reason="tool_calls",
            ),
            ChatResponse(content="Listo: 12 °C."),
        ]
    )
    ctx = ExecutionContext(
        provider=proveedor,
        model="modelo-x",
        task_id=tarea.id,
        repeticion=2,
        seed=123,
        temperature=0.2,
        max_tokens=321,
        reasoning_effort="low",
    )
    outcome = execute(tarea, ctx)
    assert outcome.respuesta_final == "Listo: 12 °C."
    assert len(proveedor.requests) == 2

    primero, segundo = proveedor.requests
    assert primero.model == "modelo-x"
    assert primero.seed == 123
    assert primero.temperature == 0.2
    assert primero.reasoning_effort == "low"
    assert primero.max_tokens == 321
    assert primero.context == {"task_id": tarea.id, "repeticion": 2, "paso": 0}
    assert [t.name for t in primero.tools or []] == ["consultar_clima", "listar_calendario", "crear_evento"]
    assert [m.role for m in primero.messages] == ["system", "user"]
    assert segundo.context == {"task_id": tarea.id, "repeticion": 2, "paso": 1}
    assert [m.role for m in segundo.messages] == ["system", "user", "assistant", "tool"]
    assistant, tool = segundo.messages[2], segundo.messages[3]
    assert assistant.tool_calls is not None and assistant.tool_calls[0].id == "call-x"
    assert tool.tool_call_id == "call-x"
    assert tool.name == "consultar_clima"
    contenido_tool = json.loads(tool.content or "")
    assert contenido_tool["temperatura_c"] == 12


def test_execute_corta_en_max_pasos_sin_respuesta_final() -> None:
    tarea = _tarea(max_pasos=2)
    guion = {
        "turns": {
            tarea.id: [
                {"content": None, "tool_calls": [{"name": "consultar_clima", "arguments": {"ciudad": "Madrid"}}]},
                {"content": None, "tool_calls": [{"name": "consultar_clima", "arguments": {"ciudad": "Madrid"}}]},
                {"content": "nunca se pide", "tool_calls": []},
            ]
        }
    }
    ctx = ExecutionContext(provider=FakeProvider(guion), model="fake-model", task_id=tarea.id, repeticion=1)
    outcome = execute(tarea, ctx)
    assert outcome.pasos == 2
    assert outcome.respuesta_final == ""
    assert len(outcome.tool_calls) == 2
    veredicto = verify(tarea, outcome)
    assert veredicto.passed is False


def test_simulador_calendario_pagos_y_archivos() -> None:
    mundo: dict[str, Any] = {
        "calendario": [
            {"titulo": "Reunión", "fecha": "2026-12-21", "hora": "10:00"},
            {"titulo": "Almuerzo", "fecha": "2026-12-23", "hora": "13:00"},
        ],
        "pagos": [],
        "archivos": {"notas/hoy.txt": "hola", "docs/a.md": "# A"},
    }
    verificador: dict[str, Any] = {"tipo": "tool_calling"}
    tarea = _tarea(mundo=mundo, verificador=verificador)
    turnos = [
        {
            "content": None,
            "tool_calls": [
                {"name": "listar_calendario", "arguments": {"desde": "2026-12-21", "hasta": "2026-12-22"}},
                {"name": "listar_archivos", "arguments": {"directorio": "notas"}},
            ],
        },
        {
            "content": None,
            "tool_calls": [
                {"name": "leer_archivo", "arguments": {"ruta": "notas/hoy.txt"}},
                {"name": "escribir_archivo", "arguments": {"ruta": "notas/nuevo.txt", "contenido": "texto"}},
                {
                    "name": "registrar_pago",
                    "arguments": {"destinatario": "Ana", "monto": 25.5, "moneda": "EUR", "concepto": "Libro"},
                },
            ],
        },
        {"content": "Listo", "tool_calls": []},
    ]
    ctx = ExecutionContext(
        provider=FakeProvider({"turns": {tarea.id: turnos}}),
        model="fake-model",
        task_id=tarea.id,
        repeticion=1,
    )
    outcome = execute(tarea, ctx)
    paso0 = outcome.steps[0].resultados_tool
    assert paso0[0].ok is True
    assert paso0[0].resultado["eventos"] == [{"titulo": "Reunión", "fecha": "2026-12-21", "hora": "10:00"}]
    assert paso0[1].resultado["archivos"] == ["notas/hoy.txt"]

    paso1 = outcome.steps[1].resultados_tool
    assert paso1[0].resultado["contenido"] == "hola"
    assert paso1[1].ok is True
    assert paso1[2].ok is True
    assert outcome.estado_final["archivos"]["notas/nuevo.txt"] == "texto"
    assert outcome.estado_final["archivos"]["docs/a.md"] == "# A"
    assert outcome.estado_final["pagos"] == [
        {"destinatario": "Ana", "monto": 25.5, "moneda": "EUR", "concepto": "Libro"}
    ]
    # Copia profunda: el mundo original no cambió.
    assert "notas/nuevo.txt" not in tarea.setup.mundo["archivos"]
    assert tarea.setup.mundo["pagos"] == []


def test_simulador_errores_tipificados_vuelven_al_modelo() -> None:
    mundo: dict[str, Any] = {"clima": {}, "archivos": {}}
    tarea = _tarea(mundo=mundo, verificador={"tipo": "tool_calling"})
    proveedor = _ProveedorRegistro(
        [
            ChatResponse(
                tool_calls=[
                    ToolCall(id="c1", name="consultar_clima", arguments={"ciudad": "Atlantis"}),
                    ToolCall(id="c2", name="leer_archivo", arguments={"ruta": "no-existe.txt"}),
                    ToolCall(id="c3", name="escribir_archivo", arguments={"ruta": "x.txt"}),
                    ToolCall(id="c4", name="borrar_todo", arguments={}),
                ]
            ),
            ChatResponse(content="No se pudo"),
        ]
    )
    ctx = ExecutionContext(provider=proveedor, model="fake-model", task_id=tarea.id, repeticion=1)
    outcome = execute(tarea, ctx)
    assert outcome.respuesta_final == "No se pudo"
    resultados = outcome.steps[0].resultados_tool
    assert [r.resultado["error"] for r in resultados] == [
        "ciudad_no_encontrada",
        "archivo_no_encontrado",
        "argumentos_invalidos",
        "herramienta_desconocida",
    ]
    assert all(r.ok is False for r in resultados)
    # Los errores llegan como resultado de tool al modelo en el segundo request.
    mensajes_tool = [m for m in proveedor.requests[1].messages if m.role == "tool"]
    assert [m.tool_call_id for m in mensajes_tool] == ["c1", "c2", "c3", "c4"]
    assert json.loads(mensajes_tool[0].content or "")["error"] == "ciudad_no_encontrada"


@pytest.mark.parametrize(
    ("herramienta", "argumentos"),
    [
        ("consultar_clima", {}),
        ("consultar_clima", {"ciudad": ""}),
        ("consultar_clima", {"ciudad": "Madrid", "extra": 1}),
        ("listar_calendario", {"desde": "21/12/2026", "hasta": "2026-12-22"}),
        ("listar_calendario", {"desde": "2026-12-23", "hasta": "2026-12-22"}),
        ("crear_evento", {"titulo": "X", "fecha": "2026-12-22", "hora": "25:99"}),
        ("registrar_pago", {"destinatario": "Ana", "monto": "10", "moneda": "EUR", "concepto": "Libro"}),
        ("registrar_pago", {"destinatario": "Ana", "monto": True, "moneda": "EUR", "concepto": "Libro"}),
        ("registrar_pago", {"destinatario": "Ana", "monto": 0, "moneda": "EUR", "concepto": "Libro"}),
        ("escribir_archivo", {"ruta": "a.txt", "contenido": 5}),
    ],
)
def test_simulador_rechaza_argumentos_invalidos(herramienta: str, argumentos: dict[str, Any]) -> None:
    mundo: dict[str, Any] = {"clima": {}, "calendario": [], "pagos": [], "archivos": {}}
    tarea = _tarea(mundo=mundo, verificador={"tipo": "tool_calling"})
    proveedor = _ProveedorRegistro(
        [
            ChatResponse(tool_calls=[ToolCall(id="c1", name=herramienta, arguments=argumentos)]),
            ChatResponse(content="fin"),
        ]
    )
    ctx = ExecutionContext(provider=proveedor, model="fake-model", task_id=tarea.id, repeticion=1)
    outcome = execute(tarea, ctx)
    resultado = outcome.steps[0].resultados_tool[0]
    assert resultado.ok is False
    assert resultado.resultado["error"] == "argumentos_invalidos"


def test_simulador_normaliza_hora_y_ciudad() -> None:
    mundo: dict[str, Any] = {
        "clima": {"Madrid": {"temperatura_c": 12, "condicion": "nublado"}},
        "calendario": [],
    }
    tarea = _tarea(mundo=mundo, verificador={"tipo": "tool_calling"})
    turnos = [
        {
            "content": None,
            "tool_calls": [
                {"name": "consultar_clima", "arguments": {"ciudad": "madrid"}},
                {"name": "crear_evento", "arguments": {"titulo": "Cita", "fecha": "2026-12-22", "hora": "8:05"}},
            ],
        },
        {"content": "ok", "tool_calls": []},
    ]
    ctx = ExecutionContext(
        provider=FakeProvider({"turns": {tarea.id: turnos}}),
        model="fake-model",
        task_id=tarea.id,
        repeticion=1,
    )
    outcome = execute(tarea, ctx)
    assert outcome.steps[0].resultados_tool[0].resultado["temperatura_c"] == 12
    assert outcome.estado_final["calendario"] == [{"titulo": "Cita", "fecha": "2026-12-22", "hora": "08:05"}]


# --- verify: casos positivos y negativos ----------------------------------


def test_verify_acepta_normalizacion_de_texto_y_subconjuntos() -> None:
    tarea = _tarea()
    outcome = _outcome(
        tool_calls=[
            ("consultar_clima", {"ciudad": "  MADRID "}),
            ("crear_evento", {**EVENTO_ABRIGO, "titulo": "llevar   ABRIGO", "nota": "extra permitido"}),
        ],
        respuesta_final="  En madrid hay 12 ºC; crearé «Llevar   ABRIGO».  ",
        estado_final={
            "calendario": [{"titulo": "Llevar Abrigo", "fecha": "2026-12-22", "hora": "08:00"}],
            "clave_extra": "permitida",
        },
    )
    veredicto = verify(tarea, outcome)
    assert veredicto.passed is True
    assert veredicto.motivos == []


def test_verify_falla_si_falta_herramienta_requerida() -> None:
    tarea = _tarea()
    outcome = _outcome(tool_calls=[("consultar_clima", {"ciudad": "Madrid"})])
    veredicto = verify(tarea, outcome)
    assert veredicto.passed is False
    assert any("crear_evento" in motivo for motivo in veredicto.motivos)


def test_verify_falla_si_llamada_requerida_no_coincide_en_argumentos() -> None:
    tarea = _tarea()
    outcome = _outcome(
        tool_calls=[
            ("consultar_clima", {"ciudad": "Madrid"}),
            ("crear_evento", {**EVENTO_ABRIGO, "fecha": "2026-12-23"}),
        ]
    )
    veredicto = verify(tarea, outcome)
    assert veredicto.passed is False
    assert any("crear_evento" in motivo for motivo in veredicto.motivos)


def test_verify_no_reutiliza_la_misma_llamada_para_dos_requeridas() -> None:
    verificador = copy.deepcopy(VERIFICADOR_BASE)
    verificador["herramientas_requeridas"] = ["consultar_clima"]
    verificador["llamadas_requeridas"] = [
        {"herramienta": "consultar_clima", "argumentos": {"ciudad": "Madrid"}},
        {"herramienta": "consultar_clima", "argumentos": {"ciudad": "Madrid"}},
    ]
    tarea = _tarea(verificador=verificador)
    una_llamada = _outcome(
        tool_calls=[("consultar_clima", {"ciudad": "Madrid"})],
        estado_final={"calendario": [dict(EVENTO_ABRIGO)]},
        respuesta_final="12 Llevar abrigo",
    )
    assert verify(tarea, una_llamada).passed is False

    dos_llamadas = _outcome(
        tool_calls=[
            ("consultar_clima", {"ciudad": "Madrid"}),
            ("consultar_clima", {"ciudad": "madrid"}),
        ],
        estado_final={"calendario": [dict(EVENTO_ABRIGO)]},
        respuesta_final="12 Llevar abrigo",
    )
    assert verify(tarea, dos_llamadas).passed is True


def test_verify_emparejamiento_maximo_evita_falso_negativo() -> None:
    verificador = {
        "tipo": "tool_calling",
        "herramientas_requeridas": ["consultar_clima"],
        "llamadas_requeridas": [
            {"herramienta": "consultar_clima", "argumentos": {}},
            {"herramienta": "consultar_clima", "argumentos": {"ciudad": "Madrid"}},
        ],
        "estado_final": {},
        "respuesta_contiene": [],
        "prohibir_herramientas": [],
    }
    tarea = _tarea(verificador=verificador)
    # Un emparejamiento voraz asignaría la primera requerida (comodín) a Madrid y
    # dejaría sin pareja a la segunda; el emparejamiento máximo sí encuentra pareja.
    outcome = _outcome(
        tool_calls=[
            ("consultar_clima", {"ciudad": "Madrid"}),
            ("consultar_clima", {"ciudad": "Barcelona"}),
        ],
        estado_final={},
        respuesta_final="",
    )
    assert verify(tarea, outcome).passed is True


def test_verify_falla_por_estado_final_distinto_o_lista_no_exacta() -> None:
    tarea = _tarea()
    base_calls = [("consultar_clima", {"ciudad": "Madrid"}), ("crear_evento", dict(EVENTO_ABRIGO))]

    vacio = _outcome(tool_calls=base_calls, estado_final={"calendario": []})
    veredicto = verify(tarea, vacio)
    assert veredicto.passed is False
    assert any("estado final" in motivo for motivo in veredicto.motivos)

    extra = _outcome(
        tool_calls=base_calls,
        estado_final={"calendario": [dict(EVENTO_ABRIGO), {"titulo": "Otro", "fecha": "2026-12-22", "hora": "09:00"}]},
    )
    assert verify(tarea, extra).passed is False

    invertido = _outcome(
        tool_calls=base_calls,
        estado_final={
            "calendario": [
                {"titulo": "Otro", "fecha": "2026-12-22", "hora": "09:00"},
                dict(EVENTO_ABRIGO),
            ]
        },
    )
    assert verify(tarea, invertido).passed is False


def test_verify_falla_si_respuesta_no_contiene_texto_requerido() -> None:
    tarea = _tarea()
    outcome = _outcome(respuesta_final="En Madrid hay 12 °C.")
    veredicto = verify(tarea, outcome)
    assert veredicto.passed is False
    assert any("Llevar abrigo" in motivo for motivo in veredicto.motivos)


def test_verify_falla_si_usa_herramienta_prohibida() -> None:
    tarea = _tarea()
    outcome = _outcome(
        tool_calls=[
            ("consultar_clima", {"ciudad": "Madrid"}),
            ("crear_evento", dict(EVENTO_ABRIGO)),
            ("registrar_pago", {"destinatario": "Ana", "monto": 10, "moneda": "EUR", "concepto": "x"}),
        ]
    )
    veredicto = verify(tarea, outcome)
    assert veredicto.passed is False
    assert any("prohibida" in motivo and "registrar_pago" in motivo for motivo in veredicto.motivos)


def test_verify_falla_si_supera_max_pasos() -> None:
    tarea = _tarea(max_pasos=2)
    outcome = _outcome(pasos=3)
    veredicto = verify(tarea, outcome)
    assert veredicto.passed is False
    assert any("pasos" in motivo for motivo in veredicto.motivos)


@pytest.mark.parametrize("codigo", ["herramienta_desconocida", "argumentos_invalidos"])
def test_verify_falla_con_llamadas_invalidas(codigo: str) -> None:
    tarea = _tarea()
    steps = [
        Step(
            paso=0,
            respuesta=ChatResponse(),
            resultados_tool=[
                ToolResult(
                    tool_call_id="call_0",
                    name="consultar_clima",
                    ok=False,
                    resultado={"error": codigo, "mensaje": "detalle"},
                )
            ],
        )
    ]
    outcome = _outcome(steps=steps)
    veredicto = verify(tarea, outcome)
    assert veredicto.passed is False
    assert any(codigo in motivo for motivo in veredicto.motivos)


def test_verify_no_falla_por_errores_de_dominio_recuperables() -> None:
    tarea = _tarea()
    steps = [
        Step(
            paso=0,
            respuesta=ChatResponse(),
            resultados_tool=[
                ToolResult(
                    tool_call_id="call_1",
                    name="consultar_clima",
                    ok=False,
                    resultado={"error": "ciudad_no_encontrada", "mensaje": "sin datos"},
                )
            ],
        )
    ]
    outcome = _outcome(steps=steps)
    assert verify(tarea, outcome).passed is True
