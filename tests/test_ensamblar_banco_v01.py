"""Tests del ensamblador del Banco v0.1 (`scripts/ensamblar_banco_v01.py`)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from eval_lab_es.dataset import composicion, load_tasks, verificar_manifiesto
from eval_lab_es.schemas import RagInsuficienciaTarea, parse_task

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "ensamblar_banco_v01.py"
SCHEMA = REPO_ROOT / "datasets" / "schema" / "task.v1.schema.json"
TAREAS_DIR = REPO_ROOT / "datasets" / "v0.1" / "tareas"
BANCO_V01 = REPO_ROOT / "datasets" / "v0.1" / "banco.jsonl"
MANIFIESTO_V01 = REPO_ROOT / "datasets" / "v0.1" / "manifiesto.json"
FIXTURES_TAREAS = REPO_ROOT / "tests" / "fixtures" / "tareas"

FUENTES = (
    "tool_calling",
    "rag_insuficiencia",
    "memoria",
    "salida_estructurada",
    "seguridad",
    "rag_sin",
    "vox",
)

FIXTURE_POR_FUENTE = {
    "tool_calling": "tc-ejemplo-01.json",
    "rag_insuficiencia": "rag-ejemplo-01.json",
    "memoria": "mem-ejemplo-01.json",
    "salida_estructurada": "json-ejemplo-01.json",
    "seguridad": "seg-ejemplo-01.json",
    "rag_sin": "rs-rag-v3-ejemplo-01.json",
    "vox": "vx-mem-ejemplo-01.json",
}


def _cargar_modulo() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ensamblar_banco_v01_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _leer_fixture(nombre: str) -> dict[str, Any]:
    datos = json.loads((FIXTURES_TAREAS / nombre).read_text(encoding="utf-8"))
    assert isinstance(datos, dict)
    return datos


def _escribir_jsonl(ruta: Path, registros: list[dict[str, Any]]) -> None:
    ruta.write_text(
        "".join(json.dumps(registro, ensure_ascii=False) + "\n" for registro in registros),
        encoding="utf-8",
        newline="\n",
    )


def _copiar_fuentes_reales(tmp_path: Path, *, invertir: tuple[str, ...] = ()) -> Path:
    """Copia los siete JSONL reales a tmp_path (opcionalmente con líneas invertidas)."""
    directorio = tmp_path / "tareas"
    directorio.mkdir(parents=True, exist_ok=True)
    for fuente in FUENTES:
        lineas = (TAREAS_DIR / f"{fuente}.jsonl").read_text(encoding="utf-8").splitlines()
        if fuente in invertir:
            lineas = list(reversed(lineas))
        (directorio / f"{fuente}.jsonl").write_text("\n".join(lineas) + "\n", encoding="utf-8", newline="\n")
    return directorio


def _crear_tareas_minimas(tmp_path: Path) -> Path:
    """Un JSONL por fuente con una Tarea de fixture válida (para errores previos a composición)."""
    directorio = tmp_path / "tareas"
    directorio.mkdir(parents=True, exist_ok=True)
    for fuente in FUENTES:
        _escribir_jsonl(directorio / f"{fuente}.jsonl", [_leer_fixture(FIXTURE_POR_FUENTE[fuente])])
    return directorio


def test_ensamblar_escribe_banco_ordenado_y_manifiesto_verificable(tmp_path: Path) -> None:
    modulo = _cargar_modulo()
    tareas_dir = _copiar_fuentes_reales(tmp_path, invertir=("rag_sin", "vox"))
    banco = tmp_path / "salida" / "banco.jsonl"
    manifiesto_path = tmp_path / "salida" / "manifiesto.json"

    manifiesto = modulo.ensamblar(  # type: ignore[attr-defined]
        tareas_dir=tareas_dir,
        banco_path=banco,
        manifiesto_path=manifiesto_path,
        schema_path=SCHEMA,
        fecha="2026-12-21",
        commit="abc1234",
    )
    bytes_banco = banco.read_bytes()
    bytes_manifiesto = manifiesto_path.read_bytes()

    # Repetir produce exactamente los mismos bytes.
    manifiesto2 = modulo.ensamblar(  # type: ignore[attr-defined]
        tareas_dir=tareas_dir,
        banco_path=banco,
        manifiesto_path=manifiesto_path,
        schema_path=SCHEMA,
        fecha="2026-12-21",
        commit="abc1234",
    )
    assert manifiesto2 == manifiesto
    assert banco.read_bytes() == bytes_banco
    assert manifiesto_path.read_bytes() == bytes_manifiesto

    tareas = load_tasks(banco, schema=SCHEMA)
    ids = [tarea.id for tarea in tareas]
    assert ids == sorted(ids)
    assert len(ids) == len(set(ids)) == 112
    assert manifiesto["n_tareas"] == 112
    assert manifiesto["fecha_congelamiento"] == "2026-12-21"
    assert manifiesto["commit"] == "abc1234"
    assert manifiesto["composicion"] == composicion(tareas)
    assert manifiesto["categorias_opcionales"] == ["seguridad"]
    assert verificar_manifiesto(banco, manifiesto_path, schema_path=SCHEMA) == manifiesto

    nota = manifiesto["nota"]
    for fragmento in (
        "60 nuevas + 45 rag_sin + 7 vox = 112 Tareas",
        "rango 100–150",
        "seguridad básica incluida y opcional",
        "Vox reutilizado con confirmación P2 y licencia MIT",
        "confirmación P1",
        "sin holdout v4",
        "25 respondibles v2 + 20 insuficiencias v3",
        "2 tool calling + 5 memoria",
        "Categorías opcionales: seguridad",
    ):
        assert fragmento in nota, f"la nota del manifiesto no menciona {fragmento!r}"


def test_ensamblar_rechaza_id_duplicado_entre_archivos_sin_escribir(tmp_path: Path) -> None:
    modulo = _cargar_modulo()
    tareas_dir = _crear_tareas_minimas(tmp_path)
    tc = _leer_fixture(FIXTURE_POR_FUENTE["tool_calling"])
    _escribir_jsonl(tareas_dir / "vox.jsonl", [tc])
    banco = tmp_path / "banco.jsonl"
    manifiesto = tmp_path / "manifiesto.json"

    with pytest.raises(modulo.ErrorEnsamblado, match="duplicado") as excinfo:  # type: ignore[attr-defined]
        modulo.ensamblar(  # type: ignore[attr-defined]
            tareas_dir=tareas_dir,
            banco_path=banco,
            manifiesto_path=manifiesto,
            schema_path=SCHEMA,
            fecha="2026-12-21",
            commit="abc1234",
        )
    assert "tc-ejemplo-01" in str(excinfo.value)
    assert not banco.exists()
    assert not manifiesto.exists()


def test_ensamblar_rechaza_archivo_faltante_tarea_invalida_y_fuera_de_rango(tmp_path: Path) -> None:
    modulo = _cargar_modulo()
    banco = tmp_path / "banco.jsonl"
    manifiesto = tmp_path / "manifiesto.json"

    completa = _copiar_fuentes_reales(tmp_path / "sin_fuente")
    (completa / "vox.jsonl").unlink()
    with pytest.raises(modulo.ErrorEnsamblado, match="vox"):  # type: ignore[attr-defined]
        modulo.ensamblar(  # type: ignore[attr-defined]
            tareas_dir=completa,
            banco_path=banco,
            manifiesto_path=manifiesto,
            schema_path=SCHEMA,
            fecha="2026-12-21",
            commit="abc1234",
        )

    invalida = _copiar_fuentes_reales(tmp_path / "invalida")
    _escribir_jsonl(invalida / "memoria.jsonl", [{"schema_version": 1, "id": "mem-rota"}])
    with pytest.raises(modulo.ErrorEnsamblado, match="memoria.jsonl"):  # type: ignore[attr-defined]
        modulo.ensamblar(  # type: ignore[attr-defined]
            tareas_dir=invalida,
            banco_path=banco,
            manifiesto_path=manifiesto,
            schema_path=SCHEMA,
            fecha="2026-12-21",
            commit="abc1234",
        )

    pequena = _crear_tareas_minimas(tmp_path / "pequena")
    with pytest.raises(modulo.ErrorEnsamblado, match="entre 100 y 150") as excinfo:  # type: ignore[attr-defined]
        modulo.ensamblar(  # type: ignore[attr-defined]
            tareas_dir=pequena,
            banco_path=banco,
            manifiesto_path=manifiesto,
            schema_path=SCHEMA,
            fecha="2026-12-21",
            commit="abc1234",
        )
    assert "7" in str(excinfo.value)
    assert not banco.exists()
    assert not manifiesto.exists()


def test_ensamblar_rechaza_composicion_objetivo_incumplida_sin_escribir(tmp_path: Path) -> None:
    modulo = _cargar_modulo()
    banco = tmp_path / "banco.jsonl"
    manifiesto = tmp_path / "manifiesto.json"

    # Total 111 (dentro del rango 100–150) pero distinto del objetivo 112.
    sin_vox = _copiar_fuentes_reales(tmp_path / "sin_vox")
    lineas_vox = (sin_vox / "vox.jsonl").read_text(encoding="utf-8").splitlines()
    (sin_vox / "vox.jsonl").write_text("\n".join(lineas_vox[:-1]) + "\n", encoding="utf-8", newline="\n")
    with pytest.raises(modulo.ErrorEnsamblado, match="composición objetivo") as excinfo:  # type: ignore[attr-defined]
        modulo.ensamblar(  # type: ignore[attr-defined]
            tareas_dir=sin_vox,
            banco_path=banco,
            manifiesto_path=manifiesto,
            schema_path=SCHEMA,
            fecha="2026-12-21",
            commit="abc1234",
        )
    assert "total=111" in str(excinfo.value)
    assert "112" in str(excinfo.value)
    assert not banco.exists()
    assert not manifiesto.exists()

    # 7 Tareas Vox pero 3 de tool calling y 4 de memoria: total 112 pero split inválido.
    reales = [tarea for fuente in FUENTES for tarea in load_tasks(TAREAS_DIR / f"{fuente}.jsonl", schema=SCHEMA)]
    vox_mem = [tarea for tarea in reales if tarea.origen == "vox" and tarea.categoria == "memoria"]
    vox_tc = [tarea for tarea in reales if tarea.origen == "vox" and tarea.categoria == "tool_calling"]
    assert len(vox_tc) == 2 and len(vox_mem) == 5
    tareas_sin_una_mem = [
        tarea
        for tarea in reales
        if not (tarea.origen == "vox" and tarea.categoria == "memoria" and tarea.id == vox_mem[0].id)
    ]
    clon = vox_tc[0].model_dump(mode="json")
    clon["id"] = "vx-tc-99"
    tareas_split_malo = [*tareas_sin_una_mem, parse_task(clon)]
    assert len(tareas_split_malo) == 112
    with pytest.raises(modulo.ErrorEnsamblado, match="vox tool_calling=3, memoria=4") as excinfo2:  # type: ignore[attr-defined]
        modulo.validar_composicion_objetivo(tareas_split_malo)  # type: ignore[attr-defined]
    assert "composición objetivo" in str(excinfo2.value)


def test_script_ensamblar_main_verifica_offline_con_dataset_verify(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    modulo = _cargar_modulo()
    tareas_dir = _copiar_fuentes_reales(tmp_path)
    banco = tmp_path / "banco.jsonl"
    manifiesto = tmp_path / "manifiesto.json"

    codigo = modulo.main(  # type: ignore[attr-defined]
        [
            "--tareas-dir",
            str(tareas_dir),
            "--banco",
            str(banco),
            "--manifiesto",
            str(manifiesto),
            "--schema",
            str(SCHEMA),
            "--fecha",
            "2026-12-21",
            "--commit",
            "abc1234",
        ]
    )
    assert codigo == 0
    salida = capsys.readouterr().out
    assert "112 Tareas" in salida
    assert "Categorías opcionales: seguridad" in salida
    assert "Manifiesto válido" in salida
    assert verificar_manifiesto(banco, manifiesto, schema_path=SCHEMA)["n_tareas"] == 112

    codigo_error = modulo.main(  # type: ignore[attr-defined]
        [
            "--tareas-dir",
            str(tmp_path / "no-existe"),
            "--banco",
            str(tmp_path / "otro.jsonl"),
            "--manifiesto",
            str(tmp_path / "otro_manifiesto.json"),
        ]
    )
    assert codigo_error == 1
    assert "error:" in capsys.readouterr().err


# --- Banco v0.1 versionado --------------------------------------------------


def test_banco_v01_versionado_verifica_manifiesto_y_reune_las_siete_fuentes() -> None:
    assert BANCO_V01.is_file()
    assert MANIFIESTO_V01.is_file()

    manifiesto = json.loads(MANIFIESTO_V01.read_text(encoding="utf-8"))
    assert verificar_manifiesto(BANCO_V01, MANIFIESTO_V01, schema_path=SCHEMA) == manifiesto
    assert manifiesto["fecha_congelamiento"] == "2026-12-21"
    assert manifiesto["commit"] and isinstance(manifiesto["commit"], str)
    assert manifiesto["schema_version"] == 1
    assert manifiesto["n_tareas"] == 112
    assert manifiesto["categorias_opcionales"] == ["seguridad"]

    banco = load_tasks(BANCO_V01, schema=SCHEMA)
    ids = [tarea.id for tarea in banco]
    assert ids == sorted(ids)
    assert len(ids) == len(set(ids)) == manifiesto["n_tareas"]
    lineas = BANCO_V01.read_text(encoding="utf-8").splitlines()
    assert len(lineas) == len(banco)
    assert composicion(banco) == manifiesto["composicion"]

    ids_fuentes: list[str] = []
    for fuente in FUENTES:
        tareas_fuente = load_tasks(TAREAS_DIR / f"{fuente}.jsonl", schema=SCHEMA)
        assert tareas_fuente, f"{fuente}.jsonl no puede estar vacío"
        ids_fuentes.extend(tarea.id for tarea in tareas_fuente)
    assert sorted(ids_fuentes) == ids

    nota = manifiesto["nota"]
    for fragmento in (
        "60 nuevas + 45 rag_sin + 7 vox = 112 Tareas",
        "seguridad básica incluida y opcional",
        "Vox reutilizado con confirmación P2 y licencia MIT",
        "confirmación P1",
        "sin holdout v4",
        "25 respondibles v2 + 20 insuficiencias v3",
        "2 tool calling + 5 memoria",
        "Categorías opcionales: seguridad",
    ):
        assert fragmento in nota, f"la nota del manifiesto no menciona {fragmento!r}"


def test_composicion_v01_coherente_con_fuentes_y_rango_100_150() -> None:
    banco = load_tasks(BANCO_V01, schema=SCHEMA)
    fuentes = {fuente: load_tasks(TAREAS_DIR / f"{fuente}.jsonl", schema=SCHEMA) for fuente in FUENTES}

    total = len(banco)
    assert 100 <= total <= 150

    nuevas = [tarea for tarea in banco if tarea.origen == "nueva"]
    rag_sin = [tarea for tarea in banco if tarea.origen == "rag_sin"]
    vox = [tarea for tarea in banco if tarea.origen == "vox"]
    assert len(nuevas) == 60
    por_categoria_nuevas: dict[str, int] = {}
    for tarea in nuevas:
        por_categoria_nuevas[tarea.categoria] = por_categoria_nuevas.get(tarea.categoria, 0) + 1
    assert por_categoria_nuevas == {
        "tool_calling": 20,
        "rag_insuficiencia": 10,
        "memoria": 15,
        "salida_estructurada": 10,
        "seguridad": 5,
    }
    assert len(vox) == 7
    vox_tc = sum(1 for tarea in vox if tarea.categoria == "tool_calling")
    vox_mem = sum(1 for tarea in vox if tarea.categoria == "memoria")
    assert (vox_tc, vox_mem) == (2, 5)
    assert len(rag_sin) == len(fuentes["rag_sin"]) == 45
    assert len(nuevas) + len(rag_sin) + len(vox) == total
    rag_sin_resp = sum(
        1 for tarea in rag_sin if isinstance(tarea, RagInsuficienciaTarea) and tarea.verificador.esperado == "responder"
    )
    rag_sin_abs = sum(
        1
        for tarea in rag_sin
        if isinstance(tarea, RagInsuficienciaTarea) and tarea.verificador.esperado == "abstenerse"
    )
    assert (rag_sin_resp, rag_sin_abs) == (25, 20)
    assert len(fuentes["rag_sin"]) == len(rag_sin)
    ids_fuentes = sorted(tarea.id for lista in fuentes.values() for tarea in lista)
    assert [tarea.id for tarea in banco] == ids_fuentes


def test_composicion_objetivo_v01_112() -> None:
    """Objetivo v0.1: 60 nuevas + 45 rag_sin (25 respondibles + 20 insuficiencias) + 7 vox = 112."""
    banco = load_tasks(BANCO_V01, schema=SCHEMA)
    assert len(banco) == 112
    composicion_real = composicion(banco)
    assert composicion_real["por_origen"] == {"nueva": 60, "rag_sin": 45, "vox": 7}
    assert composicion_real["por_categoria"] == {
        "tool_calling": 22,
        "rag_insuficiencia": 55,
        "memoria": 20,
        "salida_estructurada": 10,
        "seguridad": 5,
    }
    rag_sin = [tarea for tarea in banco if tarea.origen == "rag_sin"]
    respondibles = [
        tarea
        for tarea in rag_sin
        if isinstance(tarea, RagInsuficienciaTarea) and tarea.verificador.esperado == "responder"
    ]
    insuficientes = [
        tarea
        for tarea in rag_sin
        if isinstance(tarea, RagInsuficienciaTarea) and tarea.verificador.esperado == "abstenerse"
    ]
    assert len(respondibles) == 25
    assert len(insuficientes) == 20
    vox = [tarea for tarea in banco if tarea.origen == "vox"]
    assert sum(1 for tarea in vox if tarea.categoria == "tool_calling") == 2
    assert sum(1 for tarea in vox if tarea.categoria == "memoria") == 5
    manifiesto = json.loads(MANIFIESTO_V01.read_text(encoding="utf-8"))
    assert manifiesto["n_tareas"] == 112
    assert manifiesto["categorias_opcionales"] == ["seguridad"]
    assert "seguridad básica incluida y opcional" in manifiesto["nota"]
