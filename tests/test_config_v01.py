"""Tests de la configuración de la corrida real v0.1 (`configs/run-v0.1.json`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from eval_lab_es.config import (
    JudgeConfig,
    RunConfig,
    load_models_config,
    parse_run_config,
    price_table,
)
from eval_lab_es.judge import LLMJudge
from eval_lab_es.providers.fake import FakeProvider

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_V01 = REPO_ROOT / "configs" / "run-v0.1.json"

MODELOS_V01 = [
    "deepseek-v4.1-flash",
    "claude-haiku-5-5",
    "gpt-5.6-luna",
    "glm-5.4",
    "kimi-k3",
]

CAMPOS_V01 = {
    "run_id",
    "modelos",
    "n",
    "k",
    "semilla",
    "presupuesto_usd",
    "presupuesto_por_modelo_usd",
    "max_workers",
    "temperatura",
    "max_tokens",
    "reasoning_effort",
    "max_retries",
    "timeout_s",
    "juez",
}


def _cargar_config() -> dict[str, Any]:
    datos = json.loads(CONFIG_V01.read_text(encoding="utf-8"))
    assert isinstance(datos, dict)
    return datos


def test_config_v01_parsea_todos_los_campos_aprobados() -> None:
    datos = _cargar_config()
    assert set(datos) == CAMPOS_V01

    cfg = parse_run_config(datos)

    assert cfg == RunConfig(
        modelos=MODELOS_V01,
        n=3,
        k=[1, 2],
        semilla=42,
        presupuesto_usd=5.0,
        presupuesto_por_modelo_usd=1.0,
        max_workers=6,
        temperatura=0.0,
        max_tokens=700,
        reasoning_effort="low",
        max_retries=1,
        timeout_s=90.0,
        juez=JudgeConfig(
            modelo="gpt-5.6-luna",
            modo="rep0",
            modelo_alternativo="claude-haiku-5-5",
        ),
        run_id="v0.1-20261221",
    )


def test_config_v01_modelos_juez_y_precios_coinciden_con_el_catalogo() -> None:
    cfg = parse_run_config(_cargar_config())
    catalogo = load_models_config(REPO_ROOT / "configs" / "models.json")
    precios = price_table(catalogo)

    assert set(cfg.modelos) == set(MODELOS_V01)
    assert len(cfg.modelos) == 5
    assert cfg.juez.modelo is not None and cfg.juez.modelo in catalogo
    assert cfg.juez.modelo_alternativo is not None and cfg.juez.modelo_alternativo in catalogo
    assert cfg.juez.modelo != cfg.juez.modelo_alternativo
    assert cfg.juez.modelo_alternativo in cfg.modelos
    for modelo in (*cfg.modelos, cfg.juez.modelo, cfg.juez.modelo_alternativo):
        assert modelo in precios, f"falta precio para {modelo}"

    assert precios == {
        "deepseek-v4.1-flash": (0.15, 0.60),
        "gpt-5.6-luna": (0.20, 1.20),
        "claude-haiku-5-5": (0.10, 0.50),
        "kimi-k3": (3.00, 15.00),
        "glm-5.4": (1.40, 4.40),
    }


def test_config_v01_respeta_invariantes_de_presupuesto_y_condiciones() -> None:
    cfg = parse_run_config(_cargar_config())
    assert cfg.k == [1, 2]
    assert cfg.k is not None and max(cfg.k) <= cfg.n
    assert cfg.presupuesto_usd == 5.0
    assert cfg.presupuesto_por_modelo_usd == 1.0
    assert cfg.presupuesto_por_modelo_usd * len(cfg.modelos) == cfg.presupuesto_usd
    assert cfg.temperatura == 0.0
    assert cfg.max_tokens >= 300
    assert cfg.reasoning_effort == "low"
    assert cfg.juez.modo == "rep0"
    assert cfg.max_workers == 6
    assert cfg.max_retries == 1
    assert cfg.timeout_s == 90.0


def test_config_v01_juez_usa_familia_distinta_al_modelo_evaluado() -> None:
    cfg = parse_run_config(_cargar_config())
    assert cfg.juez.modelo == "gpt-5.6-luna"
    assert cfg.juez.modelo_alternativo == "claude-haiku-5-5"

    juez = LLMJudge(
        FakeProvider({}),
        modelo_juez=cfg.juez.modelo,
        modelo_alternativo=cfg.juez.modelo_alternativo,
    )
    assert juez.resolve_modelo("gpt-5.6-luna") == "claude-haiku-5-5"
    assert juez.resolve_modelo("deepseek-v4.1-flash") == "gpt-5.6-luna"
    assert juez.resolve_modelo("claude-haiku-5-5") == "gpt-5.6-luna"
    for modelo in cfg.modelos:
        elegido = juez.resolve_modelo(modelo)
        assert elegido != modelo
        assert elegido in {cfg.juez.modelo, cfg.juez.modelo_alternativo}


def test_config_v01_no_contiene_claves_ni_secretos() -> None:
    texto = CONFIG_V01.read_text(encoding="utf-8")
    for prohibido in ("sk-", "oc_sk_", "OPENCODE_API_KEY", "Bearer", "Authorization"):
        assert prohibido not in texto
