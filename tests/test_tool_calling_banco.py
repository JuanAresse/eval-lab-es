"""Tests del Banco v0.1 de tool calling: validación, cobertura, guiones e integración CLI."""

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from eval_lab_es.categories import ExecutionContext, Outcome
from eval_lab_es.categories.tool_calling import execute, verify
from eval_lab_es.cli import main
from eval_lab_es.dataset import load_tasks
from eval_lab_es.providers.fake import FakeProvider
from eval_lab_es.schemas import HERRAMIENTAS_SIMULADAS, ToolCallingTarea, parse_task

REPO_ROOT = Path(__file__).resolve().parents[1]
BANCO = REPO_ROOT / "datasets" / "v0.1" / "tareas" / "tool_calling.jsonl"
SCHEMA_PATH = REPO_ROOT / "datasets" / "schema" / "task.v1.schema.json"
GUIONES_CORRECTOS = REPO_ROOT / "tests" / "fixtures" / "tool_calling" / "guiones_correctos.json"
GUIONES_INCORRECTOS = REPO_ROOT / "tests" / "fixtures" / "tool_calling" / "guiones_incorrectos.json"
IDS_ESPERADOS = [f"tc-{numero:03d}" for numero in range(1, 21)]
DOMINIOS = {"clima", "calendario", "pagos", "archivos"}
DIFICULTADES = {"facil", "media", "dificil"}
BANNER = "DEMO — Proveedor falso, cifras no miden modelos reales"


def _leer_jsonl(ruta: Path) -> list[dict[str, Any]]:
    return [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()]


def _cargar_turnos(ruta: Path) -> dict[str, list[dict[str, Any]]]:
    data = json.loads(ruta.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert set(data) == {"turns"}
    turns = data["turns"]
    assert isinstance(turns, dict)
    return {str(task_id): list(turnos) for task_id, turnos in turns.items()}


def _escribir_config(tmp_path: Path, nombre: str = "config.json") -> Path:
    ruta = tmp_path / nombre
    ruta.write_text(json.dumps({"n": 1, "k": [1], "semilla": 42}, ensure_ascii=False), encoding="utf-8")
    return ruta


def _args_run(out: Path, config: Path, script: Path, run_id: str) -> list[str]:
    return [
        "run",
        "--dataset",
        str(BANCO),
        "--schema",
        str(SCHEMA_PATH),
        "--config",
        str(config),
        "--provider",
        "fake",
        "--out",
        str(out),
        "--models",
        "fake-model",
        "--fake-script",
        str(script),
        "--run-id",
        run_id,
        "--fecha",
        "2026-12-21",
        "--max-workers",
        "2",
    ]


@pytest.fixture(scope="module")
def tareas_por_id() -> dict[str, ToolCallingTarea]:
    tareas = load_tasks(BANCO, schema=SCHEMA_PATH)
    resultado: dict[str, ToolCallingTarea] = {}
    for tarea in tareas:
        assert isinstance(tarea, ToolCallingTarea)
        resultado[tarea.id] = tarea
    return resultado


@pytest.fixture(scope="module")
def guiones_correctos() -> dict[str, list[dict[str, Any]]]:
    return _cargar_turnos(GUIONES_CORRECTOS)


@pytest.fixture(scope="module")
def guiones_incorrectos() -> dict[str, list[dict[str, Any]]]:
    return _cargar_turnos(GUIONES_INCORRECTOS)


# --- Banco: schema v1, Pydantic y cobertura --------------------------------


def test_banco_tool_calling_carga_20_tareas_validas() -> None:
    tareas = load_tasks(BANCO, schema=SCHEMA_PATH)
    assert [tarea.id for tarea in tareas] == IDS_ESPERADOS
    for tarea in tareas:
        assert isinstance(tarea, ToolCallingTarea)
        assert tarea.categoria == "tool_calling"
        assert tarea.origen == "nueva"
        assert tarea.origen_detalle is None
        assert tarea.enunciado.strip()
        assert DOMINIOS & set(tarea.etiquetas)
        assert DIFICULTADES & set(tarea.etiquetas)
        assert tarea.setup.max_pasos >= 1


def test_banco_tool_calling_cada_linea_valida_contra_pydantic_y_schema() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validador = Draft202012Validator(schema)
    lineas = [linea for linea in BANCO.read_text(encoding="utf-8").splitlines() if linea.strip()]
    assert len(lineas) == 20
    for linea, id_esperado in zip(lineas, IDS_ESPERADOS, strict=True):
        data = json.loads(linea)
        assert data["id"] == id_esperado
        validador.validate(data)
        tarea = parse_task(data)
        assert isinstance(tarea, ToolCallingTarea)
        assert tarea.id == id_esperado


def test_banco_tool_calling_cubre_dominios_y_diversidad(tareas_por_id: dict[str, ToolCallingTarea]) -> None:
    tareas = list(tareas_por_id.values())
    dominios = {etiqueta for tarea in tareas for etiqueta in tarea.etiquetas if etiqueta in DOMINIOS}
    assert dominios == DOMINIOS
    for dominio in DOMINIOS:
        assert sum(1 for tarea in tareas if dominio in tarea.etiquetas) >= 3
    dificultades = {etiqueta for tarea in tareas for etiqueta in tarea.etiquetas if etiqueta in DIFICULTADES}
    assert dificultades == DIFICULTADES
    assert any("una-llamada" in tarea.etiquetas for tarea in tareas)
    assert sum(1 for tarea in tareas if len(tarea.verificador.llamadas_requeridas) >= 2) >= 5
    assert sum(1 for tarea in tareas if "error-recuperable" in tarea.etiquetas) >= 2
    assert sum(1 for tarea in tareas if "desambiguacion" in tarea.etiquetas) >= 2
    assert sum(1 for tarea in tareas if tarea.verificador.prohibir_herramientas) >= 2
    herramientas_usadas = {llamada.herramienta for tarea in tareas for llamada in tarea.verificador.llamadas_requeridas}
    assert herramientas_usadas == HERRAMIENTAS_SIMULADAS


# --- Guiones por Tarea -----------------------------------------------------


@pytest.mark.parametrize(
    "ruta",
    [GUIONES_CORRECTOS, GUIONES_INCORRECTOS],
    ids=["correctos", "incorrectos"],
)
def test_guiones_fixture_cubren_las_20_tareas(ruta: Path) -> None:
    turns = _cargar_turnos(ruta)
    assert list(turns) == IDS_ESPERADOS
    for task_id, turnos in turns.items():
        assert task_id
        assert turnos
        ultimo = turnos[-1]
        assert isinstance(ultimo.get("content"), str) and ultimo["content"].strip()
        assert ultimo.get("tool_calls") in (None, [])


def _ejecutar_guion(tarea: ToolCallingTarea, turnos: list[dict[str, Any]], repeticion: int) -> Outcome:
    guion = {"turns": {tarea.id: turnos}}
    ctx = ExecutionContext(
        provider=FakeProvider(guion),
        model="fake-model",
        task_id=tarea.id,
        repeticion=repeticion,
    )
    return execute(tarea, ctx)


@pytest.mark.parametrize("task_id", IDS_ESPERADOS)
def test_cada_tarea_tiene_guion_correcto_que_pasa_y_guion_incorrecto_que_falla(
    task_id: str,
    tareas_por_id: dict[str, ToolCallingTarea],
    guiones_correctos: dict[str, list[dict[str, Any]]],
    guiones_incorrectos: dict[str, list[dict[str, Any]]],
) -> None:
    tarea = tareas_por_id[task_id]
    outcome_correcto = _ejecutar_guion(tarea, guiones_correctos[task_id], repeticion=1)
    assert outcome_correcto.respuesta_final.strip()
    assert outcome_correcto.pasos <= tarea.setup.max_pasos
    veredicto_correcto = verify(tarea, outcome_correcto)
    assert veredicto_correcto.passed is True, f"{task_id}: {veredicto_correcto.motivos}"
    assert veredicto_correcto.motivos == []

    outcome_incorrecto = _ejecutar_guion(tarea, guiones_incorrectos[task_id], repeticion=2)
    veredicto_incorrecto = verify(tarea, outcome_incorrecto)
    assert veredicto_incorrecto.passed is False, f"{task_id}: el guion incorrecto pasó"
    assert veredicto_incorrecto.motivos


# --- Integración CLI: banco completo con Proveedor falso -------------------


def test_cli_run_banco_completo_con_guion_correcto_da_pass_1_igual_a_1(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = _escribir_config(tmp_path, "config-correcto.json")
    out = tmp_path / "correcto"
    codigo = main(_args_run(out, config, GUIONES_CORRECTOS, "tool-correcto"))
    assert codigo == 0
    salida = capsys.readouterr().out
    assert "DEMO — Proveedor falso" in salida
    assert "pass^1=1.0000" in salida

    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["provider"] == "fake"
    assert run["estado"] == "completa"
    assert run["dataset"]["n_tareas"] == 20
    assert run["dataset"]["composicion"]["por_categoria"]["tool_calling"] == 20
    assert run["dataset"]["composicion"]["por_origen"]["nueva"] == 20
    general = run["resumen_metricas"]["fake-model"]["general"]
    assert general["n_tareas"] == 20
    assert general["n_intentos"] == 20
    assert general["pass_k"]["1"] == pytest.approx(1.0)
    assert general["errores"] == {"proveedor": 0, "ejecucion": 0, "total": 0}

    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert [intento["task_id"] for intento in attempts] == IDS_ESPERADOS
    assert all(intento["estado"] == "ok" for intento in attempts)
    assert all(intento["pass"] is True for intento in attempts)
    assert all(intento["error"] is None for intento in attempts)
    assert all(intento["verificador"]["pass"] is True for intento in attempts)
    assert all(intento["verificador"]["motivos"] == [] for intento in attempts)
    assert all(intento["tool_calls"] for intento in attempts)

    traces = _leer_jsonl(out / "traces.jsonl")
    assert len(traces) == 20
    trazas = {traza["task_id"]: traza for traza in traces}
    error_ciudad = trazas["tc-003"]["pasos"][0]["resultados_tool"][0]
    assert error_ciudad["ok"] is False
    assert error_ciudad["resultado"]["error"] == "ciudad_no_encontrada"
    error_archivo = trazas["tc-017"]["pasos"][0]["resultados_tool"][0]
    assert error_archivo["ok"] is False
    assert error_archivo["resultado"]["error"] == "archivo_no_encontrado"
    error_contrato = trazas["tc-020"]["pasos"][0]["resultados_tool"][0]
    assert error_contrato["resultado"]["error"] == "archivo_no_encontrado"

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["demo"] is True
    assert report["banner"] == BANNER
    modelo = report["modelos"]["fake-model"]
    assert modelo["general"]["n_tareas"] == 20
    assert modelo["general"]["pass_k"]["1"] == pytest.approx(1.0)
    assert len(modelo["por_tarea"]) == 20
    assert all(tarea["pass_1"] == pytest.approx(1.0) for tarea in modelo["por_tarea"])
    md = (out / "report.md").read_text(encoding="utf-8")
    assert BANNER in md
    assert "tc-020" in md


def test_cli_run_banco_completo_con_guion_incorrecto_da_pass_1_igual_a_0(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = _escribir_config(tmp_path, "config-incorrecto.json")
    out = tmp_path / "incorrecto"
    codigo = main(_args_run(out, config, GUIONES_INCORRECTOS, "tool-incorrecto"))
    assert codigo == 0
    salida = capsys.readouterr().out
    assert "pass^1=0.0000" in salida

    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["estado"] == "completa"
    assert run["dataset"]["n_tareas"] == 20
    general = run["resumen_metricas"]["fake-model"]["general"]
    assert general["n_tareas"] == 20
    assert general["n_intentos"] == 20
    assert general["pass_k"]["1"] == pytest.approx(0.0)
    assert general["errores"] == {"proveedor": 0, "ejecucion": 0, "total": 0}

    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert [intento["task_id"] for intento in attempts] == IDS_ESPERADOS
    assert all(intento["estado"] == "ok" for intento in attempts)
    assert all(intento["pass"] is False for intento in attempts)
    assert all(intento["error"] is None for intento in attempts)
    assert all(intento["verificador"]["pass"] is False for intento in attempts)
    assert all(intento["verificador"]["motivos"] for intento in attempts)

    por_id = {intento["task_id"]: intento for intento in attempts}
    motivos_prohibida_pago = por_id["tc-004"]["verificador"]["motivos"]
    assert any("prohibida" in motivo and "registrar_pago" in motivo for motivo in motivos_prohibida_pago)
    motivos_prohibida_evento = por_id["tc-008"]["verificador"]["motivos"]
    assert any("prohibida" in motivo and "crear_evento" in motivo for motivo in motivos_prohibida_evento)
    motivos_tc003 = por_id["tc-003"]["verificador"]["motivos"]
    assert not any("Llamada inválida" in motivo for motivo in motivos_tc003)
    assert any("Valencia" in motivo for motivo in motivos_tc003)

    traces = _leer_jsonl(out / "traces.jsonl")
    trazas = {traza["task_id"]: traza for traza in traces}
    assert trazas["tc-003"]["pasos"][0]["resultados_tool"][0]["resultado"]["error"] == "ciudad_no_encontrada"

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    modelo = report["modelos"]["fake-model"]
    assert modelo["general"]["pass_k"]["1"] == pytest.approx(0.0)
    assert len(modelo["por_tarea"]) == 20
    assert all(tarea["pass_1"] == pytest.approx(0.0) for tarea in modelo["por_tarea"])


def test_cli_run_banco_registra_llamada_invalida_en_intento_y_traza(tmp_path: Path) -> None:
    data = json.loads(GUIONES_CORRECTOS.read_text(encoding="utf-8"))
    data["turns"]["tc-001"] = [
        {
            "content": None,
            "tool_calls": [
                {"name": "borrar_todo", "arguments": {}},
                {"name": "consultar_clima", "arguments": {}},
                {"name": "consultar_clima", "arguments": {"ciudad": "Madrid"}},
            ],
        },
        {"content": "En Madrid hay 12 °C y está nublado.", "tool_calls": []},
    ]
    script = tmp_path / "con_invalida.json"
    script.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    config = _escribir_config(tmp_path, "config-invalida.json")
    out = tmp_path / "con-invalida"
    assert main(_args_run(out, config, script, "tool-invalida")) == 0

    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["resumen_metricas"]["fake-model"]["general"]["pass_k"]["1"] == pytest.approx(19 / 20)
    assert run["resumen_metricas"]["fake-model"]["general"]["errores"] == {
        "proveedor": 0,
        "ejecucion": 0,
        "total": 0,
    }

    attempts = _leer_jsonl(out / "attempts.jsonl")
    por_id = {intento["task_id"]: intento for intento in attempts}
    intento = por_id["tc-001"]
    assert intento["estado"] == "ok"
    assert intento["pass"] is False
    assert [llamada["name"] for llamada in intento["tool_calls"]] == [
        "borrar_todo",
        "consultar_clima",
        "consultar_clima",
    ]
    motivos = intento["verificador"]["motivos"]
    assert any("herramienta_desconocida" in motivo for motivo in motivos)
    assert any("argumentos_invalidos" in motivo for motivo in motivos)
    errores_detalle = intento["verificador"]["detalle"]["errores_tool"]
    assert [error["error"] for error in errores_detalle] == ["herramienta_desconocida", "argumentos_invalidos"]

    traces = _leer_jsonl(out / "traces.jsonl")
    traza = {traza["task_id"]: traza for traza in traces}["tc-001"]
    resultados = traza["pasos"][0]["resultados_tool"]
    assert [resultado["ok"] for resultado in resultados] == [False, False, True]
    assert [resultado["resultado"].get("error") for resultado in resultados] == [
        "herramienta_desconocida",
        "argumentos_invalidos",
        None,
    ]
    assert resultados[2]["resultado"]["temperatura_c"] == 12


def test_cli_run_banco_distingue_fallas_del_modelo_y_errores_del_proveedor(tmp_path: Path) -> None:
    data = json.loads(GUIONES_CORRECTOS.read_text(encoding="utf-8"))
    del data["turns"]["tc-001"]
    script = tmp_path / "sin_tc001.json"
    script.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    config = _escribir_config(tmp_path, "config-error-proveedor.json")
    out = tmp_path / "error-proveedor"
    assert main(_args_run(out, config, script, "tool-error-proveedor")) == 0

    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["estado"] == "completa"
    general = run["resumen_metricas"]["fake-model"]["general"]
    assert general["n_tareas"] == 20
    assert general["n_tareas_ok"] == 19
    assert general["n_intentos"] == 20
    assert general["n_intentos_ok"] == 19
    # El error del proveedor no cuenta como falla del modelo: las 19 Tareas ok pasan.
    assert general["pass_k"]["1"] == pytest.approx(1.0)
    assert general["errores"] == {"proveedor": 1, "ejecucion": 0, "total": 1}
    assert general["tasa_error_proveedor"] == pytest.approx(1 / 20)

    attempts = _leer_jsonl(out / "attempts.jsonl")
    por_id = {intento["task_id"]: intento for intento in attempts}
    fallido = por_id["tc-001"]
    assert fallido["estado"] == "error_proveedor"
    assert fallido["pass"] is False
    assert fallido["error"]["codigo"] == "sin_guion"
    assert fallido["respuesta_final"] == ""
    assert fallido["tool_calls"] == []
    assert fallido["pasos"] == 0
    otros = [intento for intento in attempts if intento["task_id"] != "tc-001"]
    assert len(otros) == 19
    assert all(intento["estado"] == "ok" and intento["pass"] is True for intento in otros)

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    general_reporte = report["modelos"]["fake-model"]["general"]
    assert general_reporte["errores"]["proveedor"] == 1
    assert general_reporte["n_tareas_ok"] == 19
    assert general_reporte["pass_k"]["1"] == pytest.approx(1.0)
