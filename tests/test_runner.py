"""Tests del runner: derivación de semillas, errores de proveedor y presupuesto."""

import hashlib
import json
import threading
from pathlib import Path
from typing import Any

import pytest

from eval_lab_es.dataset import load_tasks
from eval_lab_es.providers.base import ChatProvider, ChatRequest, ChatResponse
from eval_lab_es.providers.fake import FakeProvider
from eval_lab_es.runner import derive_seed, run_corrida

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_BANCO = REPO_ROOT / "datasets" / "demo" / "banco.jsonl"


def test_derive_seed_sigue_formula_sha256() -> None:
    esperado = int(hashlib.sha256(b"42:tc-demo-clima-01:1").hexdigest()[:8], 16)
    assert derive_seed(42, "tc-demo-clima-01", 1) == esperado
    assert derive_seed(42, "tc-demo-clima-01", 2) != esperado
    assert derive_seed(43, "tc-demo-clima-01", 1) != esperado
    assert derive_seed(42, "tc-demo-clima-02", 1) != esperado
    assert 0 <= esperado < 2**32


def _correr(tmp_path: Path, scripts: dict[str, Any], **overrides: Any) -> tuple[dict[str, Any], Path]:
    if "tasks" in overrides:
        tasks = overrides.pop("tasks")
    else:
        tasks = load_tasks(DEMO_BANCO)
    parametros: dict[str, Any] = {
        "provider_name": "fake",
        "provider": FakeProvider(scripts),
        "dataset_path": DEMO_BANCO,
        "tasks": tasks,
        "out_dir": tmp_path / "run",
        "run_id": "r1",
        "models": ["fake-model"],
        "n": 1,
        "ks": [1],
        "seed": 42,
        "max_workers": 1,
        "budget_usd": 5.0,
        "fecha": "2026-12-21",
    }
    parametros.update(overrides)
    run = run_corrida(**parametros)
    return run, parametros["out_dir"]


def _leer_jsonl(ruta: Path) -> list[dict[str, Any]]:
    return [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()]


def test_intento_con_sin_guion_se_registra_como_error_proveedor(tmp_path: Path) -> None:
    run, out = _correr(tmp_path, {"turns": {"otra-tarea": [{"content": "x"}]}})
    assert run["estado"] == "completa"
    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert len(attempts) == 1
    intento = attempts[0]
    assert intento["estado"] == "error_proveedor"
    assert intento["error"]["codigo"] == "sin_guion"
    assert "tc-demo-clima-01" in intento["error"]["mensaje"]
    assert intento["pass"] is False
    assert intento["verificador"]["pass"] is False
    assert intento["verificador"]["motivos"]
    assert intento["respuesta_final"] == ""
    assert intento["tool_calls"] == []
    assert intento["pasos"] == 0
    assert intento["tokens"] == {"prompt": 0, "completion": 0, "total": 0}
    assert intento["latencia_ms"] is None
    assert intento["costo_usd"] is None
    assert intento["provider_usage"] == []
    assert intento["juez"] is None

    traces = _leer_jsonl(out / "traces.jsonl")
    assert len(traces) == 1
    assert traces[0]["trace_id"] == intento["trace_id"]
    assert traces[0]["n_requests"] == 0
    assert traces[0]["pasos"] == []
    assert traces[0]["latencia_ms"] is None
    assert traces[0]["tokens"] == {"prompt": 0, "completion": 0, "total": 0}


def test_guion_agotado_a_mitad_de_intento_conserva_traza_parcial(tmp_path: Path) -> None:
    scripts = {
        "turns": {
            "tc-demo-clima-01": [
                {"content": None, "tool_calls": [{"name": "consultar_clima", "arguments": {"ciudad": "Madrid"}}]}
            ]
        }
    }
    run, out = _correr(tmp_path, scripts)
    intento = _leer_jsonl(out / "attempts.jsonl")[0]
    assert run["estado"] == "completa"
    assert intento["estado"] == "error_proveedor"
    assert intento["error"]["codigo"] == "guion_agotado"
    assert intento["pass"] is False
    assert intento["pasos"] == 1
    assert intento["tokens"]["prompt"] > 0
    assert intento["costo_usd"] == 0.0
    assert intento["latencia_ms"] == 0.0

    trace = _leer_jsonl(out / "traces.jsonl")[0]
    assert trace["trace_id"] == intento["trace_id"]
    assert trace["n_requests"] == 1
    assert trace["pasos"][0]["respuesta"]["tool_calls"][0]["name"] == "consultar_clima"
    assert trace["pasos"][0]["raw"]["fake"] is True
    assert trace["veredicto"] == {"pass": False, "motivos": intento["verificador"]["motivos"]}
    assert intento["estado_final"] == {}
    assert intento["tipo_rag"] is None
    assert intento["etiquetas"] == ["demo", "clima", "calendario"]


def test_presupuesto_cero_marca_incompleta_y_escribe_artefactos(tmp_path: Path) -> None:
    scripts = {"turns": {"tc-demo-clima-01": [{"content": "no", "tool_calls": []}]}}
    run, out = _correr(tmp_path, scripts, n=2, ks=[1, 2], budget_usd=0.0, max_workers=2)
    assert run["estado"] == "incompleta_por_presupuesto"
    assert "presupuesto" in (run["motivo_cierre"] or "")
    assert "omitidos: 2" in (run["motivo_cierre"] or "")
    assert run["resumen_metricas"]["fake-model"]["general"]["n_intentos"] == 0
    assert run["costo_total_usd"] is None
    assert (out / "run.json").is_file()
    assert (out / "attempts.jsonl").read_text(encoding="utf-8") == ""
    assert (out / "traces.jsonl").read_text(encoding="utf-8") == ""
    assert (out / "report.json").is_file()
    assert (out / "report.md").is_file()


def test_presupuesto_por_modelo_agotado(tmp_path: Path) -> None:
    scripts = {"turns": {"tc-demo-clima-01": [{"content": "no", "tool_calls": []}]}}
    run, _out = _correr(tmp_path, scripts, budget_usd=None, budget_per_model_usd=0.0)
    assert run["estado"] == "incompleta_por_presupuesto"
    assert "modelo 'fake-model'" in (run["motivo_cierre"] or "")


@pytest.mark.parametrize(
    ("overrides", "fragmento"),
    [
        ({"tasks": []}, "Banco de tareas está vacío"),
        ({"models": []}, "al menos un modelo"),
        ({"models": ["a", "a"]}, "duplicados"),
        ({"n": 0}, "n debe ser"),
        ({"n": 1, "ks": [2]}, "k=2"),
        ({"ks": []}, "al menos un valor de k"),
        ({"max_workers": 0}, "max_workers"),
        ({"budget_usd": -1.0}, "budget_usd"),
        ({"judge_mode": "siempre"}, "judge_mode"),
        ({"provider_name": "otro"}, "Proveedor desconocido"),
        ({"fecha": "21/12/2026"}, "Fecha ISO inválida"),
    ],
)
def test_run_corrida_valida_parametros(tmp_path: Path, overrides: dict[str, Any], fragmento: str) -> None:
    scripts = {"turns": {"tc-demo-clima-01": [{"content": "no", "tool_calls": []}]}}
    with pytest.raises(ValueError, match=fragmento):
        _correr(tmp_path, scripts, **overrides)
    assert not (tmp_path / "run").exists()


class _ProveedorLentoRapido(ChatProvider):
    """Proveedor de prueba: el modelo 'lento' espera un evento y el 'rapido' responde ya."""

    def __init__(
        self,
        *,
        liberar_lento: threading.Event,
        rapido_dos_llamadas: threading.Event | None = None,
    ) -> None:
        self._liberar_lento = liberar_lento
        self._rapido_dos_llamadas = rapido_dos_llamadas
        self._lock = threading.Lock()
        self.llamadas: list[tuple[str, str, int]] = []
        self.llamadas_rapidas = 0

    def complete(self, request: ChatRequest) -> ChatResponse:
        tarea = str(request.context.get("task_id"))
        repeticion = int(request.context.get("repeticion", 1))
        with self._lock:
            self.llamadas.append((request.model, tarea, repeticion))
            if request.model == "rapido":
                self.llamadas_rapidas += 1
                if self.llamadas_rapidas == 2 and self._rapido_dos_llamadas is not None:
                    self._rapido_dos_llamadas.set()
        if request.model == "lento":
            assert self._liberar_lento.wait(timeout=10.0), "el test no liberó el modelo lento"
        return ChatResponse(
            content="respuesta sin herramientas",
            prompt_tokens=3,
            completion_tokens=2,
            total_tokens=5,
            latency_ms=0.0,
            cost_usd=0.0,
        )


def test_runner_no_se_bloquea_head_of_line_y_ordena_artefactos(tmp_path: Path) -> None:
    tarea_base = load_tasks(DEMO_BANCO)[0]
    tareas = [
        tarea_base.model_copy(update={"id": "tc-demo-clima-01"}),
        tarea_base.model_copy(update={"id": "tc-demo-clima-02"}),
    ]
    liberar = threading.Event()
    dos_rapidas = threading.Event()
    proveedor = _ProveedorLentoRapido(liberar_lento=liberar, rapido_dos_llamadas=dos_rapidas)
    out = tmp_path / "concurrente"
    resultado: dict[str, Any] = {}
    errores: list[BaseException] = []

    def ejecutar() -> None:
        try:
            resultado["run"] = run_corrida(
                provider_name="fake",
                provider=proveedor,
                dataset_path=DEMO_BANCO,
                tasks=tareas,
                out_dir=out,
                run_id="r-intercalado",
                models=["lento", "rapido"],
                n=1,
                ks=[1],
                seed=42,
                max_workers=3,
                budget_usd=None,
                fecha="2026-12-21",
            )
        except BaseException as exc:  # noqa: BLE001 - se re-lanza en el hilo principal
            errores.append(exc)

    hilo = threading.Thread(target=ejecutar, daemon=True)
    hilo.start()
    try:
        # Con el modelo lento bloqueado, el rápido debe completar y liberar lugar para
        # sus dos Tareas (con drenado FIFO la segunda llamada rápida no llegaría).
        assert dos_rapidas.wait(timeout=5.0), "el modelo rápido no progresó mientras el lento estaba bloqueado"
        assert not liberar.is_set()
        assert proveedor.llamadas_rapidas == 2
    finally:
        liberar.set()
        hilo.join(timeout=15.0)
    assert not hilo.is_alive()
    assert not errores
    run = resultado["run"]
    assert run["estado"] == "completa"

    attempts = _leer_jsonl(out / "attempts.jsonl")
    traces = _leer_jsonl(out / "traces.jsonl")
    esperado = [
        ("lento", "tc-demo-clima-01", 1),
        ("lento", "tc-demo-clima-02", 1),
        ("rapido", "tc-demo-clima-01", 1),
        ("rapido", "tc-demo-clima-02", 1),
    ]
    assert [(a["modelo"], a["task_id"], a["repeticion"]) for a in attempts] == esperado
    assert [t["trace_id"] for t in traces] == [a["trace_id"] for a in attempts]
    assert [a["trace_id"] for a in attempts] == [
        f"r-intercalado:{modelo}:{task_id}:{repeticion}" for modelo, task_id, repeticion in esperado
    ]
    assert all(a["estado"] == "ok" for a in attempts)

    # Mismos bytes que la misma corrida con respuestas inmediatas (mismo max_workers/config):
    # el orden de finalización no altera run.json, JSONL ni reporte.
    liberar_rapido = threading.Event()
    liberar_rapido.set()
    proveedor_inmediato = _ProveedorLentoRapido(liberar_lento=liberar_rapido)
    out_inmediato = tmp_path / "inmediato"
    run_inmediato = run_corrida(
        provider_name="fake",
        provider=proveedor_inmediato,
        dataset_path=DEMO_BANCO,
        tasks=tareas,
        out_dir=out_inmediato,
        run_id="r-intercalado",
        models=["lento", "rapido"],
        n=1,
        ks=[1],
        seed=42,
        max_workers=3,
        budget_usd=None,
        fecha="2026-12-21",
    )
    assert run_inmediato["estado"] == "completa"
    for nombre in ("run.json", "attempts.jsonl", "traces.jsonl", "report.json", "report.md"):
        assert (out / nombre).read_bytes() == (out_inmediato / nombre).read_bytes(), nombre


class _ProveedorConCostoFijo(ChatProvider):
    """Proveedor de prueba con costo fijo por modelo y registro de llamadas."""

    def __init__(self, costos_por_modelo: dict[str, float]) -> None:
        self._costos = dict(costos_por_modelo)
        self._lock = threading.Lock()
        self.llamadas: list[tuple[str, str, int]] = []

    def complete(self, request: ChatRequest) -> ChatResponse:
        with self._lock:
            self.llamadas.append(
                (request.model, str(request.context.get("task_id")), int(request.context.get("repeticion", 1)))
            )
        return ChatResponse(
            content="respuesta sin herramientas",
            prompt_tokens=1,
            completion_tokens=1,
            total_tokens=2,
            latency_ms=0.0,
            cost_usd=self._costos[request.model],
        )


def test_runner_presupuesto_por_modelo_con_planes_intercalados(tmp_path: Path) -> None:
    tareas = load_tasks(DEMO_BANCO)
    proveedor = _ProveedorConCostoFijo({"modelo-a": 0.6, "modelo-b": 0.1})
    out = tmp_path / "presupuesto-modelo"
    run = run_corrida(
        provider_name="fake",
        provider=proveedor,
        dataset_path=DEMO_BANCO,
        tasks=tareas,
        out_dir=out,
        run_id="r-presupuesto-modelo",
        models=["modelo-a", "modelo-b"],
        n=2,
        ks=[1, 2],
        seed=42,
        max_workers=1,
        budget_usd=None,
        budget_per_model_usd=0.5,
        fecha="2026-12-21",
    )
    # Planes intercalados: (a,rep1), (b,rep1), (a,rep2), (b,rep2). a rep2 se omite;
    # b rep2 sigue y se ejecuta aunque a haya agotado su tope.
    assert run["estado"] == "incompleta_por_presupuesto"
    assert "modelo 'modelo-a'" in (run["motivo_cierre"] or "")
    assert "omitidos: 1" in (run["motivo_cierre"] or "")
    assert proveedor.llamadas == [
        ("modelo-a", "tc-demo-clima-01", 1),
        ("modelo-b", "tc-demo-clima-01", 1),
        ("modelo-b", "tc-demo-clima-01", 2),
    ]
    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert [(a["modelo"], a["repeticion"]) for a in attempts] == [
        ("modelo-a", 1),
        ("modelo-b", 1),
        ("modelo-b", 2),
    ]
    assert [a["costo_usd"] for a in attempts] == pytest.approx([0.6, 0.1, 0.1])
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["estado"] == "incompleta_por_presupuesto"
    assert report["modelos"]["modelo-b"]["general"]["n_intentos"] == 2
    assert report["modelos"]["modelo-a"]["general"]["n_intentos"] == 1


def test_runner_registra_etiquetas_tipo_rag_estado_final_y_veredicto_en_traza(tmp_path: Path) -> None:
    rag_nuevas = load_tasks(REPO_ROOT / "datasets" / "v0.1" / "tareas" / "rag_insuficiencia.jsonl")
    rag_sin = load_tasks(REPO_ROOT / "datasets" / "v0.1" / "tareas" / "rag_sin.jsonl")
    elegidas: list[tuple[Any, str]] = []
    for tipo in ("suficiente", "insuficiente", "ambigua"):
        tarea = next(t for t in rag_nuevas if tipo in t.etiquetas)
        elegidas.append((tarea, tipo))
    tarea_resp = next(t for t in rag_sin if getattr(t.verificador, "esperado", None) == "responder")
    tarea_abst = next(t for t in rag_sin if getattr(t.verificador, "esperado", None) == "abstenerse")
    elegidas.append((tarea_resp, "respondible"))
    elegidas.append((tarea_abst, "insuficiencia"))
    tareas = [tarea for tarea, _tipo in elegidas]
    proveedor = FakeProvider({"turns": {tarea.id: [{"content": "respuesta"}] for tarea in tareas}})
    out = tmp_path / "rag-tipos"
    run_corrida(
        provider_name="fake",
        provider=proveedor,
        dataset_path=REPO_ROOT / "datasets" / "v0.1" / "tareas" / "rag_insuficiencia.jsonl",
        tasks=tareas,
        out_dir=out,
        run_id="r-rag-tipos",
        models=["m1"],
        n=1,
        ks=[1],
        seed=42,
        max_workers=1,
        budget_usd=None,
        fecha="2026-12-21",
    )
    attempts = {a["task_id"]: a for a in _leer_jsonl(out / "attempts.jsonl")}
    traces = {t["task_id"]: t for t in _leer_jsonl(out / "traces.jsonl")}
    for tarea, tipo_esperado in elegidas:
        intento = attempts[tarea.id]
        assert intento["etiquetas"] == list(tarea.etiquetas)
        assert intento["tipo_rag"] == tipo_esperado
        assert intento["estado_final"] == {}
        assert isinstance(intento["estado_final"], dict)
        traza = traces[tarea.id]
        assert traza["trace_id"] == intento["trace_id"]
        assert traza["veredicto"] == {
            "pass": intento["verificador"]["pass"],
            "motivos": intento["verificador"]["motivos"],
        }


def test_runner_presupuesto_global_cero_omite_todos_los_planes_intercalados(tmp_path: Path) -> None:
    tareas = load_tasks(DEMO_BANCO)
    proveedor = _ProveedorConCostoFijo({"modelo-a": 0.1, "modelo-b": 0.1})
    out = tmp_path / "presupuesto-global"
    run = run_corrida(
        provider_name="fake",
        provider=proveedor,
        dataset_path=DEMO_BANCO,
        tasks=tareas,
        out_dir=out,
        run_id="r-presupuesto-global",
        models=["modelo-a", "modelo-b"],
        n=2,
        ks=[1],
        seed=42,
        max_workers=2,
        budget_usd=0.0,
        fecha="2026-12-21",
    )
    assert run["estado"] == "incompleta_por_presupuesto"
    assert "presupuesto global agotado" in (run["motivo_cierre"] or "")
    assert "omitidos: 4" in (run["motivo_cierre"] or "")
    assert proveedor.llamadas == []
    assert _leer_jsonl(out / "attempts.jsonl") == []
    assert _leer_jsonl(out / "traces.jsonl") == []
    assert run["costo_total_usd"] is None
