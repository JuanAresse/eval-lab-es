"""Tests del guion de corrida real v0.1 (`scripts/eval_real.py` y `Makefile`)."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_EVAL_REAL = REPO_ROOT / "scripts" / "eval_real.py"
SALIDA_V01 = REPO_ROOT / "docs" / "reportes" / "v0.1"


def _cargar_eval_real() -> ModuleType:
    spec = importlib.util.spec_from_file_location("eval_real_v01_script", SCRIPT_EVAL_REAL)
    assert spec is not None and spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _entorno_sin_clave(tmp_path: Path) -> dict[str, str]:
    entorno = {
        clave: valor
        for clave, valor in os.environ.items()
        if clave not in ("OPENCODE_API_KEY", "EVAL_LAB_ENV_FILE", "OPENCODE_GO_BASE_URL")
    }
    entorno["EVAL_LAB_ENV_FILE"] = str(tmp_path / "archivo-inexistente.env")
    entorno["PYTHONIOENCODING"] = "utf-8"
    return entorno


def test_construir_argumentos_cli_arma_el_comando_v01_exacto() -> None:
    modulo = _cargar_eval_real()
    args = modulo.construir_argumentos_cli(  # type: ignore[attr-defined]
        dataset=Path("datasets/v0.1/banco.jsonl"),
        manifest=Path("datasets/v0.1/manifiesto.json"),
        schema=Path("datasets/schema/task.v1.schema.json"),
        config=Path("configs/run-v0.1.json"),
        out=Path("docs/reportes/v0.1"),
        run_id="v0.1-20261221",
        extra=(),
    )
    assert args == [
        "run",
        "--dataset",
        "datasets/v0.1/banco.jsonl",
        "--manifest",
        "datasets/v0.1/manifiesto.json",
        "--schema",
        "datasets/schema/task.v1.schema.json",
        "--config",
        "configs/run-v0.1.json",
        "--provider",
        "openai-compatible",
        "--out",
        "docs/reportes/v0.1",
        "--run-id",
        "v0.1-20261221",
    ]


def test_eval_real_por_defecto_invoca_la_corrida_v01_sin_fecha_ni_clave_expuesta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    modulo = _cargar_eval_real()
    capturado: dict[str, Any] = {}

    def cli_falso(args: list[str]) -> int:
        capturado["args"] = list(args)
        return 0

    monkeypatch.setattr(modulo, "cli_main", cli_falso)
    monkeypatch.setattr(modulo, "load_api_key", lambda: "clave-ficticia-de-prueba")
    monkeypatch.chdir(REPO_ROOT)

    assert modulo.main([]) == 0  # type: ignore[attr-defined]
    args: list[str] = capturado["args"]

    assert args[0] == "run"
    assert args[args.index("--dataset") + 1] == "datasets/v0.1/banco.jsonl"
    assert args[args.index("--manifest") + 1] == "datasets/v0.1/manifiesto.json"
    assert args[args.index("--schema") + 1] == "datasets/schema/task.v1.schema.json"
    assert Path(args[args.index("--config") + 1]).resolve() == (REPO_ROOT / "configs" / "run-v0.1.json")
    assert args[args.index("--provider") + 1] == "openai-compatible"
    assert args[args.index("--out") + 1] == "runs/repro-v0.1"
    assert args[args.index("--run-id") + 1] == "v0.1-20261221"
    assert "--fecha" not in args
    assert "clave-ficticia-de-prueba" not in args


def test_eval_real_sin_clave_por_defecto_queda_pendiente_y_no_escribe_salida(tmp_path: Path) -> None:
    def _instantanea(directorio: Path) -> dict[str, bytes]:
        if not directorio.is_dir():
            return {}
        return {p.name: p.read_bytes() for p in sorted(directorio.iterdir()) if p.is_file()}

    antes = _instantanea(SALIDA_V01)
    resultado = subprocess.run(
        [sys.executable, "scripts/eval_real.py"],
        cwd=REPO_ROOT,
        env=_entorno_sin_clave(tmp_path),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert resultado.returncode != 0
    assert "pendiente de clave OpenCode Go" in resultado.stderr
    assert "Traceback" not in resultado.stderr
    assert _instantanea(SALIDA_V01) == antes
    salida_temporal = tmp_path / "salida-sin-clave"
    resultado_tmp = subprocess.run(
        [sys.executable, "scripts/eval_real.py", "--out", str(salida_temporal)],
        cwd=REPO_ROOT,
        env=_entorno_sin_clave(tmp_path),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert resultado_tmp.returncode != 0
    assert "pendiente de clave OpenCode Go" in resultado_tmp.stderr
    assert not salida_temporal.exists()


def test_makefile_eval_apunta_a_salida_segura_y_al_guion_de_corrida_real() -> None:
    texto = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    assert "EVAL_OUT ?= runs/repro-v0.1" in texto
    assert "EVAL_OUT ?= docs/reportes/v0.1" not in texto
    receta = texto.split("eval:", 1)[1].split("\n\n", 1)[0]
    assert "scripts/eval_real.py" in receta
    assert "--out $(EVAL_OUT)" in receta
    assert "$(EVAL_ARGS)" in receta
    assert "runs/eval" not in texto
