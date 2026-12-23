#!/usr/bin/env python3
"""Compara los workflows que bloquean un merge con los checks que exige el ruleset.

Un workflow obligatorio es el que corre con pull_request y no está en la lista de
asesores. Reglas en docs/decisiones/0012-gate-por-workflow.md.

Uso (desde la raíz del repo; necesita PyYAML):

    uv run --no-project --with pyyaml==6.0.2 python scripts/verificar_gates.py --asesor selftest-asesor.yml

Sale con 0 si coinciden, 1 si hay diferencias y 3 (no_medido) si no pudo leer el ruleset.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml

RAIZ = Path(__file__).resolve().parents[1]
EVENTOS_DE_PR = ("pull_request", "pull_request_target")
FILTROS = ("paths", "paths-ignore")
ACCION = ".github/actions/ci-gate"
SIEMPRE = ("always()", "${{ always() }}")
# Id de la GitHub App de Actions. Un check de otra App no sale de un workflow.
APP_DE_ACTIONS = 15368


class SinMedir(Exception):
    """No se pudo leer el ruleset exportado."""


def leer_checks(ruta: Path) -> tuple[set[str], set[str]]:
    """Checks que el ruleset exige a los workflows, y gates que faltan agregarle.

    Raises:
        SinMedir: el archivo falta, no es JSON válido o no trae ningún check.
    """
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        requeridos = {
            c["context"] for c in datos["requeridos"] if c.get("integration_id") in (None, APP_DE_ACTIONS)
        }
        pendientes = set(datos.get("pendientes", []))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise SinMedir(f"{ruta}: {type(error).__name__}: {error}") from error
    if not requeridos:
        raise SinMedir(f"{ruta}: no trae checks requeridos")
    return requeridos, pendientes


def _eventos(flujo: dict[Any, Any]) -> dict[str, Any]:
    on = flujo.get("on", flujo.get(True))  # PyYAML lee la clave `on:` como True
    if isinstance(on, dict):
        return on
    return dict.fromkeys([on] if isinstance(on, str) else on or [])


def _jobs(job_id: str, job: dict[str, Any], flujos: dict[str, dict[Any, Any]]) -> dict[str, dict[str, Any]]:
    """Checks que produce un job: el suyo, o los del reutilizable local al que llama."""
    nombre = str(job.get("name", job_id))
    usado = str(job.get("uses", ""))
    if not usado:
        return {nombre: job}
    internos = flujos.get(Path(usado).name, {}).get("jobs", {}) if usado.startswith("./") else {}
    return {
        f"{nombre} / {check}": interno
        for interno_id, definicion in internos.items()
        for check, interno in _jobs(interno_id, definicion or {}, flujos).items()
    }


def _errores_del_gate(archivo: str, gate_id: str, jobs: dict[str, dict[str, Any]]) -> list[str]:
    gate = jobs[gate_id]
    errores = []
    if str(gate.get("if", "")).strip() not in SIEMPRE:
        errores.append(f"{archivo}: el job {gate_id} tiene que llevar `if: always()`")
    pasos = [p for p in gate.get("steps", []) if ACCION in str(p.get("uses", ""))]
    if not any("toJSON(needs)" in str(p.get("with", {}).get("needs", "")) for p in pasos):
        errores.append(f"{archivo}: el job {gate_id} no usa {ACCION}@v1 con needs: toJSON(needs)")
    needs = gate.get("needs", [])
    faltan = set(jobs) - {gate_id} - set([needs] if isinstance(needs, str) else needs)
    errores += [f"{archivo}: el job {job} no está en el needs de {gate_id}" for job in sorted(faltan)]
    return errores


def _errores_del_workflow(archivo: str, flujo: dict[Any, Any], flujos: dict[str, dict[Any, Any]]) -> list[str]:
    errores = []
    for evento, filtros in _eventos(flujo).items():
        if evento in EVENTOS_DE_PR:
            errores += [
                f"{archivo}: on.{evento} filtra con {f}; el check no aparece en los PRs que no tocan esas "
                "rutas. El filtro va en un job `changes`"
                for f in FILTROS
                if f in (filtros or {})
            ]
    jobs = {job_id: job or {} for job_id, job in flujo.get("jobs", {}).items()}
    gate_id = f"{Path(archivo).stem}-gate"
    if gate_id not in jobs:
        return [*errores, f"{archivo}: falta el job {gate_id}"]
    errores += _errores_del_gate(archivo, gate_id, jobs)
    for job_id, job in jobs.items():
        for check, definicion in _jobs(job_id, job, flujos).items():
            if definicion.get("continue-on-error", False) is not False:
                errores.append(f"{archivo}: {check} tiene continue-on-error y está detrás de {gate_id}")
    return errores


def _errores_del_ruleset(
    gates: set[str], producidos: set[str], de_asesores: set[str], requeridos: set[str], pendientes: set[str]
) -> list[str]:
    errores = [f"{g}: el gate no está en el ruleset ni como pendiente" for g in gates - requeridos - pendientes]
    errores += [f"{p}: figura como pendiente y ya está en el ruleset" for p in pendientes & requeridos]
    errores += [f"{p}: figura como pendiente y no es un gate" for p in pendientes - gates - requeridos]
    for check in requeridos - producidos:
        quien = "solo lo produce un workflow asesor" if check in de_asesores else "ningún workflow lo produce"
        errores.append(f"{check}: el ruleset lo exige y {quien}")
    return errores


def diferencias(carpeta: Path, requeridos: set[str], pendientes: set[str], asesores: set[str]) -> list[str]:
    """Diferencias entre los workflows de `carpeta` y los checks del ruleset."""
    flujos = {p.name: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(carpeta.glob("*.y*ml"))}
    errores: list[str] = []
    gates: set[str] = set()
    producidos: set[str] = set()
    de_asesores: set[str] = set()
    for archivo, flujo in flujos.items():
        if not set(_eventos(flujo)) & set(EVENTOS_DE_PR):
            continue
        checks = {c for j, job in flujo["jobs"].items() for c in _jobs(j, job or {}, flujos)}
        if archivo in asesores:
            de_asesores |= checks
            continue
        producidos |= checks
        errores += _errores_del_workflow(archivo, flujo, flujos)
        gates |= checks & {f"{Path(archivo).stem}-gate"}
    return errores + sorted(_errores_del_ruleset(gates, producidos, de_asesores, requeridos, pendientes))


def main() -> int:
    """Punto de entrada."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--workflows", type=Path, default=RAIZ / ".github/workflows")
    parser.add_argument("--ruleset", type=Path, default=RAIZ / ".github/rulesets/checks-requeridos.json")
    parser.add_argument("--asesor", action="append", default=[], help="workflow que no bloquea (repetible)")
    args = parser.parse_args()
    try:
        requeridos, pendientes = leer_checks(args.ruleset)
    except SinMedir as error:
        print(f"no_medido: {error}", file=sys.stderr)
        return 3
    errores = diferencias(args.workflows, requeridos, pendientes, set(args.asesor))
    for error in errores:
        print(f"::error::{error}")
    for pendiente in sorted(pendientes):
        print(f"::notice::{pendiente}: falta agregarlo al ruleset (lo hace una persona)")
    print(f"gates: {'diferencias=' + str(len(errores)) if errores else 'ok'}")
    return 1 if errores else 0


if __name__ == "__main__":
    raise SystemExit(main())
