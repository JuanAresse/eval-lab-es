"""Proveedor falso determinista: responde según guiones JSON, sin red ni claves.

Formato del guion::

    {
      "turns": {"<task_id>": [{"content": null | "txt",
                               "tool_calls": [{"name": "...", "arguments": {...}}]}]},
      "por_repeticion": {"<task_id>": {"1": [ ...turnos... ]}}
    }

- `por_repeticion` (clave de repetición como string, repeticiones 1-based) tiene
  prioridad sobre `turns`.
- Cada Intento arranca en el turno 0: el runner marca el primer request del
  intento con `context["paso"] == 0`. Llamadas sucesivas del mismo intento
  avanzan de turno.
- Cada turno puede traer opcionalmente `usage`, `delay_ms`, `finish_reason`,
  `error` (`{code, message, retryable}`) y `tool_calls` con `arguments`
  opcional.
- Tokens sin `usage`: `prompt_tokens = sum(len(content)) // 4 + 1` y
  `completion_tokens = len(content) // 4 + len(tool_calls)`. Costo siempre 0.0.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from eval_lab_es.providers.base import (
    ChatProvider,
    ChatRequest,
    ChatResponse,
    ProviderError,
    ToolCall,
)

Turn = dict[str, Any]


def load_scripts(path: str | Path) -> dict[str, Any]:
    """Carga un guion JSON del Proveedor falso desde disco."""
    ruta = Path(path)
    try:
        data = json.loads(ruta.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"No se pudo leer el guion del Proveedor falso en {ruta}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"El guion del Proveedor falso en {ruta} no es JSON válido: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"El guion del Proveedor falso en {ruta} debe ser un objeto JSON")
    return data


class FakeProvider(ChatProvider):
    """Proveedor guionado, determinista y thread-safe para tests, CI y demo."""

    def __init__(self, scripts: dict[str, Any]) -> None:
        if not isinstance(scripts, dict):
            raise ValueError("Los guiones del Proveedor falso deben ser un objeto JSON")

        turns = scripts.get("turns", {})
        if not isinstance(turns, dict):
            raise ValueError("La clave 'turns' del guion debe ser un objeto por task_id")
        self._turns: dict[str, list[Turn]] = self._validar_turnos(turns, "turns")

        por_repeticion = scripts.get("por_repeticion", {})
        if not isinstance(por_repeticion, dict):
            raise ValueError("La clave 'por_repeticion' del guion debe ser un objeto por task_id")
        self._por_repeticion: dict[str, dict[str, list[Turn]]] = {}
        for task_id, por_rep in por_repeticion.items():
            if not isinstance(por_rep, dict):
                raise ValueError(f"'por_repeticion.{task_id}' debe ser un objeto con repeticiones como claves")
            self._por_repeticion[task_id] = self._validar_turnos(por_rep, f"por_repeticion.{task_id}")

        self._contadores: dict[tuple[str, str, str], int] = {}
        self._lock = threading.Lock()

    @classmethod
    def from_file(cls, path: str | Path) -> FakeProvider:
        """Construye el Proveedor falso desde un archivo de guiones JSON."""
        return cls(load_scripts(path))

    @staticmethod
    def _validar_turnos(mapa: dict[str, Any], origen: str) -> dict[str, list[Turn]]:
        validado: dict[str, list[Turn]] = {}
        for task_id, turnos in mapa.items():
            if not isinstance(task_id, str) or not task_id:
                raise ValueError(f"'{origen}' debe usar task_id no vacíos como claves")
            if not isinstance(turnos, list):
                raise ValueError(f"'{origen}.{task_id}' debe ser una lista de turnos")
            lista: list[Turn] = []
            for indice, turno in enumerate(turnos):
                lista.append(FakeProvider._validar_turno(turno, f"{origen}.{task_id}[{indice}]"))
            validado[task_id] = lista
        return validado

    @staticmethod
    def _validar_turno(turno: Any, ubicacion: str) -> Turn:
        if not isinstance(turno, dict):
            raise ValueError(f"El turno '{ubicacion}' debe ser un objeto JSON")
        content = turno.get("content")
        if content is not None and not isinstance(content, str):
            raise ValueError(f"'content' en '{ubicacion}' debe ser texto o null")
        tool_calls = turno.get("tool_calls")
        if tool_calls is not None:
            if not isinstance(tool_calls, list):
                raise ValueError(f"'tool_calls' en '{ubicacion}' debe ser una lista")
            for idx, call in enumerate(tool_calls):
                if not isinstance(call, dict):
                    raise ValueError(f"'tool_calls[{idx}]' en '{ubicacion}' debe ser un objeto")
                if not isinstance(call.get("name"), str) or not call["name"]:
                    raise ValueError(f"'tool_calls[{idx}].name' en '{ubicacion}' debe ser texto no vacío")
                arguments = call.get("arguments")
                if arguments is not None and not isinstance(arguments, dict):
                    raise ValueError(f"'tool_calls[{idx}].arguments' en '{ubicacion}' debe ser un objeto")
        usage = turno.get("usage")
        if usage is not None:
            if not isinstance(usage, dict):
                raise ValueError(f"'usage' en '{ubicacion}' debe ser un objeto")
            for campo in ("prompt_tokens", "completion_tokens", "total_tokens"):
                valor = usage.get(campo)
                if valor is not None and (not isinstance(valor, int) or isinstance(valor, bool) or valor < 0):
                    raise ValueError(f"'usage.{campo}' en '{ubicacion}' debe ser un entero no negativo")
        delay_ms = turno.get("delay_ms")
        if delay_ms is not None and (
            not isinstance(delay_ms, (int, float)) or isinstance(delay_ms, bool) or delay_ms < 0
        ):
            raise ValueError(f"'delay_ms' en '{ubicacion}' debe ser un número no negativo")
        error = turno.get("error")
        if error is not None:
            if not isinstance(error, dict) or not isinstance(error.get("code"), str):
                raise ValueError(f"'error' en '{ubicacion}' debe ser un objeto con 'code'")
            if not isinstance(error.get("message", ""), str):
                raise ValueError(f"'error.message' en '{ubicacion}' debe ser texto")
        return dict(turno)

    def _turnos_para(self, task_id: str, repeticion: str) -> list[Turn] | None:
        if task_id in self._por_repeticion and repeticion in self._por_repeticion[task_id]:
            return self._por_repeticion[task_id][repeticion]
        return self._turns.get(task_id)

    def complete(self, request: ChatRequest) -> ChatResponse:
        task_id = request.context.get("task_id")
        repeticion = request.context.get("repeticion")
        paso = request.context.get("paso")
        if not isinstance(task_id, str) or not task_id:
            raise ProviderError("respuesta_invalida", "El Proveedor falso requiere context['task_id']")
        if repeticion is None:
            raise ProviderError("respuesta_invalida", "El Proveedor falso requiere context['repeticion']")
        rep_key = str(repeticion)

        turnos = self._turnos_para(task_id, rep_key)
        if turnos is None:
            raise ProviderError(
                "sin_guion",
                f"No hay guion para la tarea '{task_id}' en la repetición {rep_key}",
            )

        clave = (request.model, task_id, rep_key)
        with self._lock:
            if paso == 0:
                self._contadores[clave] = 0
            turno_idx = self._contadores.get(clave, 0)
            if turno_idx >= len(turnos):
                raise ProviderError(
                    "guion_agotado",
                    f"El guion de la tarea '{task_id}' (repetición {rep_key}) se agotó en el turno {turno_idx}",
                )
            turno = turnos[turno_idx]
            self._contadores[clave] = turno_idx + 1

        error = turno.get("error")
        if error is not None:
            raise ProviderError(
                str(error["code"]),
                str(error.get("message", "")),
                retryable=bool(error.get("retryable", False)),
            )

        content = turno.get("content") or ""
        calls_turno = turno.get("tool_calls") or []
        tool_calls = [
            ToolCall(
                id=f"call_{turno_idx}_{idx}",
                name=str(call["name"]),
                arguments=dict(call.get("arguments") or {}),
            )
            for idx, call in enumerate(calls_turno)
        ]

        usage = turno.get("usage")
        if usage is not None:
            prompt_tokens = int(usage.get("prompt_tokens", 0))
            completion_tokens = int(usage.get("completion_tokens", 0))
            total_tokens = int(usage.get("total_tokens", prompt_tokens + completion_tokens))
        else:
            prompt_tokens = sum(len(mensaje.content or "") for mensaje in request.messages) // 4 + 1
            completion_tokens = len(content) // 4 + len(tool_calls)
            total_tokens = prompt_tokens + completion_tokens

        finish_reason = turno.get("finish_reason") or ("tool_calls" if tool_calls else "stop")
        raw: dict[str, Any] = {
            "fake": True,
            "turno": turno_idx,
            "content": content,
            "tool_calls": [call.model_dump() for call in tool_calls],
            "finish_reason": finish_reason,
        }
        return ChatResponse(
            content=content,
            tool_calls=tool_calls,
            finish_reason=str(finish_reason),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            latency_ms=float(turno.get("delay_ms", 0.0)),
            cost_usd=0.0,
            provider_usage=None,
            raw=raw,
        )
