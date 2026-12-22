"""Tests verificables del catálogo `configs/models.json` contra la instantánea OpenCode Go."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from eval_lab_es.config import load_models_config, price_table

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_MODELS = REPO_ROOT / "configs" / "models.json"
INSTANTANEA = REPO_ROOT / "docs" / "catalogo-opencode-go-2026-12-21.json"


def _leer_json(ruta: Path) -> dict[str, Any]:
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    assert isinstance(datos, dict)
    return datos


def _modelos_instantanea() -> dict[str, dict[str, Any]]:
    instantanea = _leer_json(INSTANTANEA)
    modelos = instantanea["modelos"]
    assert isinstance(modelos, list)
    return {modelo["id"]: modelo for modelo in modelos}


def test_cada_modelo_de_models_json_existe_y_coincide_con_la_instantanea() -> None:
    config = _leer_json(CONFIG_MODELS)
    por_id = _modelos_instantanea()
    modelos_config = config["modelos"]
    assert isinstance(modelos_config, list)

    assert {item["nombre"] for item in modelos_config} == set(por_id)
    for item in modelos_config:
        nombre = item["nombre"]
        snapshot = por_id[nombre]
        assert item["familia"] == snapshot["family"], f"familia distinta para {nombre}"
        assert item["precio_entrada_por_millon_usd"] == snapshot["cost"]["text"]["input"]["price"]
        assert item["precio_salida_por_millon_usd"] == snapshot["cost"]["text"]["output"]["price"]

    assert {item["nombre"]: item["familia"] for item in modelos_config} == {
        "deepseek-v4.1-flash": "deepseek-flash",
        "gpt-5.6-luna": "gpt-luna",
        "claude-haiku-5-5": "claude-haiku",
        "kimi-k3": "kimi",
        "glm-5.4": "glm",
    }

    cargados = load_models_config(CONFIG_MODELS)
    for nombre, snapshot in por_id.items():
        assert cargados[nombre].familia == snapshot["family"]
    esperado_precios = {
        nombre: (
            snapshot["cost"]["text"]["input"]["price"],
            snapshot["cost"]["text"]["output"]["price"],
        )
        for nombre, snapshot in por_id.items()
    }
    assert price_table(cargados) == esperado_precios


def test_sha256_modelos_canonico_declarado_coincide_con_el_calculo() -> None:
    instantanea = _leer_json(INSTANTANEA)
    modelos = instantanea["modelos"]
    canonico = json.dumps(modelos, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    calculado = hashlib.sha256(canonico.encode("utf-8")).hexdigest()
    assert instantanea["sha256_modelos_canonico"] == calculado

    config = _leer_json(CONFIG_MODELS)
    fuente = config["fuente"]
    assert isinstance(fuente, dict)
    assert fuente["sha256_modelos_canonico"] == calculado


def test_models_json_cita_la_instantanea_verificada() -> None:
    instantanea = _leer_json(INSTANTANEA)
    config = _leer_json(CONFIG_MODELS)
    fuente = config["fuente"]
    assert isinstance(fuente, dict)
    assert fuente["archivo"] == "docs/catalogo-opencode-go-2026-12-21.json"
    assert fuente["fecha_consulta_utc"] == instantanea["fecha_consulta_utc"]
    assert fuente["url"] == instantanea["fuente"]
    assert fuente["sha256_modelos_canonico"] == instantanea["sha256_modelos_canonico"]
