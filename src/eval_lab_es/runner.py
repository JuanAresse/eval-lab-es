"""Runner: orquesta la Corrida (intentos, semillas, presupuesto, concurrencia y artefactos)."""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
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
from eval_lab_es.dataset import composicion, file_sha256, git_commit, sha256_canonical
from eval_lab_es.judge import (
    DEFAULT_JUDGE_ALTERNATIVE_MODEL,
    DEFAULT_JUDGE_MODEL,
    JUDGE_CACHE_FILENAME,
    RUBRICA_VERSION,
    Judge,
    LLMJudge,
)
from eval_lab_es.metrics import (
    BOOTSTRAP_REPLICAS,
    BOOTSTRAP_SEED,
    costos_por_modelo_usage,
    modelos_con_intentos_ok,
    sum_cost,
    sum_usage_list_cost,
)
from eval_lab_es.providers.base import ChatProvider, ChatResponse, ProviderError
from eval_lab_es.report import build_report, load_calibracion, write_report
from eval_lab_es.schemas import RagInsuficienciaTarea, Tarea


def tarea_usa_juez(task: Tarea) -> bool:
    """True si la Tarea es RAG y declara `verificador.usar_juez == True`."""
    return isinstance(task, RagInsuficienciaTarea) and task.verificador.usar_juez


def derive_seed(seed: int, task_id: str, rep: int) -> int:
    """Semilla determinista por Intento: int(sha256("{seed}:{task_id}:{rep}").hexdigest()[:8], 16)."""
    material = f"{seed}:{task_id}:{rep}".encode()
    return int(hashlib.sha256(material).hexdigest()[:8], 16)


def _normalizar_fecha(fecha: str) -> str:
    try:
        return datetime.fromisoformat(fecha).isoformat()
    except ValueError as exc:
        raise ValueError(f"Fecha ISO inválida: '{fecha}'") from exc


@dataclass
class _ResultadoIntento:
    attempt: dict[str, Any]
    trace: dict[str, Any]
    usage_opencode: dict[str, Any] | None = None


def _resumen_usage_opencode(
    responses: Sequence[ChatResponse],
    provider_name: str,
) -> dict[str, Any] | None:
    """Resumen por modelo de `usage.opencode` + tokens/requests para run.json."""
    if not responses:
        return None
    con_usage = [response for response in responses if response.provider_usage is not None]
    if provider_name == "fake" and not con_usage:
        return None
    list_cost: float | None = None
    allowance: float | None = None
    prompt_tokens = 0
    completion_tokens = 0
    total_tokens = 0
    for response in responses:
        prompt_tokens += response.prompt_tokens
        completion_tokens += response.completion_tokens
        total_tokens += response.total_tokens
        usage = response.provider_usage
        if usage is None:
            continue
        costo = usage.get("list_cost")
        if isinstance(costo, (int, float)) and not isinstance(costo, bool) and costo >= 0:
            list_cost = float(costo) if list_cost is None else list_cost + float(costo)
        allowance_valor = usage.get("allowance")
        if isinstance(allowance_valor, (int, float)) and not isinstance(allowance_valor, bool):
            allowance = float(allowance_valor)
    return {
        "list_cost_usd": list_cost,
        "allowance_usd": allowance,
        "tokens": {"prompt": prompt_tokens, "completion": completion_tokens, "total": total_tokens},
        "requests": len(responses),
    }


def _tipo_rag(task: Tarea) -> str | None:
    """Tipo de Tarea RAG para el reporte; None para otras categorías.

    Prioridad: etiquetas `suficiente`/`insuficiente`/`ambigua`; si no, Tareas
    reutilizadas de rag-sin se distinguen como `respondible`/`insuficiencia`
    según el resultado esperado; si no, el propio resultado esperado.
    """
    if task.categoria != "rag_insuficiencia" or not isinstance(task, RagInsuficienciaTarea):
        return None
    etiquetas = set(task.etiquetas)
    for tipo in ("suficiente", "insuficiente", "ambigua"):
        if tipo in etiquetas:
            return tipo
    if task.origen == "rag_sin":
        return "respondible" if task.verificador.esperado == "responder" else "insuficiencia"
    return task.verificador.esperado


def _juez_error_dict(judge: Judge, modelo_evaluado: str, exc: Exception) -> dict[str, Any]:
    """Registro controlado de un fallo inesperado del Juez (no altera estado ni pass)."""
    try:
        modelo_juez = judge.resolve_modelo(modelo_evaluado)
    except Exception:  # noqa: BLE001 - el fallback nunca debe romper el Intento
        modelo_juez = "desconocido"
    codigo = str(getattr(exc, "codigo", "error_juez"))
    mensaje = str(getattr(exc, "mensaje", f"{type(exc).__name__}: {exc}"))
    return {
        "modelo": modelo_juez,
        "pass": None,
        "motivo": None,
        "evidencia": None,
        "rubrica_version": str(getattr(judge, "rubrica_version", RUBRICA_VERSION)),
        "cache_hit": False,
        "tokens": {"prompt": 0, "completion": 0, "total": 0},
        "costo_usd": None,
        "provider_usage": None,
        "error": {"codigo": codigo, "mensaje": mensaje},
    }


def _resumen_usage_juez(attempts: Sequence[Mapping[str, Any]]) -> tuple[dict[str, dict[str, Any]], float | None]:
    """Agrega uso del Juez por modelo y costo total del Juez a partir de los Intentos.

    No mezcla estos valores con `tokens`/`costo_usd` del Intento ni con
    `usage_opencode` (que son solo del modelo evaluado). Devuelve `({}, 0.0)`
    si ningún Intento tiene veredicto del Juez. Si algún veredicto no tiene
    costo conocido, el costo del Juez (y la suma) queda en `None`.
    """
    acumulado: dict[str, dict[str, Any]] = {}
    costos: list[float | None] = []
    hay_juez = False
    for attempt in attempts:
        juez = attempt.get("juez")
        if not isinstance(juez, Mapping):
            continue
        hay_juez = True
        modelo = str(juez.get("modelo") or "desconocido")
        entrada = acumulado.get(modelo)
        if entrada is None:
            entrada = {
                "list_cost_usd": None,
                "allowance_usd": None,
                "tokens": {"prompt": 0, "completion": 0, "total": 0},
                "requests": 0,
            }
            acumulado[modelo] = entrada
        tokens = juez.get("tokens")
        if isinstance(tokens, Mapping):
            tokens_actual: dict[str, Any] = entrada["tokens"]
            for clave in ("prompt", "completion", "total"):
                tokens_actual[clave] = int(tokens_actual.get(clave, 0)) + int(tokens.get(clave, 0))
        if not bool(juez.get("cache_hit", False)):
            entrada["requests"] = int(entrada["requests"]) + 1
        usage = juez.get("provider_usage")
        if isinstance(usage, Mapping):
            list_cost = usage.get("list_cost")
            if isinstance(list_cost, (int, float)) and not isinstance(list_cost, bool) and list_cost >= 0:
                actual = entrada["list_cost_usd"]
                entrada["list_cost_usd"] = float(list_cost) if actual is None else float(actual) + float(list_cost)
            allowance = usage.get("allowance")
            if isinstance(allowance, (int, float)) and not isinstance(allowance, bool):
                entrada["allowance_usd"] = float(allowance)
        costo = juez.get("costo_usd")
        costos.append(None if costo is None else float(costo))
    if not hay_juez:
        return {}, 0.0
    return acumulado, sum_cost(costos)


def _ejecutar_intento(
    task: Tarea,
    *,
    run_id: str,
    provider: ChatProvider,
    provider_name: str,
    model: str,
    repeticion: int,
    seed: int,
    temperature: float | None,
    max_tokens: int,
    reasoning_effort: str | None = None,
    judge: Judge | None = None,
    judge_mode: str = "off",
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
        reasoning_effort=reasoning_effort,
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

    juez_dict: dict[str, Any] | None = None
    debe_juzgar = (
        judge is not None
        and estado == "ok"
        and isinstance(task, RagInsuficienciaTarea)
        and task.verificador.usar_juez
        and judge_mode in ("rep0", "all")
        and (judge_mode == "all" or repeticion == 1)
    )
    if debe_juzgar and judge is not None and isinstance(task, RagInsuficienciaTarea):
        try:
            juez_dict = judge.evaluate(
                task,
                respuesta_final,
                modelo_evaluado=model,
                repeticion=repeticion,
            ).to_dict()
        except Exception as exc:  # noqa: BLE001 - un fallo del Juez se registra en el Intento
            juez_dict = _juez_error_dict(judge, model, exc)

    estado_final: dict[str, Any] = {}
    if outcome is not None and isinstance(outcome.estado_final, Mapping):
        estado_final = dict(outcome.estado_final)
    attempt: dict[str, Any] = {
        "run_id": run_id,
        "task_id": task.id,
        "categoria": task.categoria,
        "origen": task.origen,
        "etiquetas": list(task.etiquetas),
        "tipo_rag": _tipo_rag(task),
        "modelo": model,
        "proveedor": provider_name,
        "repeticion": repeticion,
        "semilla": seed,
        "estado": estado,
        "error": error,
        "pass": estado == "ok" and verdict.passed,
        "verificador": verdict.to_dict(),
        "juez": juez_dict,
        "estado_final": estado_final,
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
    if outcome is not None and outcome.respuestas_sesion is not None:
        attempt["respuestas_sesion"] = list(outcome.respuestas_sesion)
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
        "veredicto": {
            "pass": bool(verdict.passed),
            "motivos": list(verdict.motivos),
        },
    }
    return _ResultadoIntento(
        attempt=attempt,
        trace=trace,
        usage_opencode=_resumen_usage_opencode(responses, provider_name),
    )


def _leer_jsonl_previo(ruta: Path, nombre: str) -> list[dict[str, Any]]:
    """Lee un JSONL parcial de reanudación; ignora solo la última línea truncada/inválida."""
    try:
        texto = ruta.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"No se pudo leer {nombre} previo en {ruta}: {exc}") from exc
    lineas = [linea for linea in texto.splitlines() if linea.strip()]
    registros: list[dict[str, Any]] = []
    for indice, linea in enumerate(lineas):
        try:
            dato = json.loads(linea)
        except json.JSONDecodeError as exc:
            if indice == len(lineas) - 1:
                break
            raise ValueError(f"{ruta} tiene JSON inválido en la línea {indice + 1}: {exc.msg}") from exc
        if not isinstance(dato, dict):
            if indice == len(lineas) - 1:
                break
            raise ValueError(f"{ruta} debe tener objetos JSON por línea (línea {indice + 1})")
        registros.append(dato)
    return registros


def _validar_run_previo(
    ruta_run: Path,
    run_id: str,
    config_sha256: str,
    dataset_sha256: str,
) -> None:
    """Valida que el run.json previo pertenezca a la misma corrida/config/banco."""
    try:
        datos = json.loads(ruta_run.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"No se pudo leer el run.json previo {ruta_run}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"El run.json previo {ruta_run} no es JSON válido: {exc}") from exc
    if not isinstance(datos, dict):
        raise ValueError(f"El run.json previo {ruta_run} debe ser un objeto JSON")
    run_previo = datos.get("run_id")
    if run_previo != run_id:
        raise ValueError(
            f"Reanudación incompatible en {ruta_run.parent}: run_id previo '{run_previo}' "
            f"no coincide con run_id actual '{run_id}'"
        )
    config_previo = datos.get("config_sha256")
    if config_previo != config_sha256:
        raise ValueError(
            f"Reanudación incompatible en {ruta_run.parent}: config_sha256 previo '{config_previo}' "
            f"no coincide con la configuración actual '{config_sha256}'"
        )
    dataset_previo = datos.get("dataset")
    if isinstance(dataset_previo, Mapping) and "sha256" in dataset_previo:
        sha_previo = dataset_previo.get("sha256")
        if sha_previo != dataset_sha256:
            raise ValueError(
                f"Reanudación incompatible en {ruta_run.parent}: dataset.sha256 previo '{sha_previo}' "
                f"no coincide con el banco actual '{dataset_sha256}'"
            )


def _deduplicar_attempts(previos: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Elimina duplicados por (modelo, task_id, repeticion), conservando el último."""
    por_clave: dict[tuple[str, str, int], dict[str, Any]] = {}
    orden: list[tuple[str, str, int]] = []
    for intento in previos:
        try:
            clave = (str(intento["modelo"]), str(intento["task_id"]), int(intento["repeticion"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Intento previo inválido para reanudar: {dict(intento)!r}") from exc
        if clave not in por_clave:
            orden.append(clave)
        por_clave[clave] = dict(intento)
    return [por_clave[clave] for clave in orden]


def _traza_minima_prev(intento: Mapping[str, Any]) -> dict[str, Any]:
    verificador = intento.get("verificador") if isinstance(intento.get("verificador"), Mapping) else {}
    motivos = verificador.get("motivos") if isinstance(verificador, Mapping) else []
    return {
        "trace_id": intento.get("trace_id"),
        "task_id": intento.get("task_id"),
        "modelo": intento.get("modelo"),
        "repeticion": intento.get("repeticion"),
        "pasos": [],
        "n_requests": 0,
        "latencia_ms": intento.get("latencia_ms"),
        "tokens": intento.get("tokens")
        if isinstance(intento.get("tokens"), Mapping)
        else {"prompt": 0, "completion": 0, "total": 0},
        "veredicto": {
            "pass": bool(intento.get("pass", False)),
            "motivos": list(motivos) if isinstance(motivos, list) else [],
        },
    }


def _usage_opencode_previo(
    intento: Mapping[str, Any],
    traza: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Reconstruye el resumen de usage_opencode de un Intento guardado."""
    proveedor = str(intento.get("proveedor") or "")
    usages = [usage for usage in (intento.get("provider_usage") or []) if isinstance(usage, Mapping)]
    n_requests = traza.get("n_requests")
    requests = (
        int(n_requests)
        if isinstance(n_requests, int) and not isinstance(n_requests, bool) and n_requests >= 0
        else len(usages)
    )
    if requests == 0 and not usages:
        return None
    if proveedor == "fake" and not usages:
        return None
    list_cost: float | None = None
    allowance: float | None = None
    for usage in usages:
        costo = usage.get("list_cost")
        if isinstance(costo, (int, float)) and not isinstance(costo, bool) and costo >= 0:
            list_cost = float(costo) if list_cost is None else list_cost + float(costo)
        allowance_valor = usage.get("allowance")
        if isinstance(allowance_valor, (int, float)) and not isinstance(allowance_valor, bool):
            allowance = float(allowance_valor)
    tokens_raw = intento.get("tokens")
    tokens: Mapping[str, Any] = tokens_raw if isinstance(tokens_raw, Mapping) else {}
    return {
        "list_cost_usd": list_cost,
        "allowance_usd": allowance,
        "tokens": {
            "prompt": int(tokens.get("prompt", 0)),
            "completion": int(tokens.get("completion", 0)),
            "total": int(tokens.get("total", 0)),
        },
        "requests": requests,
    }


def _escribir_texto(ruta: Path, texto: str) -> None:
    ruta.write_text(texto, encoding="utf-8", newline="\n")


def _escribir_json(ruta: Path, datos: Any) -> None:
    _escribir_texto(ruta, json.dumps(datos, ensure_ascii=False, indent=2) + "\n")


def _escribir_jsonl(ruta: Path, registros: Sequence[Mapping[str, Any]]) -> None:
    contenido = "".join(json.dumps(registro, ensure_ascii=False) + "\n" for registro in registros)
    _escribir_texto(ruta, contenido)


def _acumular_usage_opencode(
    acumulado: dict[str, dict[str, Any]],
    modelo: str,
    entrada: dict[str, Any] | None,
) -> None:
    if entrada is None:
        return
    actual = acumulado.get(modelo)
    if actual is None:
        acumulado[modelo] = {
            "list_cost_usd": entrada["list_cost_usd"],
            "allowance_usd": entrada["allowance_usd"],
            "tokens": dict(entrada["tokens"]),
            "requests": int(entrada["requests"]),
        }
        return
    if entrada["list_cost_usd"] is not None:
        actual["list_cost_usd"] = (
            float(entrada["list_cost_usd"])
            if actual["list_cost_usd"] is None
            else float(actual["list_cost_usd"]) + float(entrada["list_cost_usd"])
        )
    if entrada["allowance_usd"] is not None:
        actual["allowance_usd"] = float(entrada["allowance_usd"])
    tokens_actual: dict[str, Any] = actual["tokens"]
    tokens_nuevos: dict[str, Any] = entrada["tokens"]
    for clave in ("prompt", "completion", "total"):
        tokens_actual[clave] = int(tokens_actual.get(clave, 0)) + int(tokens_nuevos.get(clave, 0))
    actual["requests"] = int(actual["requests"]) + int(entrada["requests"])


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
    temperature: float | None = 0.0,
    max_tokens: int = 1024,
    reasoning_effort: str | None = None,
    judge_model: str | None = None,
    judge_mode: str = "off",
    judge: Judge | None = None,
    judge_provider: ChatProvider | None = None,
    judge_alternative_model: str | None = None,
    judge_families: Mapping[str, str] | None = None,
    fecha: str | None = None,
    manifest_sha256: str | None = None,
    base_url: str | None = None,
    bootstrap_replicas: int = BOOTSTRAP_REPLICAS,
    bootstrap_seed: int = BOOTSTRAP_SEED,
    resume: bool = False,
) -> dict[str, Any]:
    """Ejecuta una Corrida completa y escribe run.json, attempts/traces JSONL y reporte.

    Los Intentos se ejecutan con semilla derivada por (semilla, task_id, repetición
    1-based). Los planes se lanzan intercalados por modelo (Tarea → repetición →
    modelo en el orden recibido) para que un modelo limitado por ritmo no deje
    ociosos a los demás workers; con `max_workers > 1` se usa ThreadPoolExecutor
    y se drena con `FIRST_COMPLETED` (cualquier futuro terminado).

    Durante la corrida cada Intento terminado se agrega (append con lock y flush)
    a `attempts.jsonl` y `traces.jsonl`. Con `resume=True` y archivos previos en
    `out_dir`, se validan `run_id`, `config_sha256` y `dataset.sha256` (si está en
    `run.json`), se consideran hechos los `(modelo, task_id, repeticion)` previos,
    se lanzan solo los planes faltantes y al final se combinan y ordenan todos
    los artefactos en el orden determinista: modelo (orden de `modelos`) → Tarea
    (orden del banco) → repetición 1..N, igual que una ejecución secuencial.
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

    requiere_juez = judge_mode != "off" and any(tarea_usa_juez(task) for task in tasks)
    juez_efectivo: Judge | None = None
    juez_modelo_efectivo: str | None = judge_model
    juez_alternativo_efectivo: str | None = judge_alternative_model
    if requiere_juez:
        if judge is not None:
            juez_efectivo = judge
        else:
            proveedor_juez = judge_provider
            if proveedor_juez is None and provider_name == "openai-compatible":
                proveedor_juez = provider
            if proveedor_juez is None:
                raise ValueError("judge_mode activo con Tareas que usan Juez requiere un Juez (judge) o judge_provider")
            juez_efectivo = LLMJudge(
                proveedor_juez,
                modelo_juez=judge_model,
                modelo_alternativo=judge_alternative_model,
                familias=judge_families,
                cache_path=Path(out_dir) / JUDGE_CACHE_FILENAME,
            )
        # Valida la selección de Juez para todos los modelos antes de ejecutar o crear artefactos.
        for modelo in modelos:
            juez_efectivo.resolve_modelo(modelo)
        juez_modelo_efectivo = judge_model or juez_efectivo.modelo_juez
        juez_alternativo_efectivo = judge_alternative_model or juez_efectivo.modelo_alternativo

    if fecha is not None:
        fecha_inicio = _normalizar_fecha(fecha)
    else:
        fecha_inicio = datetime.now(UTC).isoformat(timespec="seconds")

    juez_run: dict[str, Any]
    if judge_mode == "off":
        juez_run = {"modelo": judge_model, "modo": judge_mode}
    else:
        juez_run = {
            "modelo": juez_modelo_efectivo or DEFAULT_JUDGE_MODEL,
            "modelo_alternativo": juez_alternativo_efectivo or DEFAULT_JUDGE_ALTERNATIVE_MODEL,
            "modo": judge_mode,
            "rubrica_version": RUBRICA_VERSION,
        }

    config: dict[str, Any] = {
        "provider": provider_name,
        "modelos": modelos,
        "n": n,
        "k": lista_ks,
        "semilla": seed,
        "temperatura": temperature,
        "max_tokens": max_tokens,
        "reasoning_effort": reasoning_effort,
        "presupuesto_usd": budget_usd,
        "presupuesto_por_modelo_usd": budget_per_model_usd,
        "max_workers": max_workers,
        "juez": {
            "modelo": judge_model,
            "modelo_alternativo": judge_alternative_model,
            "modo": judge_mode,
        },
        "base_url": base_url,
    }
    config_sha256 = sha256_canonical(config)
    dataset_sha256 = file_sha256(dataset_path)
    directorio = Path(out_dir)
    ruta_attempts = directorio / "attempts.jsonl"
    ruta_traces = directorio / "traces.jsonl"

    attempts_previos: list[dict[str, Any]] = []
    traces_previos: list[dict[str, Any]] = []
    if resume:
        ruta_run = directorio / "run.json"
        if ruta_run.is_file():
            _validar_run_previo(ruta_run, run_id, config_sha256, dataset_sha256)
        if ruta_attempts.is_file():
            attempts_previos = _leer_jsonl_previo(ruta_attempts, "attempts")
            for intento_previo in attempts_previos:
                if intento_previo.get("run_id") != run_id:
                    raise ValueError(
                        f"Reanudación incompatible en {directorio}: intento previo con run_id "
                        f"'{intento_previo.get('run_id')}' no coincide con run_id actual '{run_id}'"
                    )
            attempts_previos = _deduplicar_attempts(attempts_previos)
        if ruta_traces.is_file():
            traces_previos = _leer_jsonl_previo(ruta_traces, "traces")

    hechos: set[tuple[str, str, int]] = {
        (str(intento["modelo"]), str(intento["task_id"]), int(intento["repeticion"])) for intento in attempts_previos
    }

    # Planes intercalados por modelo dentro de cada (Tarea, repetición) en el orden
    # del banco: si un modelo está limitado por ritmo, los demás avanzan en paralelo.
    # Con resume=True solo se lanzan los planes que no estaban en los Intentos previos.
    planes: list[tuple[str, Tarea, int, int]] = []
    for task in tasks:
        for repeticion in range(1, n + 1):
            semilla_intento = derive_seed(seed, task.id, repeticion)
            for modelo in modelos:
                if (modelo, task.id, repeticion) not in hechos:
                    planes.append((modelo, task, repeticion, semilla_intento))

    resultados: list[_ResultadoIntento] = []
    if attempts_previos:
        trazas_por_id = {
            str(traza.get("trace_id")): traza for traza in traces_previos if traza.get("trace_id") is not None
        }
        for intento_previo in attempts_previos:
            traza = trazas_por_id.get(str(intento_previo.get("trace_id"))) or _traza_minima_prev(intento_previo)
            resultados.append(
                _ResultadoIntento(
                    attempt=intento_previo,
                    trace=traza,
                    usage_opencode=_usage_opencode_previo(intento_previo, traza),
                )
            )

    directorio.mkdir(parents=True, exist_ok=True)
    if resume:
        # Se reescriben solo las líneas válidas previas para poder agregar con append.
        _escribir_jsonl(ruta_attempts, [resultado.attempt for resultado in resultados])
        _escribir_jsonl(ruta_traces, [resultado.trace for resultado in resultados])
    else:
        _escribir_jsonl(ruta_attempts, [])
        _escribir_jsonl(ruta_traces, [])

    lock_escritura = threading.Lock()

    def persistir_incremental(resultado: _ResultadoIntento) -> None:
        linea_attempt = json.dumps(resultado.attempt, ensure_ascii=False) + "\n"
        linea_trace = json.dumps(resultado.trace, ensure_ascii=False) + "\n"
        with lock_escritura:
            with ruta_attempts.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(linea_attempt)
                handle.flush()
            with ruta_traces.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(linea_trace)
                handle.flush()

    costo_global = 0.0
    costo_por_modelo: dict[str, float] = {modelo: 0.0 for modelo in modelos}
    motivo_proveedor: str | None = None
    for resultado_previo in resultados:
        modelo_previo = str(resultado_previo.attempt.get("modelo"))
        costo_previo = resultado_previo.attempt.get("costo_usd")
        if costo_previo is None and resultado_previo.usage_opencode is not None:
            costo_previo = resultado_previo.usage_opencode.get("list_cost_usd")
        if isinstance(costo_previo, (int, float)) and not isinstance(costo_previo, bool):
            costo_global += float(costo_previo)
            costo_por_modelo[modelo_previo] = costo_por_modelo.get(modelo_previo, 0.0) + float(costo_previo)
        error_previo = resultado_previo.attempt.get("error")
        if (
            motivo_proveedor is None
            and isinstance(error_previo, Mapping)
            and error_previo.get("codigo") == "presupuesto_agotado"
        ):
            motivo_proveedor = (
                "presupuesto agotado informado por el Proveedor en el intento "
                f"{resultado_previo.attempt.get('trace_id')}"
            )
    motivo_cierre: str | None = None
    omitidos = 0

    def registrar(resultado: _ResultadoIntento) -> None:
        nonlocal costo_global, motivo_proveedor
        resultados.append(resultado)
        persistir_incremental(resultado)
        modelo_resultado = str(resultado.attempt["modelo"])
        costo = resultado.attempt.get("costo_usd")
        if costo is None and resultado.usage_opencode is not None:
            costo = resultado.usage_opencode.get("list_cost_usd")
        if isinstance(costo, (int, float)) and not isinstance(costo, bool):
            costo_global += float(costo)
            costo_por_modelo[modelo_resultado] = costo_por_modelo.get(modelo_resultado, 0.0) + float(costo)
        error = resultado.attempt.get("error")
        if isinstance(error, Mapping) and error.get("codigo") == "presupuesto_agotado":
            if motivo_proveedor is None:
                motivo_proveedor = (
                    f"presupuesto agotado informado por el Proveedor en el intento {resultado.attempt.get('trace_id')}"
                )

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
    pendientes: dict[Future[_ResultadoIntento], int] = {}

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
            reasoning_effort=reasoning_effort,
            judge=juez_efectivo,
            judge_mode=judge_mode,
        )

    def drenar_uno() -> None:
        # Espera al primer futuro que termine (no FIFO): un modelo lento no bloquea
        # la contabilización de los que ya completaron.
        terminados, _no_terminados = wait(list(pendientes), return_when=FIRST_COMPLETED)
        for futuro in sorted(terminados, key=lambda item: pendientes[item]):
            pendientes.pop(futuro)
            registrar(futuro.result())

    with ThreadPoolExecutor(max_workers=trabajadores) as pool:
        for indice_plan, plan in enumerate(planes):
            # Si el presupuesto del modelo ya está agotado, omitir el plan sin esperar
            # futuros de otros modelos; luego se sigue con el siguiente plan.
            motivo = motivo_presupuesto(plan[0])
            if motivo is None:
                while len(pendientes) >= trabajadores:
                    drenar_uno()
                # Re-evaluar tras contabilizar los resultados que liberaron lugar.
                motivo = motivo_presupuesto(plan[0])
            if motivo is not None:
                if motivo_cierre is None:
                    motivo_cierre = motivo
                omitidos += 1
                continue
            futuro = lanzar(plan)
            pendientes[futuro] = indice_plan
        while pendientes:
            drenar_uno()

    # Orden determinista de artefactos: modelo → Tarea (orden del banco) → repetición.
    rango_modelo = {modelo: indice for indice, modelo in enumerate(modelos)}
    rango_tarea = {task.id: indice for indice, task in enumerate(tasks)}

    def clave_resultado(resultado: _ResultadoIntento) -> tuple[int, int, int]:
        attempt = resultado.attempt
        return (
            rango_modelo.get(str(attempt.get("modelo")), len(rango_modelo)),
            rango_tarea.get(str(attempt.get("task_id")), len(rango_tarea)),
            int(attempt.get("repeticion", 0)),
        )

    resultados.sort(key=clave_resultado)
    attempts: list[dict[str, Any]] = [resultado.attempt for resultado in resultados]
    traces: list[dict[str, Any]] = [resultado.trace for resultado in resultados]
    # Reconstruir usage_opencode en el mismo orden determinista (no en orden de llegada).
    usage_opencode: dict[str, dict[str, Any]] = {}
    for resultado in resultados:
        _acumular_usage_opencode(usage_opencode, str(resultado.attempt["modelo"]), resultado.usage_opencode)

    if omitidos:
        estado = "incompleta_por_presupuesto"
        motivo_cierre = f"{motivo_cierre} (intentos omitidos: {omitidos})"
    elif motivo_proveedor is not None:
        estado = "incompleta_por_presupuesto"
        motivo_cierre = motivo_proveedor
    else:
        estado = "completa"
        motivo_cierre = None

    if fecha is not None:
        fecha_fin = fecha_inicio
    else:
        fecha_fin = datetime.now(UTC).isoformat(timespec="seconds")

    usage_juez, costo_juez_fallback = _resumen_usage_juez(attempts)

    # Costo real del Proveedor primero (usage.list_cost de todas las llamadas hechas);
    # si el usage no cubre los modelos con Intentos ok, fallback al costo por Intento
    # solo si está completo. Misma regla que report.py para que run.json y report.json coincidan.
    modelos_esperados = modelos_con_intentos_ok(attempts, modelos)
    costo_modelos_usage = sum_usage_list_cost(usage_opencode, modelos_esperados)
    costo_modelos_intentos = sum_cost([attempt.get("costo_usd") for attempt in attempts])
    costo_modelos: float | None = costo_modelos_usage if costo_modelos_usage is not None else costo_modelos_intentos
    costo_juez_usage = sum_usage_list_cost(usage_juez)
    costo_juez: float | None = costo_juez_usage if costo_juez_usage is not None else costo_juez_fallback
    if costo_modelos is None or costo_juez is None:
        costo_total: float | None = None
    else:
        costo_total = float(costo_modelos) + float(costo_juez)
    costos_por_modelo_usd = costos_por_modelo_usage(usage_opencode, modelos)

    run: dict[str, Any] = {
        "run_id": run_id,
        "fecha_inicio": fecha_inicio,
        "fecha_fin": fecha_fin,
        "provider": provider_name,
        "modelos": modelos,
        "base_url": base_url,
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
            "composicion": composicion(tasks),
        },
        "config": config,
        "config_sha256": config_sha256,
        "juez": juez_run,
        "usage_opencode": usage_opencode,
        "usage_juez": usage_juez,
        "costo_modelos_usd": costo_modelos,
        "costo_juez_usd": costo_juez,
        "costo_total_usd": costo_total,
        "costos_por_modelo_usd": costos_por_modelo_usd,
        "costo_atribuible_intentos_usd": costo_modelos_intentos,
        "ic95": {
            "metodo": "bootstrap percentil estratificado por categoría y Tarea (Wilson sobre intentos para k=1)",
            "replicas": bootstrap_replicas,
            "semilla": bootstrap_seed,
        },
        "estado": estado,
        "motivo_cierre": motivo_cierre,
        "resumen_metricas": {},
    }

    report = build_report(
        run,
        attempts,
        calibracion=load_calibracion(out_dir),
        bootstrap_replicas=bootstrap_replicas,
        bootstrap_seed=bootstrap_seed,
    )
    run["resumen_metricas"] = {
        modelo: {
            "general": datos["general"],
            "por_categoria": datos["por_categoria"],
            "por_origen": datos["por_origen"],
            "por_tipo_rag": datos["por_tipo_rag"],
            "juez_resumen": datos["juez_resumen"],
        }
        for modelo, datos in report["modelos"].items()
    }

    _escribir_json(directorio / "run.json", run)
    _escribir_jsonl(ruta_attempts, attempts)
    _escribir_jsonl(ruta_traces, traces)
    write_report(directorio, report)
    return run
