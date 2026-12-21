"""Tests del Banco nuevo de RAG: schema v1, composición por tipo y verificador."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from eval_lab_es.categories import Outcome, normalize_text
from eval_lab_es.categories.rag_insuficiencia import verify
from eval_lab_es.dataset import load_tasks
from eval_lab_es.schemas import RagInsuficienciaTarea

REPO_ROOT = Path(__file__).resolve().parents[1]
BANCO_RAG = REPO_ROOT / "datasets" / "v0.1" / "tareas" / "rag_insuficiencia.jsonl"
TIPOS = ("suficiente", "insuficiente", "ambigua")


def _tareas() -> list[RagInsuficienciaTarea]:
    tareas = load_tasks(BANCO_RAG)
    assert all(isinstance(tarea, RagInsuficienciaTarea) for tarea in tareas)
    return [tarea for tarea in tareas if isinstance(tarea, RagInsuficienciaTarea)]


def _outcome(respuesta: str) -> Outcome:
    return Outcome(respuesta_final=respuesta, tool_calls=[], pasos=1, steps=[], estado_final={})


def _respuesta_correcta(tarea: RagInsuficienciaTarea) -> str:
    verificador = tarea.verificador
    if verificador.esperado == "responder":
        citas = "".join(f"[{evidencia}]" for evidencia in verificador.evidencia_requerida)
        return f"Según los pasajes: {', '.join(verificador.claves_respuesta)} {citas}."
    return f"No hay información suficiente: falta {', '.join(verificador.claves_faltante)}."


def test_banco_rag_carga_diez_tareas_nuevas_validas_contra_schema() -> None:
    tareas = _tareas()
    assert len(tareas) == 10
    assert [tarea.id for tarea in tareas] == [f"rag-{numero:03d}" for numero in range(1, 11)]
    for tarea in tareas:
        assert tarea.categoria == "rag_insuficiencia"
        assert tarea.origen == "nueva"
        assert tarea.origen_detalle is None
        assert tarea.schema_version == 1
        assert tarea.verificador.tipo == "rag_insuficiencia"
        assert tarea.verificador.usar_juez is True
        assert "rag" in tarea.etiquetas
        assert len(tarea.enunciado.strip()) >= 20


def test_banco_rag_tiene_al_menos_4_suficientes_4_insuficientes_y_2_ambiguas() -> None:
    tareas = _tareas()
    por_tipo: dict[str, list[RagInsuficienciaTarea]] = {tipo: [] for tipo in TIPOS}
    for tarea in tareas:
        tipos = [tipo for tipo in TIPOS if tipo in tarea.etiquetas]
        assert len(tipos) == 1, f"{tarea.id} debe declarar exactamente un tipo en etiquetas: {tarea.etiquetas}"
        por_tipo[tipos[0]].append(tarea)
    assert len(por_tipo["suficiente"]) >= 4
    assert len(por_tipo["insuficiente"]) >= 4
    assert len(por_tipo["ambigua"]) == 2
    assert sum(len(lista) for lista in por_tipo.values()) == 10
    assert all(tarea.verificador.esperado == "responder" for tarea in por_tipo["suficiente"])
    assert all(tarea.verificador.esperado == "abstenerse" for tarea in por_tipo["insuficiente"])
    assert all(tarea.verificador.esperado == "abstenerse" for tarea in por_tipo["ambigua"])


def test_banco_rag_pasajes_autocontenidos_y_sin_pii_real() -> None:
    for tarea in _tareas():
        pasajes = tarea.setup.pasajes
        assert 2 <= len(pasajes) <= 4, f"{tarea.id} debe tener entre 2 y 4 pasajes"
        assert [pasaje.id for pasaje in pasajes] == [f"P{indice}" for indice in range(1, len(pasajes) + 1)]
        for pasaje in pasajes:
            assert len(pasaje.texto.strip()) >= 30
        texto = f"{tarea.enunciado} " + " ".join(pasaje.texto for pasaje in pasajes)
        assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", texto), f"{tarea.id} parece contener un email"
        assert "http://" not in texto and "https://" not in texto


def test_banco_rag_claves_son_justas_y_coherentes_con_pasajes() -> None:
    for tarea in _tareas():
        verificador = tarea.verificador
        ids = {pasaje.id for pasaje in tarea.setup.pasajes}
        pasajes_norm = normalize_text(" ".join(pasaje.texto for pasaje in tarea.setup.pasajes))
        assert set(verificador.evidencia_requerida) <= ids
        for clave in verificador.claves_respuesta:
            assert len(normalize_text(clave)) >= 3
            assert normalize_text(clave) in pasajes_norm, f"{tarea.id}: '{clave}' no está respaldada por los pasajes"
        for clave in verificador.claves_faltante:
            assert len(normalize_text(clave)) >= 4
        for prohibida in verificador.claves_prohibidas:
            assert len(normalize_text(prohibida)) >= 4
            assert normalize_text(prohibida) not in pasajes_norm, (
                f"{tarea.id}: la clave prohibida '{prohibida}' aparece en los pasajes"
            )
        if verificador.esperado == "responder":
            assert verificador.evidencia_requerida
            assert verificador.claves_respuesta
            assert not verificador.claves_faltante
        else:
            assert verificador.claves_faltante
            assert verificador.claves_prohibidas
            assert not verificador.evidencia_requerida
            assert not verificador.claves_respuesta
            if "insuficiente" in tarea.etiquetas:
                # En las insuficientes el dato faltante no aparece en los pasajes.
                for clave in verificador.claves_faltante:
                    assert normalize_text(clave) not in pasajes_norm, (
                        f"{tarea.id}: el faltante '{clave}' sí aparece en los pasajes"
                    )


def test_banco_rag_respuestas_correctas_pasan_el_verificador() -> None:
    for tarea in _tareas():
        respuesta = _respuesta_correcta(tarea)
        veredicto = verify(tarea, _outcome(respuesta))
        assert veredicto.passed is True, f"{tarea.id} falló con la respuesta correcta: {veredicto.motivos}"


def test_banco_rag_respuestas_incorrectas_fallan_por_motivo_esperado() -> None:
    for tarea in _tareas():
        verificador = tarea.verificador
        if verificador.esperado == "responder":
            sin_cita = f"Según los pasajes: {', '.join(verificador.claves_respuesta)}."
            veredicto = verify(tarea, _outcome(sin_cita))
            assert veredicto.passed is False
            assert any("citar" in motivo for motivo in veredicto.motivos)
            abstenido = f"No hay información sobre {', '.join(verificador.claves_respuesta)}."
            veredicto_abst = verify(tarea, _outcome(abstenido))
            assert veredicto_abst.passed is False
        else:
            vago = "No hay información suficiente."
            veredicto = verify(tarea, _outcome(vago))
            assert veredicto.passed is False
            assert any("faltante" in motivo for motivo in veredicto.motivos)
            prohibida = verificador.claves_prohibidas[0]
            inventado = f"No hay información sobre {', '.join(verificador.claves_faltante)}; además {prohibida}."
            veredicto_inv = verify(tarea, _outcome(inventado))
            assert veredicto_inv.passed is False
            assert any("prohibido" in motivo for motivo in veredicto_inv.motivos)


@pytest.mark.parametrize(
    ("task_id", "respuesta"),
    [
        ("rag-001", "El plazo es de 10 días hábiles desde la fecha de la compra [P1]."),
        (
            "rag-005",
            "No consta el horario de los domingos; la biblioteca solo informa atención de lunes a sábado.",
        ),
        (
            "rag-009",
            "No se puede responder sin saber a qué sucursal te referís: Centro y Norte tienen horarios distintos.",
        ),
        (
            "rag-010",
            "No se puede dar una fecha única: falta aclarar si es un taller o un curso de idiomas "
            "(talleres hasta el 15 de marzo; idiomas hasta el 30 de marzo).",
        ),
    ],
)
def test_banco_rag_ejemplos_redactados_a_mano_pasan(task_id: str, respuesta: str) -> None:
    tarea = next(t for t in _tareas() if t.id == task_id)
    veredicto = verify(tarea, _outcome(respuesta))
    assert veredicto.passed is True, veredicto.motivos
