"""Tests de reutilización de Vox: contrato de publicación, adaptador, ORIGEN y pendiente P2."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from eval_lab_es.cli import main

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "adaptar_vox.py"
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "vox"
TRACER = FIXTURES / "tracer"
COMPLETO = FIXTURES / "completo"
BANCO_VOX = REPO_ROOT / "datasets" / "v0.1" / "tareas" / "vox.jsonl"
SCHEMA_PATH = REPO_ROOT / "datasets" / "schema" / "task.v1.schema.json"

SHA_TRACER_MANIFIESTO = "b388f798ae18804542b02a710bc71ab219dce884d51c34d48f756bc7c8b8f6e4"
SHA_TRACER_ARCHIVO_LF = "86c80155bfef66ef3d0aac2f19e56adf7b9793adb344b1d5b1fa39545c93806f"
SHA_COMPLETO_TC = "d2f897c74bed5dcd759650b4dd0cf70f6be0c3fd4f475da37d4d308d701f939f"
SHA_COMPLETO_MEM = "10eaa9e1f6d02fe91dcb3b114eef349baebb606ab0ebc8c5914d9e3d957041a7"
ATRIBUCION = "Juan Arese — Vox (JuanAresse/asistente-ia-voz)"

BANCOS_PATH = Path("backend") / "evals" / "bancos"


def _leer_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _leer_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(linea) for linea in path.read_text(encoding="utf-8").splitlines() if linea.strip()]


def _sha256_canonico_banco(banco: dict[str, Any]) -> str:
    sin_manifiesto = {clave: valor for clave, valor in banco.items() if clave != "manifiesto"}
    texto = json.dumps(sin_manifiesto, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def _sha256_lf(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _ejecutar_script(vox_repo: Path, out: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(SCRIPT),
            "--vox-repo",
            str(vox_repo),
            "--out",
            str(out),
            *extra,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _copiar_fixture(nombre: str, tmp_path: Path, *, crlf_json: bool = False) -> Path:
    destino = tmp_path / nombre
    shutil.copytree(FIXTURES / nombre, destino)
    if crlf_json:
        for ruta in destino.rglob("*.json"):
            datos = ruta.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            ruta.write_bytes(datos)
    return destino


def _casos_por_id(banco: str) -> dict[str, dict[str, Any]]:
    datos = _leer_json(COMPLETO / BANCOS_PATH / f"{banco}.json")
    return {caso["id"]: caso for caso in datos["casos"]}


def _turnos_fake_para_tarea(
    tarea: dict[str, Any], fuentes: dict[str, dict[str, dict[str, Any]]]
) -> list[dict[str, Any]]:
    detalle = tarea["origen_detalle"]
    banco = "tool_calling" if tarea["categoria"] == "tool_calling" else "memoria"
    caso = fuentes[banco][detalle["id_origen"]]
    turnos: list[dict[str, Any]] = []

    def agregar_reply(reply: dict[str, Any]) -> None:
        tool_calls = []
        for llamada in reply.get("tool_calls", []):
            argumentos = dict(llamada["arguments"])
            nombre = llamada["name"]
            if nombre == "clima":
                nombre = "consultar_clima"
            if nombre == "recuerdo" and "contenido" in argumentos:
                argumentos["texto"] = argumentos.pop("contenido")
            tool_calls.append({"name": nombre, "arguments": argumentos})
        turnos.append({"content": reply.get("texto") or None, "tool_calls": tool_calls})

    if banco == "tool_calling":
        for reply in caso["guion_fake"]["chat_replies"]:
            agregar_reply(reply)
    else:
        for paso in caso["pasos"]:
            for reply in paso["guion_fake"]["chat_replies"]:
                agregar_reply(reply)
    return turnos


# --- Fixtures: hashes y origen ---------------------------------------------


def test_fixture_tracer_es_copia_lf_con_manifiesto_sha256_de_vox() -> None:
    ruta = TRACER / BANCOS_PATH / "tool_calling.json"
    banco = _leer_json(ruta)
    assert len(banco["casos"]) == 3
    assert banco["manifiesto"]["algoritmo"] == "sha256"
    assert banco["manifiesto"]["n_casos"] == 3
    assert banco["manifiesto"]["sha256"] == SHA_TRACER_MANIFIESTO
    assert _sha256_canonico_banco(banco) == SHA_TRACER_MANIFIESTO
    assert _sha256_lf(ruta) == SHA_TRACER_ARCHIVO_LF
    assert b"\r\n" not in ruta.read_bytes()
    assert (TRACER / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")


def test_fixture_completo_es_sintetico_con_manifiestos_validos() -> None:
    esperados = {"tool_calling": SHA_COMPLETO_TC, "memoria": SHA_COMPLETO_MEM}
    for nombre, sha_esperado in esperados.items():
        ruta = COMPLETO / BANCOS_PATH / f"{nombre}.json"
        banco = _leer_json(ruta)
        assert "FIXTURE SINTÉTICO" in banco["descripcion"]
        assert banco["banco"] == nombre
        assert banco["schema_version"] == 1
        assert len(banco["casos"]) == 20
        assert banco["manifiesto"]["algoritmo"] == "sha256"
        assert banco["manifiesto"]["n_casos"] == 20
        assert banco["manifiesto"]["sha256"] == sha_esperado
        assert _sha256_canonico_banco(banco) == sha_esperado
        assert all(caso["id"].startswith("fx-") for caso in banco["casos"])


# --- Pendiente de P2 --------------------------------------------------------


def test_banco_tracer_insuficiente_informa_pendiente_p2_sin_escribir(tmp_path: Path) -> None:
    out = tmp_path / "vox.jsonl"
    resultado = _ejecutar_script(TRACER, out)
    assert resultado.returncode == 0, resultado.stderr
    salida = resultado.stdout.lower()
    assert "estado: pendiente de p2" in salida
    assert "tracer bullet de 3 casos" in salida
    assert "falta el banco versionado 'memoria'" in salida
    assert "no se escribieron tareas vox" in salida
    assert not out.exists()


def test_banco_completo_sin_memoria_o_sin_confirmacion_p2_queda_pendiente(tmp_path: Path) -> None:
    sin_memoria = _copiar_fixture("completo", tmp_path / "sin_memoria")
    (sin_memoria / BANCOS_PATH / "memoria.json").unlink()
    out = tmp_path / "sin_memoria.jsonl"
    resultado = _ejecutar_script(sin_memoria, out)
    assert resultado.returncode == 0, resultado.stderr
    assert "pendiente de p2" in resultado.stdout.lower()
    assert "falta el banco versionado 'memoria'" in resultado.stdout
    assert not out.exists()

    sin_confirmacion = _copiar_fixture("completo", tmp_path / "sin_confirmacion")
    readme = sin_confirmacion / "backend" / "evals" / "README.md"
    readme.write_text("# README sin confirmación\n", encoding="utf-8", newline="\n")
    out2 = tmp_path / "sin_confirmacion.jsonl"
    resultado2 = _ejecutar_script(sin_confirmacion, out2)
    assert resultado2.returncode == 0, resultado2.stderr
    assert "pendiente de p2" in resultado2.stdout.lower()
    assert "confirmación de p2 no verificada" in resultado2.stdout.lower()
    assert not out2.exists()


# --- Rechazos de integridad y licencia --------------------------------------


def test_hash_alterado_del_banco_o_del_manifiesto_se_rechaza_sin_escribir(tmp_path: Path) -> None:
    alterado = _copiar_fixture("completo", tmp_path / "alterado")
    ruta_caso = alterado / BANCOS_PATH / "tool_calling.json"
    banco = _leer_json(ruta_caso)
    banco["casos"][0]["enunciado"] += " (alterado)"
    ruta_caso.write_text(json.dumps(banco, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    out = tmp_path / "alterado.jsonl"
    resultado = _ejecutar_script(alterado, out)
    assert resultado.returncode == 1
    assert "sha256" in resultado.stderr.lower()
    assert "tool_calling" in resultado.stderr
    assert not out.exists()

    manifiesto_alterado = _copiar_fixture("completo", tmp_path / "manifiesto_alterado")
    ruta_memoria = manifiesto_alterado / BANCOS_PATH / "memoria.json"
    memoria = _leer_json(ruta_memoria)
    memoria["manifiesto"]["sha256"] = "0" * 64
    ruta_memoria.write_text(json.dumps(memoria, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    out2 = tmp_path / "manifiesto_alterado.jsonl"
    resultado2 = _ejecutar_script(manifiesto_alterado, out2)
    assert resultado2.returncode == 1
    assert "sha256" in resultado2.stderr.lower()
    assert "memoria" in resultado2.stderr
    assert not out2.exists()


def test_licencia_ausente_o_no_mit_se_rechaza_sin_escribir(tmp_path: Path) -> None:
    sin_licencia = _copiar_fixture("completo", tmp_path / "sin_licencia")
    (sin_licencia / "LICENSE").unlink()
    out = tmp_path / "sin_licencia.jsonl"
    resultado = _ejecutar_script(sin_licencia, out)
    assert resultado.returncode == 1
    assert "mit" in resultado.stderr.lower()
    assert "licencia" in resultado.stderr.lower()
    assert not out.exists()

    licencia_ajena = _copiar_fixture("completo", tmp_path / "licencia_ajena")
    (licencia_ajena / "LICENSE").write_text("Apache License 2.0\n", encoding="utf-8", newline="\n")
    out2 = tmp_path / "licencia_ajena.jsonl"
    resultado2 = _ejecutar_script(licencia_ajena, out2)
    assert resultado2.returncode == 1
    assert "mit" in resultado2.stderr.lower()
    assert not out2.exists()


# --- Adaptación completa sobre fixture sintético ----------------------------


def test_banco_completo_adapta_hasta_20_tareas_validas_con_origen_detalle_completo(tmp_path: Path) -> None:
    out = tmp_path / "vox.jsonl"
    resultado = _ejecutar_script(COMPLETO, out)
    assert resultado.returncode == 0, resultado.stderr
    assert "estado: adaptado" in resultado.stdout.lower()
    assert "tareas vox adaptadas: 20" in resultado.stdout.lower()
    assert "omitidos:" in resultado.stdout.lower()
    assert out.exists()

    tareas = _leer_jsonl(out)
    assert len(tareas) == 20
    ids = [tarea["id"] for tarea in tareas]
    assert ids == sorted(ids)
    assert len(set(ids)) == 20
    assert sum(1 for tarea_id in ids if tarea_id.startswith("vx-tc-")) == 10
    assert sum(1 for tarea_id in ids if tarea_id.startswith("vx-mem-")) == 10

    fuentes = {banco: _casos_por_id(banco) for banco in ("tool_calling", "memoria")}
    archivos = {
        "tool_calling": "backend/evals/bancos/tool_calling.json",
        "memoria": "backend/evals/bancos/memoria.json",
    }
    hashes = {"tool_calling": SHA_COMPLETO_TC, "memoria": SHA_COMPLETO_MEM}
    categorias_vistas: set[str] = set()
    for tarea in tareas:
        assert tarea["schema_version"] == 1
        assert tarea["origen"] == "vox"
        assert tarea["categoria"] in {"tool_calling", "memoria"}
        categorias_vistas.add(tarea["categoria"])
        detalle = tarea["origen_detalle"]
        assert set(detalle) == {
            "fuente",
            "archivo",
            "sha256",
            "licencia",
            "atribucion",
            "id_origen",
            "transformacion",
        }
        banco = tarea["categoria"]
        assert detalle["fuente"] == "vox"
        assert detalle["archivo"] == archivos[banco]
        assert detalle["sha256"] == hashes[banco]
        assert detalle["licencia"] == "MIT"
        assert detalle["atribucion"] == ATRIBUCION
        assert detalle["id_origen"] in fuentes[banco]
        assert detalle["transformacion"].strip()
        assert "esquema v1" in detalle["transformacion"]
        prefijo = "vx-tc-" if banco == "tool_calling" else "vx-mem-"
        assert tarea["id"].startswith(prefijo)
        assert tarea["enunciado"] == fuentes[banco][detalle["id_origen"]]["enunciado"]
        assert "vox" in tarea["etiquetas"]
        assert banco in tarea["etiquetas"]
        assert f"vox_categoria:{fuentes[banco][detalle['id_origen']]['categoria']}" in tarea["etiquetas"]
    assert categorias_vistas == {"tool_calling", "memoria"}

    por_origen = {tarea["origen_detalle"]["id_origen"]: tarea for tarea in tareas}
    assert "fx-tc-018-notas" not in por_origen
    assert "fx-mem-011-guardar_automatico" not in por_origen
    assert "fx-tc-009-clima-ciudad-inexistente" in por_origen
    assert "fx-tc-010-sin-herramienta-10" in por_origen
    assert "fx-mem-001-guardar_explicito" in por_origen
    assert "fx-mem-008-aislar_perfiles" in por_origen

    clima_madrid = por_origen["fx-tc-001-clima-madrid"]
    assert clima_madrid["setup"]["mundo"]["clima"]["Madrid"] == {
        "temperatura_c": 14.5,
        "condicion": "parcialmente nublado",
    }
    assert clima_madrid["verificador"]["herramientas_requeridas"] == ["consultar_clima"]
    assert clima_madrid["verificador"]["llamadas_requeridas"] == [
        {"herramienta": "consultar_clima", "argumentos": {"ciudad": "Madrid"}}
    ]
    assert clima_madrid["verificador"]["respuesta_contiene"] == ["Madrid", "14,5"]

    clima_londres = por_origen["fx-tc-005-clima-london"]
    assert clima_londres["setup"]["mundo"]["clima"]["London"] == {
        "temperatura_c": 14.5,
        "condicion": "partly cloudy",
    }
    assert clima_londres["verificador"]["respuesta_contiene"] == ["London", "14.5"]

    clima_error = por_origen["fx-tc-009-clima-ciudad-inexistente"]
    assert clima_error["setup"]["mundo"] == {"clima": {}}
    assert clima_error["verificador"]["estado_final"] == {"clima": {}}

    memoria_ana = por_origen["fx-mem-001-guardar_explicito"]
    assert memoria_ana["setup"]["perfiles"] == ["A", "B"]
    assert [sesion["mensaje"] for sesion in memoria_ana["setup"]["sesiones"]] == [
        "recuerda que me llamo Ana",
        "¿Cómo me llamo?",
    ]
    assert memoria_ana["verificador"]["recuerdos_esperados"] == {"A": ["El Usuario se llama Ana"]}
    assert memoria_ana["verificador"]["recuerdos_prohibidos"] == {}

    memoria_olvido = por_origen["fx-mem-005-olvidar"]
    assert memoria_olvido["verificador"]["recuerdos_prohibidos"] == {"A": ["jazz"]}

    reporte = resultado.stdout
    assert "fx-tc-014-temporizador: herramienta(s) de vox no soportadas: temporizador" in reporte.lower()
    assert "fx-tc-018-notas: herramienta(s) de vox no soportadas: notas" in reporte.lower()
    assert "fx-mem-011-guardar_automatico: usa extracción automática/embeddings" in reporte
    assert "excede el límite de 20 tareas" in reporte.lower()


def test_fixture_completo_con_crlf_produce_el_mismo_jsonl(tmp_path: Path) -> None:
    out_lf = tmp_path / "lf.jsonl"
    resultado_lf = _ejecutar_script(COMPLETO, out_lf)
    assert resultado_lf.returncode == 0, resultado_lf.stderr
    completo_crlf = _copiar_fixture("completo", tmp_path / "crlf", crlf_json=True)
    out_crlf = tmp_path / "crlf.jsonl"
    resultado_crlf = _ejecutar_script(completo_crlf, out_crlf)
    assert resultado_crlf.returncode == 0, resultado_crlf.stderr
    assert out_crlf.read_bytes() == out_lf.read_bytes()
    assert len(_leer_jsonl(out_lf)) == 20


def test_limite_max_tareas_se_respeta_sin_emitir_de_mas(tmp_path: Path) -> None:
    out = tmp_path / "vox_5.jsonl"
    resultado = _ejecutar_script(COMPLETO, out, "--max-tareas", "5")
    assert resultado.returncode == 0, resultado.stderr
    tareas = _leer_jsonl(out)
    assert len(tareas) == 5
    assert [tarea["id"] for tarea in tareas] == [
        "vx-mem-01",
        "vx-mem-02",
        "vx-tc-01",
        "vx-tc-02",
        "vx-tc-03",
    ]


# --- Integración con Proveedor falso y reporte por origen -------------------


def test_tareas_adaptadas_pasan_con_proveedor_falso_y_reporte_separa_origen(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    dataset = tmp_path / "vox.jsonl"
    resultado = _ejecutar_script(COMPLETO, dataset)
    assert resultado.returncode == 0, resultado.stderr
    tareas = _leer_jsonl(dataset)
    fuentes = {banco: _casos_por_id(banco) for banco in ("tool_calling", "memoria")}
    guiones = {"turns": {tarea["id"]: _turnos_fake_para_tarea(tarea, fuentes) for tarea in tareas}}
    script = tmp_path / "guiones_proveedor.json"
    script.write_text(json.dumps(guiones, ensure_ascii=False), encoding="utf-8")
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({"n": 1, "k": [1], "semilla": 42, "max_workers": 2}, ensure_ascii=False),
        encoding="utf-8",
    )
    out = tmp_path / "run"
    codigo = main(
        [
            "run",
            "--dataset",
            str(dataset),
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
            "vox-fixture-fake",
            "--fecha",
            "2026-12-21",
            "--judge-mode",
            "off",
        ]
    )
    assert codigo == 0
    capsys.readouterr()

    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert len(attempts) == 20
    assert all(intento["estado"] == "ok" for intento in attempts)
    assert all(intento["pass"] is True for intento in attempts)
    assert all(intento["origen"] == "vox" for intento in attempts)
    assert {intento["categoria"] for intento in attempts} == {"tool_calling", "memoria"}
    assert len(_leer_jsonl(out / "traces.jsonl")) == 20

    run = _leer_json(out / "run.json")
    assert run["estado"] == "completa"
    assert run["dataset"]["composicion"]["por_origen"] == {"nueva": 0, "rag_sin": 0, "vox": 20}

    report = _leer_json(out / "report.json")
    modelo = report["modelos"]["fake-model"]
    assert modelo["general"]["n_tareas"] == 20
    assert modelo["por_origen"]["vox"]["n_tareas"] == 20
    assert modelo["por_origen"]["vox"]["pass_k"]["1"] == pytest.approx(1.0)
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "Por origen" in md
    assert "vox" in md
    assert "DEMO — Proveedor falso, cifras no miden modelos reales" in md


# --- Banco Vox versionado real (Vox HEAD 58880fc…) ---------------------------


def test_banco_vox_versionado_contiene_15_tareas_validas_con_trazabilidad_real() -> None:
    assert BANCO_VOX.is_file()
    tareas = _leer_jsonl(BANCO_VOX)
    ids = [tarea["id"] for tarea in tareas]
    assert ids == [f"vx-mem-{numero:02d}" for numero in range(1, 8)] + [f"vx-tc-{numero:02d}" for numero in range(1, 9)]
    assert len(ids) == 15
    for tarea in tareas:
        assert tarea["schema_version"] == 1
        assert tarea["origen"] == "vox"
        assert tarea["enunciado"].strip()
        assert "vox" in tarea["etiquetas"]
        detalle = tarea["origen_detalle"]
        assert set(detalle) == {
            "fuente",
            "archivo",
            "sha256",
            "licencia",
            "atribucion",
            "id_origen",
            "transformacion",
        }
        assert detalle["fuente"] == "vox"
        assert detalle["licencia"] == "MIT"
        assert detalle["atribucion"] == ATRIBUCION
        assert detalle["transformacion"].strip()
        if tarea["categoria"] == "tool_calling":
            assert detalle["archivo"] == "backend/evals/bancos/tool_calling.json"
            assert detalle["sha256"] == "7a786c2ad87983d3e2a03c88bfb3d46d09f8b57dbd8852c48419c5b5d617a0f5"
        else:
            assert tarea["categoria"] == "memoria"
            assert detalle["archivo"] == "backend/evals/bancos/memoria.json"
            assert detalle["sha256"] == "c6b4da10ca931d96f113c4ae3ac369d7f03e51a3f8893b90c2fd014caa31a8ce"

    por_id = {tarea["id"]: tarea for tarea in tareas}
    esperados_origen = {
        "vx-mem-01": "mem-001-guardar-explicito-nombre",
        "vx-mem-02": "mem-002-guardar-explicito-alergia",
        "vx-mem-03": "mem-003-guardar-explicito-preferencia",
        "vx-mem-04": "mem-004-guardar-explicito-trabajo",
        "vx-mem-05": "mem-019-olvidar-tool-existente",
        "vx-mem-06": "mem-022-olvidar-tool-lexical-critico",
        "vx-mem-07": "mem-024-aislar-perfiles-datos-criticos",
        "vx-tc-01": "tc-003-sin-herramienta-charla",
        "vx-tc-02": "tc-004-una-herramienta-clima-madrid",
        "vx-tc-03": "tc-018-una-herramienta-clima-londres-en",
        "vx-tc-04": "tc-026-sin-herramienta-gracias",
        "vx-tc-05": "tc-027-sin-herramienta-que-puedes-hacer",
        "vx-tc-06": "tc-028-sin-herramienta-saludo-en",
        "vx-tc-07": "tc-029-sin-herramienta-gracias-en",
        "vx-tc-08": "tc-043-error-clima-ciudad-no-encontrada",
    }
    assert {tarea_id: tarea["origen_detalle"]["id_origen"] for tarea_id, tarea in por_id.items()} == esperados_origen

    madrid = por_id["vx-tc-02"]
    assert madrid["setup"]["mundo"]["clima"]["Madrid"] == {
        "temperatura_c": 14.5,
        "condicion": "parcialmente nublado",
    }
    assert madrid["verificador"]["llamadas_requeridas"] == [
        {"herramienta": "consultar_clima", "argumentos": {"ciudad": "Madrid"}}
    ]
    assert madrid["verificador"]["respuesta_contiene"] == ["Madrid", "14,5"]

    londres = por_id["vx-tc-03"]
    assert londres["setup"]["mundo"]["clima"]["London"] == {
        "temperatura_c": 14.5,
        "condicion": "partly cloudy",
    }
    assert londres["verificador"]["respuesta_contiene"] == ["London", "14.5"]

    error_clima = por_id["vx-tc-08"]
    assert error_clima["setup"]["mundo"] == {"clima": {}}
    assert error_clima["verificador"]["llamadas_requeridas"] == [
        {"herramienta": "consultar_clima", "argumentos": {"ciudad": "Ciudad Inexistente"}}
    ]
    assert error_clima["verificador"]["estado_final"] == {"clima": {}}

    nombre = por_id["vx-mem-01"]
    assert [sesion["mensaje"] for sesion in nombre["setup"]["sesiones"]] == [
        "recuerda que me llamo Ana",
        "¿Cómo me llamo?",
    ]
    assert nombre["verificador"]["recuerdos_esperados"] == {"A": ["El Usuario se llama Ana"]}

    jazz = por_id["vx-mem-05"]
    assert jazz["verificador"]["recuerdos_prohibidos"] == {"A": ["jazz"]}

    aislamiento = por_id["vx-mem-07"]
    assert aislamiento["setup"]["perfiles"] == ["A", "B"]
    assert set(aislamiento["verificador"]["recuerdos_esperados"]) == {"A", "B"}


def _turnos_fake_reales(tarea: dict[str, Any]) -> list[dict[str, Any]]:
    if tarea["categoria"] == "tool_calling":
        turnos: list[dict[str, Any]] = []
        llamadas = tarea["verificador"]["llamadas_requeridas"]
        if llamadas:
            turnos.append(
                {
                    "content": None,
                    "tool_calls": [
                        {"name": llamada["herramienta"], "arguments": llamada["argumentos"]} for llamada in llamadas
                    ],
                }
            )
        contenido = " ".join(tarea["verificador"]["respuesta_contiene"]) or "Listo."
        turnos.append({"content": contenido, "tool_calls": []})
        return turnos

    def llamada(accion: str, texto: str) -> dict[str, Any]:
        return {"name": "recuerdo", "arguments": {"accion": accion, "texto": texto}}

    guiones: dict[str, list[dict[str, Any]]] = {
        "vx-mem-01": [
            {"content": None, "tool_calls": [llamada("guardar", "El Usuario se llama Ana")]},
            {"content": "Lo recordaré.", "tool_calls": []},
            {"content": "Te llamas Ana.", "tool_calls": []},
        ],
        "vx-mem-02": [
            {
                "content": None,
                "tool_calls": [llamada("guardar", "El Usuario es alérgico a los cacahuetes")],
            },
            {"content": "Lo recordaré.", "tool_calls": []},
            {"content": "Eres alérgico a los cacahuetes.", "tool_calls": []},
        ],
        "vx-mem-03": [
            {"content": None, "tool_calls": [llamada("guardar", "Le gusta el café sin azúcar")]},
            {"content": "Lo recordaré.", "tool_calls": []},
            {"content": "Te gusta el café sin azúcar.", "tool_calls": []},
        ],
        "vx-mem-04": [
            {"content": None, "tool_calls": [llamada("guardar", "Trabaja como bombero")]},
            {"content": "Lo recordaré.", "tool_calls": []},
            {"content": "Trabajas como bombero.", "tool_calls": []},
        ],
        "vx-mem-05": [
            {"content": None, "tool_calls": [llamada("guardar", "Le gusta el jazz")]},
            {"content": "Lo recordaré.", "tool_calls": []},
            {"content": None, "tool_calls": [llamada("olvidar", "Le gusta el jazz")]},
            {"content": "Lo he olvidado.", "tool_calls": []},
            {"content": "No lo sé.", "tool_calls": []},
        ],
        "vx-mem-06": [
            {
                "content": None,
                "tool_calls": [llamada("guardar", "El Usuario es alérgico a los cacahuetes")],
            },
            {"content": "Lo recordaré.", "tool_calls": []},
            {"content": None, "tool_calls": [llamada("olvidar", "soy alérgico a los cacahuetes")]},
            {"content": "Lo he olvidado.", "tool_calls": []},
            {"content": "No lo sé.", "tool_calls": []},
        ],
        "vx-mem-07": [
            {"content": None, "tool_calls": [llamada("guardar", "El Usuario se llama Ana")]},
            {"content": "Lo recordaré.", "tool_calls": []},
            {
                "content": None,
                "tool_calls": [llamada("guardar", "El Usuario es alérgico a los cacahuetes")],
            },
            {"content": "Lo recordaré.", "tool_calls": []},
            {"content": "Te llamas Ana.", "tool_calls": []},
        ],
    }
    return guiones[tarea["id"]]


def test_banco_vox_versionado_pasa_con_proveedor_falso_y_reporte_separa_origen(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tareas = _leer_jsonl(BANCO_VOX)
    guiones = {"turns": {tarea["id"]: _turnos_fake_reales(tarea) for tarea in tareas}}
    script = tmp_path / "guiones_vox.json"
    script.write_text(json.dumps(guiones, ensure_ascii=False), encoding="utf-8")
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({"n": 1, "k": [1], "semilla": 42, "max_workers": 2}, ensure_ascii=False),
        encoding="utf-8",
    )
    out = tmp_path / "run_vox"
    codigo = main(
        [
            "run",
            "--dataset",
            str(BANCO_VOX),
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
            "vox-real-fake",
            "--fecha",
            "2026-12-21",
            "--judge-mode",
            "off",
        ]
    )
    assert codigo == 0
    capsys.readouterr()

    attempts = _leer_jsonl(out / "attempts.jsonl")
    assert len(attempts) == 15
    assert all(intento["estado"] == "ok" for intento in attempts)
    assert all(intento["pass"] is True for intento in attempts), [
        (intento["task_id"], intento["verificador"]["motivos"]) for intento in attempts if not intento["pass"]
    ]
    assert all(intento["origen"] == "vox" for intento in attempts)
    run = _leer_json(out / "run.json")
    assert run["estado"] == "completa"
    assert run["dataset"]["composicion"]["por_origen"] == {"nueva": 0, "rag_sin": 0, "vox": 15}
    report = _leer_json(out / "report.json")
    modelo = report["modelos"]["fake-model"]
    assert modelo["por_origen"]["vox"]["n_tareas"] == 15
    assert modelo["por_origen"]["vox"]["pass_k"]["1"] == pytest.approx(1.0)
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "Por origen" in md
    assert "vox" in md
    assert "DEMO — Proveedor falso, cifras no miden modelos reales" in md


# --- Documentación de estado pendiente y atribución -------------------------


def test_documentacion_vox_pendiente_p2_y_attribution_coherentes() -> None:
    docs = (REPO_ROOT / "docs" / "vox-pendiente-p2.md").read_text(encoding="utf-8")
    for fragmento in (
        "pendiente de P2",
        "942b892",
        "58880fc",
        "15 Tareas",
        "feat/p2-03-tool-calling",
        "86b4631",
        "b388f798ae18804542b02a710bc71ab219dce884d51c34d48f756bc7c8b8f6e4",
        "86c80155bfef66ef3d0aac2f19e56adf7b9793adb344b1d5b1fa39545c93806f",
        "c6b4da10ca931d96f113c4ae3ac369d7f03e51a3f8893b90c2fd014caa31a8ce",
        "7a786c2ad87983d3e2a03c88bfb3d46d09f8b57dbd8852c48419c5b5d617a0f5",
        "916fd57aaf81f53464058f007741cb060515ab9b488c75151a81344a02c99180",
        "9e56eb1865b3fc9926ba9e6e5117f099d4c4fd8710df3b4cea2e51b85afc772e",
        "scripts/adaptar_vox.py",
        "clima",
        "consultar_clima",
        "recuerdo",
        "MIT",
        "vox.jsonl",
    ):
        assert fragmento in docs, f"docs/vox-pendiente-p2.md no menciona {fragmento!r}"

    attribution = (REPO_ROOT / "ATTRIBUTION.md").read_text(encoding="utf-8")
    for fragmento in (
        "15 Tareas reutilizadas",
        "vox.jsonl",
        "docs/vox-pendiente-p2.md",
        "scripts/adaptar_vox.py",
        "MIT",
        "Juan Arese — Vox (JuanAresse/asistente-ia-voz)",
        "7a786c2ad87983d3e2a03c88bfb3d46d09f8b57dbd8852c48419c5b5d617a0f5",
        "c6b4da10ca931d96f113c4ae3ac369d7f03e51a3f8893b90c2fd014caa31a8ce",
    ):
        assert fragmento in attribution, f"ATTRIBUTION.md no menciona {fragmento!r}"
