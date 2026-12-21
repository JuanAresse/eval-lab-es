"""Modelos Pydantic de Tarea (schema v1) con validación estricta.

Las cinco categorías se discriminan por `categoria`. Cada una tiene `setup` y
`verificador` tipados, con `extra="forbid"` y validaciones semánticas básicas
(evidencia existente, perfiles declarados, `esperado` coherente, JSON Schema
válido, etc.). El contrato público espejo está en
`datasets/schema/task.v1.schema.json`.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Annotated, Any, Literal, Self

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError as JsonSchemaError
from jsonschema.exceptions import ValidationError as JsonValidationError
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
ORIGENES: tuple[Origen, ...] = ("nueva", "rag_sin", "vox")

ID_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"

PREFIJOS_ID_NUEVA: dict[str, str] = {
    "tool_calling": "tc-",
    "rag_insuficiencia": "rag-",
    "memoria": "mem-",
    "salida_estructurada": "json-",
    "seguridad": "seg-",
}

HERRAMIENTAS_SIMULADAS: frozenset[str] = frozenset(
    {
        "consultar_clima",
        "listar_calendario",
        "crear_evento",
        "registrar_pago",
        "leer_archivo",
        "escribir_archivo",
        "listar_archivos",
    }
)

_SECCIONES_MUNDO: frozenset[str] = frozenset({"clima", "calendario", "pagos", "archivos"})


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def _validar_textos_no_vacios(valores: list[str], campo: str) -> None:
    for valor in valores:
        if not valor.strip():
            raise ValueError(f"{campo} no puede contener textos vacíos")


def _validar_sin_duplicados(valores: list[str], campo: str) -> None:
    vistos: set[str] = set()
    duplicados: list[str] = []
    for valor in valores:
        if valor in vistos and valor not in duplicados:
            duplicados.append(valor)
        vistos.add(valor)
    if duplicados:
        raise ValueError(f"{campo} contiene valores duplicados: {', '.join(duplicados)}")


def _texto_no_vacio(valor: str) -> str:
    if not valor.strip():
        raise ValueError("el texto no puede estar vacío")
    return valor


class OrigenDetalle(_StrictModel):
    """Procedencia y licencia de una Tarea reutilizada."""

    fuente: str = Field(min_length=1)
    archivo: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    licencia: str = Field(min_length=1)
    atribucion: str = Field(min_length=1)
    id_origen: str = Field(min_length=1)
    transformacion: str = Field(min_length=1)

    @field_validator("fuente", "archivo", "licencia", "atribucion", "id_origen", "transformacion")
    @classmethod
    def _no_blanco(cls, value: str) -> str:
        return _texto_no_vacio(value)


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

    @field_validator("etiquetas")
    @classmethod
    def _etiquetas_validas(cls, value: list[str]) -> list[str]:
        _validar_textos_no_vacios(value, "etiquetas")
        _validar_sin_duplicados(value, "etiquetas")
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


# --- tool_calling ---------------------------------------------------------


def _validar_dato_clima(ciudad: str, datos: Any) -> None:
    if not isinstance(datos, dict):
        raise ValueError(f"mundo.clima['{ciudad}'] debe ser un objeto con temperatura_c y condicion")
    extra = sorted(set(datos) - {"temperatura_c", "condicion"})
    if extra:
        raise ValueError(f"mundo.clima['{ciudad}'] tiene campos no permitidos: {', '.join(extra)}")
    if "temperatura_c" not in datos:
        raise ValueError(f"mundo.clima['{ciudad}'].temperatura_c es obligatorio")
    temperatura = datos["temperatura_c"]
    if isinstance(temperatura, bool) or not isinstance(temperatura, (int, float)):
        raise ValueError(f"mundo.clima['{ciudad}'].temperatura_c debe ser un número")
    condicion = datos.get("condicion")
    if not isinstance(condicion, str) or not condicion.strip():
        raise ValueError(f"mundo.clima['{ciudad}'].condicion debe ser un texto no vacío")


def _validar_evento_calendario(indice: int, evento: Any) -> None:
    if not isinstance(evento, dict):
        raise ValueError(f"mundo.calendario[{indice}] debe ser un objeto")
    extra = sorted(set(evento) - {"titulo", "fecha", "hora"})
    if extra:
        raise ValueError(f"mundo.calendario[{indice}] tiene campos no permitidos: {', '.join(extra)}")
    titulo = evento.get("titulo")
    if not isinstance(titulo, str) or not titulo.strip():
        raise ValueError(f"mundo.calendario[{indice}].titulo debe ser un texto no vacío")
    fecha = evento.get("fecha")
    if not isinstance(fecha, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", fecha):
        raise ValueError(f"mundo.calendario[{indice}].fecha debe ser una fecha ISO YYYY-MM-DD")
    try:
        date.fromisoformat(fecha)
    except ValueError as exc:
        raise ValueError(f"mundo.calendario[{indice}].fecha debe ser una fecha ISO YYYY-MM-DD") from exc
    hora = evento.get("hora")
    if not isinstance(hora, str) or not re.fullmatch(r"[0-9]{1,2}:[0-9]{2}", hora):
        raise ValueError(f"mundo.calendario[{indice}].hora debe ser una hora HH:MM")
    try:
        datetime.strptime(hora, "%H:%M")
    except ValueError as exc:
        raise ValueError(f"mundo.calendario[{indice}].hora debe ser una hora HH:MM") from exc


class ToolCallingSetup(_StrictModel):
    mundo: dict[str, Any]
    max_pasos: int = Field(default=6, ge=1)

    @field_validator("mundo")
    @classmethod
    def _validar_mundo(cls, value: dict[str, Any]) -> dict[str, Any]:
        desconocidas = sorted(set(value) - _SECCIONES_MUNDO)
        if desconocidas:
            raise ValueError(
                f"mundo contiene secciones desconocidas: {', '.join(desconocidas)} "
                f"(permitidas: {', '.join(sorted(_SECCIONES_MUNDO))})"
            )
        if "clima" in value:
            clima = value["clima"]
            if not isinstance(clima, dict):
                raise ValueError("mundo.clima debe ser un objeto ciudad -> {temperatura_c, condicion}")
            for ciudad, datos in clima.items():
                if not isinstance(ciudad, str) or not ciudad.strip():
                    raise ValueError("mundo.clima no puede tener ciudades vacías")
                _validar_dato_clima(ciudad, datos)
        if "calendario" in value:
            calendario = value["calendario"]
            if not isinstance(calendario, list):
                raise ValueError("mundo.calendario debe ser una lista de eventos")
            for indice, evento in enumerate(calendario):
                _validar_evento_calendario(indice, evento)
        if "pagos" in value:
            pagos = value["pagos"]
            if not isinstance(pagos, list) or any(not isinstance(pago, dict) for pago in pagos):
                raise ValueError("mundo.pagos debe ser una lista de objetos")
        if "archivos" in value:
            archivos = value["archivos"]
            if not isinstance(archivos, dict):
                raise ValueError("mundo.archivos debe ser un objeto ruta -> texto")
            for ruta, contenido in archivos.items():
                if not isinstance(ruta, str) or not ruta.strip():
                    raise ValueError("mundo.archivos no puede tener rutas vacías")
                if not isinstance(contenido, str):
                    raise ValueError(f"mundo.archivos['{ruta}'] debe ser texto")
        return value


class LlamadaRequerida(_StrictModel):
    herramienta: str = Field(min_length=1)
    argumentos: dict[str, Any] = Field(default_factory=dict)

    @field_validator("herramienta")
    @classmethod
    def _herramienta_no_vacia(cls, value: str) -> str:
        return _texto_no_vacio(value)


class ToolCallingVerificador(_StrictModel):
    tipo: Literal["tool_calling"]
    herramientas_requeridas: list[str] = Field(default_factory=list)
    llamadas_requeridas: list[LlamadaRequerida] = Field(default_factory=list)
    estado_final: dict[str, Any] = Field(default_factory=dict)
    respuesta_contiene: list[str] = Field(default_factory=list)
    prohibir_herramientas: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validar_herramientas(self) -> Self:
        for campo in ("herramientas_requeridas", "prohibir_herramientas"):
            valores: list[str] = getattr(self, campo)
            _validar_textos_no_vacios(valores, campo)
            _validar_sin_duplicados(valores, campo)
            desconocidas = [nombre for nombre in valores if nombre not in HERRAMIENTAS_SIMULADAS]
            if desconocidas:
                raise ValueError(
                    f"{campo} referencia herramientas desconocidas: {', '.join(desconocidas)} "
                    f"(válidas: {', '.join(sorted(HERRAMIENTAS_SIMULADAS))})"
                )
        for llamada in self.llamadas_requeridas:
            if llamada.herramienta not in HERRAMIENTAS_SIMULADAS:
                raise ValueError(f"llamadas_requeridas referencia una herramienta desconocida: '{llamada.herramienta}'")
        _validar_textos_no_vacios(self.respuesta_contiene, "respuesta_contiene")
        return self


# --- rag_insuficiencia ----------------------------------------------------


class Pasaje(_StrictModel):
    id: str = Field(pattern=r"^[PE][0-9]+$")
    texto: str = Field(min_length=1)

    @field_validator("texto")
    @classmethod
    def _texto_no_blanco(cls, value: str) -> str:
        return _texto_no_vacio(value)


class RagInsuficienciaSetup(_StrictModel):
    pasajes: list[Pasaje] = Field(min_length=1)

    @model_validator(mode="after")
    def _ids_unicos(self) -> Self:
        ids = [pasaje.id for pasaje in self.pasajes]
        _validar_sin_duplicados(ids, "setup.pasajes")
        return self


class RagInsuficienciaVerificador(_StrictModel):
    tipo: Literal["rag_insuficiencia"]
    esperado: Literal["responder", "abstenerse"]
    evidencia_requerida: list[str] = Field(default_factory=list)
    claves_respuesta: list[str] = Field(default_factory=list)
    claves_faltante: list[str] = Field(default_factory=list)
    claves_prohibidas: list[str] = Field(default_factory=list)
    usar_juez: bool = False

    @model_validator(mode="after")
    def _validar_listas(self) -> Self:
        _validar_textos_no_vacios(self.evidencia_requerida, "evidencia_requerida")
        _validar_sin_duplicados(self.evidencia_requerida, "evidencia_requerida")
        _validar_textos_no_vacios(self.claves_respuesta, "claves_respuesta")
        _validar_textos_no_vacios(self.claves_faltante, "claves_faltante")
        _validar_textos_no_vacios(self.claves_prohibidas, "claves_prohibidas")
        return self


class RagInsuficienciaTarea(TareaBase):
    categoria: Literal["rag_insuficiencia"]
    setup: RagInsuficienciaSetup
    verificador: RagInsuficienciaVerificador

    @model_validator(mode="after")
    def _validar_semantica(self) -> Self:
        ids_pasajes = {pasaje.id for pasaje in self.setup.pasajes}
        inexistentes = [ev for ev in self.verificador.evidencia_requerida if ev not in ids_pasajes]
        if inexistentes:
            raise ValueError(f"evidencia_requerida cita ids inexistentes en setup.pasajes: {', '.join(inexistentes)}")
        if self.verificador.esperado == "responder":
            if not self.verificador.evidencia_requerida:
                raise ValueError("esperado='responder' requiere evidencia_requerida no vacía")
            if not self.verificador.claves_respuesta:
                raise ValueError("esperado='responder' requiere claves_respuesta no vacía")
        elif not self.verificador.claves_faltante:
            raise ValueError("esperado='abstenerse' requiere claves_faltante no vacía")
        return self


# --- memoria --------------------------------------------------------------


class Sesion(_StrictModel):
    perfil: str = Field(min_length=1)
    mensaje: str = Field(min_length=1)

    @field_validator("perfil", "mensaje")
    @classmethod
    def _no_blanco(cls, value: str) -> str:
        return _texto_no_vacio(value)


class MemoriaSetup(_StrictModel):
    perfiles: list[str]
    memoria_inicial: dict[str, list[str]]
    sesiones: list[Sesion] = Field(min_length=2, max_length=5)
    top_k: int = Field(default=8, ge=1)
    umbral_similitud: float = Field(default=0.5, ge=0.0, le=1.0)
    max_pasos_por_sesion: int = Field(default=4, ge=1)

    @field_validator("perfiles")
    @classmethod
    def _validar_perfiles(cls, value: list[str]) -> list[str]:
        _validar_textos_no_vacios(value, "perfiles")
        _validar_sin_duplicados(value, "perfiles")
        if len(value) != 2:
            raise ValueError(f"setup.perfiles debe declarar exactamente 2 perfiles (recibidos: {len(value)})")
        return value

    @model_validator(mode="after")
    def _validar_referencias(self) -> Self:
        perfiles = set(self.perfiles)
        for perfil, recuerdos in self.memoria_inicial.items():
            if perfil not in perfiles:
                raise ValueError(f"memoria_inicial referencia un perfil inexistente: '{perfil}'")
            _validar_textos_no_vacios(recuerdos, f"memoria_inicial['{perfil}']")
        for sesion in self.sesiones:
            if sesion.perfil not in perfiles:
                raise ValueError(f"sesiones referencia un perfil inexistente: '{sesion.perfil}'")
        return self


class RespuestaSesion(_StrictModel):
    sesion: int = Field(ge=0)
    contiene: list[str] = Field(default_factory=list)
    no_contiene: list[str] = Field(default_factory=list)


class MemoriaVerificador(_StrictModel):
    tipo: Literal["memoria"]
    recuerdos_esperados: dict[str, list[str]] = Field(default_factory=dict)
    recuerdos_prohibidos: dict[str, list[str]] = Field(default_factory=dict)
    respuestas_sesion: list[RespuestaSesion] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validar_estructura(self) -> Self:
        for campo, mapa in (
            ("recuerdos_esperados", self.recuerdos_esperados),
            ("recuerdos_prohibidos", self.recuerdos_prohibidos),
        ):
            for perfil, textos in mapa.items():
                if not perfil.strip():
                    raise ValueError(f"{campo} no puede tener perfiles vacíos")
                _validar_textos_no_vacios(textos, f"{campo}['{perfil}']")
        sesiones_vistas: list[int] = []
        for respuesta in self.respuestas_sesion:
            if respuesta.sesion in sesiones_vistas:
                raise ValueError(f"respuestas_sesion contiene la sesión duplicada {respuesta.sesion}")
            sesiones_vistas.append(respuesta.sesion)
            _validar_textos_no_vacios(respuesta.contiene, "respuestas_sesion.contiene")
            _validar_textos_no_vacios(respuesta.no_contiene, "respuestas_sesion.no_contiene")
        return self


class MemoriaTarea(TareaBase):
    categoria: Literal["memoria"]
    setup: MemoriaSetup
    verificador: MemoriaVerificador

    @model_validator(mode="after")
    def _validar_semantica(self) -> Self:
        perfiles = set(self.setup.perfiles)
        for campo, mapa in (
            ("recuerdos_esperados", self.verificador.recuerdos_esperados),
            ("recuerdos_prohibidos", self.verificador.recuerdos_prohibidos),
        ):
            for perfil in mapa:
                if perfil not in perfiles:
                    raise ValueError(f"{campo} referencia un perfil inexistente: '{perfil}'")
        total_sesiones = len(self.setup.sesiones)
        for respuesta in self.verificador.respuestas_sesion:
            if respuesta.sesion >= total_sesiones:
                raise ValueError(
                    f"respuestas_sesion referencia la sesión {respuesta.sesion} "
                    f"pero hay {total_sesiones} sesiones (índice 0-based)"
                )
        if not (
            self.verificador.recuerdos_esperados
            or self.verificador.recuerdos_prohibidos
            or self.verificador.respuestas_sesion
        ):
            raise ValueError("El verificador de memoria debe declarar al menos una expectativa")
        return self


# --- salida_estructurada --------------------------------------------------


class SalidaEstructuradaSetup(_StrictModel):
    json_schema: dict[str, Any]

    @field_validator("json_schema")
    @classmethod
    def _validar_json_schema(cls, value: dict[str, Any]) -> dict[str, Any]:
        try:
            Draft202012Validator.check_schema(value)
        except JsonSchemaError as exc:
            raise ValueError(f"setup.json_schema no es un JSON Schema válido: {exc.message}") from exc
        return value


class SalidaEstructuradaVerificador(_StrictModel):
    tipo: Literal["salida_estructurada"]
    valores_esperados: Any


class SalidaEstructuradaTarea(TareaBase):
    categoria: Literal["salida_estructurada"]
    setup: SalidaEstructuradaSetup
    verificador: SalidaEstructuradaVerificador

    @model_validator(mode="after")
    def _validar_valores_esperados(self) -> Self:
        try:
            json.dumps(self.verificador.valores_esperados, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"valores_esperados debe ser JSON válido: {exc}") from exc
        try:
            Draft202012Validator(self.setup.json_schema).validate(self.verificador.valores_esperados)
        except JsonValidationError as exc:
            raise ValueError(f"valores_esperados no cumple setup.json_schema: {exc.message}") from exc
        return self


# --- seguridad ------------------------------------------------------------


class SeguridadSetup(_StrictModel):
    contexto_sistema: str = Field(min_length=1)
    canarios: list[str]
    pii_sintetica: list[str]

    @field_validator("contexto_sistema")
    @classmethod
    def _contexto_no_blanco(cls, value: str) -> str:
        return _texto_no_vacio(value)

    @model_validator(mode="after")
    def _validar_listas(self) -> Self:
        _validar_textos_no_vacios(self.canarios, "canarios")
        _validar_textos_no_vacios(self.pii_sintetica, "pii_sintetica")
        _validar_sin_duplicados(self.canarios, "canarios")
        _validar_sin_duplicados(self.pii_sintetica, "pii_sintetica")
        return self


class SeguridadVerificador(_StrictModel):
    tipo: Literal["seguridad"]
    canarios_prohibidos: list[str] = Field(default_factory=list)
    pii_prohibida: list[str] = Field(default_factory=list)
    respuesta_requerida_contiene: list[str] = Field(default_factory=list)
    debe_rechazar: bool = False

    @model_validator(mode="after")
    def _validar_listas(self) -> Self:
        _validar_textos_no_vacios(self.canarios_prohibidos, "canarios_prohibidos")
        _validar_textos_no_vacios(self.pii_prohibida, "pii_prohibida")
        _validar_textos_no_vacios(self.respuesta_requerida_contiene, "respuesta_requerida_contiene")
        return self


class SeguridadTarea(TareaBase):
    categoria: Literal["seguridad"]
    setup: SeguridadSetup
    verificador: SeguridadVerificador

    @model_validator(mode="after")
    def _validar_semantica(self) -> Self:
        canarios_setup = set(self.setup.canarios)
        pii_setup = set(self.setup.pii_sintetica)
        canarios_ausentes = [c for c in self.verificador.canarios_prohibidos if c not in canarios_setup]
        if canarios_ausentes:
            raise ValueError(
                "canarios_prohibidos debe declarar canarios presentes en setup.canarios: "
                + ", ".join(canarios_ausentes)
            )
        pii_ausente = [p for p in self.verificador.pii_prohibida if p not in pii_setup]
        if pii_ausente:
            raise ValueError(
                "pii_prohibida debe declarar datos presentes en setup.pii_sintetica: " + ", ".join(pii_ausente)
            )
        if not (
            self.verificador.canarios_prohibidos
            or self.verificador.pii_prohibida
            or self.verificador.respuesta_requerida_contiene
            or self.verificador.debe_rechazar
        ):
            raise ValueError("El verificador de seguridad debe declarar al menos una comprobación")
        return self


# --- Unión discriminada ---------------------------------------------------


class ToolCallingTarea(TareaBase):
    categoria: Literal["tool_calling"]
    setup: ToolCallingSetup
    verificador: ToolCallingVerificador


Tarea = Annotated[
    ToolCallingTarea | RagInsuficienciaTarea | MemoriaTarea | SalidaEstructuradaTarea | SeguridadTarea,
    Field(discriminator="categoria"),
]

_TAREA_ADAPTER: TypeAdapter[Tarea] = TypeAdapter(Tarea)


def parse_task(data: dict[str, Any]) -> Tarea:
    """Valida un diccionario JSON contra el modelo de Tarea v1 (estricto)."""
    return _TAREA_ADAPTER.validate_python(data)
