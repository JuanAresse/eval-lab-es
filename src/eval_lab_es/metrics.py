"""Métricas puras y deterministas del harness.

Ticket 01: pass^k con estimador inesegado, percentiles nearest-rank, costo y
tokens, más un resumen agregado por grupo de Intentos. Bootstrap estratificado,
Wilson y kappa llegan en los tickets 11 y 12.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any


def pass_k_estimator(outcomes_per_task: Sequence[Sequence[bool]], k: int) -> float:
    """Estimador inesegado de pass^k: promedio de C(c_i, k) / C(N_i, k) sobre Tareas.

    Requiere N constante y N >= k; lanza ValueError si no se cumple.
    """
    if k < 1:
        raise ValueError("k debe ser un entero >= 1")
    if not outcomes_per_task:
        raise ValueError("Se requiere al menos una Tarea con intentos")
    largos = {len(fila) for fila in outcomes_per_task}
    if len(largos) != 1:
        raise ValueError("pass_k_estimator requiere el mismo número de intentos (N) por Tarea")
    n = next(iter(largos))
    if n < k:
        raise ValueError(f"Se requiere N >= k (N={n}, k={k})")
    denominador = math.comb(n, k)
    total = 0.0
    for fila in outcomes_per_task:
        aciertos = sum(1 for outcome in fila if outcome)
        total += math.comb(aciertos, k) / denominador
    return total / len(outcomes_per_task)


def _pass_k_tolerante(outcomes_per_task: Sequence[Sequence[bool]], k: int) -> float:
    """Promedio de C(c_i,k)/C(N_i,k) sobre Tareas con N_i >= k (para corridas cortadas)."""
    valores: list[float] = []
    for fila in outcomes_per_task:
        if len(fila) < k:
            continue
        aciertos = sum(1 for outcome in fila if outcome)
        valores.append(math.comb(aciertos, k) / math.comb(len(fila), k))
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


def summarize_attempts(
    attempts: Sequence[Mapping[str, Any]],
    n: int,
    ks: Sequence[int],
) -> dict[str, Any]:
    """Resume un grupo plano de Intentos: pass^k, errores, latencia, costo y tokens."""
    por_tarea: dict[str, list[bool]] = {}
    for attempt in attempts:
        task_id = str(attempt["task_id"])
        por_tarea.setdefault(task_id, []).append(bool(attempt.get("pass", False)))
    filas = list(por_tarea.values())

    pass_k: dict[str, float | None] = {}
    for k in ks:
        valor: float | None
        if not filas:
            valor = None
        else:
            largos = {len(fila) for fila in filas}
            try:
                if len(largos) == 1 and next(iter(largos)) >= k:
                    valor = pass_k_estimator(filas, k)
                else:
                    valor = _pass_k_tolerante(filas, k)
            except ValueError:
                valor = None
        pass_k[str(k)] = valor

    n_intentos = len(attempts)
    errores_proveedor = sum(1 for attempt in attempts if attempt.get("estado") == "error_proveedor")
    errores_ejecucion = sum(1 for attempt in attempts if attempt.get("estado") == "error_ejecucion")
    total_errores = errores_proveedor + errores_ejecucion

    latencias = [float(attempt["latencia_ms"]) for attempt in attempts if attempt.get("latencia_ms") is not None]
    costos = [attempt.get("costo_usd") for attempt in attempts]
    costo_completo = bool(attempts) and all(costo is not None for costo in costos)

    return {
        "n_tareas": len(por_tarea),
        "n_intentos": n_intentos,
        "pass_k": pass_k,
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
        "tokens": sum_tokens([attempt.get("tokens") or {} for attempt in attempts]),
    }
