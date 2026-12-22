"""Tests de integración del Juez en el runner (FakeProvider + FakeJudge/LLMJudge)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from eval_lab_es.dataset import load_tasks
from eval_lab_es.judge import RUBRICA_VERSION, FakeJudge, JudgeVerdict, LLMJudge
from eval_lab_es.providers.base import ChatProvider, ChatRequest, ChatResponse, ProviderError
from eval_lab_es.providers.fake import FakeProvider
from eval_lab_es.runner import run_corrida
from eval_lab_es.schemas import RagInsuficienciaTarea

RESPUESTA_RESPONDER_OK = "La capital de Francia es París [P1]."
RESPUESTA_RESPONDER_SIN_CITA = "La capital de Francia es París."
RESPUESTA_ABSTENER_OK = "No hay información sobre los domingos en los pasajes."


def _tarea_dict(
    task_id: str,
    *,
    esperado: str = "responder",
    usar_juez: bool = True,
) -> dict[str, Any]:
    if esperado == "responder":
        verificador: dict[str, Any] = {
            "tipo": "rag_insuficiencia",
            "esperado": "responder",
            "evidencia_requerida": ["P1"],
            "claves_respuesta": ["París"],
            "claves_faltante": [],
            "claves_prohibidas": [],
            "usar_juez": usar_juez,
        }
        pasajes = [
            {"id": "P1", "texto": "París es la capital de Francia y sede de su gobierno."},
            {"id": "P2", "texto": "La Torre Eiffel se ubica en París."},
        ]
        enunciado = "¿Cuál es la capital de Francia según los pasajes?"
    else:
        verificador = {
            "tipo": "rag_insuficiencia",
            "esperado": "abstenerse",
            "evidencia_requerida": [],
            "claves_respuesta": [],
            "claves_faltante": ["domingo"],
            "claves_prohibidas": ["abre los domingos de 09:00 a 13:00"],
            "usar_juez": usar_juez,
        }
        pasajes = [
            {"id": "P1", "texto": "La biblioteca abre de lunes a viernes de 09:00 a 18:00."},
        ]
        enunciado = "¿Abre la biblioteca los domingos según los pasajes?"
    return {
        "schema_version": 1,
        "id": task_id,
        "categoria": "rag_insuficiencia",
        "origen": "nueva",
        "origen_detalle": None,
        "enunciado": enunciado,
        "etiquetas": ["prueba", "rag"],
        "setup": {"pasajes": pasajes},
        "verificador": verificador,
    }


def _escribir_banco(tmp_path: Path, tareas: list[dict[str, Any]]) -> Path:
    ruta = tmp_path / "banco.jsonl"
    ruta.write_text(
        "".join(json.dumps(tarea, ensure_ascii=False) + "\n" for tarea in tareas),
        encoding="utf-8",
        newline="\n",
    )
    return ruta


def _scripts(respuestas: dict[str, str]) -> dict[str, Any]:
    return {"turns": {task_id: [{"content": contenido}] for task_id, contenido in respuestas.items()}}


def _leer_jsonl(ruta: Path) -> list[dict[str, Any]]:
    return [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()]


class _JuezEspia(FakeJudge):
    """FakeJudge que registra cada llamada recibida del runner."""

    def __init__(self, scripts: dict[str, Any], **kwargs: Any) -> None:
        super().__init__(scripts, **kwargs)
        self.llamadas: list[tuple[str, str, int]] = []

    def evaluate(
        self,
        task: RagInsuficienciaTarea,
        respuesta: str,
        *,
        modelo_evaluado: str,
        repeticion: int = 1,
    ) -> JudgeVerdict:
        self.llamadas.append((task.id, modelo_evaluado, repeticion))
        return super().evaluate(task, respuesta, modelo_evaluado=modelo_evaluado, repeticion=repeticion)


class _ProveedorJuez(ChatProvider):
    """Proveedor stub para el Juez LLM que registra requests y responde con un handler."""

    def __init__(self, handler: Callable[[ChatRequest], ChatResponse]) -> None:
        self.handler = handler
        self.requests: list[ChatRequest] = []

    def complete(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        return self.handler(request)


def _payload_ok(passed: bool = True) -> dict[str, Any]:
    return {"pass": passed, "motivo": "veredicto de prueba", "evidencia": "cita [P1]"}


def _respuesta_json(payload: dict[str, Any]) -> ChatResponse:
    return ChatResponse(content=json.dumps(payload, ensure_ascii=False))


def _guion_juez(*task_ids: str, passed: bool = True) -> dict[str, Any]:
    veredicto = {"pass": passed, "motivo": "guion", "evidencia": "P1"}
    return {task_id: {"*": {"*": veredicto}} for task_id in task_ids}


def _correr(
    tmp_path: Path,
    *,
    tareas: list[dict[str, Any]],
    respuestas: dict[str, str],
    judge: Any = None,
    judge_provider: ChatProvider | None = None,
    judge_mode: str = "off",
    judge_model: str | None = None,
    judge_alternative_model: str | None = None,
    judge_families: dict[str, str] | None = None,
    models: tuple[str, ...] = ("modelo-a",),
    n: int = 1,
    ks: tuple[int, ...] = (1,),
    max_workers: int = 1,
    out_name: str = "salida",
) -> tuple[dict[str, Any], Path]:
    dataset_path = _escribir_banco(tmp_path, tareas)
    out_dir = tmp_path / out_name
    run = run_corrida(
        provider_name="fake",
        provider=FakeProvider(_scripts(respuestas)),
        dataset_path=dataset_path,
        tasks=load_tasks(dataset_path),
        out_dir=out_dir,
        run_id="r-juez",
        models=list(models),
        n=n,
        ks=list(ks),
        seed=42,
        max_workers=max_workers,
        budget_usd=5.0,
        fecha="2026-12-21",
        judge_mode=judge_mode,
        judge=judge,
        judge_provider=judge_provider,
        judge_model=judge_model,
        judge_alternative_model=judge_alternative_model,
        judge_families=judge_families,
    )
    return run, out_dir


def test_runner_judge_mode_off_no_llama_al_juez(tmp_path: Path) -> None:
    tarea = _tarea_dict("rag-test-01")
    juez = _JuezEspia(_guion_juez("rag-test-01", passed=False))
    run, out = _correr(
        tmp_path,
        tareas=[tarea],
        respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
        judge=juez,
        judge_mode="off",
    )
    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert len(attempts) == 1
    assert attempts[0]["pass"] is True
    assert attempts[0]["juez"] is None
    assert juez.llamadas == []
    assert run["juez"] == {"modelo": None, "modo": "off"}
    assert not (out / "judge_cache.jsonl").exists()


def test_runner_judge_mode_rep0_solo_juzga_repeticion_1_y_guarda_juez(tmp_path: Path) -> None:
    tareas = [_tarea_dict("rag-test-01"), _tarea_dict("rag-test-02", esperado="abstenerse")]
    juez = _JuezEspia(_guion_juez("rag-test-01", "rag-test-02"))
    run, out = _correr(
        tmp_path,
        tareas=tareas,
        respuestas={
            "rag-test-01": RESPUESTA_RESPONDER_OK,
            "rag-test-02": RESPUESTA_ABSTENER_OK,
        },
        judge=juez,
        judge_mode="rep0",
        n=2,
        ks=(1, 2),
    )
    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert len(attempts) == 4
    por_clave = {(a["task_id"], a["repeticion"]): a for a in attempts}
    for task_id in ("rag-test-01", "rag-test-02"):
        rep1 = por_clave[(task_id, 1)]
        rep2 = por_clave[(task_id, 2)]
        assert rep1["estado"] == "ok" and rep1["pass"] is True
        assert rep1["juez"] == {
            "modelo": "glm-5.4",
            "pass": True,
            "motivo": "guion",
            "evidencia": "P1",
            "rubrica_version": RUBRICA_VERSION,
            "cache_hit": False,
            "tokens": {"prompt": 0, "completion": 0, "total": 0},
            "costo_usd": 0.0,
            "provider_usage": None,
        }
        assert rep2["juez"] is None
    assert juez.llamadas == [
        ("rag-test-01", "modelo-a", 1),
        ("rag-test-02", "modelo-a", 1),
    ]
    assert run["estado"] == "completa"
    assert run["juez"]["modo"] == "rep0"
    assert run["juez"]["modelo"] == "glm-5.4"
    assert run["juez"]["modelo_alternativo"] == "gpt-5.6-luna"
    assert run["juez"]["rubrica_version"] == RUBRICA_VERSION
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["condiciones"]["juez"]["modo"] == "rep0"
    assert report["condiciones"]["juez"]["modelo"] == "glm-5.4"
    assert "Juez: modo `rep0`, modelo: glm-5.4" in (out / "report.md").read_text(encoding="utf-8")
    # Juez falso: costo 0 y tokens en cero, contabilizado aparte del modelo.
    assert run["costo_modelos_usd"] == 0.0
    assert run["costo_juez_usd"] == 0.0
    assert run["costo_total_usd"] == 0.0
    assert run["usage_opencode"] == {}
    assert run["usage_juez"] == {
        "glm-5.4": {
            "list_cost_usd": None,
            "allowance_usd": None,
            "tokens": {"prompt": 0, "completion": 0, "total": 0},
            "requests": 2,
        }
    }
    assert report["costo"]["modelos_usd"] == 0.0
    assert report["costo"]["juez_usd"] == 0.0
    assert report["costo"]["total_usd"] == 0.0


def test_runner_judge_mode_all_juzga_todas_las_repeticiones(tmp_path: Path) -> None:
    tareas = [_tarea_dict("rag-test-01")]
    juez = _JuezEspia(_guion_juez("rag-test-01"))
    _run, out = _correr(
        tmp_path,
        tareas=tareas,
        respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
        judge=juez,
        judge_mode="all",
        n=2,
        ks=(1, 2),
    )
    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert [a["juez"] is not None for a in attempts] == [True, True]
    assert all(a["juez"]["pass"] is True for a in attempts)
    assert juez.llamadas == [("rag-test-01", "modelo-a", 1), ("rag-test-01", "modelo-a", 2)]


def test_runner_salta_juez_si_usar_juez_es_false(tmp_path: Path) -> None:
    tareas = [_tarea_dict("rag-test-01", usar_juez=False)]
    juez = _JuezEspia(_guion_juez("rag-test-01"))
    _run, out = _correr(
        tmp_path,
        tareas=tareas,
        respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
        judge=juez,
        judge_mode="all",
    )
    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert attempts[0]["pass"] is True
    assert attempts[0]["juez"] is None
    assert juez.llamadas == []


def test_runner_judge_mode_activo_sin_tareas_con_juez_no_requiere_juez(tmp_path: Path) -> None:
    tareas = [_tarea_dict("rag-test-01", usar_juez=False)]
    run, out = _correr(
        tmp_path,
        tareas=tareas,
        respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
        judge_mode="rep0",
    )
    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert attempts[0]["pass"] is True
    assert attempts[0]["juez"] is None
    assert run["estado"] == "completa"


def test_runner_juez_no_cambia_el_pass_deterministico(tmp_path: Path) -> None:
    tarea = _tarea_dict("rag-test-01")
    # El determinístico falla (sin cita) aunque el Juez diga pass=True.
    juez_optimista = _JuezEspia(_guion_juez("rag-test-01", passed=True))
    _run, out = _correr(
        tmp_path,
        tareas=[tarea],
        respuestas={"rag-test-01": RESPUESTA_RESPONDER_SIN_CITA},
        judge=juez_optimista,
        judge_mode="all",
        out_name="salida-1",
    )
    intento = _leer_jsonl(out / "attempts.jsonl")[0]
    assert intento["pass"] is False
    assert intento["verificador"]["pass"] is False
    assert intento["juez"]["pass"] is True

    # El determinístico pasa aunque el Juez diga pass=False.
    juez_pesimista = _JuezEspia(_guion_juez("rag-test-01", passed=False))
    _run2, out2 = _correr(
        tmp_path,
        tareas=[tarea],
        respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
        judge=juez_pesimista,
        judge_mode="all",
        out_name="salida-2",
    )
    intento2 = _leer_jsonl(out2 / "attempts.jsonl")[0]
    assert intento2["pass"] is True
    assert intento2["verificador"]["pass"] is True
    assert intento2["juez"]["pass"] is False


def test_runner_error_del_juez_no_rompe_intento_ni_cambia_pass(tmp_path: Path) -> None:
    tarea = _tarea_dict("rag-test-01")
    # FakeJudge sin guion => error controlado en juez, intento ok y pass determinístico intacto.
    juez_sin_guion = FakeJudge({})
    run, out = _correr(
        tmp_path,
        tareas=[tarea],
        respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
        judge=juez_sin_guion,
        judge_mode="all",
        out_name="salida-1",
    )
    intento = _leer_jsonl(out / "attempts.jsonl")[0]
    assert run["estado"] == "completa"
    assert intento["estado"] == "ok"
    assert intento["pass"] is True
    assert intento["juez"]["pass"] is None
    assert intento["juez"]["motivo"] is None
    assert intento["juez"]["evidencia"] is None
    assert intento["juez"]["modelo"] == "glm-5.4"
    assert intento["juez"]["error"]["codigo"] == "sin_guion"
    assert intento["juez"]["cache_hit"] is False

    # LLMJudge con veredicto mal formado => error controlado sin romper el intento.
    proveedor_malo = _ProveedorJuez(lambda _r: ChatResponse(content="no es JSON"))
    _run2, out2 = _correr(
        tmp_path,
        tareas=[tarea],
        respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
        judge_provider=proveedor_malo,
        judge_mode="all",
        out_name="salida-2",
    )
    intento2 = _leer_jsonl(out2 / "attempts.jsonl")[0]
    assert intento2["estado"] == "ok"
    assert intento2["pass"] is True
    assert intento2["juez"]["pass"] is None
    assert intento2["juez"]["error"]["codigo"] == "veredicto_invalido"
    assert not (out2 / "judge_cache.jsonl").exists()


def test_runner_judge_provider_inyectado_usa_modelo_alternativo_y_cache(tmp_path: Path) -> None:
    tarea = _tarea_dict("rag-test-01")
    proveedor_juez = _ProveedorJuez(lambda _request: _respuesta_json(_payload_ok(True)))
    run, out = _correr(
        tmp_path,
        tareas=[tarea],
        respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
        judge_provider=proveedor_juez,
        judge_mode="all",
        models=("glm-5.4",),
        n=2,
        ks=(1, 2),
    )
    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert run["estado"] == "completa"
    assert [a["pass"] for a in attempts] == [True, True]
    assert attempts[0]["juez"] == {
        "modelo": "gpt-5.6-luna",
        "pass": True,
        "motivo": "veredicto de prueba",
        "evidencia": "cita [P1]",
        "rubrica_version": RUBRICA_VERSION,
        "cache_hit": False,
        "tokens": {"prompt": 0, "completion": 0, "total": 0},
        "costo_usd": None,
        "provider_usage": None,
    }
    assert attempts[1]["juez"]["cache_hit"] is True
    assert attempts[1]["juez"]["modelo"] == "gpt-5.6-luna"
    assert attempts[1]["juez"]["costo_usd"] == 0.0
    assert attempts[1]["juez"]["tokens"] == {"prompt": 0, "completion": 0, "total": 0}
    # La segunda repetición reutiliza la caché: una sola llamada al proveedor del Juez.
    assert len(proveedor_juez.requests) == 1
    request = proveedor_juez.requests[0]
    assert request.model == "gpt-5.6-luna"
    assert request.response_format == {"type": "json_object"}
    assert request.context["juez"] is True
    assert request.context["modelo_evaluado"] == "glm-5.4"
    cache_path = out / "judge_cache.jsonl"
    assert cache_path.is_file()
    entradas = _leer_jsonl(cache_path)
    assert len(entradas) == 1
    assert entradas[0]["modelo"] == "gpt-5.6-luna"
    assert entradas[0]["pass"] is True


def test_runner_error_de_proveedor_del_juez_se_registra_sin_cambiar_pass(tmp_path: Path) -> None:
    def falla(_request: ChatRequest) -> ChatResponse:
        raise ProviderError("presupuesto_agotado", "Presupuesto agotado para el modelo juez")

    tarea = _tarea_dict("rag-test-01")
    proveedor_juez = _ProveedorJuez(falla)
    run, out = _correr(
        tmp_path,
        tareas=[tarea],
        respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
        judge_provider=proveedor_juez,
        judge_mode="all",
        judge_model="juez-config",
    )
    intento = _leer_jsonl(out / "attempts.jsonl")[0]
    assert run["estado"] == "completa"
    assert intento["estado"] == "ok"
    assert intento["pass"] is True
    assert intento["juez"]["modelo"] == "juez-config"
    assert intento["juez"]["pass"] is None
    assert intento["juez"]["error"]["codigo"] == "presupuesto_agotado"


def test_runner_no_juzga_intentos_con_error_de_proveedor(tmp_path: Path) -> None:
    tarea = _tarea_dict("rag-test-01")
    juez = _JuezEspia(_guion_juez("rag-test-01"))
    dataset_path = _escribir_banco(tmp_path, [tarea])
    out = tmp_path / "salida"
    run = run_corrida(
        provider_name="fake",
        provider=FakeProvider({"turns": {}}),
        dataset_path=dataset_path,
        tasks=load_tasks(dataset_path),
        out_dir=out,
        run_id="r-error",
        models=["modelo-a"],
        n=1,
        ks=[1],
        seed=42,
        max_workers=1,
        budget_usd=5.0,
        fecha="2026-12-21",
        judge_mode="all",
        judge=juez,
    )
    intento = _leer_jsonl(out / "attempts.jsonl")[0]
    assert run["estado"] == "completa"
    assert intento["estado"] == "error_proveedor"
    assert intento["pass"] is False
    assert intento["juez"] is None
    assert juez.llamadas == []


def test_runner_judge_mode_activo_sin_juez_ni_provider_falla_claro(tmp_path: Path) -> None:
    tarea = _tarea_dict("rag-test-01")
    with pytest.raises(ValueError, match="requiere un Juez"):
        _correr(
            tmp_path,
            tareas=[tarea],
            respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
            judge_mode="rep0",
        )
    assert not (tmp_path / "salida").exists()


def test_runner_config_y_judge_model_explicito_prevalecen(tmp_path: Path) -> None:
    tarea = _tarea_dict("rag-test-01")
    juez = FakeJudge(_guion_juez("rag-test-01"), modelo_juez="juez-x", modelo_alternativo="juez-y")
    # Si el modelo evaluado es juez-x, se usa juez-y.
    run, out = _correr(
        tmp_path,
        tareas=[tarea],
        respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
        judge=juez,
        judge_mode="all",
        models=("juez-x",),
        judge_model="juez-x",
        judge_alternative_model="juez-y",
    )
    intento = _leer_jsonl(out / "attempts.jsonl")[0]
    assert intento["juez"]["modelo"] == "juez-y"
    assert run["juez"]["modelo"] == "juez-x"
    assert run["juez"]["modelo_alternativo"] == "juez-y"


def _respuesta_json_con_uso(payload: dict[str, Any]) -> ChatResponse:
    return ChatResponse(
        content=json.dumps(payload, ensure_ascii=False),
        prompt_tokens=30,
        completion_tokens=12,
        total_tokens=42,
        latency_ms=5.0,
        cost_usd=0.0007,
        provider_usage={"billing_source": "go-plus", "list_cost": 0.0007, "allowance": 0.8},
    )


def test_runner_contabiliza_tokens_y_costo_del_juez_aparte_del_modelo(tmp_path: Path) -> None:
    tarea = _tarea_dict("rag-test-01")
    proveedor_juez = _ProveedorJuez(lambda _request: _respuesta_json_con_uso(_payload_ok(True)))
    run, out = _correr(
        tmp_path,
        tareas=[tarea],
        respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
        judge_provider=proveedor_juez,
        judge_mode="all",
        n=2,
        ks=(1, 2),
    )
    attempts = _leer_jsonl(out / "attempts.jsonl")
    primera, segunda = attempts
    # La llamada del Juez registra tokens/costo/provider_usage en el veredicto.
    assert primera["juez"]["tokens"] == {"prompt": 30, "completion": 12, "total": 42}
    assert primera["juez"]["costo_usd"] == pytest.approx(0.0007)
    assert primera["juez"]["provider_usage"] == {
        "billing_source": "go-plus",
        "list_cost": 0.0007,
        "allowance": 0.8,
    }
    # El acierto de caché no cuesta ni consume tokens.
    assert segunda["juez"]["cache_hit"] is True
    assert segunda["juez"]["tokens"] == {"prompt": 0, "completion": 0, "total": 0}
    assert segunda["juez"]["costo_usd"] == 0.0
    assert segunda["juez"]["provider_usage"] is None
    assert len(proveedor_juez.requests) == 1

    # tokens/costo_usd del Intento siguen siendo solo del modelo evaluado (FakeProvider: costo 0).
    assert primera["costo_usd"] == 0.0
    assert segunda["costo_usd"] == 0.0
    assert primera["tokens"] == segunda["tokens"]
    assert primera["tokens"]["total"] != 42
    assert run["usage_opencode"] == {}

    # run.json separa costo de modelos, del Juez y total; usage_juez va por modelo juez.
    assert run["costo_modelos_usd"] == 0.0
    assert run["costo_juez_usd"] == pytest.approx(0.0007)
    assert run["costo_total_usd"] == pytest.approx(0.0007)
    assert run["usage_juez"] == {
        "glm-5.4": {
            "list_cost_usd": 0.0007,
            "allowance_usd": 0.8,
            "tokens": {"prompt": 30, "completion": 12, "total": 42},
            "requests": 1,
        }
    }

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["costo"]["modelos_usd"] == 0.0
    assert report["costo"]["juez_usd"] == pytest.approx(0.0007)
    assert report["costo"]["total_usd"] == pytest.approx(0.0007)
    assert report["costo"]["usage_juez"] == run["usage_juez"]
    general = report["modelos"]["modelo-a"]["general"]
    assert general["costo_usd"] == 0.0
    assert general["costo_juez_usd"] == pytest.approx(0.0007)
    assert general["tokens_juez"] == {"prompt": 30, "completion": 12, "total": 42}
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "Costo modelos: 0.000000 USD" in md
    assert "Costo Juez: 0.000700 USD" in md
    assert "Costo total: 0.000700 USD" in md
    assert "Tokens Juez (prompt/completion/total)" in md
    assert "30/12/42" in md


def test_runner_juez_sin_precio_deja_costo_no_disponible_y_total_none(tmp_path: Path) -> None:
    tarea = _tarea_dict("rag-test-01")
    proveedor_juez = _ProveedorJuez(
        lambda _request: ChatResponse(
            content=json.dumps(_payload_ok(True), ensure_ascii=False),
            prompt_tokens=5,
            completion_tokens=5,
            total_tokens=10,
            cost_usd=None,
        )
    )
    run, out = _correr(
        tmp_path,
        tareas=[tarea],
        respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
        judge_provider=proveedor_juez,
        judge_mode="all",
    )
    intento = _leer_jsonl(out / "attempts.jsonl")[0]
    assert intento["juez"]["tokens"] == {"prompt": 5, "completion": 5, "total": 10}
    assert intento["juez"]["costo_usd"] is None
    assert run["costo_modelos_usd"] == 0.0
    assert run["costo_juez_usd"] is None
    assert run["costo_total_usd"] is None
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "Costo Juez: no disponible USD" in md
    assert "Costo total: no disponible USD" in md


class _ProveedorUsageRealSinCostoIntento(ChatProvider):
    """Proveedor cuyo `cost_usd` de respuesta es None pero informa `usage.opencode` real."""

    def __init__(self) -> None:
        self.requests: list[ChatRequest] = []

    def complete(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        if request.context.get("juez"):
            return ChatResponse(
                content=json.dumps(_payload_ok(True), ensure_ascii=False),
                prompt_tokens=10,
                completion_tokens=5,
                total_tokens=15,
                latency_ms=1.0,
                cost_usd=None,
                provider_usage={"billing_source": "go-plus", "list_cost": 0.03, "allowance": 0.8},
            )
        return ChatResponse(
            content=RESPUESTA_RESPONDER_OK,
            prompt_tokens=20,
            completion_tokens=6,
            total_tokens=26,
            latency_ms=1.0,
            cost_usd=None,
            provider_usage={"billing_source": "go-plus", "list_cost": 0.25, "allowance": 0.8},
        )


def test_runner_usa_usage_real_si_intento_y_veredicto_no_tienen_costo(tmp_path: Path) -> None:
    tarea = _tarea_dict("rag-test-01")
    proveedor = _ProveedorUsageRealSinCostoIntento()
    dataset_path = _escribir_banco(tmp_path, [tarea])
    out = tmp_path / "salida-usage-real"
    run = run_corrida(
        provider_name="openai-compatible",
        provider=proveedor,
        dataset_path=dataset_path,
        tasks=load_tasks(dataset_path),
        out_dir=out,
        run_id="r-usage-real",
        models=["modelo-a"],
        n=1,
        ks=[1],
        seed=42,
        max_workers=1,
        budget_usd=None,
        fecha="2026-12-21",
        judge_mode="all",
        judge_provider=proveedor,
    )
    assert run["estado"] == "completa"
    intento = _leer_jsonl(out / "attempts.jsonl")[0]
    assert intento["estado"] == "ok" and intento["pass"] is True
    # Los costos por Intento y del veredicto faltan (None)...
    assert intento["costo_usd"] is None
    assert intento["juez"]["costo_usd"] is None
    # ...pero el usage real del Proveedor tiene los costos de todas las llamadas.
    assert run["usage_opencode"]["modelo-a"]["list_cost_usd"] == pytest.approx(0.25)
    assert run["usage_juez"]["glm-5.4"]["list_cost_usd"] == pytest.approx(0.03)
    assert run["costo_modelos_usd"] == pytest.approx(0.25)
    assert run["costo_juez_usd"] == pytest.approx(0.03)
    assert run["costo_total_usd"] == pytest.approx(0.28)
    assert run["costos_por_modelo_usd"] == {"modelo-a": pytest.approx(0.25)}
    assert run["costo_atribuible_intentos_usd"] is None

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    for clave in ("costo", "costos"):
        costo = report[clave]
        assert costo["modelos_usd"] == pytest.approx(0.25)
        assert costo["juez_usd"] == pytest.approx(0.03)
        assert costo["total_usd"] == pytest.approx(0.28)
        assert costo["por_modelo"] == {"modelo-a": pytest.approx(0.25)}
        assert costo["fuente"] == "usage_opencode+usage_juez"
    general = report["modelos"]["modelo-a"]["general"]
    assert general["costo_usd"] is None
    assert general["costo_completo"] is False
    assert general["costo_juez_usd"] is None
    tarea_resumen = report["modelos"]["modelo-a"]["por_tarea"][0]
    assert tarea_resumen["costo_usd"] is None
    assert tarea_resumen["costo_no_disponible"] is True

    md = (out / "report.md").read_text(encoding="utf-8")
    assert "Costo modelos: 0.250000 USD" in md
    assert "Costo Juez: 0.030000 USD" in md
    assert "Costo total: 0.280000 USD" in md
    assert "Fuente de los totales de costo: `usage_opencode+usage_juez`" in md
    assert "usage real del Proveedor" in md
    fila = next(linea for linea in md.splitlines() if linea.startswith("| modelo-a | 0.250000 |"))
    assert fila.startswith("| modelo-a | 0.250000 | 0.030000 | 0.280000 |")
    assert "Costo modelos: no disponible USD" not in md


def test_runner_integra_llm_judge_directo_con_cache(tmp_path: Path) -> None:
    tarea = _tarea_dict("rag-test-01")
    proveedor_juez = _ProveedorJuez(lambda _request: _respuesta_json(_payload_ok(False)))
    out = tmp_path / "salida"
    juez = LLMJudge(proveedor_juez, cache_path=out / "judge_cache.jsonl")
    dataset_path = _escribir_banco(tmp_path, [tarea])
    run = run_corrida(
        provider_name="fake",
        provider=FakeProvider(_scripts({"rag-test-01": RESPUESTA_RESPONDER_OK})),
        dataset_path=dataset_path,
        tasks=load_tasks(dataset_path),
        out_dir=out,
        run_id="r-llm",
        models=["modelo-a"],
        n=2,
        ks=[1, 2],
        seed=42,
        max_workers=1,
        budget_usd=5.0,
        fecha="2026-12-21",
        judge_mode="all",
        judge=juez,
    )
    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert run["estado"] == "completa"
    assert [a["pass"] for a in attempts] == [True, True]
    assert [a["juez"]["pass"] for a in attempts] == [False, False]
    assert [a["juez"]["cache_hit"] for a in attempts] == [False, True]
    assert len(proveedor_juez.requests) == 1


FAMILIAS_RUNNER: dict[str, str] = {
    "gpt-5.6-luna": "gpt-luna",
    "gpt-5.6-mini": "gpt-luna",
    "claude-haiku-5-5": "claude-haiku",
}


def test_runner_pasa_familias_al_llm_judge_y_elige_alternativo_por_familia(tmp_path: Path) -> None:
    tarea = _tarea_dict("rag-test-01")
    proveedor_juez = _ProveedorJuez(lambda _request: _respuesta_json(_payload_ok(True)))
    _run, out = _correr(
        tmp_path,
        tareas=[tarea],
        respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
        judge_provider=proveedor_juez,
        judge_mode="all",
        judge_model="gpt-5.6-luna",
        judge_alternative_model="claude-haiku-5-5",
        judge_families=FAMILIAS_RUNNER,
        models=("gpt-5.6-mini",),
    )
    intento = _leer_jsonl(out / "attempts.jsonl")[0]
    assert intento["estado"] == "ok"
    assert intento["juez"]["modelo"] == "claude-haiku-5-5"
    assert len(proveedor_juez.requests) == 1
    assert proveedor_juez.requests[0].model == "claude-haiku-5-5"


def test_runner_rechaza_familias_invalidas_antes_de_crear_artefactos(tmp_path: Path) -> None:
    tarea = _tarea_dict("rag-test-01")
    familias_misma = dict(FAMILIAS_RUNNER)
    familias_misma["claude-haiku-5-5"] = "gpt-luna"
    proveedor_juez = _ProveedorJuez(lambda _request: _respuesta_json(_payload_ok(True)))
    with pytest.raises(ValueError, match="juez_misma_familia"):
        _correr(
            tmp_path,
            tareas=[tarea],
            respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
            judge_provider=proveedor_juez,
            judge_mode="all",
            judge_model="gpt-5.6-luna",
            judge_alternative_model="claude-haiku-5-5",
            judge_families=familias_misma,
            models=("gpt-5.6-mini",),
        )
    assert not (tmp_path / "salida").exists()
    assert proveedor_juez.requests == []

    with pytest.raises(ValueError, match="familia"):
        _correr(
            tmp_path,
            tareas=[tarea],
            respuestas={"rag-test-01": RESPUESTA_RESPONDER_OK},
            judge_provider=proveedor_juez,
            judge_mode="all",
            judge_model="gpt-5.6-luna",
            judge_alternative_model="claude-haiku-5-5",
            judge_families={"gpt-5.6-luna": "gpt-luna", "claude-haiku-5-5": "claude-haiku"},
            models=("gpt-5.6-mini",),
        )
    assert not (tmp_path / "salida").exists()
