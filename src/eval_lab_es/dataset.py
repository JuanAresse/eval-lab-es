"""Carga de Banco de tareas en JSONL, validación y hashes canónicos."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from eval_lab_es.schemas import Tarea, parse_task


class DatasetError(ValueError):
    """Error de dominio al leer o validar un Banco de tareas."""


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


def file_sha256(path: str | Path) -> str:
    """SHA-256 de los bytes exactos de un archivo."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def _format_validation_error(exc: ValidationError) -> str:
    partes: list[str] = []
    for error in exc.errors():
        loc = ".".join(str(paso) for paso in error["loc"]) or "(raíz)"
        partes.append(f"{loc}: {error['msg']}")
    return "; ".join(partes)


def load_tasks(path: str | Path) -> list[Tarea]:
    """Carga un JSONL de Tareas, las valida contra el schema v1 y rechaza ids duplicados.

    Lanza DatasetError con detalle legible (línea, campo y motivo) si algo falla.
    """
    ruta = Path(path)
    try:
        lineas = ruta.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise DatasetError(f"No se pudo leer el Banco de tareas en {ruta}: {exc}") from exc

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
        if tarea.id in vistos:
            errores.append(f"línea {numero}: id duplicado '{tarea.id}' (ya visto en línea {vistos[tarea.id]})")
            continue
        vistos[tarea.id] = numero
        tareas.append(tarea)

    if errores:
        raise DatasetError("Banco de tareas inválido:\n" + "\n".join(errores))
    return tareas
