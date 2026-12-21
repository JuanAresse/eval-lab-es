"""Tests de métricas puras: pass^k, percentiles nearest-rank, costo y tokens."""

from typing import Any

import pytest

from eval_lab_es.metrics import (
    nearest_rank_percentile,
    pass_k_estimator,
    sum_cost,
    sum_tokens,
    summarize_attempts,
)


def test_pass_k_estimador_inesegado_valores_calculados_a_mano() -> None:
    # N=3 por Tarea; aciertos por Tarea: 3, 2, 1, 0.
    outcomes = [[True, True, True], [True, True, False], [True, False, False], [False, False, False]]
    # k=1: (3/3 + 2/3 + 1/3 + 0/3) / 4 = 2/4 = 0.5
    assert pass_k_estimator(outcomes, 1) == pytest.approx(0.5)
    # k=2: C(c,2)/C(3,2) = [1, 1/3, 0, 0] -> (4/3)/4 = 1/3
    assert pass_k_estimator(outcomes, 2) == pytest.approx(1 / 3)
    # k=3: [1, 0, 0, 0] -> 1/4
    assert pass_k_estimator(outcomes, 3) == pytest.approx(0.25)


def test_pass_k_estimador_con_n_cuatro() -> None:
    # N=4; aciertos por Tarea: 3 y 1.
    outcomes = [[True, True, True, False], [True, False, False, False]]
    assert pass_k_estimator(outcomes, 1) == pytest.approx(0.5)
    # k=2: C(3,2)/C(4,2)=3/6=0.5; C(1,2)=0 -> 0.25
    assert pass_k_estimator(outcomes, 2) == pytest.approx(0.25)
    # k=3: C(3,3)/C(4,3)=1/4=0.25; C(1,3)=0 -> 0.125
    assert pass_k_estimator(outcomes, 3) == pytest.approx(0.125)
    # k=4: C(3,4)=0 y C(1,4)=0 -> 0.0
    assert pass_k_estimator(outcomes, 4) == pytest.approx(0.0)


def test_pass_k_estimador_es_media_de_tareas_para_k_uno() -> None:
    outcomes = [[True, False], [False, False], [True, True], [True, False]]
    # Tasas por Tarea: 0.5, 0.0, 1.0, 0.5 -> media 0.5.
    assert pass_k_estimator(outcomes, 1) == pytest.approx(0.5)


def test_pass_k_estimador_una_sola_tarea() -> None:
    assert pass_k_estimator([[True, True, False]], 2) == pytest.approx(1 / 3)
    assert pass_k_estimator([[False, False, False]], 1) == pytest.approx(0.0)


@pytest.mark.parametrize(
    ("outcomes", "k", "fragmento"),
    [
        ([], 1, "al menos una Tarea"),
        ([[True, False], [True, False, True]], 1, "mismo número de intentos"),
        ([[True, True]], 3, "N >= k"),
        ([[True, True]], 0, "k debe ser"),
    ],
)
def test_pass_k_estimador_rechaza_entradas_invalidas(outcomes: list[list[bool]], k: int, fragmento: str) -> None:
    with pytest.raises(ValueError, match=fragmento):
        pass_k_estimator(outcomes, k)


@pytest.mark.parametrize(
    ("valores", "percentil", "esperado"),
    [
        ([10.0, 20.0, 30.0, 40.0], 50, 20.0),
        ([10.0, 20.0, 30.0, 40.0], 95, 40.0),
        ([40.0, 10.0, 30.0, 20.0], 50, 20.0),
        ([10.0, 20.0, 30.0, 40.0], 100, 40.0),
        ([10.0, 20.0, 30.0, 40.0], 25, 10.0),
        ([7.5], 95, 7.5),
        ([10.0, 20.0], 50, 10.0),
        ([10.0, 20.0], 95, 20.0),
        ([10.0, 20.0, 30.0], 95, 30.0),
        ([0.0], 50, 0.0),
    ],
)
def test_percentil_nearest_rank(valores: list[float], percentil: float, esperado: float) -> None:
    assert nearest_rank_percentile(valores, percentil) == esperado


def test_percentil_sin_datos_es_none() -> None:
    assert nearest_rank_percentile([], 50) is None
    assert nearest_rank_percentile([], 95) is None


@pytest.mark.parametrize("percentil", [0, -5, 101])
def test_percentil_rechaza_rango_invalido(percentil: float) -> None:
    with pytest.raises(ValueError, match="percentile"):
        nearest_rank_percentile([1.0], percentil)


def test_sum_cost_solo_suma_si_esta_completo() -> None:
    assert sum_cost([1.5, 2.5]) == pytest.approx(4.0)
    assert sum_cost([0.0, 0.0]) == pytest.approx(0.0)
    assert sum_cost([1.0, None]) is None
    assert sum_cost([]) is None


def test_sum_tokens_suma_componentes() -> None:
    assert sum_tokens(
        [
            {"prompt": 2, "completion": 1, "total": 3},
            {"prompt": 2, "completion": 2, "total": 4},
        ]
    ) == {"prompt": 4, "completion": 3, "total": 7}
    assert sum_tokens([]) == {"prompt": 0, "completion": 0, "total": 0}


def _intento(
    task_id: str,
    repeticion: int,
    passed: bool,
    *,
    estado: str = "ok",
    latencia_ms: float | None = 10.0,
    costo_usd: float | None = 0.0,
    tokens: dict[str, int] | None = None,
) -> dict[str, Any]:
    return {
        "task_id": task_id,
        "repeticion": repeticion,
        "pass": passed,
        "estado": estado,
        "latencia_ms": latencia_ms,
        "costo_usd": costo_usd,
        "tokens": tokens or {"prompt": 2, "completion": 1, "total": 3},
    }


def test_summarize_attempts_calcula_metricas_del_grupo() -> None:
    attempts = [
        _intento("t1", 1, True, latencia_ms=10.0),
        _intento("t1", 2, False, latencia_ms=20.0),
        _intento("t2", 1, True, latencia_ms=None, estado="error_proveedor"),
        _intento("t2", 2, False, latencia_ms=30.0),
    ]
    resumen = summarize_attempts(attempts, n=2, ks=[1, 2])
    assert resumen["n_tareas"] == 2
    assert resumen["n_intentos"] == 4
    # Tarea t1: c=1 de 2; t2: c=1 de 2.
    # pass^1 = (1/2 + 1/2)/2 = 0.5; pass^2 = (C(1,2)+C(1,2))/2 = 0.
    assert resumen["pass_k"]["1"] == pytest.approx(0.5)
    assert resumen["pass_k"]["2"] == pytest.approx(0.0)
    assert resumen["errores"] == {"proveedor": 1, "ejecucion": 0, "total": 1}
    assert resumen["tasa_error"] == pytest.approx(0.25)
    assert resumen["tasa_error_proveedor"] == pytest.approx(0.25)
    # Latencias no nulas: [10, 20, 30] -> p50 = 20, p95 = 30.
    assert resumen["latencia_ms"] == {"p50": 20.0, "p95": 30.0}
    assert resumen["costo_usd"] == pytest.approx(0.0)
    assert resumen["costo_completo"] is True
    assert resumen["tokens"] == {"prompt": 8, "completion": 4, "total": 12}


def test_summarize_attempts_costo_incompleto_es_none() -> None:
    attempts = [_intento("t1", 1, True, costo_usd=0.5), _intento("t1", 2, False, costo_usd=None)]
    resumen = summarize_attempts(attempts, n=2, ks=[1])
    assert resumen["costo_usd"] is None
    assert resumen["costo_completo"] is False


def test_summarize_attempts_sin_datos() -> None:
    resumen = summarize_attempts([], n=2, ks=[1, 2])
    assert resumen["n_tareas"] == 0
    assert resumen["n_intentos"] == 0
    assert resumen["pass_k"] == {"1": None, "2": None}
    assert resumen["tasa_error"] == 0.0
    assert resumen["latencia_ms"] == {"p50": None, "p95": None}
    assert resumen["costo_usd"] is None
    assert resumen["costo_completo"] is False


def test_summarize_attempts_tolera_intentos_faltantes_por_presupuesto() -> None:
    # t1 tiene 2 intentos, t2 solo 1 (corte por presupuesto): para k=2 solo computa t1.
    attempts = [
        _intento("t1", 1, True),
        _intento("t1", 2, True),
        _intento("t2", 1, False),
    ]
    resumen = summarize_attempts(attempts, n=2, ks=[1, 2])
    # k=1: t1 -> 1.0; t2 -> 0.0; media 0.5. k=2: solo t1 -> C(2,2)/C(2,2) = 1.0.
    assert resumen["pass_k"]["1"] == pytest.approx(0.5)
    assert resumen["pass_k"]["2"] == pytest.approx(1.0)
