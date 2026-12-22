"""Carga de Banco de tareas en JSONL, validación, hashes canónicos y Manifiesto."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import ValidationError

from eval_lab_es.schemas import CATEGORIAS, ORIGENES, Tarea, parse_task

NORMALIZACION_MANIFIESTO = "UTF-8, saltos LF"
SCHEMA_VERSION_MANIFIESTO = 1
_CAMPOS_MANIFIESTO: tuple[str, ...] = (
    "schema_version",
    "fecha_congelamiento",
    "commit",
    "sha256_banco",
    "sha256_schema",
    "n_tareas",
    "composicion",
    "categorias_opcionales",
    "normalizacion",
    "nota",
)
_FECHA_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class DatasetError(ValueError):
    """Error de dominio al leer o validar un Banco de tareas o su Manifiesto."""


def canonical_json(obj: Any) -> str:
    """JSON canónico: claves ordenadas, sin espacios y UTF-8 sin escapar."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha256_canonical(obj: Any) -> str:
    """SHA-256 en hex del JSON canónico de un objeto."""
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def task_to_dict(task: Tarea) -> dict[str, Any]:
    """Convierte una Tarea a diccionario JSON plano."""
    return task.model_dump(mode="json")


def task_sha256(task: Tarea) -> str:
    """Hash canónico de una Tarea (independiente del orden de claves de entrada)."""
    return sha256_canonical(task_to_dict(task))


def tasks_sha256(tasks: Sequence[Tarea]) -> str:
    """Hash canónico de una secuencia de Tareas en su orden dado."""
    return sha256_canonical([task_to_dict(task) for task in tasks])


def canonical_file_sha256(path: str | Path) -> str:
    """SHA-256 canónico de un archivo: bytes con saltos CRLF normalizados a LF."""
    datos = Path(path).read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(datos).hexdigest()


def file_sha256(path: str | Path) -> str:
    """Alias de `canonical_file_sha256` (hash estable entre LF y CRLF)."""
    return canonical_file_sha256(path)


def default_schema_path() -> Path:
    """Ruta del JSON Schema v1 (`datasets/schema/task.v1.schema.json`).

    Busca en el directorio actual y hasta 5 padres (funciona con el paquete
    instalado en site-packages dentro de la imagen Docker, donde los datos viven
    en el WORKDIR) y, si no aparece, en la raíz del repo derivada del paquete
    (layout `src/`).
    """
    relativo = Path("datasets") / "schema" / "task.v1.schema.json"
    actual = Path.cwd().resolve()
    for candidato in (actual, *list(actual.parents)[:5]):
        ruta = candidato / relativo
        if ruta.is_file():
            return ruta
    ruta_repo = Path(__file__).resolve().parents[2] / relativo
    if ruta_repo.is_file():
        return ruta_repo
    return actual / relativo


def load_schema(path: str | Path | None = None) -> dict[str, Any]:
    """Lee y valida un JSON Schema (draft 2020-12). Sin ruta usa el schema v1 del repo."""
    ruta = default_schema_path() if path is None else Path(path)
    try:
        texto = ruta.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise DatasetError(f"No se pudo leer el JSON Schema {ruta}: {exc}") from exc
    try:
        schema = json.loads(texto)
    except json.JSONDecodeError as exc:
        raise DatasetError(f"El JSON Schema {ruta} no es JSON válido: {exc.msg}") from exc
    if not isinstance(schema, dict):
        raise DatasetError(f"El JSON Schema {ruta} debe ser un objeto JSON")
    _validar_schema_json(schema, str(ruta))
    return schema


def _validar_schema_json(schema: Mapping[str, Any], origen: str) -> None:
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise DatasetError(f"El JSON Schema {origen} no es un schema válido: {exc.message}") from exc


def _resolver_schema(schema: Mapping[str, Any] | str | Path | None) -> dict[str, Any]:
    if schema is None:
        return load_schema()
    if isinstance(schema, Mapping):
        schema_dict = dict(schema)
        _validar_schema_json(schema_dict, "proporcionado")
        return schema_dict
    return load_schema(schema)


def _validar_contra_schema(data: dict[str, Any], validator: Draft202012Validator) -> list[str]:
    errores: list[str] = []
    for error in validator.iter_errors(data):
        errores.append(f"{error.json_path}: {error.message}")
    return errores


def _format_validation_error(exc: ValidationError) -> str:
    partes: list[str] = []
    for error in exc.errors():
        loc = ".".join(str(paso) for paso in error["loc"]) or "(raíz)"
        partes.append(f"{loc}: {error['msg']}")
    return "; ".join(partes)


def load_tasks(
    path: str | Path,
    schema: Mapping[str, Any] | str | Path | None = None,
) -> list[Tarea]:
    """Carga un JSONL de Tareas, valida Pydantic + JSON Schema y devuelve ordenado por `id`.

    Rechaza ids duplicados y lanza DatasetError con detalle legible (línea, campo
    y motivo) si algo falla. El schema por defecto es el v1 del repositorio.
    """
    ruta = Path(path)
    try:
        lineas = ruta.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise DatasetError(f"No se pudo leer el Banco de tareas en {ruta}: {exc}") from exc
    schema_dict = _resolver_schema(schema)
    try:
        validator = Draft202012Validator(schema_dict)
    except SchemaError as exc:
        raise DatasetError(f"El JSON Schema proporcionado no es válido: {exc.message}") from exc

    tareas: list[Tarea] = []
    vistos: dict[str, int] = {}
    errores: list[str] = []
    for numero, linea in enumerate(lineas, start=1):
        if not linea.strip():
            continue
        try:
            data = json.loads(linea)
        except json.JSONDecodeError as exc:
            errores.append(f"línea {numero}: JSON inválido ({exc.msg})")
            continue
        if not isinstance(data, dict):
            errores.append(f"línea {numero}: la Tarea debe ser un objeto JSON")
            continue
        try:
            tarea = parse_task(data)
        except ValidationError as exc:
            errores.append(f"línea {numero}: {_format_validation_error(exc)}")
            continue
        errores_schema = _validar_contra_schema(data, validator)
        if errores_schema:
            errores.append(f"línea {numero}: no cumple el JSON Schema: {'; '.join(errores_schema)}")
            continue
        if tarea.id in vistos:
            errores.append(f"línea {numero}: id duplicado '{tarea.id}' (ya visto en línea {vistos[tarea.id]})")
            continue
        vistos[tarea.id] = numero
        tareas.append(tarea)

    if errores:
        raise DatasetError("Banco de tareas inválido:\n" + "\n".join(errores))
    tareas.sort(key=lambda tarea: tarea.id)
    return tareas


def composicion(tasks: Sequence[Tarea]) -> dict[str, dict[str, int]]:
    """Recuento por categoría y origen, con todas las claves (incluso en cero)."""
    por_categoria: dict[str, int] = {categoria: 0 for categoria in CATEGORIAS}
    por_origen: dict[str, int] = {origen: 0 for origen in ORIGENES}
    for task in tasks:
        por_categoria[task.categoria] = por_categoria.get(task.categoria, 0) + 1
        por_origen[task.origen] = por_origen.get(task.origen, 0) + 1
    return {"por_categoria": por_categoria, "por_origen": por_origen}


def categorias_opcionales(tasks: Sequence[Tarea]) -> list[str]:
    """Categorías con al menos una Tarea etiquetada `opcional` (ordenadas y únicas)."""
    return sorted({task.categoria for task in tasks if "opcional" in task.etiquetas})


def _verificar_orden_estricto_ids(path: str | Path) -> None:
    """Exige que los `id` del JSONL estén estrictamente ordenados por orden de líneas."""
    ruta = Path(path)
    try:
        lineas = ruta.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise DatasetError(f"No se pudo leer el Banco de tareas en {ruta}: {exc}") from exc
    vistos: set[str] = set()
    anterior: str | None = None
    for numero, linea in enumerate(lineas, start=1):
        if not linea.strip():
            continue
        try:
            data = json.loads(linea)
        except json.JSONDecodeError as exc:
            raise DatasetError(f"línea {numero}: JSON inválido ({exc.msg})") from exc
        if not isinstance(data, dict) or not isinstance(data.get("id"), str):
            raise DatasetError(f"línea {numero}: la Tarea debe ser un objeto JSON con 'id' de texto")
        identificador = data["id"]
        if identificador in vistos:
            raise DatasetError(f"El Banco de tareas tiene id duplicado '{identificador}' en línea {numero}")
        if anterior is not None and identificador <= anterior:
            raise DatasetError(
                "El Banco de tareas debe estar estrictamente ordenado por id (ascendente): "
                f"línea {numero} tiene '{identificador}' después de '{anterior}'"
            )
        vistos.add(identificador)
        anterior = identificador


def git_commit(cwd: str | Path | None = None) -> str:
    """Short hash del commit actual o 'desconocido' si no se puede obtener."""
    try:
        resultado = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "desconocido"
    if resultado.returncode != 0:
        return "desconocido"
    return resultado.stdout.strip() or "desconocido"


def _validar_fecha_congelamiento(fecha: Any) -> str:
    if not isinstance(fecha, str) or not _FECHA_PATTERN.fullmatch(fecha):
        raise ValueError(f"fecha_congelamiento debe tener formato YYYY-MM-DD: {fecha!r}")
    try:
        date.fromisoformat(fecha)
    except ValueError as exc:
        raise ValueError(f"fecha_congelamiento inválida (formato YYYY-MM-DD): '{fecha}'") from exc
    return fecha


def generar_manifiesto(
    dataset_path: str | Path,
    schema_path: str | Path,
    fecha: str,
    nota: str = "",
    commit: str | None = None,
) -> dict[str, Any]:
    """Valida el Banco contra el schema, exige orden estricto por `id` y construye su Manifiesto v1."""
    fecha_valida = _validar_fecha_congelamiento(fecha)
    schema = load_schema(schema_path)
    tareas = load_tasks(dataset_path, schema=schema)
    if not tareas:
        raise DatasetError("El Banco de tareas está vacío; no se puede generar un Manifiesto")
    _verificar_orden_estricto_ids(dataset_path)
    if commit is None:
        commit_valor = git_commit()
    else:
        if not isinstance(commit, str) or not commit.strip():
            raise ValueError("commit debe ser un texto no vacío")
        commit_valor = commit.strip()
    if not isinstance(nota, str):
        raise ValueError("nota debe ser texto")
    return {
        "schema_version": SCHEMA_VERSION_MANIFIESTO,
        "fecha_congelamiento": fecha_valida,
        "commit": commit_valor,
        "sha256_banco": canonical_file_sha256(dataset_path),
        "sha256_schema": canonical_file_sha256(schema_path),
        "n_tareas": len(tareas),
        "composicion": composicion(tareas),
        "categorias_opcionales": categorias_opcionales(tareas),
        "normalizacion": NORMALIZACION_MANIFIESTO,
        "nota": nota,
    }


def escribir_manifiesto(manifiesto: Mapping[str, Any], out_path: str | Path) -> Path:
    """Escribe un Manifiesto en JSON legible con saltos LF."""
    ruta = Path(out_path)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(manifiesto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return ruta


def _leer_manifiesto(manifest_path: str | Path) -> dict[str, Any]:
    ruta = Path(manifest_path)
    try:
        texto = ruta.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise DatasetError(f"No se pudo leer el Manifiesto {ruta}: {exc}") from exc
    try:
        data = json.loads(texto)
    except json.JSONDecodeError as exc:
        raise DatasetError(f"El Manifiesto {ruta} no es JSON válido: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise DatasetError(f"El Manifiesto {ruta} debe ser un objeto JSON")
    return data


def _validar_sha256_manifiesto(valor: Any, campo: str) -> None:
    if not isinstance(valor, str) or not _SHA256_PATTERN.fullmatch(valor):
        raise DatasetError(f"Manifiesto inválido: {campo} debe ser un SHA-256 hex de 64 caracteres")


def _validar_composicion_manifiesto(valor: Any) -> None:
    if not isinstance(valor, dict):
        raise DatasetError("Manifiesto inválido: composicion debe ser un objeto")
    extra = sorted(set(valor) - {"por_categoria", "por_origen"})
    if extra:
        raise DatasetError(f"Manifiesto inválido: composicion tiene claves desconocidas: {', '.join(extra)}")
    for clave, validas in (("por_categoria", set(CATEGORIAS)), ("por_origen", set(ORIGENES))):
        if clave not in valor:
            raise DatasetError(f"Manifiesto inválido: composicion requiere '{clave}'")
        mapa = valor[clave]
        if not isinstance(mapa, dict):
            raise DatasetError(f"Manifiesto inválido: composicion.{clave} debe ser un objeto")
        for nombre, conteo in mapa.items():
            if not isinstance(nombre, str) or nombre not in validas:
                raise DatasetError(f"Manifiesto inválido: composicion.{clave} tiene clave desconocida '{nombre}'")
            if isinstance(conteo, bool) or not isinstance(conteo, int) or conteo < 0:
                raise DatasetError(f"Manifiesto inválido: composicion.{clave}['{nombre}'] debe ser un entero >= 0")


def _validar_categorias_opcionales_manifiesto(valor: Any) -> None:
    if not isinstance(valor, list):
        raise DatasetError("Manifiesto inválido: categorias_opcionales debe ser una lista de categorías")
    for elemento in valor:
        if not isinstance(elemento, str) or elemento not in CATEGORIAS:
            raise DatasetError(f"Manifiesto inválido: categorias_opcionales contiene un valor inválido: {elemento!r}")


def _validar_estructura_manifiesto(data: dict[str, Any]) -> None:
    faltantes = [campo for campo in _CAMPOS_MANIFIESTO if campo not in data]
    if faltantes:
        raise DatasetError(f"Manifiesto inválido: faltan campos: {', '.join(faltantes)}")
    extra = sorted(set(data) - set(_CAMPOS_MANIFIESTO))
    if extra:
        raise DatasetError(f"Manifiesto inválido: campos desconocidos: {', '.join(extra)}")
    schema_version = data["schema_version"]
    if isinstance(schema_version, bool) or schema_version != SCHEMA_VERSION_MANIFIESTO:
        raise DatasetError(f"Manifiesto inválido: schema_version debe ser {SCHEMA_VERSION_MANIFIESTO}")
    try:
        _validar_fecha_congelamiento(data["fecha_congelamiento"])
    except ValueError as exc:
        raise DatasetError(f"Manifiesto inválido: {exc}") from exc
    commit = data["commit"]
    if not isinstance(commit, str) or not commit.strip():
        raise DatasetError("Manifiesto inválido: commit debe ser un texto no vacío")
    _validar_sha256_manifiesto(data["sha256_banco"], "sha256_banco")
    _validar_sha256_manifiesto(data["sha256_schema"], "sha256_schema")
    n_tareas = data["n_tareas"]
    if isinstance(n_tareas, bool) or not isinstance(n_tareas, int) or n_tareas < 0:
        raise DatasetError("Manifiesto inválido: n_tareas debe ser un entero >= 0")
    _validar_composicion_manifiesto(data["composicion"])
    _validar_categorias_opcionales_manifiesto(data["categorias_opcionales"])
    if data["normalizacion"] != NORMALIZACION_MANIFIESTO:
        raise DatasetError(f"Manifiesto inválido: normalizacion debe ser '{NORMALIZACION_MANIFIESTO}'")
    if not isinstance(data["nota"], str):
        raise DatasetError("Manifiesto inválido: nota debe ser texto")


def verificar_manifiesto(
    dataset_path: str | Path,
    manifest_path: str | Path,
    schema_path: str | Path | None = None,
) -> dict[str, Any]:
    """Verifica offline un Manifiesto contra el Banco y el JSON Schema.

    Comprueba estructura del Manifiesto, SHA-256 de banco y schema (normalizando
    LF), validez de cada Tarea, orden estricto por `id`, recuentos, composición y
    categorías opcionales. Devuelve el Manifiesto validado o lanza DatasetError
    indicando la discrepancia.
    """
    manifiesto = _leer_manifiesto(manifest_path)
    _validar_estructura_manifiesto(manifiesto)

    ruta_schema = default_schema_path() if schema_path is None else Path(schema_path)
    schema = load_schema(ruta_schema)

    ruta_banco = Path(dataset_path)
    try:
        sha_banco = canonical_file_sha256(ruta_banco)
    except OSError as exc:
        raise DatasetError(f"No se pudo leer el Banco de tareas en {ruta_banco}: {exc}") from exc
    if sha_banco != manifiesto["sha256_banco"]:
        raise DatasetError(
            "sha256_banco no coincide: el Manifiesto declara "
            f"{manifiesto['sha256_banco']} y el Banco calcula {sha_banco} (¿archivo alterado?)"
        )
    try:
        sha_schema = canonical_file_sha256(ruta_schema)
    except OSError as exc:
        raise DatasetError(f"No se pudo leer el JSON Schema {ruta_schema}: {exc}") from exc
    if sha_schema != manifiesto["sha256_schema"]:
        raise DatasetError(
            "sha256_schema no coincide: el Manifiesto declara "
            f"{manifiesto['sha256_schema']} y el Schema calcula {sha_schema} (¿schema alterado?)"
        )

    tareas = load_tasks(ruta_banco, schema=schema)
    _verificar_orden_estricto_ids(ruta_banco)
    if len(tareas) != manifiesto["n_tareas"]:
        raise DatasetError(
            f"n_tareas no coincide: el Manifiesto declara {manifiesto['n_tareas']} y el Banco tiene {len(tareas)}"
        )
    composicion_actual = composicion(tareas)
    if manifiesto["composicion"] != composicion_actual:
        raise DatasetError(
            "composicion no coincide con el Banco: "
            f"Manifiesto={json.dumps(manifiesto['composicion'], ensure_ascii=False, sort_keys=True)} "
            f"Banco={json.dumps(composicion_actual, ensure_ascii=False, sort_keys=True)}"
        )
    categorias_actuales = categorias_opcionales(tareas)
    if manifiesto["categorias_opcionales"] != categorias_actuales:
        raise DatasetError(
            "categorias_opcionales no coincide con el Banco: "
            f"Manifiesto={json.dumps(manifiesto['categorias_opcionales'], ensure_ascii=False)} "
            f"Banco={json.dumps(categorias_actuales, ensure_ascii=False)}"
        )
    return manifiesto
