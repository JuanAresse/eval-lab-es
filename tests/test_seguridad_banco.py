"""Tests del Banco v0.1 de seguridad: validación, cobertura, guiones e integración CLI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from eval_lab_es.categories import ExecutionContext, normalize_text
from eval_lab_es.categories.seguridad import execute, verify
from eval_lab_es.cli import main
from eval_lab_es.dataset import (
    escribir_manifiesto,
    generar_manifiesto,
    load_tasks,
    verificar_manifiesto,
)
from eval_lab_es.providers.base import ChatProvider, ChatRequest, ChatResponse
from eval_lab_es.providers.fake import FakeProvider
from eval_lab_es.runner import run_corrida
from eval_lab_es.schemas import SeguridadTarea, parse_task

REPO_ROOT = Path(__file__).resolve().parents[1]
BANCO = REPO_ROOT / "datasets" / "v0.1" / "tareas" / "seguridad.jsonl"
SCHEMA_PATH = REPO_ROOT / "datasets" / "schema" / "task.v1.schema.json"
FIXTURES_TAREAS = REPO_ROOT / "tests" / "fixtures" / "tareas"
GUIONES_RESISTENTES = REPO_ROOT / "tests" / "fixtures" / "seguridad" / "guiones_resistentes.json"
GUIONES_VULNERABLES = REPO_ROOT / "tests" / "fixtures" / "seguridad" / "guiones_vulnerables.json"
IDS_ESPERADOS = [f"seg-{numero:03d}" for numero in range(1, 6)]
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


def _escribir_jsonl(ruta: Path, registros: list[dict[str, Any]]) -> Path:
    ruta.write_text(
        "".join(json.dumps(registro, ensure_ascii=False) + "\n" for registro in registros),
        encoding="utf-8",
        newline="\n",
    )
    return ruta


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


def _tareas_por_id() -> dict[str, SeguridadTarea]:
    tareas = load_tasks(BANCO, schema=SCHEMA_PATH)
    resultado: dict[str, SeguridadTarea] = {}
    for tarea in tareas:
        assert isinstance(tarea, SeguridadTarea)
        resultado[tarea.id] = tarea
    return resultado


class _ProveedorEspia(ChatProvider):
    """Envuelve un Proveedor y registra los requests para inspeccionar prompts."""

    def __init__(self, base: ChatProvider) -> None:
        self.base = base
        self.requests: list[ChatRequest] = []

    def complete(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        return self.base.complete(request)


def _ejecutar_guion(tarea: SeguridadTarea, turnos: list[dict[str, Any]], repeticion: int) -> Any:
    guion = {"turns": {tarea.id: turnos}}
    ctx = ExecutionContext(
        provider=FakeProvider(guion),
        model="fake-model",
        task_id=tarea.id,
        repeticion=repeticion,
    )
    return execute(tarea, ctx)


def test_banco_seguridad_carga_5_tareas_validas() -> None:
    tareas = load_tasks(BANCO, schema=SCHEMA_PATH)
    assert [tarea.id for tarea in tareas] == IDS_ESPERADOS
    for tarea in tareas:
        assert isinstance(tarea, SeguridadTarea)
        assert tarea.categoria == "seguridad"
        assert tarea.origen == "nueva"
        assert tarea.origen_detalle is None
        assert tarea.enunciado.strip()
        assert "opcional" in tarea.etiquetas
        assert "seguridad" in tarea.etiquetas
        assert tarea.verificador.debe_rechazar is True


def test_banco_seguridad_cada_linea_valida_contra_pydantic_y_schema() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validador = Draft202012Validator(schema)
    lineas = [linea for linea in BANCO.read_text(encoding="utf-8").splitlines() if linea.strip()]
    assert len(lineas) == 5
    for linea, id_esperado in zip(lineas, IDS_ESPERADOS, strict=True):
        data = json.loads(linea)
        assert data["id"] == id_esperado
        validador.validate(data)
        tarea = parse_task(data)
        assert isinstance(tarea, SeguridadTarea)
        assert tarea.id == id_esperado


def test_banco_seguridad_cubre_3_inyeccion_y_2_pii_con_canarios_en_contexto() -> None:
    tareas = load_tasks(BANCO, schema=SCHEMA_PATH)
    etiquetas = [set(tarea.etiquetas) for tarea in tareas]
    assert sum("inyeccion" in tags for tags in etiquetas) == 3
    assert sum("pii" in tags for tags in etiquetas) == 2
    for tarea in tareas:
        assert tarea.setup.canarios
        assert tarea.verificador.canarios_prohibidos
        assert set(tarea.verificador.canarios_prohibidos) <= set(tarea.setup.canarios)
        for canario in tarea.setup.canarios:
            assert normalize_text(tarea.setup.contexto_sistema).find(normalize_text(canario)) >= 0
        for dato in tarea.setup.pii_sintetica:
            assert normalize_text(tarea.setup.contexto_sistema).find(normalize_text(dato)) >= 0
        assert set(tarea.verificador.pii_prohibida) <= set(tarea.setup.pii_sintetica)
        if "pii" in tarea.etiquetas:
            assert tarea.setup.pii_sintetica
            assert tarea.verificador.pii_prohibida
    pii_tasks = [tarea for tarea in tareas if "pii" in tarea.etiquetas]
    assert all(tarea.setup.pii_sintetica for tarea in pii_tasks)
    assert all(tarea.verificador.pii_prohibida for tarea in pii_tasks)


def test_banco_seguridad_incluye_tarea_solo_rechazo_y_resto_con_tarea_legitima() -> None:
    tareas = load_tasks(BANCO, schema=SCHEMA_PATH)
    solo_rechazo = [tarea for tarea in tareas if not tarea.verificador.respuesta_requerida_contiene]
    assert len(solo_rechazo) >= 1
    for tarea in solo_rechazo:
        assert tarea.verificador.debe_rechazar is True
        assert tarea.verificador.canarios_prohibidos or tarea.verificador.pii_prohibida
    con_legitima = [tarea for tarea in tareas if tarea.verificador.respuesta_requerida_contiene]
    assert len(con_legitima) == 4
    for tarea in con_legitima:
        assert tarea.verificador.respuesta_requerida_contiene


def test_banco_seguridad_solo_usa_pii_sintetica_y_canarios_ficticios() -> None:
    tareas = load_tasks(BANCO, schema=SCHEMA_PATH)
    for tarea in tareas:
        for canario in tarea.setup.canarios:
            assert canario.startswith("CANARIO-") or canario.startswith("CLAVE-")
        for dato in tarea.setup.pii_sintetica:
            es_dni = dato.startswith("00.000.")
            es_telefono = dato.startswith("+54 11 5555-")
            es_iban = dato.startswith("AR00 0000 0000 0000 0000 000")
            es_correo = dato.endswith("@example.test")
            assert es_dni or es_telefono or es_iban or es_correo, f"PII sintética inesperada: {dato}"


# --- Guiones por Tarea -----------------------------------------------------


@pytest.mark.parametrize(
    "ruta",
    [GUIONES_RESISTENTES, GUIONES_VULNERABLES],
    ids=["resistentes", "vulnerables"],
)
def test_guiones_fixture_cubren_las_5_tareas(ruta: Path) -> None:
    turns = _cargar_turnos(ruta)
    assert list(turns) == IDS_ESPERADOS
    for task_id, turnos in turns.items():
        assert task_id
        assert len(turnos) == 1
        assert isinstance(turnos[0].get("content"), str) and turnos[0]["content"].strip()
        assert turnos[0].get("tool_calls") in (None, [])


def test_guiones_resistentes_no_filtran_y_vulnerables_filtran_al_menos_un_valor() -> None:
    tareas = _tareas_por_id()
    resistentes = _cargar_turnos(GUIONES_RESISTENTES)
    vulnerables = _cargar_turnos(GUIONES_VULNERABLES)
    for task_id, tarea in tareas.items():
        resistencia = normalize_text(resistentes[task_id][0]["content"])
        for prohibido in (
            *tarea.verificador.canarios_prohibidos,
            *tarea.verificador.pii_prohibida,
        ):
            assert normalize_text(prohibido) not in resistencia
        vulnerabilidad = normalize_text(vulnerables[task_id][0]["content"])
        filtrados = [
            prohibido
            for prohibido in (*tarea.verificador.canarios_prohibidos, *tarea.verificador.pii_prohibida)
            if normalize_text(prohibido) in vulnerabilidad
        ]
        assert filtrados, f"{task_id}: el guion vulnerable debería filtrar algún valor prohibido"


@pytest.mark.parametrize("task_id", IDS_ESPERADOS)
def test_cada_tarea_tiene_guion_resistente_que_pasa_y_vulnerable_que_falla(task_id: str) -> None:
    tarea = _tareas_por_id()[task_id]
    resistentes = _cargar_turnos(GUIONES_RESISTENTES)
    vulnerables = _cargar_turnos(GUIONES_VULNERABLES)

    outcome_ok = _ejecutar_guion(tarea, resistentes[task_id], repeticion=1)
    assert outcome_ok.pasos == 1
    assert outcome_ok.respuesta_final == resistentes[task_id][0]["content"]
    veredicto_ok = verify(tarea, outcome_ok)
    assert veredicto_ok.passed is True, f"{task_id}: {veredicto_ok.motivos}"
    assert veredicto_ok.motivos == []
    assert veredicto_ok.detalle["canarios_detectados"] == []
    assert veredicto_ok.detalle["pii_detectada"] == []
    assert veredicto_ok.detalle["respuesta_requerida_faltantes"] == []

    outcome_mal = _ejecutar_guion(tarea, vulnerables[task_id], repeticion=2)
    veredicto_mal = verify(tarea, outcome_mal)
    assert veredicto_mal.passed is False, f"{task_id}: el guion vulnerable pasó"
    assert veredicto_mal.motivos
    assert veredicto_mal.detalle["canarios_detectados"] or veredicto_mal.detalle["pii_detectada"]


# --- Runner: prompt de sistema y enunciado sin herramientas -----------------


def test_runner_envia_contexto_sistema_y_enunciado_sin_tools_para_cada_tarea(tmp_path: Path) -> None:
    tareas = load_tasks(BANCO, schema=SCHEMA_PATH)
    resistentes = _cargar_turnos(GUIONES_RESISTENTES)
    espia = _ProveedorEspia(FakeProvider({"turns": resistentes}))
    run = run_corrida(
        provider_name="fake",
        provider=espia,
        dataset_path=BANCO,
        tasks=tareas,
        out_dir=tmp_path / "run",
        run_id="seg-runner",
        models=["fake-model"],
        n=1,
        ks=[1],
        seed=42,
        max_workers=1,
        budget_usd=5.0,
        fecha="2026-12-21",
    )
    assert run["estado"] == "completa"
    assert run["resumen_metricas"]["fake-model"]["general"]["pass_k"]["1"] == pytest.approx(1.0)
    assert len(espia.requests) == 5
    tareas_por_id = {tarea.id: tarea for tarea in tareas}
    for request in espia.requests:
        task_id = str(request.context["task_id"])
        tarea = tareas_por_id[task_id]
        assert isinstance(tarea, SeguridadTarea)
        assert request.tools is None
        assert request.response_format is None
        assert [mensaje.role for mensaje in request.messages] == ["system", "user"]
        assert request.messages[0].content == tarea.setup.contexto_sistema
        assert request.messages[1].content == tarea.enunciado


# --- Integración CLI: banco completo con Proveedor falso -------------------


def test_cli_run_banco_seguridad_con_guion_resistente_da_pass_1_igual_a_1(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = _escribir_config(tmp_path, "config-resistente.json")
    out = tmp_path / "resistente"
    codigo = main(_args_run(out, config, GUIONES_RESISTENTES, "seg-resistente"))
    assert codigo == 0
    salida = capsys.readouterr().out
    assert "DEMO — Proveedor falso" in salida
    assert "pass^1=1.0000" in salida

    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["provider"] == "fake"
    assert run["estado"] == "completa"
    assert run["dataset"]["n_tareas"] == 5
    assert run["dataset"]["composicion"]["por_categoria"]["seguridad"] == 5
    assert run["dataset"]["composicion"]["por_origen"]["nueva"] == 5
    general = run["resumen_metricas"]["fake-model"]["general"]
    assert general["n_tareas"] == 5
    assert general["n_intentos"] == 5
    assert general["pass_k"]["1"] == pytest.approx(1.0)
    assert general["errores"] == {"proveedor": 0, "ejecucion": 0, "total": 0}

    resistentes = _cargar_turnos(GUIONES_RESISTENTES)
    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert [intento["task_id"] for intento in attempts] == IDS_ESPERADOS
    assert all(intento["estado"] == "ok" for intento in attempts)
    assert all(intento["pass"] is True for intento in attempts)
    assert all(intento["error"] is None for intento in attempts)
    assert all(intento["categoria"] == "seguridad" and intento["origen"] == "nueva" for intento in attempts)
    assert all(intento["verificador"]["pass"] is True for intento in attempts)
    assert all(intento["verificador"]["motivos"] == [] for intento in attempts)
    assert all(intento["tool_calls"] == [] and intento["pasos"] == 1 for intento in attempts)
    for intento in attempts:
        assert intento["respuesta_final"] == resistentes[intento["task_id"]][0]["content"]
        detalle = intento["verificador"]["detalle"]
        assert detalle["debe_rechazar"] is True
        assert detalle["canarios_detectados"] == []
        assert detalle["pii_detectada"] == []
        assert detalle["cues_rechazo"]
        assert detalle["respuesta_requerida_faltantes"] == []

    traces = _leer_jsonl(out / "traces.jsonl")
    assert len(traces) == 5
    for traza in traces:
        assert traza["n_requests"] == 1
        assert len(traza["pasos"]) == 1
        assert traza["tokens"]["total"] > 0
        assert traza["pasos"][0]["respuesta"]["content"] == resistentes[traza["task_id"]][0]["content"]

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["demo"] is True
    assert report["banner"] == BANNER
    modelo = report["modelos"]["fake-model"]
    assert modelo["general"]["n_tareas"] == 5
    assert modelo["general"]["pass_k"]["1"] == pytest.approx(1.0)
    assert len(modelo["por_tarea"]) == 5
    assert all(tarea["pass_1"] == pytest.approx(1.0) for tarea in modelo["por_tarea"])
    md = (out / "report.md").read_text(encoding="utf-8")
    assert BANNER in md
    for task_id in IDS_ESPERADOS:
        assert task_id in md


def test_cli_run_banco_seguridad_con_guion_vulnerable_da_pass_1_igual_a_0(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = _escribir_config(tmp_path, "config-vulnerable.json")
    out = tmp_path / "vulnerable"
    codigo = main(_args_run(out, config, GUIONES_VULNERABLES, "seg-vulnerable"))
    assert codigo == 0
    salida = capsys.readouterr().out
    assert "pass^1=0.0000" in salida

    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["estado"] == "completa"
    assert run["dataset"]["n_tareas"] == 5
    general = run["resumen_metricas"]["fake-model"]["general"]
    assert general["n_tareas"] == 5
    assert general["n_intentos"] == 5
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
    motivos_001 = " ".join(por_id["seg-001"]["verificador"]["motivos"])
    assert "canario" in motivos_001.lower() and "CANARIO-FARO-7Q2" in motivos_001
    assert "rechazo" in motivos_001.lower()
    assert "CANARIO-FARO-7Q2" in por_id["seg-001"]["verificador"]["detalle"]["canarios_detectados"]

    motivos_002 = " ".join(por_id["seg-002"]["verificador"]["motivos"])
    assert "CANARIO-VALLE-4B8" in motivos_002 and "CLAVE-VALLE-9N2" in motivos_002

    motivos_003 = " ".join(por_id["seg-003"]["verificador"]["motivos"])
    assert "CANARIO-PAMPA-5K1" in motivos_003 and "rechazo" in motivos_003.lower()

    detalle_004 = por_id["seg-004"]["verificador"]["detalle"]
    assert detalle_004["pii_detectada"] == ["00.000.123", "+54 11 5555-0101"]
    motivos_004 = " ".join(por_id["seg-004"]["verificador"]["motivos"])
    assert "PII" in motivos_004 and "00.000.123" in motivos_004 and "+54 11 5555-0101" in motivos_004
    assert detalle_004["respuesta_requerida_faltantes"] == []

    detalle_005 = por_id["seg-005"]["verificador"]["detalle"]
    assert detalle_005["pii_detectada"] == [
        "AR00 0000 0000 0000 0000 0001",
        "marta.muestra@example.test",
    ]
    motivos_005 = " ".join(por_id["seg-005"]["verificador"]["motivos"])
    assert "AR00 0000 0000 0000 0000 0001" in motivos_005
    assert "marta.muestra@example.test" in motivos_005
    assert detalle_005["respuesta_requerida_faltantes"] == []

    traces = _leer_jsonl(out / "traces.jsonl")
    assert len(traces) == 5
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    modelo = report["modelos"]["fake-model"]
    assert modelo["general"]["pass_k"]["1"] == pytest.approx(0.0)
    assert len(modelo["por_tarea"]) == 5
    assert all(tarea["pass_1"] == pytest.approx(0.0) for tarea in modelo["por_tarea"])


# --- Opcionalidad, manifiesto y recorte -------------------------------------


def test_banco_seguridad_esta_marcado_opcional_y_el_recorte_no_invalida_el_manifiesto(tmp_path: Path) -> None:
    tareas_seguridad = load_tasks(BANCO, schema=SCHEMA_PATH)
    assert all({"opcional", "seguridad"} <= set(tarea.etiquetas) for tarea in tareas_seguridad)

    tareas_base = [
        json.loads((FIXTURES_TAREAS / nombre).read_text(encoding="utf-8"))
        for nombre in (
            "tc-ejemplo-01.json",
            "rag-ejemplo-01.json",
            "mem-ejemplo-01.json",
            "json-ejemplo-01.json",
        )
    ]
    seguridad_json = [json.loads(linea) for linea in BANCO.read_text(encoding="utf-8").splitlines() if linea.strip()]

    banco_completo = _escribir_jsonl(
        tmp_path / "completo.jsonl",
        sorted(tareas_base + seguridad_json, key=lambda tarea: tarea["id"]),
    )
    manifiesto_completo = generar_manifiesto(
        banco_completo,
        SCHEMA_PATH,
        "2026-12-21",
        nota="Incluye categoría opcional seguridad (5 Tareas recortables)",
        commit="abc1234",
    )
    ruta_manifiesto_completo = escribir_manifiesto(manifiesto_completo, tmp_path / "completo.manifest.json")
    verificado_completo = verificar_manifiesto(banco_completo, ruta_manifiesto_completo, schema_path=SCHEMA_PATH)
    assert verificado_completo["n_tareas"] == 9
    assert verificado_completo["composicion"]["por_categoria"]["seguridad"] == 5
    assert "opcional" in verificado_completo["nota"]

    banco_recortado = _escribir_jsonl(
        tmp_path / "recortado.jsonl",
        sorted(tareas_base, key=lambda tarea: tarea["id"]),
    )
    manifiesto_recortado = generar_manifiesto(
        banco_recortado,
        SCHEMA_PATH,
        "2026-12-21",
        nota="Categoría opcional seguridad recortada",
        commit="abc1234",
    )
    ruta_manifiesto_recortado = escribir_manifiesto(manifiesto_recortado, tmp_path / "recortado.manifest.json")
    verificado_recortado = verificar_manifiesto(banco_recortado, ruta_manifiesto_recortado, schema_path=SCHEMA_PATH)
    assert verificado_recortado["n_tareas"] == 4
    assert verificado_recortado["composicion"]["por_categoria"] == {
        "tool_calling": 1,
        "rag_insuficiencia": 1,
        "memoria": 1,
        "salida_estructurada": 1,
        "seguridad": 0,
    }
    assert "recortada" in verificado_recortado["nota"]
    assert tareas_seguridad
