"""Tests del Banco de tareas: orden, JSON Schema, hash canónico, manifiesto y verify."""

import copy
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from eval_lab_es import dataset as dataset_mod
from eval_lab_es.dataset import (
    DatasetError,
    canonical_file_sha256,
    composicion,
    file_sha256,
    generar_manifiesto,
    git_commit,
    load_schema,
    load_tasks,
    verificar_manifiesto,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES_TAREAS = REPO_ROOT / "tests" / "fixtures" / "tareas"
SCHEMA_PATH = REPO_ROOT / "datasets" / "schema" / "task.v1.schema.json"

TC = "tc-ejemplo-01.json"
RAG = "rag-ejemplo-01.json"
RS_RAG = "rs-rag-v3-ejemplo-01.json"
MEM = "mem-ejemplo-01.json"
VX_MEM = "vx-mem-ejemplo-01.json"
JSON_TASK = "json-ejemplo-01.json"
SEG = "seg-ejemplo-01.json"


def _leer_fixture(nombre: str) -> dict[str, Any]:
    return json.loads((FIXTURES_TAREAS / nombre).read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def _escribir_jsonl(ruta: Path, registros: list[dict[str, Any]], *, crlf: bool = False) -> Path:
    separador = "\r\n" if crlf else "\n"
    ruta.write_bytes(
        "".join(json.dumps(registro, ensure_ascii=False) + separador for registro in registros).encode("utf-8")
    )
    return ruta


def _escribir_json(ruta: Path, data: dict[str, Any]) -> Path:
    ruta.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return ruta


def _banco(tmp_path: Path, nombres: list[str], *, nombre_archivo: str = "banco.jsonl") -> Path:
    registros = sorted((_leer_fixture(nombre) for nombre in nombres), key=lambda registro: registro["id"])
    return _escribir_jsonl(tmp_path / nombre_archivo, registros)


# --- hash canónico y orden ------------------------------------------------


def test_hash_canonico_normaliza_crlf_a_lf(tmp_path: Path) -> None:
    contenido_lf = '{"a": "ñ"}\n{"b": 2}\n'.encode()
    ruta_lf = tmp_path / "lf.jsonl"
    ruta_crlf = tmp_path / "crlf.jsonl"
    ruta_lf.write_bytes(contenido_lf)
    ruta_crlf.write_bytes(contenido_lf.replace(b"\n", b"\r\n"))

    esperado = hashlib.sha256(contenido_lf).hexdigest()
    assert canonical_file_sha256(ruta_lf) == esperado
    assert canonical_file_sha256(ruta_crlf) == esperado
    assert file_sha256(ruta_crlf) == esperado
    assert ruta_lf.read_bytes() != ruta_crlf.read_bytes()


def test_load_tasks_ordena_por_id_aunque_el_jsonl_venga_desordenado(tmp_path: Path) -> None:
    banco = _escribir_jsonl(
        tmp_path / "desordenado.jsonl",
        [_leer_fixture(TC), _leer_fixture(RAG)],
    )
    # Forzamos un orden de archivo distinto del alfabético.
    lineas = banco.read_text(encoding="utf-8").splitlines()
    banco.write_text("\n".join(reversed(lineas)) + "\n", encoding="utf-8", newline="\n")

    tareas = load_tasks(banco)
    assert [t.id for t in tareas] == ["rag-ejemplo-01", "tc-ejemplo-01"]


def test_load_tasks_valida_contra_json_schema_ademas_de_pydantic(tmp_path: Path) -> None:
    banco = _banco(tmp_path, [TC])
    # El esquema personalizado exige un campo que la Tarea válida no tiene:
    # Pydantic la acepta, pero el JSON Schema debe rechazarla en la carga.
    schema_estricto = {"type": "object", "required": ["campo_inventado"]}
    with pytest.raises(DatasetError) as excinfo:
        load_tasks(banco, schema=schema_estricto)
    mensaje = str(excinfo.value)
    assert "línea 1" in mensaje
    assert "JSON Schema" in mensaje
    assert "campo_inventado" in mensaje


def test_load_tasks_acepta_fixtures_de_todas_las_categorias(tmp_path: Path) -> None:
    banco = _banco(tmp_path, [TC, RAG, RS_RAG, MEM, VX_MEM, JSON_TASK, SEG])
    tareas = load_tasks(banco)
    assert [t.id for t in tareas] == sorted(
        [
            "tc-ejemplo-01",
            "rag-ejemplo-01",
            "rs-rag-v3-ejemplo-01",
            "mem-ejemplo-01",
            "vx-mem-ejemplo-01",
            "json-ejemplo-01",
            "seg-ejemplo-01",
        ]
    )


def test_load_schema_rechaza_ruta_inexistente_y_schema_invalido(tmp_path: Path) -> None:
    with pytest.raises(DatasetError, match="JSON Schema"):
        load_schema(tmp_path / "no-existe.json")

    invalido = _escribir_json(tmp_path / "invalido.json", {"type": "tipo-inexistente"})
    with pytest.raises(DatasetError, match="JSON Schema"):
        load_schema(invalido)


# --- composición ----------------------------------------------------------


def test_composicion_cuenta_todas_las_categorias_y_origenes_con_ceros(tmp_path: Path) -> None:
    banco = _banco(tmp_path, [TC, RAG, MEM, VX_MEM])
    tareas = load_tasks(banco)
    assert composicion(tareas) == {
        "por_categoria": {
            "tool_calling": 1,
            "rag_insuficiencia": 1,
            "memoria": 2,
            "salida_estructurada": 0,
            "seguridad": 0,
        },
        "por_origen": {"nueva": 3, "rag_sin": 0, "vox": 1},
    }


# --- commit ---------------------------------------------------------------


def test_git_commit_devuelve_desconocido_si_git_falla(monkeypatch: pytest.MonkeyPatch) -> None:
    def fallar(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise OSError("git no disponible")

    monkeypatch.setattr(dataset_mod.subprocess, "run", fallar)
    assert git_commit() == "desconocido"


def test_git_commit_usa_short_hash_si_git_responde(monkeypatch: pytest.MonkeyPatch) -> None:
    def responder(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args=["git"], returncode=0, stdout="abc1234\n", stderr="")

    monkeypatch.setattr(dataset_mod.subprocess, "run", responder)
    assert git_commit() == "abc1234"


# --- manifiesto -----------------------------------------------------------


def _manifiesto_base(tmp_path: Path) -> tuple[Path, Path, dict[str, Any]]:
    banco = _banco(tmp_path, [TC, RAG, MEM])
    manifiesto = generar_manifiesto(
        banco,
        SCHEMA_PATH,
        "2026-12-21",
        nota="Banco de prueba",
        commit="abc1234",
    )
    return banco, SCHEMA_PATH, manifiesto


def test_generar_manifiesto_tiene_campos_y_hashes_esperados(tmp_path: Path) -> None:
    banco, schema, manifiesto = _manifiesto_base(tmp_path)

    bytes_banco_lf = banco.read_bytes().replace(b"\r\n", b"\n")
    bytes_schema_lf = schema.read_bytes().replace(b"\r\n", b"\n")
    assert manifiesto == {
        "schema_version": 1,
        "fecha_congelamiento": "2026-12-21",
        "commit": "abc1234",
        "sha256_banco": hashlib.sha256(bytes_banco_lf).hexdigest(),
        "sha256_schema": hashlib.sha256(bytes_schema_lf).hexdigest(),
        "n_tareas": 3,
        "composicion": {
            "por_categoria": {
                "tool_calling": 1,
                "rag_insuficiencia": 1,
                "memoria": 1,
                "salida_estructurada": 0,
                "seguridad": 0,
            },
            "por_origen": {"nueva": 3, "rag_sin": 0, "vox": 0},
        },
        "categorias_opcionales": [],
        "normalizacion": "UTF-8, saltos LF",
        "nota": "Banco de prueba",
    }


def test_generar_manifiesto_es_determinista_y_equivalente_crlf_lf(tmp_path: Path) -> None:
    registros = sorted(
        (_leer_fixture(TC), _leer_fixture(RAG), _leer_fixture(MEM)),
        key=lambda registro: registro["id"],
    )
    banco_lf = _escribir_jsonl(tmp_path / "lf.jsonl", registros, crlf=False)
    banco_crlf = _escribir_jsonl(tmp_path / "crlf.jsonl", registros, crlf=True)

    m1 = generar_manifiesto(banco_lf, SCHEMA_PATH, "2026-12-21", commit="abc1234")
    m2 = generar_manifiesto(banco_lf, SCHEMA_PATH, "2026-12-21", commit="abc1234")
    m3 = generar_manifiesto(banco_crlf, SCHEMA_PATH, "2026-12-21", commit="abc1234")
    assert m1 == m2 == m3


def test_generar_manifiesto_usa_git_commit_si_no_se_indica(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    banco = _banco(tmp_path, [TC])
    monkeypatch.setattr(dataset_mod, "git_commit", lambda: "deadbee")
    manifiesto = generar_manifiesto(banco, SCHEMA_PATH, "2026-12-21")
    assert manifiesto["commit"] == "deadbee"
    assert manifiesto["nota"] == ""


def test_manifiesto_calcula_categorias_opcionales_y_verify_detecta_desajuste(tmp_path: Path) -> None:
    seguridad = _leer_fixture(SEG)
    seguridad["etiquetas"] = ["ejemplo", "seguridad", "opcional"]
    registros = sorted(
        [seguridad, _leer_fixture(TC), _leer_fixture(RAG)],
        key=lambda registro: registro["id"],
    )
    banco = _escribir_jsonl(tmp_path / "banco.jsonl", registros)
    manifiesto = generar_manifiesto(banco, SCHEMA_PATH, "2026-12-21", commit="abc1234")
    assert manifiesto["categorias_opcionales"] == ["seguridad"]

    ruta = _escribir_json(tmp_path / "manifiesto.json", manifiesto)
    assert verificar_manifiesto(banco, ruta) == manifiesto

    cambiado = copy.deepcopy(manifiesto)
    cambiado["categorias_opcionales"] = ["memoria"]
    ruta_cambiada = _escribir_json(tmp_path / "cambiado.json", cambiado)
    with pytest.raises(DatasetError, match="categorias_opcionales"):
        verificar_manifiesto(banco, ruta_cambiada)

    invalido = copy.deepcopy(manifiesto)
    invalido["categorias_opcionales"] = "seguridad"
    ruta_invalida = _escribir_json(tmp_path / "invalido.json", invalido)
    with pytest.raises(DatasetError, match="categorias_opcionales"):
        verificar_manifiesto(banco, ruta_invalida)


def test_generar_y_verificar_rechazan_jsonl_desordenado_aunque_el_hash_coincida(tmp_path: Path) -> None:
    registros = sorted(
        [_leer_fixture(TC), _leer_fixture(RAG)],
        key=lambda registro: registro["id"],
    )
    banco_ordenado = _escribir_jsonl(tmp_path / "ordenado.jsonl", registros)
    manifiesto = generar_manifiesto(banco_ordenado, SCHEMA_PATH, "2026-12-21", commit="abc1234")

    desordenado = _escribir_jsonl(tmp_path / "desordenado.jsonl", list(reversed(registros)))
    with pytest.raises(DatasetError, match="ordenad"):
        generar_manifiesto(desordenado, SCHEMA_PATH, "2026-12-21", commit="abc1234")

    # Aunque el Manifiesto se ajuste al hash del archivo desordenado, verify lo rechaza.
    manifiesto_desordenado = copy.deepcopy(manifiesto)
    manifiesto_desordenado["sha256_banco"] = canonical_file_sha256(desordenado)
    ruta = _escribir_json(tmp_path / "manifiesto-desordenado.json", manifiesto_desordenado)
    with pytest.raises(DatasetError, match="ordenad"):
        verificar_manifiesto(desordenado, ruta)


def test_generar_y_verificar_rechazan_ids_duplicados(tmp_path: Path) -> None:
    registro = _leer_fixture(TC)
    duplicado = _escribir_jsonl(tmp_path / "duplicado.jsonl", [registro, copy.deepcopy(registro)])
    with pytest.raises(DatasetError, match="duplicado"):
        generar_manifiesto(duplicado, SCHEMA_PATH, "2026-12-21", commit="abc1234")

    banco = _banco(tmp_path, [TC])
    manifiesto = generar_manifiesto(banco, SCHEMA_PATH, "2026-12-21", commit="abc1234")
    manifiesto["sha256_banco"] = canonical_file_sha256(duplicado)
    manifiesto["n_tareas"] = 2
    ruta = _escribir_json(tmp_path / "manifiesto-duplicado.json", manifiesto)
    with pytest.raises(DatasetError, match="duplicado"):
        verificar_manifiesto(duplicado, ruta)


def test_generar_manifiesto_valida_fecha_banco_y_no_vacio(tmp_path: Path) -> None:
    banco = _banco(tmp_path, [TC])
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        generar_manifiesto(banco, SCHEMA_PATH, "21/12/2026")
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        generar_manifiesto(banco, SCHEMA_PATH, "2026-02-30")

    malo = _escribir_jsonl(tmp_path / "malo.jsonl", [{"schema_version": 1, "id": "tc-x-01"}])
    with pytest.raises(DatasetError):
        generar_manifiesto(malo, SCHEMA_PATH, "2026-12-21")

    vacio = tmp_path / "vacio.jsonl"
    vacio.write_text("", encoding="utf-8")
    with pytest.raises(DatasetError, match="vacío"):
        generar_manifiesto(vacio, SCHEMA_PATH, "2026-12-21")


# --- verify ---------------------------------------------------------------


def test_verificar_manifiesto_roundtrip_offline(tmp_path: Path) -> None:
    banco, _schema, manifiesto = _manifiesto_base(tmp_path)
    ruta_manifiesto = _escribir_json(tmp_path / "manifiesto.json", manifiesto)

    resultado = verificar_manifiesto(banco, ruta_manifiesto)
    assert resultado == manifiesto

    # También acepta el schema explícito.
    assert verificar_manifiesto(banco, ruta_manifiesto, schema_path=SCHEMA_PATH) == manifiesto


def test_verificar_manifiesto_acepta_banco_crlf_con_hash_lf(tmp_path: Path) -> None:
    registros = sorted(
        [_leer_fixture(TC), _leer_fixture(RAG)],
        key=lambda registro: registro["id"],
    )
    banco_lf = _escribir_jsonl(tmp_path / "lf.jsonl", registros, crlf=False)
    banco_crlf = _escribir_jsonl(tmp_path / "crlf.jsonl", registros, crlf=True)
    manifiesto = generar_manifiesto(banco_lf, SCHEMA_PATH, "2026-12-21", commit="abc1234")
    ruta_manifiesto = _escribir_json(tmp_path / "manifiesto.json", manifiesto)

    assert verificar_manifiesto(banco_crlf, ruta_manifiesto) == manifiesto


def test_verify_detecta_un_byte_alterado_en_el_banco(tmp_path: Path) -> None:
    banco, _schema, manifiesto = _manifiesto_base(tmp_path)
    ruta_manifiesto = _escribir_json(tmp_path / "manifiesto.json", manifiesto)

    contenido = banco.read_bytes()
    assert b"Madrid" in contenido
    banco.write_bytes(contenido.replace(b"Madrid", b"Madrix", 1))

    with pytest.raises(DatasetError, match="sha256_banco"):
        verificar_manifiesto(banco, ruta_manifiesto)


def test_verify_detecta_un_byte_alterado_en_el_schema(tmp_path: Path) -> None:
    banco = _banco(tmp_path, [TC, RAG])
    schema_copia = tmp_path / "task.v1.schema.json"
    schema_copia.write_bytes(SCHEMA_PATH.read_bytes())
    manifiesto = generar_manifiesto(banco, schema_copia, "2026-12-21", commit="abc1234")
    ruta_manifiesto = _escribir_json(tmp_path / "manifiesto.json", manifiesto)

    contenido = schema_copia.read_bytes()
    schema_copia.write_bytes(contenido.replace(b"Tarea Eval-lab ES v1", b"Tarea Eval-lab ES v2", 1))

    with pytest.raises(DatasetError, match="sha256_schema"):
        verificar_manifiesto(banco, ruta_manifiesto, schema_path=schema_copia)


def test_verify_detecta_recuentos_y_composicion_alterados_en_manifiesto(tmp_path: Path) -> None:
    banco, _schema, manifiesto = _manifiesto_base(tmp_path)

    cambiado = copy.deepcopy(manifiesto)
    cambiado["n_tareas"] = 4
    ruta = _escribir_json(tmp_path / "m1.json", cambiado)
    with pytest.raises(DatasetError, match="n_tareas"):
        verificar_manifiesto(banco, ruta)

    cambiado = copy.deepcopy(manifiesto)
    cambiado["composicion"]["por_categoria"]["memoria"] = 9
    ruta = _escribir_json(tmp_path / "m2.json", cambiado)
    with pytest.raises(DatasetError, match="composicion"):
        verificar_manifiesto(banco, ruta)


def test_verify_detecta_manifiesto_mal_formado(tmp_path: Path) -> None:
    banco, _schema, manifiesto = _manifiesto_base(tmp_path)

    for campo in [
        "schema_version",
        "fecha_congelamiento",
        "commit",
        "sha256_banco",
        "sha256_schema",
        "categorias_opcionales",
    ]:
        incompleto = copy.deepcopy(manifiesto)
        incompleto.pop(campo)
        ruta = _escribir_json(tmp_path / f"sin-{campo}.json", incompleto)
        with pytest.raises(DatasetError, match="Manifiesto"):
            verificar_manifiesto(banco, ruta)

    extra = copy.deepcopy(manifiesto)
    extra["campo_extra"] = 1
    ruta = _escribir_json(tmp_path / "extra.json", extra)
    with pytest.raises(DatasetError, match="Manifiesto"):
        verificar_manifiesto(banco, ruta)

    fecha_mala = copy.deepcopy(manifiesto)
    fecha_mala["fecha_congelamiento"] = "21-12-2026"
    ruta = _escribir_json(tmp_path / "fecha.json", fecha_mala)
    with pytest.raises(DatasetError, match="fecha_congelamiento"):
        verificar_manifiesto(banco, ruta)

    normalizacion_mala = copy.deepcopy(manifiesto)
    normalizacion_mala["normalizacion"] = "UTF-8"
    ruta = _escribir_json(tmp_path / "norm.json", normalizacion_mala)
    with pytest.raises(DatasetError, match="normalizacion"):
        verificar_manifiesto(banco, ruta)

    ruta_json_malo = tmp_path / "roto.json"
    ruta_json_malo.write_text("{no es json", encoding="utf-8")
    with pytest.raises(DatasetError, match="Manifiesto"):
        verificar_manifiesto(banco, ruta_json_malo)

    with pytest.raises(DatasetError, match="Manifiesto"):
        verificar_manifiesto(banco, tmp_path / "no-existe.json")


def test_verify_detecta_banco_que_dejo_de_ser_valido_aunque_coincida_hash(tmp_path: Path) -> None:
    banco = _banco(tmp_path, [TC])
    manifiesto = generar_manifiesto(banco, SCHEMA_PATH, "2026-12-21", commit="abc1234")
    # Reemplazamos el banco por otro con hash actualizado pero con una Tarea inválida.
    invalida = _leer_fixture(TC)
    invalida["categoria"] = "rag_insuficiencia"
    _escribir_jsonl(banco, [invalida])
    manifiesto["sha256_banco"] = canonical_file_sha256(banco)
    ruta_manifiesto = _escribir_json(tmp_path / "manifiesto.json", manifiesto)

    with pytest.raises(DatasetError):
        verificar_manifiesto(banco, ruta_manifiesto)
