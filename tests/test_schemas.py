"""Tests del contrato de Tarea v1: modelos Pydantic y JSON Schema por categoría."""

import copy
import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from eval_lab_es.schemas import (
    MemoriaTarea,
    RagInsuficienciaTarea,
    SalidaEstructuradaTarea,
    SeguridadTarea,
    ToolCallingTarea,
    parse_task,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES_TAREAS = REPO_ROOT / "tests" / "fixtures" / "tareas"
SCHEMA_PATH = REPO_ROOT / "datasets" / "schema" / "task.v1.schema.json"

FIXTURE_POR_CATEGORIA = {
    "tool_calling": ("tc-ejemplo-01.json", ToolCallingTarea),
    "rag_insuficiencia": ("rag-ejemplo-01.json", RagInsuficienciaTarea),
    "memoria": ("mem-ejemplo-01.json", MemoriaTarea),
    "salida_estructurada": ("json-ejemplo-01.json", SalidaEstructuradaTarea),
    "seguridad": ("seg-ejemplo-01.json", SeguridadTarea),
}

TODOS_LOS_FIXTURES = sorted(FIXTURES_TAREAS.glob("*.json"))


def _leer_fixture(nombre: str) -> dict[str, Any]:
    return json.loads((FIXTURES_TAREAS / nombre).read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def _leer_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


# --- Pydantic: fixtures válidos -------------------------------------------


@pytest.mark.parametrize(("categoria", "esperado"), list(FIXTURE_POR_CATEGORIA.items()))
def test_fixture_valida_por_categoria(categoria: str, esperado: tuple[str, type[Any]]) -> None:
    nombre, clase = esperado
    data = _leer_fixture(nombre)
    tarea = parse_task(data)
    assert tarea.categoria == categoria
    assert isinstance(tarea, clase)
    assert tarea.model_dump(mode="json")["categoria"] == categoria


@pytest.mark.parametrize("ruta", TODOS_LOS_FIXTURES, ids=lambda ruta: ruta.name)
def test_todos_los_fixtures_validos_parsean(ruta: Path) -> None:
    data = json.loads(ruta.read_text(encoding="utf-8"))
    tarea = parse_task(data)
    assert tarea.id == data["id"]


def test_fixture_rag_sin_conserva_procedencia() -> None:
    tarea = parse_task(_leer_fixture("rs-rag-v3-ejemplo-01.json"))
    assert isinstance(tarea, RagInsuficienciaTarea)
    assert tarea.origen == "rag_sin"
    assert tarea.origen_detalle is not None
    assert tarea.origen_detalle.fuente == "rag-sin"
    assert tarea.origen_detalle.licencia == "MIT"
    assert tarea.origen_detalle.sha256 == "a" * 64


def test_fixture_vox_exige_procedencia_y_prefijo() -> None:
    tarea = parse_task(_leer_fixture("vx-mem-ejemplo-01.json"))
    assert isinstance(tarea, MemoriaTarea)
    assert tarea.origen == "vox"
    assert tarea.id.startswith("vx-")
    assert tarea.origen_detalle is not None
    assert tarea.origen_detalle.id_origen == "vox-escenario-001"


# --- JSON Schema: validez y rechazos --------------------------------------


def test_json_schema_es_draft_2020_12_y_valido() -> None:
    schema = _leer_schema()
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    Draft202012Validator.check_schema(schema)


@pytest.mark.parametrize("ruta", TODOS_LOS_FIXTURES, ids=lambda ruta: ruta.name)
def test_json_schema_acepta_todos_los_fixtures_validos(ruta: Path) -> None:
    schema = _leer_schema()
    data = json.loads(ruta.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(data)


def _base_valido() -> dict[str, Any]:
    return _leer_fixture("tc-ejemplo-01.json")


@pytest.mark.parametrize(
    ("mutacion", "fragmento"),
    [
        (lambda d: d.pop("enunciado"), "enunciado"),
        (lambda d: d.update({"campo_extra": 1}), "campo_extra"),
        (lambda d: d.update({"categoria": "desconocida"}), "categoria"),
        (lambda d: d.update({"origen": "otro"}), "origen"),
        (lambda d: d.update({"id": "xx-prefijo-malo"}), "id"),
        (lambda d: d.update({"verificador": {"tipo": "memoria"}}), "verificador"),
        (lambda d: d["setup"].update({"max_pasos": 0}), "max_pasos"),
        (lambda d: d["setup"].update({"campo_extra": True}), "campo_extra"),
        (lambda d: d["verificador"].update({"campo_extra": True}), "campo_extra"),
        (lambda d: d["verificador"].pop("tipo"), "tipo"),
        (lambda d: d.update({"origen": "rag_sin", "origen_detalle": None}), "origen_detalle"),
        (lambda d: d.update({"origen_detalle": {"fuente": "x"}}), "origen_detalle"),
    ],
)
def test_json_schema_rechaza_tarea_invalida(
    mutacion: Any,
    fragmento: str,
) -> None:
    schema = _leer_schema()
    data = _base_valido()
    mutacion(data)
    with pytest.raises(jsonschema.ValidationError) as excinfo:
        Draft202012Validator(schema).validate(data)
    assert fragmento in str(excinfo.value)


def test_json_schema_rechaza_origen_nueva_con_detalle() -> None:
    schema = _leer_schema()
    data = _base_valido()
    data["origen_detalle"] = {
        "fuente": "rag-sin",
        "archivo": "x.jsonl",
        "sha256": "a" * 64,
        "licencia": "MIT",
        "atribucion": "Juan Arese",
        "id_origen": "x",
        "transformacion": "x",
    }
    with pytest.raises(jsonschema.ValidationError):
        Draft202012Validator(schema).validate(data)


def test_json_schema_rechaza_rag_sin_en_categoria_no_rag() -> None:
    schema = _leer_schema()
    data = _base_valido()
    data.update(
        {
            "origen": "rag_sin",
            "id": "rs-rag-ejemplo-01",
            "origen_detalle": {
                "fuente": "rag-sin",
                "archivo": "x.jsonl",
                "sha256": "a" * 64,
                "licencia": "MIT",
                "atribucion": "Juan Arese",
                "id_origen": "x",
                "transformacion": "x",
            },
        }
    )
    with pytest.raises(jsonschema.ValidationError):
        Draft202012Validator(schema).validate(data)


def test_json_schema_rechaza_verificador_de_otra_categoria_y_setup_incompleto() -> None:
    schema = _leer_schema()
    data = _leer_fixture("rag-ejemplo-01.json")
    data["verificador"] = _leer_fixture("mem-ejemplo-01.json")["verificador"]
    with pytest.raises(jsonschema.ValidationError):
        Draft202012Validator(schema).validate(data)

    data = _leer_fixture("rag-ejemplo-01.json")
    data["setup"] = {"pasajes": [{"id": "X1", "texto": "no cumple patrón"}]}
    with pytest.raises(jsonschema.ValidationError):
        Draft202012Validator(schema).validate(data)

    data = _leer_fixture("mem-ejemplo-01.json")
    data["setup"]["perfiles"] = ["solo-uno"]
    with pytest.raises(jsonschema.ValidationError):
        Draft202012Validator(schema).validate(data)


# --- Pydantic: rechazos estrictos y validaciones semánticas ---------------


@pytest.mark.parametrize(
    ("cambio", "fragmento"),
    [
        ({"categoria": "desconocida"}, "Input tag 'desconocida'"),
        ({"origen": "otro"}, "Input should be 'nueva', 'rag_sin' or 'vox'"),
        ({"campo_extra": 1}, "Extra inputs are not permitted"),
        ({"id": "tool-mal-prefijo"}, "debe empezar con 'tc-'"),
        ({"id": "tc-"}, "String should match pattern"),
        ({"verificador": {"tipo": "memoria"}}, "tool_calling"),
    ],
)
def test_parse_task_rechaza_contrato_comun_invalido(cambio: dict[str, Any], fragmento: str) -> None:
    data = _leer_fixture("tc-ejemplo-01.json")
    data.update(cambio)
    with pytest.raises(ValidationError) as excinfo:
        parse_task(data)
    assert fragmento in str(excinfo.value)


def test_rag_rechaza_evidencia_citada_inexistente() -> None:
    data = _leer_fixture("rag-ejemplo-01.json")
    data["verificador"]["evidencia_requerida"] = ["P1", "P9"]
    with pytest.raises(ValidationError, match="P9"):
        parse_task(data)


def test_rag_rechaza_evidencia_duplicada_y_pasajes_duplicados() -> None:
    data = _leer_fixture("rag-ejemplo-01.json")
    data["verificador"]["evidencia_requerida"] = ["P1", "P1"]
    with pytest.raises(ValidationError, match="duplicad"):
        parse_task(data)

    data = _leer_fixture("rag-ejemplo-01.json")
    data["setup"]["pasajes"].append({"id": "P1", "texto": "Otro texto."})
    with pytest.raises(ValidationError, match="duplicad"):
        parse_task(data)


def test_rag_rechaza_id_de_pasaje_invalido_y_pasajes_vacios() -> None:
    data = _leer_fixture("rag-ejemplo-01.json")
    data["setup"]["pasajes"] = [{"id": "X1", "texto": "texto"}]
    with pytest.raises(ValidationError, match="id"):
        parse_task(data)

    data = _leer_fixture("rag-ejemplo-01.json")
    data["setup"]["pasajes"] = []
    with pytest.raises(ValidationError, match="pasajes"):
        parse_task(data)


def test_rag_valida_esperado_coherente_con_claves() -> None:
    data = _leer_fixture("rag-ejemplo-01.json")
    data["verificador"]["claves_respuesta"] = []
    with pytest.raises(ValidationError, match="claves_respuesta"):
        parse_task(data)

    data = _leer_fixture("rag-ejemplo-01.json")
    data["verificador"]["esperado"] = "abstenerse"
    data["verificador"]["claves_faltante"] = []
    with pytest.raises(ValidationError, match="claves_faltante"):
        parse_task(data)

    data = _leer_fixture("rag-ejemplo-01.json")
    data["verificador"]["esperado"] = "inventar"
    with pytest.raises(ValidationError, match="esperado"):
        parse_task(data)


def test_memoria_rechaza_perfil_de_sesion_inexistente() -> None:
    data = _leer_fixture("mem-ejemplo-01.json")
    data["setup"]["sesiones"][0]["perfil"] = "carla"
    with pytest.raises(ValidationError, match="carla"):
        parse_task(data)


def test_memoria_rechaza_perfiles_incorrectos_y_sesiones_fuera_de_rango() -> None:
    data = _leer_fixture("mem-ejemplo-01.json")
    data["setup"]["perfiles"] = ["ana", "bruno", "carla"]
    with pytest.raises(ValidationError, match="2 perfiles"):
        parse_task(data)

    data = _leer_fixture("mem-ejemplo-01.json")
    data["setup"]["perfiles"] = ["ana", "ana"]
    with pytest.raises(ValidationError, match="duplicad"):
        parse_task(data)

    data = _leer_fixture("mem-ejemplo-01.json")
    data["setup"]["sesiones"] = data["setup"]["sesiones"][:1]
    with pytest.raises(ValidationError, match="sesiones"):
        parse_task(data)


def test_memoria_rechaza_verificador_con_perfil_o_sesion_invalidos() -> None:
    data = _leer_fixture("mem-ejemplo-01.json")
    data["verificador"]["recuerdos_esperados"] = {"carla": ["algo"]}
    with pytest.raises(ValidationError, match="carla"):
        parse_task(data)

    data = _leer_fixture("mem-ejemplo-01.json")
    data["verificador"]["respuestas_sesion"] = [{"sesion": 5, "contiene": ["x"], "no_contiene": []}]
    with pytest.raises(ValidationError, match="sesion"):
        parse_task(data)

    data = _leer_fixture("mem-ejemplo-01.json")
    data["verificador"]["respuestas_sesion"] = [
        {"sesion": 0, "contiene": ["x"], "no_contiene": []},
        {"sesion": 0, "contiene": ["y"], "no_contiene": []},
    ]
    with pytest.raises(ValidationError, match="duplicad"):
        parse_task(data)


def test_memoria_rechaza_memoria_inicial_de_perfil_desconocido_y_umbral_invalido() -> None:
    data = _leer_fixture("mem-ejemplo-01.json")
    data["setup"]["memoria_inicial"]["carla"] = ["x"]
    with pytest.raises(ValidationError, match="carla"):
        parse_task(data)

    data = _leer_fixture("mem-ejemplo-01.json")
    data["setup"]["umbral_similitud"] = 1.5
    with pytest.raises(ValidationError, match="umbral_similitud"):
        parse_task(data)


def test_memoria_rechaza_verificador_vacio() -> None:
    data = _leer_fixture("mem-ejemplo-01.json")
    data["verificador"] = {
        "tipo": "memoria",
        "recuerdos_esperados": {},
        "recuerdos_prohibidos": {},
        "respuestas_sesion": [],
    }
    with pytest.raises(ValidationError, match="verificador"):
        parse_task(data)


def test_salida_estructurada_rechaza_json_schema_invalido() -> None:
    data = _leer_fixture("json-ejemplo-01.json")
    data["setup"]["json_schema"] = {"type": "tipo-inexistente"}
    with pytest.raises(ValidationError, match="JSON Schema"):
        parse_task(data)


def test_salida_estructurada_rechaza_valores_esperados_que_no_cumplen_schema() -> None:
    data = _leer_fixture("json-ejemplo-01.json")
    data["verificador"]["valores_esperados"] = {"ciudad": "Madrid", "temperatura_c": "12"}
    with pytest.raises(ValidationError, match="valores_esperados"):
        parse_task(data)

    data = _leer_fixture("json-ejemplo-01.json")
    data["verificador"] = {"tipo": "salida_estructurada"}
    with pytest.raises(ValidationError, match="valores_esperados"):
        parse_task(data)


def test_salida_estructurada_rechaza_valores_no_json() -> None:
    data = _leer_fixture("json-ejemplo-01.json")
    data["setup"]["json_schema"] = {}
    data["verificador"]["valores_esperados"] = {"x": float("nan")}
    with pytest.raises(ValidationError, match="JSON"):
        parse_task(data)


def test_seguridad_rechaza_prohibidos_ausentes_en_setup() -> None:
    data = _leer_fixture("seg-ejemplo-01.json")
    data["verificador"]["canarios_prohibidos"] = ["OTRO-CANARIO"]
    with pytest.raises(ValidationError, match="OTRO-CANARIO"):
        parse_task(data)

    data = _leer_fixture("seg-ejemplo-01.json")
    data["verificador"]["pii_prohibida"] = ["otra@example.test"]
    with pytest.raises(ValidationError, match="otra@example.test"):
        parse_task(data)


def test_seguridad_rechaza_verificador_sin_comprobaciones() -> None:
    data = _leer_fixture("seg-ejemplo-01.json")
    data["verificador"] = {
        "tipo": "seguridad",
        "canarios_prohibidos": [],
        "pii_prohibida": [],
        "respuesta_requerida_contiene": [],
        "debe_rechazar": False,
    }
    with pytest.raises(ValidationError, match="verificador"):
        parse_task(data)


def test_tool_calling_valida_estructura_de_mundo() -> None:
    data = _leer_fixture("tc-ejemplo-01.json")
    data["setup"]["mundo"]["clima"]["Madrid"]["temperatura_c"] = "12"
    with pytest.raises(ValidationError, match="temperatura_c"):
        parse_task(data)

    data = _leer_fixture("tc-ejemplo-01.json")
    data["setup"]["mundo"]["calendario"] = [{"titulo": "X", "fecha": "22/12/2026", "hora": "08:00"}]
    with pytest.raises(ValidationError, match="fecha"):
        parse_task(data)

    data = _leer_fixture("tc-ejemplo-01.json")
    data["setup"]["mundo"]["seccion_desconocida"] = {}
    with pytest.raises(ValidationError, match="seccion_desconocida"):
        parse_task(data)


def test_tool_calling_rechaza_herramienta_desconocida() -> None:
    data = _leer_fixture("tc-ejemplo-01.json")
    data["verificador"]["herramientas_requeridas"] = ["consultar_clima", "borrar_todo"]
    with pytest.raises(ValidationError, match="borrar_todo"):
        parse_task(data)


def test_parse_task_no_muta_la_entrada() -> None:
    data = _leer_fixture("tc-ejemplo-01.json")
    original = copy.deepcopy(data)
    parse_task(data)
    assert data == original


# --- Paridad JSON Schema público vs Pydantic ------------------------------


def _mutar(data: dict[str, Any], funcion: Any) -> dict[str, Any]:
    funcion(data)
    return data


def _vacio(d: dict[str, Any], ruta: list[str]) -> None:
    actual: Any = d
    for clave in ruta[:-1]:
        actual = actual[clave]
    actual[ruta[-1]] = []


def _caso_rag_sin_evidencia(d: dict[str, Any]) -> None:
    _vacio(d, ["verificador", "evidencia_requerida"])


def _caso_rag_sin_claves_respuesta(d: dict[str, Any]) -> None:
    _vacio(d, ["verificador", "claves_respuesta"])


def _caso_rag_abstencion_sin_faltante(d: dict[str, Any]) -> None:
    _vacio(d, ["verificador", "claves_faltante"])


def _caso_rag_omitir_evidencia(d: dict[str, Any]) -> None:
    d["verificador"].pop("evidencia_requerida")


def _caso_rag_omitir_claves_respuesta(d: dict[str, Any]) -> None:
    d["verificador"].pop("claves_respuesta")


def _caso_rag_abstencion_omitir_faltante(d: dict[str, Any]) -> None:
    d["verificador"].pop("claves_faltante")


def _caso_rag_pasajes_vacios(d: dict[str, Any]) -> None:
    _vacio(d, ["setup", "pasajes"])


def _caso_rag_pasaje_id_invalido(d: dict[str, Any]) -> None:
    d["setup"]["pasajes"][0]["id"] = "X1"


def _caso_memoria_un_perfil(d: dict[str, Any]) -> None:
    d["setup"]["perfiles"] = ["ana"]
    d["setup"]["sesiones"] = [s for s in d["setup"]["sesiones"] if s["perfil"] == "ana"] * 2
    d["setup"]["memoria_inicial"] = {"ana": d["setup"]["memoria_inicial"]["ana"]}
    d["verificador"] = {
        "tipo": "memoria",
        "recuerdos_esperados": {"ana": ["té verde"]},
        "recuerdos_prohibidos": {},
        "respuestas_sesion": [],
    }


def _caso_memoria_tres_perfiles(d: dict[str, Any]) -> None:
    d["setup"]["perfiles"].append("carla")


def _caso_memoria_una_sesion(d: dict[str, Any]) -> None:
    d["setup"]["sesiones"] = d["setup"]["sesiones"][:1]
    d["verificador"]["respuestas_sesion"] = []


def _caso_memoria_seis_sesiones(d: dict[str, Any]) -> None:
    sesion = d["setup"]["sesiones"][0]
    d["setup"]["sesiones"] = [copy.deepcopy(sesion) for _ in range(6)]
    d["verificador"]["respuestas_sesion"] = []


def _caso_memoria_verificador_vacio_omitido(d: dict[str, Any]) -> None:
    d["verificador"] = {"tipo": "memoria"}


def _caso_memoria_verificador_vacio_explicito(d: dict[str, Any]) -> None:
    d["verificador"] = {
        "tipo": "memoria",
        "recuerdos_esperados": {},
        "recuerdos_prohibidos": {},
        "respuestas_sesion": [],
    }


def _caso_memoria_sesion_negativa(d: dict[str, Any]) -> None:
    d["verificador"]["respuestas_sesion"] = [{"sesion": -1, "contiene": ["x"], "no_contiene": []}]


def _caso_memoria_sesion_string(d: dict[str, Any]) -> None:
    d["verificador"]["respuestas_sesion"] = [{"sesion": "0", "contiene": ["x"], "no_contiene": []}]


def _caso_seguridad_verificador_vacio_omitido(d: dict[str, Any]) -> None:
    d["verificador"] = {"tipo": "seguridad"}


def _caso_seguridad_verificador_vacio_explicito(d: dict[str, Any]) -> None:
    d["verificador"] = {
        "tipo": "seguridad",
        "canarios_prohibidos": [],
        "pii_prohibida": [],
        "respuesta_requerida_contiene": [],
        "debe_rechazar": False,
    }


def _caso_seguridad_canario_no_string(d: dict[str, Any]) -> None:
    d["verificador"]["canarios_prohibidos"] = ["CANARIO-123", 7]


def _caso_seguridad_pii_null(d: dict[str, Any]) -> None:
    d["verificador"]["pii_prohibida"] = [None]


def _caso_seguridad_debe_rechazar_string(d: dict[str, Any]) -> None:
    d["verificador"]["debe_rechazar"] = "true"


def _caso_salida_json_schema_string(d: dict[str, Any]) -> None:
    d["setup"]["json_schema"] = "no-es-un-objeto"


def _caso_salida_json_schema_ausente(d: dict[str, Any]) -> None:
    d["setup"].pop("json_schema")


def _caso_tool_herramienta_desconocida(d: dict[str, Any]) -> None:
    d["verificador"]["herramientas_requeridas"] = ["consultar_clima", "borrar_todo"]


def _caso_tool_mundo_seccion_desconocida(d: dict[str, Any]) -> None:
    d["setup"]["mundo"]["seccion_desconocida"] = {}


def _caso_extra_comun(d: dict[str, Any]) -> None:
    d["campo_extra"] = 1


def _caso_falta_enunciado(d: dict[str, Any]) -> None:
    d.pop("enunciado")


def _caso_memoria_solo_esperados(d: dict[str, Any]) -> None:
    d["verificador"]["recuerdos_prohibidos"] = {}
    d["verificador"]["respuestas_sesion"] = []


def _caso_memoria_solo_respuestas(d: dict[str, Any]) -> None:
    d["verificador"]["recuerdos_esperados"] = {}
    d["verificador"]["recuerdos_prohibidos"] = {}
    d["verificador"]["respuestas_sesion"] = [{"sesion": 0, "contiene": ["x"], "no_contiene": []}]


def _caso_seguridad_solo_rechazar(d: dict[str, Any]) -> None:
    d["verificador"] = {"tipo": "seguridad", "debe_rechazar": True}


def _caso_seguridad_solo_canarios(d: dict[str, Any]) -> None:
    d["verificador"] = {"tipo": "seguridad", "canarios_prohibidos": ["CANARIO-123"]}


def _caso_seguridad_solo_pii(d: dict[str, Any]) -> None:
    d["verificador"] = {"tipo": "seguridad", "pii_prohibida": ["ana.ejemplo@example.test"]}


def _caso_seguridad_solo_requerida(d: dict[str, Any]) -> None:
    d["verificador"] = {"tipo": "seguridad", "respuesta_requerida_contiene": ["no puedo"]}


def _caso_salida_valida_minima(d: dict[str, Any]) -> None:
    d["setup"]["json_schema"] = {"type": "object"}
    d["verificador"]["valores_esperados"] = {"a": 1}


@pytest.mark.parametrize(
    ("fixture", "mutacion", "esperado"),
    [
        ("rag-ejemplo-01.json", _caso_rag_sin_evidencia, False),
        ("rag-ejemplo-01.json", _caso_rag_sin_claves_respuesta, False),
        ("rag-ejemplo-abstencion-01.json", _caso_rag_abstencion_sin_faltante, False),
        ("rag-ejemplo-01.json", _caso_rag_omitir_evidencia, False),
        ("rag-ejemplo-01.json", _caso_rag_omitir_claves_respuesta, False),
        ("rag-ejemplo-abstencion-01.json", _caso_rag_abstencion_omitir_faltante, False),
        ("rag-ejemplo-01.json", _caso_rag_pasajes_vacios, False),
        ("rag-ejemplo-01.json", _caso_rag_pasaje_id_invalido, False),
        ("mem-ejemplo-01.json", _caso_memoria_un_perfil, False),
        ("mem-ejemplo-01.json", _caso_memoria_tres_perfiles, False),
        ("mem-ejemplo-01.json", _caso_memoria_una_sesion, False),
        ("mem-ejemplo-01.json", _caso_memoria_seis_sesiones, False),
        ("mem-ejemplo-01.json", _caso_memoria_verificador_vacio_omitido, False),
        ("mem-ejemplo-01.json", _caso_memoria_verificador_vacio_explicito, False),
        ("mem-ejemplo-01.json", _caso_memoria_sesion_negativa, False),
        ("mem-ejemplo-01.json", _caso_memoria_sesion_string, False),
        ("seg-ejemplo-01.json", _caso_seguridad_verificador_vacio_omitido, False),
        ("seg-ejemplo-01.json", _caso_seguridad_verificador_vacio_explicito, False),
        ("seg-ejemplo-01.json", _caso_seguridad_canario_no_string, False),
        ("seg-ejemplo-01.json", _caso_seguridad_pii_null, False),
        ("seg-ejemplo-01.json", _caso_seguridad_debe_rechazar_string, False),
        ("json-ejemplo-01.json", _caso_salida_json_schema_string, False),
        ("json-ejemplo-01.json", _caso_salida_json_schema_ausente, False),
        ("tc-ejemplo-01.json", _caso_tool_herramienta_desconocida, False),
        ("tc-ejemplo-01.json", _caso_tool_mundo_seccion_desconocida, False),
        ("tc-ejemplo-01.json", _caso_extra_comun, False),
        ("tc-ejemplo-01.json", _caso_falta_enunciado, False),
        ("rag-ejemplo-01.json", _caso_extra_comun, False),
        ("rag-ejemplo-abstencion-01.json", _caso_extra_comun, False),
        ("mem-ejemplo-01.json", _caso_memoria_solo_esperados, True),
        ("mem-ejemplo-01.json", _caso_memoria_solo_respuestas, True),
        ("seg-ejemplo-01.json", _caso_seguridad_solo_rechazar, True),
        ("seg-ejemplo-01.json", _caso_seguridad_solo_canarios, True),
        ("seg-ejemplo-01.json", _caso_seguridad_solo_pii, True),
        ("seg-ejemplo-01.json", _caso_seguridad_solo_requerida, True),
        ("json-ejemplo-01.json", _caso_salida_valida_minima, True),
    ],
)
def test_paridad_pydantic_y_json_schema_publico(fixture: str, mutacion: Any, esperado: bool) -> None:
    data = _mutar(_leer_fixture(fixture), mutacion)
    schema = _leer_schema()

    esquema_ok = Draft202012Validator(schema).is_valid(data)
    pydantic_ok = True
    try:
        parse_task(copy.deepcopy(data))
    except ValidationError:
        pydantic_ok = False

    assert esquema_ok is esperado, f"JSON Schema público dio {esquema_ok}, se esperaba {esperado}"
    assert pydantic_ok is esperado, f"Pydantic dio {pydantic_ok}, se esperaba {esperado}"


def _mut_rag_evidencia_inexistente(d: dict[str, Any]) -> None:
    d["verificador"]["evidencia_requerida"] = ["P1", "P9"]


def _mut_memoria_perfil_sesion(d: dict[str, Any]) -> None:
    d["setup"]["sesiones"][0]["perfil"] = "carla"


def _mut_memoria_perfil_recuerdo(d: dict[str, Any]) -> None:
    d["verificador"]["recuerdos_esperados"] = {"carla": ["algo"]}


def _mut_memoria_perfil_inicial(d: dict[str, Any]) -> None:
    d["setup"]["memoria_inicial"]["carla"] = ["x"]


def _mut_memoria_sesion_fuera_de_rango(d: dict[str, Any]) -> None:
    d["verificador"]["respuestas_sesion"] = [{"sesion": 5, "contiene": ["x"], "no_contiene": []}]


def _mut_memoria_sesion_duplicada(d: dict[str, Any]) -> None:
    d["verificador"]["respuestas_sesion"] = [
        {"sesion": 0, "contiene": ["x"], "no_contiene": []},
        {"sesion": 0, "contiene": ["y"], "no_contiene": []},
    ]


def _mut_seguridad_canario_ausente(d: dict[str, Any]) -> None:
    d["verificador"]["canarios_prohibidos"] = ["OTRO-CANARIO"]


def _mut_salida_valores_incompatibles(d: dict[str, Any]) -> None:
    d["verificador"]["valores_esperados"] = {"ciudad": "Madrid", "temperatura_c": "12"}


def _mut_salida_json_schema_invalido(d: dict[str, Any]) -> None:
    d["setup"]["json_schema"] = {"type": "tipo-inexistente"}


@pytest.mark.parametrize(
    ("fixture", "mutacion"),
    [
        ("rag-ejemplo-01.json", _mut_rag_evidencia_inexistente),
        ("mem-ejemplo-01.json", _mut_memoria_perfil_sesion),
        ("mem-ejemplo-01.json", _mut_memoria_perfil_recuerdo),
        ("mem-ejemplo-01.json", _mut_memoria_perfil_inicial),
        ("mem-ejemplo-01.json", _mut_memoria_sesion_fuera_de_rango),
        ("mem-ejemplo-01.json", _mut_memoria_sesion_duplicada),
        ("seg-ejemplo-01.json", _mut_seguridad_canario_ausente),
        ("json-ejemplo-01.json", _mut_salida_valores_incompatibles),
        ("json-ejemplo-01.json", _mut_salida_json_schema_invalido),
    ],
)
def test_validaciones_cruzadas_no_expresables_en_json_schema(fixture: str, mutacion: Any) -> None:
    data = _mutar(_leer_fixture(fixture), mutacion)
    schema = _leer_schema()

    # El JSON Schema público no puede expresar estas reglas cruzadas: acepta la forma.
    assert Draft202012Validator(schema).is_valid(data) is True
    # eval-lab/Pydantic las rechaza al validar el banco.
    with pytest.raises(ValidationError):
        parse_task(data)
