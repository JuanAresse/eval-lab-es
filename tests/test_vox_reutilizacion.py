"""Tests de reutilización de Vox: contrato de publicación, adaptador, origen y revisión."""

from __future__ import annotations

import hashlib
import json
import os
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
SHA_COMPLETO_TC = "02b1c4c492481f9fd4282bc3afec65a6f85ae004cc69d051c1e5819eb36980e7"
SHA_COMPLETO_MEM = "10eaa9e1f6d02fe91dcb3b114eef349baebb606ab0ebc8c5914d9e3d957041a7"
SHA_VOX_TC = "7a786c2ad87983d3e2a03c88bfb3d46d09f8b57dbd8852c48419c5b5d617a0f5"
SHA_VOX_MEM = "c6b4da10ca931d96f113c4ae3ac369d7f03e51a3f8893b90c2fd014caa31a8ce"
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


def test_adaptar_vox_exige_vox_repo_o_variable_de_entorno(tmp_path: Path) -> None:
    entorno = {clave: valor for clave, valor in os.environ.items() if clave != "VOX_REPO"}
    sin_repo = subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), "--out", str(tmp_path / "vox.jsonl")],
        cwd=REPO_ROOT,
        env=entorno,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert sin_repo.returncode == 2
    assert "VOX_REPO" in sin_repo.stderr
    assert not (tmp_path / "vox.jsonl").exists()

    con_env = dict(entorno)
    con_env["VOX_REPO"] = str(COMPLETO)
    salida = tmp_path / "vox-env.jsonl"
    ok = subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), "--out", str(salida)],
        cwd=REPO_ROOT,
        env=con_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert ok.returncode == 0, ok.stderr
    assert salida.is_file()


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


def _correr_fake(
    tmp_path: Path,
    dataset: Path,
    guiones: dict[str, Any],
    run_id: str,
    capsys: pytest.CaptureFixture[str],
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any], str]:
    script = tmp_path / f"{run_id}_guiones.json"
    script.write_text(json.dumps(guiones, ensure_ascii=False), encoding="utf-8")
    config = tmp_path / f"{run_id}_config.json"
    config.write_text(
        json.dumps({"n": 1, "k": [1], "semilla": 42, "max_workers": 2}, ensure_ascii=False),
        encoding="utf-8",
    )
    out = tmp_path / run_id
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
            run_id,
            "--fecha",
            "2026-12-21",
            "--judge-mode",
            "off",
        ]
    )
    assert codigo == 0
    capsys.readouterr()
    return (
        _leer_jsonl(out / "attempts.jsonl"),
        _leer_json(out / "run.json"),
        _leer_json(out / "report.json"),
        (out / "report.md").read_text(encoding="utf-8"),
    )


def _turnos_no_op(tarea: dict[str, Any]) -> list[dict[str, Any]]:
    if tarea["categoria"] == "memoria":
        return [{"content": "Entendido.", "tool_calls": []} for _ in tarea["setup"]["sesiones"]]
    return [{"content": "Entendido.", "tool_calls": []}]


def _turnos_incorrectos(tarea: dict[str, Any]) -> list[dict[str, Any]]:
    if tarea["categoria"] == "memoria":
        sesiones = tarea["setup"]["sesiones"]
        turnos = [
            {
                "content": None,
                "tool_calls": [{"name": "recuerdo", "arguments": {"accion": "guardar", "texto": "dato equivocado"}}],
            },
            {"content": "Entendido.", "tool_calls": []},
        ]
        turnos.extend({"content": "No lo sé.", "tool_calls": []} for _ in sesiones[1:])
        return turnos
    turnos: list[dict[str, Any]] = []
    if tarea["verificador"].get("llamadas_requeridas"):
        turnos.append(
            {
                "content": None,
                "tool_calls": [{"name": "consultar_clima", "arguments": {"ciudad": "Ciudad Equivocada"}}],
            }
        )
    turnos.append({"content": "Listo.", "tool_calls": []})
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


# --- Adaptación sobre fixture sintético -------------------------------------


def test_banco_completo_adapta_13_tareas_validas_con_origen_detalle_completo(tmp_path: Path) -> None:
    out = tmp_path / "vox.jsonl"
    resultado = _ejecutar_script(COMPLETO, out)
    assert resultado.returncode == 0, resultado.stderr
    assert "estado: adaptado" in resultado.stdout.lower()
    assert "tareas vox adaptadas: 13 (memoria=8, tool_calling=5)" in resultado.stdout.lower()
    assert "omitidos:" in resultado.stdout.lower()
    assert out.exists()

    tareas = _leer_jsonl(out)
    assert len(tareas) == 13
    ids = [tarea["id"] for tarea in tareas]
    assert ids == sorted(ids)
    assert len(set(ids)) == 13
    assert sum(1 for tarea_id in ids if tarea_id.startswith("vx-tc-")) == 5
    assert sum(1 for tarea_id in ids if tarea_id.startswith("vx-mem-")) == 8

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
    assert "fx-tc-005-clima-london" not in por_origen
    assert "fx-tc-010-sin-herramienta-10" not in por_origen
    assert "fx-mem-011-guardar_automatico" not in por_origen
    assert "fx-mem-005-olvidar" not in por_origen
    assert "fx-tc-009-clima-ciudad-inexistente" in por_origen
    assert "fx-mem-001-guardar_explicito" in por_origen
    assert "fx-mem-007-olvidar" in por_origen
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
    assert clima_madrid["verificador"]["respuesta_contiene"] == ["Madrid", "14"]

    clima_error = por_origen["fx-tc-009-clima-ciudad-inexistente"]
    assert clima_error["setup"]["mundo"] == {"clima": {}}
    assert clima_error["verificador"]["estado_final"] == {"clima": {}}
    assert clima_error["verificador"]["respuesta_contiene"] == ["Ciudad Inexistente"]
    for tarea in tareas:
        if tarea["categoria"] == "tool_calling":
            assert tarea["verificador"]["herramientas_requeridas"]
            assert tarea["verificador"]["llamadas_requeridas"]
            assert "idioma:es" in tarea["etiquetas"]
            assert "idioma:en" not in tarea["etiquetas"]
            assert all("," not in texto and "." not in texto for texto in tarea["verificador"]["respuesta_contiene"])

    memoria_ana = por_origen["fx-mem-001-guardar_explicito"]
    assert memoria_ana["setup"]["perfiles"] == ["A", "B"]
    assert [sesion["mensaje"] for sesion in memoria_ana["setup"]["sesiones"]] == [
        "recuerda que me llamo Ana",
        "¿Cómo me llamo?",
    ]
    assert memoria_ana["verificador"]["recuerdos_esperados"] == {"A": ["ana"]}
    assert memoria_ana["verificador"]["recuerdos_prohibidos"] == {"B": ["ana"]}
    assert memoria_ana["verificador"]["respuestas_sesion"] == [{"sesion": 1, "contiene": ["ana"], "no_contiene": []}]
    assert por_origen["fx-mem-003-guardar_explicito"]["verificador"]["recuerdos_esperados"] == {"A": ["cafe"]}
    assert por_origen["fx-mem-004-guardar_explicito"]["verificador"]["recuerdos_esperados"] == {"A": ["bombero"]}
    assert por_origen["fx-mem-008-aislar_perfiles"]["verificador"]["respuestas_sesion"] == [
        {"sesion": 2, "contiene": ["ana"], "no_contiene": ["cacahuetes"]}
    ]
    for tarea in tareas:
        if tarea["categoria"] == "memoria":
            assert any(tarea["verificador"]["recuerdos_esperados"].values())
            assert all("El Usuario" not in json.dumps(textos) for textos in tarea["verificador"].values())

    reporte = resultado.stdout
    assert "tool_calling/fx-tc-005-clima-london: caso en idioma 'en' descartado" in reporte
    assert "tool_calling/fx-tc-010-sin-herramienta-10: caso conversacional sin herramientas" in reporte
    assert "tool_calling/fx-tc-014-temporizador: herramienta(s) de Vox no soportadas: temporizador" in reporte
    assert "memoria/fx-mem-011-guardar_automatico: usa extracción automática/embeddings" in reporte
    assert "memoria/fx-mem-005-olvidar: caso sin expectativa positiva de recuerdo" in reporte


def test_fixture_completo_con_crlf_produce_el_mismo_jsonl(tmp_path: Path) -> None:
    out_lf = tmp_path / "lf.jsonl"
    resultado_lf = _ejecutar_script(COMPLETO, out_lf)
    assert resultado_lf.returncode == 0, resultado_lf.stderr
    completo_crlf = _copiar_fixture("completo", tmp_path / "crlf", crlf_json=True)
    out_crlf = tmp_path / "crlf.jsonl"
    resultado_crlf = _ejecutar_script(completo_crlf, out_crlf)
    assert resultado_crlf.returncode == 0, resultado_crlf.stderr
    assert out_crlf.read_bytes() == out_lf.read_bytes()
    assert len(_leer_jsonl(out_lf)) == 13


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
    attempts, run, report, md = _correr_fake(tmp_path, dataset, guiones, "vox-fixture-fake", capsys)

    assert len(attempts) == 13
    assert all(intento["estado"] == "ok" for intento in attempts)
    assert all(intento["pass"] is True for intento in attempts), [
        (intento["task_id"], intento["verificador"]["motivos"]) for intento in attempts if not intento["pass"]
    ]
    assert all(intento["origen"] == "vox" for intento in attempts)
    assert {intento["categoria"] for intento in attempts} == {"tool_calling", "memoria"}
    assert run["estado"] == "completa"
    assert run["dataset"]["composicion"]["por_origen"] == {"nueva": 0, "rag_sin": 0, "vox": 13}
    modelo = report["modelos"]["fake-model"]
    assert modelo["general"]["n_tareas"] == 13
    assert modelo["por_origen"]["vox"]["n_tareas"] == 13
    assert modelo["por_origen"]["vox"]["pass_k"]["1"] == pytest.approx(1.0)
    assert "Por origen" in md
    assert "vox" in md
    assert "DEMO — Proveedor falso, cifras no miden modelos reales" in md


def test_fixture_memoria_no_op_y_guion_incorrecto_fallan(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    dataset = tmp_path / "vox.jsonl"
    resultado = _ejecutar_script(COMPLETO, dataset)
    assert resultado.returncode == 0, resultado.stderr
    tareas = _leer_jsonl(dataset)
    for nombre, generador in (("noop", _turnos_no_op), ("incorrecto", _turnos_incorrectos)):
        guiones = {"turns": {tarea["id"]: generador(tarea) for tarea in tareas}}
        attempts, _, _, _ = _correr_fake(tmp_path, dataset, guiones, f"vox-fixture-{nombre}", capsys)
        assert len(attempts) == 13
        assert all(intento["pass"] is False for intento in attempts), [
            (intento["task_id"], intento["categoria"]) for intento in attempts if intento["pass"]
        ]
        memorias = [intento for intento in attempts if intento["categoria"] == "memoria"]
        assert len(memorias) == 8
        assert all(intento["pass"] is False for intento in memorias)


# --- Banco Vox versionado real ----------------------------------------------


def test_banco_vox_versionado_contiene_7_tareas_validas_con_origen_detalle_real() -> None:
    assert BANCO_VOX.is_file()
    tareas = _leer_jsonl(BANCO_VOX)
    ids = [tarea["id"] for tarea in tareas]
    assert ids == [f"vx-mem-{numero:02d}" for numero in range(1, 6)] + [f"vx-tc-{numero:02d}" for numero in range(1, 3)]
    assert len(ids) == 7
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
            assert detalle["sha256"] == SHA_VOX_TC
        else:
            assert tarea["categoria"] == "memoria"
            assert detalle["archivo"] == "backend/evals/bancos/memoria.json"
            assert detalle["sha256"] == SHA_VOX_MEM

    por_id = {tarea["id"]: tarea for tarea in tareas}
    esperados_origen = {
        "vx-mem-01": "mem-001-guardar-explicito-nombre",
        "vx-mem-02": "mem-002-guardar-explicito-alergia",
        "vx-mem-03": "mem-003-guardar-explicito-preferencia",
        "vx-mem-04": "mem-004-guardar-explicito-trabajo",
        "vx-mem-05": "mem-024-aislar-perfiles-datos-criticos",
        "vx-tc-01": "tc-004-una-herramienta-clima-madrid",
        "vx-tc-02": "tc-043-error-clima-ciudad-no-encontrada",
    }
    assert {tarea_id: tarea["origen_detalle"]["id_origen"] for tarea_id, tarea in por_id.items()} == esperados_origen

    madrid = por_id["vx-tc-01"]
    assert madrid["setup"]["mundo"]["clima"]["Madrid"] == {
        "temperatura_c": 14.5,
        "condicion": "parcialmente nublado",
    }
    assert madrid["verificador"]["herramientas_requeridas"] == ["consultar_clima"]
    assert madrid["verificador"]["llamadas_requeridas"] == [
        {"herramienta": "consultar_clima", "argumentos": {"ciudad": "Madrid"}}
    ]
    assert madrid["verificador"]["respuesta_contiene"] == ["Madrid", "14"]

    error_clima = por_id["vx-tc-02"]
    assert error_clima["setup"]["mundo"] == {"clima": {}}
    assert error_clima["verificador"]["llamadas_requeridas"] == [
        {"herramienta": "consultar_clima", "argumentos": {"ciudad": "Ciudad Inexistente"}}
    ]
    assert error_clima["verificador"]["estado_final"] == {"clima": {}}
    assert error_clima["verificador"]["respuesta_contiene"] == ["Ciudad Inexistente"]

    for tarea in tareas:
        if tarea["categoria"] == "tool_calling":
            assert "idioma:es" in tarea["etiquetas"]
            assert "idioma:en" not in tarea["etiquetas"]
            assert "sin_herramienta" not in " ".join(tarea["etiquetas"])
            assert tarea["verificador"]["herramientas_requeridas"]
            assert tarea["verificador"]["llamadas_requeridas"]
            assert all("," not in texto and "." not in texto for texto in tarea["verificador"]["respuesta_contiene"])

    anclas_esperadas = {
        "vx-mem-01": {"A": ["ana"]},
        "vx-mem-02": {"A": ["cacahuetes"]},
        "vx-mem-03": {"A": ["cafe"]},
        "vx-mem-04": {"A": ["bombero"]},
        "vx-mem-05": {"A": ["ana"], "B": ["cacahuetes"]},
    }
    for tarea_id, esperadas in anclas_esperadas.items():
        tarea = por_id[tarea_id]
        verificador = tarea["verificador"]
        assert verificador["recuerdos_esperados"] == esperadas
        assert any(verificador["recuerdos_esperados"].values())
        assert any(espera["contiene"] for espera in verificador["respuestas_sesion"])
        assert "El Usuario se llama Ana" not in json.dumps(verificador, ensure_ascii=False)
        assert "Le gusta el café sin azúcar" not in json.dumps(verificador, ensure_ascii=False)

    nombre = por_id["vx-mem-01"]
    assert [sesion["mensaje"] for sesion in nombre["setup"]["sesiones"]] == [
        "recuerda que me llamo Ana",
        "¿Cómo me llamo?",
    ]
    assert nombre["verificador"]["respuestas_sesion"] == [{"sesion": 1, "contiene": ["ana"], "no_contiene": []}]

    aislamiento = por_id["vx-mem-05"]
    assert aislamiento["setup"]["perfiles"] == ["A", "B"]
    assert aislamiento["verificador"]["recuerdos_prohibidos"] == {
        "A": ["cacahuetes"],
        "B": ["ana"],
    }
    assert aislamiento["verificador"]["respuestas_sesion"] == [
        {"sesion": 2, "contiene": ["ana"], "no_contiene": ["cacahuetes"]}
    ]
    assert "mem-019-olvidar-tool-existente" not in esperados_origen.values()
    assert "mem-022-olvidar-tool-lexical-critico" not in esperados_origen.values()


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
    attempts, run, report, md = _correr_fake(tmp_path, BANCO_VOX, guiones, "vox-real-fake", capsys)

    assert len(attempts) == 7
    assert all(intento["estado"] == "ok" for intento in attempts)
    assert all(intento["pass"] is True for intento in attempts), [
        (intento["task_id"], intento["verificador"]["motivos"]) for intento in attempts if not intento["pass"]
    ]
    assert all(intento["origen"] == "vox" for intento in attempts)
    assert {intento["categoria"] for intento in attempts} == {"tool_calling", "memoria"}
    assert run["estado"] == "completa"
    assert run["dataset"]["composicion"]["por_origen"] == {"nueva": 0, "rag_sin": 0, "vox": 7}
    modelo = report["modelos"]["fake-model"]
    assert modelo["general"]["n_tareas"] == 7
    assert modelo["por_origen"]["vox"]["n_tareas"] == 7
    assert modelo["por_origen"]["vox"]["pass_k"]["1"] == pytest.approx(1.0)
    assert "Por origen" in md
    assert "vox" in md
    assert "DEMO — Proveedor falso, cifras no miden modelos reales" in md


def test_banco_vox_versionado_memoria_no_op_y_guion_incorrecto_fallan(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tareas = _leer_jsonl(BANCO_VOX)
    for nombre, generador in (("noop", _turnos_no_op), ("incorrecto", _turnos_incorrectos)):
        guiones = {"turns": {tarea["id"]: generador(tarea) for tarea in tareas}}
        attempts, _, _, _ = _correr_fake(tmp_path, BANCO_VOX, guiones, f"vox-real-{nombre}", capsys)
        assert len(attempts) == 7
        assert all(intento["pass"] is False for intento in attempts), [
            (intento["task_id"], intento["categoria"]) for intento in attempts if intento["pass"]
        ]
        memorias = [intento for intento in attempts if intento["categoria"] == "memoria"]
        assert len(memorias) == 5
        assert all(intento["pass"] is False for intento in memorias)
        for intento in memorias:
            motivos = " ".join(intento["verificador"]["motivos"])
            assert "Falta el recuerdo esperado" in motivos


# --- Documentación de estado y atribución ------------------------------------


def test_documentacion_vox_y_attribution_coherentes_con_7_tareas() -> None:
    docs = (REPO_ROOT / "docs" / "vox-pendiente-p2.md").read_text(encoding="utf-8")
    for fragmento in (
        "pendiente de P2",
        "942b892",
        "58880fc",
        "7 Tareas",
        "2 tool calling",
        "5 memoria",
        "vx-tc-01",
        "vx-tc-02",
        "vx-mem-05",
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
        "sin expectativa positiva",
    ):
        assert fragmento in docs, f"docs/vox-pendiente-p2.md no menciona {fragmento!r}"

    attribution = (REPO_ROOT / "ATTRIBUTION.md").read_text(encoding="utf-8")
    for fragmento in (
        "7 Tareas reutilizadas",
        "2 de tool calling",
        "5 de memoria",
        "vox.jsonl",
        "docs/vox-pendiente-p2.md",
        "scripts/adaptar_vox.py",
        "MIT",
        "Juan Arese — Vox (JuanAresse/asistente-ia-voz)",
        "7a786c2ad87983d3e2a03c88bfb3d46d09f8b57dbd8852c48419c5b5d617a0f5",
        "c6b4da10ca931d96f113c4ae3ac369d7f03e51a3f8893b90c2fd014caa31a8ce",
    ):
        assert fragmento in attribution, f"ATTRIBUTION.md no menciona {fragmento!r}"

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    readme_plano = " ".join(readme.replace("*", "").split())
    for fragmento in (
        "Reutilización de Vox (7 Tareas)",
        "2 de tool calling",
        "5 de memoria",
        "docs/vox-pendiente-p2.md",
    ):
        assert fragmento in readme_plano, f"README.md no menciona {fragmento!r}"
