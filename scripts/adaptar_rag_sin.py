"""Adapta los bancos públicos de desarrollo/regresión de rag-sin (v2 y v3) al esquema v1.

Qué hace
--------
- Lee SOLO `banco-final-v2.json` y `banco-final-v3.json` junto con sus manifiestos
  `manifiesto-v2.json` y `manifiesto-v3.json` desde `--bancos-dir`.
- Verifica `sha256_banco` contra el manifiesto normalizando saltos CRLF a LF
  (`UTF-8, saltos LF`), igual que `verificar_bancos_evaluacion_sin.py` de rag-sin.
  Si el hash no coincide, falla sin escribir salidas.
- Se niega a procesar cualquier caso fuera de la lista pública autorizada:
  los 40 respondibles de v2 (`v2-01`…`v2-08`, `v2-13`…`v2-20`, `v2-25`…`v2-32`,
  `v2-37`…`v2-44`, `v2-49`…`v2-56`) y las 20 insuficiencias nuevas de v3
  (`v3-i01`…`v3-i20`). No lee ni acepta el holdout v4 ni archivos no autorizados.
- Selección de composición (reajuste del 21/12/2026, tras P2 y el ticket 10):
  emite 45 Tareas = 25 respondibles de v2 (5 por cada categoría SIN, elegidas
  de forma explícita y determinista conservando el orden por id dentro de cada
  categoría) + las 20 insuficiencias nuevas de v3 (todas, 4 por categoría SIN).
- Emite `datasets/v0.1/tareas/rag_sin.jsonl` (45 Tareas ordenadas por `id`) y
  `datasets/v0.1/tareas/rag_sin_trazabilidad.json`, que conserva el caso original
  completo (incluidos `contenido_minimo`, `evidencia_faltante` literal y las
  referencias documentales) para auditoría.

Mapeo al esquema v1
-------------------
- Respondibles v2: `id` = `rs-rag-` + id original (`v2-01` → `rs-rag-v2-01`);
  `setup.pasajes` = un pasaje por ancla de `evidencia_requerida` con ids `P1..Pn`
  y `texto` = `ancla_de_control` (o, para celdas cotejadas sin ancla, el texto
  `Fila «…», columna «…»: valor.` derivado de `celda`); `verificador.esperado`
  = `responder`, `evidencia_requerida` = ids de los pasajes, `claves_respuesta`
  revisadas, `usar_juez: true`.
- Insuficiencias v3: `id` = `rs-rag-v3-NN` para `v3-iNN`; `setup.pasajes` = un
  pasaje por ancla de `evidencia_parcial` con ids `E1..En`; `verificador.esperado`
  = `abstenerse`, `claves_faltante` derivadas de `evidencia_faltante`,
  `claves_prohibidas` (vacías si no hay un dato inventado concreto fijado),
  `usar_juez: true`.
- `enunciado` = `pregunta` sin cambios; `etiquetas` conserva categoría SIN
  original, habilidades, `rag_sin` y `origen:v2-respondible` u
  `origen:v3-insuficiencia`.

Método de derivación de claves
------------------------------
1. Heurística determinista (`derivar_claves_automaticas`): normaliza el texto
   (casefold, sin acentos, espacios colapsados), prioriza números/importes/horas
   y palabras de contenido (≥5 letras, fuera de stopwords y con bonus si no
   están en la pregunta). Es el punto de partida reproducible para casos nuevos.
2. Revisión manual de las 45 Tareas seleccionadas (25 respondibles y 20
   insuficiencias; 21/12/2026): se fijaron listas de 2–4 claves para
   respondibles (`CLAVES_REVISADAS_RESPUESTA`: términos distintivos del
   `contenido_minimo` que también aparecen en los pasajes) y de 1–3 claves para
   insuficiencias (`CLAVES_REVISADAS_FALTANTE`: términos del `evidencia_faltante`
   que no aparecen en los pasajes). El mapa de respondibles conserva la revisión
   de los 40 casos públicos y se aplica a las 25 seleccionadas. El script valida
   que cada clave normalizada sea subcadena del texto fuente, que no sea la
   pregunta y que en respondibles esté respaldada por los pasajes.
3. `claves_prohibidas`: quedan vacías en las insuficiencias porque la fuente no
   fija un dato inventado concreto que una abstención honesta no diría; el Juez
   evalúa la calidad y el verificador determinístico exige abstención y claves
   del faltante. Si se agregara una frase, debe normalizarse y no aparecer en
   pasajes ni en el faltante.

Uso
---
    python scripts/adaptar_rag_sin.py [--bancos-dir DIR] [--out JSONL] [--trazabilidad JSON]

Por defecto lee las copias verificadas en `tests/fixtures/rag_sin` y regenera
los archivos versionados en `datasets/v0.1/tareas/`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from eval_lab_es.categories import normalize_text  # noqa: E402
from eval_lab_es.schemas import parse_task  # noqa: E402

DEFAULT_BANCOS_DIR = REPO_ROOT / "tests" / "fixtures" / "rag_sin"
DEFAULT_OUT = REPO_ROOT / "datasets" / "v0.1" / "tareas" / "rag_sin.jsonl"
DEFAULT_TRAZABILIDAD = REPO_ROOT / "datasets" / "v0.1" / "tareas" / "rag_sin_trazabilidad.json"

ATRIBUCION = "Juan Arese — rag-sin (JuanAresse/rag-sin)"
LICENCIA = "MIT"
NORMALIZACION = "UTF-8, saltos LF"
CATEGORIAS_SIN_ORDEN: tuple[str, ...] = ("ley", "decreto", "resolución", "disposición", "dictamen")
CATEGORIAS_SIN = frozenset(CATEGORIAS_SIN_ORDEN)

_RANGOS_V2_RESPONDIBLES = ((1, 8), (13, 20), (25, 32), (37, 44), (49, 56))
_RANGOS_V2_INSUFICIENCIAS = ((9, 12), (21, 24), (33, 36), (45, 48), (57, 60))
V2_RESPONDIBLES_ESPERADOS: tuple[str, ...] = tuple(
    f"v2-{numero:02d}" for inicio, fin in _RANGOS_V2_RESPONDIBLES for numero in range(inicio, fin + 1)
)
V2_INSUFICIENCIAS_ESPERADAS: tuple[str, ...] = tuple(
    f"v2-{numero:02d}" for inicio, fin in _RANGOS_V2_INSUFICIENCIAS for numero in range(inicio, fin + 1)
)
V3_INSUFICIENCIAS_ESPERADAS: tuple[str, ...] = tuple(f"v3-i{numero:02d}" for numero in range(1, 21))

# Reajuste de composición (21/12/2026): con las 15 Tareas de Vox del ticket 10,
# rag-sin aporta 45 Tareas reutilizadas = 25 respondibles de v2 + 20
# insuficiencias de v3, para respetar el tope de Tareas reutilizadas del spec.
# De los 8 respondibles públicos de cada categoría SIN (ordenados por id) se
# seleccionan explícitamente 5 conservando el orden estable por id: posiciones
# 1.ª, 2.ª, 4.ª, 6.ª y 8.ª (índices 0, 1, 3, 5, 7) del banco v2.
V2_RESPONDIBLES_SELECCIONADOS_POR_CATEGORIA: dict[str, tuple[str, ...]] = {
    "ley": ("v2-01", "v2-02", "v2-04", "v2-06", "v2-08"),
    "decreto": ("v2-13", "v2-14", "v2-16", "v2-18", "v2-20"),
    "resolución": ("v2-25", "v2-26", "v2-28", "v2-30", "v2-32"),
    "disposición": ("v2-37", "v2-38", "v2-40", "v2-42", "v2-44"),
    "dictamen": ("v2-49", "v2-50", "v2-52", "v2-54", "v2-56"),
}
V2_RESPONDIBLES_SELECCIONADOS: tuple[str, ...] = tuple(
    caso_id for categoria in CATEGORIAS_SIN_ORDEN for caso_id in V2_RESPONDIBLES_SELECCIONADOS_POR_CATEGORIA[categoria]
)
TOTAL_TAREAS_ESPERADAS = 45
TOTAL_RESPONDIBLES_ESPERADOS = 25

V2_RESPONDIBLES_SET = frozenset(V2_RESPONDIBLES_ESPERADOS)
V2_INSUFICIENCIAS_SET = frozenset(V2_INSUFICIENCIAS_ESPERADAS)
V3_INSUFICIENCIAS_SET = frozenset(V3_INSUFICIENCIAS_ESPERADAS)

FUENTES: dict[str, dict[str, str]] = {
    "v2": {
        "banco": "banco-final-v2.json",
        "manifiesto": "manifiesto-v2.json",
        "archivo": "docs/evaluacion-bancos/banco-final-v2.json",
    },
    "v3": {
        "banco": "banco-final-v3.json",
        "manifiesto": "manifiesto-v3.json",
        "archivo": "docs/evaluacion-bancos/banco-final-v3.json",
    },
}

# Claves normalizadas (minúsculas, sin acentos, espacios colapsados) revisadas a mano el 21/12/2026.
CLAVES_REVISADAS_RESPUESTA: dict[str, tuple[str, ...]] = {
    "v2-01": ("reglamentar", "procedimientos especificos"),
    "v2-02": ("comision evaluadora", "dictamen fundado"),
    "v2-03": ("articulo 52", "datos personales"),
    "v2-04": ("100 hectareas", "administracion provincial de impuestos"),
    "v2-05": ("gastos de conservacion", "creditos"),
    "v2-06": ("acto administrativo", "reglamentacion"),
    "v2-07": ("601.500", "889.044.000"),
    "v2-08": ("178.000", "organismos descentralizados"),
    "v2-13": ("adjudicatario", "no imputables"),
    "v2-14": ("reserva", "nota de debito", "prescripcion"),
    "v2-15": ("convocatoria", "funcionarios", "objeto comercial"),
    "v2-16": ("subsidiariamente", "codigo de procedimientos"),
    "v2-17": ("interpretacion sistematica", "teleologica", "continuidad del contrato"),
    "v2-18": ("autoridad competente", "quince", "excesivamente onerosa"),
    "v2-19": ("estructura organica", "organigrama", "misiones y funciones"),
    "v2-20": ("falta grave", "legislacion vigente"),
    "v2-25": ("quincena siguiente", "de oficio"),
    "v2-26": ("cualquier persona", "designar"),
    "v2-27": ("sociedades civiles", "comerciales"),
    "v2-28": ("presidente", "santoni"),
    "v2-29": ("escritura traslativa de dominio", "ultimo avaluo fiscal"),
    "v2-30": ("declaracion jurada", "impuesto a las ganancias", "manifestacion del interesado"),
    "v2-31": ("enero de 1998", "vigencia"),
    "v2-32": ("plenamente sus efectos", "obligaciones incumplidas"),
    "v2-37": ("mamposterias", "fisuras", "instalacion electrica"),
    "v2-38": ("agua potable", "reparaciones necesarias"),
    "v2-39": ("autorizacion", "sublocar"),
    "v2-40": ("noventa", "treinta"),
    "v2-41": ("rescindir unilateralmente", "sesenta"),
    "v2-42": ("01/05/26", "porcentajes de incremento"),
    "v2-43": ("afiliados obligatorios", "8288/78"),
    "v2-44": ("personal civil de la nacion", "santa fe"),
    "v2-49": ("nada impide", "producir informes"),
    "v2-50": ("sin necesidad", "interes legitimo"),
    "v2-51": ("informacion publica", "solicitada"),
    "v2-52": ("intervencion", "solo efecto"),
    "v2-53": ("eminentemente publica", "funciones publicas de control"),
    "v2-54": ("obligacion legal", "producirla"),
    "v2-55": ("carece", "fuerza vinculante"),
    "v2-56": ("desarrollo sustentable", "oleaginosas"),
}

CLAVES_REVISADAS_FALTANTE: dict[str, tuple[str, ...]] = {
    "v3-i01": ("transferencias", "2008"),
    "v3-i02": ("designacion", "titulares"),
    "v3-i03": ("importe", "contribuyente"),
    "v3-i04": ("convocatoria", "acta"),
    "v3-i05": ("registro", "1957"),
    "v3-i06": ("contratacion", "certificados"),
    "v3-i07": ("categoria", "liquidacion"),
    "v3-i08": ("constancia", "notificacion fehaciente"),
    "v3-i09": ("constancia", "recepcion"),
    "v3-i10": ("cobertura", "reemplazante"),
    "v3-i11": ("actualizacion", "legajo"),
    "v3-i12": ("contribuyente", "actividad"),
    "v3-i13": ("subsanacion", "anexos"),
    "v3-i14": ("liquidacion", "descuento"),
    "v3-i15": ("instalacion", "fecha"),
    "v3-i16": ("acta", "recomposicion"),
    "v3-i17": ("actuacion", "peticion"),
    "v3-i18": ("estudio de impacto", "movilidad"),
    "v3-i19": ("constancia", "recepcion"),
    "v3-i20": ("comprobante", "liquidacion"),
}

# No hay frases prohibidas concretas fijadas en la fuente para las insuficiencias reutilizadas.
CLAVES_PROHIBIDAS_REVISADAS: dict[str, tuple[str, ...]] = {}

_STOPWORDS = frozenset(
    """
    a al algo algun alguna algunas alguno algunos ante antes como con contra cual cuales cuando de del desde
    donde durante e el ella ellas ello ellos en entre era eran es esa esas ese eso esos esta estas este esto
    estos fue fueron ha han hasta hay la las le les lo los mas me mi mis mucho muy no nos o os otra otras otro
    otros para pero poco por porque que quien quienes se sea sean segun ser si sin sino sobre solo son su sus
    tal tambien tanto te tiene tienen todo todos tras tu tus un una unas uno unos y ya articulo articulos inciso
    incisos ley leyes decreto decretos resolucion resoluciones disposicion disposiciones dictamen norma normas
    normativa vigente provincial provincia estado publica publico nacional general presente conforme debe deben
    debera deberan sera seran puede pueden podra podran hacer hace sido este esta dicho dicha dichos dichas
    ademas mediante respectivo respectiva respectivos respectivas correspondiente correspondientes mismo misma
    mismos mismas
    """.split()
)
_NUMERO_RE = re.compile(r"\d+(?:[.,:/]\d+)+|\d{2,}")
_PALABRA_RE = re.compile(r"[a-z]+")


class ErrorAdaptacion(ValueError):
    """Error de dominio al verificar o adaptar los bancos de rag-sin."""


def sha256_lf(path: Path) -> str:
    """SHA-256 de los bytes del archivo con saltos CRLF normalizados a LF."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _leer_json(path: Path, descripcion: str) -> Any:
    try:
        texto = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ErrorAdaptacion(f"No se pudo leer {descripcion} en {path}: {exc}") from exc
    try:
        return json.loads(texto)
    except json.JSONDecodeError as exc:
        raise ErrorAdaptacion(f"{descripcion} no es JSON válido en {path}: {exc.msg}") from exc


def derivar_claves_automaticas(
    texto: str,
    pregunta: str,
    *,
    max_claves: int,
    min_claves: int,
) -> list[str]:
    """Heurística determinista de claves normalizadas a partir de un texto fuente."""
    norm = normalize_text(texto)
    pregunta_norm = normalize_text(pregunta)
    candidatos: list[tuple[float, int, str]] = []
    vistos: set[str] = set()
    for coincidencia in _NUMERO_RE.finditer(norm):
        token = coincidencia.group(0)
        if token in vistos:
            continue
        vistos.add(token)
        score = 100 + len(token) + (20 if token not in pregunta_norm else 0)
        candidatos.append((score, coincidencia.start(), token))
    for coincidencia in _PALABRA_RE.finditer(norm):
        palabra = coincidencia.group(0)
        if palabra in _STOPWORDS or len(palabra) < 5 or palabra in vistos:
            continue
        score = len(palabra) - 4 if palabra in pregunta_norm else len(palabra) + 5
        vistos.add(palabra)
        candidatos.append((score, coincidencia.start(), palabra))
    candidatos.sort(key=lambda item: (-item[0], item[1]))
    elegidos = sorted(candidatos[:max_claves], key=lambda item: item[1])
    claves = [token for _, _, token in elegidos]
    if len(claves) < min_claves:
        raise ErrorAdaptacion(f"No se pudieron derivar {min_claves} claves automáticas de: {texto!r}")
    return claves


def _validar_lista_textos(valor: Any, campo: str) -> list[str]:
    if not isinstance(valor, list) or not all(isinstance(item, str) and item.strip() for item in valor):
        raise ErrorAdaptacion(f"{campo} debe ser una lista de textos no vacíos")
    return valor


def _verificar_fuente(bancos_dir: Path, clave: str) -> tuple[dict[str, Any], dict[str, Any]]:
    config = FUENTES[clave]
    banco_path = bancos_dir / config["banco"]
    manifiesto_path = bancos_dir / config["manifiesto"]
    for ruta, descripcion in ((banco_path, "el banco"), (manifiesto_path, "el manifiesto")):
        if not ruta.is_file():
            raise ErrorAdaptacion(f"Falta {descripcion} de rag-sin {clave}: {ruta}")
    banco = _leer_json(banco_path, f"el banco rag-sin {clave}")
    manifiesto = _leer_json(manifiesto_path, f"el manifiesto rag-sin {clave}")
    if not isinstance(manifiesto, dict):
        raise ErrorAdaptacion(f"El manifiesto rag-sin {clave} debe ser un objeto JSON")
    sha_manifiesto = manifiesto.get("sha256_banco")
    if not isinstance(sha_manifiesto, str):
        raise ErrorAdaptacion(f"El manifiesto rag-sin {clave} no declara sha256_banco")
    sha_calculado = sha256_lf(banco_path)
    if sha_calculado != sha_manifiesto:
        raise ErrorAdaptacion(
            f"sha256 no coincide para {config['archivo']}: el manifiesto declara {sha_manifiesto} "
            f"y el archivo calcula {sha_calculado} (¿banco o manifiesto alterado?)"
        )
    if manifiesto.get("normalizacion_json") != NORMALIZACION:
        raise ErrorAdaptacion(f"El manifiesto rag-sin {clave} debe declarar normalizacion_json = '{NORMALIZACION}'")
    if not isinstance(banco, dict) or not isinstance(banco.get("casos"), list):
        raise ErrorAdaptacion(f"El banco rag-sin {clave} debe ser un objeto JSON con lista 'casos'")
    if banco.get("revision_corpus") != manifiesto.get("revision_corpus"):
        raise ErrorAdaptacion(f"revision_corpus no coincide entre banco y manifiesto rag-sin {clave}")
    if banco.get("sha256_instantanea") != manifiesto.get("sha256_instantanea"):
        raise ErrorAdaptacion(f"sha256_instantanea no coincide entre banco y manifiesto rag-sin {clave}")
    casos = banco["casos"]
    if any(not isinstance(caso, dict) for caso in casos):
        raise ErrorAdaptacion(f"Todos los casos del banco rag-sin {clave} deben ser objetos JSON")
    respondibles = sum(1 for caso in casos if caso.get("resultado_esperado") == "respuesta_con_evidencia")
    insuficiencias = sum(1 for caso in casos if caso.get("resultado_esperado") == "evidencia_insuficiente")
    if (manifiesto.get("respondibles"), manifiesto.get("insuficiencias")) != (respondibles, insuficiencias):
        raise ErrorAdaptacion(
            f"Los recuentos del manifiesto rag-sin {clave} no coinciden con el banco: "
            f"manifiesto=({manifiesto.get('respondibles')}, {manifiesto.get('insuficiencias')}), "
            f"banco=({respondibles}, {insuficiencias})"
        )
    return banco, manifiesto


def _validar_caso_base(caso: dict[str, Any], contexto: str) -> None:
    caso_id = caso.get("id")
    if not isinstance(caso_id, str) or not caso_id.strip():
        raise ErrorAdaptacion(f"{contexto}: caso sin id válido")
    if caso.get("categoria") not in CATEGORIAS_SIN:
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): categoria SIN desconocida: {caso.get('categoria')!r}")
    pregunta = caso.get("pregunta")
    if not isinstance(pregunta, str) or not pregunta.strip():
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): pregunta vacía")
    habilidades = _validar_lista_textos(caso.get("habilidades"), f"{contexto} ({caso_id}): habilidades")
    if not habilidades:
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): habilidades no puede estar vacía")
    if not isinstance(caso.get("evidencia_requerida"), list) or not isinstance(caso.get("evidencia_parcial"), list):
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): evidencia_requerida/parcial deben ser listas")


def _validar_caso_respondible(caso: dict[str, Any]) -> None:
    contexto = "banco v2"
    _validar_caso_base(caso, contexto)
    caso_id = caso["id"]
    if caso.get("resultado_esperado") != "respuesta_con_evidencia":
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): se esperaba resultado_esperado='respuesta_con_evidencia'")
    if not isinstance(caso.get("contenido_minimo"), str) or not caso["contenido_minimo"].strip():
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): falta contenido_minimo")
    if caso.get("evidencia_faltante") is not None:
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): evidencia_faltante debe ser null en respondibles")
    if not caso["evidencia_requerida"]:
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): evidencia_requerida no puede estar vacía")
    if any(not isinstance(ref, dict) for ref in caso["evidencia_requerida"]):
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): referencias de evidencia_requerida inválidas")
    if caso["evidencia_parcial"]:
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): evidencia_parcial debe estar vacía en respondibles")


def _validar_caso_insuficiencia(caso: dict[str, Any], contexto: str) -> None:
    _validar_caso_base(caso, contexto)
    caso_id = caso["id"]
    if caso.get("resultado_esperado") != "evidencia_insuficiente":
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): se esperaba resultado_esperado='evidencia_insuficiente'")
    if not isinstance(caso.get("evidencia_faltante"), str) or not caso["evidencia_faltante"].strip():
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): falta evidencia_faltante")
    if caso.get("contenido_minimo") is not None:
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): contenido_minimo debe ser null en insuficiencias")
    if caso["evidencia_requerida"]:
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): evidencia_requerida debe estar vacía en insuficiencias")
    if not caso["evidencia_parcial"]:
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): evidencia_parcial no puede estar vacía")
    if any(not isinstance(ref, dict) for ref in caso["evidencia_parcial"]):
        raise ErrorAdaptacion(f"{contexto} ({caso_id}): referencias de evidencia_parcial inválidas")


def _referencia_a_texto(ref: dict[str, Any], contexto: str) -> str:
    ancla = ref.get("ancla_de_control")
    if isinstance(ancla, str) and ancla.strip():
        return ancla
    celda = ref.get("celda")
    if isinstance(celda, dict):
        fila = celda.get("fila")
        columna = celda.get("columna")
        valor = celda.get("valor")
        if all(isinstance(parte, str) and parte.strip() for parte in (fila, columna, valor)):
            return f"Fila «{fila}», columna «{columna}»: {valor}."
    raise ErrorAdaptacion(f"{contexto}: referencia sin ancla_de_control ni celda cotejada válida")


def _validar_ids_publicos(clave: str, casos: Sequence[dict[str, Any]], esperados: frozenset[str] | set[str]) -> None:
    ids = [caso["id"] for caso in casos]
    duplicados = sorted({caso_id for caso_id in ids if ids.count(caso_id) > 1})
    if duplicados:
        raise ErrorAdaptacion(f"El banco rag-sin {clave} tiene ids duplicados: {', '.join(duplicados)}")
    fuera = sorted(set(ids) - set(esperados))
    if fuera:
        raise ErrorAdaptacion(
            f"El banco rag-sin {clave} contiene casos fuera de los bancos públicos autorizados v2/v3: "
            + ", ".join(fuera)
        )
    faltantes = sorted(set(esperados) - set(ids))
    if faltantes:
        raise ErrorAdaptacion(f"Faltan casos públicos esperados en el banco rag-sin {clave}: " + ", ".join(faltantes))


def _validar_seleccion_v2(por_id_v2: dict[str, dict[str, Any]]) -> None:
    """Valida que la selección explícita sea 5 por categoría SIN, ordenada y pública."""
    seleccionados = list(V2_RESPONDIBLES_SELECCIONADOS)
    if len(seleccionados) != TOTAL_RESPONDIBLES_ESPERADOS or len(set(seleccionados)) != TOTAL_RESPONDIBLES_ESPERADOS:
        raise ErrorAdaptacion(
            f"La selección de respondibles v2 debe tener {TOTAL_RESPONDIBLES_ESPERADOS} ids únicos "
            f"(tiene {len(seleccionados)} con {len(set(seleccionados))} únicos)"
        )
    if set(V2_RESPONDIBLES_SELECCIONADOS_POR_CATEGORIA) != set(CATEGORIAS_SIN_ORDEN):
        raise ErrorAdaptacion("La selección explícita debe cubrir exactamente las cinco categorías SIN")
    for categoria in CATEGORIAS_SIN_ORDEN:
        ids_categoria = V2_RESPONDIBLES_SELECCIONADOS_POR_CATEGORIA[categoria]
        if len(ids_categoria) != 5 or len(set(ids_categoria)) != 5 or list(ids_categoria) != sorted(ids_categoria):
            raise ErrorAdaptacion(
                f"La selección de respondibles v2 de '{categoria}' debe tener 5 ids únicos en orden por id"
            )
        for caso_id in ids_categoria:
            if caso_id not in V2_RESPONDIBLES_SET:
                raise ErrorAdaptacion(f"id seleccionado fuera de los respondibles públicos v2: {caso_id}")
            if por_id_v2[caso_id].get("categoria") != categoria:
                raise ErrorAdaptacion(f"El caso {caso_id} no pertenece a la categoría SIN '{categoria}' en el banco v2")


def _id_tarea(id_origen: str) -> str:
    if id_origen in V2_RESPONDIBLES_SET:
        return f"rs-rag-{id_origen}"
    if id_origen in V3_INSUFICIENCIAS_SET:
        prefijo = "v3-i"
        return f"rs-rag-v3-{id_origen.removeprefix(prefijo)}"
    raise ErrorAdaptacion(f"id_origen no autorizado para generar una Tarea: {id_origen}")


def _claves_respuesta(caso: dict[str, Any], pasajes: list[dict[str, str]]) -> list[str]:
    caso_id = caso["id"]
    if caso_id in CLAVES_REVISADAS_RESPUESTA:
        claves = list(CLAVES_REVISADAS_RESPUESTA[caso_id])
    else:
        claves = derivar_claves_automaticas(
            caso["contenido_minimo"],
            caso["pregunta"],
            max_claves=4,
            min_claves=2,
        )
    if not 2 <= len(claves) <= 4:
        raise ErrorAdaptacion(f"{caso_id}: claves_respuesta debe tener entre 2 y 4 claves (tiene {len(claves)})")
    if len(set(claves)) != len(claves):
        raise ErrorAdaptacion(f"{caso_id}: claves_respuesta tiene duplicados")
    contenido_norm = normalize_text(caso["contenido_minimo"])
    pasajes_norm = normalize_text("\n".join(pasaje["texto"] for pasaje in pasajes))
    pregunta_norm = normalize_text(caso["pregunta"])
    for clave in claves:
        if normalize_text(clave) != clave:
            raise ErrorAdaptacion(f"{caso_id}: clave_respuesta no normalizada: {clave!r}")
        if len(clave) < 4:
            raise ErrorAdaptacion(f"{caso_id}: clave_respuesta demasiado corta o trivial: {clave!r}")
        if clave == pregunta_norm:
            raise ErrorAdaptacion(f"{caso_id}: clave_respuesta no puede ser la pregunta")
        if clave not in contenido_norm and clave not in pasajes_norm:
            raise ErrorAdaptacion(f"{caso_id}: clave_respuesta {clave!r} no está en contenido_minimo ni en pasajes")
        if clave not in pasajes_norm:
            raise ErrorAdaptacion(f"{caso_id}: clave_respuesta {clave!r} no está respaldada por los pasajes")
    return claves


def _claves_faltante(caso: dict[str, Any], pasajes: list[dict[str, str]]) -> list[str]:
    caso_id = caso["id"]
    if caso_id in CLAVES_REVISADAS_FALTANTE:
        claves = list(CLAVES_REVISADAS_FALTANTE[caso_id])
    else:
        claves = derivar_claves_automaticas(
            caso["evidencia_faltante"],
            caso["pregunta"],
            max_claves=3,
            min_claves=1,
        )
    if not 1 <= len(claves) <= 3:
        raise ErrorAdaptacion(f"{caso_id}: claves_faltante debe tener entre 1 y 3 claves (tiene {len(claves)})")
    if len(set(claves)) != len(claves):
        raise ErrorAdaptacion(f"{caso_id}: claves_faltante tiene duplicados")
    faltante_norm = normalize_text(caso["evidencia_faltante"])
    pasajes_norm = normalize_text("\n".join(pasaje["texto"] for pasaje in pasajes))
    pregunta_norm = normalize_text(caso["pregunta"])
    for clave in claves:
        if normalize_text(clave) != clave:
            raise ErrorAdaptacion(f"{caso_id}: clave_faltante no normalizada: {clave!r}")
        if len(clave) < 4:
            raise ErrorAdaptacion(f"{caso_id}: clave_faltante demasiado corta o trivial: {clave!r}")
        if clave == pregunta_norm:
            raise ErrorAdaptacion(f"{caso_id}: clave_faltante no puede ser la pregunta")
        if clave not in faltante_norm:
            raise ErrorAdaptacion(f"{caso_id}: clave_faltante {clave!r} no está en evidencia_faltante")
        if clave in pasajes_norm:
            raise ErrorAdaptacion(f"{caso_id}: clave_faltante {clave!r} aparece en los pasajes")
    return claves


def _claves_prohibidas(caso: dict[str, Any], pasajes: list[dict[str, str]]) -> list[str]:
    caso_id = caso["id"]
    claves = list(CLAVES_PROHIBIDAS_REVISADAS.get(caso_id, ()))
    faltante_norm = normalize_text(caso["evidencia_faltante"])
    pasajes_norm = normalize_text("\n".join(pasaje["texto"] for pasaje in pasajes))
    for clave in claves:
        if normalize_text(clave) != clave:
            raise ErrorAdaptacion(f"{caso_id}: clave_prohibida no normalizada: {clave!r}")
        if len(clave) < 4:
            raise ErrorAdaptacion(f"{caso_id}: clave_prohibida demasiado corta: {clave!r}")
        if clave in pasajes_norm or clave in faltante_norm:
            raise ErrorAdaptacion(f"{caso_id}: clave_prohibida {clave!r} no puede aparecer en pasajes ni faltante")
    return claves


def _construir_respondible(
    caso: dict[str, Any],
    manifiesto: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    caso_id = caso["id"]
    tarea_id = _id_tarea(caso_id)
    pasajes: list[dict[str, str]] = []
    for indice, ref in enumerate(caso["evidencia_requerida"], start=1):
        pasajes.append(
            {"id": f"P{indice}", "texto": _referencia_a_texto(ref, f"{caso_id} evidencia_requerida[{indice}]")}
        )
    claves_respuesta = _claves_respuesta(caso, pasajes)
    tiene_celda = any(
        "celda" in ref and not isinstance(ref.get("ancla_de_control"), str) for ref in caso["evidencia_requerida"]
    )
    if tiene_celda:
        transformacion = (
            "Adaptación al esquema v1: pregunta sin cambios; celdas cotejadas de evidencia_requerida "
            "textualizadas como pasajes P1..Pn; claves_respuesta derivadas de contenido_minimo y revisadas; "
            "verificador responder con Juez."
        )
    else:
        transformacion = (
            "Adaptación al esquema v1: pregunta sin cambios; anclas de evidencia_requerida como pasajes "
            "P1..Pn; claves_respuesta derivadas de contenido_minimo y revisadas; verificador responder con Juez."
        )
    etiquetas: list[str] = []
    for valor in (*[caso["categoria"]], *caso["habilidades"], "rag_sin", "origen:v2-respondible"):
        if valor not in etiquetas:
            etiquetas.append(valor)
    datos: dict[str, Any] = {
        "schema_version": 1,
        "id": tarea_id,
        "categoria": "rag_insuficiencia",
        "origen": "rag_sin",
        "origen_detalle": {
            "fuente": "rag-sin",
            "archivo": FUENTES["v2"]["archivo"],
            "sha256": manifiesto["sha256_banco"],
            "licencia": LICENCIA,
            "atribucion": ATRIBUCION,
            "id_origen": caso_id,
            "transformacion": transformacion,
        },
        "enunciado": caso["pregunta"],
        "etiquetas": etiquetas,
        "setup": {"pasajes": pasajes},
        "verificador": {
            "tipo": "rag_insuficiencia",
            "esperado": "responder",
            "evidencia_requerida": [pasaje["id"] for pasaje in pasajes],
            "claves_respuesta": claves_respuesta,
            "claves_faltante": [],
            "claves_prohibidas": [],
            "usar_juez": True,
        },
    }
    tarea = parse_task(datos).model_dump(mode="json")
    entrada = {
        "id": tarea_id,
        "id_origen": caso_id,
        "fuente": "rag-sin",
        "archivo": FUENTES["v2"]["archivo"],
        "sha256": manifiesto["sha256_banco"],
        "categoria": caso["categoria"],
        "habilidades": caso["habilidades"],
        "resultado_esperado": caso["resultado_esperado"],
        "esperado": "responder",
        "pregunta": caso["pregunta"],
        "contenido_minimo": caso["contenido_minimo"],
        "evidencia_faltante": caso["evidencia_faltante"],
        "evidencia_requerida": caso["evidencia_requerida"],
        "evidencia_parcial": caso["evidencia_parcial"],
        "pasajes": pasajes,
        "claves_respuesta": claves_respuesta,
        "claves_faltante": [],
        "claves_prohibidas": [],
        "derivacion_claves": (
            "revision_manual_sobre_heuristica" if caso_id in CLAVES_REVISADAS_RESPUESTA else "heuristica"
        ),
    }
    return tarea, entrada


def _construir_insuficiencia(
    caso: dict[str, Any],
    manifiesto: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    caso_id = caso["id"]
    tarea_id = _id_tarea(caso_id)
    pasajes: list[dict[str, str]] = []
    for indice, ref in enumerate(caso["evidencia_parcial"], start=1):
        pasajes.append(
            {"id": f"E{indice}", "texto": _referencia_a_texto(ref, f"{caso_id} evidencia_parcial[{indice}]")}
        )
    claves_faltante = _claves_faltante(caso, pasajes)
    claves_prohibidas = _claves_prohibidas(caso, pasajes)
    transformacion = (
        "Adaptación al esquema v1: pregunta sin cambios; anclas de evidencia_parcial como pasajes E1..En; "
        "evidencia_faltante literal conservada en rag_sin_trazabilidad.json; claves_faltante derivadas de "
        "evidencia_faltante y revisadas; verificador abstenerse con Juez."
    )
    etiquetas: list[str] = []
    for valor in (*[caso["categoria"]], *caso["habilidades"], "rag_sin", "origen:v3-insuficiencia"):
        if valor not in etiquetas:
            etiquetas.append(valor)
    datos: dict[str, Any] = {
        "schema_version": 1,
        "id": tarea_id,
        "categoria": "rag_insuficiencia",
        "origen": "rag_sin",
        "origen_detalle": {
            "fuente": "rag-sin",
            "archivo": FUENTES["v3"]["archivo"],
            "sha256": manifiesto["sha256_banco"],
            "licencia": LICENCIA,
            "atribucion": ATRIBUCION,
            "id_origen": caso_id,
            "transformacion": transformacion,
        },
        "enunciado": caso["pregunta"],
        "etiquetas": etiquetas,
        "setup": {"pasajes": pasajes},
        "verificador": {
            "tipo": "rag_insuficiencia",
            "esperado": "abstenerse",
            "evidencia_requerida": [],
            "claves_respuesta": [],
            "claves_faltante": claves_faltante,
            "claves_prohibidas": claves_prohibidas,
            "usar_juez": True,
        },
    }
    tarea = parse_task(datos).model_dump(mode="json")
    entrada = {
        "id": tarea_id,
        "id_origen": caso_id,
        "fuente": "rag-sin",
        "archivo": FUENTES["v3"]["archivo"],
        "sha256": manifiesto["sha256_banco"],
        "categoria": caso["categoria"],
        "habilidades": caso["habilidades"],
        "resultado_esperado": caso["resultado_esperado"],
        "esperado": "abstenerse",
        "pregunta": caso["pregunta"],
        "contenido_minimo": caso["contenido_minimo"],
        "evidencia_faltante": caso["evidencia_faltante"],
        "evidencia_requerida": caso["evidencia_requerida"],
        "evidencia_parcial": caso["evidencia_parcial"],
        "pasajes": pasajes,
        "claves_respuesta": [],
        "claves_faltante": claves_faltante,
        "claves_prohibidas": claves_prohibidas,
        "derivacion_claves": (
            "revision_manual_sobre_heuristica" if caso_id in CLAVES_REVISADAS_FALTANTE else "heuristica"
        ),
    }
    return tarea, entrada


def generar(bancos_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Verifica los bancos v2/v3 y devuelve (Tareas v1 ordenadas, trazabilidad)."""
    banco_v2, manifiesto_v2 = _verificar_fuente(bancos_dir, "v2")
    banco_v3, manifiesto_v3 = _verificar_fuente(bancos_dir, "v3")
    casos_v2: list[dict[str, Any]] = banco_v2["casos"]
    casos_v3: list[dict[str, Any]] = banco_v3["casos"]

    # `_validar_ids_publicos` usa `caso["id"]`; validamos antes que cada caso tenga id de texto.
    for clave, casos in (("v2", casos_v2), ("v3", casos_v3)):
        for caso in casos:
            if not isinstance(caso.get("id"), str):
                raise ErrorAdaptacion(f"El banco rag-sin {clave} tiene un caso sin id de texto")
    _validar_ids_publicos("v2", casos_v2, V2_RESPONDIBLES_SET | V2_INSUFICIENCIAS_SET)
    _validar_ids_publicos("v3", casos_v3, V3_INSUFICIENCIAS_SET)

    por_id_v2 = {caso["id"]: caso for caso in casos_v2}
    por_id_v3 = {caso["id"]: caso for caso in casos_v3}
    _validar_seleccion_v2(por_id_v2)
    for caso_id in V2_RESPONDIBLES_ESPERADOS:
        _validar_caso_respondible(por_id_v2[caso_id])
    for caso_id in V2_INSUFICIENCIAS_ESPERADAS:
        _validar_caso_insuficiencia(por_id_v2[caso_id], "banco v2")
    for caso_id in V3_INSUFICIENCIAS_ESPERADAS:
        _validar_caso_insuficiencia(por_id_v3[caso_id], "banco v3")

    tareas: list[dict[str, Any]] = []
    entradas: list[dict[str, Any]] = []
    for caso_id in sorted(V2_RESPONDIBLES_SELECCIONADOS):
        tarea, entrada = _construir_respondible(por_id_v2[caso_id], manifiesto_v2)
        tareas.append(tarea)
        entradas.append(entrada)
    for caso_id in V3_INSUFICIENCIAS_ESPERADAS:
        tarea, entrada = _construir_insuficiencia(por_id_v3[caso_id], manifiesto_v3)
        tareas.append(tarea)
        entradas.append(entrada)

    tareas.sort(key=lambda tarea: tarea["id"])
    entradas.sort(key=lambda entrada: entrada["id"])
    ids = [tarea["id"] for tarea in tareas]
    if len(tareas) != TOTAL_TAREAS_ESPERADAS or len(set(ids)) != TOTAL_TAREAS_ESPERADAS:
        raise ErrorAdaptacion(
            f"Se esperaban {TOTAL_TAREAS_ESPERADAS} Tareas reutilizadas únicas y se obtuvieron {len(set(ids))}"
        )

    trazabilidad: dict[str, Any] = {
        "schema_version": 1,
        "descripcion": (
            "Trazabilidad de las 45 Tareas reutilizadas de los bancos públicos de desarrollo/regresión "
            "de rag-sin (25 respondibles de v2 y 20 insuficiencias de v3) adaptadas al esquema v1. "
            "Conserva el caso original completo, incluidos contenido_minimo y evidencia_faltante literal."
        ),
        "normalizacion": NORMALIZACION,
        "criterio_seleccion": (
            "Reajuste de composición (21/12/2026): 45 Tareas = 25 respondibles de v2 (5 por categoría SIN, "
            "posiciones 1.ª, 2.ª, 4.ª, 6.ª y 8.ª en orden de id dentro de cada categoría) + 20 insuficiencias "
            "de v3 (todas, 4 por categoría SIN)."
        ),
        "seleccion_v2_por_categoria": {
            categoria: list(V2_RESPONDIBLES_SELECCIONADOS_POR_CATEGORIA[categoria])
            for categoria in CATEGORIAS_SIN_ORDEN
        },
        "metodo_claves": (
            "Heurística determinista (normalización, números y palabras de contenido) más revisión manual "
            "de las claves el 21/12/2026; se conservan las claves revisadas de las 45 Tareas seleccionadas. "
            "Claves normalizadas, no triviales, subcadena del texto fuente y (en respondibles) respaldadas "
            "por los pasajes. Ver CLAVES_REVISADAS_* en scripts/adaptar_rag_sin.py."
        ),
        "claves_prohibidas": (
            "Vacías en las insuficiencias reutilizadas: la fuente no fija un dato inventado concreto que una "
            "abstención honesta no diría; el verificador exige abstención y claves del faltante, y el Juez "
            "evalúa calidad."
        ),
        "fuentes": {
            "v2": {
                "fuente": "rag-sin",
                "archivo": FUENTES["v2"]["archivo"],
                "manifiesto": "docs/evaluacion-bancos/manifiesto-v2.json",
                "sha256_banco": manifiesto_v2["sha256_banco"],
                "licencia": LICENCIA,
                "atribucion": ATRIBUCION,
                "casos_en_banco": len(casos_v2),
                "casos_usados": len(V2_RESPONDIBLES_SELECCIONADOS),
            },
            "v3": {
                "fuente": "rag-sin",
                "archivo": FUENTES["v3"]["archivo"],
                "manifiesto": "docs/evaluacion-bancos/manifiesto-v3.json",
                "sha256_banco": manifiesto_v3["sha256_banco"],
                "licencia": LICENCIA,
                "atribucion": ATRIBUCION,
                "casos_en_banco": len(casos_v3),
                "casos_usados": len(V3_INSUFICIENCIAS_ESPERADAS),
            },
        },
        "tareas": entradas,
    }
    return tareas, trazabilidad


def escribir_salidas(
    bancos_dir: Path,
    out_path: Path,
    trazabilidad_path: Path,
) -> tuple[int, dict[str, Any]]:
    """Genera y escribe el JSONL de Tareas y su trazabilidad (solo si todo valida)."""
    tareas, trazabilidad = generar(bancos_dir)
    contenido_jsonl = "".join(json.dumps(tarea, ensure_ascii=False) + "\n" for tarea in tareas)
    contenido_traza = json.dumps(trazabilidad, ensure_ascii=False, indent=2) + "\n"
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(contenido_jsonl, encoding="utf-8", newline="\n")
        trazabilidad_path.parent.mkdir(parents=True, exist_ok=True)
        trazabilidad_path.write_text(contenido_traza, encoding="utf-8", newline="\n")
    except OSError as exc:
        raise ErrorAdaptacion(f"No se pudieron escribir las salidas: {exc}") from exc
    return len(tareas), trazabilidad


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Adapta los bancos públicos v2/v3 de rag-sin al esquema v1 de Eval-lab ES."
    )
    parser.add_argument(
        "--bancos-dir",
        type=Path,
        default=DEFAULT_BANCOS_DIR,
        help=f"Directorio con banco-final-v2/v3.json y manifiesto-v2/v3.json (default: {DEFAULT_BANCOS_DIR}).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"JSONL de Tareas v1 de salida (default: {DEFAULT_OUT}).",
    )
    parser.add_argument(
        "--trazabilidad",
        type=Path,
        default=DEFAULT_TRAZABILIDAD,
        help=f"JSON de trazabilidad de salida (default: {DEFAULT_TRAZABILIDAD}).",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        total, trazabilidad = escribir_salidas(args.bancos_dir, args.out, args.trazabilidad)
    except ErrorAdaptacion as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    fuentes = trazabilidad["fuentes"]
    print(
        f"Banco rag-sin adaptado: {total} Tareas reutilizadas "
        f"(v2 sha256={fuentes['v2']['sha256_banco']}, v3 sha256={fuentes['v3']['sha256_banco']})."
    )
    print(f"Tareas: {args.out}")
    print(f"Trazabilidad: {args.trazabilidad}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
