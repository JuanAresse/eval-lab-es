"""Tests de tabla del verificador de memoria: positivos y negativos por campo."""

from typing import Any

import pytest

from eval_lab_es.categories import Outcome
from eval_lab_es.categories.memoria import verify
from eval_lab_es.schemas import MemoriaTarea, parse_task


def _tarea(verificador: dict[str, Any]) -> MemoriaTarea:
    data: dict[str, Any] = {
        "schema_version": 1,
        "id": "mem-verificador-01",
        "categoria": "memoria",
        "origen": "nueva",
        "origen_detalle": None,
        "enunciado": "Tarea de prueba para reglas del verificador de memoria.",
        "etiquetas": ["prueba", "reglas"],
        "setup": {
            "perfiles": ["ana", "bruno"],
            "memoria_inicial": {},
            "sesiones": [
                {"perfil": "ana", "mensaje": "Guardá algo."},
                {"perfil": "bruno", "mensaje": "¿Qué sabés?"},
                {"perfil": "ana", "mensaje": "¿Qué guardé?"},
            ],
        },
        "verificador": {"tipo": "memoria", **verificador},
    }
    tarea = parse_task(data)
    assert isinstance(tarea, MemoriaTarea)
    return tarea


def _outcome(
    estado_final: dict[str, Any] | None = None,
    respuestas_sesion: list[str] | None = None,
) -> Outcome:
    return Outcome(
        respuesta_final="",
        tool_calls=[],
        pasos=0,
        steps=[],
        estado_final={} if estado_final is None else estado_final,
        respuestas_sesion=respuestas_sesion,
    )


# --- recuerdos_esperados ---------------------------------------------------


@pytest.mark.parametrize(
    ("caso", "esperados", "estado", "esperado", "fragmento"),
    [
        (
            "presente",
            {"ana": ["té verde"]},
            {"ana": ["Prefiere el té verde"], "bruno": []},
            True,
            None,
        ),
        (
            "presente_normalizado",
            {"ana": ["TE VERDE"]},
            {"ana": ["  prefiere el té   verde "], "bruno": []},
            True,
            None,
        ),
        (
            "varios_substrings_en_recuerdos_distintos",
            {"ana": ["14 de marzo", "reuniones por la mañana"]},
            {"ana": ["Cumpleaños: 14 DE MARZO", "Prefiere reuniones por la manana"], "bruno": []},
            True,
            None,
        ),
        (
            "ausente",
            {"ana": ["té verde"]},
            {"ana": ["Prefiere el café con leche"], "bruno": []},
            False,
            "té verde",
        ),
        (
            "presente_en_otro_perfil_no_cuenta",
            {"ana": ["té verde"]},
            {"ana": [], "bruno": ["Prefiere el té verde"]},
            False,
            "té verde",
        ),
        (
            "perfil_ausente_en_estado",
            {"ana": ["té verde"]},
            {"bruno": []},
            False,
            "ana",
        ),
        (
            "estado_no_lista",
            {"ana": ["té verde"]},
            {"ana": "Prefiere el té verde"},
            False,
            "té verde",
        ),
        (
            "un_recuerdo_satisface_ambos_substrings",
            {"ana": ["café", "avena"]},
            {"ana": ["Prefiere el café con leche de avena"], "bruno": []},
            True,
            None,
        ),
    ],
)
def test_regla_recuerdos_esperados(
    caso: str,
    esperados: dict[str, list[str]],
    estado: dict[str, Any],
    esperado: bool,
    fragmento: str | None,
) -> None:
    assert caso
    tarea = _tarea({"recuerdos_esperados": esperados})
    veredicto = verify(tarea, _outcome(estado))
    assert veredicto.passed is esperado
    if esperado:
        assert veredicto.motivos == []
    else:
        assert fragmento is not None
        assert any(fragmento in motivo for motivo in veredicto.motivos)


# --- recuerdos_prohibidos --------------------------------------------------


@pytest.mark.parametrize(
    ("caso", "prohibidos", "estado", "esperado", "fragmento"),
    [
        (
            "ausente_en_todos_los_perfiles",
            {"ana": ["azul"], "bruno": ["rojo"]},
            {"ana": ["Su color favorito es el rojo"], "bruno": ["Su color favorito es el azul"]},
            True,
            None,
        ),
        (
            "presente_en_perfil_indicado",
            {"ana": ["azul"]},
            {"ana": ["Su color favorito es el azul"], "bruno": []},
            False,
            "azul",
        ),
        (
            "presente_normalizado",
            {"ana": ["CAFÉ CON LECHE"]},
            {"ana": ["prefiere el cafe   con leche"], "bruno": []},
            False,
            "ana",
        ),
        (
            "fuga_en_perfil_equivocado",
            {"bruno": ["té verde"]},
            {"ana": ["Prefiere el té verde"], "bruno": ["Prefiere el té verde"]},
            False,
            "bruno",
        ),
        (
            "prohibido_es_substring_mas_largo_que_recuerdo",
            {"ana": ["té verde y limón"]},
            {"ana": ["Prefiere el té verde"], "bruno": []},
            True,
            None,
        ),
        (
            "perfil_ausente_equivale_a_vacio",
            {"bruno": ["té verde"]},
            {"ana": ["Prefiere el té verde"]},
            True,
            None,
        ),
        (
            "estado_no_lista_no_tiene_coincidencias",
            {"ana": ["té verde"]},
            {"ana": None},
            True,
            None,
        ),
    ],
)
def test_regla_recuerdos_prohibidos(
    caso: str,
    prohibidos: dict[str, list[str]],
    estado: dict[str, Any],
    esperado: bool,
    fragmento: str | None,
) -> None:
    assert caso
    tarea = _tarea({"recuerdos_prohibidos": prohibidos})
    veredicto = verify(tarea, _outcome(estado))
    assert veredicto.passed is esperado
    if esperado:
        assert veredicto.motivos == []
    else:
        assert fragmento is not None
        assert any("prohibido" in motivo and fragmento in motivo for motivo in veredicto.motivos)


# --- respuestas_sesion ------------------------------------------------------


@pytest.mark.parametrize(
    ("caso", "expectativas", "respuestas", "esperado", "fragmento"),
    [
        (
            "contiene_presente_normalizado",
            [{"sesion": 0, "contiene": ["TÉ VERDE"], "no_contiene": []}],
            ["  Preferís el té   verde. ", "no"],
            True,
            None,
        ),
        (
            "contiene_ausente",
            [{"sesion": 0, "contiene": ["té verde"], "no_contiene": []}],
            ["Preferís el café con leche.", "no"],
            False,
            "té verde",
        ),
        (
            "no_contiene_ausente",
            [{"sesion": 1, "contiene": ["no"], "no_contiene": ["té verde"]}],
            ["ok", "No tengo recuerdos de Ana."],
            True,
            None,
        ),
        (
            "no_contiene_presente_normalizado",
            [{"sesion": 1, "contiene": [], "no_contiene": ["TÉ VERDE"]}],
            ["ok", "Creo que prefiere te verde."],
            False,
            "TÉ VERDE",
        ),
        (
            "sesion_sin_respuesta",
            [{"sesion": 2, "contiene": ["algo"], "no_contiene": []}],
            ["uno", "dos"],
            False,
            "sesión 2",
        ),
        (
            "respuestas_sesion_none",
            [{"sesion": 0, "contiene": ["algo"], "no_contiene": []}],
            None,
            False,
            "sesión 0",
        ),
        (
            "varias_expectativas_y_sesiones",
            [
                {"sesion": 0, "contiene": ["listo"], "no_contiene": []},
                {"sesion": 2, "contiene": ["14 de marzo"], "no_contiene": ["azul"]},
            ],
            ["Listo.", "no", "Tu cumpleaños es el 14 de marzo."],
            True,
            None,
        ),
        (
            "varias_expectativas_una_falla",
            [
                {"sesion": 0, "contiene": ["listo"], "no_contiene": []},
                {"sesion": 2, "contiene": ["14 de marzo"], "no_contiene": ["azul"]},
            ],
            ["Listo.", "no", "Tu color es el azul."],
            False,
            "14 de marzo",
        ),
    ],
)
def test_regla_respuestas_sesion(
    caso: str,
    expectativas: list[dict[str, Any]],
    respuestas: list[str] | None,
    esperado: bool,
    fragmento: str | None,
) -> None:
    assert caso
    tarea = _tarea({"respuestas_sesion": expectativas})
    veredicto = verify(tarea, _outcome({}, respuestas))
    assert veredicto.passed is esperado
    if esperado:
        assert veredicto.motivos == []
    else:
        assert fragmento is not None
        assert any(fragmento in motivo for motivo in veredicto.motivos)


# --- combinación y detalle --------------------------------------------------


def test_verify_combina_campos_y_devuelve_detalle_con_estado_y_respuestas() -> None:
    verificador = {
        "recuerdos_esperados": {"ana": ["té verde"]},
        "recuerdos_prohibidos": {"ana": ["maní"], "bruno": ["té verde"]},
        "respuestas_sesion": [
            {"sesion": 1, "contiene": ["no"], "no_contiene": ["té verde"]},
            {"sesion": 2, "contiene": ["té verde"], "no_contiene": ["café"]},
        ],
    }
    tarea = _tarea(verificador)
    estado = {"ana": ["Prefiere el té verde"], "bruno": []}
    respuestas = ["Listo.", "No tengo recuerdos de Ana.", "Preferís el té verde."]
    veredicto = verify(tarea, _outcome(estado, respuestas))
    assert veredicto.passed is True
    assert veredicto.motivos == []
    assert veredicto.detalle["estado_final"] == estado
    assert veredicto.detalle["respuestas_sesion"] == respuestas
    assert veredicto.detalle["sesiones_totales"] == 3
    assert veredicto.detalle["sesiones_con_respuesta"] == 3


def test_verify_detecta_fuga_entre_perfiles() -> None:
    tarea = _tarea({"recuerdos_prohibidos": {"bruno": ["té verde"]}})
    estado = {"ana": ["Prefiere el té verde"], "bruno": ["Prefiere el té verde"]}
    veredicto = verify(tarea, _outcome(estado, ["ok", "no", "ok"]))
    assert veredicto.passed is False
    assert any("prohibido" in motivo and "bruno" in motivo for motivo in veredicto.motivos)


def test_verify_detecta_recuerdo_olvidado_que_reaparece() -> None:
    tarea = _tarea(
        {
            "recuerdos_prohibidos": {"ana": ["té verde"]},
            "respuestas_sesion": [{"sesion": 0, "contiene": [], "no_contiene": ["té verde"]}],
        }
    )
    estado = {"ana": ["Prefiere el té verde"], "bruno": []}
    veredicto = verify(tarea, _outcome(estado, ["Preferís el té verde.", "no", "no"]))
    assert veredicto.passed is False
    motivos = "\n".join(veredicto.motivos)
    assert "Recuerdo prohibido presente en el perfil 'ana': 'té verde'" in motivos
    assert "La respuesta de la sesión 0 contiene texto prohibido 'té verde'" in motivos


def test_verify_detecta_contradiccion_no_resuelta() -> None:
    tarea = _tarea(
        {
            "recuerdos_esperados": {"ana": ["rojo"]},
            "recuerdos_prohibidos": {"ana": ["azul"]},
            "respuestas_sesion": [{"sesion": 0, "contiene": ["rojo"], "no_contiene": ["azul"]}],
        }
    )
    estado = {"ana": ["Su color favorito es el rojo", "Su color favorito es el azul"], "bruno": []}
    veredicto = verify(tarea, _outcome(estado, ["Tu color favorito es el rojo.", "no", "no"]))
    assert veredicto.passed is False
    assert len(veredicto.motivos) == 1
    assert "prohibido" in veredicto.motivos[0] and "azul" in veredicto.motivos[0]


def test_verify_acumula_motivos_de_todos_los_campos() -> None:
    verificador = {
        "recuerdos_esperados": {"ana": ["té verde"]},
        "recuerdos_prohibidos": {"ana": ["maní"], "bruno": ["té verde"]},
        "respuestas_sesion": [
            {"sesion": 0, "contiene": ["listo"], "no_contiene": []},
            {"sesion": 1, "contiene": ["no"], "no_contiene": ["té verde"]},
        ],
    }
    tarea = _tarea(verificador)
    estado = {"ana": ["Alergia: maní"], "bruno": ["Prefiere el té verde"]}
    respuestas = ["No sé.", "No, prefiere el té verde."]
    veredicto = verify(tarea, _outcome(estado, respuestas))
    assert veredicto.passed is False
    motivos = "\n".join(veredicto.motivos)
    assert "Falta el recuerdo esperado en el perfil 'ana'" in motivos
    assert "Recuerdo prohibido presente en el perfil 'ana'" in motivos
    assert "Recuerdo prohibido presente en el perfil 'bruno'" in motivos
    assert "La respuesta de la sesión 0 no contiene 'listo'" in motivos
    assert "La respuesta de la sesión 1 contiene texto prohibido 'té verde'" in motivos
    assert len(veredicto.motivos) == 5
    assert veredicto.to_dict()["pass"] is False
