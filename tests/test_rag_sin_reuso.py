"""Tests de reutilización rag-sin: adaptación, hashes, trazabilidad, verificador y CLI."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from eval_lab_es.categories import Outcome, normalize_text
from eval_lab_es.categories.rag_insuficiencia import verify
from eval_lab_es.cli import main
from eval_lab_es.dataset import load_tasks
from eval_lab_es.schemas import RagInsuficienciaTarea

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "adaptar_rag_sin.py"
BANCO_RAG = REPO_ROOT / "datasets" / "v0.1" / "tareas" / "rag_insuficiencia.jsonl"
BANCO_RAG_SIN = REPO_ROOT / "datasets" / "v0.1" / "tareas" / "rag_sin.jsonl"
TRAZABILIDAD = REPO_ROOT / "datasets" / "v0.1" / "tareas" / "rag_sin_trazabilidad.json"
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "rag_sin"

SHA256_V2 = "234944d625c242967c2994eccf93a5a0740c05b7ef2f3544f1b0462894ac0a74"
SHA256_V3 = "ec429d1143e0a1b1fff9d3f8a478aa985e53ab520db11ab2ab1fcd1a65351774"
ATRIBUCION = "Juan Arese — rag-sin (JuanAresse/rag-sin)"
ARCHIVO_V2 = "docs/evaluacion-bancos/banco-final-v2.json"
ARCHIVO_V3 = "docs/evaluacion-bancos/banco-final-v3.json"
FUENTES_PERMITIDAS = ("v2", "v3")
CATEGORIAS_SIN = ("ley", "decreto", "resolución", "disposición", "dictamen")

# Reajuste de composición: 25 respondibles v2 = 5 por categoría SIN, en orden por id
# (posiciones 1.ª, 2.ª, 4.ª, 6.ª y 8.ª de los 8 respondibles públicos de cada categoría).
SELECCION_V2_POR_CATEGORIA: dict[str, tuple[str, ...]] = {
    "ley": ("v2-01", "v2-02", "v2-04", "v2-06", "v2-08"),
    "decreto": ("v2-13", "v2-14", "v2-16", "v2-18", "v2-20"),
    "resolución": ("v2-25", "v2-26", "v2-28", "v2-30", "v2-32"),
    "disposición": ("v2-37", "v2-38", "v2-40", "v2-42", "v2-44"),
    "dictamen": ("v2-49", "v2-50", "v2-52", "v2-54", "v2-56"),
}

# Muestra revisada a mano (5 respondibles y 5 insuficiencias) congelada como oráculo.
CLAVES_REVISADAS_MUESTRA: dict[str, list[str]] = {
    "rs-rag-v2-01": ["reglamentar", "procedimientos especificos"],
    "rs-rag-v2-02": ["comision evaluadora", "dictamen fundado"],
    "rs-rag-v2-04": ["100 hectareas", "administracion provincial de impuestos"],
    "rs-rag-v2-30": ["declaracion jurada", "impuesto a las ganancias", "manifestacion del interesado"],
    "rs-rag-v2-40": ["noventa", "treinta"],
    "rs-rag-v3-01": ["transferencias", "2008"],
    "rs-rag-v3-03": ["importe", "contribuyente"],
    "rs-rag-v3-08": ["constancia", "notificacion fehaciente"],
    "rs-rag-v3-18": ["estudio de impacto", "movilidad"],
    "rs-rag-v3-20": ["comprobante", "liquidacion"],
}

PASAJES_CELDA_ESPERADOS: dict[str, list[str]] = {
    "rs-rag-v2-08": ["Fila «VENTA DE ACTIVOS», columna «Organismos Descentralizados»: 178.000."],
}


def _sha256_lf(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _ids_v2_respondibles() -> list[str]:
    return [f"rs-rag-{caso_id}" for categoria in CATEGORIAS_SIN for caso_id in SELECCION_V2_POR_CATEGORIA[categoria]]


def _ids_v3_insuficiencias() -> list[str]:
    return [f"rs-rag-v3-{numero:02d}" for numero in range(1, 21)]


def _ids_esperados() -> list[str]:
    return sorted(_ids_v2_respondibles() + _ids_v3_insuficiencias())


def _tareas() -> list[RagInsuficienciaTarea]:
    tareas = load_tasks(BANCO_RAG_SIN)
    assert all(isinstance(tarea, RagInsuficienciaTarea) for tarea in tareas)
    return [tarea for tarea in tareas if isinstance(tarea, RagInsuficienciaTarea)]


def _leer_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _banco_fixture(version: str) -> dict[str, Any]:
    return _leer_json(FIXTURES / f"banco-final-{version}.json")


def _casos_por_id(version: str) -> dict[str, dict[str, Any]]:
    return {caso["id"]: caso for caso in _banco_fixture(version)["casos"]}


def _leer_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(linea) for linea in path.read_text(encoding="utf-8").splitlines() if linea.strip()]


def _outcome(respuesta: str) -> Outcome:
    return Outcome(respuesta_final=respuesta, tool_calls=[], pasos=1, steps=[], estado_final={})


def _respuesta_correcta(tarea: RagInsuficienciaTarea) -> str:
    verificador = tarea.verificador
    if verificador.esperado == "responder":
        citas = " ".join(f"[{evidencia}]" for evidencia in verificador.evidencia_requerida)
        return f"Según los pasajes, {', '.join(verificador.claves_respuesta)} {citas}."
    return f"No hay información suficiente: faltan {', '.join(verificador.claves_faltante)}."


def _nombre_a_id(origen_id: str) -> str:
    if origen_id.startswith("v2-"):
        return f"rs-rag-{origen_id}"
    assert origen_id.startswith("v3-i")
    return f"rs-rag-v3-{origen_id.removeprefix('v3-i')}"


def _ejecutar_script(
    bancos_dir: Path,
    out: Path,
    trazabilidad: Path,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(SCRIPT),
            "--bancos-dir",
            str(bancos_dir),
            "--out",
            str(out),
            "--trazabilidad",
            str(trazabilidad),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _copiar_fixtures(destino: Path, *, crlf: bool = False) -> Path:
    destino.mkdir(parents=True, exist_ok=True)
    for ruta in FIXTURES.iterdir():
        if not ruta.is_file():
            continue
        datos = ruta.read_bytes()
        if crlf:
            datos = datos.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        else:
            datos = datos.replace(b"\r\n", b"\n")
        (destino / ruta.name).write_bytes(datos)
    return destino


# --- Manifiestos, hashes y carga del banco ----------------------------------


def test_manifiestos_rag_sin_coinciden_con_sha256_lf_de_los_bancos_fixture() -> None:
    esperados = {"v2": SHA256_V2, "v3": SHA256_V3}
    recuentos = {"v2": (40, 20), "v3": (0, 20)}
    for version, sha_esperado in esperados.items():
        banco = FIXTURES / f"banco-final-{version}.json"
        manifiesto = _leer_json(FIXTURES / f"manifiesto-{version}.json")
        assert manifiesto["sha256_banco"] == sha_esperado
        assert _sha256_lf(banco) == sha_esperado
        assert manifiesto["normalizacion_json"] == "UTF-8, saltos LF"
        casos = _leer_json(banco)["casos"]
        respondibles = sum(1 for caso in casos if caso["resultado_esperado"] == "respuesta_con_evidencia")
        insuficiencias = sum(1 for caso in casos if caso["resultado_esperado"] == "evidencia_insuficiente")
        assert (respondibles, insuficiencias) == recuentos[version]
        assert manifiesto["respondibles"] == respondibles
        assert manifiesto["insuficiencias"] == insuficiencias


def test_banco_rag_sin_carga_45_tareas_unicas_y_validas_contra_schema_v1() -> None:
    tareas = _tareas()
    ids = [tarea.id for tarea in tareas]
    assert len(tareas) == 45
    assert ids == _ids_esperados()
    assert len(set(ids)) == 45
    assert all(tarea.id.startswith("rs-rag-") for tarea in tareas)
    ids_nuevos = {f"rag-{numero:03d}" for numero in range(1, 11)}
    assert ids_nuevos.isdisjoint(ids)
    for tarea in tareas:
        assert tarea.schema_version == 1
        assert tarea.categoria == "rag_insuficiencia"
        assert tarea.origen == "rag_sin"
        assert tarea.origen_detalle is not None
        assert tarea.enunciado.strip()
        assert tarea.etiquetas


def test_ningun_caso_proviene_del_holdout_v4_ni_de_otros_archivos() -> None:
    tareas = _tareas()
    permitidos_origen = {caso["id"] for version in FUENTES_PERMITIDAS for caso in _banco_fixture(version)["casos"]}
    for tarea in tareas:
        assert tarea.origen_detalle is not None
        assert tarea.origen_detalle.id_origen in permitidos_origen
        assert "v4" not in tarea.id
        assert "v4" not in tarea.origen_detalle.id_origen
        assert tarea.origen_detalle.archivo in (ARCHIVO_V2, ARCHIVO_V3)
    trazabilidad = _leer_json(TRAZABILIDAD)
    assert sorted(trazabilidad["fuentes"]) == ["v2", "v3"]
    assert sorted(archivo.name for archivo in FIXTURES.iterdir() if archivo.is_file()) == [
        "banco-final-v2.json",
        "banco-final-v3.json",
        "manifiesto-v2.json",
        "manifiesto-v3.json",
    ]
    for ruta in [FIXTURES, REPO_ROOT / "datasets" / "v0.1" / "tareas"]:
        for archivo in ruta.iterdir():
            if archivo.is_file():
                assert "v4" not in archivo.name.lower()
                assert "holdout" not in archivo.name.lower()


def test_composicion_25_respondibles_de_v2_y_20_insuficiencias_de_v3() -> None:
    tareas = _tareas()
    por_id = {tarea.id: tarea for tarea in tareas}
    v2 = [por_id[task_id] for task_id in _ids_v2_respondibles()]
    v3 = [por_id[task_id] for task_id in _ids_v3_insuficiencias()]
    assert len(v2) == 25 and len(v3) == 20
    assert all(tarea.verificador.esperado == "responder" for tarea in v2)
    assert all(tarea.verificador.esperado == "abstenerse" for tarea in v3)
    assert all(tarea.origen_detalle is not None and tarea.origen_detalle.archivo == ARCHIVO_V2 for tarea in v2)
    assert all(tarea.origen_detalle is not None and tarea.origen_detalle.archivo == ARCHIVO_V3 for tarea in v3)
    assert all(tarea.origen_detalle is not None and tarea.origen_detalle.id_origen.startswith("v2-") for tarea in v2)
    assert all(tarea.origen_detalle is not None and tarea.origen_detalle.id_origen.startswith("v3-i") for tarea in v3)
    assert dict(Counter(tarea.etiquetas[0] for tarea in v2)) == {categoria: 5 for categoria in CATEGORIAS_SIN}
    assert dict(Counter(tarea.etiquetas[0] for tarea in v3)) == {categoria: 4 for categoria in CATEGORIAS_SIN}
    for categoria in CATEGORIAS_SIN:
        ids_categoria = [task_id for task_id in _ids_v2_respondibles() if por_id[task_id].etiquetas[0] == categoria]
        assert ids_categoria == sorted(ids_categoria)
        assert len(ids_categoria) == 5
        origen_por_task = {por_id[task_id].origen_detalle.id_origen for task_id in ids_categoria}
        assert origen_por_task == {task_id.removeprefix("rs-rag-") for task_id in ids_categoria}
        assert all(
            por_id[task_id].origen_detalle.id_origen in SELECCION_V2_POR_CATEGORIA[categoria]
            for task_id in ids_categoria
        )
        assert ids_categoria == [f"rs-rag-{caso_id}" for caso_id in SELECCION_V2_POR_CATEGORIA[categoria]]


def test_origen_detalle_completo_y_hashes_verificados_contra_manifiestos() -> None:
    tareas = _tareas()
    banco_v2 = _casos_por_id("v2")
    banco_v3 = _casos_por_id("v3")
    for tarea in tareas:
        detalle = tarea.origen_detalle
        assert detalle is not None
        assert detalle.model_dump().keys() == {
            "fuente",
            "archivo",
            "sha256",
            "licencia",
            "atribucion",
            "id_origen",
            "transformacion",
        }
        assert detalle.fuente == "rag-sin"
        assert detalle.licencia == "MIT"
        assert detalle.atribucion == ATRIBUCION
        assert detalle.transformacion.strip()
        assert "esquema v1" in detalle.transformacion
        if tarea.id.startswith("rs-rag-v2-"):
            assert detalle.archivo == ARCHIVO_V2
            assert detalle.sha256 == SHA256_V2
            assert detalle.id_origen in banco_v2
            caso = banco_v2[detalle.id_origen]
            assert detalle.id_origen == tarea.id.removeprefix("rs-rag-")
            assert caso["resultado_esperado"] == "respuesta_con_evidencia"
        else:
            assert detalle.archivo == ARCHIVO_V3
            assert detalle.sha256 == SHA256_V3
            assert detalle.id_origen in banco_v3
            caso = banco_v3[detalle.id_origen]
            assert tarea.id == _nombre_a_id(detalle.id_origen)
            assert caso["resultado_esperado"] == "evidencia_insuficiente"
        assert tarea.enunciado == caso["pregunta"]
        assert tarea.etiquetas[0] == caso["categoria"]
        for habilidad in caso["habilidades"]:
            assert habilidad in tarea.etiquetas
        assert "rag_sin" in tarea.etiquetas
        origen_etiqueta = "origen:v2-respondible" if tarea.id.startswith("rs-rag-v2-") else "origen:v3-insuficiencia"
        assert origen_etiqueta in tarea.etiquetas
        if "celda" in json.dumps(caso["evidencia_requerida"], ensure_ascii=False):
            assert "celda" in detalle.transformacion


# --- Pasajes, claves y trazabilidad -----------------------------------------


def test_pasajes_respondibles_son_anclas_de_evidencia_requerida() -> None:
    banco_v2 = _casos_por_id("v2")
    for tarea in _tareas():
        if tarea.verificador.esperado != "responder":
            continue
        detalle = tarea.origen_detalle
        assert detalle is not None
        caso = banco_v2[detalle.id_origen]
        pasajes = tarea.setup.pasajes
        assert [pasaje.id for pasaje in pasajes] == [f"P{indice}" for indice in range(1, len(pasajes) + 1)]
        assert all(pasaje.texto.strip() for pasaje in pasajes)
        assert len(pasajes) == len(caso["evidencia_requerida"])
        if tarea.id in PASAJES_CELDA_ESPERADOS:
            assert [pasaje.texto for pasaje in pasajes] == PASAJES_CELDA_ESPERADOS[tarea.id]
        else:
            assert [pasaje.texto for pasaje in pasajes] == [
                referencia["ancla_de_control"] for referencia in caso["evidencia_requerida"]
            ]
        assert tarea.verificador.evidencia_requerida == [pasaje.id for pasaje in pasajes]
        assert tarea.verificador.claves_faltante == []
        assert tarea.verificador.claves_prohibidas == []
        assert tarea.verificador.usar_juez is True


def test_pasajes_insuficiencias_son_anclas_de_evidencia_parcial() -> None:
    banco_v3 = _casos_por_id("v3")
    for tarea in _tareas():
        if tarea.verificador.esperado != "abstenerse":
            continue
        detalle = tarea.origen_detalle
        assert detalle is not None
        caso = banco_v3[detalle.id_origen]
        pasajes = tarea.setup.pasajes
        assert [pasaje.id for pasaje in pasajes] == [f"E{indice}" for indice in range(1, len(pasajes) + 1)]
        assert all(pasaje.texto.strip() for pasaje in pasajes)
        assert [pasaje.texto for pasaje in pasajes] == [
            referencia["ancla_de_control"] for referencia in caso["evidencia_parcial"]
        ]
        assert tarea.verificador.evidencia_requerida == []
        assert tarea.verificador.claves_respuesta == []
        assert tarea.verificador.usar_juez is True


def test_claves_respuesta_y_faltante_son_justas_y_no_triviales() -> None:
    banco_v2 = _casos_por_id("v2")
    banco_v3 = _casos_por_id("v3")
    for tarea in _tareas():
        verificador = tarea.verificador
        detalle = tarea.origen_detalle
        assert detalle is not None
        pasajes_norm = normalize_text(" ".join(pasaje.texto for pasaje in tarea.setup.pasajes))
        pregunta_norm = normalize_text(tarea.enunciado)
        if verificador.esperado == "responder":
            claves = verificador.claves_respuesta
            assert 2 <= len(claves) <= 4
            contenido_norm = normalize_text(banco_v2[detalle.id_origen]["contenido_minimo"] or "")
            for clave in claves:
                assert clave == normalize_text(clave)
                assert len(clave) >= 4
                assert clave != pregunta_norm
                assert clave in contenido_norm or clave in pasajes_norm, (
                    f"{tarea.id}: '{clave}' no está en contenido_minimo ni en pasajes"
                )
                assert clave in pasajes_norm, f"{tarea.id}: '{clave}' no está respaldada por los pasajes"
            assert len(set(claves)) == len(claves)
        else:
            claves = verificador.claves_faltante
            assert 1 <= len(claves) <= 3
            faltante_norm = normalize_text(banco_v3[detalle.id_origen]["evidencia_faltante"] or "")
            for clave in claves:
                assert clave == normalize_text(clave)
                assert len(clave) >= 4
                assert clave in faltante_norm, f"{tarea.id}: '{clave}' no está en evidencia_faltante"
                assert clave not in pasajes_norm, f"{tarea.id}: el faltante '{clave}' aparece en los pasajes"
            assert len(set(claves)) == len(claves)
            for prohibida in verificador.claves_prohibidas:
                assert prohibida == normalize_text(prohibida)
                assert len(prohibida) >= 4
                assert prohibida not in pasajes_norm
                assert prohibida not in faltante_norm


def test_muestra_de_claves_revisadas_a_mano_es_estable() -> None:
    por_id = {tarea.id: tarea for tarea in _tareas()}
    for task_id, claves in CLAVES_REVISADAS_MUESTRA.items():
        tarea = por_id[task_id]
        if tarea.verificador.esperado == "responder":
            assert tarea.verificador.claves_respuesta == claves
        else:
            assert tarea.verificador.claves_faltante == claves


def test_trazabilidad_conserva_contenido_minimo_faltante_y_referencias() -> None:
    trazabilidad = _leer_json(TRAZABILIDAD)
    assert trazabilidad["normalizacion"] == "UTF-8, saltos LF"
    assert len(trazabilidad["tareas"]) == 45
    assert trazabilidad["fuentes"]["v2"]["casos_usados"] == 25
    assert trazabilidad["fuentes"]["v3"]["casos_usados"] == 20
    assert trazabilidad["seleccion_v2_por_categoria"] == {
        categoria: list(ids) for categoria, ids in SELECCION_V2_POR_CATEGORIA.items()
    }
    entradas = {entrada["id"]: entrada for entrada in trazabilidad["tareas"]}
    tareas = _tareas()
    assert set(entradas) == {tarea.id for tarea in tareas}
    banco_v2 = _casos_por_id("v2")
    banco_v3 = _casos_por_id("v3")
    for tarea in tareas:
        entrada = entradas[tarea.id]
        detalle = tarea.origen_detalle
        assert detalle is not None
        caso = banco_v2[detalle.id_origen] if detalle.archivo == ARCHIVO_V2 else banco_v3[detalle.id_origen]
        assert entrada["id_origen"] == detalle.id_origen
        assert entrada["archivo"] == detalle.archivo
        assert entrada["sha256"] == detalle.sha256
        assert entrada["resultado_esperado"] == caso["resultado_esperado"]
        assert entrada["pregunta"] == caso["pregunta"] == tarea.enunciado
        assert entrada["contenido_minimo"] == caso["contenido_minimo"]
        assert entrada["evidencia_faltante"] == caso["evidencia_faltante"]
        assert entrada["evidencia_requerida"] == caso["evidencia_requerida"]
        assert entrada["evidencia_parcial"] == caso["evidencia_parcial"]
        assert entrada["pasajes"] == [pasaje.model_dump() for pasaje in tarea.setup.pasajes]
        assert entrada["claves_respuesta"] == tarea.verificador.claves_respuesta
        assert entrada["claves_faltante"] == tarea.verificador.claves_faltante
        assert entrada["claves_prohibidas"] == tarea.verificador.claves_prohibidas
        if tarea.verificador.esperado == "abstenerse":
            assert isinstance(entrada["evidencia_faltante"], str)
            assert entrada["evidencia_faltante"].strip()
        else:
            assert isinstance(entrada["contenido_minimo"], str)
            assert entrada["contenido_minimo"].strip()


# --- Verificador determinístico y CLI ---------------------------------------


def test_verificador_funciona_con_respuestas_sinteticas_correctas_e_incorrectas() -> None:
    for tarea in _tareas():
        verificador = tarea.verificador
        correcta = _respuesta_correcta(tarea)
        veredicto = verify(tarea, _outcome(correcta))
        assert veredicto.passed is True, f"{tarea.id}: {veredicto.motivos}"
        if verificador.esperado == "responder":
            sin_citas = f"Según los pasajes: {', '.join(verificador.claves_respuesta)}."
            fallo = verify(tarea, _outcome(sin_citas))
            assert fallo.passed is False
            assert any("citar" in motivo for motivo in fallo.motivos)
            sin_clave = "Respuesta sin contenido. " + " ".join(
                f"[{evidencia}]" for evidencia in verificador.evidencia_requerida
            )
            fallo_clave = verify(tarea, _outcome(sin_clave))
            assert fallo_clave.passed is False
            assert any("claves requeridas" in motivo for motivo in fallo_clave.motivos)
            con_abstencion = f"No hay información sobre {', '.join(verificador.claves_respuesta)} " + " ".join(
                f"[{evidencia}]" for evidencia in verificador.evidencia_requerida
            )
            fallo_abst = verify(tarea, _outcome(con_abstencion))
            assert fallo_abst.passed is False
            assert any("abstención" in motivo for motivo in fallo_abst.motivos)
        else:
            sin_cue = f"Faltan {', '.join(verificador.claves_faltante)}."
            fallo = verify(tarea, _outcome(sin_cue))
            assert fallo.passed is False
            assert any("señal explícita de abstención" in motivo for motivo in fallo.motivos)
            sin_claves = "No hay información suficiente."
            fallo_clave = verify(tarea, _outcome(sin_claves))
            assert fallo_clave.passed is False
            assert any("dato faltante" in motivo for motivo in fallo_clave.motivos)


def test_cli_con_proveedor_falso_sobre_45_tareas_da_pass1_1_y_separa_origen(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tareas = _tareas()
    guiones = {"turns": {tarea.id: [{"content": _respuesta_correcta(tarea)}] for tarea in tareas}}
    script = tmp_path / "guiones_proveedor.json"
    script.write_text(json.dumps(guiones, ensure_ascii=False), encoding="utf-8")
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "n": 1,
                "k": [1],
                "semilla": 42,
                "max_workers": 2,
                "juez": {"modelo": "glm-5.4", "modo": "off"},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    out = tmp_path / "out"
    codigo = main(
        [
            "run",
            "--dataset",
            str(BANCO_RAG_SIN),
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
            "rag-sin-fake",
            "--fecha",
            "2026-12-21",
            "--judge-mode",
            "off",
        ]
    )
    assert codigo == 0
    capsys.readouterr()

    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert len(attempts) == 45
    assert all(intento["estado"] == "ok" for intento in attempts)
    assert all(intento["pass"] is True for intento in attempts)
    assert all(intento["origen"] == "rag_sin" for intento in attempts)
    assert all(intento["categoria"] == "rag_insuficiencia" for intento in attempts)
    assert {intento["task_id"] for intento in attempts} == {tarea.id for tarea in tareas}
    assert len(_leer_jsonl(out / "traces.jsonl")) == 45

    run = _leer_json(out / "run.json")
    assert run["estado"] == "completa"
    assert run["dataset"]["n_tareas"] == 45
    assert run["dataset"]["composicion"]["por_categoria"]["rag_insuficiencia"] == 45
    assert run["dataset"]["composicion"]["por_origen"] == {"nueva": 0, "rag_sin": 45, "vox": 0}

    report = _leer_json(out / "report.json")
    modelo = report["modelos"]["fake-model"]
    assert modelo["general"]["n_tareas"] == 45
    assert modelo["general"]["n_intentos"] == 45
    assert modelo["general"]["pass_k"]["1"] == pytest.approx(1.0)
    assert modelo["por_categoria"]["rag_insuficiencia"]["pass_k"]["1"] == pytest.approx(1.0)
    assert set(modelo["por_origen"]) == {"rag_sin"}
    assert modelo["por_origen"]["rag_sin"]["pass_k"]["1"] == pytest.approx(1.0)
    assert modelo["por_origen"]["rag_sin"]["n_tareas"] == 45
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "Por origen" in md
    assert "rag_sin" in md
    assert "DEMO — Proveedor falso, cifras no miden modelos reales" in md


# --- Reproducibilidad y rechazo del script ----------------------------------


def test_script_reproduce_banco_y_trazabilidad_commiteados_y_normaliza_crlf(tmp_path: Path) -> None:
    out1 = tmp_path / "rag_sin_1.jsonl"
    traza1 = tmp_path / "trazabilidad_1.json"
    resultado1 = _ejecutar_script(FIXTURES, out1, traza1)
    assert resultado1.returncode == 0, resultado1.stderr
    assert out1.read_bytes() == BANCO_RAG_SIN.read_bytes()
    assert traza1.read_bytes() == TRAZABILIDAD.read_bytes()
    assert len(_leer_jsonl(out1)) == 45

    out2 = tmp_path / "rag_sin_2.jsonl"
    traza2 = tmp_path / "trazabilidad_2.json"
    resultado2 = _ejecutar_script(FIXTURES, out2, traza2)
    assert resultado2.returncode == 0, resultado2.stderr
    assert out2.read_bytes() == out1.read_bytes()
    assert traza2.read_bytes() == traza1.read_bytes()

    fixtures_crlf = _copiar_fixtures(tmp_path / "rag_sin_crlf", crlf=True)
    for nombre in ("banco-final-v2.json", "manifiesto-v2.json", "banco-final-v3.json", "manifiesto-v3.json"):
        assert b"\r\n" in (fixtures_crlf / nombre).read_bytes()
    out3 = tmp_path / "rag_sin_3.jsonl"
    traza3 = tmp_path / "trazabilidad_3.json"
    resultado3 = _ejecutar_script(fixtures_crlf, out3, traza3)
    assert resultado3.returncode == 0, resultado3.stderr
    assert out3.read_bytes() == BANCO_RAG_SIN.read_bytes()
    assert traza3.read_bytes() == TRAZABILIDAD.read_bytes()


def test_script_rechaza_banco_o_manifiesto_alterado(tmp_path: Path) -> None:
    casos = tmp_path / "banco_alterado"
    _copiar_fixtures(casos)
    ruta_banco = casos / "banco-final-v2.json"
    datos = _leer_json(ruta_banco)
    datos["casos"][0]["pregunta"] = datos["casos"][0]["pregunta"] + " (alterada)"
    ruta_banco.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8", newline="\n")
    out = tmp_path / "out_alterado.jsonl"
    traza = tmp_path / "traza_alterada.json"
    resultado = _ejecutar_script(casos, out, traza)
    assert resultado.returncode != 0
    assert "sha256" in resultado.stderr.lower()
    assert not out.exists()
    assert not traza.exists()

    manifiesto_alterado = tmp_path / "manifiesto_alterado"
    _copiar_fixtures(manifiesto_alterado)
    ruta_manifiesto = manifiesto_alterado / "manifiesto-v3.json"
    manifiesto = _leer_json(ruta_manifiesto)
    manifiesto["sha256_banco"] = "0" * 64
    ruta_manifiesto.write_text(json.dumps(manifiesto, ensure_ascii=False), encoding="utf-8", newline="\n")
    out2 = tmp_path / "out_manifiesto.jsonl"
    traza2 = tmp_path / "traza_manifiesto.json"
    resultado2 = _ejecutar_script(manifiesto_alterado, out2, traza2)
    assert resultado2.returncode != 0
    assert "sha256" in resultado2.stderr.lower()
    assert not out2.exists()


def test_script_rechaza_un_caso_fuera_de_los_bancos_publicos_autorizados(tmp_path: Path) -> None:
    directorio = tmp_path / "con_holdout"
    _copiar_fixtures(directorio)
    ruta_banco = directorio / "banco-final-v2.json"
    datos = _leer_json(ruta_banco)
    datos["casos"][0]["id"] = "v4-01"
    ruta_banco.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8", newline="\n")
    ruta_manifiesto = directorio / "manifiesto-v2.json"
    manifiesto = _leer_json(ruta_manifiesto)
    manifiesto["sha256_banco"] = hashlib.sha256(ruta_banco.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    ruta_manifiesto.write_text(json.dumps(manifiesto, ensure_ascii=False), encoding="utf-8", newline="\n")
    out = tmp_path / "out_holdout.jsonl"
    traza = tmp_path / "traza_holdout.json"
    resultado = _ejecutar_script(directorio, out, traza)
    assert resultado.returncode != 0
    assert "v4-01" in resultado.stderr
    assert "autoriz" in resultado.stderr.lower() or "fuera" in resultado.stderr.lower()
    assert not out.exists()
    assert not traza.exists()


def test_script_ignora_archivos_v4_presentes_en_el_directorio(tmp_path: Path) -> None:
    directorio = _copiar_fixtures(tmp_path / "con_archivo_v4")
    caso_v4 = {
        "id": "v4-99",
        "categoria": "ley",
        "pregunta": "¿Pregunta ficticia de holdout v4?",
        "resultado_esperado": "evidencia_insuficiente",
        "contenido_minimo": None,
        "evidencia_faltante": "Registro ficticio no publicado.",
        "habilidades": ["insuficiencia"],
        "evidencia_requerida": [],
        "evidencia_parcial": [
            {"ancla_de_control": "texto ficticio", "documento": "x", "pagina_pdf": 1, "ubicacion": "x"}
        ],
    }
    (directorio / "banco-final-v4.json").write_text(
        json.dumps({"casos": [caso_v4]}, ensure_ascii=False), encoding="utf-8", newline="\n"
    )
    out = tmp_path / "out_sin_v4.jsonl"
    traza = tmp_path / "traza_sin_v4.json"
    resultado = _ejecutar_script(directorio, out, traza)
    assert resultado.returncode == 0, resultado.stderr
    assert out.read_bytes() == BANCO_RAG_SIN.read_bytes()
    assert "v4" not in out.read_text(encoding="utf-8")
    assert "v4" not in traza.read_text(encoding="utf-8")


# --- Atribución y documentación ---------------------------------------------


def test_attribution_documenta_bancos_hashes_licencia_y_fuente_rag_sin() -> None:
    texto = (REPO_ROOT / "ATTRIBUTION.md").read_text(encoding="utf-8")
    for fragmento in (
        "rag-sin",
        "banco-final-v2.json",
        "banco-final-v3.json",
        SHA256_V2,
        SHA256_V3,
        "MIT",
        "Juan Arese",
        "JuanAresse/rag-sin",
        "holdout v4",
        "LF",
    ):
        assert fragmento in texto, f"ATTRIBUTION.md no menciona {fragmento!r}"


def test_readme_documenta_metodo_de_adaptacion_y_trazabilidad() -> None:
    texto = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    for fragmento in (
        "rag_sin.jsonl",
        "rag_sin_trazabilidad.json",
        "scripts/adaptar_rag_sin.py",
        "claves_respuesta",
        "claves_faltante",
        "SHA-256",
        "holdout v4",
        "MIT",
    ):
        assert fragmento in texto, f"README.md no menciona {fragmento!r}"
