"""Check `regla-con-caso`: el paso del YAML sobre repos de mentira."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/regla-con-caso.yml"
EJEMPLO = ROOT / "examples/regla-con-caso.yml"
SCRIPT = ROOT / "scripts/regla_con_caso.py"
AGENTS = "# App\n\n- [R-app-001] Validar el total (origen: https://example.com/1)\n"


def workflow(ruta: Path) -> dict:
    return yaml.safe_load(ruta.read_text())


def paso() -> dict:
    job = workflow(WORKFLOW)["jobs"]["regla-con-caso"]
    return next(p for p in job["steps"] if p["name"] == "Cada regla con su caso")


def entrada(caso: str, id_: str = "R-app-001") -> str:
    return f"## {id_}\n\n- **Fecha:** 2026-12-24\n- **Caso:** {caso}\n"


def correr(
    tmp_path: Path, agents: str | None, incidentes: str | None, **archivos: str
) -> tuple[int, str]:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "tests/test_total.py").write_text("def test_total():\n    assert True\n")
    if agents is not None:
        (repo / "AGENTS.md").write_text(agents)
    if incidentes is not None:
        (repo / "docs/incidentes.md").write_text(incidentes)
    for nombre, texto in archivos.items():
        (repo / f"{nombre}.py").write_text(texto)
    guion = tmp_path / "paso.py"
    guion.write_text(paso()["run"])
    res = subprocess.run(
        [sys.executable, "-I", str(guion)],
        cwd=repo,
        env={"PATH": os.environ["PATH"]},
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode, res.stdout + res.stderr


def test_la_copia_incrustada_es_igual_al_script() -> None:
    assert paso()["run"] == SCRIPT.read_text(), "correr python3 scripts/incrustar-criterios.py"


@pytest.mark.parametrize(
    ("agents", "incidentes"),
    [
        (None, None),
        ("# App\n\n- Una regla sin ID\n", None),
        (AGENTS, entrada("tests/test_total.py::test_total")),
    ],
)
def test_pasa(tmp_path: Path, agents: str | None, incidentes: str | None) -> None:
    codigo, salida = correr(tmp_path, agents, incidentes)
    assert codigo == 0, salida


@pytest.mark.parametrize(
    ("agents", "incidentes", "motivo"),
    [
        (AGENTS, None, "no tiene entrada"),
        (AGENTS, entrada("pendiente"), "no tiene un caso"),
        (AGENTS, entrada("tests/test_borrado.py"), "no existe"),
        (AGENTS, entrada("tests/test_total.py::test_otro"), "no está en"),
        (AGENTS, entrada("../paso.py"), "no existe"),
        (AGENTS, entrada("docs/incidentes.md"), "no es una prueba"),
        (AGENTS, entrada("tests/test_total.py") * 2, "ID repetido"),
        ("# App\n", entrada("tests/test_total.py"), "no está en AGENTS.md"),
    ],
)
def test_falla_y_nombra_la_regla(
    tmp_path: Path, agents: str, incidentes: str | None, motivo: str
) -> None:
    codigo, salida = correr(tmp_path, agents, incidentes)
    assert codigo == 1
    assert "R-app-001" in salida
    assert motivo in salida


def test_un_modulo_del_repo_no_reemplaza_a_la_biblioteca_estandar(tmp_path: Path) -> None:
    """Un PR no puede poner el check en verde con un `re.py` propio."""
    codigo, _ = correr(tmp_path, AGENTS, None, re="raise SystemExit(0)")
    assert codigo == 1


def test_el_ejemplo_del_readme_pasa(tmp_path: Path) -> None:
    texto = (ROOT / "README.md").read_text().split("### `regla-con-caso.yml`", 1)[1]
    ejemplo = re.search(r"```markdown\n(.*?)```", texto, re.DOTALL)
    assert ejemplo
    registro = ejemplo[1].replace("backend/tests/", "tests/").replace("::test_total_con_descuento", "")
    codigo, salida = correr(tmp_path, "- [R-mi-repo-001] Validar\n", registro)
    assert codigo == 0, salida


def test_contrato_del_workflow_y_del_ejemplo() -> None:
    w = workflow(WORKFLOW)
    llamada = w[True]["workflow_call"]
    assert w["permissions"] == {"contents": "read"}
    assert list(w["jobs"]) == ["regla-con-caso"]
    assert w["jobs"]["regla-con-caso"]["name"] == "regla-con-caso"
    assert llamada["inputs"]["runner"]["default"] == "ubuntu-latest"
    assert "secrets" not in llamada
    assert paso()["shell"] == "python3 -I {0}"
    usos = re.findall(r"uses:\s*(\S+)", WORKFLOW.read_text())
    assert usos
    assert all(re.search(r"@[0-9a-f]{40}$", u) for u in usos)
    ejemplo = workflow(EJEMPLO)
    assert list(ejemplo[True]) == ["pull_request"]
    assert ejemplo["jobs"]["reglas"]["uses"].endswith("/regla-con-caso.yml@v1")
