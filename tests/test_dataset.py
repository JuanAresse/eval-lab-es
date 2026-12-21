"""Tests de Tarea (schema v1), carga de JSONL y hash canónico."""

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from eval_lab_es.dataset import (
    DatasetError,
    canonical_json,
    file_sha256,
    load_tasks,
    sha256_canonical,
    task_sha256,
    tasks_sha256,
)
from eval_lab_es.schemas import ToolCallingTarea, parse_task

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_BANCO = REPO_ROOT / "datasets" / "demo" / "banco.jsonl"

BASE_TASK: dict[str, Any] = {
    "schema_version": 1,
    "id": "tc-prueba-01",
    "categoria": "tool_calling",
    "origen": "nueva",
    "origen_detalle": None,
    "enunciado": "Consulta el clima en Madrid y responde.",
    "etiquetas": ["prueba"],
    "setup": {
        "mundo": {"clima": {"Madrid": {"temperatura_c": 12, "condicion": "nublado"}}},
        "max_pasos": 6,
    },
    "verificador": {
        "tipo": "tool_calling",
        "herramientas_requeridas": ["consultar_clima"],
        "llamadas_requeridas": [{"herramienta": "consultar_clima", "argumentos": {"ciudad": "Madrid"}}],
        "estado_final": {},
        "respuesta_contiene": ["12"],
        "prohibir_herramientas": [],
    },
}

ORIGEN_DETALLE = {
    "fuente": "rag-sin",
    "archivo": "banco_v2.jsonl",
    "sha256": "a" * 64,
    "licencia": "MIT",
    "atribucion": "Juan Arese",
    "id_origen": "rs-rag-v2-001",
    "transformacion": "adaptada a Tarea v1",
}


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> Path:
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
        newline="\n",
    )
    return path


def test_demo_banco_carga_una_tarea_tool_calling_valida() -> None:
    tareas = load_tasks(DEMO_BANCO)
    assert len(tareas) == 1
    tarea = tareas[0]
    assert isinstance(tarea, ToolCallingTarea)
    assert tarea.id == "tc-demo-clima-01"
    assert tarea.categoria == "tool_calling"
    assert tarea.origen == "nueva"
    assert tarea.origen_detalle is None
    assert tarea.setup.max_pasos == 6
    assert tarea.setup.mundo["clima"]["Madrid"]["temperatura_c"] == 12
    assert tarea.verificador.tipo == "tool_calling"
    assert tarea.verificador.herramientas_requeridas == ["consultar_clima", "crear_evento"]
    assert tarea.verificador.prohibir_herramientas == ["registrar_pago"]


def test_parse_task_acepta_tarea_base() -> None:
    tarea = parse_task(copy.deepcopy(BASE_TASK))
    assert isinstance(tarea, ToolCallingTarea)
    assert tarea.etiquetas == ["prueba"]


@pytest.mark.parametrize(
    ("cambio", "fragmento"),
    [
        ({"campo_extra": 1}, "Extra inputs are not permitted"),
        ({"schema_version": 2}, "Input should be 1"),
        ({"schema_version": "1"}, "Input should be 1"),
        ({"id": "TC-MAYUS"}, "String should match pattern"),
        ({"id": "ab"}, "at least 3 characters"),
        ({"id": "xx-prefijo-malo"}, "debe empezar con 'tc-'"),
        ({"categoria": "desconocida"}, "Input tag 'desconocida'"),
        ({"enunciado": "   "}, "enunciado no puede estar vacío"),
        ({"setup": {"max_pasos": 6}}, "mundo"),
        ({"setup": {"mundo": {}, "max_pasos": "6"}}, "valid integer"),
        ({"setup": {"mundo": {}, "max_pasos": 0}}, "greater than or equal to 1"),
        ({"setup": {"mundo": {}, "campo_extra": True}}, "Extra inputs are not permitted"),
        ({"verificador": {"tipo": "rag_insuficiencia"}}, "tipo"),
        ({"verificador": {"tipo": "tool_calling", "extra": 1}}, "Extra inputs are not permitted"),
        (
            {"verificador": {"tipo": "tool_calling", "llamadas_requeridas": [{"argumentos": {}}]}},
            "herramienta",
        ),
        ({"etiquetas": "no-es-lista"}, "valid list"),
    ],
)
def test_parse_task_rechaza_campos_invalidos(cambio: dict[str, Any], fragmento: str) -> None:
    data = copy.deepcopy(BASE_TASK)
    data.update(cambio)
    with pytest.raises(ValidationError) as excinfo:
        parse_task(data)
    assert fragmento in str(excinfo.value)


def test_tarea_reutilizada_exige_origen_detalle() -> None:
    data = copy.deepcopy(BASE_TASK)
    data.update({"id": "rs-rag-v2-001", "categoria": "rag_insuficiencia", "origen": "rag_sin"})
    data["verificador"] = {"tipo": "rag_insuficiencia"}
    data["setup"] = {}
    with pytest.raises(ValidationError, match="origen_detalle es obligatorio"):
        parse_task(data)

    data["origen_detalle"] = copy.deepcopy(ORIGEN_DETALLE)
    tarea = parse_task(data)
    assert tarea.origen == "rag_sin"
    assert tarea.origen_detalle is not None
    assert tarea.origen_detalle.id_origen == "rs-rag-v2-001"


def test_rag_sin_exige_prefijo_rs_rag_y_categoria_rag() -> None:
    data = copy.deepcopy(BASE_TASK)
    data.update(
        {
            "id": "rag-mal-prefijo",
            "categoria": "rag_insuficiencia",
            "origen": "rag_sin",
            "origen_detalle": copy.deepcopy(ORIGEN_DETALLE),
            "setup": {},
            "verificador": {"tipo": "rag_insuficiencia"},
        }
    )
    with pytest.raises(ValidationError, match="rs-rag-"):
        parse_task(data)


def test_vox_exige_prefijo_vx() -> None:
    data = copy.deepcopy(BASE_TASK)
    data.update(
        {
            "id": "vx-memoria-01",
            "categoria": "memoria",
            "origen": "vox",
            "origen_detalle": copy.deepcopy(ORIGEN_DETALLE),
            "setup": {"perfiles": ["a", "b"]},
            "verificador": {"tipo": "memoria"},
        }
    )
    tarea = parse_task(data)
    assert tarea.id == "vx-memoria-01"
    assert tarea.categoria == "memoria"

    data["id"] = "mem-mal-prefijo"
    with pytest.raises(ValidationError, match="vx-"):
        parse_task(data)


def test_tarea_nueva_no_admite_origen_detalle() -> None:
    data = copy.deepcopy(BASE_TASK)
    data["origen_detalle"] = copy.deepcopy(ORIGEN_DETALLE)
    with pytest.raises(ValidationError, match="origen_detalle debe ser null"):
        parse_task(data)


def test_discriminacion_de_las_cinco_categorias() -> None:
    casos = [
        ("rag-nueva-01", "rag_insuficiencia"),
        ("mem-nueva-01", "memoria"),
        ("json-nueva-01", "salida_estructurada"),
        ("seg-nueva-01", "seguridad"),
    ]
    for task_id, categoria in casos:
        data = copy.deepcopy(BASE_TASK)
        data.update(
            {
                "id": task_id,
                "categoria": categoria,
                "setup": {"cualquiera": 1},
                "verificador": {"tipo": categoria},
            }
        )
        tarea = parse_task(data)
        assert tarea.categoria == categoria
        # El marcador exige que verificador.tipo coincida con la categoría.
        data["verificador"] = {"tipo": "tool_calling"}
        with pytest.raises(ValidationError):
            parse_task(data)


def test_load_tasks_detecta_json_invalido_con_numero_de_linea(tmp_path: Path) -> None:
    ruta = tmp_path / "banco.jsonl"
    ruta.write_text(json.dumps(BASE_TASK) + "\n{no es json}\n", encoding="utf-8")
    with pytest.raises(DatasetError) as excinfo:
        load_tasks(ruta)
    assert "línea 2" in str(excinfo.value)
    assert "JSON inválido" in str(excinfo.value)


def test_load_tasks_detecta_tarea_invalida_con_numero_de_linea(tmp_path: Path) -> None:
    mala = copy.deepcopy(BASE_TASK)
    mala["id"] = "mal-id"
    mala["categoria"] = "memoria"
    ruta = _write_jsonl(tmp_path / "banco.jsonl", [BASE_TASK, mala])
    with pytest.raises(DatasetError) as excinfo:
        load_tasks(ruta)
    mensaje = str(excinfo.value)
    assert "línea 2" in mensaje
    assert "id" in mensaje


def test_load_tasks_detecta_ids_duplicados(tmp_path: Path) -> None:
    ruta = _write_jsonl(tmp_path / "banco.jsonl", [BASE_TASK, BASE_TASK])
    with pytest.raises(DatasetError, match="id duplicado 'tc-prueba-01'"):
        load_tasks(ruta)


def test_load_tasks_preserva_orden_y_omite_lineas_vacias(tmp_path: Path) -> None:
    segunda = copy.deepcopy(BASE_TASK)
    segunda["id"] = "tc-prueba-02"
    ruta = tmp_path / "banco.jsonl"
    ruta.write_text(
        "\n" + json.dumps(BASE_TASK) + "\n\n" + json.dumps(segunda) + "\n",
        encoding="utf-8",
    )
    tareas = load_tasks(ruta)
    assert [t.id for t in tareas] == ["tc-prueba-01", "tc-prueba-02"]


def test_canonical_json_ordena_claves_y_compacta() -> None:
    assert canonical_json({"b": 1, "a": [2, {"z": True, "y": "ñ"}]}) == '{"a":[2,{"y":"ñ","z":true}],"b":1}'


def test_hash_canonico_es_sha256_del_json_canonico() -> None:
    dato = {"b": 1, "a": "ñ"}
    esperado = hashlib.sha256('{"a":"ñ","b":1}'.encode()).hexdigest()
    assert sha256_canonical(dato) == esperado


def test_task_sha256_ignora_orden_de_claves_pero_detecta_cambios() -> None:
    original = parse_task(copy.deepcopy(BASE_TASK))
    reordenada = dict(reversed(list(copy.deepcopy(BASE_TASK).items())))
    otra = parse_task(reordenada)
    assert task_sha256(original) == task_sha256(otra)

    cambiada = copy.deepcopy(BASE_TASK)
    cambiada["enunciado"] = "Otro enunciado distinto."
    assert task_sha256(parse_task(cambiada)) != task_sha256(original)


def test_tasks_sha256_depende_del_orden() -> None:
    t1 = parse_task(copy.deepcopy(BASE_TASK))
    segunda = copy.deepcopy(BASE_TASK)
    segunda["id"] = "tc-prueba-02"
    t2 = parse_task(segunda)
    assert tasks_sha256([t1, t2]) != tasks_sha256([t2, t1])


def test_file_sha256_sobre_bytes_exactos(tmp_path: Path) -> None:
    ruta = tmp_path / "datos.bin"
    contenido = b"hola\n"
    ruta.write_bytes(contenido)
    assert file_sha256(ruta) == hashlib.sha256(contenido).hexdigest()
