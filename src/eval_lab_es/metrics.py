"""Métricas puras y deterministas del harness.

Incluye:
- `pass_k_estimator`: estimador inesegado de pass^k promedio sobre Tareas
  (`C(c_i, k) / C(N_i, k)`), con versión tolerante para corridas cortadas.
- IC 95 % por bootstrap percentil estratificado por categoría y Tarea
  (`bootstrap_pass_k_ci`), con semilla fija y remuestreo de Tareas con
  reposición dentro de cada categoría (mismo tamaño de estrato).
- IC 95 % de Wilson sobre Intentos para k=1 (`wilson_interval`).
- Percentiles nearest-rank para latencia y percentiles con interpolación
  lineal para el bootstrap.
- Costo (suma solo si está completo) y tokens; resumen agregado por grupo de
  Intentos con contabilidad separada del Juez.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from typing import Any

BOOTSTRAP_REPLICAS = 10_000
BOOTSTRAP_SEED = 20261221
WILSON_Z_95 = 1.959963984540054


def pass_k_estimator(outcomes_per_task: Sequence[Sequence[bool]], k: int) -> float | None:
    """Estimador inesegado de pass^k: promedio de C(c_i, k) / C(N_i, k) sobre Tareas.

    Acepta Tareas con distinto número de intentos N_i: usa solo las Tareas con
    N_i >= k y promedia sus estimadores individuales. Devuelve None si ninguna
    Tarea cumple N_i >= k (o no hay Tareas). Lanza ValueError si k < 1.
    """
    if k < 1:
        raise ValueError("k debe ser un entero >= 1")
    valores: list[float] = []
    for fila in outcomes_per_task:
        valor = _tarea_pass_k(fila, k)
        if valor is not None:
            valores.append(valor)
    if not valores:
        return None
    return sum(valores) / len(valores)


def _tarea_pass_k(fila: Sequence[bool], k: int) -> float | None:
    """C(c_i, k) / C(N_i, k) para una Tarea, o None si N_i < k."""
    if len(fila) < k:
        return None
    aciertos = sum(1 for outcome in fila if outcome)
    return math.comb(aciertos, k) / math.comb(len(fila), k)


def _pass_k_tolerante(outcomes_per_task: Sequence[Sequence[bool]], k: int) -> float:
    """Promedio de C(c_i,k)/C(N_i,k) sobre Tareas con N_i >= k (para corridas cortadas)."""
    valores: list[float] = []
    for fila in outcomes_per_task:
        valor = _tarea_pass_k(fila, k)
        if valor is not None:
            valores.append(valor)
    if not valores:
        raise ValueError(f"Ninguna Tarea tiene al menos {k} intentos")
    return sum(valores) / len(valores)


def nearest_rank_percentile(values: Sequence[float], percentile: float) -> float | None:
    """Percentil por rango más cercano (nearest-rank); None si no hay valores."""
    if not 0 < percentile <= 100:
        raise ValueError("percentile debe estar en (0, 100]")
    if not values:
        return None
    ordenados = sorted(values)
    rango = math.ceil(percentile / 100 * len(ordenados))
    indice = min(max(rango, 1), len(ordenados)) - 1
    return float(ordenados[indice])


def linear_percentile(values: Sequence[float], percentile: float) -> float | None:
    """Percentil con interpolación lineal (posición p/100*(m-1)); None si no hay valores."""
    if not 0 <= percentile <= 100:
        raise ValueError("percentile debe estar en [0, 100]")
    if not values:
        return None
    ordenados = sorted(float(valor) for valor in values)
    if len(ordenados) == 1:
        return ordenados[0]
    posicion = percentile / 100.0 * (len(ordenados) - 1)
    inferior = math.floor(posicion)
    superior = math.ceil(posicion)
    if inferior == superior:
        return ordenados[inferior]
    fraccion = posicion - inferior
    return ordenados[inferior] + (ordenados[superior] - ordenados[inferior]) * fraccion


def wilson_interval(
    successes: int,
    n: int,
    *,
    z: float = WILSON_Z_95,
) -> list[float] | None:
    """IC 95 % de Wilson para una proporción binomial sobre Intentos.

    Con ``p = successes / n`` y ``z = 1.959963984540054``:

    - ``denominador = 1 + z² / n``
    - ``centro = (p + z² / (2n)) / denominador``
    - ``semiancho = z * sqrt(p(1-p)/n + z²/(4n²)) / denominador``
    - ``[max(0, centro - semiancho), min(1, centro + semiancho)]``

    Devuelve None si ``n == 0``. Lanza ValueError para valores inválidos.
    """
    if isinstance(successes, bool) or isinstance(n, bool) or not isinstance(successes, int) or not isinstance(n, int):
        raise ValueError("successes y n deben ser enteros")
    if n < 0:
        raise ValueError("n debe ser >= 0")
    if successes < 0 or successes > n:
        raise ValueError("successes debe estar entre 0 y n")
    if n == 0:
        return None
    p = successes / n
    z2 = z * z
    denominador = 1.0 + z2 / n
    centro = (p + z2 / (2.0 * n)) / denominador
    semiancho = z * math.sqrt(p * (1.0 - p) / n + z2 / (4.0 * n * n)) / denominador
    return [max(0.0, centro - semiancho), min(1.0, centro + semiancho)]


def bootstrap_pass_k_ci(
    outcomes_por_categoria: Mapping[str, Sequence[Sequence[bool]]],
    k: int,
    *,
    replicas: int = BOOTSTRAP_REPLICAS,
    seed: int = BOOTSTRAP_SEED,
) -> list[float] | None:
    """IC 95 % percentil por bootstrap estratificado por categoría y Tarea.

    En cada réplica se remuestrean Tareas con reposición dentro de cada
    categoría (mismo tamaño de estrato) y se recalcula pass^k como promedio
    de ``C(c_i, k) / C(N_i, k)`` sobre las Tareas remuestreadas con ``N_i >= k``.
    Las categorías se procesan en orden alfabético para que el resultado sea
    determinista con la misma semilla. Los percentiles 2.5 y 97.5 se calculan
    con interpolación lineal.

    Devuelve ``[low, high]`` o None si no hay datos elegibles, si no hubo al
    menos dos réplicas válidas o si ``replicas < 2``.
    """
    if k < 1:
        raise ValueError("k debe ser un entero >= 1")
    if replicas < 2:
        return None
    estratos: list[list[float | None]] = []
    for categoria in sorted(outcomes_por_categoria):
        filas = outcomes_por_categoria[categoria]
        if not filas:
            continue
        scores = [_tarea_pass_k(fila, k) for fila in filas]
        if any(score is not None for score in scores):
            estratos.append(scores)
    if not estratos:
        return None

    rng = random.Random(seed)
    estadisticos: list[float] = []
    for _ in range(replicas):
        suma = 0.0
        cuenta = 0
        for scores in estratos:
            muestra = rng.choices(scores, k=len(scores))
            for valor in muestra:
                if valor is not None:
                    suma += valor
                    cuenta += 1
        if cuenta:
            estadisticos.append(suma / cuenta)
    if len(estadisticos) < 2:
        return None
    low = linear_percentile(estadisticos, 2.5)
    high = linear_percentile(estadisticos, 97.5)
    if low is None or high is None:
        return None
    return [low, high]


def sum_cost(values: Sequence[float | None]) -> float | None:
    """Suma de costos si todos están disponibles y hay al menos un valor; si falta alguno, None."""
    if not values:
        return None
    total = 0.0
    for valor in values:
        if valor is None:
            return None
        total += float(valor)
    return total


def modelos_con_intentos_ok(
    attempts: Sequence[Mapping[str, Any]],
    modelos: Sequence[str],
) -> list[str]:
    """Modelos que tienen al menos un Intento `ok` (los que se esperan en `usage_opencode`)."""
    con_ok = {str(attempt.get("modelo")) for attempt in attempts if str(attempt.get("estado", "ok")) == "ok"}
    return [str(modelo) for modelo in modelos if str(modelo) in con_ok]


def sum_usage_list_cost(
    usage: Mapping[str, Mapping[str, Any]],
    modelos_esperados: Sequence[str] | None = None,
) -> float | None:
    """Suma `list_cost_usd` de un mapa de usage por modelo si todas las entradas son numéricas.

    Devuelve None si el mapa está vacío, si alguna entrada no es un objeto o su
    `list_cost_usd` no es un número finito no negativo (p. ej. None), o si
    `modelos_esperados` se indica y alguno falta en `usage`. Un booleano
    no cuenta como número. Es el costo real informado por el Proveedor en
    `usage_opencode` / `usage_juez`; no usar cuando falte algún dato.
    """
    if not usage:
        return None
    if modelos_esperados is not None and any(str(modelo) not in usage for modelo in modelos_esperados):
        return None
    total = 0.0
    for entrada in usage.values():
        if not isinstance(entrada, Mapping):
            return None
        valor = entrada.get("list_cost_usd")
        if isinstance(valor, bool) or not isinstance(valor, (int, float)):
            return None
        numero = float(valor)
        if not math.isfinite(numero) or numero < 0:
            return None
        total += numero
    return total


def costos_por_modelo_usage(
    usage: Mapping[str, Mapping[str, Any]],
    modelos: Sequence[str],
) -> dict[str, float | None]:
    """`{modelo: list_cost_usd}` del usage real por modelo; None si falta o no es numérico."""
    resultado: dict[str, float | None] = {}
    for modelo in modelos:
        entrada = usage.get(modelo)
        valor = entrada.get("list_cost_usd") if isinstance(entrada, Mapping) else None
        if (
            isinstance(valor, bool)
            or not isinstance(valor, (int, float))
            or not math.isfinite(float(valor))
            or float(valor) < 0
        ):
            resultado[modelo] = None
        else:
            resultado[modelo] = float(valor)
    return resultado


def sum_tokens(tokens: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """Suma diccionarios de tokens {prompt, completion, total}."""
    prompt = 0
    completion = 0
    total = 0
    for item in tokens:
        p = int(item.get("prompt", 0))
        c = int(item.get("completion", 0))
        prompt += p
        completion += c
        total += int(item.get("total", p + c))
    return {"prompt": prompt, "completion": completion, "total": total}


def _es_ok(attempt: Mapping[str, Any]) -> bool:
    """True si el Intento terminó sin error del Proveedor ni de ejecución."""
    return str(attempt.get("estado", "ok")) == "ok"


def _outcomes_por_categoria_ok(attempts: Sequence[Mapping[str, Any]]) -> dict[str, list[list[bool]]]:
    """Agrupa resultados de Intentos `ok` por categoría y Tarea (orden determinista de task_id)."""
    tareas_por_categoria: dict[str, dict[str, list[bool]]] = {}
    for attempt in attempts:
        if not _es_ok(attempt):
            continue
        categoria = str(attempt.get("categoria", ""))
        task_id = str(attempt["task_id"])
        tareas_por_categoria.setdefault(categoria, {}).setdefault(task_id, []).append(bool(attempt.get("pass", False)))
    return {
        categoria: [tareas[task_id] for task_id in sorted(tareas)]
        for categoria, tareas in sorted(tareas_por_categoria.items())
    }


def summarize_attempts(
    attempts: Sequence[Mapping[str, Any]],
    n: int,
    ks: Sequence[int],
    *,
    bootstrap_replicas: int = BOOTSTRAP_REPLICAS,
    bootstrap_seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """Resume un grupo plano de Intentos: pass^k, IC, errores, latencia, costo y tokens.

    `pass_k` e `ic95` usan SOLO Intentos con `estado == "ok"`: los errores del
    Proveedor o de ejecución no cuentan como fallas del modelo (no se imputan
    como `pass=false`), pero reducen los Intentos `ok` disponibles de las Tareas
    afectadas. Para cada Tarea con N_ok >= k se usa C(c_i, k) / C(N_ok, k) y
    se promedian esas Tareas. `ic95` incluye por cada k el IC bootstrap
    estratificado por categoría y Tarea y, para k=1, el IC de Wilson sobre los
    Intentos ok. Se reportan `n_tareas`, `n_tareas_ok`, `n_intentos`,
    `n_intentos_ok`, errores y tasas sobre el total de Intentos. Si hay
    veredictos del Juez en los Intentos, agrega `tokens_juez` y
    `costo_juez_usd` sin mezclarlos con los tokens/costo del modelo.
    """
    outcomes_categoria = _outcomes_por_categoria_ok(attempts)
    filas = [fila for filas in outcomes_categoria.values() for fila in filas]
    intentos_ok = [attempt for attempt in attempts if _es_ok(attempt)]

    pass_k: dict[str, float | None] = {}
    for k in ks:
        valor: float | None
        if not filas:
            valor = None
        else:
            try:
                valor = pass_k_estimator(filas, k)
            except ValueError:
                valor = None
        pass_k[str(k)] = valor

    n_intentos = len(attempts)
    n_intentos_ok = len(intentos_ok)
    n_tareas = len({str(attempt["task_id"]) for attempt in attempts})
    n_tareas_ok = len({str(attempt["task_id"]) for attempt in intentos_ok})
    aciertos_ok = sum(1 for attempt in intentos_ok if bool(attempt.get("pass", False)))
    ic95: dict[str, dict[str, list[float] | None]] = {}
    for k in ks:
        bootstrap = (
            bootstrap_pass_k_ci(
                outcomes_categoria,
                k,
                replicas=bootstrap_replicas,
                seed=bootstrap_seed,
            )
            if filas
            else None
        )
        wilson = wilson_interval(aciertos_ok, n_intentos_ok) if k == 1 else None
        ic95[str(k)] = {"bootstrap": bootstrap, "wilson_k1": wilson}

    errores_proveedor = sum(1 for attempt in attempts if attempt.get("estado") == "error_proveedor")
    errores_ejecucion = sum(1 for attempt in attempts if attempt.get("estado") == "error_ejecucion")
    total_errores = errores_proveedor + errores_ejecucion

    latencias = [float(attempt["latencia_ms"]) for attempt in attempts if attempt.get("latencia_ms") is not None]
    costos = [attempt.get("costo_usd") for attempt in attempts]
    costo_completo = bool(attempts) and all(costo is not None for costo in costos)

    resumen: dict[str, Any] = {
        "n_tareas": n_tareas,
        "n_tareas_ok": n_tareas_ok,
        "n_intentos": n_intentos,
        "n_intentos_ok": n_intentos_ok,
        "pass_k": pass_k,
        "ic95": ic95,
        "errores": {
            "proveedor": errores_proveedor,
            "ejecucion": errores_ejecucion,
            "total": total_errores,
        },
        "tasa_error": total_errores / n_intentos if n_intentos else 0.0,
        "tasa_error_proveedor": errores_proveedor / n_intentos if n_intentos else 0.0,
        "latencia_ms": {
            "p50": nearest_rank_percentile(latencias, 50),
            "p95": nearest_rank_percentile(latencias, 95),
        },
        "costo_usd": sum_cost(costos) if costo_completo else None,
        "costo_completo": costo_completo,
        "costo_no_disponible": not costo_completo,
        "tokens": sum_tokens([attempt.get("tokens") or {} for attempt in attempts]),
    }

    veredictos_juez = [juez for juez in (attempt.get("juez") for attempt in attempts) if isinstance(juez, Mapping)]
    if veredictos_juez:
        resumen["tokens_juez"] = sum_tokens([veredicto.get("tokens") or {} for veredicto in veredictos_juez])
        resumen["costo_juez_usd"] = sum_cost([veredicto.get("costo_usd") for veredicto in veredictos_juez])
    return resumen
