"""Tests de persistencia incremental, reanudación por run_id y CLI --resume."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import pytest

from eval_lab_es.cli import main
from eval_lab_es.dataset import load_tasks
from eval_lab_es.providers.base import ChatProvider, ChatRequest, ChatResponse
from eval_lab_es.runner import run_corrida

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_BANCO = REPO_ROOT / "datasets" / "demo" / "banco.jsonl"
DEMO_GUIONES = REPO_ROOT / "datasets" / "demo" / "guiones_fake.json"


def _tareas_dos() -> list[Any]:
    base = load_tasks(DEMO_BANCO)[0]
    return [
        base.model_copy(update={"id": "tc-demo-clima-01"}),
        base.model_copy(update={"id": "tc-demo-clima-02"}),
    ]


def _leer_jsonl(ruta: Path) -> list[dict[str, Any]]:
    return [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()]


class _ProveedorDeterminista(ChatProvider):
    """Respuestas deterministas con usage real y costo por modelo."""

    def __init__(self, costos: dict[str, float] | None = None) -> None:
        self.llamadas: list[tuple[str, str, int]] = []
        self._costos = costos or {"modelo-a": 0.01, "modelo-b": 0.02}
        self._lock = threading.Lock()

    def complete(self, request: ChatRequest) -> ChatResponse:
        task_id = str(request.context.get("task_id"))
        repeticion = int(request.context.get("repeticion", 1))
        with self._lock:
            self.llamadas.append((request.model, task_id, repeticion))
        costo = self._costos[request.model]
        return ChatResponse(
            content="respuesta sin herramientas",
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
            latency_ms=1.0 if request.model == "modelo-a" else 2.0,
            cost_usd=costo,
            provider_usage={"billing_source": "go-plus", "list_cost": costo, "allowance": 0.9},
        )


def _parametros_run(out_dir: Path, **overrides: Any) -> dict[str, Any]:
    parametros: dict[str, Any] = {
        "provider_name": "openai-compatible",
        "dataset_path": DEMO_BANCO,
        "tasks": _tareas_dos(),
        "out_dir": out_dir,
        "run_id": "r-resume",
        "models": ["modelo-a", "modelo-b"],
        "n": 2,
        "ks": [1, 2],
        "seed": 42,
        "max_workers": 2,
        "budget_usd": None,
        "fecha": "2026-12-21",
    }
    parametros.update(overrides)
    return parametros


def _copia_parcial(out_full: Path, out_parcial: Path, *, primeras: int = 3) -> None:
    out_parcial.mkdir(parents=True, exist_ok=True)
    (out_parcial / "run.json").write_bytes((out_full / "run.json").read_bytes())
    for nombre in ("attempts.jsonl", "traces.jsonl"):
        lineas = [linea for linea in (out_full / nombre).read_text(encoding="utf-8").splitlines() if linea.strip()]
        # Última línea truncada/inválida a propósito: debe ignorarse al reanudar.
        contenido = "\n".join(lineas[:primeras]) + "\n" + '{"truncado": '
        (out_parcial / nombre).write_text(contenido, encoding="utf-8", newline="\n")


class _ProveedorIncremental(ChatProvider):
    """Registra cuántas líneas hay en attempts/traces antes de responder cada llamada."""

    def __init__(self, out_dir: Path) -> None:
        self.out_dir = out_dir
        self.vistas_attempts: list[int] = []
        self.vistas_traces: list[int] = []

    def complete(self, request: ChatRequest) -> ChatResponse:
        ruta_attempts = self.out_dir / "attempts.jsonl"
        ruta_traces = self.out_dir / "traces.jsonl"
        self.vistas_attempts.append(
            len([linea for linea in ruta_attempts.read_text(encoding="utf-8").splitlines() if linea.strip()])
            if ruta_attempts.is_file()
            else 0
        )
        self.vistas_traces.append(
            len([linea for linea in ruta_traces.read_text(encoding="utf-8").splitlines() if linea.strip()])
            if ruta_traces.is_file()
            else 0
        )
        return ChatResponse(
            content="respuesta sin herramientas",
            prompt_tokens=2,
            completion_tokens=1,
            total_tokens=3,
            latency_ms=0.0,
            cost_usd=0.0,
        )


def test_persistencia_incremental_escribe_cada_intento_antes_de_terminar(tmp_path: Path) -> None:
    out = tmp_path / "incremental"
    proveedor = _ProveedorIncremental(out)
    tareas = _tareas_dos()[:1]
    run = run_corrida(
        provider_name="fake",
        provider=proveedor,
        dataset_path=DEMO_BANCO,
        tasks=tareas,
        out_dir=out,
        run_id="r-incremental",
        models=["modelo-x"],
        n=2,
        ks=[1, 2],
        seed=42,
        max_workers=1,
        budget_usd=None,
        fecha="2026-12-21",
    )
    assert run["estado"] == "completa"
    # La primera llamada ve archivos recién creados vacíos; antes de la segunda ya
    # hay exactamente 1 línea de attempt y 1 de trace persistidas (la corrida no terminó).
    assert proveedor.vistas_attempts == [0, 1]
    assert proveedor.vistas_traces == [0, 1]
    assert len(_leer_jsonl(out / "attempts.jsonl")) == 2
    assert len(_leer_jsonl(out / "traces.jsonl")) == 2


def test_reanudar_ejecuta_solo_planes_faltantes_y_reproduce_artefactos(tmp_path: Path) -> None:
    out_full = tmp_path / "completa"
    proveedor_completo = _ProveedorDeterminista()
    run_full = run_corrida(provider=proveedor_completo, **_parametros_run(out_full))
    assert run_full["estado"] == "completa"
    assert len(proveedor_completo.llamadas) == 8

    out_parcial = tmp_path / "parcial"
    _copia_parcial(out_full, out_parcial, primeras=3)
    lineas_previas = [
        json.loads(linea)
        for linea in (out_parcial / "attempts.jsonl").read_text(encoding="utf-8").splitlines()
        if linea.strip() and linea.strip().endswith("}")
    ]
    assert len(lineas_previas) == 3
    hechos = {(a["modelo"], a["task_id"], a["repeticion"]) for a in lineas_previas}

    proveedor_reanuda = _ProveedorDeterminista()
    run_reanudado = run_corrida(
        provider=proveedor_reanuda,
        resume=True,
        **_parametros_run(out_parcial),
    )
    assert run_reanudado["estado"] == "completa"
    # El Proveedor fue llamado solo por los 5 planes faltantes, nunca por los ya hechos.
    faltantes = 8 - len(hechos)
    assert len(proveedor_reanuda.llamadas) == faltantes == 5
    assert set(proveedor_reanuda.llamadas).isdisjoint(hechos)
    assert len(set(proveedor_reanuda.llamadas)) == 5

    for nombre in ("run.json", "attempts.jsonl", "traces.jsonl", "report.json", "report.md"):
        assert (out_parcial / nombre).read_bytes() == (out_full / nombre).read_bytes(), nombre
    attempts = _leer_jsonl(out_parcial / "attempts.jsonl")
    assert len(attempts) == 8
    claves = [(a["modelo"], a["task_id"], a["repeticion"]) for a in attempts]
    assert len(claves) == len(set(claves))
    assert claves == sorted(claves, key=lambda c: (["modelo-a", "modelo-b"].index(c[0]), c[1], c[2]))


def test_reanudar_completa_sin_llamar_al_proveedor(tmp_path: Path) -> None:
    out = tmp_path / "completa"
    run_corrida(provider=_ProveedorDeterminista(), **_parametros_run(out))
    bytes_antes = {
        n: (out / n).read_bytes() for n in ("run.json", "attempts.jsonl", "traces.jsonl", "report.json", "report.md")
    }
    proveedor = _ProveedorDeterminista()
    run = run_corrida(provider=proveedor, resume=True, **_parametros_run(out))
    assert run["estado"] == "completa"
    assert proveedor.llamadas == []
    for nombre, contenido in bytes_antes.items():
        assert (out / nombre).read_bytes() == contenido, nombre


def test_reanudar_cuenta_costos_previos_para_el_presupuesto(tmp_path: Path) -> None:
    costos = {"modelo-a": 0.01, "modelo-b": 0.01}
    out = tmp_path / "parcial-presupuesto"
    parametros = _parametros_run(out, budget_usd=0.03, max_workers=1)
    inicial = run_corrida(provider=_ProveedorDeterminista(costos), **parametros)
    assert inicial["estado"] == "incompleta_por_presupuesto"
    assert "omitidos: 5" in (inicial["motivo_cierre"] or "")
    assert len(_leer_jsonl(out / "attempts.jsonl")) == 3  # costo previo acumulado 0.03

    proveedor = _ProveedorDeterminista(costos)
    run = run_corrida(provider=proveedor, resume=True, **parametros)
    assert run["estado"] == "incompleta_por_presupuesto"
    assert "presupuesto global agotado" in (run["motivo_cierre"] or "")
    assert "omitidos: 5" in (run["motivo_cierre"] or "")
    assert proveedor.llamadas == []
    assert len(_leer_jsonl(out / "attempts.jsonl")) == 3
    assert len(_leer_jsonl(out / "traces.jsonl")) == 3


def test_reanudar_cuenta_costos_previos_por_modelo(tmp_path: Path) -> None:
    costos = {"modelo-a": 0.06, "modelo-b": 0.01}
    out = tmp_path / "parcial-presupuesto-modelo"
    parametros = _parametros_run(out, budget_per_model_usd=0.12, max_workers=1)
    inicial = run_corrida(provider=_ProveedorDeterminista(costos), **parametros)
    assert inicial["estado"] == "incompleta_por_presupuesto"
    assert "modelo 'modelo-a'" in (inicial["motivo_cierre"] or "")
    assert "omitidos: 2" in (inicial["motivo_cierre"] or "")
    attempts_iniciales = _leer_jsonl(out / "attempts.jsonl")
    assert len(attempts_iniciales) == 6
    assert sum(1 for a in attempts_iniciales if a["modelo"] == "modelo-a") == 2

    proveedor = _ProveedorDeterminista(costos)
    run = run_corrida(provider=proveedor, resume=True, **parametros)
    assert run["estado"] == "incompleta_por_presupuesto"
    assert "modelo 'modelo-a'" in (run["motivo_cierre"] or "")
    assert "omitidos: 2" in (run["motivo_cierre"] or "")
    # Los costos previos por modelo ya alcanzan el tope de modelo-a: no se relanza nada.
    assert proveedor.llamadas == []
    assert len(_leer_jsonl(out / "attempts.jsonl")) == 6


def test_reanudar_rechaza_run_id_o_config_incompatibles(tmp_path: Path) -> None:
    out_full = tmp_path / "completa"
    run_corrida(provider=_ProveedorDeterminista(), **_parametros_run(out_full))

    out_run_id = tmp_path / "parcial-run-id"
    _copia_parcial(out_full, out_run_id)
    proveedor = _ProveedorDeterminista()
    with pytest.raises(ValueError, match="run_id"):
        run_corrida(
            provider=proveedor,
            resume=True,
            **_parametros_run(out_run_id, run_id="otro-run-id"),
        )
    assert proveedor.llamadas == []
    # No debe crear ni reescribir artefactos al fallar la validación.
    assert (out_run_id / "attempts.jsonl").read_text(encoding="utf-8").endswith('{"truncado": ')

    out_config = tmp_path / "parcial-config"
    _copia_parcial(out_full, out_config)
    run_previo = json.loads((out_config / "run.json").read_text(encoding="utf-8"))
    run_previo["config_sha256"] = "0" * 64
    (out_config / "run.json").write_text(json.dumps(run_previo, ensure_ascii=False), encoding="utf-8")
    proveedor = _ProveedorDeterminista()
    with pytest.raises(ValueError, match="config_sha256"):
        run_corrida(provider=proveedor, resume=True, **_parametros_run(out_config))
    assert proveedor.llamadas == []

    out_dataset = tmp_path / "parcial-dataset"
    _copia_parcial(out_full, out_dataset)
    run_previo = json.loads((out_dataset / "run.json").read_text(encoding="utf-8"))
    run_previo["dataset"]["sha256"] = "f" * 64
    (out_dataset / "run.json").write_text(json.dumps(run_previo, ensure_ascii=False), encoding="utf-8")
    proveedor = _ProveedorDeterminista()
    with pytest.raises(ValueError, match="dataset.sha256"):
        run_corrida(provider=proveedor, resume=True, **_parametros_run(out_dataset))
    assert proveedor.llamadas == []


def test_cli_run_resume_completa_artefactos_igual_que_corrida_completa(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({"n": 2, "k": [1, 2], "semilla": 42, "max_workers": 1, "presupuesto_usd": 5.0}),
        encoding="utf-8",
    )

    def args(out: Path, *extra: str) -> list[str]:
        return [
            "run",
            "--dataset",
            str(DEMO_BANCO),
            "--config",
            str(config),
            "--provider",
            "fake",
            "--out",
            str(out),
            "--models",
            "fake-model",
            "--fake-script",
            str(DEMO_GUIONES),
            "--run-id",
            "cli-resume",
            "--fecha",
            "2026-12-21",
            *extra,
        ]

    out_full = tmp_path / "completa"
    assert main(args(out_full)) == 0
    capsys.readouterr()
    out_parcial = tmp_path / "parcial"
    _copia_parcial(out_full, out_parcial, primeras=1)
    assert main(args(out_parcial, "--resume")) == 0
    salida = capsys.readouterr().out
    assert "cli-resume" in salida
    for nombre in ("run.json", "attempts.jsonl", "traces.jsonl", "report.json", "report.md"):
        assert (out_parcial / nombre).read_bytes() == (out_full / nombre).read_bytes(), nombre
