"""Ejecuta una corrida real (openai-compatible) resolviendo clave, config y banco.

- Comprueba la clave con la misma resolución que la CLI (entorno ->
  EVAL_LAB_ENV_FILE -> .env.local): si falta, imprime
  "pendiente de clave OpenCode Go" y sale con código 2 sin ejecutar nada.
- Usa configs/run-v0.1.json si existe; si no, configs/run-openai-compatible.example.json.
- Por defecto corre la v0.1: datasets/v0.1/banco.jsonl con su manifiesto y
  schema, configs/run-v0.1.json (run_id v0.1-20261221) y salida en
  runs/repro-v0.1 (ignorado por git; no sobrescribe la evidencia publicada en
  docs/reportes/v0.1), sin --fecha (la corrida real registra la fecha UTC real).
- Nunca imprime la clave ni la guarda en artefactos; delega en `eval-lab run`.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from eval_lab_es.cli import main as cli_main  # noqa: E402
from eval_lab_es.config import load_api_key  # noqa: E402
from eval_lab_es.providers.base import ProviderError  # noqa: E402

DEFAULT_DATASET = Path("datasets/v0.1/banco.jsonl")
DEFAULT_MANIFEST = Path("datasets/v0.1/manifiesto.json")
DEFAULT_SCHEMA = Path("datasets/schema/task.v1.schema.json")
CONFIG_V01 = Path("configs/run-v0.1.json")
CONFIG_EJEMPLO = Path("configs/run-openai-compatible.example.json")
DEFAULT_OUT = Path("runs/repro-v0.1")


def resolver_config(cwd: Path | None = None) -> Path:
    """Devuelve configs/run-v0.1.json si existe; si no, el ejemplo openai-compatible."""
    base = Path.cwd() if cwd is None else Path(cwd)
    v01 = base / CONFIG_V01
    if v01.is_file():
        return v01
    return base / CONFIG_EJEMPLO


def run_id_de_config(config: Path) -> str | None:
    """Lee `run_id` de la config JSON (sin secretos); None si falta o no se puede leer."""
    try:
        datos = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    if not isinstance(datos, dict):
        return None
    valor = datos.get("run_id")
    if isinstance(valor, str) and valor.strip():
        return valor.strip()
    return None


def construir_argumentos_cli(
    *,
    dataset: Path,
    manifest: Path | None,
    schema: Path,
    config: Path,
    out: Path,
    run_id: str | None,
    extra: Sequence[str] = (),
) -> list[str]:
    """Arma los argumentos de `eval-lab run` para la corrida real (sin --fecha)."""
    argumentos = ["run", "--dataset", dataset.as_posix()]
    if manifest is not None:
        argumentos += ["--manifest", manifest.as_posix(), "--schema", schema.as_posix()]
    argumentos += ["--config", config.as_posix(), "--provider", "openai-compatible", "--out", out.as_posix()]
    if run_id is not None:
        argumentos += ["--run-id", run_id]
    argumentos += list(extra)
    return argumentos


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eval_real.py",
        description="Corrida real openai-compatible con OPENCODE_API_KEY desde el entorno o .env.local.",
    )
    parser.add_argument("--config", default=None, help="Configuración JSON (default: run-v0.1.json o el ejemplo).")
    parser.add_argument(
        "--dataset",
        default=str(DEFAULT_DATASET),
        help="Banco JSONL (default: datasets/v0.1/banco.jsonl).",
    )
    parser.add_argument(
        "--manifest",
        default=None,
        help="Manifiesto JSON (default: manifiesto.json junto al banco v0.1).",
    )
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA), help="JSON Schema v1 para verificar el manifiesto.")
    parser.add_argument(
        "--out",
        default=str(DEFAULT_OUT),
        help="Directorio de salida (default: runs/repro-v0.1).",
    )
    parser.add_argument(
        "--run-id",
        default=None,
        help="Identificador de corrida (default: 'run_id' de la config, p. ej. v0.1-20261221).",
    )
    parser.add_argument("--fecha", default=None, help="Fecha ISO fija para fecha_inicio/fecha_fin (opcional).")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Reanuda la corrida en --out (valida run_id/config/banco y completa solo los intentos faltantes).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args, extra = parser.parse_known_args(argv)

    try:
        load_api_key()
    except ProviderError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    config = Path(args.config) if args.config is not None else resolver_config()
    if not config.is_file():
        print(f"error: no se encontró la configuración {config}", file=sys.stderr)
        return 2

    dataset = Path(args.dataset)
    if dataset == DEFAULT_DATASET and not dataset.is_file():
        print(
            "error: falta datasets/v0.1/banco.jsonl (lo ensambla scripts/ensamblar_banco_v01.py); "
            "sin banco congelado no se ejecuta la corrida real. "
            "Usá --dataset para otro banco o el Proveedor falso con `eval-lab demo`.",
            file=sys.stderr,
        )
        return 2

    if args.manifest is not None:
        manifest: Path | None = Path(args.manifest)
    elif dataset == DEFAULT_DATASET:
        manifest = DEFAULT_MANIFEST
    else:
        manifest = None

    if manifest is not None and not manifest.is_file():
        print(
            f"error: falta el Manifiesto {manifest} para verificar el banco antes de la corrida real "
            "(generalo con `eval-lab dataset manifest` o `python scripts/ensamblar_banco_v01.py`).",
            file=sys.stderr,
        )
        return 2
    schema = Path(args.schema)
    if manifest is not None and not schema.is_file():
        print(f"error: falta el JSON Schema {schema}", file=sys.stderr)
        return 2

    run_id = args.run_id if args.run_id is not None else run_id_de_config(config)
    cli_args = construir_argumentos_cli(
        dataset=dataset,
        manifest=manifest,
        schema=schema,
        config=config,
        out=Path(args.out),
        run_id=run_id,
        extra=extra,
    )
    if args.fecha is not None:
        cli_args += ["--fecha", args.fecha]
    if args.resume:
        cli_args += ["--resume"]
    return cli_main(cli_args)


if __name__ == "__main__":
    raise SystemExit(main())
