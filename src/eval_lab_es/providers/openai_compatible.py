"""Proveedor OpenAI-compatible (OpenCode Go) con presupuesto, costos, latencia y replay.

Detalles verificados de OpenCode Go (21/12/2026):
- `POST {base_url}/chat/completions` con `Authorization: Bearer <clave>`,
  `Content-Type: application/json`, `User-Agent: eval-lab-es/0.1` y
  `x-opencode-session` obligatorio.
- `usage.opencode.list_cost` es el costo real cuando viene; si no, se usa la
  tabla de precios configurada (USD por millón de tokens); si tampoco hay,
  `cost_usd` es `None` ("no disponible", nunca 0).
- La clave nunca aparece en mensajes, excepciones, `repr` ni logs.
"""

from __future__ import annotations

import copy
import json
import math
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import httpx

from eval_lab_es.providers.base import (
    ChatMessage,
    ChatProvider,
    ChatRequest,
    ChatResponse,
    ProviderError,
    ToolCall,
    ToolSpec,
)

USER_AGENT = "eval-lab-es/0.1"
DEFAULT_RETRY_BACKOFF_S = 0.5
MAX_ERROR_DETAIL_CHARS = 300
_REDACTADO = "[redactado]"


def _sanitize_value(value: Any, secret: str) -> Any:
    """Sustituye apariciones de la clave en strings de forma recursiva."""
    if isinstance(value, str):
        return value.replace(secret, _REDACTADO) if secret else value
    if isinstance(value, dict):
        return {str(clave): _sanitize_value(valor, secret) for clave, valor in value.items()}
    if isinstance(value, list):
        return [_sanitize_value(valor, secret) for valor in value]
    return value


def _numero_no_negativo(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    numero = float(value)
    if numero < 0:
        return None
    return numero


def _normalizar_precios(precios: Mapping[str, Any] | None) -> dict[str, tuple[float, float]]:
    """Normaliza `{modelo: (entrada, salida)}`, dicts con precios o `ModelConfig`."""
    if not precios:
        return {}
    resultado: dict[str, tuple[float, float]] = {}
    for modelo, valor in precios.items():
        entrada: Any
        salida: Any
        if isinstance(valor, (tuple, list)):
            if len(valor) != 2:
                raise ValueError(f"Precio inválido para '{modelo}': se espera (entrada, salida)")
            entrada, salida = valor[0], valor[1]
        elif isinstance(valor, Mapping):
            entrada = valor.get(
                "entrada_por_millon",
                valor.get("precio_entrada_por_millon_usd", valor.get("input")),
            )
            salida = valor.get(
                "salida_por_millon",
                valor.get("precio_salida_por_millon_usd", valor.get("output")),
            )
        elif hasattr(valor, "precio_entrada_por_millon_usd") and hasattr(valor, "precio_salida_por_millon_usd"):
            entrada = getattr(valor, "precio_entrada_por_millon_usd")  # noqa: B009 - duck typing de ModelConfig
            salida = getattr(valor, "precio_salida_por_millon_usd")  # noqa: B009
        else:
            raise ValueError(f"Precio inválido para '{modelo}': se espera (entrada, salida) o un objeto con precios")
        if entrada is None or salida is None:
            # Sin ambos precios el costo de este modelo queda "no disponible".
            continue
        if (
            isinstance(entrada, bool)
            or not isinstance(entrada, (int, float))
            or isinstance(salida, bool)
            or not isinstance(salida, (int, float))
        ):
            raise ValueError(f"Precio inválido para '{modelo}': entrada y salida deben ser números")
        if entrada < 0 or salida < 0:
            raise ValueError(f"Precio inválido para '{modelo}': los precios no pueden ser negativos")
        resultado[str(modelo)] = (float(entrada), float(salida))
    return resultado


def _normalizar_rate_limits(valor: Mapping[str, float | None] | None) -> dict[str, float]:
    """Normaliza `{modelo: rpm}`; None y 0 deshabilitan el pacing de ese modelo."""
    if not valor:
        return {}
    resultado: dict[str, float] = {}
    for modelo, rpm in valor.items():
        if not isinstance(modelo, str) or not modelo.strip():
            raise ValueError("rate_limit_rpm_por_modelo requiere nombres de modelo no vacíos")
        if rpm is None:
            continue
        if isinstance(rpm, bool) or not isinstance(rpm, (int, float)):
            raise ValueError(f"rate_limit_rpm_por_modelo['{modelo}'] debe ser un número >= 0")
        numero = float(rpm)
        if not math.isfinite(numero) or numero < 0:
            raise ValueError(f"rate_limit_rpm_por_modelo['{modelo}'] debe ser un número >= 0")
        if numero == 0:
            continue
        resultado[modelo.strip()] = numero
    return resultado


def _mensaje_a_openai(mensaje: ChatMessage) -> dict[str, Any]:
    datos: dict[str, Any] = {"role": mensaje.role}
    if mensaje.role == "tool":
        # Formato OpenAI de tool: solo role, tool_call_id y content. Incluir `name`
        # rompe el traductor de Anthropic en OpenCode Go (HTTP 400:
        # "anthropic-messages cannot preserve named conversation participants").
        datos["tool_call_id"] = mensaje.tool_call_id
        datos["content"] = mensaje.content if mensaje.content is not None else ""
    else:
        datos["content"] = mensaje.content
        if mensaje.role == "assistant" and mensaje.tool_calls:
            datos["tool_calls"] = [
                {
                    "id": llamada.id,
                    "type": "function",
                    "function": {
                        "name": llamada.name,
                        "arguments": json.dumps(llamada.arguments, ensure_ascii=False, sort_keys=True),
                    },
                }
                for llamada in mensaje.tool_calls
            ]
    # No se serializa `ChatMessage.name` a nivel de mensaje (ningún rol): el nombre de
    # la herramienta viaja en `tool_calls[].function.name` y el `tool_call_id` enlaza
    # el resultado. `name` en mensajes dispara el mismo rechazo del traductor Anthropic.
    return datos


def _tool_a_openai(tool: ToolSpec) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters,
        },
    }


class OpenAICompatibleProvider(ChatProvider):
    """Cliente OpenAI-compatible con reintentos acotados, pacing, presupuesto y métricas de uso."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        session_id: str,
        timeout_s: float = 60.0,
        max_retries: int = 1,
        presupuesto_usd: float | None = None,
        presupuesto_por_modelo_usd: float | None = None,
        precios: Mapping[str, Any] | None = None,
        rate_limit_rpm_por_modelo: Mapping[str, float] | None = None,
        transport: httpx.BaseTransport | None = None,
        retry_backoff_s: float = DEFAULT_RETRY_BACKOFF_S,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.perf_counter,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        if not isinstance(base_url, str) or not base_url.strip():
            raise ValueError("base_url es obligatorio para OpenAICompatibleProvider")
        if not isinstance(api_key, str) or not api_key.strip():
            raise ProviderError("sin_clave", "pendiente de clave OpenCode Go: no se recibió OPENCODE_API_KEY")
        if not isinstance(session_id, str) or not session_id.strip():
            raise ValueError("session_id es obligatorio para el header x-opencode-session")
        if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 0:
            raise ValueError("max_retries debe ser un entero >= 0")
        if timeout_s <= 0:
            raise ValueError("timeout_s debe ser > 0")
        if presupuesto_usd is not None and presupuesto_usd < 0:
            raise ValueError("presupuesto_usd no puede ser negativo")
        if presupuesto_por_modelo_usd is not None and presupuesto_por_modelo_usd < 0:
            raise ValueError("presupuesto_por_modelo_usd no puede ser negativo")
        if retry_backoff_s < 0:
            raise ValueError("retry_backoff_s no puede ser negativo")

        self.base_url = base_url.strip().rstrip("/")
        self._api_key = api_key.strip()
        self.session_id = session_id.strip()
        self.timeout_s = float(timeout_s)
        self.max_retries = max_retries
        self.precios = _normalizar_precios(precios)
        self.rate_limit_rpm_por_modelo = _normalizar_rate_limits(rate_limit_rpm_por_modelo)
        self._rate_locks: dict[str, threading.Lock] = {
            modelo: threading.Lock() for modelo in self.rate_limit_rpm_por_modelo
        }
        self._rate_ultimo_inicio: dict[str, float] = {}
        self._presupuesto_usd = None if presupuesto_usd is None else float(presupuesto_usd)
        self._presupuesto_por_modelo_usd = (
            None if presupuesto_por_modelo_usd is None else float(presupuesto_por_modelo_usd)
        )
        self._retry_backoff_s = float(retry_backoff_s)
        self._sleep = sleep
        self._clock = clock
        # El pacing usa `monotonic` si se inyecta; si no, reutiliza `clock` (perf_counter, monótono).
        self._monotonic = clock if monotonic is None else monotonic
        self._client = httpx.Client(timeout=httpx.Timeout(self.timeout_s), transport=transport)
        self._lock = threading.Lock()
        self._gasto_global = 0.0
        self._gasto_por_modelo: dict[str, float] = {}
        self._usage: dict[str, dict[str, Any]] = {}

    def __repr__(self) -> str:
        return (
            f"OpenAICompatibleProvider(base_url={self.base_url!r}, "
            f"session_id={self.session_id!r}, api_key={_REDACTADO!r})"
        )

    def close(self) -> None:
        """Cierra el cliente HTTP subyacente."""
        self._client.close()

    # --- Pacing por modelo ---------------------------------------------------

    def _pace_request(self, model: str) -> None:
        """Espacia los inicios de request de un modelo según su límite RPM.

        Usa un lock por modelo (no bloquea a otros modelos): mientras un request
        espera el intervalo, solo se serializan los requests de ese mismo modelo.
        """
        rpm = self.rate_limit_rpm_por_modelo.get(model)
        if not rpm:
            return
        intervalo = 60.0 / rpm
        with self._rate_locks[model]:
            ahora = self._monotonic()
            ultimo = self._rate_ultimo_inicio.get(model)
            if ultimo is not None:
                espera = intervalo - (ahora - ultimo)
                if espera > 0:
                    self._sleep(espera)
                    # Aun con un sleep falso que no avance el reloj, reservamos el inicio mínimo.
                    ahora = max(self._monotonic(), ultimo + intervalo)
            self._rate_ultimo_inicio[model] = ahora

    # --- Presupuesto ---------------------------------------------------------

    def _check_budget(self, model: str) -> None:
        with self._lock:
            if self._presupuesto_usd is not None and self._gasto_global >= self._presupuesto_usd:
                raise ProviderError(
                    "presupuesto_agotado",
                    f"Presupuesto global agotado ({self._gasto_global:.6f} >= {self._presupuesto_usd:.6f} USD)",
                )
            if self._presupuesto_por_modelo_usd is not None:
                gasto_modelo = self._gasto_por_modelo.get(model, 0.0)
                if gasto_modelo >= self._presupuesto_por_modelo_usd:
                    raise ProviderError(
                        "presupuesto_agotado",
                        f"Presupuesto agotado para el modelo '{model}' "
                        f"({gasto_modelo:.6f} >= {self._presupuesto_por_modelo_usd:.6f} USD)",
                    )

    def register_cost(self, model: str, cost_usd: float | None) -> None:
        """Registra un costo ya conocido; se comprueba antes de cada request."""
        if cost_usd is None:
            return
        if isinstance(cost_usd, bool) or not isinstance(cost_usd, (int, float)) or cost_usd < 0:
            raise ValueError("cost_usd debe ser un número >= 0 o None")
        with self._lock:
            self._gasto_global += float(cost_usd)
            self._gasto_por_modelo[model] = self._gasto_por_modelo.get(model, 0.0) + float(cost_usd)

    # --- Uso acumulado -------------------------------------------------------

    def _registrar_usage(self, model: str, respuesta: ChatResponse) -> None:
        with self._lock:
            entrada = self._usage.setdefault(
                model,
                {
                    "list_cost_usd": None,
                    "allowance_usd": None,
                    "tokens": {"prompt": 0, "completion": 0, "total": 0},
                    "requests": 0,
                },
            )
            entrada["requests"] += 1
            tokens = entrada["tokens"]
            tokens["prompt"] += respuesta.prompt_tokens
            tokens["completion"] += respuesta.completion_tokens
            tokens["total"] += respuesta.total_tokens
            if respuesta.provider_usage is not None:
                list_cost = _numero_no_negativo(respuesta.provider_usage.get("list_cost"))
                if list_cost is not None:
                    actual = entrada["list_cost_usd"]
                    entrada["list_cost_usd"] = list_cost if actual is None else actual + list_cost
                allowance = _numero_no_negativo(respuesta.provider_usage.get("allowance"))
                if allowance is not None:
                    entrada["allowance_usd"] = allowance

    @property
    def usage_opencode(self) -> dict[str, dict[str, Any]]:
        """Resumen por modelo: `{list_cost_usd, allowance_usd, tokens, requests}`."""
        with self._lock:
            return copy.deepcopy(self._usage)

    # --- Request/response ----------------------------------------------------

    def _build_body(self, request: ChatRequest) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": request.model,
            "messages": [_mensaje_a_openai(mensaje) for mensaje in request.messages],
            "max_tokens": request.max_tokens,
        }
        if request.temperature is not None:
            body["temperature"] = request.temperature
        if request.reasoning_effort is not None:
            body["reasoning_effort"] = request.reasoning_effort
        if request.seed is not None:
            body["seed"] = request.seed
        if request.tools:
            body["tools"] = [_tool_a_openai(tool) for tool in request.tools]
        if request.response_format is not None:
            body["response_format"] = request.response_format
        return body

    def _detalle_error(self, response: httpx.Response) -> str:
        texto = ""
        try:
            data = response.json()
        except ValueError:
            data = None
        if isinstance(data, dict):
            error = data.get("error")
            if isinstance(error, dict) and isinstance(error.get("message"), str):
                texto = error["message"]
            elif isinstance(error, str):
                texto = error
            elif isinstance(data.get("detail"), str):
                texto = data["detail"]
        if not texto:
            texto = response.text
        limpio = " ".join(texto.split())
        if len(limpio) > MAX_ERROR_DETAIL_CHARS:
            limpio = limpio[: MAX_ERROR_DETAIL_CHARS - 3] + "..."
        return str(_sanitize_value(limpio, self._api_key))

    def _error_por_status(self, response: httpx.Response) -> ProviderError:
        status = response.status_code
        detalle = self._detalle_error(response)
        sufijo = f": {detalle}" if detalle else ""
        if status in (401, 403):
            return ProviderError(
                "autenticacion",
                f"Autenticación rechazada por el Proveedor (HTTP {status}){sufijo}",
            )
        if status == 429:
            return ProviderError(
                "limite_velocidad",
                f"Límite de velocidad del Proveedor (HTTP 429){sufijo}",
                retryable=True,
            )
        if 500 <= status <= 599:
            return ProviderError(
                "servidor",
                f"Error del servidor del Proveedor (HTTP {status}){sufijo}",
                retryable=True,
            )
        if status == 400:
            return ProviderError(
                "peticion_invalida",
                f"Petición inválida rechazada por el Proveedor (HTTP 400){sufijo}",
            )
        return ProviderError("http_error", f"Error HTTP {status} del Proveedor{sufijo}")

    def _enviar(self, url: str, headers: dict[str, str], body: dict[str, Any], model: str) -> httpx.Response:
        for intento in range(self.max_retries + 1):
            if intento > 0:
                self._pace_request(model)
            error: ProviderError
            try:
                response = self._client.post(url, headers=headers, json=body)
            except httpx.TimeoutException:
                error = ProviderError(
                    "tiempo_agotado",
                    f"Tiempo agotado tras {self.timeout_s:g} s (intento {intento + 1})",
                    retryable=True,
                )
            except httpx.RequestError as exc:
                raise ProviderError(
                    "http_error",
                    f"Error de conexión con el Proveedor ({type(exc).__name__})",
                ) from None
            else:
                if 200 <= response.status_code < 300:
                    return response
                error = self._error_por_status(response)

            if not error.retryable or intento >= self.max_retries:
                raise error
            self._sleep(self._retry_backoff_s * (2**intento))
        raise ProviderError("http_error", "No se pudo completar la petición al Proveedor")

    def _parsear_respuesta(
        self,
        response: httpx.Response,
        request: ChatRequest,
        latency_ms: float,
    ) -> ChatResponse:
        try:
            data = response.json()
        except ValueError:
            raise ProviderError(
                "respuesta_invalida",
                "El Proveedor devolvió una respuesta que no es JSON válido",
            ) from None
        if not isinstance(data, dict):
            raise ProviderError("respuesta_invalida", "La respuesta del Proveedor debe ser un objeto JSON")

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ProviderError("respuesta_invalida", "La respuesta del Proveedor no contiene choices[0]")
        choice = choices[0]
        message = choice.get("message")
        if not isinstance(message, dict):
            raise ProviderError("respuesta_invalida", "La respuesta del Proveedor no contiene choices[0].message")

        contenido = message.get("content")
        if contenido is None:
            content = ""
        elif isinstance(contenido, str):
            content = contenido
        else:
            raise ProviderError("respuesta_invalida", "choices[0].message.content debe ser texto o null")

        tool_calls: list[ToolCall] = []
        tool_calls_raw = message.get("tool_calls")
        if tool_calls_raw is not None:
            if not isinstance(tool_calls_raw, list):
                raise ProviderError("respuesta_invalida", "choices[0].message.tool_calls debe ser una lista")
            for indice, item in enumerate(tool_calls_raw):
                if not isinstance(item, dict):
                    raise ProviderError("respuesta_invalida", f"tool_calls[{indice}] debe ser un objeto")
                funcion = item.get("function")
                if not isinstance(funcion, dict):
                    raise ProviderError("respuesta_invalida", f"tool_calls[{indice}].function debe ser un objeto")
                nombre = funcion.get("name")
                if not isinstance(nombre, str) or not nombre:
                    raise ProviderError("respuesta_invalida", f"tool_calls[{indice}].function.name es obligatorio")
                argumentos_raw = funcion.get("arguments", "")
                if argumentos_raw is None or argumentos_raw == "":
                    argumentos: dict[str, Any] = {}
                elif isinstance(argumentos_raw, str):
                    try:
                        parseados = json.loads(argumentos_raw)
                    except json.JSONDecodeError:
                        raise ProviderError(
                            "respuesta_invalida",
                            f"Los argumentos de la herramienta '{nombre}' no son JSON válido",
                        ) from None
                    if not isinstance(parseados, dict):
                        raise ProviderError(
                            "respuesta_invalida",
                            f"Los argumentos de la herramienta '{nombre}' deben ser un objeto JSON",
                        )
                    argumentos = parseados
                elif isinstance(argumentos_raw, dict):
                    argumentos = argumentos_raw
                else:
                    raise ProviderError(
                        "respuesta_invalida",
                        f"Los argumentos de la herramienta '{nombre}' deben ser texto JSON",
                    )
                id_raw = item.get("id")
                if isinstance(id_raw, str) and id_raw:
                    call_id = id_raw
                else:
                    call_id = f"call_{indice}"
                tool_calls.append(ToolCall(id=call_id, name=nombre, arguments=argumentos))

        finish_reason_raw = choice.get("finish_reason")
        finish_reason = finish_reason_raw if isinstance(finish_reason_raw, str) else None

        usage_raw = data.get("usage")
        if usage_raw is not None and not isinstance(usage_raw, dict):
            raise ProviderError("respuesta_invalida", "usage debe ser un objeto JSON")
        usage: dict[str, Any] = usage_raw if isinstance(usage_raw, dict) else {}
        prompt_tokens = self._token(usage.get("prompt_tokens"), "usage.prompt_tokens")
        completion_tokens = self._token(usage.get("completion_tokens"), "usage.completion_tokens")
        if usage.get("total_tokens") is None:
            total_tokens = prompt_tokens + completion_tokens
        else:
            total_tokens = self._token(usage.get("total_tokens"), "usage.total_tokens")

        opencode_raw = usage.get("opencode")
        provider_usage: dict[str, Any] | None = None
        if isinstance(opencode_raw, dict):
            sanitizado = _sanitize_value(opencode_raw, self._api_key)
            if isinstance(sanitizado, dict):
                provider_usage = sanitizado

        cost_usd = self._calcular_costo(request.model, provider_usage, prompt_tokens, completion_tokens)
        raw_sanitizado = _sanitize_value(data, self._api_key)
        raw: dict[str, Any] = raw_sanitizado if isinstance(raw_sanitizado, dict) else {}

        return ChatResponse(
            content=content,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
            cost_usd=cost_usd,
            provider_usage=provider_usage,
            raw=raw,
        )

    @staticmethod
    def _token(valor: Any, campo: str) -> int:
        if valor is None:
            return 0
        if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
            raise ProviderError("respuesta_invalida", f"{campo} debe ser un entero no negativo")
        return valor

    def _calcular_costo(
        self,
        model: str,
        provider_usage: dict[str, Any] | None,
        prompt_tokens: int,
        completion_tokens: int,
    ) -> float | None:
        if provider_usage is not None:
            list_cost = _numero_no_negativo(provider_usage.get("list_cost"))
            if list_cost is not None:
                return list_cost
        precio = self.precios.get(model)
        if precio is None:
            return None
        entrada, salida = precio
        return (prompt_tokens / 1_000_000.0) * entrada + (completion_tokens / 1_000_000.0) * salida

    def complete(self, request: ChatRequest) -> ChatResponse:
        """Envía la petición al endpoint OpenAI-compatible y normaliza la respuesta."""
        self._check_budget(request.model)
        body = self._build_body(request)
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
            "x-opencode-session": self.session_id,
        }
        url = f"{self.base_url}/chat/completions"
        # El pacing ocurre antes de empezar a medir la latencia del request.
        self._pace_request(request.model)
        inicio = self._clock()
        response = self._enviar(url, headers, body, request.model)
        latency_ms = (self._clock() - inicio) * 1000.0
        respuesta = self._parsear_respuesta(response, request, latency_ms)
        self.register_cost(request.model, respuesta.cost_usd)
        self._registrar_usage(request.model, respuesta)
        return respuesta


# --- Grabación y replay ------------------------------------------------------

_CAMPOS_SENSIBLES = frozenset(
    {
        "authorization",
        "headers",
        "api_key",
        "apikey",
        "x-api-key",
        "cookie",
        "set-cookie",
        "proxy-authorization",
    }
)


def _sanitize_record(value: Any) -> Any:
    """Quita headers/claves y redacta tokens Bearer antes de grabar."""
    if isinstance(value, Mapping):
        resultado: dict[str, Any] = {}
        for clave, val in value.items():
            if str(clave).lower() in _CAMPOS_SENSIBLES:
                continue
            resultado[str(clave)] = _sanitize_record(val)
        return resultado
    if isinstance(value, (list, tuple)):
        return [_sanitize_record(val) for val in value]
    if isinstance(value, str) and value.lower().startswith("bearer "):
        return f"Bearer {_REDACTADO}"
    return value


class RecordingProvider(ChatProvider):
    """Envuelve a otro Proveedor y graba request/response sanitizados en JSONL."""

    def __init__(self, inner: ChatProvider, record_path: str | Path) -> None:
        self._inner = inner
        self._ruta = Path(record_path)
        self._ruta.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._secuencia = 0

    @property
    def record_path(self) -> Path:
        return self._ruta

    def _siguiente_secuencia(self) -> int:
        with self._lock:
            secuencia = self._secuencia
            self._secuencia += 1
            return secuencia

    def _escribir(self, registro: dict[str, Any]) -> None:
        linea = json.dumps(registro, ensure_ascii=False, sort_keys=True) + "\n"
        with self._lock:
            with self._ruta.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(linea)

    def complete(self, request: ChatRequest) -> ChatResponse:
        secuencia = self._siguiente_secuencia()
        contexto = request.context if isinstance(request.context, Mapping) else {}
        request_sanitizado = _sanitize_record(request.model_dump(mode="json"))
        registro: dict[str, Any] = {
            "secuencia": secuencia,
            "model": request.model,
            "task_id": contexto.get("task_id"),
            "repeticion": contexto.get("repeticion"),
            "paso": contexto.get("paso"),
            "request": request_sanitizado,
        }
        try:
            respuesta = self._inner.complete(request)
        except ProviderError as exc:
            mensaje_sanitizado = _sanitize_record(exc.message)
            registro["error"] = {
                "code": exc.code,
                "message": mensaje_sanitizado if isinstance(mensaje_sanitizado, str) else str(mensaje_sanitizado),
                "retryable": bool(exc.retryable),
            }
            self._escribir(registro)
            raise
        response_sanitizada = _sanitize_record(respuesta.model_dump(mode="json"))
        registro["response"] = response_sanitizada
        self._escribir(registro)
        return respuesta


def _cargar_registros(ruta: Path) -> list[dict[str, Any]]:
    try:
        texto = ruta.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"No se pudo leer la grabación de replay {ruta}: {exc}") from exc
    registros: list[dict[str, Any]] = []
    for numero, linea in enumerate(texto.splitlines(), start=1):
        if not linea.strip():
            continue
        try:
            data = json.loads(linea)
        except json.JSONDecodeError as exc:
            raise ValueError(f"La grabación {ruta} tiene JSON inválido en la línea {numero}: {exc.msg}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"La grabación {ruta} debe tener objetos JSON por línea (línea {numero})")
        registros.append(data)
    if not registros:
        raise ValueError(f"La grabación de replay {ruta} está vacía")
    return registros


class ReplayProvider(ChatProvider):
    """Reproduce una grabación JSONL sin red por (modelo, task_id, repetición, paso) o secuencia."""

    def __init__(self, record_path: str | Path) -> None:
        self._ruta = Path(record_path)
        registros = _cargar_registros(self._ruta)
        self._por_clave: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
        self._por_secuencia: dict[int, dict[str, Any]] = {}
        for indice, registro in enumerate(registros):
            secuencia = registro.get("secuencia", indice)
            if isinstance(secuencia, bool) or not isinstance(secuencia, int) or secuencia < 0:
                raise ValueError(f"La grabación {self._ruta} tiene una secuencia inválida en la línea {indice + 1}")
            self._por_secuencia[secuencia] = registro
            model = registro.get("model")
            task_id = registro.get("task_id")
            repeticion = registro.get("repeticion")
            paso = registro.get("paso")
            if isinstance(model, str) and task_id is not None and repeticion is not None and paso is not None:
                clave = (model, str(task_id), str(repeticion), str(paso))
                self._por_clave.setdefault(clave, []).append(registro)
        self._siguiente_secuencia = 0
        self._lock = threading.Lock()

    def complete(self, request: ChatRequest) -> ChatResponse:
        contexto = request.context if isinstance(request.context, Mapping) else {}
        task_id = contexto.get("task_id")
        repeticion = contexto.get("repeticion")
        paso = contexto.get("paso")
        registro: dict[str, Any] | None = None
        if task_id is not None and repeticion is not None and paso is not None:
            clave = (request.model, str(task_id), str(repeticion), str(paso))
            with self._lock:
                candidatos = self._por_clave.get(clave)
                if not candidatos:
                    raise ProviderError(
                        "sin_guion",
                        f"No hay grabación para el modelo '{request.model}', tarea '{task_id}', "
                        f"repetición {repeticion}, paso {paso}",
                    )
                registro = candidatos.pop(0) if len(candidatos) > 1 else candidatos[0]
        else:
            with self._lock:
                secuencia = self._siguiente_secuencia
                self._siguiente_secuencia += 1
                registro = self._por_secuencia.get(secuencia)
                if registro is None:
                    raise ProviderError(
                        "guion_agotado",
                        f"La grabación de replay se agotó en la secuencia {secuencia}",
                    )

        error = registro.get("error")
        if isinstance(error, dict):
            raise ProviderError(
                str(error.get("code", "http_error")),
                str(error.get("message", "")),
                retryable=bool(error.get("retryable", False)),
            )
        respuesta_raw = registro.get("response")
        if not isinstance(respuesta_raw, dict):
            raise ProviderError("respuesta_invalida", "El registro de replay no contiene una respuesta válida")
        try:
            return ChatResponse.model_validate(respuesta_raw)
        except ValueError:
            raise ProviderError("respuesta_invalida", "El registro de replay tiene una respuesta inválida") from None
