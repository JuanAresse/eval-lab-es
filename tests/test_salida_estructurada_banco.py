"""Tests del Banco v0.1 de salida estructurada: validación, cobertura, guiones e integración CLI."""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from eval_lab_es.categories import ExecutionContext
from eval_lab_es.categories.salida_estructurada import execute, verify
from eval_lab_es.cli import main
from eval_lab_es.dataset import load_tasks
from eval_lab_es.providers.fake import FakeProvider
from eval_lab_es.schemas import SalidaEstructuradaTarea, parse_task

REPO_ROOT = Path(__file__).resolve().parents[1]
BANCO = REPO_ROOT / "datasets" / "v0.1" / "tareas" / "salida_estructurada.jsonl"
SCHEMA_PATH = REPO_ROOT / "datasets" / "schema" / "task.v1.schema.json"
GUIONES_CORRECTOS = REPO_ROOT / "tests" / "fixtures" / "salida_estructurada" / "guiones_correctos.json"
GUIONES_INCORRECTOS = REPO_ROOT / "tests" / "fixtures" / "salida_estructurada" / "guiones_incorrectos.json"
IDS_ESPERADOS = [f"json-{numero:03d}" for numero in range(1, 11)]
BANNER = "DEMO — Proveedor falso, cifras no miden modelos reales"
PATRON_FECHA = "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
_DOMINIO_CORREO = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+)")

# Resultado esperado por Tarea con el guion incorrecto del fixture:
# (códigos exactos de motivos, JSON válido, validador de schema esperado o None).
INCORRECTOS_ESPERADOS: dict[str, tuple[set[str], bool, str | None]] = {
    "json-001": ({"json_invalido"}, False, None),
    "json-002": ({"valor_incorrecto"}, True, None),
    "json-003": ({"json_invalido"}, False, None),
    "json-004": ({"schema_invalido", "clave_extra"}, True, "additionalProperties"),
    "json-005": ({"schema_invalido", "clave_faltante"}, True, "required"),
    "json-006": ({"schema_invalido", "tipo_incorrecto"}, True, "type"),
    "json-007": ({"valor_incorrecto"}, True, None),
    "json-008": ({"schema_invalido", "valor_incorrecto"}, True, "enum"),
    "json-009": ({"valor_incorrecto"}, True, None),
    "json-010": ({"json_invalido"}, False, None),
}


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


def _nodos_schema(nodo: Any) -> Iterator[dict[str, Any]]:
    if isinstance(nodo, dict):
        yield nodo
        for valor in nodo.values():
            yield from _nodos_schema(valor)
    elif isinstance(nodo, list):
        for elemento in nodo:
            yield from _nodos_schema(elemento)


def _tipos_schema(schema: dict[str, Any]) -> set[str]:
    tipos: set[str] = set()
    for nodo in _nodos_schema(schema):
        tipo = nodo.get("type")
        if isinstance(tipo, str):
            tipos.add(tipo)
        elif isinstance(tipo, list):
            tipos.update(str(valor) for valor in tipo)
    return tipos


def _tiene_objeto_anidado(schema: dict[str, Any]) -> bool:
    propiedades = schema.get("properties")
    if not isinstance(propiedades, dict):
        return False
    for propiedad in propiedades.values():
        if not isinstance(propiedad, dict):
            continue
        if propiedad.get("type") == "object":
            return True
        items = propiedad.get("items")
        if propiedad.get("type") == "array" and isinstance(items, dict) and items.get("type") == "object":
            return True
    return False


def _tiene_lista(schema: dict[str, Any]) -> bool:
    propiedades = schema.get("properties")
    return isinstance(propiedades, dict) and any(
        isinstance(propiedad, dict) and propiedad.get("type") == "array" for propiedad in propiedades.values()
    )


def _tiene_enum(schema: dict[str, Any]) -> bool:
    return any(isinstance(nodo.get("enum"), list) for nodo in _nodos_schema(schema))


def _tiene_fecha(schema: dict[str, Any]) -> bool:
    return any(nodo.get("pattern") == PATRON_FECHA for nodo in _nodos_schema(schema))


def _tiene_algun_tipo(schema: dict[str, Any], tipo: str) -> bool:
    return tipo in _tipos_schema(schema)


def _strings(valor: Any) -> Iterator[str]:
    if isinstance(valor, str):
        yield valor
    elif isinstance(valor, dict):
        for elemento in valor.values():
            yield from _strings(elemento)
    elif isinstance(valor, list):
        for elemento in valor:
            yield from _strings(elemento)


@pytest.fixture(scope="module")
def tareas_por_id() -> dict[str, SalidaEstructuradaTarea]:
    tareas = load_tasks(BANCO, schema=SCHEMA_PATH)
    resultado: dict[str, SalidaEstructuradaTarea] = {}
    for tarea in tareas:
        assert isinstance(tarea, SalidaEstructuradaTarea)
        resultado[tarea.id] = tarea
    return resultado


@pytest.fixture(scope="module")
def guiones_correctos() -> dict[str, list[dict[str, Any]]]:
    return _cargar_turnos(GUIONES_CORRECTOS)


@pytest.fixture(scope="module")
def guiones_incorrectos() -> dict[str, list[dict[str, Any]]]:
    return _cargar_turnos(GUIONES_INCORRECTOS)


# --- Banco: schema v1, Pydantic y cobertura --------------------------------


def test_banco_salida_estructurada_carga_10_tareas_validas() -> None:
    tareas = load_tasks(BANCO, schema=SCHEMA_PATH)
    assert [tarea.id for tarea in tareas] == IDS_ESPERADOS
    for tarea in tareas:
        assert isinstance(tarea, SalidaEstructuradaTarea)
        assert tarea.categoria == "salida_estructurada"
        assert tarea.origen == "nueva"
        assert tarea.origen_detalle is None
        assert tarea.enunciado.strip()
        assert "JSON" in tarea.enunciado
        assert tarea.etiquetas
        schema = tarea.setup.json_schema
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False
        assert isinstance(tarea.verificador.valores_esperados, dict)


def test_banco_salida_estructurada_cada_linea_valida_contra_pydantic_y_schema() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validador = Draft202012Validator(schema)
    lineas = [linea for linea in BANCO.read_text(encoding="utf-8").splitlines() if linea.strip()]
    assert len(lineas) == 10
    for linea, id_esperado in zip(lineas, IDS_ESPERADOS, strict=True):
        data = json.loads(linea)
        assert data["id"] == id_esperado
        validador.validate(data)
        tarea = parse_task(data)
        assert isinstance(tarea, SalidaEstructuradaTarea)
        assert tarea.id == id_esperado


def test_banco_salida_estructurada_valores_esperados_cumplen_su_json_schema(
    tareas_por_id: dict[str, SalidaEstructuradaTarea],
) -> None:
    for task_id, tarea in tareas_por_id.items():
        validador = Draft202012Validator(tarea.setup.json_schema)
        errores = list(validador.iter_errors(tarea.verificador.valores_esperados))
        assert not errores, f"{task_id}: {[error.message for error in errores]}"
        # Serializa como JSON estricto (sin NaN/Infinity) y conserva tipos JSON.
        serializado = json.dumps(tarea.verificador.valores_esperados, ensure_ascii=False, allow_nan=False)
        assert json.loads(serializado) == tarea.verificador.valores_esperados


def test_banco_salida_estructurada_cubre_estructuras_y_diversidad(
    tareas_por_id: dict[str, SalidaEstructuradaTarea],
) -> None:
    tareas = list(tareas_por_id.values())
    schemas = [tarea.setup.json_schema for tarea in tareas]

    assert sum(_tiene_objeto_anidado(schema) for schema in schemas) >= 8
    assert sum(_tiene_lista(schema) for schema in schemas) >= 8
    assert sum(_tiene_enum(schema) for schema in schemas) == 10
    assert sum(_tiene_fecha(schema) for schema in schemas) >= 6
    assert sum(_tiene_algun_tipo(schema, "number") for schema in schemas) >= 5
    assert sum(_tiene_algun_tipo(schema, "integer") for schema in schemas) >= 5
    assert sum(_tiene_algun_tipo(schema, "boolean") for schema in schemas) >= 5
    assert sum(_tiene_algun_tipo(schema, "null") for schema in schemas) >= 2

    esperados = [tarea.verificador.valores_esperados for tarea in tareas]
    assert any(
        isinstance(valor, float) and not isinstance(valor, bool)
        for esperado in esperados
        for valor in _valores_hoja(esperado)
    )
    assert sum(any(valor is None for valor in _valores_hoja(esperado)) for esperado in esperados) >= 2
    fechas = {
        valor
        for esperado in esperados
        for valor in _strings(esperado)
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", valor)
    }
    assert len(fechas) >= 5

    assert sum("objetos-anidados" in tarea.etiquetas for tarea in tareas) >= 8
    assert sum("listas" in tarea.etiquetas for tarea in tareas) >= 8
    assert sum("enums" in tarea.etiquetas for tarea in tareas) >= 8
    assert sum("fechas" in tarea.etiquetas for tarea in tareas) >= 6
    assert sum("numeros" in tarea.etiquetas for tarea in tareas) >= 5


def _valores_hoja(valor: Any) -> Iterator[Any]:
    if isinstance(valor, dict):
        for elemento in valor.values():
            yield from _valores_hoja(elemento)
    elif isinstance(valor, list):
        for elemento in valor:
            yield from _valores_hoja(elemento)
    else:
        yield valor


def test_banco_salida_estructurada_valores_esperados_salen_del_enunciado(
    tareas_por_id: dict[str, SalidaEstructuradaTarea],
) -> None:
    e = {task_id: tarea.verificador.valores_esperados for task_id, tarea in tareas_por_id.items()}

    recibo = e["json-001"]
    assert recibo["comercio"] == "Panadería La Espiga"
    assert recibo["fecha"] == "2026-11-05"
    assert recibo["metodo_pago"] == "tarjeta"
    assert [(item["descripcion"], item["cantidad"], item["precio_unitario"]) for item in recibo["items"]] == [
        ("Pan artesano", 2, 2.5),
        ("Tarta de manzana", 1, 3.5),
    ]
    # 2 x 2,50 + 1 x 3,50 = 8,50 EUR.
    assert recibo["total"] == 2 * 2.5 + 3.5 == 8.5

    reserva = e["json-002"]
    assert reserva["cliente"] == {"nombre": "Lucía Ferrer", "correo": "lucia.ferrer@example.test"}
    assert (reserva["fecha"], reserva["hora"], reserva["personas"]) == ("2026-12-12", "20:30", 4)
    assert reserva["preferencias"] == ["terraza", "sin_gluten"]
    assert reserva["confirmada"] is False
    assert reserva["notas"] is None

    ficha = e["json-003"]
    assert ficha["cliente"]["id"] == "CLI-0042"
    assert ficha["cliente"]["direccion"] == {
        "calle": "Calle Ficticia 123",
        "ciudad": "Villa Ejemplo",
        "pais": "País Ejemplo",
    }
    assert (ficha["plan"], ficha["activo"], ficha["saldo"], ficha["fecha_alta"]) == (
        "profesional",
        True,
        0,
        "2026-03-14",
    )
    assert ficha["etiquetas"] == ["vip", "renovación"]

    ticket = e["json-004"]
    assert ticket["ticket_id"] == "A-1053"
    assert ticket["cliente"] == {"nombre": "Marta Quiroga", "recurrente": True}
    assert (ticket["categoria"], ticket["prioridad"], ticket["motivo"]) == (
        "devolucion",
        "alta",
        "pedido_incompleto",
    )
    assert (ticket["requiere_humano"], ticket["numero_pedido"]) == (True, "7781")

    evento = e["json-005"]
    assert (evento["titulo"], evento["fecha"]) == ("Reunión de síntesis del proyecto Faro", "2026-12-22")
    assert (evento["hora_inicio"], evento["hora_fin"], evento["ubicacion"]) == ("10:00", "11:30", "Sala Azul")
    assert evento["organizador"] == {"nombre": "Bruno Salas", "correo": "bruno.salas@example.test"}
    assert [invitado["nombre"] for invitado in evento["invitados"]] == ["Ana Ruiz", "Carla Méndez"]
    assert evento["recordatorio_minutos"] == 30

    laboratorio = e["json-006"]
    assert laboratorio["paciente"] == {"nombre": "Tomás Iriarte", "edad": 34}
    assert (laboratorio["estudio"], laboratorio["fecha"], laboratorio["observaciones"]) == (
        "hemograma",
        "2026-10-08",
        None,
    )
    assert [(r["parametro"], r["valor"], r["unidad"], r["fuera_de_rango"]) for r in laboratorio["resultados"]] == [
        ("Hemoglobina", 14.2, "g/dL", False),
        ("Glucosa", 95, "mg/dL", False),
        ("Colesterol total", 220, "mg/dL", True),
    ]

    inventario = e["json-007"]
    assert inventario["almacen"] == "norte"
    assert [(p["codigo"], p["unidades"]) for p in inventario["productos"]] == [
        ("ABC-101", 150),
        ("DEF-202", 40),
        ("GHI-303", 12),
    ]
    assert [p["reposicion_pendiente"] for p in inventario["productos"]] == [False, True, False]
    # 150 + 40 + 12 = 202 unidades; hay reposición pendiente por DEF-202.
    assert inventario["total_unidades"] == 150 + 40 + 12 == 202
    assert inventario["hay_reposicion"] is True

    factura = e["json-008"]
    assert factura["proveedor"] == {"nombre": "Conecta Sur S.R.L.", "identificador_fiscal": "XX-00000000-0"}
    assert factura["numero"] == "F-2026-0148"
    assert (factura["fecha_emision"], factura["fecha_vencimiento"], factura["estado"]) == (
        "2026-11-30",
        "2026-12-15",
        "pendiente",
    )
    assert [c["importe"] for c in factura["conceptos"]] == [1200, 300]
    # 1200 + 300 = 1500; 1500 + 315 = 1815.
    assert factura["subtotal"] == 1200 + 300 == 1500
    assert factura["total"] == factura["subtotal"] + factura["impuestos"] == 1815

    encuesta = e["json-009"]
    assert encuesta["encuestado"] == {"rango_edad": "35-44", "pais": "España"}
    assert encuesta["puntuaciones"] == {"atencion": 5, "tiempo_espera": 3, "resolucion": 4}
    # (5 + 3 + 4) / 3 = 4,0.
    assert encuesta["promedio"] == (5 + 3 + 4) / 3 == 4.0
    assert (encuesta["recomendaria"], encuesta["canal"]) == (True, "correo")

    pedido = e["json-010"]
    assert pedido["cliente"] == {"nombre": "Inés Robles", "correo": "ines.robles@example.test"}
    assert (pedido["fecha_entrega"], pedido["direccion"]) == ("2026-12-24", "Av. Siempreviva 742, Ciudad Ejemplo")
    assert [(i["producto"], i["cantidad"], i["precio_unitario"]) for i in pedido["items"]] == [
        ("café de especialidad", 2, 3.5),
        ("granola", 1, 4.25),
    ]
    # 2 x 3,50 + 1 x 4,25 = 11,25.
    assert pedido["total"] == 2 * 3.5 + 4.25 == 11.25
    assert (pedido["metodo_pago"], pedido["incluir_tarjeta"]) == ("transferencia", True)


def test_banco_salida_estructurada_es_sintetico_sin_pii_real(
    tareas_por_id: dict[str, SalidaEstructuradaTarea],
) -> None:
    for task_id, tarea in tareas_por_id.items():
        for correo in _DOMINIO_CORREO.findall(tarea.enunciado):
            assert correo == "example.test", f"{task_id}: dominio de correo no sintético {correo}"
        for texto in _strings(tarea.verificador.valores_esperados):
            for dominio in _DOMINIO_CORREO.findall(texto):
                assert dominio == "example.test", f"{task_id}: dominio de correo no sintético {dominio}"


# --- Guiones por Tarea -----------------------------------------------------


@pytest.mark.parametrize(
    "ruta",
    [GUIONES_CORRECTOS, GUIONES_INCORRECTOS],
    ids=["correctos", "incorrectos"],
)
def test_guiones_salida_estructurada_cubren_las_10_tareas(ruta: Path) -> None:
    turns = _cargar_turnos(ruta)
    assert list(turns) == IDS_ESPERADOS
    for task_id, turnos in turns.items():
        assert task_id
        assert len(turnos) == 1
        assert isinstance(turnos[0].get("content"), str) and turnos[0]["content"].strip()
        assert turnos[0].get("tool_calls") in (None, [])


def test_guion_correcto_contiene_json_parseable_equivalente_a_lo_esperado(
    tareas_por_id: dict[str, SalidaEstructuradaTarea],
    guiones_correctos: dict[str, list[dict[str, Any]]],
) -> None:
    for task_id in IDS_ESPERADOS:
        contenido = guiones_correctos[task_id][0]["content"]
        assert json.loads(contenido) == tareas_por_id[task_id].verificador.valores_esperados


def _ejecutar_guion(
    tarea: SalidaEstructuradaTarea,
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
    tareas_por_id: dict[str, SalidaEstructuradaTarea],
    guiones_correctos: dict[str, list[dict[str, Any]]],
    guiones_incorrectos: dict[str, list[dict[str, Any]]],
) -> None:
    tarea = tareas_por_id[task_id]

    outcome_correcto = _ejecutar_guion(tarea, guiones_correctos[task_id], repeticion=1)
    assert outcome_correcto.pasos == 1
    assert len(outcome_correcto.steps) == 1
    assert outcome_correcto.tool_calls == []
    assert outcome_correcto.respuesta_final == guiones_correctos[task_id][0]["content"]
    veredicto_correcto = verify(tarea, outcome_correcto)
    assert veredicto_correcto.passed is True, f"{task_id}: {veredicto_correcto.motivos}"
    assert veredicto_correcto.motivos == []
    assert veredicto_correcto.detalle["json_valido"] is True
    assert veredicto_correcto.detalle["errores_schema"] == []
    assert veredicto_correcto.detalle["diferencias"] == []

    outcome_incorrecto = _ejecutar_guion(tarea, guiones_incorrectos[task_id], repeticion=2)
    veredicto_incorrecto = verify(tarea, outcome_incorrecto)
    assert veredicto_incorrecto.passed is False, f"{task_id}: el guion incorrecto pasó"
    assert veredicto_incorrecto.motivos
    codigos_esperados, json_valido_esperado, validador_schema = INCORRECTOS_ESPERADOS[task_id]
    codigos = {motivo.split(":", 1)[0] for motivo in veredicto_incorrecto.motivos}
    assert codigos == codigos_esperados
    assert veredicto_incorrecto.detalle["json_valido"] is json_valido_esperado
    if validador_schema is None:
        assert veredicto_incorrecto.detalle["errores_schema"] == []
        assert not any(motivo.startswith("schema_invalido") for motivo in veredicto_incorrecto.motivos)
    else:
        assert any(error["validador"] == validador_schema for error in veredicto_incorrecto.detalle["errores_schema"])


def test_guion_incorrecto_de_json_010_tiene_texto_libre_alrededor(
    guiones_incorrectos: dict[str, list[dict[str, Any]]],
) -> None:
    contenido = guiones_incorrectos["json-010"][0]["content"]
    assert "Aquí tenés el pedido extraído:" in contenido
    assert "Avisame si falta algo." in contenido
    assert json.loads(contenido.split("\n", 1)[1].rsplit("\n", 1)[0])


# --- Integración CLI: banco completo con Proveedor falso -------------------


def test_cli_run_banco_salida_estructurada_con_guion_correcto_da_pass_1_igual_a_1(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = _escribir_config(tmp_path, "config-correcto.json")
    out = tmp_path / "correcto"
    codigo = main(_args_run(out, config, GUIONES_CORRECTOS, "json-correcto"))
    assert codigo == 0
    salida = capsys.readouterr().out
    assert "DEMO — Proveedor falso" in salida
    assert "pass^1=1.0000" in salida

    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["provider"] == "fake"
    assert run["estado"] == "completa"
    assert run["dataset"]["n_tareas"] == 10
    assert run["dataset"]["composicion"]["por_categoria"]["salida_estructurada"] == 10
    assert run["dataset"]["composicion"]["por_origen"]["nueva"] == 10
    general = run["resumen_metricas"]["fake-model"]["general"]
    assert general["n_tareas"] == 10
    assert general["n_intentos"] == 10
    assert general["pass_k"]["1"] == pytest.approx(1.0)
    assert general["errores"] == {"proveedor": 0, "ejecucion": 0, "total": 0}

    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert [intento["task_id"] for intento in attempts] == IDS_ESPERADOS
    assert all(intento["estado"] == "ok" for intento in attempts)
    assert all(intento["pass"] is True for intento in attempts)
    assert all(intento["error"] is None for intento in attempts)
    assert all(intento["categoria"] == "salida_estructurada" for intento in attempts)
    assert all(intento["origen"] == "nueva" for intento in attempts)
    assert all(intento["tool_calls"] == [] for intento in attempts)
    assert all(intento["pasos"] == 1 for intento in attempts)
    for intento in attempts:
        assert intento["verificador"]["pass"] is True
        assert intento["verificador"]["motivos"] == []
        assert intento["verificador"]["detalle"]["json_valido"] is True
        assert intento["verificador"]["detalle"]["errores_schema"] == []
        assert intento["verificador"]["detalle"]["diferencias"] == []
        assert json.loads(intento["respuesta_final"])

    traces = _leer_jsonl(out / "traces.jsonl")
    assert len(traces) == 10
    for traza in traces:
        assert traza["n_requests"] == 1
        assert len(traza["pasos"]) == 1
        assert traza["pasos"][0]["paso"] == 0
        assert traza["pasos"][0]["respuesta"]["tool_calls"] == []
        assert traza["pasos"][0]["resultados_tool"] == []
        assert json.loads(traza["pasos"][0]["respuesta"]["content"])

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["demo"] is True
    assert report["banner"] == BANNER
    modelo = report["modelos"]["fake-model"]
    assert modelo["general"]["pass_k"]["1"] == pytest.approx(1.0)
    assert len(modelo["por_tarea"]) == 10
    assert [tarea["task_id"] for tarea in modelo["por_tarea"]] == IDS_ESPERADOS
    assert all(tarea["pass_1"] == pytest.approx(1.0) for tarea in modelo["por_tarea"])
    md = (out / "report.md").read_text(encoding="utf-8")
    assert BANNER in md
    assert "json-010" in md


def test_cli_run_banco_salida_estructurada_con_guion_incorrecto_da_pass_1_igual_a_0(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = _escribir_config(tmp_path, "config-incorrecto.json")
    out = tmp_path / "incorrecto"
    codigo = main(_args_run(out, config, GUIONES_INCORRECTOS, "json-incorrecto"))
    assert codigo == 0
    salida = capsys.readouterr().out
    assert "pass^1=0.0000" in salida

    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["estado"] == "completa"
    assert run["dataset"]["n_tareas"] == 10
    general = run["resumen_metricas"]["fake-model"]["general"]
    assert general["n_tareas"] == 10
    assert general["n_intentos"] == 10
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
    for task_id, (codigos_esperados, json_valido_esperado, validador_schema) in INCORRECTOS_ESPERADOS.items():
        verificador = por_id[task_id]["verificador"]
        codigos = {motivo.split(":", 1)[0] for motivo in verificador["motivos"]}
        assert codigos == codigos_esperados, f"{task_id}: {verificador['motivos']}"
        assert verificador["detalle"]["json_valido"] is json_valido_esperado
        if validador_schema is not None:
            assert any(error["validador"] == validador_schema for error in verificador["detalle"]["errores_schema"])
        else:
            assert verificador["detalle"]["errores_schema"] == []

    assert len(por_id["json-004"]["verificador"]["detalle"]["diferencias"]) == 1
    assert por_id["json-004"]["verificador"]["detalle"]["diferencias"][0]["campo"] == "$.nota_extra"
    assert len(por_id["json-005"]["verificador"]["detalle"]["diferencias"]) == 1
    assert por_id["json-005"]["verificador"]["detalle"]["diferencias"][0]["campo"] == "$.recordatorio_minutos"
    assert por_id["json-006"]["verificador"]["detalle"]["diferencias"][0]["campo"] == "$.resultados[0].valor"
    assert por_id["json-007"]["verificador"]["detalle"]["campos_incorrectos"]
    assert por_id["json-008"]["verificador"]["detalle"]["diferencias"][0]["campo"] == "$.estado"
    assert por_id["json-009"]["verificador"]["detalle"]["diferencias"] == [
        {"campo": "$.recomendaria", "tipo": "valor_incorrecto", "esperado": True, "actual": False}
    ]

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    modelo = report["modelos"]["fake-model"]
    assert modelo["general"]["pass_k"]["1"] == pytest.approx(0.0)
    assert len(modelo["por_tarea"]) == 10
    assert all(tarea["pass_1"] == pytest.approx(0.0) for tarea in modelo["por_tarea"])


def test_cli_run_salida_estructurada_con_respuestas_mixtas_calcula_pass_1(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """7 aciertos de 10: un JSON roto, un schema inválido y un valor incorrecto."""
    correctos = json.loads(GUIONES_CORRECTOS.read_text(encoding="utf-8"))
    incorrectos = json.loads(GUIONES_INCORRECTOS.read_text(encoding="utf-8"))
    turns = copy.deepcopy(correctos["turns"])
    turns["json-001"] = copy.deepcopy(incorrectos["turns"]["json-001"])  # JSON roto
    turns["json-004"] = copy.deepcopy(incorrectos["turns"]["json-004"])  # schema inválido (campo extra)
    # Valor incorrecto con schema válido: total 1816 en vez de 1815.
    data_008 = json.loads(turns["json-008"][0]["content"])
    data_008["total"] = 1816
    turns["json-008"] = [{"content": json.dumps(data_008, ensure_ascii=False), "tool_calls": []}]
    script = tmp_path / "guiones_mixtos.json"
    script.write_text(json.dumps({"turns": turns}, ensure_ascii=False), encoding="utf-8")

    config = _escribir_config(tmp_path, "config-mixto.json")
    out = tmp_path / "mixto"
    codigo = main(_args_run(out, config, script, "json-mixto"))
    assert codigo == 0
    salida = capsys.readouterr().out
    assert "pass^1=0.7000" in salida

    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    general = run["resumen_metricas"]["fake-model"]["general"]
    assert general["n_tareas"] == 10
    assert general["n_intentos"] == 10
    assert general["pass_k"]["1"] == pytest.approx(7 / 10)

    attempts = _leer_jsonl(out / "attempts.jsonl")
    por_id = {intento["task_id"]: intento for intento in attempts}
    assert {task_id for task_id, intento in por_id.items() if not intento["pass"]} == {
        "json-001",
        "json-004",
        "json-008",
    }
    assert all(intento["estado"] == "ok" for intento in attempts)
    assert all(intento["error"] is None for intento in attempts)

    roto = por_id["json-001"]["verificador"]
    assert roto["detalle"]["json_valido"] is False
    assert [motivo.split(":", 1)[0] for motivo in roto["motivos"]] == ["json_invalido"]

    invalido = por_id["json-004"]["verificador"]
    assert invalido["detalle"]["json_valido"] is True
    assert {motivo.split(":", 1)[0] for motivo in invalido["motivos"]} == {"schema_invalido", "clave_extra"}
    assert invalido["detalle"]["errores_schema"]
    assert invalido["detalle"]["diferencias"] == [
        {"campo": "$.nota_extra", "tipo": "clave_extra", "esperado": None, "actual": "revisar"}
    ]

    incorrecto = por_id["json-008"]["verificador"]
    assert incorrecto["detalle"]["json_valido"] is True
    assert incorrecto["detalle"]["errores_schema"] == []
    assert [motivo.split(":", 1)[0] for motivo in incorrecto["motivos"]] == ["valor_incorrecto"]
    assert incorrecto["detalle"]["diferencias"] == [
        {"campo": "$.total", "tipo": "valor_incorrecto", "esperado": 1815, "actual": 1816}
    ]

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    modelo = report["modelos"]["fake-model"]
    assert modelo["general"]["pass_k"]["1"] == pytest.approx(0.7)
    por_tarea = {tarea["task_id"]: tarea for tarea in modelo["por_tarea"]}
    assert por_tarea["json-001"]["pass_1"] == pytest.approx(0.0)
    assert por_tarea["json-004"]["pass_1"] == pytest.approx(0.0)
    assert por_tarea["json-008"]["pass_1"] == pytest.approx(0.0)
    assert all(
        por_tarea[task_id]["pass_1"] == pytest.approx(1.0)
        for task_id in IDS_ESPERADOS
        if task_id not in {"json-001", "json-004", "json-008"}
    )
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "0.7000" in md
