"""Actualiza de forma determinista el bloque de resultados v0.1 en README.md.

Lee `docs/reportes/v0.1/report.json` (y `calibracion.json` junto a él si existe)
y reemplaza el contenido entre `<!-- RESULTADOS-V01:INICIO -->` y
`<!-- RESULTADOS-V01:FIN -->` con:

- condiciones de la corrida (fecha, commit, hashes del banco y manifiesto, N,
  k, semilla, costo total y estado);
- tabla por modelo con pass^k e IC 95 % (bootstrap; Wilson para k=1), N de
  Tareas/Intentos, errores, tasa de error, costo USD y latencia p50/p95;
- estado de calibración humana del Juez (pendiente de etiquetado humano o
  N/acuerdo bruto/κ/IC si `calibracion.json` existe y es suficiente).

Sin `report.json` deja el bloque marcado explícitamente como «pendiente de
corrida» y no inventa cifras. Con `--check` no escribe: devuelve 0 si el README
ya está sincronizado y 1 si está desactualizado.

Uso
---
    python scripts/actualizar_readme_v01.py [--report PATH] [--calibracion PATH]
        [--readme README.md] [--check]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPORT = Path("docs/reportes/v0.1/report.json")
DEFAULT_README = Path("README.md")
REPORTE_CANONICO = "docs/reportes/v0.1/report.md"
GUIA_METODOLOGIA = "docs/evaluacion-v0.1.md"
GUIA_CALIBRACION = "docs/calibracion-humana.md"

MARCADOR_INICIO = "<!-- RESULTADOS-V01:INICIO -->"
MARCADOR_FIN = "<!-- RESULTADOS-V01:FIN -->"

DEMO_BANNER = "DEMO — Proveedor falso, cifras no miden modelos reales"
MINIMO_CALIBRACION = 40


class ErrorReadme(ValueError):
    """Error de dominio al leer el reporte/README o los marcadores."""


def _mapping(valor: Any) -> Mapping[str, Any]:
    return valor if isinstance(valor, Mapping) else {}


def _fmt(valor: Any, decimales: int = 4) -> str:
    if valor is None:
        return "—"
    if isinstance(valor, bool):
        return "sí" if valor else "no"
    if isinstance(valor, float):
        return f"{valor:.{decimales}f}"
    return str(valor)


def _fmt_usd(valor: Any) -> str:
    if valor is None:
        return "no disponible"
    return f"{float(valor):.6f}"


def _fmt_par(valor: Any) -> str:
    if not isinstance(valor, (list, tuple)) or len(valor) != 2:
        return "—"
    return f"[{_fmt(valor[0])}, {_fmt(valor[1])}]"


def _fmt_ic_cell(ic: Any, k: int) -> str:
    datos = _mapping(ic)
    bootstrap = _fmt_par(datos.get("bootstrap"))
    if k == 1:
        wilson = _fmt_par(datos.get("wilson_k1"))
        if wilson != "—":
            return f"{bootstrap} · Wilson {wilson}"
    return bootstrap


def _ks_de_reporte(reporte: Mapping[str, Any], condiciones: Mapping[str, Any]) -> list[int]:
    ks_raw = condiciones.get("k")
    if isinstance(ks_raw, list) and ks_raw:
        ks: list[int] = []
        for valor in ks_raw:
            if isinstance(valor, int) and not isinstance(valor, bool) and valor >= 1:
                ks.append(valor)
        if ks:
            return ks
    modelos = _mapping(reporte.get("modelos"))
    for datos in modelos.values():
        pass_k = _mapping(_mapping(_mapping(datos).get("general")).get("pass_k"))
        if pass_k:
            return sorted(int(clave) for clave in pass_k if str(clave).isdigit())
    return [1, 2]


def _fila_modelo(
    modelo: str,
    general: Mapping[str, Any],
    ks: Sequence[int],
    costo_modelo: Any = None,
) -> str:
    celdas: list[str] = [
        f"`{modelo}`",
        str(general.get("n_tareas", 0)),
        str(general.get("n_intentos", 0)),
    ]
    pass_k = _mapping(general.get("pass_k"))
    ic95 = _mapping(general.get("ic95"))
    for k in ks:
        celdas.append(_fmt(pass_k.get(str(k))))
        celdas.append(_fmt_ic_cell(ic95.get(str(k)), k))
    errores = _mapping(general.get("errores"))
    total_errores = errores.get("total")
    if total_errores is None and errores:
        proveedor = errores.get("proveedor", 0)
        ejecucion = errores.get("ejecucion", 0)
        if isinstance(proveedor, int) and isinstance(ejecucion, int):
            total_errores = proveedor + ejecucion
    latencia = _mapping(general.get("latencia_ms"))
    celdas += [
        _fmt(total_errores),
        _fmt(general.get("tasa_error", 0.0)),
        _fmt_usd(
            costo_modelo
            if isinstance(costo_modelo, (int, float)) and not isinstance(costo_modelo, bool)
            else general.get("costo_usd")
        ),
        _fmt(latencia.get("p50"), decimales=2),
        _fmt(latencia.get("p95"), decimales=2),
    ]
    return "| " + " | ".join(celdas) + " |"


def _linea_calibracion(calibracion: Mapping[str, Any] | None) -> str:
    enlace = f"Ver [`{GUIA_CALIBRACION}`]({GUIA_CALIBRACION})."
    if not isinstance(calibracion, Mapping) or not calibracion:
        return f"- Calibración humana del Juez: **pendiente de etiquetado humano**. {enlace}"
    if calibracion.get("pendiente") is True:
        return f"- Calibración humana del Juez: **pendiente de etiquetado humano**. {enlace}"
    estado = calibracion.get("estado")
    if isinstance(estado, str) and estado.lower().startswith("pendiente"):
        return f"- Calibración humana del Juez: **pendiente de etiquetado humano**. {enlace}"

    n = calibracion.get("n")
    acuerdo = _fmt(calibracion.get("acuerdo_bruto"))
    kappa = _fmt(calibracion.get("kappa"))
    ic = _fmt_par(calibracion.get("ic95_kappa"))
    insuficiente = calibracion.get("suficiente_para_informe") is False or calibracion.get("suficiente") is False
    if isinstance(n, int) and not isinstance(n, bool) and n < MINIMO_CALIBRACION:
        insuficiente = True
    if insuficiente:
        texto = (
            "- Calibración humana del Juez: **pendiente de etiquetado humano** — muestra insuficiente "
            f"(N = {_fmt(n)} < {MINIMO_CALIBRACION}, mínimo para informe); valores preliminares: "
            f"acuerdo bruto = {acuerdo}, κ de Cohen = {kappa}"
        )
        if ic != "—":
            texto += f", IC 95% κ = {ic}"
        return f"{texto}. {enlace}"
    tipo_evaluador = calibracion.get("evaluador_tipo")
    if tipo_evaluador == "agente_externo":
        prefijo = "Calibración del Juez con agente externo (no humana)"
    elif tipo_evaluador == "persona":
        prefijo = "Calibración humana del Juez"
    else:
        prefijo = "Calibración del Juez (evaluador ciego)"
    texto = f"- {prefijo}: N = {_fmt(n)}, acuerdo bruto = {acuerdo}, κ de Cohen = {kappa}"
    if ic != "—":
        texto += f", IC 95% κ = {ic}"
    return f"{texto}. {enlace}"


def _render_pendiente() -> str:
    return "\n".join(
        [
            MARCADOR_INICIO,
            "## Resultados medidos v0.1",
            "",
            "**Corrida real multi-modelo pendiente de ejecutar** (`pendiente de corrida`): todavía no existe "
            "`docs/reportes/v0.1/report.json`. Las cifras reales se insertan en esta sección con "
            "`python scripts/actualizar_readme_v01.py` cuando el owner ejecute `make eval` con "
            "`OPENCODE_API_KEY`. Este bloque no inventa números; la demo offline con el **Proveedor falso** "
            "está marcada como DEMO y no mide modelos reales.",
            "",
            f"Metodología y condiciones: [`{GUIA_METODOLOGIA}`]({GUIA_METODOLOGIA}). "
            f"Reporte completo (se genera con la corrida real): `{REPORTE_CANONICO}`.",
            MARCADOR_FIN,
        ]
    )


def render_bloque(reporte: Mapping[str, Any], calibracion: Mapping[str, Any] | None) -> str:
    """Renderiza el bloque completo (con marcadores) a partir de report.json y calibración."""
    condiciones = _mapping(reporte.get("condiciones"))
    dataset = _mapping(reporte.get("dataset"))
    modelos = _mapping(reporte.get("modelos"))
    ks = _ks_de_reporte(reporte, condiciones)

    modelos_lista_raw = condiciones.get("modelos")
    if isinstance(modelos_lista_raw, list) and all(isinstance(m, str) for m in modelos_lista_raw):
        modelos_lista = [str(m) for m in modelos_lista_raw]
    else:
        modelos_lista = [str(m) for m in modelos.keys()]

    lineas: list[str] = [MARCADOR_INICIO, "## Resultados medidos v0.1", ""]
    banner = reporte.get("banner")
    if reporte.get("demo") is True or reporte.get("provider") == "fake":
        lineas.append(f"> **{banner or DEMO_BANNER}**")
        lineas.append("")
    estado = reporte.get("estado")
    motivo = reporte.get("motivo_cierre")
    if estado and estado != "completa":
        lineas.append(f"> **Atención — corrida `{estado}`:** {motivo or '—'}")
        lineas.append("")
    lineas.append(
        f"Corrida `{_fmt(reporte.get('run_id'))}` · proveedor `{_fmt(reporte.get('provider'))}` "
        f"· estado `{_fmt(estado)}`."
    )
    lineas.append("")

    fecha_inicio = reporte.get("fecha_inicio", condiciones.get("fecha_inicio"))
    fecha_fin = reporte.get("fecha_fin", condiciones.get("fecha_fin"))
    commit = reporte.get("commit", condiciones.get("commit"))
    n_tareas = dataset.get("n_tareas", condiciones.get("n_tareas"))
    sha_banco = dataset.get("sha256", condiciones.get("dataset_sha256"))
    sha_manifiesto = dataset.get("manifest_sha256", condiciones.get("manifest_sha256"))
    k_texto = ", ".join(str(k) for k in ks)
    lineas.append(f"- Fecha: inicio `{_fmt(fecha_inicio)}` · fin `{_fmt(fecha_fin)}`")
    lineas.append(
        f"- Commit: `{_fmt(commit)}` · Tareas: {_fmt(n_tareas)} · N = {_fmt(condiciones.get('n'))} "
        f"· k = {k_texto} · semilla = {_fmt(condiciones.get('semilla'))}"
    )
    lineas.append(f"- Banco sha256: `{_fmt(sha_banco)}` · manifiesto sha256: `{_fmt(sha_manifiesto)}`")
    costo = _mapping(reporte.get("costo"))
    lineas.append(
        f"- Costo total: {_fmt_usd(costo.get('total_usd'))} USD "
        f"(modelos {_fmt_usd(costo.get('modelos_usd'))} USD, Juez {_fmt_usd(costo.get('juez_usd'))} USD)"
    )
    lineas.append(_linea_calibracion(calibracion))
    lineas.append("")

    columnas = ["Modelo", "Tareas", "Intentos"]
    for k in ks:
        columnas += [f"pass^{k}", f"IC 95% pass^{k}"]
    columnas += ["Errores", "Tasa error", "Costo (USD)", "p50 (ms)", "p95 (ms)"]
    lineas.append("| " + " | ".join(columnas) + " |")
    lineas.append("| " + " | ".join(["---"] * len(columnas)) + " |")
    costos_por_modelo = _mapping(_mapping(reporte.get("costos")).get("por_modelo"))
    if modelos_lista:
        for modelo in modelos_lista:
            general = _mapping(_mapping(modelos.get(modelo)).get("general"))
            lineas.append(_fila_modelo(modelo, general, ks, costos_por_modelo.get(modelo)))
    else:
        lineas.append("| — | 0 | 0 | " + " | ".join(["—"] * (2 * len(ks) + 5)) + " |")
    lineas.append("")
    lineas.append(
        f"Tabla generada por `scripts/actualizar_readme_v01.py` desde `docs/reportes/v0.1/report.json` "
        f"(no editar a mano). Reporte completo: [`{REPORTE_CANONICO}`]({REPORTE_CANONICO}) · "
        f"metodología: [`{GUIA_METODOLOGIA}`]({GUIA_METODOLOGIA})."
    )
    lineas.append(MARCADOR_FIN)
    return "\n".join(lineas)


def reemplazar_bloque(texto: str, bloque: str) -> str:
    """Reemplaza exactamente el bloque entre marcadores (incluidos los marcadores)."""
    inicio = texto.find(MARCADOR_INICIO)
    fin = texto.find(MARCADOR_FIN)
    if inicio == -1 or fin == -1:
        raise ErrorReadme(f"README sin marcadores {MARCADOR_INICIO} / {MARCADOR_FIN}; agregalos antes de actualizar")
    if fin < inicio:
        raise ErrorReadme(f"marcadores {MARCADOR_FIN} antes de {MARCADOR_INICIO}")
    if texto.find(MARCADOR_INICIO, inicio + 1) != -1 or texto.find(MARCADOR_FIN, fin + 1) != -1:
        raise ErrorReadme("marcadores RESULTADOS-V01 duplicados en README")
    return texto[:inicio] + bloque + texto[fin + len(MARCADOR_FIN) :]


def _leer_json(ruta: Path, descripcion: str) -> dict[str, Any]:
    try:
        texto = ruta.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ErrorReadme(f"No se pudo leer {descripcion} {ruta}: {exc}") from exc
    try:
        datos = json.loads(texto)
    except json.JSONDecodeError as exc:
        raise ErrorReadme(f"{descripcion} {ruta} no es JSON válido: {exc.msg}") from exc
    if not isinstance(datos, dict):
        raise ErrorReadme(f"{descripcion} {ruta} debe ser un objeto JSON")
    return datos


def _cargar_calibracion(
    ruta_explicita: Path | None,
    report_path: Path,
    reporte: Mapping[str, Any],
) -> dict[str, Any] | None:
    if ruta_explicita is not None:
        if not ruta_explicita.is_file():
            raise ErrorReadme(f"No existe la calibración {ruta_explicita}")
        return _leer_json(ruta_explicita, "la calibración")

    vecina = report_path.parent / "calibracion.json"
    if vecina.is_file():
        return _leer_json(vecina, "la calibración")
    embebida = reporte.get("calibracion")
    if isinstance(embebida, Mapping):
        return dict(embebida)
    return None


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Actualiza el bloque RESULTADOS-V01 de README desde docs/reportes/v0.1/report.json."
    )
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT, help="report.json de la corrida v0.1.")
    parser.add_argument(
        "--calibracion",
        type=Path,
        default=None,
        help="calibracion.json (default: calibracion.json junto al reporte si existe).",
    )
    parser.add_argument("--readme", type=Path, default=DEFAULT_README, help="README a actualizar (default: README.md).")
    parser.add_argument(
        "--check",
        action="store_true",
        help="No escribe: devuelve 0 si el README ya está sincronizado y 1 si está desactualizado.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    readme_path = Path(args.readme)
    report_path = Path(args.report)
    try:
        try:
            texto = readme_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise ErrorReadme(f"No se pudo leer el README {readme_path}: {exc}") from exc

        if report_path.is_file():
            reporte = _leer_json(report_path, "el reporte")
            if not isinstance(reporte.get("modelos"), Mapping):
                raise ErrorReadme(f"reporte inválido {report_path}: falta el objeto 'modelos'")
            calibracion = _cargar_calibracion(
                Path(args.calibracion) if args.calibracion is not None else None,
                report_path,
                reporte,
            )
            bloque = render_bloque(reporte, calibracion)
            if args.check:
                mensaje = f"README sincronizado con {report_path}"
            else:
                mensaje = f"README actualizado desde {report_path}"
        else:
            if args.calibracion is not None:
                ruta_calibracion = Path(args.calibracion)
                if not ruta_calibracion.is_file():
                    raise ErrorReadme(f"No existe la calibración {ruta_calibracion}")
            bloque = _render_pendiente()
            mensaje = f"pendiente de corrida: no existe {report_path}; bloque marcado como pendiente"

        nuevo = reemplazar_bloque(texto, bloque)
    except ErrorReadme as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.check:
        if nuevo == texto:
            print(mensaje)
            return 0
        print(
            "error: el bloque RESULTADOS-V01 de README está desactualizado; "
            "ejecutá `python scripts/actualizar_readme_v01.py`",
            file=sys.stderr,
        )
        return 1

    if nuevo != texto:
        readme_path.write_text(nuevo, encoding="utf-8", newline="\n")
    print(mensaje)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
