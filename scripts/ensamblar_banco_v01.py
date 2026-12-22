"""Ensambla el Banco de tareas v0.1 congelado y su Manifiesto.

Qué hace
--------
- Lee explícitamente los siete JSONL de `datasets/v0.1/tareas/`:
  `tool_calling`, `rag_insuficiencia`, `memoria`, `salida_estructurada`,
  `seguridad`, `rag_sin` y `vox`.
- Valida cada Tarea contra el JSON Schema v1 y Pydantic (`load_tasks`), rechaza
  ids duplicados incluso entre archivos y ordena las Tareas por `id`.
- Exige que el total quede en el rango 100–150 Tareas de la v0.1.
- Escribe `datasets/v0.1/banco.jsonl` (UTF-8, LF, una Tarea por línea).
- Genera `datasets/v0.1/manifiesto.json` con fecha de congelamiento
  `2026-12-21`, commit actual y una `nota` con la composición real y la
  objetivo (60 nuevas + 45 rag_sin + 15 vox = 120; seguridad básica incluida;
  Vox reutilizado con confirmación P2 y licencia MIT).
- Verifica offline el resultado con `eval-lab dataset verify`.

Uso
---
    python -X utf8 scripts/ensamblar_banco_v01.py

Devuelve 0 si ensambla y verifica; 1 con error legible si algo falla (no deja
un banco o manifiesto nuevos a medias).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from eval_lab_es.cli import main as cli_main  # noqa: E402
from eval_lab_es.dataset import (  # noqa: E402
    DatasetError,
    escribir_manifiesto,
    generar_manifiesto,
    load_schema,
    load_tasks,
    task_to_dict,
)
from eval_lab_es.schemas import CATEGORIAS, RagInsuficienciaTarea, Tarea  # noqa: E402

FUENTES: tuple[str, ...] = (
    "tool_calling",
    "rag_insuficiencia",
    "memoria",
    "salida_estructurada",
    "seguridad",
    "rag_sin",
    "vox",
)
FECHA_CONGELAMIENTO = "2026-12-21"
MIN_TAREAS = 100
MAX_TAREAS = 150
DEFAULT_TAREAS_DIR = REPO_ROOT / "datasets" / "v0.1" / "tareas"
DEFAULT_BANCO = REPO_ROOT / "datasets" / "v0.1" / "banco.jsonl"
DEFAULT_MANIFIESTO = REPO_ROOT / "datasets" / "v0.1" / "manifiesto.json"
DEFAULT_SCHEMA = REPO_ROOT / "datasets" / "schema" / "task.v1.schema.json"

_FECHA_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class ErrorEnsamblado(ValueError):
    """Error de dominio al ensamblar o verificar el Banco v0.1."""


def _validar_fecha(fecha: str) -> str:
    if not isinstance(fecha, str) or not _FECHA_RE.fullmatch(fecha):
        raise ErrorEnsamblado(f"fecha de congelamiento inválida (YYYY-MM-DD): {fecha!r}")
    try:
        date.fromisoformat(fecha)
    except ValueError as exc:
        raise ErrorEnsamblado(f"fecha de congelamiento inválida (YYYY-MM-DD): '{fecha}'") from exc
    return fecha


def cargar_fuentes(tareas_dir: Path, schema_path: Path) -> dict[str, list[Tarea]]:
    """Carga y valida los siete JSONL explícitos; rechaza ids duplicados entre archivos."""
    if not tareas_dir.is_dir():
        raise ErrorEnsamblado(f"No existe el directorio de Tareas {tareas_dir}")
    try:
        schema = load_schema(schema_path)
    except DatasetError as exc:
        raise ErrorEnsamblado(str(exc)) from exc

    fuentes: dict[str, list[Tarea]] = {}
    vistos: dict[str, str] = {}
    duplicados: dict[str, list[str]] = {}
    for nombre in FUENTES:
        ruta = tareas_dir / f"{nombre}.jsonl"
        if not ruta.is_file():
            raise ErrorEnsamblado(f"Falta el archivo fuente '{nombre}.jsonl' en {tareas_dir}")
        try:
            tareas = load_tasks(ruta, schema=schema)
        except DatasetError as exc:
            raise ErrorEnsamblado(f"Archivo fuente '{ruta.name}' inválido: {exc}") from exc
        if not tareas:
            raise ErrorEnsamblado(f"El archivo fuente '{ruta.name}' no contiene Tareas")
        for tarea in tareas:
            if tarea.id in vistos:
                origenes = duplicados.setdefault(tarea.id, [vistos[tarea.id]])
                if nombre not in origenes:
                    origenes.append(nombre)
            else:
                vistos[tarea.id] = nombre
        fuentes[nombre] = tareas

    if duplicados:
        detalle = ", ".join(
            f"'{tarea_id}' ({', '.join(origenes)})" for tarea_id, origenes in sorted(duplicados.items())
        )
        raise ErrorEnsamblado(f"ids duplicados entre archivos fuente: {detalle}")
    return fuentes


def componer_nota(tareas: Sequence[Tarea], fecha: str) -> str:
    """Nota del Manifiesto: composición real y objetivo, licencias y confirmaciones."""
    total = len(tareas)
    nuevas = [tarea for tarea in tareas if tarea.origen == "nueva"]
    rag_sin = [tarea for tarea in tareas if tarea.origen == "rag_sin"]
    vox = [tarea for tarea in tareas if tarea.origen == "vox"]

    por_categoria_nuevas = Counter(tarea.categoria for tarea in nuevas)
    detalle_nuevas = ", ".join(f"{categoria} {por_categoria_nuevas.get(categoria, 0)}" for categoria in CATEGORIAS)

    rag_sin_respondibles = sum(
        1 for tarea in rag_sin if isinstance(tarea, RagInsuficienciaTarea) and tarea.verificador.esperado == "responder"
    )
    rag_sin_insuficiencias = sum(
        1
        for tarea in rag_sin
        if isinstance(tarea, RagInsuficienciaTarea) and tarea.verificador.esperado == "abstenerse"
    )
    vox_tool_calling = sum(1 for tarea in vox if tarea.categoria == "tool_calling")
    vox_memoria = sum(1 for tarea in vox if tarea.categoria == "memoria")

    return (
        f"Banco v0.1 congelado el {fecha}. Composición real: {total} Tareas = "
        f"{len(nuevas)} nuevas ({detalle_nuevas}; seguridad básica incluida) + "
        f"{len(rag_sin)} rag_sin ({rag_sin_respondibles} respondibles v2 + "
        f"{rag_sin_insuficiencias} insuficiencias v3; confirmación P1, licencia MIT, "
        "bancos públicos dev/regresión, sin holdout v4) + "
        f"{len(vox)} vox ({vox_tool_calling} tool calling + {vox_memoria} memoria; "
        "Vox reutilizado con confirmación P2 y licencia MIT). "
        "Composición objetivo: 60 nuevas + 45 rag_sin (25 respondibles + 20 insuficiencias) + "
        "15 vox = 120 Tareas (rango 100–150)."
    )


def _escribir_banco(tareas: Sequence[Tarea], banco_path: Path) -> None:
    contenido = "".join(
        json.dumps(task_to_dict(tarea), ensure_ascii=False, separators=(",", ":")) + "\n" for tarea in tareas
    )
    banco_path.parent.mkdir(parents=True, exist_ok=True)
    banco_path.write_text(contenido, encoding="utf-8", newline="\n")


def ensamblar(
    *,
    tareas_dir: Path = DEFAULT_TAREAS_DIR,
    banco_path: Path = DEFAULT_BANCO,
    manifiesto_path: Path = DEFAULT_MANIFIESTO,
    schema_path: Path = DEFAULT_SCHEMA,
    fecha: str = FECHA_CONGELAMIENTO,
    commit: str | None = None,
) -> dict[str, Any]:
    """Ensambla `banco.jsonl`, escribe su Manifiesto y verifica offline con `dataset verify`."""
    fecha_valida = _validar_fecha(fecha)
    if commit is not None and (not isinstance(commit, str) or not commit.strip()):
        raise ErrorEnsamblado("commit debe ser texto no vacío o null")

    fuentes = cargar_fuentes(tareas_dir, schema_path)
    tareas = sorted((tarea for lista in fuentes.values() for tarea in lista), key=lambda tarea: tarea.id)
    total = len(tareas)
    if not MIN_TAREAS <= total <= MAX_TAREAS:
        raise ErrorEnsamblado(
            f"El Banco v0.1 debe tener entre {MIN_TAREAS} y {MAX_TAREAS} Tareas; las fuentes suman {total}"
        )

    _escribir_banco(tareas, banco_path)
    try:
        manifiesto = generar_manifiesto(
            banco_path,
            schema_path,
            fecha_valida,
            nota=componer_nota(tareas, fecha_valida),
            commit=commit.strip() if isinstance(commit, str) else None,
        )
        escribir_manifiesto(manifiesto, manifiesto_path)
    except (DatasetError, ValueError, OSError) as exc:
        raise ErrorEnsamblado(f"No se pudo generar el Manifiesto: {exc}") from exc

    codigo = cli_main(
        [
            "dataset",
            "verify",
            "--dataset",
            str(banco_path),
            "--manifest",
            str(manifiesto_path),
            "--schema",
            str(schema_path),
        ]
    )
    if codigo != 0:
        raise ErrorEnsamblado(
            f"La verificación offline con `dataset verify` falló para {banco_path} y {manifiesto_path}"
        )
    return manifiesto


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ensambla datasets/v0.1/banco.jsonl y su manifiesto desde los siete JSONL de tareas."
    )
    parser.add_argument("--tareas-dir", type=Path, default=DEFAULT_TAREAS_DIR, help="Directorio de los siete JSONL.")
    parser.add_argument("--banco", type=Path, default=DEFAULT_BANCO, help="JSONL de salida del Banco v0.1.")
    parser.add_argument("--manifiesto", type=Path, default=DEFAULT_MANIFIESTO, help="JSON de salida del Manifiesto.")
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA, help="JSON Schema v1 del Banco.")
    parser.add_argument(
        "--fecha",
        default=FECHA_CONGELAMIENTO,
        help=f"Fecha de congelamiento YYYY-MM-DD (default: {FECHA_CONGELAMIENTO}).",
    )
    parser.add_argument("--commit", default=None, help="Commit a registrar en el Manifiesto (default: git HEAD).")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        manifiesto = ensamblar(
            tareas_dir=args.tareas_dir,
            banco_path=args.banco,
            manifiesto_path=args.manifiesto,
            schema_path=args.schema,
            fecha=str(args.fecha),
            commit=args.commit,
        )
    except (ErrorEnsamblado, DatasetError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    composicion = manifiesto["composicion"]
    por_categoria: Mapping[str, int] = composicion["por_categoria"]
    por_origen: Mapping[str, int] = composicion["por_origen"]
    print(
        f"Banco v0.1 ensamblado en {args.banco}: {manifiesto['n_tareas']} Tareas "
        f"(nuevas={por_origen.get('nueva', 0)}, rag_sin={por_origen.get('rag_sin', 0)}, "
        f"vox={por_origen.get('vox', 0)})."
    )
    print(
        "Composición por categoría: "
        + ", ".join(f"{categoria}={por_categoria.get(categoria, 0)}" for categoria in CATEGORIAS)
        + "."
    )
    print(
        f"Manifiesto escrito en {args.manifiesto}: fecha={manifiesto['fecha_congelamiento']}, "
        f"commit={manifiesto['commit']}, sha256_banco={manifiesto['sha256_banco']}."
    )
    if manifiesto["n_tareas"] != 120 or por_origen.get("rag_sin", 0) != 45:
        print(
            "aviso: el Banco refleja el conteo real de las fuentes; el objetivo v0.1 es "
            "120 Tareas (60 nuevas + 45 rag_sin + 15 vox)."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
