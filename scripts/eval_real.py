"""Ejecuta una corrida real (openai-compatible) resolviendo clave, config y banco.

- Comprueba la clave con la misma resolución que la CLI (entorno ->
  EVAL_LAB_ENV_FILE -> .env.local): si falta, imprime
  "pendiente de clave OpenCode Go" y sale con código 2 sin ejecutar nada.
- Usa configs/run-v0.1.json si existe; si no, configs/run-openai-compatible.example.json.
- Por defecto corre datasets/v0.1/banco.jsonl con su manifiesto y schema; si el
  banco todavía no está ensamblado, falla con un mensaje claro.
- Nunca imprime la clave ni la guarda en artefactos; delega en `eval-lab run`.
"""

from __future__ import annotations

import argparse
import sys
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


def resolver_config(cwd: Path | None = None) -> Path:
    """Devuelve configs/run-v0.1.json si existe; si no, el ejemplo openai-compatible."""
    base = Path.cwd() if cwd is None else Path(cwd)
    v01 = base / CONFIG_V01
    if v01.is_file():
        return v01
    return base / CONFIG_EJEMPLO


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
    parser.add_argument("--out", default="runs/eval", help="Directorio de salida (default: runs/eval).")
    parser.add_argument("--run-id", default=None, help="Identificador de corrida (opcional).")
    parser.add_argument("--fecha", default=None, help="Fecha ISO fija para fecha_inicio/fecha_fin (opcional).")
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
            "error: falta datasets/v0.1/banco.jsonl (lo ensambla el ticket 15); "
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
            "(generalo con `eval-lab dataset manifest`).",
            file=sys.stderr,
        )
        return 2
    schema = Path(args.schema)
    if manifest is not None and not schema.is_file():
        print(f"error: falta el JSON Schema {schema}", file=sys.stderr)
        return 2

    cli_args = [
        "run",
        "--dataset",
        str(dataset),
        "--config",
        str(config),
        "--provider",
        "openai-compatible",
        "--out",
        str(args.out),
    ]
    if manifest is not None:
        cli_args += ["--manifest", str(manifest), "--schema", str(schema)]
    if args.run_id is not None:
        cli_args += ["--run-id", args.run_id]
    if args.fecha is not None:
        cli_args += ["--fecha", args.fecha]
    cli_args += list(extra)
    return cli_main(cli_args)


if __name__ == "__main__":
    raise SystemExit(main())
