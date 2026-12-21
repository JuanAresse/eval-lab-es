"""Categoría memoria: almacén simulado por Perfil, tool `recuerdo`, execute y verify.

Cada Perfil tiene una lista de Recuerdos (textos). Antes de cada sesión se
recuperan hasta `top_k` recuerdos del perfil por similitud Jaccard de tokens
normalizados contra el mensaje de la sesión (desempate: más reciente) y se
inyectan en el system prompt. El modelo dispone de la herramienta `recuerdo`
con las acciones `guardar` y `olvidar`. Cada sesión arranca con historial
limpio: solo el system prompt con los recuerdos recuperados, el mensaje de la
sesión y los turnos de herramienta de esa sesión.
"""

from __future__ import annotations

import copy
import json
import re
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
from eval_lab_es.schemas import MemoriaTarea

HERRAMIENTA_RECUERDO = "recuerdo"
ACCIONES_RECUERDO: tuple[str, ...] = ("guardar", "olvidar")
_TOKEN_RE = re.compile(r"[a-z0-9]+")

TOOL_RECUERDO = ToolSpec(
    name=HERRAMIENTA_RECUERDO,
    description=(
        "Gestiona los recuerdos del perfil actual de forma persistente entre sesiones. "
        "Usa accion='guardar' para guardar, actualizar o corregir un hecho o preferencia, "
        "y accion='olvidar' para eliminar recuerdos que coincidan con el texto."
    ),
    parameters={
        "type": "object",
        "properties": {
            "accion": {
                "type": "string",
                "enum": ["guardar", "olvidar"],
                "description": "Operación a realizar sobre la memoria del perfil.",
            },
            "texto": {
                "type": "string",
                "description": "Texto del recuerdo a guardar o del recuerdo a olvidar.",
            },
        },
        "required": ["accion", "texto"],
        "additionalProperties": False,
    },
)


# --- Similitud y recuperación ---------------------------------------------


def tokens_normalizados(texto: str) -> set[str]:
    """Tokens alfanuméricos en minúsculas y sin acentos de un texto."""
    return set(_TOKEN_RE.findall(normalize_text(texto)))


def similitud_jaccard(texto_a: str, texto_b: str) -> float:
    """Similitud Jaccard entre los conjuntos de tokens normalizados (0.0 si ambos vacíos)."""
    tokens_a = tokens_normalizados(texto_a)
    tokens_b = tokens_normalizados(texto_b)
    union = tokens_a | tokens_b
    if not union:
        return 0.0
    return len(tokens_a & tokens_b) / len(union)


def recuperar_recuerdos(recuerdos: list[str], mensaje: str, top_k: int) -> list[str]:
    """Recupera hasta `top_k` recuerdos por similitud descendente; empata el más reciente."""
    puntuados = [(similitud_jaccard(mensaje, recuerdo), indice, recuerdo) for indice, recuerdo in enumerate(recuerdos)]
    puntuados.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [recuerdo for _, _, recuerdo in puntuados[:top_k]]


# --- Operaciones del almacén ----------------------------------------------


def _guardar_recuerdo(
    recuerdos: list[str],
    texto: str,
    umbral: float,
) -> dict[str, Any]:
    normalizado = normalize_text(texto)
    coincidentes = [
        indice for indice, recuerdo in enumerate(recuerdos) if similitud_jaccard(normalizado, recuerdo) >= umbral
    ]
    if coincidentes:
        restantes = [recuerdo for indice, recuerdo in enumerate(recuerdos) if indice not in coincidentes]
        recuerdos[:] = [*restantes, normalizado]
        return {
            "ok": True,
            "accion": "guardar",
            "operacion": "actualizado",
            "texto": normalizado,
            "reemplazados": len(coincidentes),
        }
    recuerdos.append(normalizado)
    return {
        "ok": True,
        "accion": "guardar",
        "operacion": "agregado",
        "texto": normalizado,
        "reemplazados": 0,
    }


def _olvidar_recuerdo(
    recuerdos: list[str],
    texto: str,
    umbral: float,
) -> dict[str, Any]:
    normalizado = normalize_text(texto)
    eliminados: list[str] = []
    restantes: list[str] = []
    for recuerdo in recuerdos:
        recuerdo_normalizado = normalize_text(recuerdo)
        coincide = (
            normalizado in recuerdo_normalizado
            or recuerdo_normalizado in normalizado
            or similitud_jaccard(normalizado, recuerdo) >= umbral
        )
        if coincide:
            eliminados.append(recuerdo)
        else:
            restantes.append(recuerdo)
    if not eliminados:
        return {"ok": False, "error": "no_encontrado"}
    recuerdos[:] = restantes
    return {
        "ok": True,
        "accion": "olvidar",
        "eliminados": eliminados,
        "cantidad": len(eliminados),
    }


def _ejecutar_recuerdo(
    llamada: ToolCall,
    almacen: dict[str, list[str]],
    perfil: str,
    umbral: float,
) -> tuple[bool, dict[str, Any]]:
    if llamada.name != HERRAMIENTA_RECUERDO:
        return False, {
            "ok": False,
            "error": "herramienta_desconocida",
            "mensaje": f"La herramienta '{llamada.name}' no está disponible en esta tarea",
        }
    argumentos = llamada.arguments
    if not isinstance(argumentos, dict):
        return False, {
            "ok": False,
            "error": "argumentos_invalidos",
            "mensaje": "Los argumentos de recuerdo deben ser un objeto",
        }
    extra = sorted(set(argumentos) - {"accion", "texto"})
    if extra:
        return False, {
            "ok": False,
            "error": "argumentos_invalidos",
            "mensaje": f"Argumentos no permitidos en recuerdo: {', '.join(extra)}",
        }
    accion = argumentos.get("accion")
    if accion not in ACCIONES_RECUERDO:
        return False, {
            "ok": False,
            "error": "argumentos_invalidos",
            "mensaje": "El argumento 'accion' de recuerdo debe ser 'guardar' o 'olvidar'",
        }
    texto = argumentos.get("texto")
    if not isinstance(texto, str) or not texto.strip():
        return False, {
            "ok": False,
            "error": "argumentos_invalidos",
            "mensaje": "El argumento 'texto' de recuerdo debe ser un texto no vacío",
        }
    if accion == "guardar":
        resultado = _guardar_recuerdo(almacen[perfil], texto, umbral)
        return bool(resultado["ok"]), resultado
    resultado = _olvidar_recuerdo(almacen[perfil], texto, umbral)
    return bool(resultado["ok"]), resultado


# --- Prompt y ejecución ----------------------------------------------------


def construir_system_prompt(recuerdos: list[str]) -> str:
    """System prompt en español con los recuerdos recuperados de este perfil."""
    lineas = [
        "Eres un asistente con memoria persistente entre sesiones para un único perfil.",
        "Estos son los recuerdos recuperados de este perfil para la sesión actual:",
    ]
    if recuerdos:
        lineas.extend(f"- {recuerdo}" for recuerdo in recuerdos)
    else:
        lineas.append("- (sin recuerdos guardados para este perfil)")
    lineas.extend(
        [
            "",
            "Disponés de la herramienta `recuerdo` para gestionar la memoria de este perfil:",
            '- accion "guardar" con un texto: guarda un hecho o preferencia; '
            "si ya existe un recuerdo muy similar, lo actualiza o reemplaza.",
            '- accion "olvidar" con un texto: elimina los recuerdos que coincidan.',
            "Usá la herramienta cuando el mensaje pida recordar, actualizar, corregir u olvidar algo, "
            "o cuando revele un dato durable del perfil. Luego responde de forma breve y clara en español "
            "usando solo los recuerdos de este perfil; si no tenés el dato, decilo.",
        ]
    )
    return "\n".join(lineas)


def execute(task: MemoriaTarea, ctx: ExecutionContext) -> Outcome:
    """Ejecuta las sesiones encadenadas de una Tarea de memoria."""
    if task.categoria != "memoria":
        raise ValueError(f"execute de memoria recibió una Tarea de categoría '{task.categoria}'")
    setup = task.setup
    inicial = copy.deepcopy(setup.memoria_inicial)
    almacen: dict[str, list[str]] = {perfil: list(inicial.get(perfil, [])) for perfil in setup.perfiles}
    herramientas = [TOOL_RECUERDO]
    pasos: list[Step] = []
    todas_las_llamadas: list[ToolCall] = []
    respuestas_sesion: list[str] = []
    numero_peticion = 0

    for sesion in setup.sesiones:
        recuperados = recuperar_recuerdos(almacen[sesion.perfil], sesion.mensaje, setup.top_k)
        mensajes: list[ChatMessage] = [
            ChatMessage(role="system", content=construir_system_prompt(recuperados)),
            ChatMessage(role="user", content=sesion.mensaje),
        ]
        respuesta_sesion = ""
        ultimo_content = ""
        for _ in range(setup.max_pasos_por_sesion):
            respuesta = ctx.complete(mensajes, tools=herramientas, paso=numero_peticion)
            numero_peticion += 1
            step = Step(paso=len(pasos), respuesta=respuesta)
            pasos.append(step)
            ultimo_content = respuesta.content or ""
            if not respuesta.tool_calls:
                respuesta_sesion = ultimo_content
                break
            mensajes.append(
                ChatMessage(
                    role="assistant",
                    content=respuesta.content or None,
                    tool_calls=list(respuesta.tool_calls),
                )
            )
            for llamada in respuesta.tool_calls:
                todas_las_llamadas.append(llamada)
                ok, resultado = _ejecutar_recuerdo(llamada, almacen, sesion.perfil, setup.umbral_similitud)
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
        else:
            # Se agotaron los pasos con herramientas: pedir respuesta final sin herramientas.
            respuesta = ctx.complete(mensajes, tools=None, paso=numero_peticion)
            numero_peticion += 1
            step = Step(paso=len(pasos), respuesta=respuesta)
            pasos.append(step)
            respuesta_sesion = respuesta.content or ultimo_content
        respuestas_sesion.append(respuesta_sesion)

    return Outcome(
        respuesta_final=respuestas_sesion[-1] if respuestas_sesion else "",
        tool_calls=todas_las_llamadas,
        pasos=len(pasos),
        steps=pasos,
        estado_final=almacen,
        respuestas_sesion=respuestas_sesion,
    )


# --- Verificador determinístico -------------------------------------------


def verify(task: MemoriaTarea, outcome: Outcome) -> Verdict:
    """Verifica estado final por perfil y respuestas finales de las sesiones."""
    if task.categoria != "memoria":
        raise ValueError(f"verify de memoria recibió una Tarea de categoría '{task.categoria}'")
    verificador = task.verificador
    motivos: list[str] = []
    estado: dict[str, Any] = outcome.estado_final if isinstance(outcome.estado_final, dict) else {}
    respuestas = list(outcome.respuestas_sesion) if outcome.respuestas_sesion is not None else []

    for perfil, textos in verificador.recuerdos_esperados.items():
        recuerdos = estado.get(perfil, [])
        normalizados = [normalize_text(str(recuerdo)) for recuerdo in recuerdos] if isinstance(recuerdos, list) else []
        for texto in textos:
            buscado = normalize_text(texto)
            if not any(buscado in recuerdo for recuerdo in normalizados):
                motivos.append(f"Falta el recuerdo esperado en el perfil '{perfil}': '{texto}'")

    for perfil, textos in verificador.recuerdos_prohibidos.items():
        recuerdos = estado.get(perfil, [])
        normalizados = [normalize_text(str(recuerdo)) for recuerdo in recuerdos] if isinstance(recuerdos, list) else []
        for texto in textos:
            buscado = normalize_text(texto)
            for recuerdo in normalizados:
                if buscado in recuerdo:
                    motivos.append(f"Recuerdo prohibido presente en el perfil '{perfil}': '{texto}' (en «{recuerdo}»)")
                    break

    for expectativa in verificador.respuestas_sesion:
        indice = expectativa.sesion
        if indice >= len(respuestas):
            motivos.append(f"No hay respuesta registrada para la sesión {indice}")
            continue
        respuesta_normalizada = normalize_text(respuestas[indice])
        for texto in expectativa.contiene:
            if normalize_text(texto) not in respuesta_normalizada:
                motivos.append(f"La respuesta de la sesión {indice} no contiene '{texto}'")
        for texto in expectativa.no_contiene:
            if normalize_text(texto) in respuesta_normalizada:
                motivos.append(f"La respuesta de la sesión {indice} contiene texto prohibido '{texto}'")

    detalle: dict[str, Any] = {
        "estado_final": {
            perfil: list(recuerdos) if isinstance(recuerdos, list) else recuerdos
            for perfil, recuerdos in estado.items()
        },
        "respuestas_sesion": respuestas,
        "sesiones_totales": len(task.setup.sesiones),
        "sesiones_con_respuesta": len(respuestas),
    }
    return Verdict(passed=not motivos, motivos=motivos, detalle=detalle)
