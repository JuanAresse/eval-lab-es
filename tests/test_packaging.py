"""Tests del empaquetado reproducible: pyproject, Docker, Makefile, CI y entorno."""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _texto(relativo: str) -> str:
    return (REPO_ROOT / relativo).read_text(encoding="utf-8")


def _entorno_sin_clave(tmp_path: Path) -> dict[str, str]:
    entorno = {
        clave: valor
        for clave, valor in os.environ.items()
        if clave not in ("OPENCODE_API_KEY", "EVAL_LAB_ENV_FILE", "OPENCODE_GO_BASE_URL")
    }
    # Evita que load_api_key encuentre un .env.local en directorios padre durante el test.
    entorno["EVAL_LAB_ENV_FILE"] = str(tmp_path / "archivo-inexistente.env")
    entorno["PYTHONIOENCODING"] = "utf-8"
    return entorno


def _cargar_script_eval_real() -> object:
    ruta = REPO_ROOT / "scripts" / "eval_real.py"
    spec = importlib.util.spec_from_file_location("eval_real_script", ruta)
    assert spec is not None and spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_pyproject_declara_paquete_dependencias_y_extras_dev() -> None:
    datos = tomllib.loads(_texto("pyproject.toml"))
    proyecto = datos["project"]

    assert proyecto["name"] == "eval-lab-es"
    assert ">=3.11" in proyecto["requires-python"]
    dependencias = proyecto["dependencies"]
    for nombre in ("pydantic", "httpx", "jsonschema"):
        assert any(dep.startswith(nombre) for dep in dependencias), f"falta dependencia {nombre}"

    extras = proyecto["optional-dependencies"]
    assert "dev" in extras
    for nombre in ("pytest", "ruff", "mypy", "types-jsonschema"):
        assert any(dep.startswith(nombre) for dep in extras["dev"]), f"falta extra dev {nombre}"

    assert proyecto["scripts"]["eval-lab"] == "eval_lab_es.cli:main"
    assert datos["tool"]["pytest"]["ini_options"]["pythonpath"] == ["src"]
    assert datos["tool"]["mypy"]["strict"] is True


def test_schema_por_defecto_se_encuentra_en_cwd_si_el_paquete_esta_instalado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import eval_lab_es.dataset as dataset_mod

    schema_destino = tmp_path / "datasets" / "schema" / "task.v1.schema.json"
    schema_destino.parent.mkdir(parents=True)
    schema_destino.write_bytes((REPO_ROOT / "datasets" / "schema" / "task.v1.schema.json").read_bytes())

    # Simula un paquete instalado en site-packages (fuera de la raíz del repo):
    # la ruta derivada de __file__ no contiene datasets/, pero el cwd sí.
    monkeypatch.setattr(
        dataset_mod,
        "__file__",
        str(tmp_path / "venv" / "lib" / "python3.12" / "site-packages" / "eval_lab_es" / "dataset.py"),
    )
    monkeypatch.chdir(tmp_path)

    assert dataset_mod.default_schema_path() == schema_destino


def test_env_example_documenta_variables_sin_claves_reales() -> None:
    activas: dict[str, str] = {}
    for linea in _texto(".env.example").splitlines():
        texto = linea.strip()
        if not texto or texto.startswith("#") or "=" not in texto:
            continue
        clave, valor = texto.split("=", 1)
        activas[clave.strip()] = valor.strip()

    assert activas.get("OPENCODE_API_KEY") == ""
    assert activas.get("OPENCODE_GO_BASE_URL") == "https://opencode.ai/inference/go/openai/v1"
    assert activas.get("EVAL_LAB_ENV_FILE") == ""
    assert "OPENCODE_GO_BASE_URL" in _texto(".env.example")


def test_gitignore_ignora_runs_cache_del_juez_y_entornos_locales() -> None:
    lineas = {
        linea.strip()
        for linea in _texto(".gitignore").splitlines()
        if linea.strip() and not linea.strip().startswith("#")
    }
    assert ".env.local" in lineas
    assert "/runs/" in lineas
    assert "judge_cache.jsonl" in lineas


def test_dockerfile_es_slim_no_root_y_copia_datos_sin_secretos() -> None:
    dockerfile = _texto("Dockerfile")
    assert re.search(r"^FROM\s+python:3\.(12|13)-slim", dockerfile, flags=re.MULTILINE)
    assert re.search(r"^USER\s+(?!root\b)\S+", dockerfile, flags=re.MULTILINE), "la imagen debe usar usuario no root"
    assert re.search(r'^ENTRYPOINT\s+\[\s*"eval-lab"', dockerfile, flags=re.MULTILINE)
    assert "pip install" in dockerfile
    assert "datasets" in dockerfile and "configs" in dockerfile
    assert not re.search(r"^COPY\s+\.\s", dockerfile, flags=re.MULTILINE), "no copiar todo el contexto"

    dockerignore = _texto(".dockerignore")
    patrones = {
        linea.strip() for linea in dockerignore.splitlines() if linea.strip() and not linea.strip().startswith("#")
    }
    for patron in (".git", ".env", ".env.local", ".env.*", "runs/", ".scratch/"):
        assert patron in patrones, f".dockerignore debe excluir {patron}"


def test_docker_compose_declara_servicio_eval_lab_con_volumen_para_runs() -> None:
    compose = _texto("docker-compose.yml")
    assert re.search(r"^\s*eval-lab:\s*$", compose, flags=re.MULTILINE)
    assert re.search(r"^\s*build:", compose, flags=re.MULTILINE)
    assert "/app/runs" in compose
    assert re.search(r"^\s*volumes:\s*$", compose, flags=re.MULTILINE)
    # Sin secretos embebidos ni .env.local copiado por defecto.
    assert "OPENCODE_API_KEY=" not in compose


def test_ci_workflow_es_yaml_parseable_y_corre_calidad_demo_y_docker() -> None:
    ruta = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    assert ruta.is_file()
    texto = ruta.read_text(encoding="utf-8")
    assert "\t" not in texto, "YAML no admite tabulaciones para indentar"

    for fragmento in (
        "push:",
        "pull_request:",
        "actions/checkout@",
        "actions/setup-python@",
        'pip install -e ".[dev]"',
        "pytest",
        "ruff check .",
        "ruff format --check .",
        "mypy src",
        "dataset verify",
        "demo --out runs/demo",
        "docker build",
    ):
        assert fragmento in texto, f"CI no incluye: {fragmento}"
    assert "OPENCODE_API_KEY" not in texto
    assert "--no-build" not in texto, "docker compose run no acepta --no-build"

    try:
        import yaml
    except ModuleNotFoundError:
        yaml = None  # type: ignore[assignment]
    if yaml is not None:
        datos = yaml.safe_load(texto)
        assert isinstance(datos, dict)
        # PyYAML interpreta la clave `on` sin comillas como booleano True.
        disparadores = datos.get("on", datos.get(True))
        assert isinstance(disparadores, dict)
        assert "push" in disparadores and "pull_request" in disparadores
        jobs = datos["jobs"]
        assert isinstance(jobs, dict) and len(jobs) >= 1
        pasos = [paso for job in jobs.values() for paso in job.get("steps", [])]
        comandos = "\n".join(str(paso.get("run", "")) for paso in pasos)
        assert "pytest" in comandos and "mypy src" in comandos
        assert "demo --out runs/demo" in comandos
        assert "docker build" in comandos


def test_makefile_declara_objetivos_y_comandos_esperados() -> None:
    texto = _texto("Makefile")
    objetivos = set(re.findall(r"^([A-Za-z0-9_.-]+):(?!=)", texto, flags=re.MULTILINE))
    assert {
        "install",
        "test",
        "lint",
        "format-check",
        "typecheck",
        "verify-dataset",
        "demo",
        "eval",
        "ci",
    } <= objetivos
    assert "\t" in texto, "las recetas de Makefile deben usar tabulaciones"

    for fragmento in (
        'pip install -e ".[dev]"',
        "pytest -q",
        "ruff check .",
        "ruff format --check .",
        "mypy src",
        "datasets/v0.1/banco.jsonl",
        "datasets/v0.1/manifiesto.json",
        "dataset verify",
        "eval_lab_es demo --out $(RUNS_DIR)/demo",
        "scripts/eval_real.py",
    ):
        assert fragmento in texto, f"Makefile no incluye: {fragmento}"

    assert re.search(r"^RUNS_DIR\s*\?=\s*runs\s*$", texto, flags=re.MULTILINE)
    coincidencia = re.search(r"^ci:\s*(.+)$", texto, flags=re.MULTILINE)
    assert coincidencia is not None
    prerequisitos = set(coincidencia.group(1).split())
    assert {"test", "lint", "format-check", "typecheck", "demo"} <= prerequisitos


def test_resolver_config_usa_run_v01_si_existe_y_si_no_el_ejemplo(tmp_path: Path) -> None:
    modulo = _cargar_script_eval_real()
    configs = tmp_path / "configs"
    configs.mkdir()

    assert modulo.resolver_config(tmp_path) == configs / "run-openai-compatible.example.json"  # type: ignore[attr-defined]
    (configs / "run-v0.1.json").write_text("{}", encoding="utf-8")
    assert modulo.resolver_config(tmp_path) == configs / "run-v0.1.json"  # type: ignore[attr-defined]


def test_eval_real_sin_clave_falla_con_mensaje_pendiente(tmp_path: Path) -> None:
    resultado = subprocess.run(
        [sys.executable, "scripts/eval_real.py", "--out", str(tmp_path / "eval")],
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
    assert not (tmp_path / "eval").exists()


def test_eval_real_con_clave_ficticia_no_la_imprime_ni_sale_con_exito_sin_banco(tmp_path: Path) -> None:
    entorno = _entorno_sin_clave(tmp_path)
    entorno.pop("EVAL_LAB_ENV_FILE")
    clave_ficticia = "clave-ficticia-de-prueba-123"
    entorno["OPENCODE_API_KEY"] = clave_ficticia
    dataset_inexistente = tmp_path / "no-existe.jsonl"
    resultado = subprocess.run(
        [
            sys.executable,
            "scripts/eval_real.py",
            "--dataset",
            str(dataset_inexistente),
            "--out",
            str(tmp_path / "eval"),
        ],
        cwd=REPO_ROOT,
        env=entorno,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert resultado.returncode != 0
    assert clave_ficticia not in resultado.stdout
    assert clave_ficticia not in resultado.stderr
    assert "Traceback" not in resultado.stderr


@pytest.mark.skipif(shutil.which("make") is None, reason="make no está instalado en este entorno (Windows)")
def test_make_demo_y_verify_dataset_funcionan_si_hay_make(tmp_path: Path) -> None:
    entorno = dict(os.environ)
    entorno["PYTHONIOENCODING"] = "utf-8"
    entorno["PYTHONPATH"] = str(REPO_ROOT / "src")
    runs_dir = tmp_path / "runs"

    # `make test` dentro de pytest se recursaría; se verifica su receta con -n.
    seco = subprocess.run(
        ["make", "-n", "test", "lint", "format-check", "typecheck", "eval"],
        cwd=REPO_ROOT,
        env=entorno,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert seco.returncode == 0, seco.stderr
    for esperado in ("pytest -q", "ruff check .", "ruff format --check .", "mypy src", "scripts/eval_real.py"):
        assert esperado in seco.stdout

    demo = subprocess.run(
        ["make", f"RUNS_DIR={runs_dir}", "demo"],
        cwd=REPO_ROOT,
        env=entorno,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert demo.returncode == 0, demo.stderr
    assert (runs_dir / "demo" / "report.json").is_file()
    assert (runs_dir / "demo" / "report.md").is_file()

    verify = subprocess.run(
        ["make", "verify-dataset"],
        cwd=REPO_ROOT,
        env=entorno,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert verify.returncode == 0, verify.stderr
    assert verify.stdout
