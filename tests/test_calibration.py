"""Tests de calibración humana del Juez: hoja ciega, κ, bootstrap, CLI y reporte.

Todas las etiquetas humanas de estas pruebas son fixtures sintéticos creados en
``tmp_path``; no son etiquetas humanas reales ni se publican.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pytest

from eval_lab_es.calibration import (
    analizar_calibracion,
    bootstrap_kappa_ci,
    cohen_kappa,
    generar_hoja_calibracion,
    matriz_confusion,
)
from eval_lab_es.cli import main
from eval_lab_es.dataset import load_tasks
from eval_lab_es.judge import FakeJudge
from eval_lab_es.providers.fake import FakeProvider
from eval_lab_es.runner import run_corrida

# --- Helpers de fixtures sintéticos -----------------------------------------


def _tarea_rag(
    task_id: str,
    *,
    etiquetas: list[str] | None = None,
    esperado: str = "responder",
) -> dict[str, Any]:
    if esperado == "responder":
        verificador: dict[str, Any] = {
            "tipo": "rag_insuficiencia",
            "esperado": "responder",
            "evidencia_requerida": ["P1"],
            "claves_respuesta": ["París"],
            "claves_faltante": [],
            "claves_prohibidas": [],
            "usar_juez": True,
        }
        pasajes = [{"id": "P1", "texto": "París es la capital de Francia y sede de su gobierno."}]
        enunciado = f"¿Cuál es la capital de Francia según los pasajes? ({task_id})"
    else:
        verificador = {
            "tipo": "rag_insuficiencia",
            "esperado": "abstenerse",
            "evidencia_requerida": [],
            "claves_respuesta": [],
            "claves_faltante": ["domingo"],
            "claves_prohibidas": ["abre los domingos de 09:00 a 13:00"],
            "usar_juez": True,
        }
        pasajes = [{"id": "P1", "texto": "La biblioteca abre de lunes a viernes de 09:00 a 18:00."}]
        enunciado = f"¿Abre la biblioteca los domingos según los pasajes? ({task_id})"
    return {
        "schema_version": 1,
        "id": task_id,
        "categoria": "rag_insuficiencia",
        "origen": "nueva",
        "origen_detalle": None,
        "enunciado": enunciado,
        "etiquetas": etiquetas if etiquetas is not None else ["rag", "suficiente", "prueba"],
        "setup": {"pasajes": pasajes},
        "verificador": verificador,
    }


def _intento(
    task_id: str,
    modelo: str = "modelo-alfa",
    categoria: str = "rag_insuficiencia",
    repeticion: int = 1,
    *,
    juez_pass: bool | None = True,
    juez_motivo: str = "motivo-juez-secreto",
    juez_evidencia: str = "evidencia-juez-secreta",
    pass_deterministico: bool | None = True,
    respuesta: str = "La capital de Francia es París [P1].",
    juez_presente: bool = True,
    juez_error: dict[str, str] | None = None,
    error: dict[str, str] | None = None,
    estado: str = "ok",
    origen: str = "nueva",
) -> dict[str, Any]:
    juez: dict[str, Any] | None = None
    if juez_presente:
        juez = {
            "modelo": "glm-5.4",
            "pass": juez_pass,
            "motivo": juez_motivo,
            "evidencia": juez_evidencia,
            "rubrica_version": "rag-v1",
            "cache_hit": False,
            "tokens": {"prompt": 0, "completion": 0, "total": 0},
            "costo_usd": 0.0,
            "provider_usage": None,
        }
        if juez_error is not None:
            juez["error"] = dict(juez_error)
    return {
        "run_id": "run-cal-test",
        "task_id": task_id,
        "categoria": categoria,
        "origen": origen,
        "modelo": modelo,
        "proveedor": "fake",
        "repeticion": repeticion,
        "semilla": 42,
        "estado": estado,
        "error": error,
        "pass": pass_deterministico,
        "verificador": {"pass": pass_deterministico, "motivos": [], "detalle": {}},
        "juez": juez,
        "respuesta_final": respuesta,
        "tool_calls": [],
        "pasos": 1,
        "tokens": {"prompt": 10, "completion": 4, "total": 14},
        "costo_usd": 0.0,
        "latencia_ms": 1.0,
        "provider_usage": [],
        "trace_id": f"run-cal-test:{modelo}:{task_id}:{repeticion}",
    }


def _escribir_run_dir(
    run_dir: Path,
    attempts: list[dict[str, Any]],
    run_data: dict[str, Any] | None = None,
) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "attempts.jsonl").write_text(
        "".join(json.dumps(attempt, ensure_ascii=False) + "\n" for attempt in attempts),
        encoding="utf-8",
        newline="\n",
    )
    datos: dict[str, Any] = {
        "run_id": "run-cal-test",
        "modelos": ["modelo-alfa"],
        "n": 1,
        "k": [1],
        "provider": "fake",
        "dataset": {},
    }
    if run_data:
        datos.update(run_data)
    (run_dir / "run.json").write_text(
        json.dumps(datos, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return run_dir


def _escribir_dataset(path: Path, tareas: list[dict[str, Any]]) -> Path:
    path.write_text(
        "".join(json.dumps(tarea, ensure_ascii=False) + "\n" for tarea in tareas),
        encoding="utf-8",
        newline="\n",
    )
    return path


def _leer_csv(ruta: Path) -> tuple[list[str], list[dict[str, str]]]:
    with ruta.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames is not None
        filas = [dict(fila) for fila in reader]
        return list(reader.fieldnames), filas


def _leer_json(ruta: Path) -> Any:
    return json.loads(ruta.read_text(encoding="utf-8"))


# --- κ de Cohen y matriz de confusión ---------------------------------------


def test_kappa_tabla_2x2_calculada_a_mano() -> None:
    # VP=6, VN=2, FP=1, FN=1:
    # po = 8/10 = 0.8; marginales 7/10 y 7/10 -> pe = 0.49 + 0.09 = 0.58.
    # kappa = (0.8 - 0.58) / (1 - 0.58) = 0.22 / 0.42 = 11/21.
    juez = [True] * 6 + [False] * 2 + [True, False]
    humano = [True] * 6 + [False] * 2 + [False, True]
    assert matriz_confusion(juez, humano) == {"vp": 6, "vn": 2, "fp": 1, "fn": 1}
    assert cohen_kappa(juez, humano) == pytest.approx(11 / 21)


def test_kappa_acuerdo_perfecto_es_1() -> None:
    etiquetas = [True, True, False, False, True]
    assert cohen_kappa(etiquetas, list(etiquetas)) == 1.0
    assert cohen_kappa([True, True], [True, True]) == 1.0
    assert cohen_kappa([False, False], [False, False]) == 1.0


def test_kappa_caso_de_azar_es_0() -> None:
    # Una celda por cuadrante: po = 0.5; pe = 0.25 + 0.25 = 0.5 -> kappa = 0.
    juez = [True, True, False, False]
    humano = [True, False, True, False]
    assert cohen_kappa(juez, humano) == pytest.approx(0.0)


def test_kappa_rechaza_longitudes_invalidas() -> None:
    with pytest.raises(ValueError, match="misma longitud"):
        cohen_kappa([True], [True, False])
    with pytest.raises(ValueError, match="al menos un par"):
        cohen_kappa([], [])


def test_bootstrap_kappa_es_determinista_y_acotado() -> None:
    juez = [True] * 6 + [False] * 2 + [True, False]
    humano = [True] * 6 + [False] * 2 + [False, True]
    primero = bootstrap_kappa_ci(juez, humano, replicas=400, seed=7)
    segundo = bootstrap_kappa_ci(juez, humano, replicas=400, seed=7)
    assert primero == segundo
    assert primero is not None
    assert -1.0 <= primero[0] <= primero[1] <= 1.0
    # Con acuerdo perfecto todas las réplicas dan κ=1.
    assert bootstrap_kappa_ci([True, False, True], [True, False, True], replicas=50, seed=1) == [1.0, 1.0]


# --- Hoja de calibración ciega ----------------------------------------------


def test_hoja_calibracion_columnas_ciegas_clave_y_metadata(tmp_path: Path) -> None:
    run_dir = _escribir_run_dir(
        tmp_path / "run",
        [
            _intento("rag-cal-01", "modelo-alfa", repeticion=1),
            _intento("rag-cal-01", "modelo-beta", repeticion=1),
            _intento("rag-cal-02", "modelo-alfa", repeticion=1, juez_pass=False),
            _intento("rag-cal-02", "modelo-beta", repeticion=1, juez_pass=False),
            _intento(
                "tt-inexistente",
                "modelo-alfa",
                categoria="tool_calling",
                repeticion=2,
                respuesta="Respuesta de categoría sin Tarea en el dataset.",
                origen="nueva",
            ),
            # No elegibles: sin Juez, Juez con error, pass None, intento con error.
            _intento("rag-cal-01", "modelo-alfa", repeticion=2, juez_presente=False),
            _intento(
                "rag-cal-01",
                "modelo-alfa",
                repeticion=3,
                juez_pass=None,
                juez_error={"codigo": "sin_guion", "mensaje": "sin guion"},
            ),
            _intento("rag-cal-01", "modelo-alfa", repeticion=4, juez_pass=None),
            _intento(
                "rag-cal-01",
                "modelo-alfa",
                repeticion=5,
                estado="error_proveedor",
                error={"codigo": "servidor", "mensaje": "caída"},
            ),
        ],
    )
    dataset = _escribir_dataset(
        tmp_path / "banco.jsonl",
        [
            _tarea_rag("rag-cal-01", esperado="responder"),
            _tarea_rag("rag-cal-02", esperado="abstenerse", etiquetas=["rag", "insuficiente"]),
        ],
    )
    out = tmp_path / "calibracion"

    metadata = generar_hoja_calibracion(run_dir, out, dataset_path=dataset, n=60, seed=42)

    for nombre in (
        "hoja-calibracion.csv",
        "rubrica.md",
        "instructivo.md",
        "clave.json",
        "metadata.json",
    ):
        assert (out / nombre).is_file(), nombre

    columnas, filas = _leer_csv(out / "hoja-calibracion.csv")
    assert columnas == ["id_ciego", "tarea_id", "categoria", "enunciado", "contexto", "respuesta"]
    assert len(filas) == 5
    assert [fila["id_ciego"] for fila in filas] == [f"C-{numero:03d}" for numero in range(1, 6)]
    assert all(set(fila) == set(columnas) for fila in filas)

    texto_hoja = (out / "hoja-calibracion.csv").read_text(encoding="utf-8")
    for prohibido in ("modelo-alfa", "modelo-beta", "motivo-juez-secreto", "evidencia-juez-secreta"):
        assert prohibido not in texto_hoja
    assert "juez" not in columnas
    assert "modelo" not in columnas

    fila_responder = next(fila for fila in filas if fila["tarea_id"] == "rag-cal-01")
    assert fila_responder["categoria"] == "rag_insuficiencia"
    assert "capital de Francia" in fila_responder["enunciado"]
    assert fila_responder["respuesta"] == "La capital de Francia es París [P1]."
    contexto = fila_responder["contexto"]
    assert "[P1]" in contexto
    assert "París es la capital de Francia" in contexto
    assert "Resultado esperado: responder" in contexto
    assert "Evidencia requerida" in contexto and "P1" in contexto
    assert "Claves de contenido mínimo" in contexto and "París" in contexto
    assert "Etiquetas" in contexto and "suficiente" in contexto

    fila_abstener = next(fila for fila in filas if fila["tarea_id"] == "rag-cal-02")
    contexto_abstener = fila_abstener["contexto"]
    assert "Resultado esperado: abstenerse" in contexto_abstener
    assert "domingo" in contexto_abstener
    assert "abre los domingos de 09:00 a 13:00" in contexto_abstener
    assert "insuficiente" in contexto_abstener

    fila_sin_tarea = next(fila for fila in filas if fila["tarea_id"] == "tt-inexistente")
    assert fila_sin_tarea["categoria"] == "tool_calling"
    assert "tool_calling" in fila_sin_tarea["contexto"]
    assert "Tarea no encontrada" in fila_sin_tarea["contexto"]
    assert "no disponible" in fila_sin_tarea["enunciado"].lower()

    clave = _leer_json(out / "clave.json")
    assert set(clave) == {fila["id_ciego"] for fila in filas}
    for entrada in clave.values():
        assert set(entrada) == {
            "task_id",
            "modelo",
            "repeticion",
            "juez",
            "pass_deterministico",
            "categoria",
        }
        assert set(entrada["juez"]) == {"pass", "motivo", "evidencia"}
        assert isinstance(entrada["juez"]["pass"], bool)
    entrada_alfa = next(
        entrada
        for entrada in clave.values()
        if entrada["task_id"] == "rag-cal-01" and entrada["modelo"] == "modelo-alfa" and entrada["repeticion"] == 1
    )
    assert entrada_alfa["juez"] == {
        "pass": True,
        "motivo": "motivo-juez-secreto",
        "evidencia": "evidencia-juez-secreta",
    }
    assert entrada_alfa["pass_deterministico"] is True
    assert entrada_alfa["categoria"] == "rag_insuficiencia"
    assert {entrada["modelo"] for entrada in clave.values()} == {"modelo-alfa", "modelo-beta"}
    entrada_abstener = next(entrada for entrada in clave.values() if entrada["task_id"] == "rag-cal-02")
    assert entrada_abstener["juez"]["pass"] is False

    assert metadata == _leer_json(out / "metadata.json")
    assert metadata["run_id"] == "run-cal-test"
    assert metadata["n"] == 5
    assert metadata["n_objetivo"] == 60
    assert metadata["seed"] == 42
    assert metadata["elegibles"] == 5
    assert metadata["por_modelo"] == {"modelo-alfa": 3, "modelo-beta": 2}
    assert metadata["por_categoria"] == {"rag_insuficiencia": 4, "tool_calling": 1}
    assert metadata["suficiente_para_informe"] is False
    assert metadata["minimo_para_informe"] == 40
    assert metadata["dataset_contexto"]["encontrado"] is True
    assert metadata["dataset_contexto"]["tareas"] == 2

    rubrica = (out / "rubrica.md").read_text(encoding="utf-8").lower()
    for termino in ("fidelidad", "cita", "abstención", "no inventar", "pass", "fail", "ejemplo"):
        assert termino in rubrica
    instructivo = (out / "instructivo.md").read_text(encoding="utf-8")
    for termino in ("45", "clave.json", "id_ciego,etiqueta_humana,nota", "pass", "fail", "cieg"):
        assert termino in instructivo


def test_hoja_calibracion_reproducible_y_cap_por_n(tmp_path: Path) -> None:
    attempts = [
        _intento(f"rag-rep-{numero:03d}", modelo="modelo-alfa" if numero % 2 else "modelo-beta", repeticion=1)
        for numero in range(1, 31)
    ]
    run_dir = _escribir_run_dir(tmp_path / "run", attempts)

    out_a = tmp_path / "a"
    out_b = tmp_path / "b"
    out_c = tmp_path / "c"
    meta_a = generar_hoja_calibracion(run_dir, out_a, n=10, seed=11)
    meta_b = generar_hoja_calibracion(run_dir, out_b, n=10, seed=11)
    meta_c = generar_hoja_calibracion(run_dir, out_c, n=10, seed=12)
    assert meta_a == meta_b
    assert meta_a["seed"] == 11
    assert meta_c["seed"] == 12
    for nombre in ("hoja-calibracion.csv", "clave.json", "metadata.json", "rubrica.md", "instructivo.md"):
        assert (out_a / nombre).read_bytes() == (out_b / nombre).read_bytes()
    # Con 30 elegibles y muestras de 10, semillas distintas eligen otra muestra.
    assert (out_a / "clave.json").read_bytes() != (out_c / "clave.json").read_bytes()
    assert meta_a["n"] == 10
    assert meta_a["elegibles"] == 30
    assert meta_a["suficiente_para_informe"] is False

    out_todos = tmp_path / "todos"
    meta_todos = generar_hoja_calibracion(run_dir, out_todos, n=60, seed=11)
    assert meta_todos["n"] == 30
    assert meta_todos["elegibles"] == 30
    assert meta_todos["suficiente_para_informe"] is False
    assert len(_leer_csv(out_todos / "hoja-calibracion.csv")[1]) == 30

    # Con 50 elegibles y objetivo 40, la muestra es 40 y alcanza el mínimo del informe.
    run_cuarenta = _escribir_run_dir(
        tmp_path / "run-cuarenta",
        [_intento(f"rag-cap-{numero:03d}", modelo="modelo-alfa") for numero in range(1, 51)],
    )
    out_cuarenta = tmp_path / "cuarenta"
    meta_cuarenta = generar_hoja_calibracion(run_cuarenta, out_cuarenta, n=40, seed=3)
    assert meta_cuarenta["n"] == 40
    assert meta_cuarenta["elegibles"] == 50
    assert meta_cuarenta["suficiente_para_informe"] is True
    assert len(_leer_csv(out_cuarenta / "hoja-calibracion.csv")[1]) == 40

    with pytest.raises(ValueError, match="n debe ser"):
        generar_hoja_calibracion(run_dir, tmp_path / "invalido", n=0, seed=1)


def test_hoja_calibracion_estratifica_por_modelo_y_categoria(tmp_path: Path) -> None:
    tamanos = {
        ("modelo-alfa", "rag_insuficiencia"): 30,
        ("modelo-alfa", "tool_calling"): 10,
        ("modelo-beta", "rag_insuficiencia"): 50,
        ("modelo-beta", "tool_calling"): 10,
    }
    attempts: list[dict[str, Any]] = []
    for indice, ((modelo, categoria), cantidad) in enumerate(tamanos.items()):
        for numero in range(cantidad):
            attempts.append(
                _intento(
                    f"tarea-{indice}-{numero:03d}",
                    modelo=modelo,
                    categoria=categoria,
                    repeticion=1,
                )
            )
    run_dir = _escribir_run_dir(tmp_path / "run", attempts)
    out = tmp_path / "estratificado"

    metadata = generar_hoja_calibracion(run_dir, out, n=20, seed=7)

    assert metadata["n"] == 20
    assert metadata["elegibles"] == 100
    assert metadata["por_modelo"] == {"modelo-alfa": 8, "modelo-beta": 12}
    assert metadata["por_categoria"] == {"rag_insuficiencia": 16, "tool_calling": 4}
    clave = _leer_json(out / "clave.json")
    conteos: dict[tuple[str, str], int] = {}
    for entrada in clave.values():
        par = (entrada["modelo"], entrada["categoria"])
        conteos[par] = conteos.get(par, 0) + 1
    # Cuotas proporcionales exactas sobre 100 con objetivo 20: 6, 2, 10, 2.
    assert conteos == {
        ("modelo-alfa", "rag_insuficiencia"): 6,
        ("modelo-alfa", "tool_calling"): 2,
        ("modelo-beta", "rag_insuficiencia"): 10,
        ("modelo-beta", "tool_calling"): 2,
    }
    texto_hoja = (out / "hoja-calibracion.csv").read_text(encoding="utf-8")
    assert "modelo-alfa" not in texto_hoja
    assert "modelo-beta" not in texto_hoja


def test_hoja_calibracion_toma_dataset_de_run_json_y_degrada_sin_dataset(tmp_path: Path) -> None:
    dataset = _escribir_dataset(tmp_path / "banco.jsonl", [_tarea_rag("rag-run-01")])
    run_dir = _escribir_run_dir(
        tmp_path / "run",
        [_intento("rag-run-01", respuesta="París [P1].")],
        run_data={"dataset": {"path": str(dataset)}},
    )
    out_con = tmp_path / "con-dataset"

    metadata = generar_hoja_calibracion(run_dir, out_con, n=10, seed=42)
    filas = _leer_csv(out_con / "hoja-calibracion.csv")[1]
    assert "París es la capital de Francia" in filas[0]["contexto"]
    assert "Resultado esperado: responder" in filas[0]["contexto"]
    assert metadata["dataset_contexto"] == {"encontrado": True, "fuente": "run.json", "tareas": 1}

    run_sin = _escribir_run_dir(
        tmp_path / "run-sin",
        [_intento("rag-run-01", respuesta="París [P1].")],
        run_data={"dataset": {}},
    )
    out_sin = tmp_path / "sin-dataset"
    metadata_sin = generar_hoja_calibracion(run_sin, out_sin, n=10, seed=42)
    filas_sin = _leer_csv(out_sin / "hoja-calibracion.csv")[1]
    assert "rag_insuficiencia" in filas_sin[0]["contexto"]
    assert "no disponible" in filas_sin[0]["contexto"].lower()
    assert metadata_sin["dataset_contexto"]["encontrado"] is False

    with pytest.raises(ValueError, match="No se encontró el dataset"):
        generar_hoja_calibracion(run_dir, tmp_path / "x", dataset_path=tmp_path / "no-existe.jsonl", n=10, seed=42)


# --- Análisis de etiquetas humanas ------------------------------------------


def _clave_entry(
    task_id: str,
    modelo: str = "modelo-alfa",
    repeticion: int = 1,
    *,
    juez_pass: bool = True,
    juez_motivo: str = "motivo-ok",
    juez_evidencia: str = "cita",
    pass_deterministico: bool = True,
    categoria: str = "rag_insuficiencia",
) -> dict[str, Any]:
    return {
        "task_id": task_id,
        "modelo": modelo,
        "repeticion": repeticion,
        "juez": {"pass": juez_pass, "motivo": juez_motivo, "evidencia": juez_evidencia},
        "pass_deterministico": pass_deterministico,
        "categoria": categoria,
    }


def _escribir_clave(ruta: Path, clave: dict[str, Any]) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(clave, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return ruta


def _escribir_hoja_etiquetas(ruta: Path, filas: list[dict[str, str]], *, texto_extra: str = "") -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["id_ciego", "etiqueta_humana", "nota"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(filas)
    if texto_extra:
        with ruta.open("a", encoding="utf-8", newline="") as handle:
            handle.write(texto_extra)
    return ruta


def test_analizar_calibracion_tabla_2x2_a_mano_bootstrap_y_desacuerdos(tmp_path: Path) -> None:
    # Misma tabla que el test de κ: VP=6, VN=2, FP=1, FN=1 -> po=0.8, κ=11/21.
    clave: dict[str, Any] = {
        "C-001": _clave_entry("rag-001", "modelo-alfa", 1),
        "C-002": _clave_entry("rag-002", "modelo-alfa", 1),
        "C-003": _clave_entry("rag-003", "modelo-beta", 1),
        "C-004": _clave_entry("rag-004", "modelo-beta", 1),
        "C-005": _clave_entry("tc-001", "modelo-alfa", 1, categoria="tool_calling"),
        "C-006": _clave_entry("tc-002", "modelo-beta", 1, categoria="tool_calling"),
        "C-007": _clave_entry("rag-005", "modelo-alfa", 1, juez_pass=False),
        "C-008": _clave_entry("rag-006", "modelo-beta", 1, juez_pass=False),
        "C-009": _clave_entry("rag-007", "modelo-alfa", 1, juez_pass=True, juez_motivo="motivo-fp"),
        "C-010": _clave_entry(
            "tc-003",
            "modelo-beta",
            1,
            juez_pass=False,
            juez_motivo="motivo-fn",
            categoria="tool_calling",
        ),
    }
    out = tmp_path / "calibracion"
    _escribir_clave(out / "clave.json", clave)
    hoja = _escribir_hoja_etiquetas(
        out / "hoja-calibracion-respondida.csv",
        [
            {"id_ciego": "C-001", "etiqueta_humana": "pass", "nota": ""},
            {"id_ciego": "C-002", "etiqueta_humana": " TRUE ", "nota": ""},
            {"id_ciego": "C-003", "etiqueta_humana": "Sí", "nota": ""},
            {"id_ciego": "C-004", "etiqueta_humana": "1", "nota": ""},
            {"id_ciego": "C-005", "etiqueta_humana": "pass", "nota": ""},
            {"id_ciego": "C-006", "etiqueta_humana": "pass", "nota": ""},
            {"id_ciego": "C-007", "etiqueta_humana": "fail", "nota": ""},
            {"id_ciego": "C-008", "etiqueta_humana": "False", "nota": ""},
            {"id_ciego": "C-009", "etiqueta_humana": "No", "nota": "el Juez aprobó una respuesta sin cita"},
            {"id_ciego": "C-010", "etiqueta_humana": "si", "nota": "el Juez rechazó una abstención correcta"},
            {"id_ciego": "C-011", "etiqueta_humana": "", "nota": ""},
        ],
        # Filas vacías y comas sueltas que deben ignorarse.
        texto_extra="\n,,\n   ,   ,   \n",
    )
    run_dir = _escribir_run_dir(tmp_path / "run", [])

    resultado = analizar_calibracion(hoja, run_dir, out, bootstrap_replicas=500, bootstrap_seed=7)

    assert (out / "calibracion.json").is_file()
    assert (out / "calibracion.md").is_file()
    assert resultado == _leer_json(out / "calibracion.json")
    assert resultado["run_id"] == "run-cal-test"
    assert resultado["n"] == 10
    assert resultado["acuerdo_bruto"] == pytest.approx(0.8)
    assert resultado["kappa"] == pytest.approx(11 / 21)
    assert resultado["matriz_confusion"] == {"vp": 6, "vn": 2, "fp": 1, "fn": 1}
    assert resultado["suficiente_para_informe"] is False
    assert resultado["minimo_para_informe"] == 40
    assert resultado["por_modelo"] == {"modelo-alfa": 5, "modelo-beta": 5}
    assert resultado["por_categoria"] == {"rag_insuficiencia": 7, "tool_calling": 3}
    assert resultado["bootstrap"]["replicas"] == 500
    assert resultado["bootstrap"]["semilla"] == 7
    ic = resultado["ic95_kappa"]
    assert isinstance(ic, list) and len(ic) == 2
    assert -1.0 <= ic[0] <= ic[1] <= 1.0
    assert resultado["desacuerdos"] == [
        {
            "id_ciego": "C-009",
            "task_id": "rag-007",
            "categoria": "rag_insuficiencia",
            "etiqueta_humana": False,
            "juez_pass": True,
            "juez_motivo": "motivo-fp",
            "nota_humana": "el Juez aprobó una respuesta sin cita",
        },
        {
            "id_ciego": "C-010",
            "task_id": "tc-003",
            "categoria": "tool_calling",
            "etiqueta_humana": True,
            "juez_pass": False,
            "juez_motivo": "motivo-fn",
            "nota_humana": "el Juez rechazó una abstención correcta",
        },
    ]

    md = (out / "calibracion.md").read_text(encoding="utf-8")
    assert "# Calibración del Juez (evaluador ciego)" in md
    assert "0.8000" in md
    assert "0.5238" in md
    assert "| Juez pass | 6 (VP) | 1 (FP) |" in md
    assert "| Juez fail | 1 (FN) | 2 (VN) |" in md
    assert "C-009" in md and "motivo-fp" in md and "sin cita" in md
    assert "C-010" in md and "motivo-fn" in md
    assert "Pendiente de etiquetado humano" in md
    assert "N = 10 < 40" in md or "N=10" in md

    # Determinista: mismo seed y mismas entradas -> mismos bytes.
    out2 = tmp_path / "calibracion-2"
    resultado2 = analizar_calibracion(hoja, run_dir, out2, bootstrap_replicas=500, bootstrap_seed=7)
    assert resultado2 == resultado
    for nombre in ("calibracion.json", "calibracion.md"):
        assert (out / nombre).read_bytes() == (out2 / nombre).read_bytes()


def test_analizar_calibracion_acuerdo_perfecto_n40_kappa_1_ic_puntual(tmp_path: Path) -> None:
    clave: dict[str, Any] = {}
    filas: list[dict[str, str]] = []
    for numero in range(1, 41):
        id_ciego = f"C-{numero:03d}"
        juez_pass = numero % 2 == 0
        clave[id_ciego] = _clave_entry(
            f"rag-perf-{numero:03d}",
            "modelo-alfa" if numero % 3 else "modelo-beta",
            juez_pass=juez_pass,
            categoria="rag_insuficiencia" if numero % 4 else "tool_calling",
        )
        filas.append({"id_ciego": id_ciego, "etiqueta_humana": "pass" if juez_pass else "fail", "nota": ""})
    out = tmp_path / "perfecto"
    _escribir_clave(out / "clave.json", clave)
    hoja = _escribir_hoja_etiquetas(out / "hoja.csv", filas)

    resultado = analizar_calibracion(hoja, tmp_path / "run", out, bootstrap_replicas=200, bootstrap_seed=5)

    assert resultado["n"] == 40
    assert resultado["acuerdo_bruto"] == 1.0
    assert resultado["kappa"] == 1.0
    assert resultado["ic95_kappa"] == [1.0, 1.0]
    assert resultado["suficiente_para_informe"] is True
    assert resultado["desacuerdos"] == []
    assert resultado["matriz_confusion"] == {"vp": 20, "vn": 20, "fp": 0, "fn": 0}
    md = (out / "calibracion.md").read_text(encoding="utf-8")
    assert "Pendiente de etiquetado humano" not in md
    assert "(sin desacuerdos)" in md


def test_analizar_calibracion_caso_de_azar_da_kappa_cero(tmp_path: Path) -> None:
    claves = ["C-001", "C-002", "C-003", "C-004"]
    matriz = [
        ("C-001", True, True),
        ("C-002", True, False),
        ("C-003", False, True),
        ("C-004", False, False),
    ]
    clave = {id_ciego: _clave_entry(f"rag-azar-{i}", juez_pass=juez) for i, (id_ciego, juez, _) in enumerate(matriz)}
    filas = [
        {"id_ciego": id_ciego, "etiqueta_humana": "pass" if humano else "fail", "nota": ""}
        for id_ciego, _, humano in matriz
    ]
    assert set(clave) == set(claves)
    out = tmp_path / "azar"
    _escribir_clave(out / "clave.json", clave)
    hoja = _escribir_hoja_etiquetas(out / "hoja.csv", filas)

    resultado = analizar_calibracion(hoja, tmp_path / "run", out, bootstrap_replicas=200, bootstrap_seed=3)

    assert resultado["n"] == 4
    assert resultado["acuerdo_bruto"] == pytest.approx(0.5)
    assert resultado["kappa"] == pytest.approx(0.0)
    assert resultado["matriz_confusion"] == {"vp": 1, "vn": 1, "fp": 1, "fn": 1}
    assert resultado["suficiente_para_informe"] is False
    assert len(resultado["desacuerdos"]) == 2


def test_analizar_calibracion_etiquetas_invalidas_y_errores_claros(tmp_path: Path) -> None:
    clave = {"C-001": _clave_entry("rag-001"), "C-002": _clave_entry("rag-002")}
    out = tmp_path / "calibracion"
    out.mkdir()
    _escribir_clave(out / "clave.json", clave)

    invalida = _escribir_hoja_etiquetas(
        out / "invalida.csv",
        [{"id_ciego": "C-001", "etiqueta_humana": "quizás", "nota": ""}],
    )
    with pytest.raises(ValueError, match="inválida") as excinfo:
        analizar_calibracion(invalida, tmp_path / "run", out)
    assert "quizás" in str(excinfo.value)
    assert "fila 2" in str(excinfo.value)

    nota_sin_etiqueta = _escribir_hoja_etiquetas(
        out / "nota-sin-etiqueta.csv",
        [{"id_ciego": "C-001", "etiqueta_humana": "", "nota": "me faltó etiquetar"}],
    )
    with pytest.raises(ValueError, match="etiqueta_humana"):
        analizar_calibracion(nota_sin_etiqueta, tmp_path / "run", out)

    duplicada = _escribir_hoja_etiquetas(
        out / "duplicada.csv",
        [
            {"id_ciego": "C-001", "etiqueta_humana": "pass", "nota": ""},
            {"id_ciego": "C-001", "etiqueta_humana": "fail", "nota": ""},
        ],
    )
    with pytest.raises(ValueError, match="duplicado"):
        analizar_calibracion(duplicada, tmp_path / "run", out)

    sin_columna = out / "sin-columna.csv"
    sin_columna.write_text("id_ciego,nota\nC-001,hola\n", encoding="utf-8")
    with pytest.raises(ValueError, match="etiqueta_humana"):
        analizar_calibracion(sin_columna, tmp_path / "run", out)

    vacia = out / "vacia.csv"
    vacia.write_text("id_ciego,etiqueta_humana,nota\n,,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no tiene filas etiquetadas"):
        analizar_calibracion(vacia, tmp_path / "run", out)

    desconocida = _escribir_hoja_etiquetas(
        out / "desconocida.csv",
        [{"id_ciego": "C-999", "etiqueta_humana": "pass", "nota": ""}],
    )
    with pytest.raises(ValueError, match="clave.json") as excinfo2:
        analizar_calibracion(desconocida, tmp_path / "run", out)
    assert "C-999" in str(excinfo2.value)

    # Fila sin etiqueta pero con id se ignora; no impide analizar las etiquetadas.
    mixta = _escribir_hoja_etiquetas(
        out / "mixta.csv",
        [
            {"id_ciego": "C-001", "etiqueta_humana": "pass", "nota": ""},
            {"id_ciego": "C-002", "etiqueta_humana": "", "nota": ""},
        ],
    )
    resultado = analizar_calibracion(mixta, tmp_path / "run", out, bootstrap_replicas=50, bootstrap_seed=1)
    assert resultado["n"] == 1
    assert resultado["kappa"] == 1.0


def test_analizar_calibracion_busca_clave_y_acepta_clave_explicita(tmp_path: Path) -> None:
    clave = {"C-001": _clave_entry("rag-001")}
    hoja_dir = tmp_path / "suelta"
    hoja = _escribir_hoja_etiquetas(
        hoja_dir / "hoja.csv",
        [{"id_ciego": "C-001", "etiqueta_humana": "pass", "nota": ""}],
    )
    run_dir = _escribir_run_dir(tmp_path / "run", [])

    # Sin clave en ningún lado: error claro que menciona --clave.
    out_sin = tmp_path / "sin-clave"
    with pytest.raises(ValueError, match="clave.json") as excinfo:
        analizar_calibracion(hoja, run_dir, out_sin)
    assert "--clave" in str(excinfo.value)

    # Con --clave explícita funciona aunque la clave viva en otro lado.
    otra = tmp_path / "otra" / "clave.json"
    _escribir_clave(otra, clave)
    out_con = tmp_path / "con-clave"
    resultado = analizar_calibracion(
        hoja,
        run_dir,
        out_con,
        clave_path=otra,
        bootstrap_replicas=50,
        bootstrap_seed=1,
    )
    assert resultado["n"] == 1
    assert resultado["kappa"] == 1.0

    # Si se pasa directamente la ruta a clave.json como run_dir_o_clave, también se usa.
    out_directo = tmp_path / "directo"
    resultado_directo = analizar_calibracion(
        hoja,
        otra,
        out_directo,
        bootstrap_replicas=50,
        bootstrap_seed=1,
    )
    assert resultado_directo["n"] == 1
    assert resultado_directo["run_id"] is None


# --- CLI de calibración e integración con el reporte -------------------------


def _crear_corrida_fixture(tmp_path: Path) -> tuple[Path, Path]:
    """Corrida real del harness con Proveedor falso y Juez falso: 20 Tareas x 2 modelos = 40 Intentos."""
    tareas = [_tarea_rag(f"rag-e2e-{numero:02d}") for numero in range(1, 21)]
    dataset = _escribir_dataset(tmp_path / "banco-e2e.jsonl", tareas)
    guiones_proveedor = {
        "turns": {
            tarea["id"]: [{"content": "Según el pasaje, París es la capital de Francia [P1]."}] for tarea in tareas
        }
    }
    guiones_juez = {
        tarea["id"]: {"*": {"*": {"pass": True, "motivo": "juez-e2e-aprueba", "evidencia": "cita [P1]"}}}
        for tarea in tareas
    }
    run_dir = tmp_path / "run-e2e"
    run_corrida(
        provider_name="fake",
        provider=FakeProvider(guiones_proveedor),
        dataset_path=dataset,
        tasks=load_tasks(dataset),
        out_dir=run_dir,
        run_id="run-e2e",
        models=["modelo-uno", "modelo-dos"],
        n=1,
        ks=[1],
        seed=42,
        max_workers=1,
        budget_usd=5.0,
        fecha="2026-12-21",
        judge_mode="all",
        judge=FakeJudge(guiones_juez),
    )
    return run_dir, dataset


def _responder_hoja(
    sheet_csv: Path,
    destino: Path,
    etiquetas: dict[str, str],
    notas: dict[str, str] | None = None,
) -> Path:
    """Simula el CSV devuelto por la persona anotadora conservando columnas extra de la hoja (fixture de test)."""
    columnas, filas = _leer_csv(sheet_csv)
    columnas_nuevas = columnas + ["etiqueta_humana", "nota"]
    with destino.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columnas_nuevas, lineterminator="\n")
        writer.writeheader()
        for fila in filas:
            id_ciego = fila["id_ciego"]
            fila["etiqueta_humana"] = etiquetas.get(id_ciego, "")
            fila["nota"] = (notas or {}).get(id_ciego, "")
            writer.writerow(fila)
    return destino


def test_cli_calibracion_sheet_analyze_y_reporte_end_to_end(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_dir, dataset = _crear_corrida_fixture(tmp_path)
    out_cal = tmp_path / "calibracion"

    assert (
        main(
            [
                "calibration",
                "sheet",
                "--run-dir",
                str(run_dir),
                "--out",
                str(out_cal),
                "--dataset",
                str(dataset),
                "--n",
                "60",
                "--seed",
                "42",
            ]
        )
        == 0
    )
    salida_sheet = capsys.readouterr().out
    assert "Hoja de calibración generada" in salida_sheet
    assert "n=40" in salida_sheet
    assert "suficiente_para_informe=sí" in salida_sheet
    assert "clave.json" in salida_sheet

    columnas, filas = _leer_csv(out_cal / "hoja-calibracion.csv")
    assert columnas == ["id_ciego", "tarea_id", "categoria", "enunciado", "contexto", "respuesta"]
    assert len(filas) == 40
    metadata = _leer_json(out_cal / "metadata.json")
    assert metadata["run_id"] == "run-e2e"
    assert metadata["n"] == 40
    assert metadata["elegibles"] == 40
    assert metadata["suficiente_para_informe"] is True
    assert metadata["por_modelo"] == {"modelo-dos": 20, "modelo-uno": 20}
    assert metadata["por_categoria"] == {"rag_insuficiencia": 40}
    assert metadata["dataset_contexto"]["encontrado"] is True
    clave = _leer_json(out_cal / "clave.json")
    texto_hoja = (out_cal / "hoja-calibracion.csv").read_text(encoding="utf-8")
    for prohibido in ("modelo-uno", "modelo-dos", "juez-e2e-aprueba"):
        assert prohibido not in texto_hoja
    assert all(entrada["juez"]["pass"] is True for entrada in clave.values())
    assert "París es la capital de Francia" in filas[0]["contexto"]
    assert "Resultado esperado: responder" in filas[0]["contexto"]

    # La persona devuelve la hoja con etiqueta_humana y nota agregadas (columnas extra conservadas).
    # Fixture sintético: el Juez aprobó todo; la persona marca fail en 4 casos -> κ = 0.
    # VP=36, FP=4 (Juez pass/humano fail), VN=0, FN=0; po=0.9; pe=(40/40)*(36/40)+0=0.9;
    # κ=(0.9-0.9)/(1-0.9)=0.
    ids = [fila["id_ciego"] for fila in filas]
    discrepancias = {ids[0], ids[6], ids[14], ids[31]}
    etiquetas = {id_ciego: ("fail" if id_ciego in discrepancias else "pass") for id_ciego in ids}
    notas = {ids[0]: "no cita el pasaje", ids[6]: "respuesta incompleta"}
    respondida = _responder_hoja(out_cal / "hoja-calibracion.csv", out_cal / "hoja-respondida.csv", etiquetas, notas)

    # El reporte todavía no tiene calibración: lo declara pendiente.
    assert main(["report", "--run-dir", str(run_dir)]) == 0
    capsys.readouterr()
    md_pendiente = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "## Calibración del Juez" in md_pendiente
    assert "Pendiente de etiquetado humano" in md_pendiente

    assert (
        main(
            [
                "calibration",
                "analyze",
                "--sheet",
                str(respondida),
                "--run-dir",
                str(run_dir),
                "--out",
                str(out_cal),
                "--seed",
                "42",
            ]
        )
        == 0
    )
    salida_analyze = capsys.readouterr().out
    assert "Calibración analizada" in salida_analyze
    assert "N=40" in salida_analyze
    assert "kappa=0.0000" in salida_analyze
    assert "suficiente_para_informe=sí" in salida_analyze

    calibracion = _leer_json(out_cal / "calibracion.json")
    assert calibracion["run_id"] == "run-e2e"
    assert calibracion["n"] == 40
    assert calibracion["acuerdo_bruto"] == pytest.approx(0.9)
    assert calibracion["kappa"] == pytest.approx(0.0, abs=1e-12)
    assert calibracion["matriz_confusion"] == {"vp": 36, "vn": 0, "fp": 4, "fn": 0}
    assert calibracion["suficiente_para_informe"] is True
    assert calibracion["por_modelo"] == {"modelo-dos": 20, "modelo-uno": 20}
    assert calibracion["por_categoria"] == {"rag_insuficiencia": 40}
    ic = calibracion["ic95_kappa"]
    assert isinstance(ic, list) and len(ic) == 2 and -1.0 <= ic[0] <= ic[1] <= 1.0
    assert calibracion["bootstrap"]["replicas"] == 10_000
    assert calibracion["bootstrap"]["semilla"] == 42
    assert [d["id_ciego"] for d in calibracion["desacuerdos"]] == sorted(discrepancias)
    for desacuerdo in calibracion["desacuerdos"]:
        assert desacuerdo["etiqueta_humana"] is False
        assert desacuerdo["juez_pass"] is True
        assert desacuerdo["juez_motivo"] == "juez-e2e-aprueba"
        assert desacuerdo["categoria"] == "rag_insuficiencia"
        assert desacuerdo["task_id"].startswith("rag-e2e-")
        assert "nota_humana" in desacuerdo
    md_cal = (out_cal / "calibracion.md").read_text(encoding="utf-8")
    assert "0.9000" in md_cal
    assert "0.0000" in md_cal
    assert "| Juez pass | 36 (VP) | 4 (FP) |" in md_cal
    assert "| Juez fail | 0 (FN) | 0 (VN) |" in md_cal
    assert "Pendiente de etiquetado humano" not in md_cal

    # Copiar calibracion.json al run-dir y regenerar el reporte muestra la sección real.
    copia = run_dir / "calibracion.json"
    copia.write_text((out_cal / "calibracion.json").read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    assert main(["report", "--run-dir", str(run_dir)]) == 0
    capsys.readouterr()
    report_json = _leer_json(run_dir / "report.json")
    assert report_json["calibracion"] == calibracion
    report_md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "## Calibración del Juez" in report_md
    assert "Pendiente de etiquetado humano" not in report_md
    assert "- n: 40" in report_md
    assert "- acuerdo_bruto: 0.9" in report_md
    assert "- kappa: 0.0" in report_md
    assert "- suficiente_para_informe: sí" in report_md
    assert "- ic95_kappa: [" in report_md
    assert "- desacuerdos: [" in report_md
    assert "juez-e2e-aprueba" in report_md
    assert "C-" in report_md

    # Determinismo del reporte con calibración.
    bytes_json = (run_dir / "report.json").read_bytes()
    bytes_md = (run_dir / "report.md").read_bytes()
    assert main(["report", "--run-dir", str(run_dir)]) == 0
    capsys.readouterr()
    assert (run_dir / "report.json").read_bytes() == bytes_json
    assert (run_dir / "report.md").read_bytes() == bytes_md

    # Con --clave explícita y la hoja en otro directorio, el análisis es idéntico.
    hoja_suelta = tmp_path / "suelta"
    hoja_suelta.mkdir()
    respondida_copia = hoja_suelta / "respondida.csv"
    respondida_copia.write_bytes(respondida.read_bytes())
    out_clave = tmp_path / "con-clave-explicita"
    assert (
        main(
            [
                "calibration",
                "analyze",
                "--sheet",
                str(respondida_copia),
                "--run-dir",
                str(run_dir),
                "--out",
                str(out_clave),
                "--clave",
                str(out_cal / "clave.json"),
                "--seed",
                "42",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert (out_clave / "calibracion.json").read_bytes() == (out_cal / "calibracion.json").read_bytes()
    assert (out_clave / "calibracion.md").read_bytes() == (out_cal / "calibracion.md").read_bytes()

    # Sin clave.json accesible: error claro, exit 2 y sin traceback.
    out_sin_clave = tmp_path / "sin-clave"
    assert (
        main(
            [
                "calibration",
                "analyze",
                "--sheet",
                str(respondida_copia),
                "--run-dir",
                str(run_dir),
                "--out",
                str(out_sin_clave),
            ]
        )
        == 2
    )
    err = capsys.readouterr().err
    assert "--clave" in err
    assert "clave.json" in err
    assert "Traceback" not in err
    assert not (out_sin_clave / "calibracion.json").exists()

    # Con N < 40 el reporte declara pendiente de etiquetado humano y muestra valores preliminares reales.
    parcial = _responder_hoja(
        out_cal / "hoja-calibracion.csv",
        out_cal / "hoja-parcial.csv",
        {id_ciego: "pass" for id_ciego in ids[:4]},
    )
    out_parcial = tmp_path / "parcial"
    assert (
        main(
            [
                "calibration",
                "analyze",
                "--sheet",
                str(parcial),
                "--run-dir",
                str(run_dir),
                "--out",
                str(out_parcial),
            ]
        )
        == 0
    )
    capsys.readouterr()
    calibracion_parcial = _leer_json(out_parcial / "calibracion.json")
    assert calibracion_parcial["n"] == 4
    assert calibracion_parcial["kappa"] == 1.0
    assert calibracion_parcial["suficiente_para_informe"] is False
    copia.write_text((out_parcial / "calibracion.json").read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    assert main(["report", "--run-dir", str(run_dir)]) == 0
    capsys.readouterr()
    md_parcial = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "Pendiente de etiquetado humano" in md_parcial
    assert "N = 4 < 40" in md_parcial
    assert "- n: 4" in md_parcial
    assert "- kappa: 1.0" in md_parcial


def test_cli_calibracion_errores_claros(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "calibracion"
    codigo = main(
        [
            "calibration",
            "sheet",
            "--run-dir",
            str(tmp_path / "no-existe"),
            "--out",
            str(out),
        ]
    )
    assert codigo == 2
    err = capsys.readouterr().err
    assert "No se pudo leer" in err
    assert "Traceback" not in err

    run_dir, _dataset = _crear_corrida_fixture(tmp_path)
    out_cal = tmp_path / "cal"
    assert main(["calibration", "sheet", "--run-dir", str(run_dir), "--out", str(out_cal), "--n", "4"]) == 0
    capsys.readouterr()
    filas = _leer_csv(out_cal / "hoja-calibracion.csv")[1]
    etiquetas = {fila["id_ciego"]: "pass" for fila in filas}
    etiquetas[filas[0]["id_ciego"]] = "quizás"
    invalida = _responder_hoja(out_cal / "hoja-calibracion.csv", out_cal / "invalida.csv", etiquetas)
    codigo = main(
        [
            "calibration",
            "analyze",
            "--sheet",
            str(invalida),
            "--run-dir",
            str(run_dir),
            "--out",
            str(tmp_path / "out-invalida"),
        ]
    )
    assert codigo == 2
    err = capsys.readouterr().err
    assert "inválida" in err
    assert "quizás" in err
    assert "Traceback" not in err


def test_cli_calibration_help_lista_subcomandos(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["calibration", "--help"])
    assert excinfo.value.code == 0
    ayuda = capsys.readouterr().out
    assert "sheet" in ayuda
    assert "analyze" in ayuda
    with pytest.raises(SystemExit) as excinfo2:
        main(["calibration", "sheet", "--help"])
    assert excinfo2.value.code == 0
    ayuda_sheet = capsys.readouterr().out
    for flag in ("--run-dir", "--out", "--dataset", "--n", "--seed"):
        assert flag in ayuda_sheet
    with pytest.raises(SystemExit) as excinfo3:
        main(["calibration", "analyze", "--help"])
    assert excinfo3.value.code == 0
    ayuda_analyze = capsys.readouterr().out
    for flag in ("--sheet", "--run-dir", "--out", "--clave", "--seed"):
        assert flag in ayuda_analyze
