"""Tests de activos legales y estabilidad de línea (LICENSE-DATASET, ATTRIBUTION, gitattributes)."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_licencia_data_es_cc_by_4_0_completa() -> None:
    texto = (REPO_ROOT / "LICENSE-DATASET").read_text(encoding="utf-8")
    assert texto.startswith("Attribution 4.0 International")
    assert "Creative Commons Attribution 4.0 International Public License" in texto
    for numero in range(1, 9):
        assert f"Section {numero} -- " in texto
    assert "Creative Commons may be contacted at creativecommons.org." in texto


def test_licencia_codigo_es_mit() -> None:
    texto = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
    assert texto.startswith("MIT License")
    assert "Permission is hereby granted, free of charge" in texto


def test_attribution_documenta_rag_sin_vox_y_procedencia() -> None:
    texto = (REPO_ROOT / "ATTRIBUTION.md").read_text(encoding="utf-8")
    for fragmento in ["rag-sin", "Vox", "MIT", "CC-BY-4.0", "origen_detalle", "sha256", "licencia"]:
        assert fragmento in texto


def test_gitattributes_fija_lf() -> None:
    texto = (REPO_ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "* text=auto eol=lf" in texto
