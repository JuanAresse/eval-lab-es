"""Interfaz común de proveedores de chat (real compatible con OpenAI y falso)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["system", "user", "assistant", "tool"]

# Códigos estables de error del Proveedor. Nunca incluyen secretos.
PROVIDER_ERROR_CODES = frozenset(
    {
        "sin_clave",
        "autenticacion",
        "limite_velocidad",
        "tiempo_agotado",
        "servidor",
        "peticion_invalida",
        "respuesta_invalida",
        "sin_guion",
        "guion_agotado",
        "presupuesto_agotado",
        "http_error",
    }
)


class ToolCall(BaseModel):
    """Llamada a herramienta emitida por el modelo."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ChatMessage(BaseModel):
    """Mensaje del historial de chat."""

    model_config = ConfigDict(extra="forbid")

    role: Role
    content: str | None = None
    tool_calls: list[ToolCall] | None = None
    tool_call_id: str | None = None
    name: str | None = None


class ToolSpec(BaseModel):
    """Descripción de una herramienta disponible para el modelo."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class ChatRequest(BaseModel):
    """Petición única de chat a un Proveedor."""

    model_config = ConfigDict(extra="forbid")

    model: str
    messages: list[ChatMessage]
    tools: list[ToolSpec] | None = None
    response_format: dict[str, Any] | None = None
    temperature: float | None = None
    max_tokens: int = 1024
    seed: int | None = None
    reasoning_effort: str | None = None
    # Metadatos de ejecución para proveedores guionados/replay (task_id, repeticion, paso).
    context: dict[str, Any] = Field(default_factory=dict)


class ChatResponse(BaseModel):
    """Respuesta normalizada de un Proveedor."""

    model_config = ConfigDict(extra="forbid")

    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    finish_reason: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_ms: float = 0.0
    cost_usd: float | None = None
    provider_usage: dict[str, Any] | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class ProviderError(Exception):
    """Error tipificado del Proveedor (nunca contiene claves ni cabeceras)."""

    def __init__(self, code: str, message: str, retryable: bool = False) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.retryable = retryable


class ChatProvider(ABC):
    """Interfaz única de chat que implementan todos los Proveedores."""

    @abstractmethod
    def complete(self, request: ChatRequest) -> ChatResponse:
        """Devuelve la siguiente respuesta del modelo para la petición dada."""
