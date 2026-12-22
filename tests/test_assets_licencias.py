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


def test_licencia_mit_titular_y_anio() -> None:
    texto = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Copyright (c) 2026 Juan Arese" in texto


def test_attribution_documenta_composicion_45_rag_sin_y_7_vox() -> None:
    texto = (REPO_ROOT / "ATTRIBUTION.md").read_text(encoding="utf-8")
    for fragmento in (
        "45 Tareas",
        "25 respondibles",
        "20 insuficiencias",
        "7 Tareas reutilizadas",
        "2 de tool calling",
        "5 de memoria",
        "73 de 80 candidatas",
        "datos sintéticos",
        "CC-BY-4.0",
    ):
        assert fragmento in texto, f"ATTRIBUTION.md no menciona {fragmento!r}"


def test_env_example_esta_completo_y_sin_secretos() -> None:
    texto = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    activas: dict[str, str] = {}
    for linea in texto.splitlines():
        limpia = linea.strip()
        if not limpia or limpia.startswith("#") or "=" not in limpia:
            continue
        clave, valor = limpia.split("=", 1)
        activas[clave.strip()] = valor.strip()
    assert set(activas) == {"OPENCODE_API_KEY", "OPENCODE_GO_BASE_URL", "EVAL_LAB_ENV_FILE"}
    assert activas["OPENCODE_API_KEY"] == ""
    assert activas["EVAL_LAB_ENV_FILE"] == ""
    assert activas["OPENCODE_GO_BASE_URL"] == "https://opencode.ai/inference/go/openai/v1"
    for prohibido in ("sk-", "oc_sk_", "Bearer"):
        assert prohibido not in texto
