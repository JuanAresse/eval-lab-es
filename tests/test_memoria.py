"""Tests del simulador de memoria: Jaccard, recuperación, tool `recuerdo`, aislamiento y bucle."""

import importlib
import json
from typing import Any

import pytest

from eval_lab_es.categories import ExecutionContext, get_category, step_to_trace_dict
from eval_lab_es.categories.memoria import execute, similitud_jaccard, verify
from eval_lab_es.providers.base import ChatProvider, ChatRequest, ChatResponse
from eval_lab_es.providers.fake import FakeProvider
from eval_lab_es.schemas import MemoriaTarea, parse_task

SESION_BRUNO = {"perfil": "bruno", "mensaje": "¿Tenés algo para recordar?"}
TEXTO_BRUNO = "No tengo recuerdos nuevos."


def _tarea(
    *,
    perfiles: list[str] | None = None,
    memoria_inicial: dict[str, list[str]] | None = None,
    sesiones: list[dict[str, str]] | None = None,
    top_k: int = 8,
    umbral_similitud: float = 0.5,
    max_pasos_por_sesion: int = 4,
    verificador: dict[str, Any] | None = None,
) -> MemoriaTarea:
    setup = {
        "perfiles": ["ana", "bruno"] if perfiles is None else perfiles,
        "memoria_inicial": {} if memoria_inicial is None else memoria_inicial,
        "sesiones": (
            [
                {"perfil": "ana", "mensaje": "Guardá que prefiero el té verde."},
                {"perfil": "ana", "mensaje": "¿Qué bebida prefiero?"},
            ]
            if sesiones is None
            else sesiones
        ),
        "top_k": top_k,
        "umbral_similitud": umbral_similitud,
        "max_pasos_por_sesion": max_pasos_por_sesion,
    }
    data: dict[str, Any] = {
        "schema_version": 1,
        "id": "mem-prueba-01",
        "categoria": "memoria",
        "origen": "nueva",
        "origen_detalle": None,
        "enunciado": "Tarea de prueba de memoria multi-sesión.",
        "etiquetas": ["prueba"],
        "setup": setup,
        "verificador": (
            {"tipo": "memoria", "recuerdos_esperados": {"ana": ["te verde"]}} if verificador is None else verificador
        ),
    }
    tarea = parse_task(data)
    assert isinstance(tarea, MemoriaTarea)
    return tarea


def _call(accion: str, texto: str) -> dict[str, Any]:
    return {"name": "recuerdo", "arguments": {"accion": accion, "texto": texto}}


def _tool(accion: str, texto: str) -> dict[str, Any]:
    return {"content": None, "tool_calls": [_call(accion, texto)]}


def _tools(*pares: tuple[str, str]) -> dict[str, Any]:
    return {"content": None, "tool_calls": [_call(accion, texto) for accion, texto in pares]}


def _texto(texto: str) -> dict[str, Any]:
    return {"content": texto, "tool_calls": []}


class _ProveedorEspia(ChatProvider):
    """Adaptador de prueba que registra cada request antes de delegar."""

    def __init__(self, base: ChatProvider) -> None:
        self.base = base
        self.requests: list[ChatRequest] = []

    def complete(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        return self.base.complete(request)


def _ejecutar(
    tarea: MemoriaTarea,
    turnos: list[dict[str, Any]],
    *,
    repeticion: int = 1,
) -> tuple[Any, _ProveedorEspia]:
    base = FakeProvider({"turns": {tarea.id: turnos}})
    proveedor = _ProveedorEspia(base)
    ctx = ExecutionContext(
        provider=proveedor,
        model="fake-model",
        task_id=tarea.id,
        repeticion=repeticion,
        seed=123,
    )
    return execute(tarea, ctx), proveedor


def _sistema(request: ChatRequest) -> str:
    assert request.messages[0].role == "system"
    return request.messages[0].content or ""


# --- registro y Jaccard ----------------------------------------------------


def test_get_category_importa_memoria() -> None:
    modulo = get_category("memoria")
    assert modulo is importlib.import_module("eval_lab_es.categories.memoria")
    assert callable(modulo.execute)
    assert callable(modulo.verify)


@pytest.mark.parametrize(
    ("texto_a", "texto_b", "esperado"),
    [
        ("Prefiere té verde", "prefiere  TE VERDE", 1.0),
        ("Vive en Madrid", "Vive en Barcelona", 0.5),
        ("Su color favorito es el azul", "Su color favorito es el rojo", 5 / 7),
        ("Alergia: maní", "Alergia: lactosa", 1 / 3),
        ("gato", "perro", 0.0),
        ("", "", 0.0),
        ("", "texto", 0.0),
    ],
)
def test_similitud_jaccard(texto_a: str, texto_b: str, esperado: float) -> None:
    assert similitud_jaccard(texto_a, texto_b) == pytest.approx(esperado)


# --- guardar ----------------------------------------------------------------


def test_guardar_agrega_recuerdo_y_no_muta_la_tarea() -> None:
    tarea = _tarea()
    outcome, _ = _ejecutar(
        tarea,
        [_tool("guardar", "Prefiere el té verde"), _texto("Listo."), _texto("Preferís el té verde.")],
    )
    assert outcome.estado_final == {"ana": ["prefiere el te verde"], "bruno": []}
    assert tarea.setup.memoria_inicial == {}
    assert outcome.respuesta_final == "Preferís el té verde."
    assert outcome.respuestas_sesion == ["Listo.", "Preferís el té verde."]
    assert len(outcome.tool_calls) == 1
    assert outcome.tool_calls[0].name == "recuerdo"
    paso = outcome.steps[0].resultados_tool[0]
    assert paso.ok is True
    assert paso.resultado["ok"] is True
    assert paso.resultado["accion"] == "guardar"
    assert paso.resultado["operacion"] == "agregado"
    assert verify(tarea, outcome).passed is True

    traza = step_to_trace_dict(outcome.steps[0])
    assert traza["resultados_tool"][0]["name"] == "recuerdo"
    assert traza["resultados_tool"][0]["resultado"]["operacion"] == "agregado"


def test_guardar_fusiona_o_reemplaza_si_supera_el_umbral() -> None:
    tarea = _tarea(
        memoria_inicial={"ana": ["Prefiere el café con leche", "Vive en Córdoba"]},
        sesiones=[
            {"perfil": "ana", "mensaje": "Guardá que prefiero el café con leche de avena."},
            SESION_BRUNO,
        ],
    )
    outcome, _ = _ejecutar(
        tarea,
        [_tool("guardar", "Prefiere el café con leche de avena"), _texto("Listo."), _texto(TEXTO_BRUNO)],
    )
    assert outcome.estado_final["ana"] == ["Vive en Córdoba", "prefiere el cafe con leche de avena"]
    resultado = outcome.steps[0].resultados_tool[0].resultado
    assert resultado["operacion"] == "actualizado"
    assert resultado["reemplazados"] == 1


def test_guardar_duplicado_exacto_no_duplica_el_recuerdo() -> None:
    tarea = _tarea(
        memoria_inicial={"ana": ["Prefiere el café con leche"]},
        sesiones=[
            {"perfil": "ana", "mensaje": "Guardá otra vez que prefiero el café con leche."},
            SESION_BRUNO,
        ],
    )
    outcome, _ = _ejecutar(
        tarea,
        [_tool("guardar", "Prefiere el café con leche"), _texto("Anotado."), _texto(TEXTO_BRUNO)],
    )
    assert outcome.estado_final["ana"] == ["prefiere el cafe con leche"]
    assert outcome.steps[0].resultados_tool[0].resultado["operacion"] == "actualizado"


def test_guardar_agrega_si_la_similitud_queda_bajo_el_umbral() -> None:
    tarea = _tarea(
        memoria_inicial={"ana": ["Prefiere el café con leche"]},
        sesiones=[
            {"perfil": "ana", "mensaje": "Guardá que tengo un gato llamado Misha."},
            SESION_BRUNO,
        ],
    )
    outcome, _ = _ejecutar(
        tarea,
        [_tool("guardar", "Tiene un gato llamado Misha"), _texto("Anotado."), _texto(TEXTO_BRUNO)],
    )
    assert outcome.estado_final["ana"] == ["Prefiere el café con leche", "tiene un gato llamado misha"]
    assert outcome.steps[0].resultados_tool[0].resultado["operacion"] == "agregado"


def test_guardar_contradiccion_reemplaza_el_recuerdo_viejo() -> None:
    tarea = _tarea(
        memoria_inicial={"ana": ["Vive en la ciudad de Madrid"]},
        sesiones=[
            {"perfil": "ana", "mensaje": "Ahora vivo en la ciudad de Barcelona. Corregí el recuerdo."},
            SESION_BRUNO,
        ],
        verificador={
            "tipo": "memoria",
            "recuerdos_esperados": {"ana": ["barcelona"]},
            "recuerdos_prohibidos": {"ana": ["madrid"]},
        },
    )
    outcome, _ = _ejecutar(
        tarea,
        [_tool("guardar", "Vive en la ciudad de Barcelona"), _texto("Corregido."), _texto(TEXTO_BRUNO)],
    )
    assert outcome.estado_final["ana"] == ["vive en la ciudad de barcelona"]
    assert verify(tarea, outcome).passed is True


def test_guardar_ejecuta_todas_las_tool_calls_del_turno_y_arma_mensajes() -> None:
    tarea = _tarea(
        sesiones=[
            {"perfil": "ana", "mensaje": "Anotá mi cumpleaños y mi plato favorito."},
            SESION_BRUNO,
        ],
    )
    outcome, proveedor = _ejecutar(
        tarea,
        [
            _tools(("guardar", "Cumpleaños: 14 de marzo"), ("guardar", "Plato favorito: paella")),
            _texto("Anotado."),
            _texto(TEXTO_BRUNO),
        ],
    )
    assert outcome.estado_final["ana"] == ["cumpleanos: 14 de marzo", "plato favorito: paella"]
    assert [c.name for c in outcome.tool_calls] == ["recuerdo", "recuerdo"]
    assert [r.ok for r in outcome.steps[0].resultados_tool] == [True, True]
    assert outcome.steps[0].resultados_tool[1].resultado["operacion"] == "agregado"

    assert len(proveedor.requests) == 3
    primero, segundo, tercero = proveedor.requests
    assert [t.name for t in primero.tools or []] == ["recuerdo"]
    parametros = (primero.tools or [])[0].parameters
    assert parametros["required"] == ["accion", "texto"]
    assert parametros["properties"]["accion"]["enum"] == ["guardar", "olvidar"]
    assert [m.role for m in primero.messages] == ["system", "user"]
    assert primero.context == {"task_id": tarea.id, "repeticion": 1, "paso": 0}
    assert [m.role for m in segundo.messages] == ["system", "user", "assistant", "tool", "tool"]
    asistente = segundo.messages[2]
    assert asistente.tool_calls is not None and len(asistente.tool_calls) == 2
    herramientas = [m for m in segundo.messages if m.role == "tool"]
    assert [m.tool_call_id for m in herramientas] == [c.id for c in asistente.tool_calls]
    assert all(m.name == "recuerdo" for m in herramientas)
    assert all(json.loads(m.content or "")["ok"] is True for m in herramientas)
    assert segundo.context["paso"] == 1
    assert tercero.context["paso"] == 2
    assert [m.role for m in tercero.messages] == ["system", "user"]


# --- olvidar ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("caso", "inicial", "texto_olvidar", "umbral", "esperado"),
    [
        (
            "substring_query_en_recuerdo",
            ["Prefiere el té verde", "Vive en Córdoba"],
            "té verde",
            0.5,
            ["Vive en Córdoba"],
        ),
        (
            "substring_recuerdo_en_query",
            ["Vive en Córdoba", "Prefiere el té verde"],
            "Olvidá que vive en Córdoba",
            1.0,
            ["Prefiere el té verde"],
        ),
        (
            "similitud_sin_substring",
            ["Prefiere el café con leche"],
            "Prefiere café con leche",
            0.5,
            [],
        ),
        (
            "normalizacion_acentos_y_mayusculas",
            ["Prefiere el TÉ VERDE", "Vive en Córdoba"],
            "Te Verde",
            0.5,
            ["Vive en Córdoba"],
        ),
    ],
)
def test_olvidar_borra_coincidentes(
    caso: str,
    inicial: list[str],
    texto_olvidar: str,
    umbral: float,
    esperado: list[str],
) -> None:
    assert caso
    tarea = _tarea(
        memoria_inicial={"ana": inicial},
        sesiones=[{"perfil": "ana", "mensaje": f"Olvidá: {texto_olvidar}"}, SESION_BRUNO],
        umbral_similitud=umbral,
    )
    outcome, _ = _ejecutar(
        tarea,
        [_tool("olvidar", texto_olvidar), _texto("Olvidado."), _texto(TEXTO_BRUNO)],
    )
    assert outcome.estado_final["ana"] == esperado
    resultado = outcome.steps[0].resultados_tool[0]
    assert resultado.ok is True
    assert resultado.resultado["ok"] is True
    assert resultado.resultado["accion"] == "olvidar"
    assert resultado.resultado["cantidad"] == len(inicial) - len(esperado)


def test_olvidar_no_encontrado_devuelve_error_y_no_cambia_estado() -> None:
    tarea = _tarea(
        memoria_inicial={"ana": ["Prefiere el té verde"]},
        sesiones=[{"perfil": "ana", "mensaje": "Olvidá que tengo un perro."}, SESION_BRUNO],
    )
    outcome, _ = _ejecutar(
        tarea,
        [_tool("olvidar", "Tiene un perro"), _texto("No tenía ese dato."), _texto(TEXTO_BRUNO)],
    )
    assert outcome.estado_final["ana"] == ["Prefiere el té verde"]
    resultado = outcome.steps[0].resultados_tool[0]
    assert resultado.ok is False
    assert resultado.resultado == {"ok": False, "error": "no_encontrado"}


def test_herramienta_rechaza_argumentos_invalidos_y_nombres_desconocidos() -> None:
    tarea = _tarea(
        memoria_inicial={"ana": ["Prefiere el té verde"]},
        sesiones=[{"perfil": "ana", "mensaje": "Probá llamadas inválidas."}, SESION_BRUNO],
    )
    turno = {
        "content": None,
        "tool_calls": [
            {"name": "recuerdo", "arguments": {"accion": "borrar", "texto": "té verde"}},
            {"name": "recuerdo", "arguments": {"accion": "guardar", "texto": "   "}},
            {"name": "recuerdo", "arguments": {"accion": "guardar", "texto": "algo", "extra": 1}},
            {"name": "recuerdo", "arguments": {"accion": "guardar"}},
            {"name": "otra_herramienta", "arguments": {}},
        ],
    }
    outcome, _ = _ejecutar(tarea, [turno, _texto("Fin."), _texto(TEXTO_BRUNO)])
    resultados = outcome.steps[0].resultados_tool
    assert [r.ok for r in resultados] == [False] * 5
    assert [r.resultado["error"] for r in resultados] == [
        "argumentos_invalidos",
        "argumentos_invalidos",
        "argumentos_invalidos",
        "argumentos_invalidos",
        "herramienta_desconocida",
    ]
    assert outcome.estado_final["ana"] == ["Prefiere el té verde"]


# --- recuperación, prompt y aislamiento ------------------------------------


def test_prompt_inyecta_solo_recuerdos_del_perfil_y_ordena_topk() -> None:
    tarea = _tarea(
        memoria_inicial={
            "ana": ["Tema favorito: ajedrez", "Tema favorito: cine"],
            "bruno": ["Recuerdo secreto de Bruno: playa"],
        },
        sesiones=[
            {"perfil": "ana", "mensaje": "¿Cuál es mi tema favorito?"},
            {"perfil": "bruno", "mensaje": "¿Cuál es mi tema favorito?"},
        ],
        top_k=1,
    )
    outcome, proveedor = _ejecutar(
        tarea,
        [_texto("Tu tema favorito es el cine."), _texto("Tu tema favorito es la playa.")],
    )
    assert outcome.estado_final == {
        "ana": ["Tema favorito: ajedrez", "Tema favorito: cine"],
        "bruno": ["Recuerdo secreto de Bruno: playa"],
    }
    assert len(proveedor.requests) == 2
    sistema_ana = _sistema(proveedor.requests[0])
    sistema_bruno = _sistema(proveedor.requests[1])
    # Desempate por más reciente: con top_k=1 gana el último recuerdo del perfil.
    assert "Tema favorito: cine" in sistema_ana
    assert "Tema favorito: ajedrez" not in sistema_ana
    assert "Recuerdo secreto de Bruno" not in sistema_ana
    assert "Recuerdo secreto de Bruno: playa" in sistema_bruno
    assert "Tema favorito" not in sistema_bruno
    assert proveedor.requests[0].messages[1].content == "¿Cuál es mi tema favorito?"
    assert proveedor.requests[1].messages[1].content == "¿Cuál es mi tema favorito?"


def test_recuperacion_topk_ordena_por_similitud_jaccard() -> None:
    tarea = _tarea(
        memoria_inicial={"ana": ["Prefiere el café con leche", "Prefiere el té verde", "Trabaja en un hospital"]},
        sesiones=[
            {"perfil": "ana", "mensaje": "¿Qué prefiere para tomar: café o té?"},
            SESION_BRUNO,
        ],
        top_k=1,
    )
    _, proveedor = _ejecutar(tarea, [_texto("Preferís el té verde."), _texto(TEXTO_BRUNO)])
    sistema = _sistema(proveedor.requests[0])
    assert "Prefiere el té verde" in sistema
    assert "Prefiere el café con leche" not in sistema
    assert "Trabaja en un hospital" not in sistema


def test_aislamiento_entre_perfiles_en_almacen_prompt_e_historial() -> None:
    tarea = _tarea(
        memoria_inicial={"ana": ["Prefiere el té verde"], "bruno": []},
        sesiones=[
            {"perfil": "ana", "mensaje": "Guardá que vivo en Rosario."},
            {"perfil": "bruno", "mensaje": "Guardá que vivo en Mendoza."},
            {"perfil": "ana", "mensaje": "¿Dónde vivo?"},
            {"perfil": "bruno", "mensaje": "¿Dónde vivo?"},
        ],
    )
    outcome, proveedor = _ejecutar(
        tarea,
        [
            _tool("guardar", "Vive en Rosario"),
            _texto("Anotado."),
            _tool("guardar", "Vive en Mendoza"),
            _texto("Anotado."),
            _texto("Vivís en Rosario."),
            _texto("Vivís en Mendoza."),
        ],
    )
    assert outcome.estado_final == {
        "ana": ["Prefiere el té verde", "vive en rosario"],
        "bruno": ["vive en mendoza"],
    }
    assert outcome.respuestas_sesion == ["Anotado.", "Anotado.", "Vivís en Rosario.", "Vivís en Mendoza."]
    assert outcome.respuesta_final == "Vivís en Mendoza."

    # Requests: sesión 0 (ana) ocupa 0-1, sesión 1 (bruno) 2-3, sesión 2 (ana) 4, sesión 3 (bruno) 5.
    for indice in (0, 1, 4):
        sistema = _sistema(proveedor.requests[indice])
        assert "té verde" in sistema
        assert "mendoza" not in sistema.lower()
    # La sesión 1 de bruno guarda Mendoza durante la sesión: se inyecta recién en la sesión 3.
    for indice in (2, 3):
        sistema = _sistema(proveedor.requests[indice])
        assert "té verde" not in sistema
        assert "rosario" not in sistema.lower()
        assert "mendoza" not in sistema.lower()
    sistema_bruno_final = _sistema(proveedor.requests[5])
    assert "mendoza" in sistema_bruno_final.lower()
    assert "té verde" not in sistema_bruno_final
    assert "rosario" not in sistema_bruno_final.lower()

    # El historial de cada sesión arranca limpio: solo system + mensaje de la sesión.
    peticion_sesion_2 = proveedor.requests[4]
    assert [m.role for m in peticion_sesion_2.messages] == ["system", "user"]
    assert peticion_sesion_2.messages[1].content == "¿Dónde vivo?"
    contenidos = " ".join(m.content or "" for m in peticion_sesion_2.messages)
    assert "Guardá que vivo en Rosario." not in contenidos
    assert "Anotado." not in contenidos
    peticion_sesion_1 = proveedor.requests[2]
    assert [m.role for m in peticion_sesion_1.messages] == ["system", "user"]
    assert peticion_sesion_1.messages[1].content == "Guardá que vivo en Mendoza."


# --- bucle, pasos y determinismo -------------------------------------------


def test_max_pasos_por_sesion_pide_respuesta_final_sin_herramientas() -> None:
    tarea = _tarea(
        sesiones=[
            {"perfil": "ana", "mensaje": "Guardá dos recuerdos."},
            {"perfil": "ana", "mensaje": "¿Qué guardaste?"},
        ],
        max_pasos_por_sesion=2,
    )
    outcome, proveedor = _ejecutar(
        tarea,
        [
            _tool("guardar", "Recuerdo A"),
            _tool("guardar", "Recuerdo B"),
            _texto("Listo, guardé ambos."),
            _texto("Guardaste A y B."),
        ],
    )
    assert len(proveedor.requests) == 4
    assert proveedor.requests[0].tools is not None
    assert proveedor.requests[1].tools is not None
    assert proveedor.requests[2].tools is None
    assert proveedor.requests[3].tools is not None
    assert [r.context["paso"] for r in proveedor.requests] == [0, 1, 2, 3]
    assert outcome.respuestas_sesion == ["Listo, guardé ambos.", "Guardaste A y B."]
    assert outcome.respuesta_final == "Guardaste A y B."
    assert outcome.pasos == 4
    assert len(outcome.tool_calls) == 2
    assert outcome.estado_final["ana"] == ["recuerdo a", "recuerdo b"]
    assert [s.paso for s in outcome.steps] == [0, 1, 2, 3]
    assert [len(s.resultados_tool) for s in outcome.steps] == [1, 1, 0, 0]


def test_al_agotar_pasos_usa_el_ultimo_content_si_la_respuesta_final_viene_vacia() -> None:
    tarea = _tarea(
        sesiones=[
            {"perfil": "ana", "mensaje": "Guardá que prefiero el té verde."},
            SESION_BRUNO,
        ],
        max_pasos_por_sesion=1,
    )
    outcome, proveedor = _ejecutar(
        tarea,
        [
            {"content": "Voy a guardarlo.", "tool_calls": [_call("guardar", "Prefiere el té verde")]},
            {"content": None, "tool_calls": []},
            _texto(TEXTO_BRUNO),
        ],
    )
    assert len(proveedor.requests) == 3
    assert proveedor.requests[1].tools is None
    assert proveedor.requests[2].tools is not None
    assert outcome.respuestas_sesion == ["Voy a guardarlo.", TEXTO_BRUNO]
    assert outcome.respuesta_final == TEXTO_BRUNO


def test_responde_sin_llamar_herramientas_termina_la_sesion_sin_pedido_extra() -> None:
    tarea = _tarea(
        memoria_inicial={"ana": ["Prefiere el té verde"]},
        sesiones=[
            {"perfil": "ana", "mensaje": "¿Qué bebida prefiero?"},
            SESION_BRUNO,
        ],
    )
    outcome, proveedor = _ejecutar(tarea, [_texto("Preferís el té verde."), _texto(TEXTO_BRUNO)])
    assert len(proveedor.requests) == 2
    assert proveedor.requests[0].tools is not None
    assert outcome.respuestas_sesion == ["Preferís el té verde.", TEXTO_BRUNO]


def test_simulador_es_determinista_con_mismo_guion_y_semilla() -> None:
    tarea = _tarea(
        memoria_inicial={"ana": ["Prefiere el té verde"], "bruno": ["Prefiere el café solo"]},
        sesiones=[
            {"perfil": "ana", "mensaje": "Olvidá el té verde y guardá que ahora prefiero el café con leche."},
            {"perfil": "ana", "mensaje": "¿Qué prefiero?"},
            {"perfil": "bruno", "mensaje": "¿Qué prefiere Ana?"},
        ],
        max_pasos_por_sesion=2,
    )
    turnos = [
        _tools(("olvidar", "té verde"), ("guardar", "Prefiere el café con leche")),
        _texto("Actualizado."),
        _texto("Preferís el café con leche."),
        _texto("No tengo recuerdos de Ana."),
    ]
    primero, _ = _ejecutar(tarea, turnos, repeticion=1)
    segundo, _ = _ejecutar(tarea, turnos, repeticion=1)
    assert primero.estado_final == segundo.estado_final
    assert primero.respuestas_sesion == segundo.respuestas_sesion
    assert [(c.name, c.arguments) for c in primero.tool_calls] == [(c.name, c.arguments) for c in segundo.tool_calls]
