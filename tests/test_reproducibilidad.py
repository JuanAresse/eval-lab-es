"""Tests de reproducibilidad offline: demo determinista con fecha fija y mismas semillas."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from eval_lab_es.cli import main

ARTEFACTOS = ("run.json", "attempts.jsonl", "traces.jsonl", "report.json", "report.md")


def test_demo_dos_ejecuciones_limpias_producen_los_mismos_bytes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out1 = tmp_path / "demo-1"
    out2 = tmp_path / "demo-2"

    assert main(["demo", "--out", str(out1), "--run-id", "demo-repro"]) == 0
    assert main(["demo", "--out", str(out2), "--run-id", "demo-repro"]) == 0
    capsys.readouterr()

    for nombre in ARTEFACTOS:
        assert (out1 / nombre).read_bytes() == (out2 / nombre).read_bytes(), f"{nombre} difiere entre ejecuciones"

    run = json.loads((out1 / "run.json").read_text(encoding="utf-8"))
    assert run["fecha_inicio"] == "2026-12-21T00:00:00"
    assert run["fecha_fin"] == "2026-12-21T00:00:00"
    assert run["semilla"] == 42
    assert run["run_id"] == "demo-repro"

    report = json.loads((out1 / "report.json").read_text(encoding="utf-8"))
    assert report["demo"] is True
    assert report["fecha_inicio"] == "2026-12-21T00:00:00"
    assert report["fecha_fin"] == "2026-12-21T00:00:00"
    md = (out1 / "report.md").read_text(encoding="utf-8")
    assert "2026-12-21T00:00:00" in md
    assert "DEMO — Proveedor falso, cifras no miden modelos reales" in md


def test_demo_acepta_fecha_explicita_y_reproduce_bytes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out1 = tmp_path / "a"
    out2 = tmp_path / "b"

    assert main(["demo", "--out", str(out1), "--run-id", "demo-fecha", "--fecha", "2027-01-02"]) == 0
    assert main(["demo", "--out", str(out2), "--run-id", "demo-fecha", "--fecha", "2027-01-02"]) == 0
    capsys.readouterr()

    run = json.loads((out1 / "run.json").read_text(encoding="utf-8"))
    assert run["fecha_inicio"] == "2027-01-02T00:00:00"
    assert run["fecha_fin"] == "2027-01-02T00:00:00"
    for nombre in ("report.json", "report.md"):
        assert (out1 / nombre).read_bytes() == (out2 / nombre).read_bytes()
