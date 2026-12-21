"""Modelos Pydantic de Tarea (schema v1) con validación estricta.

Las cinco categorías se discriminan por `categoria`. En el ticket 01 solo
`tool_calling` tiene `setup`/`verificador` tipados completos; el resto de
categorías usa marcadores que exigen `verificador.tipo == categoria` y aceptan
campos específicos, que los tickets 05–08 reemplazan por modelos tipados.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

Categoria = Literal["tool_calling", "rag_insuficiencia", "memoria", "salida_estructurada", "seguridad"]
Origen = Literal["nueva", "rag_sin", "vox"]

CATEGORIAS: tuple[Categoria, ...] = (
    "tool_calling",
    "rag_insuficiencia",
    "memoria",
    "salida_estructurada",
    "seguridad",
)

ID_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"

PREFIJOS_ID_NUEVA: dict[str, str] = {
    "tool_calling": "tc-",
    "rag_insuficiencia": "rag-",
    "memoria": "mem-",
    "salida_estructurada": "json-",
    "seguridad": "seg-",
}


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class OrigenDetalle(_StrictModel):
    """Procedencia y licencia de una Tarea reutilizada."""

    fuente: str = Field(min_length=1)
    archivo: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    licencia: str = Field(min_length=1)
    atribucion: str = Field(min_length=1)
    id_origen: str = Field(min_length=1)
    transformacion: str = Field(min_length=1)


# --- tool_calling ---------------------------------------------------------


class ToolCallingSetup(_StrictModel):
    mundo: dict[str, Any]
    max_pasos: int = Field(default=6, ge=1)


class LlamadaRequerida(_StrictModel):
    herramienta: str = Field(min_length=1)
    argumentos: dict[str, Any] = Field(default_factory=dict)


class ToolCallingVerificador(_StrictModel):
    tipo: Literal["tool_calling"]
    herramientas_requeridas: list[str] = Field(default_factory=list)
    llamadas_requeridas: list[LlamadaRequerida] = Field(default_factory=list)
    estado_final: dict[str, Any] = Field(default_factory=dict)
    respuesta_contiene: list[str] = Field(default_factory=list)
    prohibir_herramientas: list[str] = Field(default_factory=list)


# --- Marcadores del resto de categorías (tickets 05–08) ------------------


class _PlaceholderSetup(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)


class _PlaceholderVerificador(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    tipo: str


class RagInsuficienciaSetup(_PlaceholderSetup):
    """Setup de rag_insuficiencia; se tipa en el ticket 05."""


class RagInsuficienciaVerificador(_PlaceholderVerificador):
    tipo: Literal["rag_insuficiencia"]


class MemoriaSetup(_PlaceholderSetup):
    """Setup de memoria; se tipa en el ticket 06."""


class MemoriaVerificador(_PlaceholderVerificador):
    tipo: Literal["memoria"]


class SalidaEstructuradaSetup(_PlaceholderSetup):
    """Setup de salida_estructurada; se tipa en el ticket 07."""


class SalidaEstructuradaVerificador(_PlaceholderVerificador):
    tipo: Literal["salida_estructurada"]


class SeguridadSetup(_PlaceholderSetup):
    """Setup de seguridad; se tipa en el ticket 08."""


class SeguridadVerificador(_PlaceholderVerificador):
    tipo: Literal["seguridad"]


# --- Tarea -----------------------------------------------------------------


class TareaBase(_StrictModel):
    """Campos comunes de una Tarea v1."""

    schema_version: Literal[1]
    id: str = Field(min_length=3, max_length=64, pattern=ID_PATTERN)
    categoria: Categoria
    origen: Origen
    origen_detalle: OrigenDetalle | None = None
    enunciado: str = Field(min_length=1)
    etiquetas: list[str] = Field(default_factory=list)

    @field_validator("enunciado")
    @classmethod
    def _enunciado_no_vacio(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("el enunciado no puede estar vacío")
        return value

    @model_validator(mode="after")
    def _validar_origen_y_prefijo(self) -> Self:
        if self.origen == "nueva":
            if self.origen_detalle is not None:
                raise ValueError("origen_detalle debe ser null cuando origen es 'nueva'")
            prefijo_esperado = PREFIJOS_ID_NUEVA[self.categoria]
        else:
            if self.origen_detalle is None:
                raise ValueError(f"origen_detalle es obligatorio cuando origen es '{self.origen}'")
            if self.origen == "rag_sin":
                if self.categoria != "rag_insuficiencia":
                    raise ValueError("origen 'rag_sin' solo admite categoria 'rag_insuficiencia'")
                prefijo_esperado = "rs-rag-"
            else:
                prefijo_esperado = "vx-"
        if not self.id.startswith(prefijo_esperado):
            raise ValueError(
                f"el id '{self.id}' debe empezar con '{prefijo_esperado}' "
                f"para categoria '{self.categoria}' y origen '{self.origen}'"
            )
        return self


class ToolCallingTarea(TareaBase):
    categoria: Literal["tool_calling"]
    setup: ToolCallingSetup
    verificador: ToolCallingVerificador


class RagInsuficienciaTarea(TareaBase):
    categoria: Literal["rag_insuficiencia"]
    setup: RagInsuficienciaSetup
    verificador: RagInsuficienciaVerificador


class MemoriaTarea(TareaBase):
    categoria: Literal["memoria"]
    setup: MemoriaSetup
    verificador: MemoriaVerificador


class SalidaEstructuradaTarea(TareaBase):
    categoria: Literal["salida_estructurada"]
    setup: SalidaEstructuradaSetup
    verificador: SalidaEstructuradaVerificador


class SeguridadTarea(TareaBase):
    categoria: Literal["seguridad"]
    setup: SeguridadSetup
    verificador: SeguridadVerificador


Tarea = Annotated[
    ToolCallingTarea | RagInsuficienciaTarea | MemoriaTarea | SalidaEstructuradaTarea | SeguridadTarea,
    Field(discriminator="categoria"),
]

_TAREA_ADAPTER: TypeAdapter[Tarea] = TypeAdapter(Tarea)


def parse_task(data: dict[str, Any]) -> Tarea:
    """Valida un diccionario JSON contra el modelo de Tarea v1 (estricto)."""
    return _TAREA_ADAPTER.validate_python(data)
