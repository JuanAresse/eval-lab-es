"""CLI `eval-lab`: demo offline y corridas con Proveedor falso."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from eval_lab_es.calibration import (
    CLAVE_FILENAME,
    DEFAULT_N,
    DEFAULT_SEED,
    INSTRUCTIVO_FILENAME,
    RUBRICA_FILENAME,
    SHEET_FILENAME,
    analizar_calibracion,
    generar_hoja_calibracion,
)
from eval_lab_es.config import (
    load_api_key,
    load_models_config,
    parse_run_config,
    price_table,
    resolve_base_url,
)
from eval_lab_es.dataset import (
    escribir_manifiesto,
    file_sha256,
    generar_manifiesto,
    load_tasks,
    verificar_manifiesto,
)
from eval_lab_es.judge import FakeJudge, Judge
from eval_lab_es.providers.base import ChatProvider, ProviderError
from eval_lab_es.providers.fake import FakeProvider
from eval_lab_es.providers.openai_compatible import OpenAICompatibleProvider
from eval_lab_es.report import DEMO_BANNER, regenerate_report
from eval_lab_es.runner import run_corrida, tarea_usa_juez

DEMO_MODEL = "fake-model"
DEMO_N = 3
DEMO_K = [1, 2]
DEMO_SEED = 42
DEMO_FECHA = "2026-12-21"


def find_demo_dir() -> Path:
    """Ubica `datasets/demo` en el directorio actual o en la raíz del repo."""
    raiz_repo = Path(__file__).resolve().parents[2]
    for candidato in (Path.cwd() / "datasets" / "demo", raiz_repo / "datasets" / "demo"):
        if (candidato / "banco.jsonl").is_file() and (candidato / "guiones_fake.json").is_file():
            return candidato
    raise FileNotFoundError(
        "No se encontró datasets/demo/banco.jsonl con guiones_fake.json "
        "(ejecutá desde la raíz del repo o pasá --fake-script y --dataset)."
    )


def _lista_csv(valor: str) -> list[str]:
    return [parte.strip() for parte in valor.split(",") if parte.strip()]


def _lista_ks(valor: str) -> list[int]:
    partes = _lista_csv(valor)
    if not partes:
        raise ValueError("--k requiere al menos un valor entero (p. ej. --k 1,2)")
    try:
        return [int(parte) for parte in partes]
    except ValueError as exc:
        raise ValueError(f"--k debe ser una lista de enteros separados por comas: '{valor}'") from exc


def _cargar_config(ruta_texto: str) -> dict[str, Any]:
    ruta = Path(ruta_texto)
    try:
        data = json.loads(ruta.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"No se pudo leer la configuración {ruta}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"La configuración {ruta} no es JSON válido: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"La configuración {ruta} debe ser un objeto JSON")
    return data


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eval-lab",
        description="Banco abierto de tareas en español y harness reproducible.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    demo = subparsers.add_parser(
        "demo",
        help="Corre la demo offline con Proveedor falso, sin red ni claves.",
    )
    demo.add_argument("--out", default="runs/demo", help="Directorio de salida (default: runs/demo).")
    demo.add_argument("--run-id", default="demo", help="Identificador de la corrida (default: demo).")
    demo.add_argument(
        "--fecha",
        default=DEMO_FECHA,
        help=f"Fecha ISO que fija fecha_inicio/fecha_fin para reproducción (default: {DEMO_FECHA}).",
    )

    run = subparsers.add_parser(
        "run",
        help="Corre una Corrida contra un Banco de tareas con el Proveedor indicado.",
    )
    run.add_argument("--dataset", required=True, help="Banco de tareas en JSONL.")
    run.add_argument(
        "--manifest",
        default=None,
        help="Manifiesto del Banco; si se pasa, exige --schema y se verifica antes de correr.",
    )
    run.add_argument("--schema", default=None, help="JSON Schema v1 (obligatorio si se pasa --manifest).")
    run.add_argument("--config", required=True, help="Configuración de la corrida en JSON.")
    run.add_argument(
        "--provider",
        default="fake",
        choices=["fake", "openai-compatible"],
        help="Proveedor de chat (default: fake).",
    )
    run.add_argument("--out", required=True, help="Directorio de salida de artefactos.")
    run.add_argument("--models", default=None, help="Modelos separados por comas.")
    run.add_argument("--n", type=int, default=None, help="Repeticiones por Tarea (N).")
    run.add_argument("--k", default=None, help="Valores de k separados por comas (p. ej. 1,2).")
    run.add_argument("--seed", type=int, default=None, help="Semilla base (default: 42).")
    run.add_argument("--budget-usd", type=float, default=None, help="Tope de costo total en USD.")
    run.add_argument("--budget-per-model-usd", type=float, default=None, help="Tope de costo por modelo en USD.")
    run.add_argument("--max-workers", type=int, default=None, help="Concurrencia (default: 2).")
    run.add_argument("--max-tokens", type=int, default=None, help="Máximo de tokens de salida por request.")
    run.add_argument("--reasoning-effort", default=None, help="Esfuerzo de razonamiento (p. ej. low).")
    run.add_argument("--fake-script", default=None, help="Guion JSON del Proveedor falso.")
    run.add_argument(
        "--fake-judge-script",
        default=None,
        help="Guion JSON del Juez falso (obligatorio con --provider fake y --judge-mode distinto de off).",
    )
    run.add_argument("--run-id", default=None, help="Identificador de la corrida.")
    run.add_argument("--fecha", default=None, help="Fecha ISO que fija fecha_inicio/fecha_fin.")
    run.add_argument(
        "--judge-model",
        default=None,
        help="Modelo Juez (default: glm-5.4; si coincide con el modelo evaluado se usa el alternativo).",
    )
    run.add_argument("--judge-alternative-model", default=None, help="Modelo Juez alternativo (default: gpt-5.6-luna).")
    run.add_argument("--judge-mode", default=None, choices=["off", "rep0", "all"])
    run.add_argument(
        "--resume",
        action="store_true",
        help="Reanuda una corrida previa en --out: valida run_id/config/banco y ejecuta solo los intentos faltantes.",
    )

    report = subparsers.add_parser(
        "report",
        help="Regenera report.json y report.md desde run.json + attempts.jsonl (offline).",
    )
    report.add_argument("--run-dir", required=True, help="Directorio de la Corrida con run.json y attempts.jsonl.")
    report.add_argument(
        "--out-dir",
        default=None,
        help="Directorio de salida del reporte (default: el mismo --run-dir).",
    )

    dataset = subparsers.add_parser(
        "dataset",
        help="Genera o verifica el Manifiesto de un Banco de tareas (offline).",
    )
    dataset_subparsers = dataset.add_subparsers(dest="dataset_command", required=True)

    dataset_verify = dataset_subparsers.add_parser(
        "verify",
        help="Verifica offline hashes, schema, recuentos y composición contra el Manifiesto.",
    )
    dataset_verify.add_argument("--dataset", required=True, help="Banco de tareas en JSONL.")
    dataset_verify.add_argument("--manifest", required=True, help="Manifiesto JSON a verificar.")
    dataset_verify.add_argument(
        "--schema",
        default=None,
        help="JSON Schema v1 a verificar (default: datasets/schema/task.v1.schema.json).",
    )

    dataset_manifest = dataset_subparsers.add_parser(
        "manifest",
        help="Valida el Banco contra el schema y escribe su Manifiesto v1.",
    )
    dataset_manifest.add_argument("--dataset", required=True, help="Banco de tareas en JSONL.")
    dataset_manifest.add_argument("--schema", required=True, help="JSON Schema v1 del Banco.")
    dataset_manifest.add_argument("--out", required=True, help="Ruta del Manifiesto JSON de salida.")
    dataset_manifest.add_argument("--fecha", required=True, help="Fecha de congelamiento YYYY-MM-DD.")
    dataset_manifest.add_argument("--nota", default="", help="Nota libre para el Manifiesto (default: vacía).")

    calibration = subparsers.add_parser(
        "calibration",
        help="Calibración humana del Juez: hoja ciega y análisis de etiquetas (offline).",
        description=(
            "Genera una hoja ciega de Intentos con veredicto del Juez y analiza las etiquetas humanas "
            "para reportar acuerdo bruto, kappa de Cohen con IC bootstrap, matriz de confusión y desacuerdos."
        ),
    )
    calibration_subparsers = calibration.add_subparsers(dest="calibration_command", required=True)

    calibration_sheet = calibration_subparsers.add_parser(
        "sheet",
        aliases=["generate"],
        help="Genera hoja-calibracion.csv, rubrica.md, instructivo.md, clave.json y metadata.json.",
    )
    calibration_sheet.add_argument(
        "--run-dir",
        required=True,
        help="Directorio de la Corrida con attempts.jsonl (y run.json).",
    )
    calibration_sheet.add_argument(
        "--out",
        required=True,
        help="Directorio de salida de la hoja de calibración (no entregar clave.json a la persona anotadora).",
    )
    calibration_sheet.add_argument(
        "--dataset",
        default=None,
        help="Banco de tareas JSONL para el contexto de la hoja (default: el indicado en run.json si es accesible).",
    )
    calibration_sheet.add_argument(
        "--n",
        type=int,
        default=DEFAULT_N,
        help=f"Tamaño objetivo de la muestra (default: {DEFAULT_N}; si hay menos elegibles usa todos).",
    )
    calibration_sheet.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Semilla del muestreo estratificado por (modelo, categoría) (default: {DEFAULT_SEED}).",
    )

    calibration_analyze = calibration_subparsers.add_parser(
        "analyze",
        help="Lee el CSV etiquetado, lo une con clave.json y escribe calibracion.json y calibracion.md.",
    )
    calibration_analyze.add_argument(
        "--sheet",
        required=True,
        help="CSV devuelto con las columnas id_ciego, etiqueta_humana y nota.",
    )
    calibration_analyze.add_argument(
        "--run-dir",
        required=True,
        help="Directorio de la Corrida (o ruta directa a clave.json).",
    )
    calibration_analyze.add_argument(
        "--out",
        required=True,
        help="Directorio de salida de calibracion.json y calibracion.md.",
    )
    calibration_analyze.add_argument(
        "--clave",
        default=None,
        help="Ruta explícita a clave.json (default: junto a la hoja, en --out o en --run-dir).",
    )
    calibration_analyze.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Semilla del bootstrap (default: {DEFAULT_SEED}).",
    )
    calibration_analyze.add_argument(
        "--evaluador",
        default=None,
        help="Nombre o descripción de quién completó la hoja ciega (se persiste en calibracion.json).",
    )
    calibration_analyze.add_argument(
        "--evaluador-tipo",
        default=None,
        choices=("persona", "agente_externo", "otro"),
        help="Tipo de evaluador (se persiste en calibracion.json).",
    )
    return parser


def _linea_resumen(run: dict[str, Any], out_dir: Path) -> str:
    partes: list[str] = [f"Corrida '{run['run_id']}' ({run['provider']}) escrita en {out_dir}"]
    for modelo in run["modelos"]:
        general = run["resumen_metricas"].get(modelo, {}).get("general", {})
        pass_k = general.get("pass_k", {})
        valores = ", ".join(
            f"pass^{k}={valor:.4f}" if isinstance(valor, float) else f"pass^{k}=—" for k, valor in pass_k.items()
        )
        partes.append(f"{modelo}: intentos={general.get('n_intentos', 0)} {valores}")
    if run["provider"] == "fake":
        partes.append(DEMO_BANNER)
    return " | ".join(partes)


def _cmd_demo(args: argparse.Namespace) -> int:
    demo_dir = find_demo_dir()
    dataset_path = demo_dir / "banco.jsonl"
    tasks = load_tasks(dataset_path)
    proveedor = FakeProvider.from_file(demo_dir / "guiones_fake.json")
    out_dir = Path(args.out)
    run = run_corrida(
        provider_name="fake",
        provider=proveedor,
        dataset_path=dataset_path,
        tasks=tasks,
        out_dir=out_dir,
        run_id=str(args.run_id),
        models=[DEMO_MODEL],
        n=DEMO_N,
        ks=list(DEMO_K),
        seed=DEMO_SEED,
        max_workers=1,
        budget_usd=5.0,
        budget_per_model_usd=None,
        temperature=0.0,
        max_tokens=1024,
        judge_model=None,
        judge_mode="off",
        fecha=str(args.fecha),
        manifest_sha256=None,
    )
    print(_linea_resumen(run, out_dir))
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    config = _cargar_config(args.config)
    run_cfg = parse_run_config(config)
    provider_name = str(args.provider)
    if provider_name not in ("fake", "openai-compatible"):
        raise ValueError(f"Proveedor desconocido: '{provider_name}'")

    if args.models is not None:
        modelos = _lista_csv(args.models)
    else:
        modelos = list(run_cfg.modelos)
    if not modelos:
        if provider_name == "fake":
            modelos = [DEMO_MODEL]
        else:
            raise ValueError(
                "Se requiere al menos un modelo para --provider openai-compatible (--models o 'modelos' en la config)"
            )

    n = int(args.n if args.n is not None else run_cfg.n)
    if args.k is not None:
        ks = _lista_ks(args.k)
    elif run_cfg.k is not None:
        ks = list(run_cfg.k)
    else:
        ks = [1, 2] if n >= 2 else [1]

    seed = int(args.seed if args.seed is not None else run_cfg.semilla)
    budget_usd = float(args.budget_usd) if args.budget_usd is not None else run_cfg.presupuesto_usd
    budget_per_model_usd = (
        float(args.budget_per_model_usd)
        if args.budget_per_model_usd is not None
        else run_cfg.presupuesto_por_modelo_usd
    )
    max_workers = int(args.max_workers if args.max_workers is not None else run_cfg.max_workers)
    temperature = run_cfg.temperatura
    max_tokens = int(args.max_tokens if args.max_tokens is not None else run_cfg.max_tokens)
    reasoning_effort = args.reasoning_effort if args.reasoning_effort is not None else run_cfg.reasoning_effort
    judge_mode = str(args.judge_mode if args.judge_mode is not None else run_cfg.juez.modo)
    judge_model = args.judge_model if args.judge_model is not None else run_cfg.juez.modelo
    judge_alternative_model = (
        args.judge_alternative_model if args.judge_alternative_model is not None else run_cfg.juez.modelo_alternativo
    )
    run_id = str(args.run_id if args.run_id is not None else (run_cfg.run_id or "run"))

    dataset_path = Path(args.dataset)
    schema_path = Path(args.schema) if args.schema is not None else None
    manifest_sha256: str | None = None
    if args.manifest is not None:
        if schema_path is None:
            raise ValueError("--schema es obligatorio cuando se pasa --manifest para verificar el Manifiesto")
        manifest_path = Path(args.manifest)
        verificar_manifiesto(dataset_path, manifest_path, schema_path=schema_path)
        manifest_sha256 = file_sha256(manifest_path)
    tasks = load_tasks(dataset_path, schema=schema_path)

    base_url: str | None = None
    proveedor: ChatProvider
    juez: Judge | None = None
    judge_provider: ChatProvider | None = None
    catalogo = load_models_config()
    familias = {modelo.nombre: modelo.familia for modelo in catalogo.values() if modelo.familia}
    if provider_name == "fake":
        script_path = Path(args.fake_script) if args.fake_script is not None else find_demo_dir() / "guiones_fake.json"
        proveedor = FakeProvider.from_file(script_path)
        if judge_mode != "off" and any(tarea_usa_juez(tarea) for tarea in tasks):
            if args.fake_judge_script is None:
                raise ValueError(
                    "judge_mode activo con Proveedor falso requiere --fake-judge-script (guion JSON del Juez falso)"
                )
            juez = FakeJudge.from_file(
                Path(args.fake_judge_script),
                modelo_juez=judge_model,
                modelo_alternativo=judge_alternative_model,
            )
    else:
        api_key = load_api_key()
        base_url = resolve_base_url()
        precios = price_table(catalogo)
        proveedor = OpenAICompatibleProvider(
            base_url=base_url,
            api_key=api_key,
            session_id=f"eval-lab-es-{run_id}",
            timeout_s=run_cfg.timeout_s,
            max_retries=run_cfg.max_retries,
            presupuesto_usd=budget_usd,
            presupuesto_por_modelo_usd=budget_per_model_usd,
            precios=precios,
            rate_limit_rpm_por_modelo=run_cfg.rate_limit_rpm_por_modelo,
        )
        # El Juez reutiliza el mismo Proveedor (misma URL base, clave y sesión).
        judge_provider = proveedor

    try:
        run = run_corrida(
            provider_name=provider_name,
            provider=proveedor,
            dataset_path=dataset_path,
            tasks=tasks,
            out_dir=Path(args.out),
            run_id=run_id,
            models=modelos,
            n=n,
            ks=ks,
            seed=seed,
            max_workers=max_workers,
            budget_usd=budget_usd,
            budget_per_model_usd=budget_per_model_usd,
            temperature=temperature,
            max_tokens=max_tokens,
            reasoning_effort=reasoning_effort,
            judge_model=judge_model,
            judge_mode=judge_mode,
            judge=juez,
            judge_provider=judge_provider,
            judge_alternative_model=judge_alternative_model,
            judge_families=familias,
            fecha=args.fecha,
            manifest_sha256=manifest_sha256,
            base_url=base_url,
            resume=bool(args.resume),
        )
    finally:
        if isinstance(proveedor, OpenAICompatibleProvider):
            proveedor.close()
    print(_linea_resumen(run, Path(args.out)))
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    out_dir = Path(args.out_dir) if args.out_dir is not None else run_dir
    report = regenerate_report(run_dir, out_dir)
    print(
        f"Reporte regenerado en {out_dir} "
        f"(run_id={report.get('run_id')}, estado={report.get('estado')}, modelos={len(report.get('modelos') or {})})"
    )
    return 0


def _cmd_dataset_verify(args: argparse.Namespace) -> int:
    manifiesto = verificar_manifiesto(args.dataset, args.manifest, schema_path=args.schema)
    print(f"Manifiesto válido para {args.dataset}: {manifiesto['n_tareas']} Tareas.")
    return 0


def _cmd_dataset_manifest(args: argparse.Namespace) -> int:
    manifiesto = generar_manifiesto(
        args.dataset,
        args.schema,
        args.fecha,
        nota=str(args.nota),
    )
    ruta = escribir_manifiesto(manifiesto, args.out)
    print(f"Manifiesto escrito en {ruta}: {manifiesto['n_tareas']} Tareas (sha256_banco={manifiesto['sha256_banco']}).")
    return 0


def _cmd_calibration_sheet(args: argparse.Namespace) -> int:
    metadata = generar_hoja_calibracion(
        Path(args.run_dir),
        Path(args.out),
        dataset_path=args.dataset,
        n=int(args.n),
        seed=int(args.seed),
    )
    suficiente = "sí" if metadata["suficiente_para_informe"] else "no"
    print(
        f"Hoja de calibración generada en {args.out}: n={metadata['n']} (objetivo {metadata['n_objetivo']}), "
        f"elegibles={metadata['elegibles']}, suficiente_para_informe={suficiente}. "
        f"Entregá solo {SHEET_FILENAME}, {RUBRICA_FILENAME} e {INSTRUCTIVO_FILENAME}; "
        f"no compartas {CLAVE_FILENAME} ni metadata.json antes de etiquetar."
    )
    return 0


def _cmd_calibration_analyze(args: argparse.Namespace) -> int:
    resultado = analizar_calibracion(
        Path(args.sheet),
        Path(args.run_dir),
        Path(args.out),
        clave_path=args.clave,
        bootstrap_seed=int(args.seed),
        evaluador=args.evaluador,
        evaluador_tipo=args.evaluador_tipo,
    )
    kappa = resultado.get("kappa")
    kappa_texto = "—" if kappa is None else f"{float(kappa):.4f}"
    suficiente = "sí" if resultado["suficiente_para_informe"] else "no"
    print(
        f"Calibración analizada en {args.out}: N={resultado['n']}, "
        f"acuerdo_bruto={float(resultado['acuerdo_bruto']):.4f}, kappa={kappa_texto}, "
        f"suficiente_para_informe={suficiente}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """Punto de entrada de `eval-lab`."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            return _cmd_demo(args)
        if args.command == "run":
            return _cmd_run(args)
        if args.command == "report":
            return _cmd_report(args)
        if args.command == "dataset":
            if args.dataset_command == "verify":
                return _cmd_dataset_verify(args)
            if args.dataset_command == "manifest":
                return _cmd_dataset_manifest(args)
        if args.command == "calibration":
            if args.calibration_command in ("sheet", "generate"):
                return _cmd_calibration_sheet(args)
            if args.calibration_command == "analyze":
                return _cmd_calibration_analyze(args)
    except ProviderError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    parser.error(f"Comando desconocido: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
