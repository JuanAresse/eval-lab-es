"""Categorías de Tarea: registro dinámico, contexto de ejecución y veredicto.

Contrato que implementan los módulos de categoría (`categories.<nombre>`):
- `execute(task, ctx) -> Outcome`
- `verify(task, outcome) -> Verdict`
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from importlib import import_module
from types import ModuleType
from typing import Any

from eval_lab_es.providers.base import ChatMessage, ChatProvider, ChatRequest, ChatResponse, ToolCall, ToolSpec
from eval_lab_es.schemas import CATEGORIAS


def get_category(nombre: str) -> ModuleType:
    """Importa dinámicamente `eval_lab_es.categories.<nombre>` si es una categoría válida."""
    if nombre not in CATEGORIAS:
        raise ValueError(f"Categoría desconocida: '{nombre}'. Válidas: {', '.join(CATEGORIAS)}")
    return import_module(f"eval_lab_es.categories.{nombre}")


def normalize_text(text: str) -> str:
    """Normaliza texto: quita acentos, casefold, colapsa espacios y recorta extremos."""
    descompuesto = unicodedata.normalize("NFD", text.casefold())
    sin_acentos = "".join(caracter for caracter in descompuesto if unicodedata.category(caracter) != "Mn")
    return " ".join(sin_acentos.split())


@dataclass
class ExecutionContext:
    """Contexto por Intento que conecta la categoría con el Proveedor."""

    provider: ChatProvider
    model: str
    task_id: str
    repeticion: int
    seed: int | None = None
    temperature: float | None = 0.0
    max_tokens: int = 1024
    reasoning_effort: str | None = None
    responses: list[ChatResponse] = field(default_factory=list, init=False, repr=False)

    def complete(
        self,
        messages: list[ChatMessage],
        *,
        tools: list[ToolSpec] | None = None,
        response_format: dict[str, Any] | None = None,
        paso: int = 0,
    ) -> ChatResponse:
        """Llama al Proveedor con el contexto estándar del Intento y registra la respuesta."""
        request = ChatRequest(
            model=self.model,
            messages=messages,
            tools=tools,
            response_format=response_format,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            seed=self.seed,
            reasoning_effort=self.reasoning_effort,
            context={"task_id": self.task_id, "repeticion": self.repeticion, "paso": paso},
        )
        response = self.provider.complete(request)
        self.responses.append(response)
        return response


@dataclass
class ToolResult:
    """Resultado de una herramienta simulada devuelto al modelo."""

    tool_call_id: str
    name: str
    ok: bool
    resultado: dict[str, Any]


@dataclass
class Step:
    """Un paso de ejecución: una respuesta del Proveedor y las tools ejecutadas."""

    paso: int
    respuesta: ChatResponse
    resultados_tool: list[ToolResult] = field(default_factory=list)


@dataclass
class Outcome:
    """Resultado de ejecutar una Tarea en un Intento."""

    respuesta_final: str
    tool_calls: list[ToolCall]
    pasos: int
    steps: list[Step]
    estado_final: dict[str, Any]
    respuestas_sesion: list[str] | None = None


@dataclass
class Verdict:
    """Veredicto de un verificador determinístico."""

    passed: bool
    motivos: list[str] = field(default_factory=list)
    detalle: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Forma serializable usada en `attempts.jsonl` (`pass`, `motivos`, `detalle`)."""
        return {"pass": self.passed, "motivos": list(self.motivos), "detalle": dict(self.detalle)}


def response_to_trace_step(paso: int, response: ChatResponse) -> dict[str, Any]:
    """Convierte una respuesta cruda del Proveedor en un paso de traza sanitizado."""
    return {
        "paso": paso,
        "respuesta": {
            "content": response.content,
            "tool_calls": [call.model_dump(mode="json") for call in response.tool_calls],
            "finish_reason": response.finish_reason,
        },
        "raw": response.raw,
        "tokens": {
            "prompt": response.prompt_tokens,
            "completion": response.completion_tokens,
            "total": response.total_tokens,
        },
        "latencia_ms": response.latency_ms,
        "costo_usd": response.cost_usd,
        "resultados_tool": [],
    }


def step_to_trace_dict(step: Step) -> dict[str, Any]:
    """Convierte un Step ejecutado en un registro de traza con resultados de tools."""
    datos = response_to_trace_step(step.paso, step.respuesta)
    datos["resultados_tool"] = [
        {
            "tool_call_id": resultado.tool_call_id,
            "name": resultado.name,
            "ok": resultado.ok,
            "resultado": resultado.resultado,
        }
        for resultado in step.resultados_tool
    ]
    return datos
