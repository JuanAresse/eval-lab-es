"""Ensambla el Banco de tareas v0.1 congelado y su Manifiesto.

Qué hace
--------
- Lee explícitamente los siete JSONL de `datasets/v0.1/tareas/`:
  `tool_calling`, `rag_insuficiencia`, `memoria`, `salida_estructurada`,
  `seguridad`, `rag_sin` y `vox`.
- Valida cada Tarea contra el JSON Schema v1 y Pydantic (`load_tasks`), rechaza
  ids duplicados incluso entre archivos y ordena las Tareas por `id`.
- Exige que el total quede en el rango 100–150 Tareas de la v0.1 y que se cumpla
  la composición objetivo: 60 nuevas + 45 rag_sin + 7 vox = 112 Tareas
  (seguridad básica incluida y opcional; Vox con confirmación P2 y licencia MIT).
- Escribe `datasets/v0.1/banco.jsonl` (UTF-8, LF, una Tarea por línea).
- Genera `datasets/v0.1/manifiesto.json` con fecha de congelamiento
  `2026-12-21`, commit actual, `categorias_opcionales` y una `nota` con la
  composición real y la objetivo.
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
    categorias_opcionales,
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
OBJETIVO_TOTAL = 112
OBJETIVO_NUEVAS = 60
OBJETIVO_NUEVAS_POR_CATEGORIA: dict[str, int] = {
    "tool_calling": 20,
    "rag_insuficiencia": 10,
    "memoria": 15,
    "salida_estructurada": 10,
    "seguridad": 5,
}
OBJETIVO_RAG_SIN = 45
OBJETIVO_RAG_SIN_RESPONDIBLES = 25
OBJETIVO_RAG_SIN_INSUFICIENCIAS = 20
OBJETIVO_VOX = 7
OBJETIVO_VOX_TOOL_CALLING = 2
OBJETIVO_VOX_MEMORIA = 5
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
        f"Banco v0.1 congelado el {fecha}. Composición real (objetivo v0.1, rango 100–150): "
        f"{len(nuevas)} nuevas + {len(rag_sin)} rag_sin + {len(vox)} vox = {total} Tareas. "
        f"Desglose: nuevas ({detalle_nuevas}; seguridad básica incluida y opcional); "
        f"rag_sin ({rag_sin_respondibles} respondibles v2 + {rag_sin_insuficiencias} insuficiencias v3; "
        "confirmación P1, licencia MIT, bancos públicos dev/regresión, sin holdout v4); "
        f"vox ({vox_tool_calling} tool calling + {vox_memoria} memoria; "
        "Vox reutilizado con confirmación P2 y licencia MIT). "
        f"Categorías opcionales: {', '.join(categorias_opcionales(tareas)) or 'ninguna'}."
    )


def validar_composicion_objetivo(tareas: Sequence[Tarea]) -> None:
    """Exige la composición objetivo v0.1: 60 nuevas + 45 rag_sin + 7 vox = 112 Tareas.

    Lanza `ErrorEnsamblado` con el detalle esperado y el real si alguna cuenta no
    coincide (también si el total difiere de 112).
    """
    nuevas = [tarea for tarea in tareas if tarea.origen == "nueva"]
    rag_sin = [tarea for tarea in tareas if tarea.origen == "rag_sin"]
    vox = [tarea for tarea in tareas if tarea.origen == "vox"]
    nuevas_por_categoria = Counter(tarea.categoria for tarea in nuevas)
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

    problemas: list[str] = []
    if len(tareas) != OBJETIVO_TOTAL:
        problemas.append(f"total={len(tareas)} (esperado {OBJETIVO_TOTAL})")
    if len(nuevas) != OBJETIVO_NUEVAS:
        problemas.append(f"nuevas={len(nuevas)} (esperado {OBJETIVO_NUEVAS})")
    detalle_nuevas = ", ".join(f"{categoria}={nuevas_por_categoria.get(categoria, 0)}" for categoria in CATEGORIAS)
    esperado_nuevas = ", ".join(
        f"{categoria}={OBJETIVO_NUEVAS_POR_CATEGORIA.get(categoria, 0)}" for categoria in CATEGORIAS
    )
    if detalle_nuevas != esperado_nuevas:
        problemas.append(f"nuevas por categoría: {detalle_nuevas} (esperado {esperado_nuevas})")
    if len(rag_sin) != OBJETIVO_RAG_SIN:
        problemas.append(f"rag_sin={len(rag_sin)} (esperado {OBJETIVO_RAG_SIN})")
    if rag_sin_respondibles != OBJETIVO_RAG_SIN_RESPONDIBLES or (
        rag_sin_insuficiencias != OBJETIVO_RAG_SIN_INSUFICIENCIAS
    ):
        problemas.append(
            f"rag_sin respondibles={rag_sin_respondibles}, insuficiencias={rag_sin_insuficiencias} "
            f"(esperado {OBJETIVO_RAG_SIN_RESPONDIBLES} y {OBJETIVO_RAG_SIN_INSUFICIENCIAS})"
        )
    if len(vox) != OBJETIVO_VOX:
        problemas.append(f"vox={len(vox)} (esperado {OBJETIVO_VOX})")
    if vox_tool_calling != OBJETIVO_VOX_TOOL_CALLING or vox_memoria != OBJETIVO_VOX_MEMORIA:
        problemas.append(
            f"vox tool_calling={vox_tool_calling}, memoria={vox_memoria} "
            f"(esperado {OBJETIVO_VOX_TOOL_CALLING} y {OBJETIVO_VOX_MEMORIA})"
        )
    if problemas:
        raise ErrorEnsamblado(
            "composición objetivo v0.1 incumplida (60 nuevas + 45 rag_sin + 7 vox = 112 Tareas): "
            + "; ".join(problemas)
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
    validar_composicion_objetivo(tareas)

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
        f"Categorías opcionales: {', '.join(manifiesto.get('categorias_opcionales', [])) or 'ninguna'} · "
        "composición objetivo v0.1 cumplida (60 nuevas + 45 rag_sin + 7 vox = 112 Tareas)."
    )
    print(
        f"Manifiesto escrito en {args.manifiesto}: fecha={manifiesto['fecha_congelamiento']}, "
        f"commit={manifiesto['commit']}, sha256_banco={manifiesto['sha256_banco']}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
