"""Tests de ejecución y verificación de la categoría salida_estructurada."""

from __future__ import annotations

import copy
import importlib
import json
from typing import Any

import pytest

from eval_lab_es.categories import ExecutionContext, Outcome, get_category, step_to_trace_dict
from eval_lab_es.categories.salida_estructurada import execute, verify
from eval_lab_es.providers.base import ChatProvider, ChatRequest, ChatResponse
from eval_lab_es.providers.fake import FakeProvider
from eval_lab_es.schemas import SalidaEstructuradaTarea, parse_task

SCHEMA_RECIBO: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "properties": {
        "comercio": {"type": "string"},
        "fecha": {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
        "moneda": {"type": "string", "enum": ["EUR", "USD"]},
        "pagado": {"type": "boolean"},
        "nota": {"type": ["string", "null"]},
        "total": {"type": "number", "minimum": 0},
        "items": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "descripcion": {"type": "string"},
                    "cantidad": {"type": "integer", "minimum": 1},
                    "precio": {"type": "number", "minimum": 0},
                },
                "required": ["descripcion", "cantidad", "precio"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["comercio", "fecha", "moneda", "pagado", "nota", "total", "items"],
    "additionalProperties": False,
}

ESPERADO_RECIBO: dict[str, Any] = {
    "comercio": "Panadería La Espiga",
    "fecha": "2026-11-05",
    "moneda": "EUR",
    "pagado": True,
    "nota": None,
    "total": 8.5,
    "items": [
        {"descripcion": "Pan artesano", "cantidad": 2, "precio": 2.5},
        {"descripcion": "Tarta de manzana", "cantidad": 1, "precio": 3.5},
    ],
}


def _tarea(
    *,
    schema: dict[str, Any] | None = None,
    esperados: Any = None,
) -> SalidaEstructuradaTarea:
    data: dict[str, Any] = {
        "schema_version": 1,
        "id": "json-reglas-01",
        "categoria": "salida_estructurada",
        "origen": "nueva",
        "origen_detalle": None,
        "enunciado": (
            "Extraé los datos del siguiente recibo y respondé SOLO con un objeto JSON.\n\n"
            "Recibo de Panadería La Espiga\n"
            "Fecha: 2026-11-05\n"
            "Moneda: EUR\n"
            "Pagado: sí\n"
            "Artículos:\n"
            "- 2 x Pan artesano a 2,50 EUR cada uno\n"
            "- 1 x Tarta de manzana a 3,50 EUR\n"
            "Total: 8,50 EUR"
        ),
        "etiquetas": ["prueba", "reglas"],
        "setup": {"json_schema": SCHEMA_RECIBO if schema is None else schema},
        "verificador": {
            "tipo": "salida_estructurada",
            "valores_esperados": ESPERADO_RECIBO if esperados is None else esperados,
        },
    }
    tarea = parse_task(data)
    assert isinstance(tarea, SalidaEstructuradaTarea)
    return tarea


def _outcome(respuesta_final: str) -> Outcome:
    return Outcome(
        respuesta_final=respuesta_final,
        tool_calls=[],
        pasos=1,
        steps=[],
        estado_final={},
    )


def _json(valor: Any) -> str:
    return json.dumps(valor, ensure_ascii=False)


def _con(base: dict[str, Any], ruta: tuple[str | int, ...], valor: Any) -> dict[str, Any]:
    copia = copy.deepcopy(base)
    objetivo: Any = copia
    for paso in ruta[:-1]:
        objetivo = objetivo[paso]
    objetivo[ruta[-1]] = valor
    return copia


def _sin(base: dict[str, Any], clave: str) -> dict[str, Any]:
    copia = copy.deepcopy(base)
    del copia[clave]
    return copia


class _ProveedorEspia(ChatProvider):
    """Envuelve un Proveedor y registra los requests para inspeccionar la llamada."""

    def __init__(self, base: ChatProvider) -> None:
        self.base = base
        self.requests: list[ChatRequest] = []

    def complete(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        return self.base.complete(request)


# --- registro y ejecución ---------------------------------------------------


def test_get_category_importa_salida_estructurada() -> None:
    modulo = get_category("salida_estructurada")
    assert modulo is importlib.import_module("eval_lab_es.categories.salida_estructurada")
    assert callable(modulo.execute)
    assert callable(modulo.verify)


def test_execute_hace_una_sola_llamada_con_prompt_json_response_format_y_schema() -> None:
    tarea = _tarea()
    contenido = _json(ESPERADO_RECIBO)
    base = FakeProvider({"turns": {tarea.id: [{"content": contenido, "tool_calls": []}]}})
    espia = _ProveedorEspia(base)
    ctx = ExecutionContext(
        provider=espia,
        model="fake-model",
        task_id=tarea.id,
        repeticion=1,
        seed=99,
    )

    outcome = execute(tarea, ctx)

    assert len(espia.requests) == 1
    request = espia.requests[0]
    assert request.model == "fake-model"
    assert request.tools is None
    assert request.response_format == {"type": "json_object"}
    assert request.context == {"task_id": tarea.id, "repeticion": 1, "paso": 0}
    assert [mensaje.role for mensaje in request.messages] == ["system", "user"]
    sistema = request.messages[0].content or ""
    assert "JSON" in sistema
    assert "únicamente" in sistema.lower()
    assert "Panadería" not in sistema
    assert '"comercio"' in sistema
    assert '"additionalProperties": false' in sistema
    assert request.messages[1].content == tarea.enunciado

    assert outcome.respuesta_final == contenido
    assert outcome.tool_calls == []
    assert outcome.pasos == 1
    assert len(outcome.steps) == 1
    assert outcome.steps[0].paso == 0
    assert outcome.steps[0].respuesta.content == contenido
    assert outcome.estado_final == {}
    assert len(ctx.responses) == 1
    traza = step_to_trace_dict(outcome.steps[0])
    assert traza["paso"] == 0
    assert traza["respuesta"]["content"] == contenido
    assert traza["resultados_tool"] == []


# --- JSON inválido ----------------------------------------------------------


@pytest.mark.parametrize(
    ("caso", "respuesta"),
    [
        ("vacio", ""),
        ("solo_espacios", "   \n\t "),
        ("truncado", "{"),
        ("coma_final", '{"comercio": "Panadería La Espiga",}'),
        ("comillas_simples", "{'comercio': 'Panadería La Espiga'}"),
        ("booleano_python", '{"pagado": True}'),
        ("constante_nan", '{"total": NaN}'),
        ("constante_infinity", '{"total": Infinity}'),
        ("texto_antes", "Aquí está el JSON: " + _json(ESPERADO_RECIBO)),
        ("texto_despues", _json(ESPERADO_RECIBO) + "\nGracias."),
        ("fence_con_lenguaje", "```json\n" + _json(ESPERADO_RECIBO) + "\n```"),
        ("fence_sin_lenguaje", "```\n" + _json(ESPERADO_RECIBO) + "\n```"),
    ],
)
def test_verify_rechaza_json_invalido_con_motivo_json_invalido(caso: str, respuesta: str) -> None:
    assert caso
    veredicto = verify(_tarea(), _outcome(respuesta))
    assert veredicto.passed is False
    assert len(veredicto.motivos) == 1
    assert veredicto.motivos[0].startswith("json_invalido")
    detalle = veredicto.detalle
    assert detalle["json_valido"] is False
    assert isinstance(detalle["error_parseo"], str) and detalle["error_parseo"]
    assert detalle["valor_parseado"] is None
    assert detalle["errores_schema"] == []
    assert detalle["diferencias"] == []
    assert detalle["campos_incorrectos"] == []


# --- positivos con normalización -------------------------------------------


@pytest.mark.parametrize(
    ("caso", "actual"),
    [
        ("exacto", copy.deepcopy(ESPERADO_RECIBO)),
        (
            "strings_con_acentos_mayusculas_y_espacios",
            {
                **copy.deepcopy(ESPERADO_RECIBO),
                "comercio": "  PANADERIA   la espiga ",
                "items": [
                    {"descripcion": " pan   ARTESANO ", "cantidad": 2, "precio": 2.5},
                    {"descripcion": "TARTA DE MANZANA", "cantidad": 1, "precio": 3.5},
                ],
            },
        ),
        (
            "enteros_y_floats_equivalentes",
            {
                **copy.deepcopy(ESPERADO_RECIBO),
                "nota": None,
                "total": 8.50,
                "items": [
                    {"descripcion": "Pan artesano", "cantidad": 2, "precio": 2.50},
                    {"descripcion": "Tarta de manzana", "cantidad": 1.0, "precio": 3.5},
                ],
            },
        ),
    ],
)
def test_verify_acepta_positivos_con_normalizacion(caso: str, actual: dict[str, Any]) -> None:
    assert caso
    respuesta = _json(actual)
    veredicto = verify(_tarea(), _outcome(respuesta))
    assert veredicto.passed is True, veredicto.motivos
    assert veredicto.motivos == []
    assert veredicto.detalle["json_valido"] is True
    assert veredicto.detalle["error_parseo"] is None
    assert veredicto.detalle["valor_parseado"] == json.loads(respuesta)
    assert veredicto.detalle["errores_schema"] == []
    assert veredicto.detalle["diferencias"] == []
    assert veredicto.detalle["campos_incorrectos"] == []


def test_verify_tolera_espacios_externos_y_orden_de_claves_distinto() -> None:
    actual_con_orden_invertido = {
        "items": [
            {"precio": 2.5, "cantidad": 2, "descripcion": "Pan artesano"},
            {"precio": 3.5, "cantidad": 1, "descripcion": "Tarta de manzana"},
        ],
        "total": 8.5,
        "nota": None,
        "pagado": True,
        "moneda": "EUR",
        "fecha": "2026-11-05",
        "comercio": "Panadería La Espiga",
    }
    respuesta = "\n\t " + _json(actual_con_orden_invertido) + " \n"
    veredicto = verify(_tarea(), _outcome(respuesta))
    assert veredicto.passed is True, veredicto.motivos
    assert veredicto.motivos == []
    assert veredicto.detalle["diferencias"] == []


@pytest.mark.parametrize(
    ("caso", "esperados", "actual", "esperado", "tipo_diferencia"),
    [
        ("entero_contra_float", {"n": 1}, {"n": 1.0}, True, None),
        ("float_contra_entero", {"n": 1.0}, {"n": 1}, True, None),
        ("null_exacto", {"n": None}, {"n": None}, True, None),
        ("bool_true_exacto", {"n": True}, {"n": True}, True, None),
        ("bool_false_distinto", {"n": True}, {"n": False}, False, "valor_incorrecto"),
        ("numero_contra_bool", {"n": 1}, {"n": True}, False, "tipo_incorrecto"),
        ("bool_contra_numero", {"n": True}, {"n": 1}, False, "tipo_incorrecto"),
        ("null_contra_texto", {"n": None}, {"n": "x"}, False, "tipo_incorrecto"),
    ],
)
def test_verify_igualdad_numerica_bool_no_es_numero_y_primitivos_exactos(
    caso: str,
    esperados: dict[str, Any],
    actual: dict[str, Any],
    esperado: bool,
    tipo_diferencia: str | None,
) -> None:
    assert caso
    tarea = _tarea(schema={"type": "object"}, esperados=esperados)
    veredicto = verify(tarea, _outcome(_json(actual)))
    assert veredicto.passed is esperado
    assert veredicto.detalle["errores_schema"] == []
    if esperado:
        assert veredicto.motivos == []
        assert veredicto.detalle["diferencias"] == []
    else:
        assert tipo_diferencia is not None
        assert veredicto.detalle["diferencias"][0]["campo"] == "$.n"
        assert veredicto.detalle["diferencias"][0]["tipo"] == tipo_diferencia
        assert any(motivo.startswith(tipo_diferencia) for motivo in veredicto.motivos)


# --- schema incumplido ------------------------------------------------------


@pytest.mark.parametrize(
    ("caso", "actual", "validador", "campo_schema", "tipo_diferencia", "campo_diferencia"),
    [
        ("falta_requerido", _sin(ESPERADO_RECIBO, "moneda"), "required", "$", "clave_faltante", "$.moneda"),
        (
            "campo_extra",
            _con(ESPERADO_RECIBO, ("descuento",), 0),
            "additionalProperties",
            "$",
            "clave_extra",
            "$.descuento",
        ),
        (
            "numero_como_string",
            _con(ESPERADO_RECIBO, ("total",), "8.5"),
            "type",
            "$.total",
            "tipo_incorrecto",
            "$.total",
        ),
        (
            "enum_invalido",
            _con(ESPERADO_RECIBO, ("moneda",), "GBP"),
            "enum",
            "$.moneda",
            "valor_incorrecto",
            "$.moneda",
        ),
        (
            "fecha_formato_invalido",
            _con(ESPERADO_RECIBO, ("fecha",), "05/11/2026"),
            "pattern",
            "$.fecha",
            "valor_incorrecto",
            "$.fecha",
        ),
        ("total_negativo", _con(ESPERADO_RECIBO, ("total",), -1), "minimum", "$.total", "valor_incorrecto", "$.total"),
        (
            "item_cantidad_como_string",
            _con(ESPERADO_RECIBO, ("items", 1, "cantidad"), "1"),
            "type",
            "$.items[1].cantidad",
            "tipo_incorrecto",
            "$.items[1].cantidad",
        ),
        (
            "total_booleano",
            _con(ESPERADO_RECIBO, ("total",), True),
            "type",
            "$.total",
            "tipo_incorrecto",
            "$.total",
        ),
        (
            "items_vacio",
            _con(ESPERADO_RECIBO, ("items",), []),
            "minItems",
            "$.items",
            "longitud_distinta",
            "$.items",
        ),
    ],
)
def test_verify_schema_incumplido_distingue_error_de_schema_y_diferencia_por_campo(
    caso: str,
    actual: dict[str, Any],
    validador: str,
    campo_schema: str,
    tipo_diferencia: str,
    campo_diferencia: str,
) -> None:
    assert caso
    veredicto = verify(_tarea(), _outcome(_json(actual)))
    assert veredicto.passed is False
    assert veredicto.detalle["json_valido"] is True
    assert any(
        error["campo"] == campo_schema and error["validador"] == validador
        for error in veredicto.detalle["errores_schema"]
    ), veredicto.detalle["errores_schema"]
    assert any(motivo.startswith("schema_invalido") for motivo in veredicto.motivos)
    diferencias = veredicto.detalle["diferencias"]
    assert any(
        diferencia["campo"] == campo_diferencia and diferencia["tipo"] == tipo_diferencia for diferencia in diferencias
    )
    assert any(motivo.startswith(tipo_diferencia) for motivo in veredicto.motivos)
    assert campo_diferencia in veredicto.detalle["campos_incorrectos"]


# --- valor incorrecto con schema válido ------------------------------------


@pytest.mark.parametrize(
    ("caso", "actual", "diferencia_esperada"),
    [
        (
            "comercio_distinto",
            _con(ESPERADO_RECIBO, ("comercio",), "Panadería El Trigal"),
            {
                "campo": "$.comercio",
                "tipo": "valor_incorrecto",
                "esperado": "Panadería La Espiga",
                "actual": "Panadería El Trigal",
            },
        ),
        (
            "total_distinto",
            _con(ESPERADO_RECIBO, ("total",), 9.0),
            {"campo": "$.total", "tipo": "valor_incorrecto", "esperado": 8.5, "actual": 9.0},
        ),
        (
            "booleano_distinto",
            _con(ESPERADO_RECIBO, ("pagado",), False),
            {"campo": "$.pagado", "tipo": "valor_incorrecto", "esperado": True, "actual": False},
        ),
        (
            "null_contra_texto",
            _con(ESPERADO_RECIBO, ("nota",), "sin nota"),
            {"campo": "$.nota", "tipo": "tipo_incorrecto", "esperado": "null", "actual": "string"},
        ),
        (
            "puntuacion_cuenta",
            _con(ESPERADO_RECIBO, ("comercio",), "Panadería La Espiga."),
            {
                "campo": "$.comercio",
                "tipo": "valor_incorrecto",
                "esperado": "Panadería La Espiga",
                "actual": "Panadería La Espiga.",
            },
        ),
        (
            "lista_mas_corta",
            _con(ESPERADO_RECIBO, ("items",), [copy.deepcopy(ESPERADO_RECIBO["items"][0])]),
            {"campo": "$.items", "tipo": "longitud_distinta", "esperado": 2, "actual": 1},
        ),
        (
            "lista_mas_larga",
            _con(
                ESPERADO_RECIBO,
                ("items",),
                [*copy.deepcopy(ESPERADO_RECIBO["items"]), copy.deepcopy(ESPERADO_RECIBO["items"][0])],
            ),
            {"campo": "$.items", "tipo": "longitud_distinta", "esperado": 2, "actual": 3},
        ),
        (
            "item_precio_distinto",
            _con(ESPERADO_RECIBO, ("items", 1, "precio"), 3.75),
            {"campo": "$.items[1].precio", "tipo": "valor_incorrecto", "esperado": 3.5, "actual": 3.75},
        ),
    ],
)
def test_verify_valor_incorrecto_con_schema_valido_da_detalle_por_campo(
    caso: str,
    actual: dict[str, Any],
    diferencia_esperada: dict[str, Any],
) -> None:
    assert caso
    veredicto = verify(_tarea(), _outcome(_json(actual)))
    assert veredicto.passed is False
    assert veredicto.detalle["json_valido"] is True
    assert veredicto.detalle["errores_schema"] == []
    assert not any(motivo.startswith("schema_invalido") for motivo in veredicto.motivos)
    assert veredicto.detalle["diferencias"] == [diferencia_esperada]
    assert veredicto.detalle["campos_incorrectos"] == [diferencia_esperada["campo"]]
    tipo = diferencia_esperada["tipo"]
    assert len(veredicto.motivos) == 1
    assert veredicto.motivos[0].startswith(tipo)


def test_verify_lista_desordenada_falla_por_orden() -> None:
    actual = _con(
        ESPERADO_RECIBO,
        ("items",),
        [copy.deepcopy(ESPERADO_RECIBO["items"][1]), copy.deepcopy(ESPERADO_RECIBO["items"][0])],
    )
    veredicto = verify(_tarea(), _outcome(_json(actual)))
    assert veredicto.passed is False
    assert veredicto.detalle["errores_schema"] == []
    diferencias = veredicto.detalle["diferencias"]
    assert len(diferencias) == 6
    assert {diferencia["campo"] for diferencia in diferencias} == {
        "$.items[0].descripcion",
        "$.items[0].cantidad",
        "$.items[0].precio",
        "$.items[1].descripcion",
        "$.items[1].cantidad",
        "$.items[1].precio",
    }
    assert all(diferencia["tipo"] == "valor_incorrecto" for diferencia in diferencias)
    assert len(veredicto.detalle["campos_incorrectos"]) == 6


def test_verify_acumula_diferencias_en_varios_campos() -> None:
    actual = _con(ESPERADO_RECIBO, ("comercio",), "Otra Panadería")
    actual = _con(actual, ("total",), 10.0)
    actual = _con(actual, ("items", 1, "cantidad"), 99)
    veredicto = verify(_tarea(), _outcome(_json(actual)))
    assert veredicto.passed is False
    assert veredicto.detalle["errores_schema"] == []
    assert veredicto.detalle["campos_incorrectos"] == ["$.comercio", "$.items[1].cantidad", "$.total"]
    assert len(veredicto.detalle["diferencias"]) == 3
    assert len(veredicto.motivos) == 3
    assert all(motivo.startswith("valor_incorrecto") for motivo in veredicto.motivos)


def test_verify_exige_mismo_conjunto_de_claves_aunque_el_schema_no_lo_imponga() -> None:
    schema = {"type": "object", "properties": {"a": {"type": "string"}}}
    tarea = _tarea(schema=schema, esperados={"a": "x"})

    extra = verify(tarea, _outcome(_json({"a": "x", "b": 1})))
    assert extra.passed is False
    assert extra.detalle["errores_schema"] == []
    assert extra.detalle["diferencias"] == [{"campo": "$.b", "tipo": "clave_extra", "esperado": None, "actual": 1}]
    assert extra.motivos[0].startswith("clave_extra")

    faltante = verify(tarea, _outcome(_json({})))
    assert faltante.passed is False
    assert faltante.detalle["errores_schema"] == []
    assert faltante.detalle["diferencias"] == [
        {"campo": "$.a", "tipo": "clave_faltante", "esperado": "x", "actual": None}
    ]
    assert faltante.motivos[0].startswith("clave_faltante")


def test_verify_rechaza_tipos_no_objeto_en_la_raiz() -> None:
    veredicto = verify(_tarea(), _outcome("[1, 2, 3]"))
    assert veredicto.passed is False
    assert any(motivo.startswith("schema_invalido") for motivo in veredicto.motivos)
    assert veredicto.detalle["errores_schema"]
    assert veredicto.detalle["diferencias"] == [
        {"campo": "$", "tipo": "tipo_incorrecto", "esperado": "object", "actual": "array"}
    ]
    assert veredicto.motivos[-1].startswith("tipo_incorrecto")
