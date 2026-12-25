#!/usr/bin/env python3
"""Copia los scripts que corren dentro de un workflow reutilizable al paso que los usa.

Los workflows reutilizables corren con el checkout del repo que llama, así que un job no
puede leer scripts/ de este repo: lleva el script incrustado. Este archivo es la única
forma de actualizar esas copias; tests/criterios falla si una difiere de su script.

Uso (desde la raíz del repo): python3 scripts/incrustar-criterios.py
"""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
# (script, workflow, paso)
COPIAS = [
    ("criterios.py", "gates.yml", "Matriz por criterio"),
    ("regla_con_caso.py", "regla-con-caso.yml", "Cada regla con su caso"),
]
SANGRIA = " " * 10


def incrustar(yaml_texto: str, script: str, paso: str) -> str:
    """Reemplaza el bloque ``run: |`` del paso por el script, con la sangría del bloque."""
    lineas = yaml_texto.split("\n")
    inicio = lineas.index(f"      - name: {paso}")
    run = next(i for i in range(inicio, len(lineas)) if lineas[i].strip() == "run: |")
    fin = run + 1
    while fin < len(lineas) and (lineas[fin] == "" or lineas[fin].startswith(SANGRIA)):
        fin += 1
    while lineas[fin - 1] == "":
        fin -= 1
    bloque = [SANGRIA + linea if linea else "" for linea in script.rstrip("\n").split("\n")]
    return "\n".join(lineas[: run + 1] + bloque + lineas[fin:])


def main() -> int:
    for script, workflow, paso in COPIAS:
        destino = ROOT / ".github/workflows" / workflow
        fuente = (ROOT / "scripts" / script).read_text()
        destino.write_text(incrustar(destino.read_text(), fuente, paso))
        print(f"scripts/{script} incrustado en .github/workflows/{workflow}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
