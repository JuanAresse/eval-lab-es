"""Tests de la configuración de la corrida real v0.1 (`configs/run-v0.1.json`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import eval_lab_es.cli as cli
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
    "rate_limit_rpm_por_modelo",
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
        presupuesto_usd=3.0,
        presupuesto_por_modelo_usd=2.0,
        max_workers=6,
        temperatura=0.0,
        max_tokens=700,
        reasoning_effort="low",
        max_retries=3,
        timeout_s=90.0,
        juez=JudgeConfig(
            modelo="gpt-5.6-luna",
            modo="rep0",
            modelo_alternativo="claude-haiku-5-5",
        ),
        run_id="v0.1-20261221",
        rate_limit_rpm_por_modelo={"glm-5.4": 18.0},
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

    assert {nombre: modelo.familia for nombre, modelo in catalogo.items()} == {
        "deepseek-v4.1-flash": "deepseek-flash",
        "gpt-5.6-luna": "gpt-luna",
        "claude-haiku-5-5": "claude-haiku",
        "kimi-k3": "kimi",
        "glm-5.4": "glm",
    }
    assert catalogo[cfg.juez.modelo].familia != catalogo[cfg.juez.modelo_alternativo].familia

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
    assert cfg.presupuesto_usd == 3.0
    assert cfg.presupuesto_por_modelo_usd == 2.0
    assert cfg.presupuesto_usd is not None and cfg.presupuesto_por_modelo_usd is not None
    assert cfg.presupuesto_por_modelo_usd <= cfg.presupuesto_usd
    assert cfg.temperatura == 0.0
    assert cfg.max_tokens >= 300
    assert cfg.reasoning_effort == "low"
    assert cfg.juez.modo == "rep0"
    assert cfg.max_workers == 6
    assert cfg.max_retries == 3
    assert cfg.timeout_s == 90.0
    assert cfg.rate_limit_rpm_por_modelo == {"glm-5.4": 18.0}
    assert set(cfg.rate_limit_rpm_por_modelo) <= set(cfg.modelos)


def test_config_v01_juez_usa_familia_distinta_al_modelo_evaluado() -> None:
    cfg = parse_run_config(_cargar_config())
    assert cfg.juez.modelo == "gpt-5.6-luna"
    assert cfg.juez.modelo_alternativo == "claude-haiku-5-5"

    catalogo = load_models_config(REPO_ROOT / "configs" / "models.json")
    familias = {nombre: modelo.familia for nombre, modelo in catalogo.items() if modelo.familia}
    assert cfg.juez.modelo is not None and cfg.juez.modelo_alternativo is not None
    juez = LLMJudge(
        FakeProvider({}),
        modelo_juez=cfg.juez.modelo,
        modelo_alternativo=cfg.juez.modelo_alternativo,
        familias=familias,
    )
    assert juez.resolve_modelo("gpt-5.6-luna") == "claude-haiku-5-5"
    assert juez.resolve_modelo("deepseek-v4.1-flash") == "gpt-5.6-luna"
    assert juez.resolve_modelo("claude-haiku-5-5") == "gpt-5.6-luna"
    for modelo in cfg.modelos:
        elegido = juez.resolve_modelo(modelo)
        assert elegido != modelo
        assert elegido in {cfg.juez.modelo, cfg.juez.modelo_alternativo}
        assert familias[elegido] != familias[modelo]


def test_cli_pasa_la_config_v01_completa_al_proveedor_y_al_runner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capturado: dict[str, Any] = {"proveedor": [], "run": []}

    class ProveedorFalso:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = dict(kwargs)
            self.cerrado = False
            capturado["proveedor"].append(self)

        def close(self) -> None:
            self.cerrado = True

    def run_corrida_falso(**kwargs: Any) -> dict[str, Any]:
        capturado["run"].append(dict(kwargs))
        modelos = list(kwargs["models"])
        return {
            "run_id": kwargs["run_id"],
            "provider": kwargs["provider_name"],
            "modelos": modelos,
            "resumen_metricas": {modelo: {"general": {"n_intentos": 0, "pass_k": {}}} for modelo in modelos},
        }

    monkeypatch.setenv("OPENCODE_API_KEY", "clave-ficticia-de-prueba")
    monkeypatch.delenv("EVAL_LAB_ENV_FILE", raising=False)
    monkeypatch.delenv("OPENCODE_GO_BASE_URL", raising=False)
    monkeypatch.setattr(cli, "OpenAICompatibleProvider", ProveedorFalso)
    monkeypatch.setattr(cli, "run_corrida", run_corrida_falso)

    codigo = cli.main(
        [
            "run",
            "--dataset",
            str(REPO_ROOT / "datasets" / "v0.1" / "banco.jsonl"),
            "--manifest",
            str(REPO_ROOT / "datasets" / "v0.1" / "manifiesto.json"),
            "--schema",
            str(REPO_ROOT / "datasets" / "schema" / "task.v1.schema.json"),
            "--config",
            str(CONFIG_V01),
            "--provider",
            "openai-compatible",
            "--out",
            str(tmp_path / "out"),
        ]
    )
    assert codigo == 0

    assert len(capturado["proveedor"]) == 1
    proveedor = capturado["proveedor"][0]
    assert proveedor.kwargs["rate_limit_rpm_por_modelo"] == {"glm-5.4": 18.0}
    assert proveedor.kwargs["max_retries"] == 3
    assert proveedor.kwargs["timeout_s"] == 90.0
    assert proveedor.kwargs["presupuesto_usd"] == 3.0
    assert proveedor.kwargs["presupuesto_por_modelo_usd"] == 2.0
    assert proveedor.cerrado is True
    assert "clave-ficticia-de-prueba" not in json.dumps(
        {clave: valor for clave, valor in proveedor.kwargs.items() if clave != "api_key"}, default=str
    )

    assert len(capturado["run"]) == 1
    run = capturado["run"][0]
    assert run["run_id"] == "v0.1-20261221"
    assert run["models"] == MODELOS_V01
    assert run["n"] == 3
    assert run["ks"] == [1, 2]
    assert run["seed"] == 42
    assert run["max_workers"] == 6
    assert run["budget_usd"] == 3.0
    assert run["budget_per_model_usd"] == 2.0
    assert run["temperature"] == 0.0
    assert run["max_tokens"] == 700
    assert run["reasoning_effort"] == "low"
    assert run["judge_model"] == "gpt-5.6-luna"
    assert run["judge_alternative_model"] == "claude-haiku-5-5"
    assert run["judge_mode"] == "rep0"
    assert run["judge_families"] == {
        "deepseek-v4.1-flash": "deepseek-flash",
        "gpt-5.6-luna": "gpt-luna",
        "claude-haiku-5-5": "claude-haiku",
        "kimi-k3": "kimi",
        "glm-5.4": "glm",
    }
    assert run["fecha"] is None
    assert run["resume"] is False

    # --resume llega al runner para reanudar en el mismo --out.
    capturado["proveedor"].clear()
    capturado["run"].clear()
    codigo_resume = cli.main(
        [
            "run",
            "--dataset",
            str(REPO_ROOT / "datasets" / "v0.1" / "banco.jsonl"),
            "--manifest",
            str(REPO_ROOT / "datasets" / "v0.1" / "manifiesto.json"),
            "--schema",
            str(REPO_ROOT / "datasets" / "schema" / "task.v1.schema.json"),
            "--config",
            str(CONFIG_V01),
            "--provider",
            "openai-compatible",
            "--out",
            str(tmp_path / "out"),
            "--resume",
        ]
    )
    assert codigo_resume == 0
    assert capturado["run"][0]["resume"] is True


def test_config_v01_no_contiene_claves_ni_secretos() -> None:
    texto = CONFIG_V01.read_text(encoding="utf-8")
    for prohibido in ("sk-", "oc_sk_", "OPENCODE_API_KEY", "Bearer", "Authorization"):
        assert prohibido not in texto
