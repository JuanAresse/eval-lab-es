"""Adapta escenarios versionados de Vox al esquema v1 de Eval-lab ES.

Qué hace
--------
- Lee un checkout de Vox (`--vox-repo` o variable de entorno `VOX_REPO`) y
  busca bancos versionados en `backend/evals/bancos/*.json` cuyo campo `banco` sea
  `tool_calling` o `memoria`.
- Verifica la licencia MIT del repositorio (`LICENSE`), la confirmación de
  reutilización de P2 en `backend/evals/README.md` y, para cada banco presente:
  `schema_version == 1`, manifiesto embebido (`algoritmo == "sha256"`, `sha256`,
  `n_casos`, `categorias`), ids únicos y forma básica de los casos.
- Vox hashea el **JSON canónico del banco sin el campo `manifiesto`** (claves
  ordenadas, sin espacios, UTF-8; ADR 0008 de Vox), no los bytes del archivo. El
  SHA-256 del archivo en disco con saltos LF se calcula solo para el reporte.
- Si los bancos no cumplen el contrato de publicación (falta alguno, tiene menos
  de 20 casos o sigue siendo el tracer bullet de 3 casos) o no hay confirmación
  de P2, informa `pendiente de P2`, no escribe Tareas y termina con código 0.
- Si se cumple el contrato, adapta hasta `--max-tareas` (20) Tareas con ids
  `vx-tc-NN` / `vx-mem-NN`, `origen: "vox"` y `origen_detalle` completo, valida
  cada Tarea con `parse_task` y escribe el JSONL (ordenado por `id`).

Contrato de adaptación
----------------------
Tool calling (`backend/evals/bancos/tool_calling.json`):
- Solo se adaptan casos `idioma == "es"` que ejerciten una herramienta mapeada
  al simulador (`consultar_clima`) y tengan `herramientas_requeridas` /
  `llamadas_requeridas` no vacías. Se descartan y reportan los casos en inglés,
  los conversacionales `sin_herramienta` y los que usan otras herramientas
  (`hora_fecha`, `abrir_web`, `temporizador`, `recordatorio`, `notas`, `listas`,
  `recuerdo`, `buscar_web`), multi-herramienta, argumentos inválidos esperados
  o efectos externos.
- Herramienta `clima` -> `consultar_clima(ciudad)`:
  * Éxito (`resultado.ok: true`): exige una única llamada con `{"ciudad": ...}`,
    deriva `temperatura_c` y `condicion` del texto de respuesta esperado
    (`guion_fake.chat_replies[-1].texto`, con temperatura explícita en grados/°C y
    una condición de la lista reconocida) y arma `setup.mundo.clima`.
    `respuesta_contiene` es robusto: `[ciudad, parte_entera_abs]` (p. ej.
    14.5 -> `["Madrid", "14"]`), sin literales `14,5`/`14.5`.
  * Error estructurado `ciudad_no_encontrada`: `mundo.clima` vacío, se exige la
    llamada; `respuesta_contiene = [ciudad]` (p. ej. «Ciudad Inexistente»), no el
    texto literal del buffer de Vox.

Memoria (`backend/evals/bancos/memoria.json`):
- Solo escenarios resueltos con la herramienta explícita `recuerdo`
  (`guardar`/`olvidar`) sin extracción automática, embeddings ni fallback: cada
  `paso` con `guion_fake.chat_replies` se convierte en una sesión
  `{perfil, mensaje}` (2–5 pasos); se completan a 2 perfiles si el caso usa uno.
- `esperado.recuerdos[perfil].criticos[].contiene` (o una palabra clave mínima
  normalizada derivada de `exactos`/`contiene`) -> `recuerdos_esperados`
  (anclas como `ana`, `cacahuetes`, `cafe`, `bombero`, no frases canónicas);
  `no_contiene` y las anclas de los otros perfiles -> `recuerdos_prohibidos`;
  `memoria_inicial` vacía. En sesiones con pregunta se agrega `respuestas_sesion`
  con las anclas/prohibidos del perfil.
- Se exige al menos un ancla positiva; los casos de olvido sin expectativa
  positiva (no-op pasaría) y los escenarios de extracción automática,
  actualizar/contradecir por extracción, embeddings, fallback, conteo exacto,
  prompt y métricas de Vox se omiten y reportan con su motivo.

Datos personales/secretos
-------------------------
Un caso se omite si contiene patrones evidentes de claves, correos o secretos.
Solo se copian campos necesarios; no se incluyen guiones del Proveedor falso ni
configuración de Vox.

Uso
---
    python scripts/adaptar_vox.py --vox-repo DIR [--out JSONL] [--max-tareas 20]
    # o definir VOX_REPO=DIR y omitir --vox-repo

Devuelve 0 si adapta o si queda `pendiente de P2` (sin escribir); devuelve 1 con
error legible ante licencia no MIT, hash alterado o banco inválido.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from eval_lab_es.categories import normalize_text  # noqa: E402
from eval_lab_es.schemas import parse_task  # noqa: E402

DEFAULT_OUT = REPO_ROOT / "datasets" / "v0.1" / "tareas" / "vox.jsonl"

BANCOS_REL = Path("backend") / "evals" / "bancos"
README_EVALS_REL = Path("backend") / "evals" / "README.md"
LICENSE_REL = Path("LICENSE")

FUENTE = "vox"
LICENCIA = "MIT"
ATRIBUCION = "Juan Arese — Vox (JuanAresse/asistente-ia-voz)"
MAX_TAREAS_DEFAULT = 20
BANCOS_ESPERADOS: tuple[str, ...] = ("tool_calling", "memoria")
MIN_CASOS_PUBLICACION: dict[str, int] = {"tool_calling": 20, "memoria": 20}
OBJETIVO_VOX: dict[str, str] = {"tool_calling": "50 casos", "memoria": "30 escenarios"}

_CONFIRMACION_P2_RE = re.compile(
    r"P2\s+confirma\s+que\s+P4\s+\(Eval-lab ES\)\s+puede\s+reutilizar\s+hasta\s+20\s+escenarios",
    re.IGNORECASE,
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_TEMPERATURA_RE = re.compile(r"(-?\d+(?:[.,]\d+)?)\s*(?:grados|°\s*c|º\s*c|degrees?|℃)", re.IGNORECASE)
_CONDICIONES_CLIMA: tuple[str, ...] = (
    "parcialmente nublado",
    "partly cloudy",
    "llovizna",
    "drizzle",
    "nublado",
    "cloudy",
    "soleado",
    "sunny",
    "despejado",
    "clear",
    "lluvia",
    "rain",
    "tormenta",
    "storm",
    "nieve",
    "snow",
    "viento",
    "wind",
    "fresco",
    "cool",
    "caluroso",
    "hot",
)
_CONDICIONES_NORMALIZADAS: tuple[tuple[str, str], ...] = tuple(
    (normalize_text(frase), frase) for frase in _CONDICIONES_CLIMA
)
_STOPWORDS_CLAVE: frozenset[str] = frozenset(
    """
    a al algo ante con contra de del desde donde el ella ellos en entre era es esa ese eso esta este esto
    la las le les lo los mas me mi mis mucho muy no nos o os otra otro para pero por porque que se sea segun
    sin sobre solo son su sus tal tambien tanto te tiene tienen todo todos tras tu tus un una unas uno unos
    y ya como gusta gustan encanta encantan
    """.split()
)
_PATRONES_SENSIBLES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("posible clave/API key", re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}\b")),
    ("posible correo electrónico", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    (
        "posible secreto",
        re.compile(r"(?i)\b(?:api[_-]?key|secret|password|contrase[nñ]a)\s*[:=]\s*\S+"),
    ),
)


class ErrorAdaptacion(ValueError):
    """Error de dominio al verificar o adaptar los bancos de Vox."""


class _CasoNoAdaptable(Exception):
    """Motivo por el que un caso concreto de Vox se omite (no es un error del banco)."""


@dataclass(frozen=True)
class BancoVox:
    """Banco de Vox verificado y metadatos de procedencia."""

    nombre: str
    ruta: Path
    archivo: str
    datos: dict[str, Any]
    sha256_manifiesto: str
    sha256_archivo_lf: str

    @property
    def casos(self) -> list[dict[str, Any]]:
        casos = self.datos["casos"]
        assert isinstance(casos, list)
        return casos


@dataclass
class ResultadoAdaptacion:
    """Resultado de correr el adaptador: adaptado, pendiente de P2 o sin Tareas."""

    estado: str
    bancos: dict[str, BancoVox] = field(default_factory=dict)
    confirmacion_p2: bool = False
    confirmacion_detalle: str = ""
    pendientes: list[str] = field(default_factory=list)
    tareas: list[dict[str, Any]] = field(default_factory=list)
    omitidos: list[dict[str, str]] = field(default_factory=list)
    max_tareas: int = MAX_TAREAS_DEFAULT


def sha256_lf(path: Path) -> str:
    """SHA-256 de los bytes del archivo con saltos CRLF normalizados a LF."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def sha256_canonico_banco(banco: dict[str, Any]) -> str:
    """SHA-256 del JSON canónico del banco sin `manifiesto` (algoritmo de Vox, ADR 0008)."""
    sin_manifiesto = {clave: valor for clave, valor in banco.items() if clave != "manifiesto"}
    try:
        texto = json.dumps(
            sin_manifiesto,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ErrorAdaptacion(f"El banco de Vox no se puede serializar como JSON canónico: {exc}") from exc
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def _leer_json(path: Path, descripcion: str) -> Any:
    try:
        texto = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ErrorAdaptacion(f"No se pudo leer {descripcion} en {path}: {exc}") from exc
    try:
        return json.loads(texto)
    except json.JSONDecodeError as exc:
        raise ErrorAdaptacion(f"{descripcion} no es JSON válido en {path}: {exc.msg}") from exc


def verificar_licencia(vox_repo: Path) -> None:
    """Exige `LICENSE` con texto MIT verificable; si falta o no es MIT, falla."""
    ruta = vox_repo / LICENSE_REL
    if not ruta.is_file():
        raise ErrorAdaptacion(f"Licencia MIT no verificada: falta {LICENSE_REL} en {vox_repo}")
    try:
        texto = ruta.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ErrorAdaptacion(f"No se pudo leer la licencia {ruta}: {exc}") from exc
    if "MIT License" not in texto or "Permission is hereby granted, free of charge" not in texto:
        raise ErrorAdaptacion(
            f"Licencia MIT no verificada: {ruta} no contiene una licencia MIT reconocible "
            "(se esperaba 'MIT License' y la concesión de permiso)"
        )


def verificar_confirmacion_p2(vox_repo: Path) -> tuple[bool, str]:
    """Busca la confirmación explícita de P2 para reutilizar hasta 20 escenarios."""
    ruta = vox_repo / README_EVALS_REL
    if not ruta.is_file():
        return False, f"falta {README_EVALS_REL.as_posix()}"
    try:
        texto = ruta.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return False, f"no se pudo leer {README_EVALS_REL.as_posix()}: {exc}"
    normalizado = " ".join(texto.replace("*", "").replace("_", "").split())
    if _CONFIRMACION_P2_RE.search(normalizado):
        return True, f"encontrada en {README_EVALS_REL.as_posix()}"
    return (
        False,
        f"{README_EVALS_REL.as_posix()} no contiene 'P2 confirma que P4 (Eval-lab ES) puede reutilizar "
        "hasta 20 escenarios'",
    )


def _verificar_banco(datos: dict[str, Any], nombre: str, ruta: Path) -> None:
    if datos.get("schema_version") != 1 or isinstance(datos.get("schema_version"), bool):
        raise ErrorAdaptacion(f"El banco '{nombre}' en {ruta} debe declarar schema_version = 1")
    if datos.get("banco") != nombre:
        raise ErrorAdaptacion(f"El banco en {ruta} declara banco={datos.get('banco')!r}, se esperaba '{nombre}'")
    version = datos.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ErrorAdaptacion(f"El banco '{nombre}' en {ruta} debe declarar version entera positiva")
    casos = datos.get("casos")
    if not isinstance(casos, list):
        raise ErrorAdaptacion(f"El banco '{nombre}' en {ruta} debe tener una lista 'casos'")
    manifiesto = datos.get("manifiesto")
    if not isinstance(manifiesto, dict):
        raise ErrorAdaptacion(f"El banco '{nombre}' en {ruta} no tiene manifiesto embebido")
    if manifiesto.get("algoritmo") != "sha256":
        raise ErrorAdaptacion(
            f"El manifiesto del banco '{nombre}' debe declarar algoritmo = 'sha256' "
            f"(tiene {manifiesto.get('algoritmo')!r})"
        )
    sha_declarado = manifiesto.get("sha256")
    if not isinstance(sha_declarado, str) or not _SHA256_RE.fullmatch(sha_declarado):
        raise ErrorAdaptacion(f"El manifiesto del banco '{nombre}' no declara un sha256 hexadecimal de 64 caracteres")
    sha_calculado = sha256_canonico_banco(datos)
    if sha_declarado != sha_calculado:
        raise ErrorAdaptacion(
            f"sha256 del manifiesto no coincide para {ruta.name} ('{nombre}'): declarado {sha_declarado}, "
            f"calculado {sha_calculado} (Vox hashea el JSON canónico sin 'manifiesto' con claves ordenadas, "
            "sin espacios y UTF-8, no los bytes del archivo; ¿banco o manifiesto alterado?)"
        )
    n_declarado = manifiesto.get("n_casos")
    if isinstance(n_declarado, bool) or not isinstance(n_declarado, int) or n_declarado != len(casos):
        raise ErrorAdaptacion(
            f"n_casos del manifiesto de '{nombre}' no coincide con los casos del banco "
            f"({n_declarado!r} != {len(casos)})"
        )
    ids: list[str] = []
    categorias: set[str] = set()
    for indice, caso in enumerate(casos):
        if not isinstance(caso, dict):
            raise ErrorAdaptacion(f"El banco '{nombre}' tiene un caso que no es objeto en el índice {indice}")
        caso_id = caso.get("id")
        if not isinstance(caso_id, str) or not caso_id.strip():
            raise ErrorAdaptacion(f"El banco '{nombre}' tiene un caso sin id válido en el índice {indice}")
        categoria_caso = caso.get("categoria")
        if not isinstance(categoria_caso, str) or not categoria_caso.strip():
            raise ErrorAdaptacion(f"El banco '{nombre}' ({caso_id}) no declara categoria válida")
        enunciado = caso.get("enunciado")
        if not isinstance(enunciado, str) or not enunciado.strip():
            raise ErrorAdaptacion(f"El banco '{nombre}' ({caso_id}) no declara enunciado válido")
        ids.append(caso_id)
        categorias.add(categoria_caso)
    duplicados = sorted({caso_id for caso_id in ids if ids.count(caso_id) > 1})
    if duplicados:
        raise ErrorAdaptacion(f"El banco '{nombre}' tiene ids duplicados: {', '.join(duplicados)}")
    categorias_declaradas = manifiesto.get("categorias")
    if categorias_declaradas != sorted(categorias):
        raise ErrorAdaptacion(
            f"categorias del manifiesto de '{nombre}' no coinciden con el banco "
            f"({categorias_declaradas!r} != {sorted(categorias)!r})"
        )


def descubrir_bancos(vox_repo: Path) -> dict[str, BancoVox]:
    """Busca y verifica los bancos `tool_calling` y `memoria` en `backend/evals/bancos/*.json`."""
    directorio = vox_repo / BANCOS_REL
    if not directorio.is_dir():
        return {}
    bancos: dict[str, BancoVox] = {}
    for ruta in sorted(directorio.glob("*.json")):
        datos = _leer_json(ruta, f"el banco de Vox '{ruta.name}'")
        if not isinstance(datos, dict):
            if ruta.stem in BANCOS_ESPERADOS:
                raise ErrorAdaptacion(f"El banco '{ruta.stem}' en {ruta} debe ser un objeto JSON")
            continue
        nombre = datos.get("banco")
        if nombre not in BANCOS_ESPERADOS:
            if ruta.stem in BANCOS_ESPERADOS:
                raise ErrorAdaptacion(f"El archivo {ruta.name} declara banco={nombre!r}; se esperaba '{ruta.stem}'")
            continue
        assert isinstance(nombre, str)
        if nombre in bancos:
            raise ErrorAdaptacion(f"Hay más de un archivo de banco para '{nombre}': {bancos[nombre].ruta} y {ruta}")
        _verificar_banco(datos, nombre, ruta)
        manifiesto = datos["manifiesto"]
        assert isinstance(manifiesto, dict)
        sha_manifiesto = manifiesto["sha256"]
        assert isinstance(sha_manifiesto, str)
        bancos[nombre] = BancoVox(
            nombre=nombre,
            ruta=ruta,
            archivo=ruta.relative_to(vox_repo).as_posix(),
            datos=datos,
            sha256_manifiesto=sha_manifiesto,
            sha256_archivo_lf=sha256_lf(ruta),
        )
    return bancos


def _verificar_sin_datos_sensibles(caso: dict[str, Any]) -> None:
    texto = json.dumps(caso, ensure_ascii=False)
    for descripcion, patron in _PATRONES_SENSIBLES:
        if patron.search(texto):
            raise _CasoNoAdaptable(f"{descripcion} detectado en el caso fuente")


def _clave_minima_recuerdo(texto: str) -> str:
    """Deriva una subcadena mínima normalizada y robusta de una expectativa de Vox.

    Descarta complementos tras «sin» (p. ej. «café sin azúcar» -> «café»), quita
    stopwords y se queda con la última palabra de contenido (p. ej. «El Usuario
    se llama Ana» -> «ana», «Trabaja como bombero» -> «bombero»).
    """
    normalizado = normalize_text(texto).split(" sin ", 1)[0]
    tokens = re.findall(r"[a-z0-9]+", normalizado)
    utiles = [token for token in tokens if token not in _STOPWORDS_CLAVE and len(token) >= 3]
    if not utiles:
        utiles = [token for token in tokens if token not in _STOPWORDS_CLAVE] or tokens
    if not utiles:
        raise _CasoNoAdaptable(f"no se pudo derivar una clave mínima del recuerdo esperado: {texto!r}")
    return utiles[-1]


def _anclas_recuerdo(info: dict[str, Any], perfil: str) -> list[str]:
    """Expectativas positivas mínimas normalizadas de recuerdos para un perfil."""
    criticos = info.get("criticos")
    anclas: list[str] = []
    if criticos is not None:
        if not isinstance(criticos, list):
            raise _CasoNoAdaptable(f"esperado.recuerdos['{perfil}'].criticos debe ser una lista")
        for critico in criticos:
            if not isinstance(critico, dict):
                raise _CasoNoAdaptable(f"esperado.recuerdos['{perfil}'].criticos tiene un elemento inválido")
            contiene = critico.get("contiene")
            if contiene is None:
                continue
            if not isinstance(contiene, str) or not contiene.strip():
                raise _CasoNoAdaptable(f"esperado.recuerdos['{perfil}'].criticos[].contiene debe ser texto no vacío")
            ancla = normalize_text(contiene)
            if ancla and ancla not in anclas:
                anclas.append(ancla)
    if anclas:
        return anclas
    for campo in ("exactos", "contiene"):
        valor = info.get(campo, [])
        if valor is None:
            continue
        if not isinstance(valor, list) or any(not isinstance(item, str) or not item.strip() for item in valor):
            raise _CasoNoAdaptable(f"esperado.recuerdos['{perfil}'].{campo} debe ser una lista de textos")
        for item in valor:
            ancla = _clave_minima_recuerdo(item)
            if ancla not in anclas:
                anclas.append(ancla)
    return anclas


def _etiquetas_vox(caso: dict[str, Any], categoria_tarea: str) -> list[str]:
    etiquetas = ["vox", categoria_tarea]
    categoria_vox = caso.get("categoria")
    if isinstance(categoria_vox, str) and categoria_vox.strip():
        valor = f"vox_categoria:{categoria_vox}"
        if valor not in etiquetas:
            etiquetas.append(valor)
    idioma = caso.get("idioma")
    if isinstance(idioma, str) and idioma.strip():
        valor = f"idioma:{idioma}"
        if valor not in etiquetas:
            etiquetas.append(valor)
    return etiquetas


def _derivar_clima(caso: dict[str, Any]) -> tuple[float, str]:
    guion = caso.get("guion_fake")
    if not isinstance(guion, dict):
        raise _CasoNoAdaptable("falta guion_fake para derivar los datos del clima")
    replies = guion.get("chat_replies")
    if not isinstance(replies, list) or not replies:
        raise _CasoNoAdaptable("guion_fake sin chat_replies para derivar los datos del clima")
    ultima = replies[-1]
    if not isinstance(ultima, dict) or not isinstance(ultima.get("texto"), str) or not ultima["texto"].strip():
        raise _CasoNoAdaptable("la última respuesta del guion no tiene texto para derivar el clima")
    texto = ultima["texto"]
    coincidencia = _TEMPERATURA_RE.search(texto)
    if coincidencia is None:
        raise _CasoNoAdaptable(
            "no se pudo derivar temperatura_c del texto de respuesta esperado (se esperaba número con grados/°C)"
        )
    try:
        temperatura = float(coincidencia.group(1).replace(",", "."))
    except ValueError as exc:
        raise _CasoNoAdaptable("la temperatura derivada no es un número válido") from exc
    normalizado = normalize_text(texto)
    condicion = next(
        (frase for frase_norm, frase in _CONDICIONES_NORMALIZADAS if frase_norm in normalizado),
        None,
    )
    if condicion is None:
        raise _CasoNoAdaptable(
            "no se pudo derivar la condición del clima del texto esperado (frase de condición no reconocida)"
        )
    return temperatura, condicion


def _base_tarea(
    caso: dict[str, Any],
    banco: BancoVox,
    *,
    categoria: str,
    setup: dict[str, Any],
    verificador: dict[str, Any],
    transformacion: str,
) -> dict[str, Any]:
    caso_id = caso["id"]
    assert isinstance(caso_id, str)
    return {
        "schema_version": 1,
        "categoria": categoria,
        "origen": "vox",
        "origen_detalle": {
            "fuente": FUENTE,
            "archivo": banco.archivo,
            "sha256": banco.sha256_manifiesto,
            "licencia": LICENCIA,
            "atribucion": ATRIBUCION,
            "id_origen": caso_id,
            "transformacion": transformacion,
        },
        "enunciado": caso["enunciado"],
        "etiquetas": _etiquetas_vox(caso, categoria),
        "setup": setup,
        "verificador": verificador,
    }


def _adaptar_tool_calling(caso: dict[str, Any], banco: BancoVox) -> dict[str, Any]:
    idioma = caso.get("idioma")
    if idioma != "es":
        raise _CasoNoAdaptable(
            f"caso en idioma {idioma!r} descartado: solo se adaptan casos de tool calling en español"
        )
    esperado = caso.get("esperado")
    if not isinstance(esperado, dict):
        raise _CasoNoAdaptable("sin campo esperado")
    if esperado.get("estado_turno") != "completado":
        raise _CasoNoAdaptable("estado_turno distinto de 'completado'")
    pasos_max = esperado.get("pasos_max")
    if isinstance(pasos_max, bool) or not isinstance(pasos_max, int) or not 1 <= pasos_max <= 6:
        raise _CasoNoAdaptable("pasos_max ausente o fuera del rango admitido 1..6")
    efectos = esperado.get("efectos", [])
    if efectos not in ([], None):
        raise _CasoNoAdaptable("declara efectos externos no verificables en Eval-lab ES")
    herramientas = esperado.get("herramientas")
    if not isinstance(herramientas, list):
        raise _CasoNoAdaptable("sin lista esperado.herramientas")
    if esperado.get("sin_herramientas") is True or not herramientas:
        raise _CasoNoAdaptable(
            "caso conversacional sin herramientas descartado: se exige al menos una herramienta mapeada "
            "al simulador de Eval-lab ES"
        )
    if esperado.get("sin_herramientas") is not False:
        raise _CasoNoAdaptable("sin_herramientas debe ser false cuando hay herramientas")
    nombres: list[str] = []
    for herramienta in herramientas:
        if not isinstance(herramienta, dict) or not isinstance(herramienta.get("nombre"), str):
            raise _CasoNoAdaptable("herramienta esperada sin nombre válido")
        nombres.append(herramienta["nombre"])
    no_soportadas = sorted({nombre for nombre in nombres if nombre != "clima"})
    if no_soportadas:
        raise _CasoNoAdaptable("herramienta(s) de Vox no soportadas: " + ", ".join(no_soportadas))
    if len(herramientas) != 1:
        raise _CasoNoAdaptable("solo se admite una llamada a clima por caso")
    herramienta = herramientas[0]
    argumentos = herramienta.get("argumentos")
    if (
        not isinstance(argumentos, dict)
        or set(argumentos) != {"ciudad"}
        or not isinstance(argumentos.get("ciudad"), str)
        or not argumentos["ciudad"].strip()
    ):
        raise _CasoNoAdaptable("argumentos de clima no soportados (se espera exactamente {'ciudad': texto})")
    ciudad = argumentos["ciudad"]
    resultado = herramienta.get("resultado")
    if not isinstance(resultado, dict) or not isinstance(resultado.get("ok"), bool):
        raise _CasoNoAdaptable("resultado esperado de clima inválido")
    llamada_requerida = {"herramienta": "consultar_clima", "argumentos": {"ciudad": ciudad}}
    if resultado["ok"] is True:
        temperatura, condicion = _derivar_clima(caso)
        clima = {ciudad: {"temperatura_c": temperatura, "condicion": condicion}}
        mundo = {"clima": clima}
        estado_final: dict[str, Any] = {"clima": clima}
        parte_entera = str(abs(int(temperatura)))
        respuesta_contiene = [ciudad] if ciudad == parte_entera else [ciudad, parte_entera]
        transformacion = (
            "Adaptación al esquema v1: herramienta de Vox 'clima' mapeada a 'consultar_clima' con la misma "
            f"ciudad; mundo.clima derivado del texto de respuesta esperado (temperatura_c={temperatura}, "
            f"condicion='{condicion}'); respuesta_contiene robusta con la ciudad y la parte entera de la "
            f"temperatura ('{parte_entera}'), sin literales de coma/punto decimal."
        )
    elif resultado["ok"] is False and resultado.get("error") == "ciudad_no_encontrada":
        mundo = {"clima": {}}
        estado_final = {"clima": {}}
        respuesta_contiene = [ciudad]
        transformacion = (
            "Adaptación al esquema v1: error estructurado de Vox 'ciudad_no_encontrada' mapeado a "
            "'consultar_clima' con mundo.clima vacío; se exige la llamada y que la respuesta mencione "
            "la ciudad consultada."
        )
    else:
        raise _CasoNoAdaptable(f"resultado esperado de clima no soportado: {resultado!r}")
    verificador = {
        "tipo": "tool_calling",
        "herramientas_requeridas": ["consultar_clima"],
        "llamadas_requeridas": [llamada_requerida],
        "estado_final": estado_final,
        "respuesta_contiene": respuesta_contiene,
        "prohibir_herramientas": [],
    }
    setup = {"mundo": mundo, "max_pasos": pasos_max}
    _verificar_sin_datos_sensibles(caso)
    return _base_tarea(
        caso,
        banco,
        categoria="tool_calling",
        setup=setup,
        verificador=verificador,
        transformacion=transformacion,
    )


def _adaptar_memoria(caso: dict[str, Any], banco: BancoVox) -> dict[str, Any]:
    pasos = caso.get("pasos")
    if not isinstance(pasos, list) or not 2 <= len(pasos) <= 5:
        raise _CasoNoAdaptable("se esperaban entre 2 y 5 pasos/sesiones")
    perfiles_vistos: list[str] = []
    sesiones: list[dict[str, str]] = []
    for indice, paso in enumerate(pasos):
        if not isinstance(paso, dict):
            raise _CasoNoAdaptable(f"paso {indice} no es un objeto")
        perfil = paso.get("perfil")
        mensaje = paso.get("enunciado")
        if not isinstance(perfil, str) or not perfil.strip():
            raise _CasoNoAdaptable(f"paso {indice} sin perfil válido")
        if not isinstance(mensaje, str) or not mensaje.strip():
            raise _CasoNoAdaptable(f"paso {indice} sin enunciado válido")
        if perfil not in perfiles_vistos:
            perfiles_vistos.append(perfil)
        guion = paso.get("guion_fake")
        if not isinstance(guion, dict):
            raise _CasoNoAdaptable(f"paso {indice} sin guion_fake explícito con la herramienta recuerdo")
        extras = sorted(set(guion) - {"chat_replies"})
        if extras:
            raise _CasoNoAdaptable(
                "usa extracción automática/embeddings u opciones no soportadas: " + ", ".join(extras)
            )
        replies = guion.get("chat_replies")
        if not isinstance(replies, list) or not replies:
            raise _CasoNoAdaptable(f"paso {indice} sin chat_replies en guion_fake")
        for reply in replies:
            if not isinstance(reply, dict):
                raise _CasoNoAdaptable(f"paso {indice} con reply de guion inválido")
            tool_calls = reply.get("tool_calls", [])
            if not isinstance(tool_calls, list):
                raise _CasoNoAdaptable(f"paso {indice} con tool_calls inválidos")
            for llamada in tool_calls:
                if not isinstance(llamada, dict) or llamada.get("name") != "recuerdo":
                    raise _CasoNoAdaptable("el guion usa una herramienta distinta de 'recuerdo'")
                argumentos = llamada.get("arguments")
                if not isinstance(argumentos, dict) or argumentos.get("accion") not in {"guardar", "olvidar"}:
                    raise _CasoNoAdaptable("llamada a recuerdo con acción no soportada")
        sesiones.append({"perfil": perfil, "mensaje": mensaje})
    if len(perfiles_vistos) == 1:
        perfiles = [perfiles_vistos[0], "B" if perfiles_vistos[0] != "B" else "A"]
    elif len(perfiles_vistos) == 2:
        perfiles = list(perfiles_vistos)
    else:
        raise _CasoNoAdaptable(f"el esquema v1 exige exactamente 2 perfiles y el caso usa {len(perfiles_vistos)}")
    esperado = caso.get("esperado")
    if not isinstance(esperado, dict):
        raise _CasoNoAdaptable("sin campo esperado")
    recuerdos = esperado.get("recuerdos")
    if not isinstance(recuerdos, dict):
        raise _CasoNoAdaptable("sin mapa esperado.recuerdos")
    recuerdos_esperados: dict[str, list[str]] = {}
    recuerdos_prohibidos: dict[str, list[str]] = {}
    for perfil, info in recuerdos.items():
        if perfil not in perfiles:
            raise _CasoNoAdaptable(f"esperado.recuerdos referencia un perfil desconocido: {perfil!r}")
        if not isinstance(info, dict):
            raise _CasoNoAdaptable(f"esperado.recuerdos['{perfil}'] no es un objeto")
        anclas = _anclas_recuerdo(info, perfil)
        if anclas:
            recuerdos_esperados[perfil] = anclas
        negativos = info.get("no_contiene", [])
        if negativos is None:
            negativos = []
        if not isinstance(negativos, list) or any(not isinstance(item, str) or not item.strip() for item in negativos):
            raise _CasoNoAdaptable(f"esperado.recuerdos['{perfil}'].no_contiene debe ser una lista de textos")
        normalizados: list[str] = []
        for item in negativos:
            clave = normalize_text(item)
            if clave and clave not in normalizados:
                normalizados.append(clave)
        if normalizados:
            recuerdos_prohibidos[perfil] = normalizados
    if not any(recuerdos_esperados.values()):
        raise _CasoNoAdaptable(
            "caso sin expectativa positiva de recuerdo (p. ej. olvidar sin dato restante): "
            "no se puede distinguir una acción efectiva de no hacer nada"
        )
    for perfil in perfiles:
        prohibidos = recuerdos_prohibidos.setdefault(perfil, [])
        for otro in perfiles:
            if otro == perfil:
                continue
            for ancla in recuerdos_esperados.get(otro, []):
                if ancla not in prohibidos:
                    prohibidos.append(ancla)
        if not prohibidos:
            recuerdos_prohibidos.pop(perfil, None)
    respuestas_sesion: list[dict[str, Any]] = []
    for indice, sesion in enumerate(sesiones):
        mensaje = sesion["mensaje"]
        if "?" not in mensaje and "¿" not in mensaje:
            continue
        perfil = sesion["perfil"]
        contiene = list(recuerdos_esperados.get(perfil, []))
        no_contiene = list(recuerdos_prohibidos.get(perfil, []))
        if contiene or no_contiene:
            respuestas_sesion.append({"sesion": indice, "contiene": contiene, "no_contiene": no_contiene})
    setup = {
        "perfiles": perfiles,
        "memoria_inicial": {perfil: [] for perfil in perfiles},
        "sesiones": sesiones,
    }
    verificador = {
        "tipo": "memoria",
        "recuerdos_esperados": recuerdos_esperados,
        "recuerdos_prohibidos": recuerdos_prohibidos,
        "respuestas_sesion": respuestas_sesion,
    }
    transformacion = (
        "Adaptación al esquema v1: pasos de Vox como sesiones por perfil (2–5; perfiles completados a 2); "
        "expectativas mínimas normalizadas por recuerdo (críticos o palabra clave) como recuerdos_esperados, "
        "prohibidos entre perfiles y respuestas_sesion en sesiones de pregunta; memoria_inicial vacía; el "
        "guion_fake no se incluye; sin extracción automática, embeddings, conteo exacto ni prompt literal."
    )
    _verificar_sin_datos_sensibles(caso)
    return _base_tarea(
        caso,
        banco,
        categoria="memoria",
        setup=setup,
        verificador=verificador,
        transformacion=transformacion,
    )


def _adaptar_banco(
    banco: BancoVox,
    adaptador: Callable[[dict[str, Any], BancoVox], dict[str, Any]],
    omitidos: list[dict[str, str]],
) -> list[dict[str, Any]]:
    candidatos: list[dict[str, Any]] = []
    for caso in banco.casos:
        caso_id = caso["id"]
        assert isinstance(caso_id, str)
        try:
            candidatos.append(adaptador(caso, banco))
        except _CasoNoAdaptable as exc:
            omitidos.append({"banco": banco.nombre, "id_origen": caso_id, "motivo": str(exc)})
    return candidatos


def _id_origen_de(base: dict[str, Any]) -> str:
    detalle = base["origen_detalle"]
    assert isinstance(detalle, dict)
    id_origen = detalle["id_origen"]
    assert isinstance(id_origen, str)
    return id_origen


def _seleccionar(
    candidatos_tool: list[dict[str, Any]],
    candidatos_memoria: list[dict[str, Any]],
    max_tareas: int,
    omitidos: list[dict[str, str]],
) -> list[dict[str, Any]]:
    tool = sorted(candidatos_tool, key=_id_origen_de)
    memoria = sorted(candidatos_memoria, key=_id_origen_de)
    seleccion: list[tuple[str, dict[str, Any]]] = []
    indice_tool = 0
    indice_memoria = 0
    while len(seleccion) < max_tareas and (indice_tool < len(tool) or indice_memoria < len(memoria)):
        if indice_tool < len(tool):
            seleccion.append(("tool_calling", tool[indice_tool]))
            indice_tool += 1
            if len(seleccion) >= max_tareas:
                break
        if indice_memoria < len(memoria):
            seleccion.append(("memoria", memoria[indice_memoria]))
            indice_memoria += 1
    for base in tool[indice_tool:]:
        omitidos.append(
            {
                "banco": "tool_calling",
                "id_origen": _id_origen_de(base),
                "motivo": f"excede el límite de {max_tareas} Tareas (selección round-robin determinista)",
            }
        )
    for base in memoria[indice_memoria:]:
        omitidos.append(
            {
                "banco": "memoria",
                "id_origen": _id_origen_de(base),
                "motivo": f"excede el límite de {max_tareas} Tareas (selección round-robin determinista)",
            }
        )

    tareas: list[dict[str, Any]] = []
    contadores = {"tool_calling": 0, "memoria": 0}
    prefijos = {"tool_calling": "vx-tc", "memoria": "vx-mem"}
    for categoria, base in seleccion:
        contadores[categoria] += 1
        tarea_id = f"{prefijos[categoria]}-{contadores[categoria]:02d}"
        datos = {
            "schema_version": base["schema_version"],
            "id": tarea_id,
            **{clave: valor for clave, valor in base.items() if clave != "schema_version"},
        }
        try:
            tarea = parse_task(datos).model_dump(mode="json")
        except ValueError as exc:
            raise ErrorAdaptacion(
                f"La Tarea adaptada {tarea_id} (origen {_id_origen_de(base)}) no cumple el esquema v1: {exc}"
            ) from exc
        tareas.append(tarea)
    tareas.sort(key=lambda tarea: tarea["id"])
    return tareas


def generar(vox_repo: Path, max_tareas: int = MAX_TAREAS_DEFAULT) -> ResultadoAdaptacion:
    """Verifica Vox y, si el contrato de publicación se cumple, adapta hasta `max_tareas` Tareas."""
    if not 1 <= max_tareas <= MAX_TAREAS_DEFAULT:
        raise ErrorAdaptacion(f"--max-tareas debe estar entre 1 y {MAX_TAREAS_DEFAULT} (recibido: {max_tareas})")
    if not vox_repo.is_dir():
        raise ErrorAdaptacion(f"No existe el repositorio de Vox en {vox_repo}")
    verificar_licencia(vox_repo)
    confirmacion_ok, confirmacion_detalle = verificar_confirmacion_p2(vox_repo)
    bancos = descubrir_bancos(vox_repo)
    pendientes: list[str] = []
    if not confirmacion_ok:
        pendientes.append(f"confirmación de P2 no verificada: {confirmacion_detalle}")
    for nombre in BANCOS_ESPERADOS:
        banco = bancos.get(nombre)
        if banco is None:
            pendientes.append(f"falta el banco versionado '{nombre}' en {BANCOS_REL.as_posix()}/")
            continue
        cantidad = len(banco.casos)
        minimo = MIN_CASOS_PUBLICACION[nombre]
        if cantidad < minimo:
            extra = " (parece el tracer bullet de 3 casos)" if nombre == "tool_calling" and cantidad == 3 else ""
            pendientes.append(
                f"banco '{nombre}' tiene {cantidad} casos y el contrato de publicación exige al menos {minimo}"
                f"{extra}; objetivo de Vox: {OBJETIVO_VOX[nombre]}"
            )
    resultado = ResultadoAdaptacion(
        estado="pendiente_p2",
        bancos=bancos,
        confirmacion_p2=confirmacion_ok,
        confirmacion_detalle=confirmacion_detalle,
        pendientes=pendientes,
        max_tareas=max_tareas,
    )
    if pendientes:
        return resultado

    omitidos: list[dict[str, str]] = []
    candidatos_tool = _adaptar_banco(bancos["tool_calling"], _adaptar_tool_calling, omitidos)
    candidatos_memoria = _adaptar_banco(bancos["memoria"], _adaptar_memoria, omitidos)
    tareas = _seleccionar(candidatos_tool, candidatos_memoria, max_tareas, omitidos)
    omitidos.sort(key=lambda item: (item["banco"], item["id_origen"]))
    resultado.estado = "adaptado" if tareas else "sin_tareas_adaptables"
    resultado.tareas = tareas
    resultado.omitidos = omitidos
    return resultado


def escribir_tareas(tareas: Sequence[dict[str, Any]], out_path: Path) -> None:
    """Escribe el JSONL de Tareas adaptadas (UTF-8, LF, ordenado por id)."""
    contenido = "".join(json.dumps(tarea, ensure_ascii=False) + "\n" for tarea in tareas)
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(contenido, encoding="utf-8", newline="\n")
    except OSError as exc:
        raise ErrorAdaptacion(f"No se pudo escribir el JSONL de Tareas Vox en {out_path}: {exc}") from exc


def imprimir_reporte(resultado: ResultadoAdaptacion, out_path: Path) -> None:
    """Imprime en stdout el estado, verificación de bancos, Tareas y casos omitidos."""
    etiquetas_estado = {
        "pendiente_p2": "pendiente de P2",
        "adaptado": "adaptado",
        "sin_tareas_adaptables": "sin Tareas adaptables",
    }
    print(f"Estado: {etiquetas_estado.get(resultado.estado, resultado.estado)}")
    print(f"Licencia MIT: verificada en {LICENSE_REL.as_posix()}")
    if resultado.confirmacion_p2:
        print(f"Confirmación P2: {resultado.confirmacion_detalle}")
    else:
        print(f"Confirmación P2: no verificada ({resultado.confirmacion_detalle})")
    print("Bancos Vox:")
    for nombre in BANCOS_ESPERADOS:
        banco = resultado.bancos.get(nombre)
        if banco is None:
            print(f"  - {nombre}: ausente en {BANCOS_REL.as_posix()}/")
            continue
        print(
            f"  - {nombre}: {len(banco.casos)} casos; manifiesto sha256={banco.sha256_manifiesto}; "
            f"archivo_lf_sha256={banco.sha256_archivo_lf}; archivo={banco.archivo}"
        )
    if resultado.estado == "pendiente_p2":
        print("Pendiente de P2:")
        for pendiente in resultado.pendientes:
            print(f"  - {pendiente}")
        print("No se escribieron Tareas Vox.")
        return
    if resultado.estado == "sin_tareas_adaptables":
        print("No hay Tareas Vox adaptables con el contrato de adaptación actual; no se escribió el JSONL.")
        if resultado.omitidos:
            print("Omitidos:")
            for omitido in resultado.omitidos:
                print(f"  - {omitido['banco']}/{omitido['id_origen']}: {omitido['motivo']}")
        return
    por_categoria: dict[str, int] = {}
    for tarea in resultado.tareas:
        por_categoria[tarea["categoria"]] = por_categoria.get(tarea["categoria"], 0) + 1
    resumen_categorias = ", ".join(f"{clave}={valor}" for clave, valor in sorted(por_categoria.items()))
    print(f"Tareas Vox adaptadas: {len(resultado.tareas)} ({resumen_categorias}); límite {resultado.max_tareas}")
    for tarea in resultado.tareas:
        detalle = tarea["origen_detalle"]
        print(f"  - {tarea['id']} <- {detalle['id_origen']}")
    if resultado.omitidos:
        print("Omitidos:")
        for omitido in resultado.omitidos:
            print(f"  - {omitido['banco']}/{omitido['id_origen']}: {omitido['motivo']}")
    print(f"Tareas: {out_path}")


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Adapta escenarios versionados de Vox (tool calling y memoria) al esquema v1 de Eval-lab ES."
    )
    parser.add_argument(
        "--vox-repo",
        type=Path,
        default=None,
        help="Checkout de Vox a leer (solo lectura; default: variable de entorno VOX_REPO).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"JSONL de Tareas v1 de salida (default: {DEFAULT_OUT}).",
    )
    parser.add_argument(
        "--max-tareas",
        type=int,
        default=MAX_TAREAS_DEFAULT,
        help=f"Máximo de Tareas a adaptar (1..{MAX_TAREAS_DEFAULT}; default: {MAX_TAREAS_DEFAULT}).",
    )
    args = parser.parse_args(argv)
    if args.vox_repo is None:
        vox_env = os.environ.get("VOX_REPO", "").strip()
        if vox_env:
            args.vox_repo = Path(vox_env)
        else:
            parser.error("--vox-repo es obligatorio (o definí la variable de entorno VOX_REPO)")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        resultado = generar(args.vox_repo, args.max_tareas)
        if resultado.estado == "adaptado":
            escribir_tareas(resultado.tareas, args.out)
        imprimir_reporte(resultado, args.out)
    except ErrorAdaptacion as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
