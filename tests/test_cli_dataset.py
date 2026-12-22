"""Tests de CLI: `eval-lab dataset manifest/verify` y `run` con Manifiesto."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from eval_lab_es.cli import main
from eval_lab_es.dataset import canonical_file_sha256, generar_manifiesto

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES_TAREAS = REPO_ROOT / "tests" / "fixtures" / "tareas"
SCHEMA_PATH = REPO_ROOT / "datasets" / "schema" / "task.v1.schema.json"
DEMO_BANCO = REPO_ROOT / "datasets" / "demo" / "banco.jsonl"
DEMO_GUIONES = REPO_ROOT / "datasets" / "demo" / "guiones_fake.json"


def _leer_fixture(nombre: str) -> dict[str, Any]:
    return json.loads((FIXTURES_TAREAS / nombre).read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def _escribir_banco(ruta: Path, registros: list[dict[str, Any]], *, ordenar: bool = True) -> Path:
    lista = sorted(registros, key=lambda registro: registro["id"]) if ordenar else registros
    ruta.write_text(
        "".join(json.dumps(registro, ensure_ascii=False) + "\n" for registro in lista),
        encoding="utf-8",
        newline="\n",
    )
    return ruta


def _escribir_config(tmp_path: Path, datos: dict[str, Any]) -> Path:
    ruta = tmp_path / "config.json"
    ruta.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    return ruta


# --- dataset manifest / verify -------------------------------------------


def test_cli_dataset_manifest_y_verify_roundtrip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    banco = _escribir_banco(
        tmp_path / "banco.jsonl", [_leer_fixture("tc-ejemplo-01.json"), _leer_fixture("rag-ejemplo-01.json")]
    )
    out = tmp_path / "manifiesto.json"

    codigo = main(
        [
            "dataset",
            "manifest",
            "--dataset",
            str(banco),
            "--schema",
            str(SCHEMA_PATH),
            "--out",
            str(out),
            "--fecha",
            "2026-12-21",
            "--nota",
            "nota desde CLI",
        ]
    )
    assert codigo == 0
    salida = capsys.readouterr().out
    assert "Manifiesto" in salida
    assert out.is_file()

    manifiesto = json.loads(out.read_text(encoding="utf-8"))
    assert manifiesto["schema_version"] == 1
    assert manifiesto["fecha_congelamiento"] == "2026-12-21"
    assert manifiesto["commit"]
    assert manifiesto["sha256_banco"] == canonical_file_sha256(banco)
    assert manifiesto["sha256_schema"] == canonical_file_sha256(SCHEMA_PATH)
    assert manifiesto["n_tareas"] == 2
    assert manifiesto["composicion"] == {
        "por_categoria": {
            "tool_calling": 1,
            "rag_insuficiencia": 1,
            "memoria": 0,
            "salida_estructurada": 0,
            "seguridad": 0,
        },
        "por_origen": {"nueva": 2, "rag_sin": 0, "vox": 0},
    }
    assert manifiesto["categorias_opcionales"] == []
    assert manifiesto["normalizacion"] == "UTF-8, saltos LF"
    assert manifiesto["nota"] == "nota desde CLI"

    assert main(["dataset", "verify", "--dataset", str(banco), "--manifest", str(out)]) == 0
    assert "válido" in capsys.readouterr().out
    assert (
        main(
            [
                "dataset",
                "verify",
                "--dataset",
                str(banco),
                "--manifest",
                str(out),
                "--schema",
                str(SCHEMA_PATH),
            ]
        )
        == 0
    )


def test_cli_dataset_manifest_sin_nota_usa_cadena_vacia(tmp_path: Path) -> None:
    banco = _escribir_banco(tmp_path / "banco.jsonl", [_leer_fixture("tc-ejemplo-01.json")])
    out = tmp_path / "m.json"
    assert (
        main(
            [
                "dataset",
                "manifest",
                "--dataset",
                str(banco),
                "--schema",
                str(SCHEMA_PATH),
                "--out",
                str(out),
                "--fecha",
                "2026-12-21",
            ]
        )
        == 0
    )
    assert json.loads(out.read_text(encoding="utf-8"))["nota"] == ""


def test_cli_dataset_verify_falla_con_un_byte_alterado(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    banco = _escribir_banco(tmp_path / "banco.jsonl", [_leer_fixture("tc-ejemplo-01.json")])
    out = tmp_path / "manifiesto.json"
    assert (
        main(
            [
                "dataset",
                "manifest",
                "--dataset",
                str(banco),
                "--schema",
                str(SCHEMA_PATH),
                "--out",
                str(out),
                "--fecha",
                "2026-12-21",
            ]
        )
        == 0
    )
    contenido = banco.read_bytes()
    banco.write_bytes(contenido.replace(b"Madrid", b"Madrix", 1))

    codigo = main(["dataset", "verify", "--dataset", str(banco), "--manifest", str(out)])
    assert codigo == 2
    error = capsys.readouterr().err
    assert "error:" in error
    assert "sha256_banco" in error


def test_cli_dataset_manifest_rechaza_banco_desordenado(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    banco = _escribir_banco(
        tmp_path / "desordenado.jsonl",
        [_leer_fixture("tc-ejemplo-01.json"), _leer_fixture("rag-ejemplo-01.json")],
        ordenar=False,
    )
    out = tmp_path / "manifiesto.json"
    codigo = main(
        [
            "dataset",
            "manifest",
            "--dataset",
            str(banco),
            "--schema",
            str(SCHEMA_PATH),
            "--out",
            str(out),
            "--fecha",
            "2026-12-21",
        ]
    )
    assert codigo == 2
    assert "ordenad" in capsys.readouterr().err
    assert not out.exists()


def test_cli_dataset_manifest_y_verify_errores_claros(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    banco = _escribir_banco(tmp_path / "banco.jsonl", [_leer_fixture("tc-ejemplo-01.json")])
    out = tmp_path / "m.json"
    assert (
        main(
            [
                "dataset",
                "manifest",
                "--dataset",
                str(banco),
                "--schema",
                str(SCHEMA_PATH),
                "--out",
                str(out),
                "--fecha",
                "21/12/2026",
            ]
        )
        == 2
    )
    assert "YYYY-MM-DD" in capsys.readouterr().err
    assert not out.exists()

    malo = tmp_path / "malo.jsonl"
    malo.write_text("{no es json}\n", encoding="utf-8")
    assert (
        main(
            [
                "dataset",
                "manifest",
                "--dataset",
                str(malo),
                "--schema",
                str(SCHEMA_PATH),
                "--out",
                str(out),
                "--fecha",
                "2026-12-21",
            ]
        )
        == 2
    )
    assert "línea 1" in capsys.readouterr().err

    assert (
        main(
            [
                "dataset",
                "verify",
                "--dataset",
                str(banco),
                "--manifest",
                str(tmp_path / "no-existe.json"),
            ]
        )
        == 2
    )
    assert "Manifiesto" in capsys.readouterr().err


# --- run con manifiesto / schema -----------------------------------------


def _args_run_base(out: Path, config: Path) -> list[str]:
    return [
        "run",
        "--dataset",
        str(DEMO_BANCO),
        "--config",
        str(config),
        "--provider",
        "fake",
        "--out",
        str(out),
        "--models",
        "fake-model",
        "--fake-script",
        str(DEMO_GUIONES),
        "--run-id",
        "run-manifiesto",
        "--fecha",
        "2026-12-21",
    ]


def test_run_con_manifiesto_y_schema_verifica_y_registra_hash(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifiesto = generar_manifiesto(DEMO_BANCO, SCHEMA_PATH, "2026-12-21", commit="abc1234")
    ruta_manifiesto = tmp_path / "manifiesto.json"
    ruta_manifiesto.write_text(json.dumps(manifiesto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    config = _escribir_config(tmp_path, {"n": 2, "k": [1, 2]})
    out = tmp_path / "out"

    assert main(_args_run_base(out, config) + ["--manifest", str(ruta_manifiesto), "--schema", str(SCHEMA_PATH)]) == 0
    capsys.readouterr()
    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["dataset"]["manifest_sha256"] == canonical_file_sha256(ruta_manifiesto)
    assert run["dataset"]["sha256"] == canonical_file_sha256(DEMO_BANCO)
    assert run["dataset"]["n_tareas"] == 1
    assert run["estado"] == "completa"


def test_run_manifiesto_sin_schema_es_error_claro(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ruta_manifiesto = tmp_path / "manifiesto.json"
    ruta_manifiesto.write_text("{}", encoding="utf-8")
    config = _escribir_config(tmp_path, {"n": 1})
    out = tmp_path / "out"
    assert main(_args_run_base(out, config) + ["--manifest", str(ruta_manifiesto)]) == 2
    error = capsys.readouterr().err
    assert "--schema" in error
    assert not out.exists()


def test_run_rechaza_banco_alterado_con_manifiesto(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    banco = tmp_path / "banco.jsonl"
    shutil.copyfile(DEMO_BANCO, banco)
    manifiesto = generar_manifiesto(banco, SCHEMA_PATH, "2026-12-21", commit="abc1234")
    ruta_manifiesto = tmp_path / "manifiesto.json"
    ruta_manifiesto.write_text(json.dumps(manifiesto, ensure_ascii=False) + "\n", encoding="utf-8")
    banco.write_bytes(banco.read_bytes().replace(b"Madrid", b"Madrix", 1))
    config = _escribir_config(tmp_path, {"n": 1})
    out = tmp_path / "out"
    args = _args_run_base(out, config)
    args[args.index("--dataset") + 1] = str(banco)
    args += ["--manifest", str(ruta_manifiesto), "--schema", str(SCHEMA_PATH)]

    assert main(args) == 2
    error = capsys.readouterr().err
    assert "sha256_banco" in error
    assert not out.exists()
