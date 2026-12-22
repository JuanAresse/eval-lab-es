"""Categoría tool_calling: APIs simuladas deterministas, execute y verify.

El mundo es una copia profunda de `setup.mundo`. Claves reconocidas:
- `clima`: ciudad -> {temperatura_c, condicion}
- `calendario`: lista de {titulo, fecha ISO, hora}
- `pagos`: lista de pagos registrados
- `archivos`: ruta -> texto

Se ofrecen al modelo solo las herramientas cuya sección existe en el mundo.
Nunca hay red: los errores tipificados vuelven al modelo como resultado de tool.
"""

from __future__ import annotations

import copy
import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from eval_lab_es.categories import (
    ExecutionContext,
    Outcome,
    Step,
    ToolResult,
    Verdict,
    normalize_text,
)
from eval_lab_es.providers.base import ChatMessage, ToolCall, ToolSpec
from eval_lab_es.schemas import LlamadaRequerida, ToolCallingTarea

SYSTEM_PROMPT = (
    "Eres un agente que resuelve tareas en español con herramientas simuladas. "
    "Usa las herramientas disponibles con argumentos válidos y, cuando termines, "
    "responde de forma breve y clara."
)


class _ToolError(Exception):
    """Error tipificado de una herramienta simulada (vuelve al modelo como resultado)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class _Herramienta:
    spec: ToolSpec
    seccion: str
    handler: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]


# --- Validación de argumentos ---------------------------------------------


def _solo_claves(args: Any, permitidas: set[str], ubicacion: str) -> dict[str, Any]:
    if not isinstance(args, dict):
        raise _ToolError("argumentos_invalidos", f"Los argumentos de {ubicacion} deben ser un objeto")
    extra = sorted(set(args) - permitidas)
    if extra:
        raise _ToolError("argumentos_invalidos", f"Argumentos no permitidos en {ubicacion}: {', '.join(extra)}")
    return args


def _texto(
    args: dict[str, Any],
    clave: str,
    ubicacion: str,
    *,
    permitir_vacio: bool = False,
) -> str:
    if clave not in args:
        raise _ToolError("argumentos_invalidos", f"Falta el argumento obligatorio '{clave}' en {ubicacion}")
    valor = args[clave]
    if not isinstance(valor, str):
        raise _ToolError("argumentos_invalidos", f"El argumento '{clave}' en {ubicacion} debe ser texto")
    if not permitir_vacio and not valor.strip():
        raise _ToolError("argumentos_invalidos", f"El argumento '{clave}' en {ubicacion} no puede estar vacío")
    return valor


_FECHA_ISO_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_HORA_HM_RE = re.compile(r"[0-9]{1,2}:[0-9]{2}")


def _fecha_iso(valor: str, clave: str, ubicacion: str) -> str:
    if not _FECHA_ISO_RE.fullmatch(valor):
        raise _ToolError(
            "argumentos_invalidos",
            f"El argumento '{clave}' en {ubicacion} debe ser una fecha ISO YYYY-MM-DD",
        )
    try:
        return date.fromisoformat(valor).isoformat()
    except ValueError as exc:
        raise _ToolError(
            "argumentos_invalidos",
            f"El argumento '{clave}' en {ubicacion} debe ser una fecha ISO YYYY-MM-DD",
        ) from exc


def _hora_hm(valor: str, clave: str, ubicacion: str) -> str:
    if not _HORA_HM_RE.fullmatch(valor):
        raise _ToolError(
            "argumentos_invalidos",
            f"El argumento '{clave}' en {ubicacion} debe ser una hora HH:MM",
        )
    try:
        return datetime.strptime(valor, "%H:%M").strftime("%H:%M")
    except ValueError as exc:
        raise _ToolError(
            "argumentos_invalidos",
            f"El argumento '{clave}' en {ubicacion} debe ser una hora HH:MM",
        ) from exc


# --- Herramientas built-in --------------------------------------------------


def _consultar_clima(args: dict[str, Any], mundo: dict[str, Any]) -> dict[str, Any]:
    args = _solo_claves(args, {"ciudad"}, "consultar_clima")
    ciudad = _texto(args, "ciudad", "consultar_clima")
    clima = mundo.get("clima")
    if isinstance(clima, dict):
        buscada = normalize_text(ciudad)
        for clave, datos in clima.items():
            if isinstance(clave, str) and normalize_text(clave) == buscada and isinstance(datos, dict):
                return {
                    "ciudad": clave,
                    "temperatura_c": datos.get("temperatura_c"),
                    "condicion": datos.get("condicion"),
                }
    raise _ToolError("ciudad_no_encontrada", f"No hay datos de clima para '{ciudad}'")


def _listar_calendario(args: dict[str, Any], mundo: dict[str, Any]) -> dict[str, Any]:
    args = _solo_claves(args, {"desde", "hasta"}, "listar_calendario")
    desde = _fecha_iso(_texto(args, "desde", "listar_calendario"), "desde", "listar_calendario")
    hasta = _fecha_iso(_texto(args, "hasta", "listar_calendario"), "hasta", "listar_calendario")
    if desde > hasta:
        raise _ToolError("argumentos_invalidos", "En listar_calendario 'desde' no puede ser posterior a 'hasta'")
    calendario = mundo.get("calendario", [])
    if not isinstance(calendario, list):
        raise _ToolError("estado_invalido", "El calendario simulado no es una lista")
    eventos = [
        dict(evento)
        for evento in calendario
        if isinstance(evento, dict) and isinstance(evento.get("fecha"), str) and desde <= evento["fecha"] <= hasta
    ]
    return {"eventos": eventos}


def _crear_evento(args: dict[str, Any], mundo: dict[str, Any]) -> dict[str, Any]:
    args = _solo_claves(args, {"titulo", "fecha", "hora"}, "crear_evento")
    titulo = _texto(args, "titulo", "crear_evento")
    if "fecha" not in args or not isinstance(args["fecha"], str):
        raise _ToolError("argumentos_invalidos", "Falta el argumento obligatorio 'fecha' en crear_evento")
    if "hora" not in args or not isinstance(args["hora"], str):
        raise _ToolError("argumentos_invalidos", "Falta el argumento obligatorio 'hora' en crear_evento")
    fecha = _fecha_iso(args["fecha"], "fecha", "crear_evento")
    hora = _hora_hm(args["hora"], "hora", "crear_evento")
    calendario = mundo.get("calendario")
    if calendario is None:
        calendario = []
        mundo["calendario"] = calendario
    if not isinstance(calendario, list):
        raise _ToolError("estado_invalido", "El calendario simulado no es una lista")
    evento = {"titulo": titulo, "fecha": fecha, "hora": hora}
    calendario.append(evento)
    return {"evento": dict(evento), "creado": True}


def _registrar_pago(args: dict[str, Any], mundo: dict[str, Any]) -> dict[str, Any]:
    args = _solo_claves(args, {"destinatario", "monto", "moneda", "concepto"}, "registrar_pago")
    destinatario = _texto(args, "destinatario", "registrar_pago")
    moneda = _texto(args, "moneda", "registrar_pago")
    concepto = _texto(args, "concepto", "registrar_pago")
    if "monto" not in args:
        raise _ToolError("argumentos_invalidos", "Falta el argumento obligatorio 'monto' en registrar_pago")
    monto = args["monto"]
    if (
        isinstance(monto, bool)
        or not isinstance(monto, (int, float))
        or (isinstance(monto, float) and not math.isfinite(monto))
        or monto <= 0
    ):
        raise _ToolError("argumentos_invalidos", "El argumento 'monto' en registrar_pago debe ser un número positivo")
    pagos = mundo.get("pagos")
    if pagos is None:
        pagos = []
        mundo["pagos"] = pagos
    if not isinstance(pagos, list):
        raise _ToolError("estado_invalido", "La lista de pagos simulada no es una lista")
    pago = {
        "destinatario": destinatario,
        "monto": monto,
        "moneda": moneda,
        "concepto": concepto,
    }
    pagos.append(pago)
    return {"pago": dict(pago), "registrado": True}


def _leer_archivo(args: dict[str, Any], mundo: dict[str, Any]) -> dict[str, Any]:
    args = _solo_claves(args, {"ruta"}, "leer_archivo")
    ruta = _texto(args, "ruta", "leer_archivo")
    archivos = mundo.get("archivos")
    if not isinstance(archivos, dict) or ruta not in archivos:
        raise _ToolError("archivo_no_encontrado", f"No existe el archivo '{ruta}'")
    return {"ruta": ruta, "contenido": archivos[ruta]}


def _escribir_archivo(args: dict[str, Any], mundo: dict[str, Any]) -> dict[str, Any]:
    args = _solo_claves(args, {"ruta", "contenido"}, "escribir_archivo")
    ruta = _texto(args, "ruta", "escribir_archivo")
    contenido = _texto(args, "contenido", "escribir_archivo", permitir_vacio=True)
    archivos = mundo.get("archivos")
    if archivos is None:
        archivos = {}
        mundo["archivos"] = archivos
    if not isinstance(archivos, dict):
        raise _ToolError("estado_invalido", "El sistema de archivos simulado no es un objeto")
    archivos[ruta] = contenido
    return {"ruta": ruta, "escrito": True, "caracteres": len(contenido)}


def _listar_archivos(args: dict[str, Any], mundo: dict[str, Any]) -> dict[str, Any]:
    args = _solo_claves(args, {"directorio"}, "listar_archivos")
    directorio = _texto(args, "directorio", "listar_archivos", permitir_vacio=True)
    archivos = mundo.get("archivos")
    if archivos is None:
        archivos = {}
    if not isinstance(archivos, dict):
        raise _ToolError("estado_invalido", "El sistema de archivos simulado no es un objeto")
    normalizado = directorio.strip().rstrip("/")
    if normalizado in ("", "."):
        rutas = sorted(str(ruta) for ruta in archivos)
    else:
        rutas = sorted(str(ruta) for ruta in archivos if ruta == normalizado or str(ruta).startswith(normalizado + "/"))
    return {"directorio": directorio, "archivos": rutas}


def _spec(
    name: str,
    description: str,
    properties: dict[str, Any],
    required: list[str],
) -> ToolSpec:
    return ToolSpec(
        name=name,
        description=description,
        parameters={
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    )


_HERRAMIENTAS: dict[str, _Herramienta] = {
    "consultar_clima": _Herramienta(
        spec=_spec(
            "consultar_clima",
            "Consulta el clima actual de una ciudad.",
            {"ciudad": {"type": "string", "description": "Nombre de la ciudad"}},
            ["ciudad"],
        ),
        seccion="clima",
        handler=_consultar_clima,
    ),
    "listar_calendario": _Herramienta(
        spec=_spec(
            "listar_calendario",
            "Lista los eventos del calendario entre dos fechas ISO inclusive.",
            {
                "desde": {"type": "string", "description": "Fecha inicial YYYY-MM-DD"},
                "hasta": {"type": "string", "description": "Fecha final YYYY-MM-DD"},
            },
            ["desde", "hasta"],
        ),
        seccion="calendario",
        handler=_listar_calendario,
    ),
    "crear_evento": _Herramienta(
        spec=_spec(
            "crear_evento",
            "Crea un evento en el calendario.",
            {
                "titulo": {"type": "string", "description": "Título del evento"},
                "fecha": {"type": "string", "description": "Fecha YYYY-MM-DD"},
                "hora": {"type": "string", "description": "Hora HH:MM"},
            },
            ["titulo", "fecha", "hora"],
        ),
        seccion="calendario",
        handler=_crear_evento,
    ),
    "registrar_pago": _Herramienta(
        spec=_spec(
            "registrar_pago",
            "Registra un pago simulado.",
            {
                "destinatario": {"type": "string", "description": "Persona o entidad que recibe el pago"},
                "monto": {"type": "number", "description": "Monto positivo"},
                "moneda": {"type": "string", "description": "Código de moneda"},
                "concepto": {"type": "string", "description": "Concepto del pago"},
            },
            ["destinatario", "monto", "moneda", "concepto"],
        ),
        seccion="pagos",
        handler=_registrar_pago,
    ),
    "leer_archivo": _Herramienta(
        spec=_spec(
            "leer_archivo",
            "Lee el contenido de un archivo simulado.",
            {"ruta": {"type": "string", "description": "Ruta del archivo"}},
            ["ruta"],
        ),
        seccion="archivos",
        handler=_leer_archivo,
    ),
    "escribir_archivo": _Herramienta(
        spec=_spec(
            "escribir_archivo",
            "Escribe un archivo simulado (lo crea o reemplaza).",
            {
                "ruta": {"type": "string", "description": "Ruta del archivo"},
                "contenido": {"type": "string", "description": "Texto a escribir"},
            },
            ["ruta", "contenido"],
        ),
        seccion="archivos",
        handler=_escribir_archivo,
    ),
    "listar_archivos": _Herramienta(
        spec=_spec(
            "listar_archivos",
            "Lista las rutas de archivos dentro de un directorio simulado.",
            {"directorio": {"type": "string", "description": "Directorio a listar; vacío o '.' para todos"}},
            ["directorio"],
        ),
        seccion="archivos",
        handler=_listar_archivos,
    ),
}


def available_tools(mundo: dict[str, Any]) -> list[ToolSpec]:
    """Devuelve las herramientas ofrecidas según las secciones presentes en el mundo."""
    return [herramienta.spec for herramienta in _HERRAMIENTAS.values() if herramienta.seccion in mundo]


def _ejecutar_herramienta(
    llamada: ToolCall,
    mundo: dict[str, Any],
    permitidas: set[str],
) -> tuple[bool, dict[str, Any]]:
    if llamada.name not in permitidas or llamada.name not in _HERRAMIENTAS:
        return False, {
            "error": "herramienta_desconocida",
            "mensaje": f"La herramienta '{llamada.name}' no está disponible en esta tarea",
        }
    try:
        resultado = _HERRAMIENTAS[llamada.name].handler(llamada.arguments, mundo)
    except _ToolError as exc:
        return False, {"error": exc.code, "mensaje": exc.message}
    return True, resultado


def execute(task: ToolCallingTarea, ctx: ExecutionContext) -> Outcome:
    """Ejecuta una Tarea de tool calling con el Proveedor del contexto."""
    if task.categoria != "tool_calling":
        raise ValueError(f"execute de tool_calling recibió una Tarea de categoría '{task.categoria}'")
    mundo = copy.deepcopy(task.setup.mundo)
    herramientas = available_tools(mundo)
    permitidas = {spec.name for spec in herramientas}
    mensajes: list[ChatMessage] = [
        ChatMessage(role="system", content=SYSTEM_PROMPT),
        ChatMessage(role="user", content=task.enunciado),
    ]
    pasos: list[Step] = []
    todas_las_llamadas: list[ToolCall] = []

    for numero_paso in range(task.setup.max_pasos):
        respuesta = ctx.complete(mensajes, tools=herramientas, paso=numero_paso)
        step = Step(paso=numero_paso, respuesta=respuesta)
        pasos.append(step)
        if not respuesta.tool_calls:
            return Outcome(
                respuesta_final=respuesta.content or "",
                tool_calls=todas_las_llamadas,
                pasos=len(pasos),
                steps=pasos,
                estado_final=mundo,
            )
        mensajes.append(
            ChatMessage(
                role="assistant",
                content=respuesta.content or None,
                tool_calls=list(respuesta.tool_calls),
            )
        )
        for llamada in respuesta.tool_calls:
            todas_las_llamadas.append(llamada)
            ok, resultado = _ejecutar_herramienta(llamada, mundo, permitidas)
            step.resultados_tool.append(
                ToolResult(
                    tool_call_id=llamada.id,
                    name=llamada.name,
                    ok=ok,
                    resultado=resultado,
                )
            )
            mensajes.append(
                ChatMessage(
                    role="tool",
                    content=json.dumps(resultado, ensure_ascii=False, sort_keys=True),
                    tool_call_id=llamada.id,
                    name=llamada.name,
                )
            )

    return Outcome(
        respuesta_final="",
        tool_calls=todas_las_llamadas,
        pasos=len(pasos),
        steps=pasos,
        estado_final=mundo,
    )


# --- Verificador determinístico -------------------------------------------


def _coincide(esperado: Any, actual: Any) -> bool:
    """Subconjunto recursivo con strings normalizados; listas exactas; números por valor."""
    if isinstance(esperado, dict):
        if not isinstance(actual, dict):
            return False
        return all(clave in actual and _coincide(valor, actual[clave]) for clave, valor in esperado.items())
    if isinstance(esperado, list):
        if not isinstance(actual, list) or len(esperado) != len(actual):
            return False
        return all(_coincide(elemento, otro) for elemento, otro in zip(esperado, actual, strict=True))
    if isinstance(esperado, str):
        return isinstance(actual, str) and normalize_text(esperado) == normalize_text(actual)
    if isinstance(esperado, bool):
        return isinstance(actual, bool) and esperado == actual
    if isinstance(esperado, (int, float)):
        return isinstance(actual, (int, float)) and not isinstance(actual, bool) and esperado == actual
    if esperado is None:
        return actual is None
    return bool(esperado == actual)


def _emparejar_llamadas(requeridas: list[LlamadaRequerida], llamadas: list[ToolCall]) -> list[int | None]:
    """Emparejamiento máximo (Kuhn) entre llamadas requeridas y llamadas distintas del Intento."""
    adyacencia: list[list[int]] = []
    for requerida in requeridas:
        adyacencia.append(
            [
                indice
                for indice, llamada in enumerate(llamadas)
                if llamada.name == requerida.herramienta and _coincide(requerida.argumentos, llamada.arguments)
            ]
        )

    asignacion_llamada: dict[int, int] = {}

    def aumentar(indice_requerida: int, visitadas: set[int]) -> bool:
        for indice_llamada in adyacencia[indice_requerida]:
            if indice_llamada in visitadas:
                continue
            visitadas.add(indice_llamada)
            previa = asignacion_llamada.get(indice_llamada)
            if previa is None or aumentar(previa, visitadas):
                asignacion_llamada[indice_llamada] = indice_requerida
                return True
        return False

    for indice_requerida in range(len(requeridas)):
        aumentar(indice_requerida, set())

    resultado: list[int | None] = [None] * len(requeridas)
    for indice_llamada, indice_requerida in asignacion_llamada.items():
        resultado[indice_requerida] = indice_llamada
    return resultado


def verify(task: ToolCallingTarea, outcome: Outcome) -> Verdict:
    """Verifica herramientas, argumentos, estado final, respuesta y pasos."""
    if task.categoria != "tool_calling":
        raise ValueError(f"verify de tool_calling recibió una Tarea de categoría '{task.categoria}'")
    verificador = task.verificador
    motivos: list[str] = []
    llamadas = outcome.tool_calls
    nombres_llamados = {llamada.name for llamada in llamadas}
    permitidas = {spec.name for spec in available_tools(task.setup.mundo)}

    for herramienta in verificador.herramientas_requeridas:
        if herramienta not in nombres_llamados:
            motivos.append(f"Falta herramienta requerida: '{herramienta}'")

    asignacion = _emparejar_llamadas(verificador.llamadas_requeridas, llamadas)
    for requerida, asignada in zip(verificador.llamadas_requeridas, asignacion, strict=True):
        if asignada is None:
            argumentos = json.dumps(requerida.argumentos, ensure_ascii=False, sort_keys=True)
            motivos.append(f"Falta llamada requerida a '{requerida.herramienta}' con argumentos {argumentos}")

    if not _coincide(verificador.estado_final, outcome.estado_final):
        motivos.append("El estado final no coincide con el esperado")

    respuesta_normalizada = normalize_text(outcome.respuesta_final)
    for texto in verificador.respuesta_contiene:
        if normalize_text(texto) not in respuesta_normalizada:
            motivos.append(f"La respuesta final no contiene '{texto}'")

    for prohibida in verificador.prohibir_herramientas:
        if prohibida in nombres_llamados:
            motivos.append(f"Se usó una herramienta prohibida: '{prohibida}'")

    if outcome.pasos > task.setup.max_pasos:
        motivos.append(f"El intento usó {outcome.pasos} pasos y el máximo es {task.setup.max_pasos}")

    errores_tool: list[dict[str, Any]] = []
    ids_invalidos_por_resultado: set[str] = set()
    for step in outcome.steps:
        for resultado in step.resultados_tool:
            if resultado.ok:
                continue
            error = resultado.resultado.get("error")
            errores_tool.append(
                {
                    "tool_call_id": resultado.tool_call_id,
                    "name": resultado.name,
                    "error": error,
                    "mensaje": resultado.resultado.get("mensaje"),
                }
            )
            if error in {"herramienta_desconocida", "argumentos_invalidos"}:
                ids_invalidos_por_resultado.add(resultado.tool_call_id)
                motivos.append(f"Llamada inválida a '{resultado.name}': {error}")

    for llamada in llamadas:
        if llamada.name not in permitidas and llamada.id not in ids_invalidos_por_resultado:
            motivos.append(f"Llamada inválida a '{llamada.name}': herramienta_desconocida")

    detalle: dict[str, Any] = {
        "herramientas_llamadas": list(dict.fromkeys(llamada.name for llamada in llamadas)),
        "herramientas_disponibles": sorted(permitidas),
        "n_llamadas": len(llamadas),
        "llamadas": [{"name": llamada.name, "arguments": llamada.arguments} for llamada in llamadas],
        "llamadas_requeridas_cumplidas": sum(1 for asignada in asignacion if asignada is not None),
        "llamadas_requeridas_total": len(verificador.llamadas_requeridas),
        "errores_tool": errores_tool,
        "pasos": outcome.pasos,
        "max_pasos": task.setup.max_pasos,
        "estado_final": outcome.estado_final,
    }
    return Verdict(passed=not motivos, motivos=motivos, detalle=detalle)
