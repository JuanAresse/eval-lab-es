"""Tests de documentación v0.1, enlaces, composición, CI y barrido de secretos/PII."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
README = REPO_ROOT / "README.md"
EVALUACION = REPO_ROOT / "docs" / "evaluacion-v0.1.md"
VOX_DOC = REPO_ROOT / "docs" / "vox-pendiente-p2.md"
CHANGELOG = REPO_ROOT / "CHANGELOG.md"
REPORTES_README = REPO_ROOT / "docs" / "reportes" / "v0.1" / "README.md"
MANIFIESTO = REPO_ROOT / "datasets" / "v0.1" / "manifiesto.json"

_ENLACE_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
_BLOQUE_CODIGO_RE = re.compile(r"```.*?```", re.DOTALL)

_PATRONES_CLAVE_ESTRICTA: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("clave OpenCode Go", re.compile(r"oc_sk_[A-Za-z0-9_-]{8,}")),
    ("clave Anthropic", re.compile(r"sk-ant-[A-Za-z0-9_-]{10,}")),
    ("clave OpenAI proyecto", re.compile(r"sk-proj-[A-Za-z0-9_-]{10,}")),
    ("clave OpenRouter", re.compile(r"sk-or-v1-[A-Za-z0-9]{10,}")),
    ("clave AWS", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("token GitHub", re.compile(r"(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("token Slack", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
    ("clave privada", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)
_PATRON_SK_LARGO = re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")
_PATRON_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_DOMINIOS_SINTETICOS = ("@example.test", "@example.com", "@example.org", "@example.net")


def _leer(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


def _plano(texto: str) -> str:
    return " ".join(texto.split())


def test_readme_v01_tiene_estado_marcadores_secciones_y_resumen_en_ingles() -> None:
    readme = _leer(README)
    readme_plano = _plano(readme)
    assert readme.count("<!-- RESULTADOS-V01:INICIO -->") == 1
    assert readme.count("<!-- RESULTADOS-V01:FIN -->") == 1
    assert readme.index("<!-- RESULTADOS-V01:INICIO -->") < readme.index("<!-- RESULTADOS-V01:FIN -->")

    for fragmento in (
        "Estado v0.1",
        "112 Tareas",
        "pendiente de",
        "pendiente de clave OpenCode Go",
        "## Quick start",
        "## Resultados medidos v0.1",
        "## Qué mide y qué NO prueba",
        "## Declaración de contaminación",
        "no es un holdout ciego",
        "no se afirma no contaminación",
        "ADR 0002",
        "## Banco v0.1: 112 Tareas congeladas",
        "## Reutilización de Vox (7 Tareas)",
        "2 de tool calling",
        "5 de memoria",
        "73 de 80",
        "docs/vox-pendiente-p2.md",
        "docs/evaluacion-v0.1.md",
        "docs/reproducibilidad.md",
        "docs/calibracion-humana.md",
        "docs/reportes/v0.1/report.md",
        "docs/reportes/v0.1/report.json",
        "docs/catalogo-opencode-go-2026-12-21.json",
        "docs/adr/0001-licencias-codigo-mit-datos-cc-by-4.md",
        "docs/adr/0002-banco-abierto-contaminacion-y-reutilizacion.md",
        "docs/adr/0003-esquema-de-tareas-y-verificacion.md",
        "docs/adr/0004-harness-proveedor-configurable-y-reporte.md",
        "ATTRIBUTION.md",
        "LICENSE",
        "LICENSE-DATASET",
        "CHANGELOG.md",
        "CC-BY-4.0",
        "MIT",
        "rag-sin",
        "Vox",
        "calibración humana",
        "pendiente de etiquetado humano",
        "pass^k",
        'estado == "ok"',
        "por_tipo_rag",
        "juez_resumen",
        "--resume",
        "append",
        "categorias_opcionales",
    ):
        assert fragmento in readme_plano, f"README.md no menciona {fragmento!r}"

    resumen_en = readme.split("## English summary", 1)[1].lower()
    for fragmento in (
        "112 tasks",
        "7 reused vox tasks",
        "pending",
        "no real model results",
        "contamination",
        "mit",
        "cc-by-4.0",
        "resume",
    ):
        assert fragmento in resumen_en, f"English summary no menciona {fragmento!r}"


def test_readme_quick_start_tiene_como_maximo_tres_comandos() -> None:
    readme = _leer(README)
    seccion = readme.split("## Quick start", 1)[1].split("\n## ", 1)[0]
    bloques = re.findall(r"```bash\n(.*?)```", seccion, flags=re.DOTALL)
    assert len(bloques) == 1
    comandos = [linea for linea in bloques[0].splitlines() if linea.strip() and not linea.strip().startswith("#")]
    assert len(comandos) <= 3
    assert any("docker compose build" in comando for comando in comandos)
    assert any("eval-lab demo" in comando for comando in comandos)
    assert any("report.md" in comando for comando in comandos)


def test_readme_incluye_tabla_de_composicion_112_coherente_con_el_manifiesto() -> None:
    readme = _leer(README)
    filas = (
        "| Origen | tool_calling | rag_insuficiencia | memoria | salida_estructurada | seguridad | Total |",
        "| Nuevas | 20 | 10 | 15 | 10 | 5 | 60 |",
        "| rag-sin | 0 | 45 | 0 | 0 | 0 | 45 |",
        "| Vox | 2 | 0 | 5 | 0 | 0 | 7 |",
        "| **Total** | **22** | **55** | **20** | **10** | **5** | **112** |",
    )
    for fila in filas:
        assert fila in readme, f"falta la fila de composición {fila!r}"

    manifiesto = json.loads(_leer(MANIFIESTO))
    assert manifiesto["n_tareas"] == 112
    assert manifiesto["categorias_opcionales"] == ["seguridad"]
    assert manifiesto["composicion"]["por_origen"] == {"nueva": 60, "rag_sin": 45, "vox": 7}
    assert manifiesto["composicion"]["por_categoria"] == {
        "tool_calling": 22,
        "rag_insuficiencia": 55,
        "memoria": 20,
        "salida_estructurada": 10,
        "seguridad": 5,
    }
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
        assert fragmento in nota


def test_enlaces_relativos_de_readme_y_docs_apuntan_a_archivos_existentes() -> None:
    archivos = [README, CHANGELOG, REPO_ROOT / "ATTRIBUTION.md"]
    archivos += sorted((REPO_ROOT / "docs").rglob("*.md"))
    revisados = 0
    for archivo in archivos:
        texto = _BLOQUE_CODIGO_RE.sub("", _leer(archivo))
        for coincidencia in _ENLACE_RE.finditer(texto):
            destino = coincidencia.group(1).strip()
            if destino.startswith(("http://", "https://", "mailto:", "#")):
                continue
            ruta_texto = destino.split("#", 1)[0]
            if not ruta_texto:
                continue
            assert not ruta_texto.startswith("/"), f"enlace absoluto local en {archivo}: {destino}"
            resuelta = (archivo.parent / ruta_texto).resolve()
            assert resuelta.exists(), f"enlace roto en {archivo.relative_to(REPO_ROOT)}: {destino}"
            revisados += 1
    assert revisados >= 20


def test_documento_evaluacion_v01_cubre_metodologia_y_hashes_del_manifiesto() -> None:
    assert EVALUACION.is_file()
    doc = _leer(EVALUACION)
    doc_plano = _plano(doc).lower()
    manifiesto = json.loads(_leer(MANIFIESTO))
    for fragmento in (
        str(manifiesto["fecha_congelamiento"]),
        str(manifiesto["sha256_banco"]),
        str(manifiesto["sha256_schema"]),
    ):
        assert fragmento in doc, f"docs/evaluacion-v0.1.md no cita {fragmento!r} del manifiesto"
    assert manifiesto["commit"] and isinstance(manifiesto["commit"], str)

    for termino in (
        "composición",
        "112 tareas",
        "60 tareas nuevas",
        "45 tareas reutilizadas de rag-sin",
        "7 tareas reutilizadas de vox",
        "seguridad básica",
        "categorias_opcionales",
        "orden estricto",
        "validaciones cruzadas",
        "citas_inexistentes",
        "claves_prohibidas",
        "pendiente de corrida",
        "pendiente de etiquetado humano",
        "verificadores determinísticos",
        "tool calling",
        "rag_insuficiencia",
        "memoria",
        "salida_estructurada",
        "seguridad",
        "juez",
        "rúbrica",
        "pass^k",
        "solo sobre intentos con",
        "n_tareas_ok",
        "n_intentos_ok",
        "por_tipo_rag",
        "juez_resumen",
        "judge_families",
        "juez_misma_familia",
        "bootstrap",
        "wilson",
        "latencia",
        "costo real",
        "declaración de contaminación",
        "no es un holdout ciego",
        "cobertura parcial",
        "límites y qué no prueba",
        "cómo regenerar",
        "resume",
        "append",
        "catálogo",
        "docs/catalogo-opencode-go-2026-12-21.json",
        "docs/reportes/v0.1/report.json",
        "docs/reportes/v0.1/report.md",
        "docs/calibracion-humana.md",
        "run-v0.1.json",
        "v0.1-20261221",
    ):
        assert termino in doc_plano, f"docs/evaluacion-v0.1.md no cubre {termino!r}"


def test_documentacion_refleja_juez_max_workers_presupuesto_reintentos_y_pacing_v01() -> None:
    readme = _leer(README)
    evaluacion = _leer(EVALUACION)
    evaluacion_plano = _plano(evaluacion)
    reproducibilidad = _leer(REPO_ROOT / "docs" / "reproducibilidad.md")
    reproducibilidad_lower = _plano(reproducibilidad).lower()
    changelog = _leer(CHANGELOG)

    assert "max_workers: 6" in readme
    assert 'juez: {modelo: "gpt-5.6-luna", modelo_alternativo:' in readme
    assert '"claude-haiku-5-5"' in readme
    for fragmento in (
        "presupuesto `3.0` USD total",
        "`2.0` USD por modelo",
        "`max_retries: 3`",
        '`rate_limit_rpm_por_modelo: {"glm-5.4": 18.0}`',
        "18 RPM",
        "kimi-k3",
        "docs/catalogo-opencode-go-2026-12-21.json",
        "--resume",
    ):
        assert fragmento in readme, f"README.md no documenta {fragmento!r}"

    assert "modelo `gpt-5.6-luna`, alternativo `claude-haiku-5-5`, modo `rep0`" in evaluacion
    assert "`gpt-5.6-luna` el Juez es `claude-haiku-5-5`" in evaluacion_plano
    for fragmento in (
        "`3.0` / `2.0` USD",
        "`3` / `90.0` s",
        '`{"glm-5.4": 18.0}`',
        "`max_retries: 3`",
        "18 RPM",
        "`kimi-k3`",
        "USD 3.0",
        "USD 2.0",
        "familia",
        "--resume",
    ):
        assert fragmento in evaluacion, f"docs/evaluacion-v0.1.md no documenta {fragmento!r}"

    for fragmento in (
        "`presupuesto_usd: 3.0`",
        "`presupuesto_por_modelo_usd: 2.0`",
        "`max_retries: 3`",
        '`rate_limit_rpm_por_modelo: {"glm-5.4": 18.0}`',
        "18 rpm",
        "`--resume`",
        "append",
        "categorias_opcionales",
        "orden estricto",
        "catálogo",
    ):
        assert fragmento in reproducibilidad_lower, f"docs/reproducibilidad.md no documenta {fragmento!r}"

    for fragmento in (
        "112 Tareas",
        "7 reutilizadas de Vox",
        "2 tool calling",
        "5 memoria",
        "73 de 80",
        "categorias_opcionales",
        "--resume",
        "usage_opencode",
        "USD 3/2",
        "max_retries 3",
        "18 RPM",
        "glm-5.4",
        "gpt-5.6-luna",
        "claude-haiku-5-5",
    ):
        assert fragmento in changelog, f"CHANGELOG.md no documenta {fragmento!r}"


def test_documentacion_sin_conteos_ni_topes_viejos() -> None:
    textos = {
        "README.md": _leer(README),
        "docs/evaluacion-v0.1.md": _leer(EVALUACION),
        "docs/reproducibilidad.md": _leer(REPO_ROOT / "docs" / "reproducibilidad.md"),
        "CHANGELOG.md": _leer(CHANGELOG),
        "ATTRIBUTION.md": _leer(REPO_ROOT / "ATTRIBUTION.md"),
        "docs/reportes/v0.1/README.md": _leer(REPORTES_README),
    }
    for nombre, texto in textos.items():
        assert "120 Tareas" not in texto, f"{nombre} conserva el conteo viejo de 120 Tareas"
        assert "15 Tareas reutilizadas" not in texto, f"{nombre} conserva 15 Tareas reutilizadas"
        assert "tope de USD 1" not in texto, f"{nombre} conserva el tope viejo de USD 1"
        assert "USD 5/1" not in texto, f"{nombre} conserva el presupuesto viejo USD 5/1"
    assert "vx-tc-08" not in textos["README.md"]
    assert "vx-mem-07" not in textos["README.md"]
    vox = _leer(VOX_DOC)
    for fragmento in ("7 Tareas", "73", "112 Tareas", "vox.jsonl", "MIT"):
        assert fragmento in vox, f"docs/vox-pendiente-p2.md no menciona {fragmento!r}"


def test_changelog_y_carpeta_reportes_v01_sin_datos_falsos() -> None:
    changelog = _leer(CHANGELOG)
    for fragmento in (
        "[v0.1.0]",
        "2026-12-21",
        "112 Tareas",
        "rag-sin",
        "Vox",
        "calibración humana",
        "MIT",
        "CC-BY-4.0",
        "Docker",
        "pendiente",
    ):
        assert fragmento in changelog, f"CHANGELOG.md no menciona {fragmento!r}"

    assert REPORTES_README.is_file()
    reportes = _leer(REPORTES_README)
    for fragmento in ("pendiente de corrida", "make eval", "report.json", "report.md", "--resume", "112"):
        assert fragmento in reportes

    report_json = REPO_ROOT / "docs" / "reportes" / "v0.1" / "report.json"
    if report_json.exists():
        reporte = json.loads(_leer(report_json))
        assert reporte.get("demo") is not True, "docs/reportes/v0.1 no puede contener un reporte DEMO"
        assert reporte.get("provider") == "openai-compatible"
    else:
        assert "pendiente de corrida" in reportes
        assert not (REPO_ROOT / "docs" / "reportes" / "v0.1" / "report.md").exists()
        archivos = sorted(ruta.name for ruta in (REPO_ROOT / "docs" / "reportes" / "v0.1").iterdir())
        assert archivos == ["README.md"]


def test_ci_verifica_manifiesto_v01_y_bloque_readme_sin_clave() -> None:
    ci = _leer(REPO_ROOT / ".github" / "workflows" / "ci.yml")
    assert "datasets/v0.1/banco.jsonl" in ci
    assert "datasets/v0.1/manifiesto.json" in ci
    assert "dataset verify" in ci
    assert "scripts/actualizar_readme_v01.py --check" in ci
    assert "demo --out runs/demo" in ci
    assert "OPENCODE_API_KEY" not in ci


def _archivos_versionados() -> list[Path]:
    resultado = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    )
    nombres = [nombre for nombre in resultado.stdout.decode("utf-8").split("\0") if nombre]
    return [REPO_ROOT / nombre for nombre in sorted(set(nombres))]


def test_barrido_de_secretos_y_pii_sintetica_en_archivos_versionados() -> None:
    archivos = _archivos_versionados()
    relativos = {ruta.relative_to(REPO_ROOT).as_posix() for ruta in archivos if ruta.exists()}
    assert ".env" not in relativos
    assert ".env.local" not in relativos
    assert "datasets/v0.1/banco.jsonl" in relativos
    assert "datasets/v0.1/manifiesto.json" in relativos
    assert "docs/evaluacion-v0.1.md" in relativos
    assert "docs/catalogo-opencode-go-2026-12-21.json" in relativos

    for ruta in archivos:
        if not ruta.is_file():
            continue
        try:
            texto = ruta.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        relativo = ruta.relative_to(REPO_ROOT).as_posix()
        for descripcion, patron in _PATRONES_CLAVE_ESTRICTA:
            assert patron.search(texto) is None, f"{descripcion} detectada en {relativo}"
        if not relativo.startswith("tests/"):
            coincidencia = _PATRON_SK_LARGO.search(texto)
            if coincidencia is not None:
                raise AssertionError(f"posible clave sk- larga en {relativo}: {coincidencia.group(0)[:8]}...")
        for correo in _PATRON_EMAIL.findall(texto):
            assert correo.lower().endswith(_DOMINIOS_SINTETICOS), (
                f"correo fuera de dominios sintéticos en {relativo}: {correo}"
            )
