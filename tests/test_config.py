"""Tests de configuración: secretos, URL base, catálogo de modelos y config de corrida."""

import json
from pathlib import Path
from typing import Any

import pytest

from eval_lab_es.config import (
    DEFAULT_BASE_URL,
    JudgeConfig,
    ModelConfig,
    RunConfig,
    find_models_config,
    load_api_key,
    load_env_file,
    load_env_value,
    load_models_config,
    parse_run_config,
    price_table,
    resolve_base_url,
)
from eval_lab_es.providers.base import ProviderError

REPO_ROOT = Path(__file__).resolve().parents[1]


def _sin_entorno(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENCODE_API_KEY", raising=False)
    monkeypatch.delenv("OPENCODE_GO_BASE_URL", raising=False)
    monkeypatch.delenv("EVAL_LAB_ENV_FILE", raising=False)


def test_load_env_file_parsea_comentarios_comillas_y_export(tmp_path: Path) -> None:
    ruta = tmp_path / ".env.local"
    ruta.write_text(
        "# comentario\n"
        "\n"
        "OPENCODE_API_KEY='sk-entre-comillas'\n"
        'export OPENCODE_GO_BASE_URL="https://ejemplo.test/v1"\n'
        "OTRO=valor=con=iguales\n"
        "VACIO=\n",
        encoding="utf-8",
    )
    datos = load_env_file(ruta)
    assert datos == {
        "OPENCODE_API_KEY": "sk-entre-comillas",
        "OPENCODE_GO_BASE_URL": "https://ejemplo.test/v1",
        "OTRO": "valor=con=iguales",
        "VACIO": "",
    }


def test_load_env_file_falta_el_archivo(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_env_file(tmp_path / "no-existe.env")


def test_load_env_value_respeta_precedencia_entorno_archivo_env_y_dotenv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sin_entorno(monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env.local").write_text("OPENCODE_GO_BASE_URL=https://dotenv.test/v1\n", encoding="utf-8")
    archivo_env = tmp_path / "otro.env"
    archivo_env.write_text("OPENCODE_GO_BASE_URL=https://archivo.test/v1\n", encoding="utf-8")

    assert load_env_value("OPENCODE_GO_BASE_URL") == "https://dotenv.test/v1"

    monkeypatch.setenv("EVAL_LAB_ENV_FILE", str(archivo_env))
    assert load_env_value("OPENCODE_GO_BASE_URL") == "https://archivo.test/v1"

    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://entorno.test/v1")
    assert load_env_value("OPENCODE_GO_BASE_URL") == "https://entorno.test/v1"


def test_load_api_key_lee_entorno_y_gana_sobre_archivos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _sin_entorno(monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env.local").write_text("OPENCODE_API_KEY=sk-de-archivo\n", encoding="utf-8")
    assert load_api_key() == "sk-de-archivo"

    monkeypatch.setenv("OPENCODE_API_KEY", "sk-de-entorno")
    assert load_api_key() == "sk-de-entorno"


def test_load_api_key_usa_eval_lab_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _sin_entorno(monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env.local").write_text("OPENCODE_API_KEY=sk-de-dotenv\n", encoding="utf-8")
    archivo_env = tmp_path / "secreto.env"
    archivo_env.write_text("OPENCODE_API_KEY=sk-de-eval-lab-env-file\n", encoding="utf-8")
    monkeypatch.setenv("EVAL_LAB_ENV_FILE", str(archivo_env))

    assert load_api_key() == "sk-de-eval-lab-env-file"


def test_load_api_key_busca_dotenv_en_cwd_y_hasta_cinco_padres(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _sin_entorno(monkeypatch)
    base = tmp_path / "isla"
    base.mkdir()
    (base / ".env.local").write_text("OPENCODE_API_KEY=sk-cinco-padres\n", encoding="utf-8")

    # cwd = isla/a/b/c/d/e: isla queda a 5 padres => se encuentra.
    a_cinco = base / "a" / "b" / "c" / "d" / "e"
    a_cinco.mkdir(parents=True)
    monkeypatch.chdir(a_cinco)
    assert load_api_key() == "sk-cinco-padres"

    # cwd = isla/a/b/c/d/e/f: isla queda a 6 padres => no se encuentra.
    a_seis = a_cinco / "f"
    a_seis.mkdir()
    monkeypatch.chdir(a_seis)
    with pytest.raises(ProviderError) as excinfo:
        load_api_key()
    assert excinfo.value.code == "sin_clave"
    assert "pendiente de clave OpenCode Go" in excinfo.value.message
    assert "sk-cinco-padres" not in str(excinfo.value)


def test_load_api_key_sin_clave_falla_claro_y_no_imprime_valores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _sin_entorno(monkeypatch)
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ProviderError) as excinfo:
        load_api_key()
    assert excinfo.value.code == "sin_clave"
    assert "pendiente de clave OpenCode Go" in excinfo.value.message
    assert excinfo.value.retryable is False
    assert capsys.readouterr() == ("", "")


def test_load_api_key_eval_lab_env_file_explicito_invalido_no_filtra_valores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sin_entorno(monkeypatch)
    monkeypatch.chdir(tmp_path)
    archivo = tmp_path / "secreto.env"
    archivo.write_text("OTRA_CLAVE=sk-no-es-la-buscada\n", encoding="utf-8")
    monkeypatch.setenv("EVAL_LAB_ENV_FILE", str(archivo))

    with pytest.raises(ProviderError) as excinfo:
        load_api_key()
    assert excinfo.value.code == "sin_clave"
    assert "pendiente de clave OpenCode Go" in excinfo.value.message
    assert "sk-no-es-la-buscada" not in str(excinfo.value)

    monkeypatch.setenv("EVAL_LAB_ENV_FILE", str(tmp_path / "inexistente.env"))
    with pytest.raises(ProviderError) as excinfo2:
        load_api_key()
    assert excinfo2.value.code == "sin_clave"
    assert "EVAL_LAB_ENV_FILE" in excinfo2.value.message


def test_resolve_base_url_default_go_y_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _sin_entorno(monkeypatch)
    monkeypatch.chdir(tmp_path)
    assert resolve_base_url() == DEFAULT_BASE_URL == "https://opencode.ai/inference/go/openai/v1"

    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://stub.local/v1/")
    assert resolve_base_url() == "https://stub.local/v1"


def test_resolve_base_url_rechaza_endpoint_pay_as_you_go(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _sin_entorno(monkeypatch)
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match="/inference/go/"):
        resolve_base_url("https://opencode.ai/inference/openai/v1")

    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://opencode.ai/inference/openai/v1")
    with pytest.raises(ValueError, match="/inference/go/"):
        resolve_base_url()


def test_parse_run_config_mapea_claves_en_espanol_y_defaults() -> None:
    cfg = parse_run_config(
        {
            "run_id": "corrida-x",
            "modelos": ["deepseek-v4.1-flash", "glm-5.4"],
            "n": 3,
            "k": [1, 2],
            "semilla": 7,
            "presupuesto_usd": 5.0,
            "presupuesto_por_modelo_usd": 1.0,
            "max_workers": 2,
            "temperatura": 0.0,
            "max_tokens": 512,
            "reasoning_effort": "low",
            "max_retries": 2,
            "timeout_s": 30.0,
            "rate_limit_rpm_por_modelo": {"glm-5.4": 18.0},
            "juez": {"modelo": "glm-5.4", "modo": "rep0"},
        }
    )
    assert isinstance(cfg, RunConfig)
    assert cfg.run_id == "corrida-x"
    assert cfg.modelos == ["deepseek-v4.1-flash", "glm-5.4"]
    assert cfg.n == 3
    assert cfg.k == [1, 2]
    assert cfg.semilla == 7
    assert cfg.presupuesto_usd == 5.0
    assert cfg.presupuesto_por_modelo_usd == 1.0
    assert cfg.max_workers == 2
    assert cfg.temperatura == 0.0
    assert cfg.max_tokens == 512
    assert cfg.reasoning_effort == "low"
    assert cfg.max_retries == 2
    assert cfg.timeout_s == 30.0
    assert cfg.rate_limit_rpm_por_modelo == {"glm-5.4": 18.0}
    assert cfg.juez == JudgeConfig(modelo="glm-5.4", modo="rep0")

    defaults = parse_run_config({})
    assert defaults.modelos == []
    assert defaults.n == 1
    assert defaults.k is None
    assert defaults.semilla == 42
    assert defaults.presupuesto_usd == 5.0
    assert defaults.presupuesto_por_modelo_usd is None
    assert defaults.max_workers == 2
    assert defaults.temperatura == 0.0
    assert defaults.max_tokens == 1024
    assert defaults.reasoning_effort is None
    assert defaults.max_retries == 1
    assert defaults.timeout_s == 60.0
    assert defaults.rate_limit_rpm_por_modelo == {}
    assert defaults.juez == JudgeConfig(modelo=None, modo="off")
    assert defaults.run_id is None


def test_parse_run_config_lee_rate_limit_rpm_por_modelo() -> None:
    cfg = parse_run_config({"rate_limit_rpm_por_modelo": {"glm-5.4": 18, "kimi-k3": 30.5}})
    assert cfg.rate_limit_rpm_por_modelo == {"glm-5.4": 18.0, "kimi-k3": 30.5}
    assert all(isinstance(valor, float) for valor in cfg.rate_limit_rpm_por_modelo.values())
    assert parse_run_config({"rate_limit_rpm_por_modelo": None}).rate_limit_rpm_por_modelo == {}


def test_parse_run_config_acepta_alias_en_ingles_y_presupuesto_null() -> None:
    cfg = parse_run_config(
        {
            "models": ["gpt-5.6-luna"],
            "seed": 9,
            "budget_usd": 2.5,
            "temperature": 0.5,
            "k": [1],
        }
    )
    assert cfg.modelos == ["gpt-5.6-luna"]
    assert cfg.semilla == 9
    assert cfg.presupuesto_usd == 2.5
    assert cfg.temperatura == 0.5

    sin_tope = parse_run_config({"presupuesto_usd": None})
    assert sin_tope.presupuesto_usd is None


@pytest.mark.parametrize(
    ("datos", "fragmento"),
    [
        ({"n": 0}, "n debe ser"),
        ({"k": [0]}, "k debe ser"),
        ({"presupuesto_usd": -1.0}, "presupuesto_usd"),
        ({"presupuesto_por_modelo_usd": -2.0}, "presupuesto_por_modelo_usd"),
        ({"max_workers": 0}, "max_workers"),
        ({"max_tokens": 0}, "max_tokens"),
        ({"max_retries": -1}, "max_retries"),
        ({"timeout_s": 0}, "timeout_s"),
        ({"juez": {"modo": "siempre"}}, "modo"),
        ({"modelos": "no-es-lista"}, "modelos"),
        ({"rate_limit_rpm_por_modelo": {"glm-5.4": 0}}, "rate_limit_rpm_por_modelo"),
        ({"rate_limit_rpm_por_modelo": {"glm-5.4": -2}}, "rate_limit_rpm_por_modelo"),
        ({"rate_limit_rpm_por_modelo": {"glm-5.4": "20"}}, "rate_limit_rpm_por_modelo"),
        ({"rate_limit_rpm_por_modelo": {"glm-5.4": True}}, "rate_limit_rpm_por_modelo"),
        ({"rate_limit_rpm_por_modelo": {"": 10}}, "rate_limit_rpm_por_modelo"),
        ({"rate_limit_rpm_por_modelo": ["glm-5.4"]}, "rate_limit_rpm_por_modelo"),
    ],
)
def test_parse_run_config_rechaza_valores_invalidos(datos: dict[str, Any], fragmento: str) -> None:
    with pytest.raises(ValueError, match=fragmento):
        parse_run_config(datos)


def test_catalogo_de_modelos_del_repo_tiene_precios_aprobados() -> None:
    ruta = find_models_config()
    assert ruta == REPO_ROOT / "configs" / "models.json"
    modelos = load_models_config(ruta)
    assert set(modelos) == {
        "deepseek-v4.1-flash",
        "gpt-5.6-luna",
        "claude-haiku-5-5",
        "kimi-k3",
        "glm-5.4",
    }
    instantanea = json.loads((REPO_ROOT / "docs" / "catalogo-opencode-go-2026-12-21.json").read_text(encoding="utf-8"))
    snapshots = {modelo["id"]: modelo for modelo in instantanea["modelos"]}
    assert price_table(modelos) == {
        nombre: (
            snapshot["cost"]["text"]["input"]["price"],
            snapshot["cost"]["text"]["output"]["price"],
        )
        for nombre, snapshot in snapshots.items()
    }
    assert {nombre: modelo.familia for nombre, modelo in modelos.items()} == {
        nombre: snapshot["family"] for nombre, snapshot in snapshots.items()
    }
    texto = ruta.read_text(encoding="utf-8")
    assert "OPENCODE_API_KEY" not in texto
    assert "sk-" not in texto
    assert "Authorization" not in texto


def test_catalogo_de_modelos_personalizado_y_sin_precio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ruta = tmp_path / "models.json"
    ruta.write_text(
        json.dumps(
            {
                "modelos": [
                    {
                        "nombre": "modelo-con-precio",
                        "precio_entrada_por_millon_usd": 1.0,
                        "precio_salida_por_millon_usd": 2.0,
                    },
                    {"nombre": "modelo-sin-precio"},
                ]
            }
        ),
        encoding="utf-8",
    )
    modelos = load_models_config(ruta)
    assert isinstance(modelos["modelo-con-precio"], ModelConfig)
    assert modelos["modelo-sin-precio"].precio_entrada_por_millon_usd is None
    assert price_table(modelos) == {"modelo-con-precio": (1.0, 2.0)}

    with pytest.raises(ValueError, match="No se pudo leer el catálogo"):
        load_models_config(tmp_path / "inexistente.json")

    monkeypatch.chdir(tmp_path)
    # Sin configs/models.json en cwd, cae al catálogo del repo.
    assert find_models_config() == REPO_ROOT / "configs" / "models.json"


def test_catalogo_de_modelos_lee_familia_opcional(tmp_path: Path) -> None:
    ruta = tmp_path / "models.json"
    ruta.write_text(
        json.dumps(
            {
                "modelos": [
                    {"nombre": "gpt-5.6-luna", "familia": "gpt-luna"},
                    {"nombre": "deepseek-v4.1-flash"},
                    {"nombre": "claude-haiku-5-5", "familia": None},
                ]
            }
        ),
        encoding="utf-8",
    )
    modelos = load_models_config(ruta)
    assert modelos["gpt-5.6-luna"].familia == "gpt-luna"
    assert modelos["deepseek-v4.1-flash"].familia is None
    assert modelos["claude-haiku-5-5"].familia is None

    ruta_mala = tmp_path / "models-mala.json"
    ruta_mala.write_text(
        json.dumps({"modelos": [{"nombre": "gpt-5.6-luna", "familia": "   "}]}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="familia"):
        load_models_config(ruta_mala)


def test_env_example_documenta_variables_sin_clave() -> None:
    ruta = REPO_ROOT / ".env.example"
    texto = ruta.read_text(encoding="utf-8")
    assert "OPENCODE_API_KEY=" in texto
    assert "OPENCODE_GO_BASE_URL=https://opencode.ai/inference/go/openai/v1" in texto
    linea_clave = next(linea for linea in texto.splitlines() if linea.startswith("OPENCODE_API_KEY="))
    assert linea_clave.strip() == "OPENCODE_API_KEY="


def test_config_de_ejemplo_openai_compatible_no_tiene_claves() -> None:
    ruta = REPO_ROOT / "configs" / "run-openai-compatible.example.json"
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    cfg = parse_run_config(datos)
    assert cfg.modelos
    assert cfg.reasoning_effort == "low"
    assert cfg.max_tokens >= 300
    assert cfg.rate_limit_rpm_por_modelo == {"glm-5.4": 18.0}
    texto = ruta.read_text(encoding="utf-8")
    assert "sk-" not in texto
    assert "OPENCODE_API_KEY" not in texto
