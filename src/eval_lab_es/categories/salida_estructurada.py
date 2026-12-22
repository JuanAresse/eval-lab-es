"""Categoría salida_estructurada: JSON estricto contra JSON Schema y valores esperados.

Ejecución (`execute`)
---------------------
Una sola llamada al Proveedor, sin herramientas, con
`response_format={"type": "json_object"}`. El mensaje `system` en español pide
responder ÚNICAMENTE con un JSON válido que cumpla el JSON Schema objetivo de
la Tarea (incluye la palabra «JSON» y el texto del schema); el mensaje `user`
es el enunciado. La respuesta cruda y la traza quedan en el `Outcome`/`Step`.

Verificación determinística (`verify`)
--------------------------------------
1. `json.loads(respuesta.strip())` debe parsear sin texto extra, sin fences de
   Markdown, sin comas finales y sin constantes no JSON (`NaN`, `Infinity`).
   Si falla: motivo `json_invalido`.
2. El valor parseado se valida contra `setup.json_schema` con
   `jsonschema.Draft202012Validator` sin verificador de formatos externo. Cada
   error produce un motivo `schema_invalido` y queda en `detalle.errores_schema`
   con `campo`, `validador` y `mensaje`.
3. Comparación profunda contra `verificador.valores_esperados`:
   - strings: se comparan con `normalize_text` (trim, colapso de espacios,
     casefold y sin acentos); la puntuación sí cuenta;
   - números: igualdad numérica con `int`/`float` (`1 == 1.0` vale); `bool` NO
     es número;
   - objetos: mismo conjunto exacto de claves (el orden no importa);
   - listas: mismo largo y mismo orden, elemento a elemento;
   - `null` y booleanos: igualdad exacta.
   Cada diferencia queda en `detalle.diferencias` con `campo` (ruta estilo
   `$.items[1].precio`), `tipo` (`clave_faltante`, `clave_extra`,
   `tipo_incorrecto`, `longitud_distinta` o `valor_incorrecto`), `esperado` y
   `actual`, además de un motivo con el mismo código.

Las fechas son strings con patrón ISO `YYYY-MM-DD` en el schema (sin parseo ni
reformateo de fechas): se comparan como strings normalizados.
"""

from __future__ import annotations

import json
from typing import Any

from jsonschema import Draft202012Validator

from eval_lab_es.categories import (
    ExecutionContext,
    Outcome,
    Step,
    Verdict,
    normalize_text,
)
from eval_lab_es.providers.base import ChatMessage
from eval_lab_es.schemas import SalidaEstructuradaTarea

RESPONSE_FORMAT_JSON: dict[str, str] = {"type": "json_object"}

SYSTEM_PROMPT = (
    "Sos un asistente que devuelve salidas estructuradas en JSON.\n"
    "Respondé ÚNICAMENTE con un JSON válido que cumpla exactamente el siguiente JSON Schema. "
    "No agregues texto antes ni después, ni fences de Markdown, ni comentarios, ni comas finales; "
    "la respuesta completa debe poder parsearse como JSON sin modificaciones.\n"
    "JSON Schema:\n"
)


def build_system_prompt(task: SalidaEstructuradaTarea) -> str:
    """System prompt en español con la instrucción JSON estricta y el schema objetivo."""
    esquema = json.dumps(task.setup.json_schema, ensure_ascii=False, indent=2, sort_keys=True)
    return SYSTEM_PROMPT + esquema


def execute(task: SalidaEstructuradaTarea, ctx: ExecutionContext) -> Outcome:
    """Ejecuta una Tarea con una única llamada al Proveedor, sin herramientas."""
    if task.categoria != "salida_estructurada":
        raise ValueError(f"execute de salida_estructurada recibió una Tarea de categoría '{task.categoria}'")
    mensajes = [
        ChatMessage(role="system", content=build_system_prompt(task)),
        ChatMessage(role="user", content=task.enunciado),
    ]
    respuesta = ctx.complete(
        mensajes,
        tools=None,
        response_format=dict(RESPONSE_FORMAT_JSON),
        paso=0,
    )
    step = Step(paso=0, respuesta=respuesta)
    return Outcome(
        respuesta_final=respuesta.content or "",
        tool_calls=[],
        pasos=1,
        steps=[step],
        estado_final={},
    )


# --- Verificador determinístico -------------------------------------------


def _rechazar_constante_json(valor: str) -> Any:
    raise ValueError(f"constante no permitida en JSON estricto: {valor}")


def _parsear_json_estricto(texto: str) -> Any:
    return json.loads(texto.strip(), parse_constant=_rechazar_constante_json)


def _tipo_json(valor: Any) -> str:
    if valor is None:
        return "null"
    if isinstance(valor, bool):
        return "boolean"
    if isinstance(valor, (int, float)):
        return "number"
    if isinstance(valor, str):
        return "string"
    if isinstance(valor, list):
        return "array"
    if isinstance(valor, dict):
        return "object"
    return type(valor).__name__


def _diferencia(campo: str, tipo: str, esperado: Any, actual: Any) -> dict[str, Any]:
    return {"campo": campo, "tipo": tipo, "esperado": esperado, "actual": actual}


def _comparar_valores(esperado: Any, actual: Any, campo: str, diferencias: list[dict[str, Any]]) -> None:
    """Compara profundo con la normalización documentada y acumula diferencias por campo."""
    if esperado is None:
        if actual is not None:
            diferencias.append(_diferencia(campo, "tipo_incorrecto", "null", _tipo_json(actual)))
        return
    if isinstance(esperado, bool):
        if not isinstance(actual, bool):
            diferencias.append(_diferencia(campo, "tipo_incorrecto", "boolean", _tipo_json(actual)))
        elif actual != esperado:
            diferencias.append(_diferencia(campo, "valor_incorrecto", esperado, actual))
        return
    if isinstance(esperado, str):
        if not isinstance(actual, str):
            diferencias.append(_diferencia(campo, "tipo_incorrecto", "string", _tipo_json(actual)))
        elif normalize_text(esperado) != normalize_text(actual):
            diferencias.append(_diferencia(campo, "valor_incorrecto", esperado, actual))
        return
    if isinstance(esperado, (int, float)):
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            diferencias.append(_diferencia(campo, "tipo_incorrecto", "number", _tipo_json(actual)))
        elif actual != esperado:
            diferencias.append(_diferencia(campo, "valor_incorrecto", esperado, actual))
        return
    if isinstance(esperado, dict):
        if not isinstance(actual, dict):
            diferencias.append(_diferencia(campo, "tipo_incorrecto", "object", _tipo_json(actual)))
            return
        claves_esperadas = set(esperado)
        claves_actuales = set(actual)
        for clave in sorted(claves_esperadas - claves_actuales):
            diferencias.append(_diferencia(f"{campo}.{clave}", "clave_faltante", esperado[clave], None))
        for clave in sorted(claves_actuales - claves_esperadas):
            diferencias.append(_diferencia(f"{campo}.{clave}", "clave_extra", None, actual[clave]))
        for clave in sorted(claves_esperadas & claves_actuales):
            _comparar_valores(esperado[clave], actual[clave], f"{campo}.{clave}", diferencias)
        return
    if isinstance(esperado, list):
        if not isinstance(actual, list):
            diferencias.append(_diferencia(campo, "tipo_incorrecto", "array", _tipo_json(actual)))
            return
        if len(esperado) != len(actual):
            diferencias.append(_diferencia(campo, "longitud_distinta", len(esperado), len(actual)))
        for indice in range(min(len(esperado), len(actual))):
            _comparar_valores(esperado[indice], actual[indice], f"{campo}[{indice}]", diferencias)
        return
    if esperado != actual:
        diferencias.append(_diferencia(campo, "valor_incorrecto", esperado, actual))


def _motivo_diferencia(diferencia: dict[str, Any]) -> str:
    campo = diferencia["campo"]
    tipo = diferencia["tipo"]
    if tipo == "clave_faltante":
        return f"clave_faltante: falta el campo '{campo}' en la respuesta"
    if tipo == "clave_extra":
        return f"clave_extra: campo no esperado '{campo}' en la respuesta"
    if tipo == "tipo_incorrecto":
        return f"tipo_incorrecto: '{campo}' debería ser {diferencia['esperado']} y recibió {diferencia['actual']}"
    if tipo == "longitud_distinta":
        return (
            f"longitud_distinta: '{campo}' debería tener {diferencia['esperado']} elementos "
            f"y recibió {diferencia['actual']}"
        )
    return f"valor_incorrecto: '{campo}' debería ser {diferencia['esperado']!r} y recibió {diferencia['actual']!r}"


def verify(task: SalidaEstructuradaTarea, outcome: Outcome) -> Verdict:
    """Verifica JSON estricto, JSON Schema y valores esperados con detalle por campo."""
    if task.categoria != "salida_estructurada":
        raise ValueError(f"verify de salida_estructurada recibió una Tarea de categoría '{task.categoria}'")
    verificador = task.verificador
    motivos: list[str] = []
    detalle: dict[str, Any] = {
        "json_valido": False,
        "error_parseo": None,
        "valor_parseado": None,
        "errores_schema": [],
        "diferencias": [],
        "campos_incorrectos": [],
    }

    try:
        parseado = _parsear_json_estricto(outcome.respuesta_final)
    except ValueError as exc:
        mensaje = exc.msg if isinstance(exc, json.JSONDecodeError) else str(exc)
        detalle["error_parseo"] = mensaje
        motivo = f"json_invalido: la respuesta no es un JSON válido estricto ({mensaje})"
        return Verdict(passed=False, motivos=[motivo], detalle=detalle)

    detalle["json_valido"] = True
    detalle["valor_parseado"] = parseado

    validador = Draft202012Validator(task.setup.json_schema)
    errores = sorted(validador.iter_errors(parseado), key=lambda error: (error.json_path, error.message))
    errores_schema = [
        {"campo": error.json_path, "validador": str(error.validator), "mensaje": error.message} for error in errores
    ]
    for error in errores_schema:
        motivos.append(f"schema_invalido: {error['campo']}: {error['mensaje']}")

    diferencias: list[dict[str, Any]] = []
    _comparar_valores(verificador.valores_esperados, parseado, "$", diferencias)
    for diferencia in diferencias:
        motivos.append(_motivo_diferencia(diferencia))

    detalle["errores_schema"] = errores_schema
    detalle["diferencias"] = diferencias
    detalle["campos_incorrectos"] = list(dict.fromkeys(diferencia["campo"] for diferencia in diferencias))
    return Verdict(passed=not motivos, motivos=motivos, detalle=detalle)
