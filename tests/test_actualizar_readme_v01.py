"""Tests del generador del bloque de resultados v0.1 en README (fixtures sintéticos en tmp_path)."""

from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "actualizar_readme_v01.py"

README_BASE = """# README de prueba

Introducción que no debe cambiar.

<!-- RESULTADOS-V01:INICIO -->
contenido viejo que será reemplazado
<!-- RESULTADOS-V01:FIN -->

Cierre que tampoco debe cambiar.
"""


def _cargar_modulo() -> ModuleType:
    spec = importlib.util.spec_from_file_location("actualizar_readme_v01_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _reporte() -> dict[str, Any]:
    """Reporte sintético con valores literales elegidos a mano (no mide modelos reales)."""
    dataset = {
        "sha256": "a" * 64,
        "manifest_sha256": "b" * 64,
        "n_tareas": 120,
        "composicion": {
            "por_categoria": {
                "tool_calling": 28,
                "rag_insuficiencia": 55,
                "memoria": 22,
                "salida_estructurada": 10,
                "seguridad": 5,
            },
            "por_origen": {"nueva": 60, "rag_sin": 45, "vox": 15},
        },
    }
    condiciones = {
        "run_id": "v0.1-20261221",
        "provider": "openai-compatible",
        "fecha_inicio": "2026-12-21T10:00:00+00:00",
        "fecha_fin": "2026-12-21T11:30:00+00:00",
        "commit": "abc1234",
        "dataset": dataset,
        "dataset_sha256": "a" * 64,
        "manifest_sha256": "b" * 64,
        "n_tareas": 120,
        "modelos": ["modelo-a", "modelo-b"],
        "n": 3,
        "k": [1, 2],
        "semilla": 42,
        "temperatura": 0.0,
        "max_tokens": 700,
        "reasoning_effort": "low",
        "presupuesto_usd": 3.0,
        "presupuesto_por_modelo_usd": 2.0,
        "max_workers": 6,
        "max_retries": 3,
        "rate_limit_rpm_por_modelo": {"glm-5.4": 18.0},
        "juez": {
            "modelo": "gpt-5.6-luna",
            "modelo_alternativo": "claude-haiku-5-5",
            "modo": "rep0",
            "rubrica_version": "rag-v1",
        },
        "config_sha256": "c" * 64,
    }
    return {
        "run_id": "v0.1-20261221",
        "provider": "openai-compatible",
        "demo": False,
        "banner": None,
        "fecha_inicio": "2026-12-21T10:00:00+00:00",
        "fecha_fin": "2026-12-21T11:30:00+00:00",
        "commit": "abc1234",
        "dataset": dataset,
        "estado": "completa",
        "motivo_cierre": None,
        "condiciones": condiciones,
        "costo": {
            "modelos_usd": 0.30,
            "juez_usd": 0.02,
            "total_usd": 0.32,
            "usage_opencode": {},
            "usage_juez": {},
        },
        "modelos": {
            "modelo-a": {
                "general": {
                    "n_tareas": 4,
                    "n_intentos": 12,
                    "pass_k": {"1": 0.75, "2": 0.5},
                    "ic95": {
                        "1": {"bootstrap": [0.5, 0.9], "wilson_k1": [0.52, 0.89]},
                        "2": {"bootstrap": [0.2, 0.7], "wilson_k1": None},
                    },
                    "errores": {"proveedor": 1, "ejecucion": 0, "total": 1},
                    "tasa_error": 0.0833,
                    "tasa_error_proveedor": 0.0833,
                    "latencia_ms": {"p50": 120.5, "p95": 300.25},
                    "costo_usd": 0.123456,
                    "costo_completo": True,
                    "tokens": {"prompt": 1000, "completion": 500, "total": 1500},
                }
            },
            "modelo-b": {
                "general": {
                    "n_tareas": 4,
                    "n_intentos": 12,
                    "pass_k": {"1": 0.25, "2": 0.0},
                    "ic95": {
                        "1": {"bootstrap": [0.05, 0.55], "wilson_k1": [0.1, 0.5]},
                        "2": {"bootstrap": [0.0, 0.3], "wilson_k1": None},
                    },
                    "errores": {"proveedor": 0, "ejecucion": 0, "total": 0},
                    "tasa_error": 0.0,
                    "tasa_error_proveedor": 0.0,
                    "latencia_ms": {"p50": 80.0, "p95": 150.0},
                    "costo_usd": 0.045678,
                    "costo_completo": True,
                    "tokens": {"prompt": 800, "completion": 400, "total": 1200},
                }
            },
        },
        "calibracion": None,
        "declaracion_contaminacion": "Declaración de prueba.",
        "limites": ["Límite de prueba."],
    }


def _escribir_json(ruta: Path, datos: dict[str, Any]) -> Path:
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return ruta


def _bloque(texto: str) -> str:
    inicio = texto.index("<!-- RESULTADOS-V01:INICIO -->")
    fin = texto.index("<!-- RESULTADOS-V01:FIN -->") + len("<!-- RESULTADOS-V01:FIN -->")
    return texto[inicio:fin]


def test_actualizar_readme_inserta_tabla_real_condiciones_y_calibracion_pendiente(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    modulo = _cargar_modulo()
    readme = tmp_path / "README.md"
    readme.write_text(README_BASE, encoding="utf-8", newline="\n")
    report_path = _escribir_json(tmp_path / "report.json", _reporte())

    codigo = modulo.main(["--report", str(report_path), "--readme", str(readme)])
    assert codigo == 0
    assert "README actualizado" in capsys.readouterr().out

    texto = readme.read_text(encoding="utf-8")
    assert texto.startswith("# README de prueba\n\nIntroducción que no debe cambiar.\n")
    assert texto.endswith("\n\nCierre que tampoco debe cambiar.\n")
    assert "contenido viejo" not in texto
    bloque = _bloque(texto)
    assert bloque.count("<!-- RESULTADOS-V01:INICIO -->") == 1
    assert "## Resultados medidos v0.1" in bloque

    # Filas esperadas calculadas a mano a partir del fixture (valores literales).
    fila_a = (
        "| `modelo-a` | 4 | 12 | 0.7500 | [0.5000, 0.9000] · Wilson [0.5200, 0.8900] "
        "| 0.5000 | [0.2000, 0.7000] | 1 | 0.0833 | 0.123456 | 120.50 | 300.25 |"
    )
    fila_b = (
        "| `modelo-b` | 4 | 12 | 0.2500 | [0.0500, 0.5500] · Wilson [0.1000, 0.5000] "
        "| 0.0000 | [0.0000, 0.3000] | 0 | 0.0000 | 0.045678 | 80.00 | 150.00 |"
    )
    assert fila_a in bloque
    assert fila_b in bloque
    assert "| Modelo | Tareas | Intentos | pass^1 | IC 95% pass^1 | pass^2 | IC 95% pass^2 |" in bloque

    # Condiciones explícitas del JSON.
    assert "2026-12-21T10:00:00+00:00" in bloque
    assert "2026-12-21T11:30:00+00:00" in bloque
    assert "abc1234" in bloque
    assert "a" * 64 in bloque
    assert "b" * 64 in bloque
    assert "N = 3" in bloque
    assert "k = 1, 2" in bloque
    assert "semilla = 42" in bloque
    assert "120" in bloque
    assert "0.320000" in bloque
    assert "pendiente de etiquetado humano" in bloque
    assert "docs/calibracion-humana.md" in bloque
    assert "docs/reportes/v0.1/report.md" in bloque
    assert "estado `completa`" in bloque

    # Determinista: una segunda corrida produce exactamente los mismos bytes.
    bytes_primera = readme.read_bytes()
    assert modulo.main(["--report", str(report_path), "--readme", str(readme)]) == 0
    assert readme.read_bytes() == bytes_primera
    assert modulo.main(["--report", str(report_path), "--readme", str(readme), "--check"]) == 0

    # --check detecta un README desactualizado sin escribirlo.
    readme.write_text(README_BASE, encoding="utf-8", newline="\n")
    assert modulo.main(["--report", str(report_path), "--readme", str(readme), "--check"]) == 1
    assert readme.read_text(encoding="utf-8") == README_BASE


def test_calibracion_presente_muestra_n_kappa_e_ic_y_distingue_insuficiente(tmp_path: Path) -> None:
    modulo = _cargar_modulo()
    readme = tmp_path / "README.md"
    readme.write_text(README_BASE, encoding="utf-8", newline="\n")
    report_path = _escribir_json(tmp_path / "report.json", _reporte())
    calibracion_path = _escribir_json(
        tmp_path / "calibracion.json",
        {
            "n": 42,
            "acuerdo_bruto": 0.9048,
            "kappa": 0.8095,
            "ic95_kappa": [0.65, 0.93],
            "suficiente_para_informe": True,
        },
    )

    assert modulo.main(["--report", str(report_path), "--readme", str(readme)]) == 0
    bloque = _bloque(readme.read_text(encoding="utf-8"))
    assert "N = 42" in bloque
    assert "0.9048" in bloque
    assert "0.8095" in bloque
    assert "[0.6500, 0.9300]" in bloque
    assert "pendiente de etiquetado humano" not in bloque

    _escribir_json(
        calibracion_path,
        {
            "n": 12,
            "acuerdo_bruto": 0.75,
            "kappa": 0.5,
            "ic95_kappa": [0.2, 0.8],
            "suficiente_para_informe": False,
        },
    )
    assert modulo.main(["--report", str(report_path), "--readme", str(readme)]) == 0
    bloque = _bloque(readme.read_text(encoding="utf-8"))
    assert "pendiente de etiquetado humano" in bloque
    assert "N = 12" in bloque
    assert "preliminares" in bloque
    assert "0.7500" in bloque
    assert "0.5000" in bloque


def test_sin_report_json_deja_pendiente_de_corrida_sin_numeros(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    modulo = _cargar_modulo()
    readme = tmp_path / "README.md"
    readme.write_text(README_BASE, encoding="utf-8", newline="\n")
    report_path = tmp_path / "no-existe" / "report.json"

    assert modulo.main(["--report", str(report_path), "--readme", str(readme)]) == 0
    assert "pendiente de corrida" in capsys.readouterr().out
    texto = readme.read_text(encoding="utf-8")
    bloque = _bloque(texto)
    assert "pendiente de corrida" in bloque
    assert "corrida real multi-modelo pendiente de ejecutar" in bloque.lower()
    assert "pass^1" not in bloque
    assert "| `" not in bloque
    assert "docs/evaluacion-v0.1.md" in bloque
    assert texto.startswith("# README de prueba")
    assert texto.endswith("Cierre que tampoco debe cambiar.\n")

    bytes_primera = readme.read_bytes()
    assert modulo.main(["--report", str(report_path), "--readme", str(readme)]) == 0
    assert readme.read_bytes() == bytes_primera
    assert modulo.main(["--report", str(report_path), "--readme", str(readme), "--check"]) == 0


def test_corrida_incompleta_por_presupuesto_y_costo_no_disponible_se_declaran(tmp_path: Path) -> None:
    modulo = _cargar_modulo()
    readme = tmp_path / "README.md"
    readme.write_text(README_BASE, encoding="utf-8", newline="\n")
    reporte = copy.deepcopy(_reporte())
    reporte["estado"] = "incompleta_por_presupuesto"
    reporte["motivo_cierre"] = "presupuesto del modelo 'modelo-b' agotado (intentos omitidos: 2)"
    general_b = reporte["modelos"]["modelo-b"]["general"]
    general_b["costo_usd"] = None
    general_b["costo_completo"] = False
    report_path = _escribir_json(tmp_path / "report.json", reporte)

    assert modulo.main(["--report", str(report_path), "--readme", str(readme)]) == 0
    bloque = _bloque(readme.read_text(encoding="utf-8"))
    assert "incompleta_por_presupuesto" in bloque
    assert "presupuesto del modelo 'modelo-b' agotado" in bloque
    assert "no disponible" in bloque


def test_readme_sin_marcadores_o_report_invalido_falla_sin_modificar(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    modulo = _cargar_modulo()
    report_path = _escribir_json(tmp_path / "report.json", _reporte())

    sin_marcadores = tmp_path / "README-sin.md"
    sin_marcadores.write_text("# Sin marcadores\n", encoding="utf-8", newline="\n")
    codigo = modulo.main(["--report", str(report_path), "--readme", str(sin_marcadores)])
    assert codigo == 2
    assert "marcadores" in capsys.readouterr().err
    assert sin_marcadores.read_text(encoding="utf-8") == "# Sin marcadores\n"

    readme = tmp_path / "README.md"
    readme.write_text(README_BASE, encoding="utf-8", newline="\n")
    report_roto = tmp_path / "report-roto.json"
    report_roto.write_text("{no es json", encoding="utf-8")
    codigo = modulo.main(["--report", str(report_roto), "--readme", str(readme)])
    assert codigo == 2
    assert "no es JSON válido" in capsys.readouterr().err
    assert readme.read_text(encoding="utf-8") == README_BASE

    report_sin_modelos = _escribir_json(tmp_path / "report-sin-modelos.json", {"run_id": "x"})
    codigo = modulo.main(["--report", str(report_sin_modelos), "--readme", str(readme)])
    assert codigo == 2
    assert "modelos" in capsys.readouterr().err
    assert readme.read_text(encoding="utf-8") == README_BASE


def test_readme_del_repo_esta_sincronizado_con_el_generador() -> None:
    modulo = _cargar_modulo()
    codigo = modulo.main(
        [
            "--report",
            str(REPO_ROOT / "docs" / "reportes" / "v0.1" / "report.json"),
            "--readme",
            str(REPO_ROOT / "README.md"),
            "--check",
        ]
    )
    assert codigo == 0
