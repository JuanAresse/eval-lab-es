"""Tests de `eval-lab report --run-dir DIR [--out-dir DIR]` (regeneración offline)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from eval_lab_es.cli import main

CALIBRACION = {
    "n": 40,
    "acuerdo_bruto": 0.9,
    "kappa": 0.8,
    "ic95_kappa": [0.6, 0.95],
    "suficiente": True,
}


def test_cli_report_regenera_identico_sin_red_y_respeta_out_dir(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = tmp_path / "demo"
    assert main(["demo", "--out", str(out), "--run-id", "demo-report"]) == 0
    capsys.readouterr()
    original_json = (out / "report.json").read_bytes()
    original_md = (out / "report.md").read_bytes()
    original_run = (out / "run.json").read_bytes()
    original_attempts = (out / "attempts.jsonl").read_bytes()

    # Sin clave ni red: la regeneración solo lee run.json/attempts.jsonl del disco.
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENCODE_API_KEY", raising=False)
    monkeypatch.delenv("OPENCODE_GO_BASE_URL", raising=False)
    monkeypatch.delenv("EVAL_LAB_ENV_FILE", raising=False)

    assert main(["report", "--run-dir", str(out)]) == 0
    salida = capsys.readouterr().out
    assert "Reporte regenerado" in salida
    assert "demo-report" in salida
    assert (out / "report.json").read_bytes() == original_json
    assert (out / "report.md").read_bytes() == original_md
    # No reescribe run.json ni attempts.jsonl.
    assert (out / "run.json").read_bytes() == original_run
    assert (out / "attempts.jsonl").read_bytes() == original_attempts

    # Repetir produce exactamente los mismos bytes.
    assert main(["report", "--run-dir", str(out)]) == 0
    capsys.readouterr()
    assert (out / "report.json").read_bytes() == original_json
    assert (out / "report.md").read_bytes() == original_md

    # --out-dir escribe los reportes allí con el mismo contenido.
    otro = tmp_path / "solo-reporte"
    assert main(["report", "--run-dir", str(out), "--out-dir", str(otro)]) == 0
    capsys.readouterr()
    assert (otro / "report.json").read_bytes() == original_json
    assert (otro / "report.md").read_bytes() == original_md
    assert not (otro / "run.json").exists()
    assert not (otro / "attempts.jsonl").exists()
    assert (out / "report.json").read_bytes() == original_json


def test_cli_report_incluye_calibracion_si_existe_y_es_determinista(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "demo"
    assert main(["demo", "--out", str(out), "--run-id", "demo-cal"]) == 0
    capsys.readouterr()
    (out / "calibracion.json").write_text(json.dumps(CALIBRACION, ensure_ascii=False), encoding="utf-8")

    assert main(["report", "--run-dir", str(out)]) == 0
    capsys.readouterr()
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["calibracion"] == CALIBRACION
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "## Calibración del Juez" in md
    assert "- kappa: 0.8" in md
    assert "- acuerdo_bruto: 0.9" in md
    assert "Pendiente de etiquetado humano" not in md
    bytes_json = (out / "report.json").read_bytes()
    bytes_md = (out / "report.md").read_bytes()

    assert main(["report", "--run-dir", str(out)]) == 0
    capsys.readouterr()
    assert (out / "report.json").read_bytes() == bytes_json
    assert (out / "report.md").read_bytes() == bytes_md


def test_cli_report_run_dir_inexistente_o_incompleto_falla_claro(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    codigo = main(["report", "--run-dir", str(tmp_path / "no-existe")])
    assert codigo == 2
    err = capsys.readouterr().err
    assert "No se pudo leer" in err
    assert "Traceback" not in err

    incompleto = tmp_path / "incompleto"
    incompleto.mkdir()
    (incompleto / "run.json").write_text(
        json.dumps(
            {
                "run_id": "x",
                "provider": "fake",
                "modelos": ["m"],
                "n": 1,
                "k": [1],
            }
        ),
        encoding="utf-8",
    )
    codigo = main(["report", "--run-dir", str(incompleto)])
    assert codigo == 2
    err = capsys.readouterr().err
    assert "attempts.jsonl" in err
    assert "Traceback" not in err
    assert not (incompleto / "report.json").exists()
