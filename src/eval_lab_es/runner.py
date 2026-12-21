"""Runner: orquesta la Corrida (intentos, semillas, presupuesto, concurrencia y artefactos)."""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections import deque
from collections.abc import Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from eval_lab_es.categories import (
    ExecutionContext,
    Outcome,
    Verdict,
    get_category,
    response_to_trace_step,
    step_to_trace_dict,
)
from eval_lab_es.dataset import file_sha256, sha256_canonical
from eval_lab_es.metrics import sum_cost
from eval_lab_es.providers.base import ChatProvider, ProviderError
from eval_lab_es.report import build_report, write_report
from eval_lab_es.schemas import CATEGORIAS, Tarea

_ORIGENES = ("nueva", "rag_sin", "vox")


def derive_seed(seed: int, task_id: str, rep: int) -> int:
    """Semilla determinista por Intento: int(sha256("{seed}:{task_id}:{rep}").hexdigest()[:8], 16)."""
    material = f"{seed}:{task_id}:{rep}".encode()
    return int(hashlib.sha256(material).hexdigest()[:8], 16)


def _normalizar_fecha(fecha: str) -> str:
    try:
        return datetime.fromisoformat(fecha).isoformat()
    except ValueError as exc:
        raise ValueError(f"Fecha ISO inválida: '{fecha}'") from exc


def git_commit() -> str:
    """Short hash del commit actual o 'desconocido' si no se puede obtener."""
    try:
        resultado = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "desconocido"
    if resultado.returncode != 0:
        return "desconocido"
    return resultado.stdout.strip() or "desconocido"


def _composicion(tasks: Sequence[Tarea]) -> dict[str, dict[str, int]]:
    por_categoria: dict[str, int] = {categoria: 0 for categoria in CATEGORIAS}
    por_origen: dict[str, int] = {origen: 0 for origen in _ORIGENES}
    for task in tasks:
        por_categoria[task.categoria] = por_categoria.get(task.categoria, 0) + 1
        por_origen[task.origen] = por_origen.get(task.origen, 0) + 1
    return {"por_categoria": por_categoria, "por_origen": por_origen}


@dataclass
class _ResultadoIntento:
    attempt: dict[str, Any]
    trace: dict[str, Any]


def _ejecutar_intento(
    task: Tarea,
    *,
    run_id: str,
    provider: ChatProvider,
    provider_name: str,
    model: str,
    repeticion: int,
    seed: int,
    temperature: float,
    max_tokens: int,
) -> _ResultadoIntento:
    trace_id = f"{run_id}:{model}:{task.id}:{repeticion}"
    ctx = ExecutionContext(
        provider=provider,
        model=model,
        task_id=task.id,
        repeticion=repeticion,
        seed=seed,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    outcome: Outcome | None = None
    verdict: Verdict
    estado = "ok"
    error: dict[str, str] | None = None
    try:
        categoria = get_category(task.categoria)
        outcome = categoria.execute(task, ctx)
        verdict = categoria.verify(task, outcome)
    except ProviderError as exc:
        estado = "error_proveedor"
        error = {"codigo": exc.code, "mensaje": exc.message}
        verdict = Verdict(
            passed=False,
            motivos=[f"Error del proveedor ({exc.code}): {exc.message}"],
            detalle={},
        )
    except Exception as exc:  # noqa: BLE001 - un fallo de ejecución se registra en el Intento
        estado = "error_ejecucion"
        error = {"codigo": "error_ejecucion", "mensaje": f"{type(exc).__name__}: {exc}"}
        verdict = Verdict(passed=False, motivos=[f"Error de ejecución: {error['mensaje']}"], detalle={})

    if outcome is not None:
        responses = [step.respuesta for step in outcome.steps]
        trace_steps = [step_to_trace_dict(step) for step in outcome.steps]
        pasos = outcome.pasos
        respuesta_final = outcome.respuesta_final
        tool_calls = [call.model_dump(mode="json") for call in outcome.tool_calls]
    else:
        responses = list(ctx.responses)
        trace_steps = [response_to_trace_step(indice, response) for indice, response in enumerate(responses)]
        pasos = len(responses)
        respuesta_final = ""
        tool_calls = []

    prompt_tokens = sum(response.prompt_tokens for response in responses)
    completion_tokens = sum(response.completion_tokens for response in responses)
    total_tokens = sum(response.total_tokens for response in responses)
    latencia_ms = sum(response.latency_ms for response in responses) if responses else None
    costo_usd = sum_cost([response.cost_usd for response in responses]) if responses else None
    provider_usage = [response.provider_usage for response in responses if response.provider_usage is not None]

    attempt: dict[str, Any] = {
        "run_id": run_id,
        "task_id": task.id,
        "categoria": task.categoria,
        "origen": task.origen,
        "modelo": model,
        "proveedor": provider_name,
        "repeticion": repeticion,
        "semilla": seed,
        "estado": estado,
        "error": error,
        "pass": estado == "ok" and verdict.passed,
        "verificador": verdict.to_dict(),
        "juez": None,
        "respuesta_final": respuesta_final,
        "tool_calls": tool_calls,
        "pasos": pasos,
        "tokens": {
            "prompt": prompt_tokens,
            "completion": completion_tokens,
            "total": total_tokens,
        },
        "costo_usd": costo_usd,
        "latencia_ms": latencia_ms,
        "provider_usage": provider_usage,
        "trace_id": trace_id,
    }
    trace: dict[str, Any] = {
        "trace_id": trace_id,
        "task_id": task.id,
        "modelo": model,
        "repeticion": repeticion,
        "pasos": trace_steps,
        "n_requests": len(responses),
        "latencia_ms": latencia_ms,
        "tokens": {
            "prompt": prompt_tokens,
            "completion": completion_tokens,
            "total": total_tokens,
        },
    }
    return _ResultadoIntento(attempt=attempt, trace=trace)


def _escribir_texto(ruta: Path, texto: str) -> None:
    ruta.write_text(texto, encoding="utf-8", newline="\n")


def _escribir_json(ruta: Path, datos: Any) -> None:
    _escribir_texto(ruta, json.dumps(datos, ensure_ascii=False, indent=2) + "\n")


def _escribir_jsonl(ruta: Path, registros: Sequence[Mapping[str, Any]]) -> None:
    contenido = "".join(json.dumps(registro, ensure_ascii=False) + "\n" for registro in registros)
    _escribir_texto(ruta, contenido)


def run_corrida(
    *,
    provider_name: str,
    provider: ChatProvider,
    dataset_path: Path,
    tasks: Sequence[Tarea],
    out_dir: Path,
    run_id: str,
    models: Sequence[str],
    n: int,
    ks: Sequence[int],
    seed: int,
    max_workers: int = 2,
    budget_usd: float | None = 5.0,
    budget_per_model_usd: float | None = None,
    temperature: float = 0.0,
    max_tokens: int = 1024,
    judge_model: str | None = None,
    judge_mode: str = "off",
    fecha: str | None = None,
    manifest_sha256: str | None = None,
) -> dict[str, Any]:
    """Ejecuta una Corrida completa y escribe run.json, attempts/traces JSONL y reporte.

    Los Intentos se ejecutan con semilla derivada por (semilla, task_id, repetición
    1-based). Con `max_workers > 1` se usa ThreadPoolExecutor; los artefactos se
    escriben siempre en orden determinista (modelo → orden del banco → repetición).
    """
    if not tasks:
        raise ValueError("El Banco de tareas está vacío")
    modelos = list(models)
    if not modelos:
        raise ValueError("Se requiere al menos un modelo")
    if len(set(modelos)) != len(modelos):
        raise ValueError("La lista de modelos tiene nombres duplicados")
    if n < 1:
        raise ValueError("n debe ser >= 1")
    lista_ks = [int(k) for k in ks]
    if not lista_ks:
        raise ValueError("Se requiere al menos un valor de k")
    for k in lista_ks:
        if k < 1 or k > n:
            raise ValueError(f"k={k} inválido: debe cumplir 1 <= k <= n ({n})")
    if max_workers < 1:
        raise ValueError("max_workers debe ser >= 1")
    if budget_usd is not None and budget_usd < 0:
        raise ValueError("budget_usd no puede ser negativo")
    if budget_per_model_usd is not None and budget_per_model_usd < 0:
        raise ValueError("budget_per_model_usd no puede ser negativo")
    if judge_mode not in ("off", "rep0", "all"):
        raise ValueError(f"judge_mode inválido: '{judge_mode}'")
    if provider_name not in ("fake", "openai-compatible"):
        raise ValueError(f"Proveedor desconocido: '{provider_name}'")

    if fecha is not None:
        fecha_inicio = _normalizar_fecha(fecha)
    else:
        fecha_inicio = datetime.now(UTC).isoformat(timespec="seconds")

    config: dict[str, Any] = {
        "provider": provider_name,
        "modelos": modelos,
        "n": n,
        "k": lista_ks,
        "semilla": seed,
        "temperatura": temperature,
        "max_tokens": max_tokens,
        "presupuesto_usd": budget_usd,
        "presupuesto_por_modelo_usd": budget_per_model_usd,
        "max_workers": max_workers,
        "juez": {"modelo": judge_model, "modo": judge_mode},
    }
    config_sha256 = sha256_canonical(config)

    planes: list[tuple[str, Tarea, int, int]] = []
    for modelo in modelos:
        for task in tasks:
            for repeticion in range(1, n + 1):
                planes.append((modelo, task, repeticion, derive_seed(seed, task.id, repeticion)))

    attempts: list[dict[str, Any]] = []
    traces: list[dict[str, Any]] = []
    costo_global = 0.0
    costo_por_modelo: dict[str, float] = {modelo: 0.0 for modelo in modelos}
    motivo_cierre: str | None = None
    omitidos = 0

    def registrar(resultado: _ResultadoIntento) -> None:
        nonlocal costo_global
        attempts.append(resultado.attempt)
        traces.append(resultado.trace)
        costo = resultado.attempt.get("costo_usd")
        if costo is not None:
            costo_global += float(costo)
            modelo_resultado = str(resultado.attempt["modelo"])
            costo_por_modelo[modelo_resultado] = costo_por_modelo.get(modelo_resultado, 0.0) + float(costo)

    def motivo_presupuesto(modelo: str) -> str | None:
        if budget_usd is not None and costo_global >= budget_usd:
            return (
                f"presupuesto global agotado antes de completar todos los intentos "
                f"({costo_global:.6f} >= {budget_usd:.6f} USD)"
            )
        acumulado_modelo = costo_por_modelo.get(modelo, 0.0)
        if budget_per_model_usd is not None and acumulado_modelo >= budget_per_model_usd:
            return (
                f"presupuesto del modelo '{modelo}' agotado antes de completar todos sus intentos "
                f"({acumulado_modelo:.6f} >= {budget_per_model_usd:.6f} USD)"
            )
        return None

    trabajadores = max(1, min(max_workers, len(planes)))
    pendientes: deque[tuple[tuple[str, Tarea, int, int], Future[_ResultadoIntento]]] = deque()

    def lanzar(plan: tuple[str, Tarea, int, int]) -> Future[_ResultadoIntento]:
        modelo, task, repeticion, semilla_intento = plan
        return pool.submit(
            _ejecutar_intento,
            task,
            run_id=run_id,
            provider=provider,
            provider_name=provider_name,
            model=modelo,
            repeticion=repeticion,
            seed=semilla_intento,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    def drenar_uno() -> None:
        _plan, futuro = pendientes.popleft()
        registrar(futuro.result())

    with ThreadPoolExecutor(max_workers=trabajadores) as pool:
        for plan in planes:
            while len(pendientes) >= trabajadores:
                drenar_uno()
            if motivo_presupuesto(plan[0]) is not None:
                # Contabiliza los intentos ya lanzados antes de decidir el corte.
                while pendientes:
                    drenar_uno()
                motivo = motivo_presupuesto(plan[0])
                if motivo is not None:
                    if motivo_cierre is None:
                        motivo_cierre = motivo
                    omitidos += 1
                    continue
            pendientes.append((plan, lanzar(plan)))
        while pendientes:
            drenar_uno()

    if omitidos:
        estado = "incompleta_por_presupuesto"
        motivo_cierre = f"{motivo_cierre} (intentos omitidos: {omitidos})"
    else:
        estado = "completa"
        motivo_cierre = None

    if fecha is not None:
        fecha_fin = fecha_inicio
    else:
        fecha_fin = datetime.now(UTC).isoformat(timespec="seconds")

    dataset_sha256 = file_sha256(dataset_path)
    run: dict[str, Any] = {
        "run_id": run_id,
        "fecha_inicio": fecha_inicio,
        "fecha_fin": fecha_fin,
        "provider": provider_name,
        "modelos": modelos,
        "n": n,
        "k": lista_ks,
        "semilla": seed,
        "presupuesto_usd": budget_usd,
        "presupuesto_por_modelo_usd": budget_per_model_usd,
        "max_workers": max_workers,
        "commit": git_commit(),
        "dataset": {
            "sha256": dataset_sha256,
            "manifest_sha256": manifest_sha256,
            "n_tareas": len(tasks),
            "composicion": _composicion(tasks),
        },
        "config": config,
        "config_sha256": config_sha256,
        "juez": {"modelo": judge_model, "modo": judge_mode},
        "usage_opencode": {},
        "costo_total_usd": sum_cost([attempt.get("costo_usd") for attempt in attempts]),
        "estado": estado,
        "motivo_cierre": motivo_cierre,
        "resumen_metricas": {},
    }

    report = build_report(run, attempts)
    run["resumen_metricas"] = {
        modelo: {
            "general": datos["general"],
            "por_categoria": datos["por_categoria"],
            "por_origen": datos["por_origen"],
        }
        for modelo, datos in report["modelos"].items()
    }

    directorio = Path(out_dir)
    directorio.mkdir(parents=True, exist_ok=True)
    _escribir_json(directorio / "run.json", run)
    _escribir_jsonl(directorio / "attempts.jsonl", attempts)
    _escribir_jsonl(directorio / "traces.jsonl", traces)
    write_report(directorio, report)
    return run
