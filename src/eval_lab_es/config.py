"""Configuración del harness: secretos, URL base, catálogo de modelos y config de Corrida.

`OPENCODE_API_KEY` se lee del entorno o de archivos `.env.local`/`EVAL_LAB_ENV_FILE`
y nunca se imprime, loguea ni guarda en artefactos.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from eval_lab_es.providers.base import ProviderError

DEFAULT_BASE_URL = "https://opencode.ai/inference/go/openai/v1"
DEFAULT_SEARCH_PARENTS = 5
_MISSING = object()


def load_env_file(path: str | Path) -> dict[str, str]:
    """Lee un archivo `.env` (KEY=VALUE) y devuelve las variables; nunca loguea valores."""
    ruta = Path(path)
    if not ruta.is_file():
        raise FileNotFoundError(f"No existe el archivo de entorno: {ruta}")
    datos: dict[str, str] = {}
    for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
        texto = linea.strip()
        if not texto or texto.startswith("#"):
            continue
        if texto.startswith("export "):
            texto = texto[len("export ") :].lstrip()
        if "=" not in texto:
            continue
        clave, valor = texto.split("=", 1)
        clave = clave.strip()
        valor = valor.strip()
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in ("'", '"'):
            valor = valor[1:-1]
        if clave:
            datos[clave] = valor
    return datos


def _base_dir(cwd: str | Path | None) -> Path:
    return Path.cwd() if cwd is None else Path(cwd)


def _entorno(environ: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if environ is None else environ


def _buscar_en_dotenv(
    nombre: str,
    base: Path,
    search_parents: int,
) -> str | None:
    actual = base.resolve()
    for _ in range(max(0, search_parents) + 1):
        ruta = actual / ".env.local"
        if ruta.is_file():
            valor = load_env_file(ruta).get(nombre, "").strip()
            if valor:
                return valor
        if actual.parent == actual:
            break
        actual = actual.parent
    return None


def load_env_value(
    name: str,
    *,
    cwd: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
    search_parents: int = DEFAULT_SEARCH_PARENTS,
) -> str | None:
    """Resuelve una variable: entorno → `EVAL_LAB_ENV_FILE` → `.env.local` (cwd y hasta 5 padres)."""
    env = _entorno(environ)
    base = _base_dir(cwd)
    valor = env.get(name)
    if valor is not None and valor.strip():
        return valor.strip()

    archivo_env = env.get("EVAL_LAB_ENV_FILE")
    if archivo_env is not None and archivo_env.strip():
        ruta = Path(archivo_env.strip())
        if not ruta.is_absolute():
            ruta = base / ruta
        if ruta.is_file():
            encontrado = load_env_file(ruta).get(name, "").strip()
            if encontrado:
                return encontrado

    return _buscar_en_dotenv(name, base, search_parents)


def load_api_key(
    *,
    cwd: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
    search_parents: int = DEFAULT_SEARCH_PARENTS,
) -> str:
    """Lee `OPENCODE_API_KEY` sin imprimirla; si falta lanza `ProviderError('sin_clave')`."""
    env = _entorno(environ)
    base = _base_dir(cwd)
    valor = env.get("OPENCODE_API_KEY")
    if valor is not None and valor.strip():
        return valor.strip()

    archivo_env = env.get("EVAL_LAB_ENV_FILE")
    if archivo_env is not None and archivo_env.strip():
        ruta = Path(archivo_env.strip())
        if not ruta.is_absolute():
            ruta = base / ruta
        if not ruta.is_file():
            raise ProviderError(
                "sin_clave",
                f"pendiente de clave OpenCode Go: EVAL_LAB_ENV_FILE apunta a un archivo inexistente ({ruta})",
            )
        clave = load_env_file(ruta).get("OPENCODE_API_KEY", "").strip()
        if not clave:
            raise ProviderError(
                "sin_clave",
                f"pendiente de clave OpenCode Go: EVAL_LAB_ENV_FILE ({ruta}) no define OPENCODE_API_KEY",
            )
        return clave

    encontrada = _buscar_en_dotenv("OPENCODE_API_KEY", base, search_parents)
    if encontrada:
        return encontrada

    raise ProviderError(
        "sin_clave",
        "pendiente de clave OpenCode Go: definí OPENCODE_API_KEY en el entorno o en "
        ".env.local (cwd o hasta 5 padres); el valor nunca se imprime",
    )


def resolve_base_url(
    base_url: str | None = None,
    *,
    cwd: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
    search_parents: int = DEFAULT_SEARCH_PARENTS,
) -> str:
    """Resuelve la URL base: parámetro/entorno/archivos o el endpoint Go por defecto."""
    url = base_url
    if url is None or not url.strip():
        url = load_env_value(
            "OPENCODE_GO_BASE_URL",
            cwd=cwd,
            environ=environ,
            search_parents=search_parents,
        )
    if url is None or not url.strip():
        url = DEFAULT_BASE_URL
    limpia = url.strip().rstrip("/")
    parsed = urlparse(limpia)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"URL base inválida: '{url}'")
    host = (parsed.hostname or "").lower()
    if (host == "opencode.ai" or host.endswith(".opencode.ai")) and "/inference/go/" not in parsed.path:
        raise ValueError(
            "URL base inválida para OpenCode Go: usá https://opencode.ai/inference/go/openai/v1 "
            "(nunca /inference/openai/v1)"
        )
    return limpia


# --- Catálogo de modelos y precios ------------------------------------------


@dataclass(frozen=True)
class ModelConfig:
    """Configuración de un modelo candidato (nombre, familia, URL base, timeout y precios por millón)."""

    nombre: str
    familia: str | None = None
    precio_entrada_por_millon_usd: float | None = None
    precio_salida_por_millon_usd: float | None = None
    base_url: str | None = None
    timeout_s: float | None = None
    max_retries: int | None = None


def find_models_config(start: str | Path | None = None) -> Path:
    """Ubica `configs/models.json` en el directorio dado/cwd o en la raíz del repo."""
    inicio = Path.cwd() if start is None else Path(start)
    candidatos = [
        inicio / "configs" / "models.json",
        Path(__file__).resolve().parents[2] / "configs" / "models.json",
    ]
    for candidato in candidatos:
        if candidato.is_file():
            return candidato
    raise ValueError("No se encontró configs/models.json (ejecutá desde la raíz del repo o pasá la ruta del catálogo)")


def _precio_opcional(valor: Any, campo: str) -> float | None:
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError(f"{campo} debe ser un número o null")
    numero = float(valor)
    if numero < 0:
        raise ValueError(f"{campo} no puede ser negativo")
    return numero


def _texto_opcional(valor: Any, campo: str) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str) or not valor.strip():
        raise ValueError(f"{campo} debe ser texto no vacío o null")
    return valor.strip()


def load_models_config(path: str | Path | None = None) -> dict[str, ModelConfig]:
    """Carga `configs/models.json` (nombre, precios por millón, URL base y timeout opcionales)."""
    ruta = Path(path) if path is not None else find_models_config()
    try:
        data = json.loads(ruta.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"No se pudo leer el catálogo de modelos {ruta}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"El catálogo de modelos {ruta} no es JSON válido: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"El catálogo de modelos {ruta} debe ser un objeto JSON")
    lista = data.get("modelos", data.get("models"))
    if not isinstance(lista, list):
        raise ValueError(f"El catálogo de modelos {ruta} debe tener una lista 'modelos'")

    modelos: dict[str, ModelConfig] = {}
    for indice, item in enumerate(lista):
        if not isinstance(item, dict):
            raise ValueError(f"modelos[{indice}] en {ruta} debe ser un objeto JSON")
        nombre = item.get("nombre", item.get("name"))
        if not isinstance(nombre, str) or not nombre.strip():
            raise ValueError(f"modelos[{indice}] en {ruta} requiere 'nombre' no vacío")
        nombre = nombre.strip()
        if nombre in modelos:
            raise ValueError(f"Modelo duplicado en {ruta}: '{nombre}'")
        familia = _texto_opcional(item.get("familia"), f"familia de '{nombre}'")
        base_url = _texto_opcional(item.get("base_url"), f"base_url de '{nombre}'")
        timeout_s = _precio_opcional(item.get("timeout_s"), f"timeout_s de '{nombre}'")
        if timeout_s is not None and timeout_s <= 0:
            raise ValueError(f"timeout_s de '{nombre}' debe ser > 0")
        max_retries_raw = item.get("max_retries")
        if max_retries_raw is None:
            max_retries = None
        elif isinstance(max_retries_raw, bool) or not isinstance(max_retries_raw, int) or max_retries_raw < 0:
            raise ValueError(f"max_retries de '{nombre}' debe ser un entero >= 0")
        else:
            max_retries = max_retries_raw
        modelos[nombre] = ModelConfig(
            nombre=nombre,
            familia=familia,
            precio_entrada_por_millon_usd=_precio_opcional(
                item.get("precio_entrada_por_millon_usd"),
                f"precio_entrada_por_millon_usd de '{nombre}'",
            ),
            precio_salida_por_millon_usd=_precio_opcional(
                item.get("precio_salida_por_millon_usd"),
                f"precio_salida_por_millon_usd de '{nombre}'",
            ),
            base_url=base_url,
            timeout_s=timeout_s,
            max_retries=max_retries,
        )
    return modelos


def price_table(modelos: Mapping[str, ModelConfig]) -> dict[str, tuple[float, float]]:
    """Tabla `{modelo: (entrada_por_millon, salida_por_millon)}`; omite modelos sin ambos precios."""
    tabla: dict[str, tuple[float, float]] = {}
    for nombre, modelo in modelos.items():
        if modelo.precio_entrada_por_millon_usd is not None and modelo.precio_salida_por_millon_usd is not None:
            tabla[nombre] = (modelo.precio_entrada_por_millon_usd, modelo.precio_salida_por_millon_usd)
    return tabla


# --- Configuración de Corrida ----------------------------------------------


@dataclass(frozen=True)
class JudgeConfig:
    """Configuración del Juez LLM (modelo principal, alternativo y modo)."""

    modelo: str | None = None
    modo: str = "off"
    modelo_alternativo: str | None = None


@dataclass(frozen=True)
class RunConfig:
    """Configuración resuelta de una Corrida (sin secretos)."""

    modelos: list[str] = field(default_factory=list)
    n: int = 1
    k: list[int] | None = None
    semilla: int = 42
    presupuesto_usd: float | None = 5.0
    presupuesto_por_modelo_usd: float | None = None
    max_workers: int = 2
    temperatura: float | None = 0.0
    max_tokens: int = 1024
    reasoning_effort: str | None = None
    max_retries: int = 1
    timeout_s: float = 60.0
    juez: JudgeConfig = field(default_factory=JudgeConfig)
    run_id: str | None = None
    rate_limit_rpm_por_modelo: dict[str, float] = field(default_factory=dict)


def _entero(valor: Any, campo: str, *, minimo: int | None = None) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ValueError(f"{campo} debe ser un entero (recibido {valor!r})")
    if minimo is not None and valor < minimo:
        raise ValueError(f"{campo} debe ser >= {minimo} (recibido {valor})")
    return valor


def _numero(valor: Any, campo: str, *, minimo: float | None = None, estricto: bool = False) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError(f"{campo} debe ser un número (recibido {valor!r})")
    numero = float(valor)
    if minimo is not None:
        if estricto and numero <= minimo:
            raise ValueError(f"{campo} debe ser > {minimo:g} (recibido {valor})")
        if not estricto and numero < minimo:
            raise ValueError(f"{campo} no puede ser negativo (recibido {valor})")
    return numero


def _parse_rate_limit_rpm_por_modelo(raw: Any) -> dict[str, float]:
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise ValueError("rate_limit_rpm_por_modelo debe ser un objeto JSON {modelo: requests_por_minuto}")
    resultado: dict[str, float] = {}
    for modelo, rpm in raw.items():
        if not isinstance(modelo, str) or not modelo.strip():
            raise ValueError("rate_limit_rpm_por_modelo requiere nombres de modelo no vacíos")
        if isinstance(rpm, bool) or not isinstance(rpm, (int, float)):
            raise ValueError(f"rate_limit_rpm_por_modelo['{modelo}'] debe ser un número > 0")
        numero = float(rpm)
        if not math.isfinite(numero) or numero <= 0:
            raise ValueError(f"rate_limit_rpm_por_modelo['{modelo}'] debe ser > 0 (recibido {rpm})")
        resultado[modelo.strip()] = numero
    return resultado


def parse_run_config(data: Mapping[str, Any]) -> RunConfig:
    """Parsea la config JSON de una Corrida aceptando claves en español y alias en inglés."""
    if not isinstance(data, Mapping):
        raise ValueError("La configuración de Corrida debe ser un objeto JSON")

    modelos_raw = data.get("modelos", data.get("models", []))
    if modelos_raw is None:
        modelos_raw = []
    if not isinstance(modelos_raw, list) or not all(isinstance(m, str) and m.strip() for m in modelos_raw):
        raise ValueError("'modelos' debe ser una lista de nombres de modelo no vacíos")
    modelos = [m.strip() for m in modelos_raw]

    n = _entero(data.get("n", 1), "n", minimo=1)

    k_raw = data.get("k")
    if k_raw is None:
        k: list[int] | None = None
    else:
        if not isinstance(k_raw, list) or not k_raw:
            raise ValueError("k debe ser una lista no vacía de enteros >= 1")
        k = [_entero(valor, "k", minimo=1) for valor in k_raw]

    semilla = _entero(data.get("semilla", data.get("seed", 42)), "semilla")

    presupuesto_raw = data.get("presupuesto_usd", data.get("budget_usd", 5.0))
    presupuesto_usd = None if presupuesto_raw is None else _numero(presupuesto_raw, "presupuesto_usd", minimo=0.0)
    presupuesto_modelo_raw = data.get("presupuesto_por_modelo_usd")
    presupuesto_por_modelo_usd = (
        None
        if presupuesto_modelo_raw is None
        else _numero(presupuesto_modelo_raw, "presupuesto_por_modelo_usd", minimo=0.0)
    )

    max_workers = _entero(data.get("max_workers", 2), "max_workers", minimo=1)

    temperatura_raw = data.get("temperatura", data.get("temperature", 0.0))
    temperatura = None if temperatura_raw is None else _numero(temperatura_raw, "temperatura")

    max_tokens = _entero(data.get("max_tokens", 1024), "max_tokens", minimo=1)

    reasoning_raw = data.get("reasoning_effort")
    if reasoning_raw is not None and (not isinstance(reasoning_raw, str) or not reasoning_raw.strip()):
        raise ValueError("reasoning_effort debe ser texto no vacío o null")
    reasoning_effort = reasoning_raw.strip() if isinstance(reasoning_raw, str) else None

    max_retries = _entero(data.get("max_retries", 1), "max_retries", minimo=0)
    timeout_s = _numero(data.get("timeout_s", 60.0), "timeout_s", minimo=0.0, estricto=True)
    rate_limit_rpm_por_modelo = _parse_rate_limit_rpm_por_modelo(data.get("rate_limit_rpm_por_modelo"))

    juez_raw = data.get("juez", {})
    if juez_raw is None:
        juez_raw = {}
    if not isinstance(juez_raw, Mapping):
        raise ValueError("'juez' debe ser un objeto JSON")
    juez_modelo = juez_raw.get("modelo", juez_raw.get("model"))
    if juez_modelo is not None and (not isinstance(juez_modelo, str) or not juez_modelo.strip()):
        raise ValueError("juez.modelo debe ser texto no vacío o null")
    juez_modelo_limpio = juez_modelo.strip() if isinstance(juez_modelo, str) else None
    juez_alternativo = juez_raw.get("modelo_alternativo", juez_raw.get("alternative_model"))
    if juez_alternativo is not None and (not isinstance(juez_alternativo, str) or not juez_alternativo.strip()):
        raise ValueError("juez.modelo_alternativo debe ser texto no vacío o null")
    juez_alternativo_limpio = juez_alternativo.strip() if isinstance(juez_alternativo, str) else None
    juez_modo = juez_raw.get("modo", juez_raw.get("mode", "off"))
    if juez_modo not in ("off", "rep0", "all"):
        raise ValueError(f"juez.modo inválido: '{juez_modo}' (válidos: off, rep0, all)")

    run_id_raw = data.get("run_id")
    if run_id_raw is not None and not isinstance(run_id_raw, str):
        raise ValueError("run_id debe ser texto")
    run_id = run_id_raw.strip() if isinstance(run_id_raw, str) and run_id_raw.strip() else None

    return RunConfig(
        modelos=modelos,
        n=n,
        k=k,
        semilla=semilla,
        presupuesto_usd=presupuesto_usd,
        presupuesto_por_modelo_usd=presupuesto_por_modelo_usd,
        max_workers=max_workers,
        temperatura=temperatura,
        max_tokens=max_tokens,
        reasoning_effort=reasoning_effort,
        max_retries=max_retries,
        timeout_s=timeout_s,
        rate_limit_rpm_por_modelo=rate_limit_rpm_por_modelo,
        juez=JudgeConfig(
            modelo=juez_modelo_limpio,
            modo=str(juez_modo),
            modelo_alternativo=juez_alternativo_limpio,
        ),
        run_id=run_id,
    )
