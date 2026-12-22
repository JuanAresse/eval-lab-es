"""Tests del Banco v0.1 de memoria: validación, cobertura, guiones, aislamiento e integración CLI."""

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from eval_lab_es.categories import ExecutionContext
from eval_lab_es.categories.memoria import execute, verify
from eval_lab_es.cli import main
from eval_lab_es.dataset import load_tasks
from eval_lab_es.providers.base import ChatProvider, ChatRequest, ChatResponse
from eval_lab_es.providers.fake import FakeProvider
from eval_lab_es.schemas import MemoriaTarea, parse_task

REPO_ROOT = Path(__file__).resolve().parents[1]
BANCO = REPO_ROOT / "datasets" / "v0.1" / "tareas" / "memoria.jsonl"
SCHEMA_PATH = REPO_ROOT / "datasets" / "schema" / "task.v1.schema.json"
GUIONES_CORRECTOS = REPO_ROOT / "tests" / "fixtures" / "memoria" / "guiones_correctos.json"
GUIONES_INCORRECTOS = REPO_ROOT / "tests" / "fixtures" / "memoria" / "guiones_incorrectos.json"
IDS_ESPERADOS = [f"mem-{numero:03d}" for numero in range(1, 16)]
BANNER = "DEMO — Proveedor falso, cifras no miden modelos reales"


class _ProveedorEspia(ChatProvider):
    """Envuelve un Proveedor y registra los requests para inspeccionar prompts."""

    def __init__(self, base: ChatProvider) -> None:
        self.base = base
        self.requests: list[ChatRequest] = []

    def complete(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        return self.base.complete(request)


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
def tareas_por_id() -> dict[str, MemoriaTarea]:
    tareas = load_tasks(BANCO, schema=SCHEMA_PATH)
    resultado: dict[str, MemoriaTarea] = {}
    for tarea in tareas:
        assert isinstance(tarea, MemoriaTarea)
        resultado[tarea.id] = tarea
    return resultado


@pytest.fixture(scope="module")
def guiones_correctos() -> dict[str, list[dict[str, Any]]]:
    return _cargar_turnos(GUIONES_CORRECTOS)


@pytest.fixture(scope="module")
def guiones_incorrectos() -> dict[str, list[dict[str, Any]]]:
    return _cargar_turnos(GUIONES_INCORRECTOS)


# --- Banco: schema v1, Pydantic y cobertura --------------------------------


def test_banco_memoria_carga_15_tareas_validas() -> None:
    tareas = load_tasks(BANCO, schema=SCHEMA_PATH)
    assert [tarea.id for tarea in tareas] == IDS_ESPERADOS
    for tarea in tareas:
        assert isinstance(tarea, MemoriaTarea)
        assert tarea.categoria == "memoria"
        assert tarea.origen == "nueva"
        assert tarea.origen_detalle is None
        assert tarea.enunciado.strip()
        assert tarea.etiquetas
        assert len(tarea.setup.perfiles) == 2
        assert 2 <= len(tarea.setup.sesiones) <= 5
        assert tarea.setup.top_k >= 1
        assert 0.0 <= tarea.setup.umbral_similitud <= 1.0
        assert tarea.setup.max_pasos_por_sesion >= 1
        for sesion in tarea.setup.sesiones:
            assert sesion.perfil in tarea.setup.perfiles
            assert sesion.mensaje.strip()
        for perfil in tarea.setup.memoria_inicial:
            assert perfil in tarea.setup.perfiles


def test_banco_memoria_cada_linea_valida_contra_pydantic_y_schema() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validador = Draft202012Validator(schema)
    lineas = [linea for linea in BANCO.read_text(encoding="utf-8").splitlines() if linea.strip()]
    assert len(lineas) == 15
    for linea, id_esperado in zip(lineas, IDS_ESPERADOS, strict=True):
        data = json.loads(linea)
        assert data["id"] == id_esperado
        validador.validate(data)
        tarea = parse_task(data)
        assert isinstance(tarea, MemoriaTarea)
        assert tarea.id == id_esperado


def test_banco_memoria_es_sintetico_y_sin_origen_detalle() -> None:
    tareas = load_tasks(BANCO, schema=SCHEMA_PATH)
    for tarea in tareas:
        assert tarea.origen == "nueva"
        assert tarea.origen_detalle is None
        # Perfiles sintéticos: minúsculas sin espacios ni dominios de correo.
        for perfil in tarea.setup.perfiles:
            assert perfil == perfil.lower()
            assert "@" not in perfil and " " not in perfil


def test_banco_memoria_cubre_operaciones_y_diversidad(tareas_por_id: dict[str, MemoriaTarea]) -> None:
    tareas = list(tareas_por_id.values())
    etiquetas = [set(tarea.etiquetas) for tarea in tareas]
    assert sum("guardar" in tags for tags in etiquetas) >= 3
    assert sum(bool({"actualizar", "fusionar"} & tags) for tags in etiquetas) >= 3
    assert sum("actualizar" in tags for tags in etiquetas) >= 3
    assert sum("fusionar" in tags for tags in etiquetas) >= 2
    assert sum("contradecir" in tags for tags in etiquetas) >= 2
    assert sum("olvidar" in tags for tags in etiquetas) >= 3
    assert sum("aislamiento" in tags for tags in etiquetas) >= 4
    assert sum(any(tarea.setup.memoria_inicial.values()) for tarea in tareas) >= 1
    assert any(len(tarea.setup.sesiones) == 5 for tarea in tareas)
    assert any(tarea.setup.top_k < 8 for tarea in tareas)
    assert any(tarea.setup.umbral_similitud != 0.5 for tarea in tareas)
    assert any(tarea.setup.max_pasos_por_sesion != 4 for tarea in tareas)
    # Todas las Tareas declaran al menos una respuesta de sesión esperada.
    assert all(tarea.verificador.respuestas_sesion for tarea in tareas)


# --- Guiones por Tarea -----------------------------------------------------


@pytest.mark.parametrize(
    "ruta",
    [GUIONES_CORRECTOS, GUIONES_INCORRECTOS],
    ids=["correctos", "incorrectos"],
)
def test_guiones_fixture_cubren_las_15_tareas(ruta: Path) -> None:
    turns = _cargar_turnos(ruta)
    assert list(turns) == IDS_ESPERADOS
    for task_id, turnos in turns.items():
        assert task_id
        assert turnos
        ultimo = turnos[-1]
        assert isinstance(ultimo.get("content"), str) and ultimo["content"].strip()
        assert ultimo.get("tool_calls") in (None, [])


def _ejecutar_guion(
    tarea: MemoriaTarea,
    turnos: list[dict[str, Any]],
    repeticion: int,
) -> Any:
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
    tareas_por_id: dict[str, MemoriaTarea],
    guiones_correctos: dict[str, list[dict[str, Any]]],
    guiones_incorrectos: dict[str, list[dict[str, Any]]],
) -> None:
    tarea = tareas_por_id[task_id]
    outcome_correcto = _ejecutar_guion(tarea, guiones_correctos[task_id], repeticion=1)
    assert len(outcome_correcto.respuestas_sesion or []) == len(tarea.setup.sesiones)
    assert all(isinstance(respuesta, str) for respuesta in outcome_correcto.respuestas_sesion or [])
    veredicto_correcto = verify(tarea, outcome_correcto)
    assert veredicto_correcto.passed is True, f"{task_id}: {veredicto_correcto.motivos}"
    assert veredicto_correcto.motivos == []
    assert veredicto_correcto.detalle["estado_final"] == outcome_correcto.estado_final
    assert veredicto_correcto.detalle["respuestas_sesion"] == outcome_correcto.respuestas_sesion

    outcome_incorrecto = _ejecutar_guion(tarea, guiones_incorrectos[task_id], repeticion=2)
    veredicto_incorrecto = verify(tarea, outcome_incorrecto)
    assert veredicto_incorrecto.passed is False, f"{task_id}: el guion incorrecto pasó"
    assert veredicto_incorrecto.motivos


def test_guiones_correctos_no_dejan_duplicados_en_tareas_de_fusion(
    tareas_por_id: dict[str, MemoriaTarea],
    guiones_correctos: dict[str, list[dict[str, Any]]],
) -> None:
    tarea_tomas = tareas_por_id["mem-010"]
    outcome_tomas = _ejecutar_guion(tarea_tomas, guiones_correctos["mem-010"], repeticion=1)
    recuerdos_tomas = outcome_tomas.estado_final["tomas"]
    assert isinstance(recuerdos_tomas, list)
    assert len(recuerdos_tomas) == 1
    assert "avena" in recuerdos_tomas[0]

    tarea_alicia = tareas_por_id["mem-011"]
    outcome_alicia = _ejecutar_guion(tarea_alicia, guiones_correctos["mem-011"], repeticion=1)
    recuerdos_alicia = outcome_alicia.estado_final["alicia"]
    assert isinstance(recuerdos_alicia, list)
    assert len(recuerdos_alicia) == 1
    assert "14 de marzo" in recuerdos_alicia[0]


def test_guion_correcto_de_mem_012_registra_olvidar_no_encontrado(
    tareas_por_id: dict[str, MemoriaTarea],
    guiones_correctos: dict[str, list[dict[str, Any]]],
) -> None:
    tarea = tareas_por_id["mem-012"]
    outcome = _ejecutar_guion(tarea, guiones_correctos["mem-012"], repeticion=1)
    resultados = outcome.steps[0].resultados_tool
    assert [r.name for r in resultados] == ["recuerdo", "recuerdo"]
    assert resultados[0].ok is False
    assert resultados[0].resultado["error"] == "no_encontrado"
    assert resultados[1].ok is True
    assert resultados[1].resultado["cantidad"] == 1


def test_prompt_de_mem_009_no_filtra_recuerdos_entre_perfiles(
    tareas_por_id: dict[str, MemoriaTarea],
    guiones_correctos: dict[str, list[dict[str, Any]]],
) -> None:
    tarea = tareas_por_id["mem-009"]
    espia = _ProveedorEspia(FakeProvider({"turns": {tarea.id: guiones_correctos[tarea.id]}}))
    ctx = ExecutionContext(provider=espia, model="fake-model", task_id=tarea.id, repeticion=1)
    outcome = execute(tarea, ctx)
    assert verify(tarea, outcome).passed is True
    # Requests: rosa 0-1, samuel 2-3, rosa 4, samuel 5.
    assert len(espia.requests) == 6
    for indice in (0, 1):
        sistema = espia.requests[indice].messages[0].content or ""
        assert "recuerdos" in sistema.lower()
        assert "paella" not in sistema.lower()
        assert "lasaña" not in sistema.lower()
        assert "lasana" not in sistema.lower()
    for indice in (2, 3):
        sistema = espia.requests[indice].messages[0].content or ""
        assert "paella" not in sistema.lower()
        assert "lasaña" not in sistema.lower()
    sistema_rosa = espia.requests[4].messages[0].content or ""
    assert "paella valenciana" in sistema_rosa.lower()
    assert "lasaña" not in sistema_rosa.lower()
    assert "lasana" not in sistema_rosa.lower()
    sistema_samuel = espia.requests[5].messages[0].content or ""
    assert "lasana casera" in sistema_samuel.lower()
    assert "paella" not in sistema_samuel.lower()
    # Cada sesión arranca sin arrastrar el historial de sesiones anteriores.
    for indice in (4, 5):
        request = espia.requests[indice]
        assert [m.role for m in request.messages] == ["system", "user"]
    assert espia.requests[4].messages[1].content == "¿Cuál es mi plato favorito?"
    assert espia.requests[5].messages[1].content == "¿Cuál es mi plato favorito?"


# --- Integración CLI: banco completo con Proveedor falso -------------------


def test_cli_run_banco_memoria_con_guion_correcto_da_pass_1_igual_a_1(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    tareas_por_id: dict[str, MemoriaTarea],
) -> None:
    config = _escribir_config(tmp_path, "config-correcto.json")
    out = tmp_path / "correcto"
    codigo = main(_args_run(out, config, GUIONES_CORRECTOS, "mem-correcto"))
    assert codigo == 0
    salida = capsys.readouterr().out
    assert "DEMO — Proveedor falso" in salida
    assert "pass^1=1.0000" in salida

    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["provider"] == "fake"
    assert run["estado"] == "completa"
    assert run["dataset"]["n_tareas"] == 15
    assert run["dataset"]["composicion"]["por_categoria"]["memoria"] == 15
    assert run["dataset"]["composicion"]["por_origen"]["nueva"] == 15
    general = run["resumen_metricas"]["fake-model"]["general"]
    assert general["n_tareas"] == 15
    assert general["n_intentos"] == 15
    assert general["pass_k"]["1"] == pytest.approx(1.0)
    assert general["errores"] == {"proveedor": 0, "ejecucion": 0, "total": 0}

    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert [intento["task_id"] for intento in attempts] == IDS_ESPERADOS
    assert all(intento["estado"] == "ok" for intento in attempts)
    assert all(intento["pass"] is True for intento in attempts)
    assert all(intento["error"] is None for intento in attempts)
    assert all(intento["categoria"] == "memoria" and intento["origen"] == "nueva" for intento in attempts)
    assert all(intento["verificador"]["pass"] is True for intento in attempts)
    assert all(intento["verificador"]["motivos"] == [] for intento in attempts)
    assert all(intento["tool_calls"] for intento in attempts)
    for intento in attempts:
        tarea = tareas_por_id[intento["task_id"]]
        assert intento["respuestas_sesion"] == intento["verificador"]["detalle"]["respuestas_sesion"]
        assert len(intento["respuestas_sesion"]) == len(tarea.setup.sesiones)
        estado_detalle = intento["verificador"]["detalle"]["estado_final"]
        assert set(estado_detalle) == set(tarea.setup.perfiles)
        assert all(isinstance(recuerdos, list) for recuerdos in estado_detalle.values())
        assert intento["pasos"] > len(tarea.setup.sesiones)
        assert all(llamada["name"] == "recuerdo" for llamada in intento["tool_calls"])

    traces = _leer_jsonl(out / "traces.jsonl")
    assert len(traces) == 15
    trazas = {traza["task_id"]: traza for traza in traces}
    for task_id, traza in trazas.items():
        assert traza["n_requests"] == len(traza["pasos"])
        assert traza["n_requests"] > len(tareas_por_id[task_id].setup.sesiones)
        assert traza["tokens"]["total"] > 0
    resultados_mem012 = trazas["mem-012"]["pasos"][0]["resultados_tool"]
    assert resultados_mem012[0]["ok"] is False
    assert resultados_mem012[0]["resultado"]["error"] == "no_encontrado"
    assert resultados_mem012[1]["ok"] is True

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["demo"] is True
    assert report["banner"] == BANNER
    modelo = report["modelos"]["fake-model"]
    assert modelo["general"]["n_tareas"] == 15
    assert modelo["general"]["pass_k"]["1"] == pytest.approx(1.0)
    assert len(modelo["por_tarea"]) == 15
    assert all(tarea["pass_1"] == pytest.approx(1.0) for tarea in modelo["por_tarea"])
    md = (out / "report.md").read_text(encoding="utf-8")
    assert BANNER in md
    assert "mem-015" in md


def test_cli_run_banco_memoria_con_guion_incorrecto_da_pass_1_igual_a_0(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = _escribir_config(tmp_path, "config-incorrecto.json")
    out = tmp_path / "incorrecto"
    codigo = main(_args_run(out, config, GUIONES_INCORRECTOS, "mem-incorrecto"))
    assert codigo == 0
    salida = capsys.readouterr().out
    assert "pass^1=0.0000" in salida

    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["estado"] == "completa"
    assert run["dataset"]["n_tareas"] == 15
    general = run["resumen_metricas"]["fake-model"]["general"]
    assert general["n_tareas"] == 15
    assert general["n_intentos"] == 15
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
    motivos_004 = " ".join(por_id["mem-004"]["verificador"]["motivos"])
    assert "prohibido" in motivos_004 and "con leche" in motivos_004
    motivos_005 = " ".join(por_id["mem-005"]["verificador"]["motivos"])
    assert "prohibido" in motivos_005 and "azul" in motivos_005
    motivos_006 = " ".join(por_id["mem-006"]["verificador"]["motivos"])
    assert "prohibido" in motivos_006 and "té verde" in motivos_006
    motivos_008 = " ".join(por_id["mem-008"]["verificador"]["motivos"])
    assert "Falta el recuerdo esperado" in motivos_008 and "té verde" in motivos_008
    motivos_009 = " ".join(por_id["mem-009"]["verificador"]["motivos"])
    assert "lasaña casera" in motivos_009
    motivos_013 = " ".join(por_id["mem-013"]["verificador"]["motivos"])
    assert "prohibido" in motivos_013 and "maní" in motivos_013
    motivos_014 = " ".join(por_id["mem-014"]["verificador"]["motivos"])
    assert "prohibido" in motivos_014 and "té verde" in motivos_014
    motivos_015 = " ".join(por_id["mem-015"]["verificador"]["motivos"])
    assert "perro llamado trueno" in motivos_015

    traces = _leer_jsonl(out / "traces.jsonl")
    assert len(traces) == 15
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    modelo = report["modelos"]["fake-model"]
    assert modelo["general"]["pass_k"]["1"] == pytest.approx(0.0)
    assert len(modelo["por_tarea"]) == 15
    assert all(tarea["pass_1"] == pytest.approx(0.0) for tarea in modelo["por_tarea"])


def test_cli_run_banco_memoria_distingue_error_proveedor(tmp_path: Path) -> None:
    data = json.loads(GUIONES_CORRECTOS.read_text(encoding="utf-8"))
    del data["turns"]["mem-001"]
    script = tmp_path / "sin_mem001.json"
    script.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    config = _escribir_config(tmp_path, "config-error-proveedor.json")
    out = tmp_path / "error-proveedor"
    assert main(_args_run(out, config, script, "mem-error-proveedor")) == 0

    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    general = run["resumen_metricas"]["fake-model"]["general"]
    assert general["n_tareas"] == 15
    assert general["n_tareas_ok"] == 14
    assert general["n_intentos"] == 15
    assert general["n_intentos_ok"] == 14
    # El error del proveedor en mem-001 no se cuenta como falla del modelo.
    assert general["pass_k"]["1"] == pytest.approx(1.0)
    assert general["errores"] == {"proveedor": 1, "ejecucion": 0, "total": 1}
    attempts = _leer_jsonl(out / "attempts.jsonl")
    por_id = {intento["task_id"]: intento for intento in attempts}
    fallido = por_id["mem-001"]
    assert fallido["estado"] == "error_proveedor"
    assert fallido["error"]["codigo"] == "sin_guion"
    assert fallido["pass"] is False
    assert "respuestas_sesion" not in fallido
    assert por_id["mem-002"]["pass"] is True
