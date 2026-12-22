"""Tests de métricas puras: pass^k, IC bootstrap/Wilson, percentiles, costo y tokens."""

import time
from typing import Any

import pytest

from eval_lab_es.metrics import (
    BOOTSTRAP_SEED,
    bootstrap_pass_k_ci,
    costos_por_modelo_usage,
    linear_percentile,
    modelos_con_intentos_ok,
    nearest_rank_percentile,
    pass_k_estimator,
    sum_cost,
    sum_tokens,
    sum_usage_list_cost,
    summarize_attempts,
    wilson_interval,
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


def test_pass_k_estimador_acepta_n_variable_y_excluye_tareas_con_n_menor_que_k() -> None:
    # N variable: 1, 2 y 3 intentos por Tarea.
    outcomes = [[True], [True, True], [True, True, False]]
    # k=1: (1/1 + 2/2 + 2/3) / 3 = (1 + 1 + 2/3)/3 = 8/9.
    assert pass_k_estimator(outcomes, 1) == pytest.approx(8 / 9)
    # k=2: se excluye la Tarea de N=1; (1 + C(2,2)/C(3,2)=1/3)/2 = 2/3.
    assert pass_k_estimator(outcomes, 2) == pytest.approx(2 / 3)
    # k=3: solo la Tarea de N=3; C(2,3)=0 -> 0.0.
    assert pass_k_estimator(outcomes, 3) == pytest.approx(0.0)
    # k=4: ninguna Tarea tiene N >= 4 -> None.
    assert pass_k_estimator(outcomes, 4) is None


def test_pass_k_estimador_sin_tareas_elegibles_es_none_y_k_invalido_falla() -> None:
    assert pass_k_estimator([], 1) is None
    assert pass_k_estimator([[True, True]], 3) is None
    assert pass_k_estimator([[], [True]], 1) == pytest.approx(1.0)
    with pytest.raises(ValueError, match="k debe ser"):
        pass_k_estimator([[True, True]], 0)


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


@pytest.mark.parametrize(
    ("valores", "percentil", "esperado"),
    [
        ([1.0, 2.0, 3.0, 4.0], 0, 1.0),
        ([1.0, 2.0, 3.0, 4.0], 25, 1.75),
        ([1.0, 2.0, 3.0, 4.0], 50, 2.5),
        ([1.0, 2.0, 3.0, 4.0], 75, 3.25),
        ([1.0, 2.0, 3.0, 4.0], 100, 4.0),
        ([1.0, 2.0, 3.0, 4.0], 2.5, 1.075),
        ([1.0, 2.0, 3.0, 4.0], 97.5, 3.925),
        ([4.0, 1.0, 3.0, 2.0], 50, 2.5),
        ([7.5], 97.5, 7.5),
        ([10.0, 20.0], 2.5, 10.25),
    ],
)
def test_percentil_con_interpolacion_lineal(valores: list[float], percentil: float, esperado: float) -> None:
    assert linear_percentile(valores, percentil) == pytest.approx(esperado)


def test_percentil_lineal_sin_datos_o_rango_invalido() -> None:
    assert linear_percentile([], 50) is None
    with pytest.raises(ValueError, match="percentile"):
        linear_percentile([1.0], 101)


def test_wilson_interval_valores_conocidos() -> None:
    # 5 aciertos de 10: IC 95 % de Wilson clásico [0.236593, 0.763407].
    assert wilson_interval(5, 10) == pytest.approx([0.2365930905, 0.7634069095], abs=1e-9)
    # 0 de 10: [0, 0.2775328].
    assert wilson_interval(0, 10) == pytest.approx([0.0, 0.2775327999], abs=1e-9)
    # 10 de 10: [0.7224672, 1].
    assert wilson_interval(10, 10) == pytest.approx([0.7224672001, 1.0], abs=1e-9)
    # 3 de 6: [0.1876163, 0.8123837].
    assert wilson_interval(3, 6) == pytest.approx([0.1876163065, 0.8123836935], abs=1e-9)


def test_wilson_interval_sin_intentos_es_none_y_rechaza_invalidos() -> None:
    assert wilson_interval(0, 0) is None
    with pytest.raises(ValueError, match="entre 0 y n"):
        wilson_interval(3, 2)
    with pytest.raises(ValueError, match="entre 0 y n"):
        wilson_interval(-1, 2)
    with pytest.raises(ValueError, match="n debe"):
        wilson_interval(0, -1)
    with pytest.raises(ValueError, match="enteros"):
        wilson_interval(True, 2)  # type: ignore[arg-type]


def test_bootstrap_estratificado_por_categoria_conserva_estratos() -> None:
    # Categoría A: 2 Tareas siempre aciertan (score 1.0); B: 2 Tareas siempre fallan (score 0.0).
    # Al remuestrear dentro de cada categoría, toda réplica tiene 2 Tareas de A y 2 de B => media 0.5 exacta.
    outcomes = {
        "A": [[True, True], [True, True]],
        "B": [[False, False], [False, False]],
    }
    assert bootstrap_pass_k_ci(outcomes, 1, replicas=500, seed=7) == [0.5, 0.5]
    # Lo mismo para k=2: A tiene score 1, B score 0 => 0.5 fijo.
    assert bootstrap_pass_k_ci(outcomes, 2, replicas=500, seed=7) == [0.5, 0.5]


def test_bootstrap_reproducible_y_sensible_a_la_semilla() -> None:
    outcomes = {
        "cat-a": [
            [True, True, True],
            [True, True, False],
            [True, False, False],
            [False, False, False],
            [True, False, True],
        ],
        "cat-b": [
            [True, False, False],
            [False, False, False],
            [True, True, False],
            [False, False, False],
        ],
    }
    primero = bootstrap_pass_k_ci(outcomes, 2, replicas=1500, seed=BOOTSTRAP_SEED)
    segundo = bootstrap_pass_k_ci(outcomes, 2, replicas=1500, seed=BOOTSTRAP_SEED)
    otro = bootstrap_pass_k_ci(outcomes, 2, replicas=1500, seed=BOOTSTRAP_SEED + 1)
    assert primero is not None and segundo is not None and otro is not None
    assert primero == segundo
    assert otro != primero
    assert 0.0 <= primero[0] <= primero[1] <= 1.0
    assert primero[0] < primero[1]


def test_bootstrap_sin_datos_o_replicas_insuficientes_es_none() -> None:
    assert bootstrap_pass_k_ci({}, 1) is None
    assert bootstrap_pass_k_ci({"a": []}, 1) is None
    # N=1 en todas las Tareas: no hay Tareas elegibles para k=2.
    assert bootstrap_pass_k_ci({"a": [[True], [False]]}, 2) is None
    assert bootstrap_pass_k_ci({"a": [[True], [False]]}, 1, replicas=1) is None
    assert bootstrap_pass_k_ci({"a": [[True], [False]]}, 1, replicas=0) is None
    with pytest.raises(ValueError, match="k debe"):
        bootstrap_pass_k_ci({"a": [[True]]}, 0)


def test_bootstrap_ignora_tareas_con_menos_de_k_intentos() -> None:
    # Tareas con N=2 [T,T] (score 1), N=2 [F,F] (score 0) y N=1 [T] (inelegible para k=2).
    outcomes = {"a": [[True, True], [False, False], [True]]}
    intervalo = bootstrap_pass_k_ci(outcomes, 2, replicas=300, seed=11)
    # Las Tareas elegibles tienen scores 1 y 0: el promedio de cada réplica es 0, 0.5 o 1.
    assert intervalo is not None
    assert 0.0 <= intervalo[0] <= intervalo[1] <= 1.0
    assert intervalo[1] <= 1.0


def test_bootstrap_10000_replicas_120_tareas_es_rapido() -> None:
    outcomes = {f"cat-{c}": [[bool((t + r + c) % 3 == 0) for r in range(3)] for t in range(24)] for c in range(5)}
    inicio = time.perf_counter()
    intervalo = bootstrap_pass_k_ci(outcomes, 2, replicas=10_000, seed=BOOTSTRAP_SEED)
    transcurrido = time.perf_counter() - inicio
    assert intervalo is not None
    assert 0.0 <= intervalo[0] <= intervalo[1] <= 1.0
    assert transcurrido < 5.0


def test_sum_cost_solo_suma_si_esta_completo() -> None:
    assert sum_cost([1.5, 2.5]) == pytest.approx(4.0)
    assert sum_cost([0.0, 0.0]) == pytest.approx(0.0)
    assert sum_cost([1.0, None]) is None
    assert sum_cost([]) is None


def test_sum_usage_list_cost_y_por_modelo() -> None:
    usage = {
        "modelo-a": {"list_cost_usd": 0.25, "tokens": {"prompt": 1, "completion": 1, "total": 2}},
        "modelo-b": {"list_cost_usd": 0.5},
    }
    assert sum_usage_list_cost(usage) == pytest.approx(0.75)
    assert sum_usage_list_cost({"a": {"list_cost_usd": 0}}) == 0.0
    # Vacío, faltante, None, booleano o negativo: no hay costo real completo.
    assert sum_usage_list_cost({}) is None
    assert sum_usage_list_cost({"a": {"list_cost_usd": None}}) is None
    assert sum_usage_list_cost({"a": {"list_cost_usd": 0.1}, "b": {"list_cost_usd": None}}) is None
    assert sum_usage_list_cost({"a": {"list_cost_usd": True}}) is None
    assert sum_usage_list_cost({"a": {"list_cost_usd": -1.0}}) is None
    assert sum_usage_list_cost({"a": {}}) is None
    # Con modelos esperados, el usage debe cubrirlos a todos.
    assert sum_usage_list_cost(usage, ["modelo-a", "modelo-b"]) == pytest.approx(0.75)
    assert sum_usage_list_cost(usage, ["modelo-a", "modelo-c"]) is None
    assert modelos_con_intentos_ok(
        [
            {"modelo": "modelo-a", "estado": "ok"},
            {"modelo": "modelo-b", "estado": "error_proveedor"},
            {"modelo": "modelo-c", "estado": "ok"},
        ],
        ["modelo-a", "modelo-b", "modelo-c"],
    ) == ["modelo-a", "modelo-c"]
    assert costos_por_modelo_usage(usage, ["modelo-a", "modelo-b", "modelo-c"]) == {
        "modelo-a": 0.25,
        "modelo-b": 0.5,
        "modelo-c": None,
    }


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
    assert resumen["n_tareas_ok"] == 2
    assert resumen["n_intentos"] == 4
    assert resumen["n_intentos_ok"] == 3
    # El error_proveedor de t2 rep1 se excluye del pass^k:
    # t1 ok [True, False] (1/2); t2 ok [False] (0/1).
    # pass^1 = (1/2 + 0)/2 = 0.25; pass^2 = solo t1 C(1,2)/C(2,2)=0.
    assert resumen["pass_k"]["1"] == pytest.approx(0.25)
    assert resumen["pass_k"]["2"] == pytest.approx(0.0)
    assert resumen["errores"] == {"proveedor": 1, "ejecucion": 0, "total": 1}
    assert resumen["tasa_error"] == pytest.approx(0.25)
    assert resumen["tasa_error_proveedor"] == pytest.approx(0.25)
    # Latencias no nulas: [10, 20, 30] -> p50 = 20, p95 = 30.
    assert resumen["latencia_ms"] == {"p50": 20.0, "p95": 30.0}
    assert resumen["costo_usd"] == pytest.approx(0.0)
    assert resumen["costo_completo"] is True
    assert resumen["costo_no_disponible"] is False
    assert resumen["tokens"] == {"prompt": 8, "completion": 4, "total": 12}
    # IC 95 % por k: bootstrap + Wilson solo para k=1 sobre los 3 intentos ok.
    assert set(resumen["ic95"]) == {"1", "2"}
    assert resumen["ic95"]["1"]["wilson_k1"] == pytest.approx([0.0614919447, 0.7923403992], abs=1e-9)
    assert resumen["ic95"]["1"]["bootstrap"] is not None
    assert resumen["ic95"]["2"]["bootstrap"] is not None
    assert resumen["ic95"]["2"]["wilson_k1"] is None


def test_summarize_attempts_errores_no_cuentan_como_fallas_del_modelo() -> None:
    # Tarea A: 3 ok pass (N_ok=3, c=3).
    # Tarea B: 1 ok pass + 1 ok fail + 1 error_proveedor (N total=3, N_ok=2, c=1).
    # Tarea C (solo para k=3): 1 ok pass + 1 ok fail + 1 error_ejecucion -> N_ok=2 < 3.
    attempts = [
        _intento("A", 1, True),
        _intento("A", 2, True),
        _intento("A", 3, True),
        _intento("B", 1, True),
        _intento("B", 2, False),
        _intento("B", 3, False, estado="error_proveedor"),
        _intento("C", 1, True),
        _intento("C", 2, False),
        _intento("C", 3, False, estado="error_ejecucion"),
    ]
    resumen = summarize_attempts(attempts, n=3, ks=[1, 2, 3], bootstrap_replicas=500, bootstrap_seed=11)
    assert resumen["n_tareas"] == 3
    assert resumen["n_tareas_ok"] == 3
    assert resumen["n_intentos"] == 9
    assert resumen["n_intentos_ok"] == 7
    assert resumen["errores"] == {"proveedor": 1, "ejecucion": 1, "total": 2}
    assert resumen["tasa_error"] == pytest.approx(2 / 9)
    assert resumen["tasa_error_proveedor"] == pytest.approx(1 / 9)
    # pass^1 = (3/3 + 1/2 + 1/2) / 3 = 2/3.
    assert resumen["pass_k"]["1"] == pytest.approx(2 / 3)
    # pass^2 = (C(3,2)/C(3,2)=1 + C(1,2)/C(2,2)=0 + C(1,2)/C(2,2)=0) / 3 = 1/3.
    assert resumen["pass_k"]["2"] == pytest.approx(1 / 3)
    # pass^3: B y C tienen N_ok=2 < 3, se excluyen; solo A -> 1.0.
    assert resumen["pass_k"]["3"] == pytest.approx(1.0)
    # Wilson k=1 sobre Intentos ok: 5 aciertos (3 en A + 1 en B + 1 en C) de 7 ok.
    assert resumen["ic95"]["1"]["wilson_k1"] is not None
    assert resumen["ic95"]["2"]["wilson_k1"] is None
    assert resumen["ic95"]["3"]["wilson_k1"] is None

    # Golden del ejemplo pedido sin la Tarea C: A 3/3 ok; B 1/2 ok + 1 error_proveedor.
    solo_ab = [intento for intento in attempts if intento["task_id"] != "C"]
    resumen_ab = summarize_attempts(solo_ab, n=3, ks=[1, 2, 3], bootstrap_replicas=500, bootstrap_seed=11)
    assert resumen_ab["n_intentos"] == 6
    assert resumen_ab["n_intentos_ok"] == 5
    assert resumen_ab["pass_k"]["1"] == pytest.approx(0.75)
    assert resumen_ab["pass_k"]["2"] == pytest.approx(0.5)
    assert resumen_ab["pass_k"]["3"] == pytest.approx(1.0)  # B excluida (N_ok=2 < 3)
    assert resumen_ab["tasa_error_proveedor"] == pytest.approx(1 / 6)
    assert resumen_ab["errores"] == {"proveedor": 1, "ejecucion": 0, "total": 1}

    # El error de proveedor no cambia pass^k respecto de no tenerlo.
    sin_error = [intento for intento in solo_ab if intento["estado"] == "ok"]
    resumen_sin = summarize_attempts(sin_error, n=2, ks=[1, 2], bootstrap_replicas=500, bootstrap_seed=11)
    assert resumen_sin["pass_k"]["1"] == pytest.approx(resumen_ab["pass_k"]["1"])
    assert resumen_sin["pass_k"]["2"] == pytest.approx(resumen_ab["pass_k"]["2"])


def test_summarize_attempts_todo_error_no_cuenta_como_falla() -> None:
    attempts = [_intento("t1", 1, False, estado="error_proveedor"), _intento("t2", 1, False, estado="error_ejecucion")]
    resumen = summarize_attempts(attempts, n=1, ks=[1], bootstrap_replicas=100)
    assert resumen["n_tareas"] == 2
    assert resumen["n_tareas_ok"] == 0
    assert resumen["n_intentos"] == 2
    assert resumen["n_intentos_ok"] == 0
    assert resumen["pass_k"] == {"1": None}
    assert resumen["ic95"]["1"] == {"bootstrap": None, "wilson_k1": None}
    assert resumen["errores"] == {"proveedor": 1, "ejecucion": 1, "total": 2}
    assert resumen["tasa_error"] == pytest.approx(1.0)
    assert resumen["tasa_error_proveedor"] == pytest.approx(0.5)


def test_summarize_attempts_valores_dorados_y_estadistica() -> None:
    # 5 Tareas con N=2; aciertos por Tarea: 0/2, 1/2, 2/2, 1/2, 1/2.
    # Total de aciertos = 5 de 10 intentos.
    # pass^1 = (0 + 0.5 + 1 + 0.5 + 0.5) / 5 = 0.5
    # pass^2 = (0 + 0 + 1 + 0 + 0) / 5 = 0.2
    exitos: list[list[bool]] = [
        [False, False],
        [True, False],
        [True, True],
        [True, False],
        [True, False],
    ]
    attempts = [
        _intento(f"t{indice}", rep, passed, estado="ok", latencia_ms=10.0 * indice + rep)
        for indice, fila in enumerate(exitos, start=1)
        for rep, passed in enumerate(fila, start=1)
    ]
    resumen = summarize_attempts(attempts, n=2, ks=[1, 2], bootstrap_replicas=2000, bootstrap_seed=BOOTSTRAP_SEED)
    assert resumen["n_tareas"] == 5
    assert resumen["n_intentos"] == 10
    assert resumen["pass_k"]["1"] == pytest.approx(0.5)
    assert resumen["pass_k"]["2"] == pytest.approx(0.2)
    # Wilson sobre 5 aciertos de 10 intentos (valor clásico [0.236593, 0.763407]).
    assert resumen["ic95"]["1"]["wilson_k1"] == pytest.approx([0.2365930905, 0.7634069095], abs=1e-9)
    assert resumen["ic95"]["2"]["wilson_k1"] is None
    bootstrap_1 = resumen["ic95"]["1"]["bootstrap"]
    bootstrap_2 = resumen["ic95"]["2"]["bootstrap"]
    assert bootstrap_1 is not None and bootstrap_2 is not None
    assert len(bootstrap_1) == 2 and len(bootstrap_2) == 2
    assert 0.0 <= bootstrap_1[0] <= bootstrap_1[1] <= 1.0
    assert 0.0 <= bootstrap_2[0] <= bootstrap_2[1] <= 1.0
    # La misma semilla produce el mismo IC.
    repetido = summarize_attempts(attempts, n=2, ks=[1, 2], bootstrap_replicas=2000, bootstrap_seed=BOOTSTRAP_SEED)
    assert repetido["ic95"] == resumen["ic95"]
    # Latencias: [11, 12, 21, 22, 31, 32, 41, 42, 51, 52] -> p50=31? nearest-rank:
    # rango = ceil(0.50*10)=5 -> 5to = 31; p95: ceil(9.5)=10 -> 52.
    assert resumen["latencia_ms"] == {"p50": 31.0, "p95": 52.0}


def test_summarize_attempts_costo_incompleto_es_none() -> None:
    attempts = [_intento("t1", 1, True, costo_usd=0.5), _intento("t1", 2, False, costo_usd=None)]
    resumen = summarize_attempts(attempts, n=2, ks=[1], bootstrap_replicas=100)
    assert resumen["costo_usd"] is None
    assert resumen["costo_completo"] is False
    assert resumen["costo_no_disponible"] is True


def test_summarize_attempts_sin_datos() -> None:
    resumen = summarize_attempts([], n=2, ks=[1, 2])
    assert resumen["n_tareas"] == 0
    assert resumen["n_tareas_ok"] == 0
    assert resumen["n_intentos"] == 0
    assert resumen["n_intentos_ok"] == 0
    assert resumen["pass_k"] == {"1": None, "2": None}
    assert resumen["ic95"] == {
        "1": {"bootstrap": None, "wilson_k1": None},
        "2": {"bootstrap": None, "wilson_k1": None},
    }
    assert resumen["tasa_error"] == 0.0
    assert resumen["latencia_ms"] == {"p50": None, "p95": None}
    assert resumen["costo_usd"] is None
    assert resumen["costo_completo"] is False
    assert resumen["costo_no_disponible"] is True
    assert "costo_juez_usd" not in resumen
    assert "tokens_juez" not in resumen


def test_summarize_attempts_contabiliza_juez_aparte() -> None:
    attempts = [
        {
            **_intento("t1", 1, True, costo_usd=0.25, tokens={"prompt": 10, "completion": 5, "total": 15}),
            "juez": {
                "modelo": "juez-a",
                "pass": True,
                "cache_hit": False,
                "tokens": {"prompt": 100, "completion": 20, "total": 120},
                "costo_usd": 0.01,
            },
        },
        {
            **_intento("t1", 2, True, costo_usd=0.25, tokens={"prompt": 10, "completion": 5, "total": 15}),
            "juez": {
                "modelo": "juez-a",
                "pass": True,
                "cache_hit": True,
                "tokens": {"prompt": 0, "completion": 0, "total": 0},
                "costo_usd": 0.0,
            },
        },
    ]
    resumen = summarize_attempts(attempts, n=2, ks=[1], bootstrap_replicas=100)
    # Los tokens/costo del modelo no incluyen al Juez.
    assert resumen["tokens"] == {"prompt": 20, "completion": 10, "total": 30}
    assert resumen["costo_usd"] == pytest.approx(0.5)
    # El Juez se contabiliza aparte.
    assert resumen["tokens_juez"] == {"prompt": 100, "completion": 20, "total": 120}
    assert resumen["costo_juez_usd"] == pytest.approx(0.01)


def test_summarize_attempts_juez_con_costo_incompleto_es_none() -> None:
    attempts = [
        {
            **_intento("t1", 1, True, costo_usd=0.0),
            "juez": {"modelo": "juez-a", "pass": True, "cache_hit": False, "tokens": {}, "costo_usd": None},
        }
    ]
    resumen = summarize_attempts(attempts, n=1, ks=[1], bootstrap_replicas=100)
    assert resumen["costo_juez_usd"] is None
    assert resumen["tokens_juez"] == {"prompt": 0, "completion": 0, "total": 0}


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
