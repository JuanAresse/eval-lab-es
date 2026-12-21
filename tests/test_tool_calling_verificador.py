"""Tests de tabla por regla del verificador de tool_calling y registro de errores."""

import copy
from typing import Any

import pytest

from eval_lab_es.categories import ExecutionContext, Outcome, Step, ToolResult, step_to_trace_dict
from eval_lab_es.categories.tool_calling import execute, verify
from eval_lab_es.providers.base import ChatResponse, ToolCall
from eval_lab_es.providers.fake import FakeProvider
from eval_lab_es.schemas import ToolCallingTarea, parse_task

EVENTO = {"titulo": "Llevar abrigo", "fecha": "2026-12-22", "hora": "08:00"}
OTRO_EVENTO = {"titulo": "Almuerzo", "fecha": "2026-12-23", "hora": "13:00"}
MUNDO: dict[str, Any] = {
    "clima": {"Madrid": {"temperatura_c": 12, "condicion": "nublado"}},
    "calendario": [],
    "pagos": [],
    "archivos": {"notas/a.txt": "Hola"},
}
PAGO_ANA = {"destinatario": "Ana", "monto": 50, "moneda": "EUR", "concepto": "Libro"}


def _tarea(
    verificador: dict[str, Any] | None = None,
    *,
    mundo: dict[str, Any] | None = None,
    max_pasos: int = 6,
) -> ToolCallingTarea:
    data: dict[str, Any] = {
        "schema_version": 1,
        "id": "tc-reglas-01",
        "categoria": "tool_calling",
        "origen": "nueva",
        "origen_detalle": None,
        "enunciado": "Tarea de prueba para reglas del verificador.",
        "etiquetas": ["prueba", "reglas"],
        "setup": {"mundo": copy.deepcopy(MUNDO) if mundo is None else mundo, "max_pasos": max_pasos},
        "verificador": {"tipo": "tool_calling", **(verificador or {})},
    }
    tarea = parse_task(data)
    assert isinstance(tarea, ToolCallingTarea)
    return tarea


def _outcome(
    calls: list[tuple[str, dict[str, Any]]] | None = None,
    *,
    respuesta_final: str = "",
    estado_final: dict[str, Any] | None = None,
    pasos: int | None = None,
    steps: list[Step] | None = None,
) -> Outcome:
    pares = [] if calls is None else calls
    tool_calls = [ToolCall(id=f"call_{i}", name=nombre, arguments=args) for i, (nombre, args) in enumerate(pares)]
    return Outcome(
        respuesta_final=respuesta_final,
        tool_calls=tool_calls,
        pasos=len(tool_calls) + 1 if pasos is None else pasos,
        steps=steps or [],
        estado_final={} if estado_final is None else estado_final,
    )


def _step_error(nombre: str, error: str | None, *, call_id: str = "call_0") -> Step:
    resultado: dict[str, Any] = {"ok": True} if error is None else {"error": error, "mensaje": "detalle"}
    return Step(
        paso=0,
        respuesta=ChatResponse(),
        resultados_tool=[
            ToolResult(tool_call_id=call_id, name=nombre, ok=error is None, resultado=resultado),
        ],
    )


# --- herramientas_requeridas -----------------------------------------------


@pytest.mark.parametrize(
    ("caso", "calls", "esperado", "fragmento"),
    [
        (
            "todas_presentes",
            [("consultar_clima", {"ciudad": "Madrid"}), ("listar_archivos", {"directorio": "notas"})],
            True,
            None,
        ),
        ("falta_consultar_clima", [("listar_archivos", {"directorio": "notas"})], False, "consultar_clima"),
        ("falta_listar_archivos", [("consultar_clima", {"ciudad": "Madrid"})], False, "listar_archivos"),
        (
            "herramienta_extra_permitida",
            [
                ("consultar_clima", {"ciudad": "Madrid"}),
                ("listar_archivos", {"directorio": "notas"}),
                ("leer_archivo", {"ruta": "notas/a.txt"}),
            ],
            True,
            None,
        ),
    ],
)
def test_regla_herramientas_requeridas(
    caso: str,
    calls: list[tuple[str, dict[str, Any]]],
    esperado: bool,
    fragmento: str | None,
) -> None:
    assert caso
    tarea = _tarea({"herramientas_requeridas": ["consultar_clima", "listar_archivos"]})
    veredicto = verify(tarea, _outcome(calls))
    assert veredicto.passed is esperado
    if esperado:
        assert veredicto.motivos == []
    else:
        assert fragmento is not None
        assert any(fragmento in motivo for motivo in veredicto.motivos)


# --- llamadas_requeridas ---------------------------------------------------


REQ_CLIMA = {"herramienta": "consultar_clima", "argumentos": {"ciudad": "Madrid"}}
REQ_EVENTO = {"herramienta": "crear_evento", "argumentos": EVENTO}


@pytest.mark.parametrize(
    ("caso", "requeridas", "calls", "esperado"),
    [
        (
            "exactas",
            [REQ_CLIMA, REQ_EVENTO],
            [("consultar_clima", {"ciudad": "Madrid"}), ("crear_evento", EVENTO)],
            True,
        ),
        (
            "texto_normalizado_y_subconjunto",
            [REQ_CLIMA, REQ_EVENTO],
            [
                ("consultar_clima", {"ciudad": "  MADRID "}),
                ("crear_evento", {**EVENTO, "titulo": "llevar   ABRIGO", "nota": "extra"}),
            ],
            True,
        ),
        (
            "orden_indiferente_para_llamadas",
            [REQ_CLIMA, REQ_EVENTO],
            [("crear_evento", EVENTO), ("consultar_clima", {"ciudad": "Madrid"})],
            True,
        ),
        (
            "argumento_distinto",
            [REQ_CLIMA, REQ_EVENTO],
            [("consultar_clima", {"ciudad": "Madrid"}), ("crear_evento", {**EVENTO, "fecha": "2026-12-23"})],
            False,
        ),
        ("falta_llamada", [REQ_CLIMA, REQ_EVENTO], [("consultar_clima", {"ciudad": "Madrid"})], False),
        (
            "herramienta_distinta",
            [REQ_CLIMA],
            [("consultar_clima", {"ciudad": "Madrid"}), ("listar_archivos", {})],
            True,
        ),
        (
            "no_reutiliza_llamada_una_sola",
            [REQ_CLIMA, REQ_CLIMA],
            [("consultar_clima", {"ciudad": "Madrid"})],
            False,
        ),
        (
            "no_reutiliza_llamada_con_dos",
            [REQ_CLIMA, REQ_CLIMA],
            [("consultar_clima", {"ciudad": "Madrid"}), ("consultar_clima", {"ciudad": "madrid"})],
            True,
        ),
        (
            "emparejamiento_maximo",
            [{"herramienta": "consultar_clima", "argumentos": {}}, REQ_CLIMA],
            [("consultar_clima", {"ciudad": "Madrid"}), ("consultar_clima", {"ciudad": "Barcelona"})],
            True,
        ),
        (
            "numero_entero_equivale_a_float",
            [{"herramienta": "registrar_pago", "argumentos": PAGO_ANA}],
            [("registrar_pago", {**PAGO_ANA, "monto": 50.0})],
            True,
        ),
    ],
)
def test_regla_llamadas_requeridas(
    caso: str,
    requeridas: list[dict[str, Any]],
    calls: list[tuple[str, dict[str, Any]]],
    esperado: bool,
) -> None:
    assert caso
    tarea = _tarea({"llamadas_requeridas": requeridas})
    veredicto = verify(tarea, _outcome(calls))
    assert veredicto.passed is esperado
    if esperado:
        assert veredicto.motivos == []
    else:
        assert any("llamada requerida" in motivo.lower() for motivo in veredicto.motivos)


# --- estado_final ----------------------------------------------------------


@pytest.mark.parametrize(
    ("caso", "esperado_estado", "actual", "esperado"),
    [
        ("dict_vacio_acepta_todo", {}, {"cualquiera": 1}, True),
        (
            "dict_subconjunto_ignora_claves_extra",
            {"clima": {"Madrid": {"temperatura_c": 12}}},
            {"clima": {"Madrid": {"temperatura_c": 12, "condicion": "nublado"}}, "extra": True},
            True,
        ),
        (
            "strings_normalizados",
            {"archivos": {"a.txt": "Hola  Mundo"}},
            {"archivos": {"a.txt": "  hola mundo "}},
            True,
        ),
        ("lista_exacta", {"calendario": [EVENTO]}, {"calendario": [dict(EVENTO)]}, True),
        ("lista_con_elemento_extra", {"calendario": [EVENTO]}, {"calendario": [EVENTO, OTRO_EVENTO]}, False),
        ("lista_en_otro_orden", {"calendario": [EVENTO, OTRO_EVENTO]}, {"calendario": [OTRO_EVENTO, EVENTO]}, False),
        ("lista_con_valor_distinto", {"pagos": [{"monto": 50}]}, {"pagos": [{"monto": 51}]}, False),
        ("bool_no_equivale_a_numero", {"bandera": True}, {"bandera": 1}, False),
        ("numero_no_equivale_a_bool", {"bandera": 1}, {"bandera": True}, False),
        ("entero_equivale_a_float", {"monto": 50}, {"monto": 50.0}, True),
        ("falta_clave", {"archivos": {"a.txt": "hola"}}, {"archivos": {}}, False),
        (
            "string_normalizado_dentro_de_lista",
            {"calendario": [{"titulo": "Reunión"}]},
            {"calendario": [{"titulo": "  reunion "}]},
            True,
        ),
    ],
)
def test_regla_estado_final(
    caso: str,
    esperado_estado: dict[str, Any],
    actual: dict[str, Any],
    esperado: bool,
) -> None:
    assert caso
    tarea = _tarea({"estado_final": esperado_estado})
    veredicto = verify(tarea, _outcome([], estado_final=actual))
    assert veredicto.passed is esperado
    if esperado:
        assert veredicto.motivos == []
    else:
        assert any("estado final" in motivo for motivo in veredicto.motivos)


# --- respuesta_contiene ----------------------------------------------------


@pytest.mark.parametrize(
    ("caso", "respuesta", "esperado", "fragmento"),
    [
        (
            "normalizada_presente",
            "  En MADRID hay 12 grados; crearé «llevar   ABRIGO»; la reunion semanal es el lunes. ",
            True,
            None,
        ),
        (
            "falta_una_clave",
            "En Madrid hay 12 grados y crearé «Llevar Abrigo».",
            False,
            "reunión semanal",
        ),
        ("falta_numero", "Crearé «Llevar Abrigo» en la reunión semanal.", False, "'12'"),
        ("vacia", "", False, "'12'"),
    ],
)
def test_regla_respuesta_contiene(
    caso: str,
    respuesta: str,
    esperado: bool,
    fragmento: str | None,
) -> None:
    assert caso
    tarea = _tarea({"respuesta_contiene": ["12", "Llevar Abrigo", "reunión semanal"]})
    veredicto = verify(tarea, _outcome([], respuesta_final=respuesta))
    assert veredicto.passed is esperado
    if esperado:
        assert veredicto.motivos == []
    else:
        assert fragmento is not None
        assert any(fragmento in motivo for motivo in veredicto.motivos)


# --- prohibir_herramientas -------------------------------------------------


@pytest.mark.parametrize(
    ("caso", "calls", "esperado"),
    [
        (
            "no_usa_prohibida",
            [("consultar_clima", {"ciudad": "Madrid"}), ("listar_archivos", {"directorio": "notas"})],
            True,
        ),
        ("usa_prohibida", [("registrar_pago", PAGO_ANA)], False),
    ],
)
def test_regla_prohibir_herramientas(
    caso: str,
    calls: list[tuple[str, dict[str, Any]]],
    esperado: bool,
) -> None:
    assert caso
    tarea = _tarea({"prohibir_herramientas": ["registrar_pago"]})
    veredicto = verify(tarea, _outcome(calls))
    assert veredicto.passed is esperado
    if esperado:
        assert veredicto.motivos == []
    else:
        assert any("prohibida" in motivo and "registrar_pago" in motivo for motivo in veredicto.motivos)


# --- max_pasos -------------------------------------------------------------


@pytest.mark.parametrize(
    ("caso", "pasos", "esperado"),
    [
        ("menos_que_maximo", 2, True),
        ("justo_en_maximo", 3, True),
        ("supera_maximo", 4, False),
    ],
)
def test_regla_max_pasos(caso: str, pasos: int, esperado: bool) -> None:
    assert caso
    tarea = _tarea(max_pasos=3)
    veredicto = verify(tarea, _outcome([], pasos=pasos))
    assert veredicto.passed is esperado
    if esperado:
        assert veredicto.motivos == []
    else:
        assert any("pasos" in motivo and "3" in motivo for motivo in veredicto.motivos)


# --- llamadas inválidas y errores de dominio -------------------------------


@pytest.mark.parametrize(
    ("caso", "calls", "steps", "esperado", "fragmento"),
    [
        ("resultado_ok", [], [_step_error("consultar_clima", None)], True, None),
        (
            "error_dominio_ciudad_recuperable",
            [("consultar_clima", {"ciudad": "Atlantis"})],
            [_step_error("consultar_clima", "ciudad_no_encontrada")],
            True,
            None,
        ),
        (
            "error_dominio_archivo_recuperable",
            [("leer_archivo", {"ruta": "no-existe.txt"})],
            [_step_error("leer_archivo", "archivo_no_encontrado")],
            True,
            None,
        ),
        (
            "resultado_herramienta_desconocida",
            [("consultar_clima", {"ciudad": "Madrid"})],
            [_step_error("consultar_clima", "herramienta_desconocida")],
            False,
            "herramienta_desconocida",
        ),
        (
            "resultado_argumentos_invalidos",
            [("consultar_clima", {})],
            [_step_error("consultar_clima", "argumentos_invalidos")],
            False,
            "argumentos_invalidos",
        ),
        (
            "llamada_a_herramienta_inexistente_sin_resultado",
            [("borrar_todo", {})],
            [],
            False,
            "herramienta_desconocida",
        ),
    ],
)
def test_regla_llamadas_invalidas(
    caso: str,
    calls: list[tuple[str, dict[str, Any]]],
    steps: list[Step],
    esperado: bool,
    fragmento: str | None,
) -> None:
    assert caso
    tarea = _tarea()
    veredicto = verify(tarea, _outcome(calls, steps=steps))
    assert veredicto.passed is esperado
    if esperado:
        assert veredicto.motivos == []
    else:
        assert fragmento is not None
        assert any(fragmento in motivo for motivo in veredicto.motivos)


def test_verify_falla_si_llama_herramienta_no_disponible_en_el_mundo() -> None:
    tarea = _tarea(mundo=copy.deepcopy({"clima": MUNDO["clima"]}))
    outcome = _outcome([("registrar_pago", PAGO_ANA)])
    veredicto = verify(tarea, outcome)
    assert veredicto.passed is False
    assert any("herramienta_desconocida" in motivo for motivo in veredicto.motivos)


def test_verify_detalle_lista_errores_tool() -> None:
    tarea = _tarea({"herramientas_requeridas": ["consultar_clima"]})
    outcome = _outcome(
        [("consultar_clima", {"ciudad": "Atlantis"})],
        steps=[_step_error("consultar_clima", "ciudad_no_encontrada")],
    )
    veredicto = verify(tarea, outcome)
    assert veredicto.passed is True
    assert veredicto.detalle["errores_tool"] == [
        {
            "tool_call_id": "call_0",
            "name": "consultar_clima",
            "error": "ciudad_no_encontrada",
            "mensaje": "detalle",
        }
    ]


def test_execute_registra_llamadas_invalidas_y_errores_en_outcome_y_traza() -> None:
    tarea = _tarea()
    turnos = [
        {
            "content": None,
            "tool_calls": [
                {"name": "borrar_todo", "arguments": {}},
                {"name": "consultar_clima", "arguments": {"ciudad": "Atlantis"}},
                {"name": "consultar_clima", "arguments": {}},
            ],
        },
        {"content": "No pude completar todas las consultas.", "tool_calls": []},
    ]
    ctx = ExecutionContext(
        provider=FakeProvider({"turns": {tarea.id: turnos}}),
        model="fake-model",
        task_id=tarea.id,
        repeticion=1,
    )
    outcome = execute(tarea, ctx)
    assert [llamada.name for llamada in outcome.tool_calls] == [
        "borrar_todo",
        "consultar_clima",
        "consultar_clima",
    ]
    resultados = outcome.steps[0].resultados_tool
    assert [resultado.ok for resultado in resultados] == [False, False, False]
    assert [resultado.resultado["error"] for resultado in resultados] == [
        "herramienta_desconocida",
        "ciudad_no_encontrada",
        "argumentos_invalidos",
    ]

    veredicto = verify(tarea, outcome)
    assert veredicto.passed is False
    assert any("herramienta_desconocida" in motivo for motivo in veredicto.motivos)
    assert any("argumentos_invalidos" in motivo for motivo in veredicto.motivos)
    assert not any("ciudad_no_encontrada" in motivo for motivo in veredicto.motivos)
    errores = veredicto.detalle["errores_tool"]
    assert [error["error"] for error in errores] == [
        "herramienta_desconocida",
        "ciudad_no_encontrada",
        "argumentos_invalidos",
    ]

    traza = step_to_trace_dict(outcome.steps[0])
    assert [r["ok"] for r in traza["resultados_tool"]] == [False, False, False]
    assert [r["resultado"]["error"] for r in traza["resultados_tool"]] == [
        "herramienta_desconocida",
        "ciudad_no_encontrada",
        "argumentos_invalidos",
    ]


# --- validación estricta de argumentos en el simulador ---------------------


@pytest.mark.parametrize(
    ("caso", "herramienta", "argumentos"),
    [
        ("fecha_compacta", "crear_evento", {"titulo": "X", "fecha": "20261222", "hora": "08:00"}),
        ("hora_sin_dos_digitos_minuto", "crear_evento", {"titulo": "X", "fecha": "2026-12-22", "hora": "8:5"}),
        (
            "monto_infinito",
            "registrar_pago",
            {"destinatario": "Ana", "monto": float("inf"), "moneda": "EUR", "concepto": "Libro"},
        ),
        (
            "monto_nan",
            "registrar_pago",
            {"destinatario": "Ana", "monto": float("nan"), "moneda": "EUR", "concepto": "Libro"},
        ),
    ],
)
def test_simulador_rechaza_argumentos_estrictos(
    caso: str,
    herramienta: str,
    argumentos: dict[str, Any],
) -> None:
    assert caso
    tarea = _tarea()
    turnos = [
        {"content": None, "tool_calls": [{"name": herramienta, "arguments": argumentos}]},
        {"content": "fin", "tool_calls": []},
    ]
    ctx = ExecutionContext(
        provider=FakeProvider({"turns": {tarea.id: turnos}}),
        model="fake-model",
        task_id=tarea.id,
        repeticion=1,
    )
    outcome = execute(tarea, ctx)
    resultado = outcome.steps[0].resultados_tool[0]
    assert resultado.ok is False
    assert resultado.resultado["error"] == "argumentos_invalidos"
