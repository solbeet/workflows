"""Gate por workflow (V25, #34): la acción ci-gate y el control ruleset ↔ workflows.

Todo con archivos en un tmp o con los del repo; no llama a GitHub.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from verificar_gates import SinMedir, diferencias, leer_checks  # noqa: E402

ACCION = ROOT / ".github/actions/ci-gate/action.yml"
WORKFLOWS = ROOT / ".github/workflows"
RULESET = ROOT / ".github/rulesets/checks-requeridos.json"
ASESOR = {"selftest-asesor.yml"}


# --- La acción: decide con los resultados de `needs` -------------------------------------


def correr_gate(needs: object) -> tuple[int, str]:
    paso = yaml.safe_load(ACCION.read_text())["runs"]["steps"][0]
    texto = needs if isinstance(needs, str) else json.dumps(needs)
    res = subprocess.run(
        [sys.executable, "-c", paso["run"]],
        env={**os.environ, "NEEDS": texto},
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode, res.stdout + res.stderr


def resultados(**jobs: str) -> dict[str, object]:
    return {job: {"result": r, "outputs": {}} for job, r in jobs.items()}


@pytest.mark.parametrize("malo", ["failure", "cancelled", "", "algo-nuevo"])
def test_ca_34_1_un_job_que_no_paso_frena_y_se_nombra(malo: str) -> None:
    codigo, salida = correr_gate(resultados(lint="success", tests=malo))
    assert codigo == 1
    assert "tests" in salida
    assert "::error::" in salida


def test_ca_34_1_success_y_salteados_pasan() -> None:
    assert correr_gate(resultados(lint="success", tests="skipped"))[0] == 0


@pytest.mark.parametrize("vacio", ["", "{}", "no es json", "[]"])
def test_ca_34_1_sin_resultados_no_pasa(vacio: str) -> None:
    codigo, salida = correr_gate(vacio)
    assert codigo == 1
    assert "no_medido" in salida


# --- El control: workflows, gates y ruleset dicen lo mismo -------------------------------

GATE = {
    "if": "always()",
    "needs": ["ci"],
    "runs-on": "ubuntu-latest",
    "steps": [
        {
            "uses": "solbeet/workflows/.github/actions/ci-gate@v1",
            "with": {"needs": "${{ toJSON(needs) }}"},
        }
    ],
}


def flujo(on: object = "pull_request", gate: dict | None = None, **jobs: dict) -> dict:
    normales = jobs or {"ci": {"runs-on": "x"}}
    return {"on": on, "jobs": {**normales, "ci-gate": {**GATE, **(gate or {})}}}


def controlar(
    carpeta: Path, flujos: dict[str, dict], checks: list[str], pendientes: list[str] | None = None
) -> list[str]:
    for nombre, contenido in flujos.items():
        (carpeta / nombre).write_text(yaml.safe_dump(contenido))
    return diferencias(carpeta, set(checks), set(pendientes or []), {"asesor.yml"})


def test_ca_34_2_el_gate_corre_siempre_y_no_con_not_cancelled(tmp_path: Path) -> None:
    assert controlar(tmp_path, {"ci.yml": flujo()}, ["ci-gate"]) == []
    for mala in ("!cancelled()", "success() || failure()", None):
        gate = {"if": mala} if mala else {"if": "success()"}
        (error,) = controlar(tmp_path, {"ci.yml": flujo(gate=gate)}, ["ci-gate"])
        assert "always()" in error


def test_ca_34_2_el_gate_usa_la_accion_con_todos_los_needs(tmp_path: Path) -> None:
    (error,) = controlar(
        tmp_path, {"ci.yml": flujo(gate={"steps": [{"run": "true"}]})}, ["ci-gate"]
    )
    assert "ci-gate@" in error


@pytest.mark.parametrize("filtro", ["paths", "paths-ignore"])
def test_ca_34_3_filtro_de_rutas_en_pull_request(tmp_path: Path, filtro: str) -> None:
    con_filtro = flujo(on={"pull_request": {filtro: ["src/**"]}})
    (error,) = controlar(tmp_path, {"ci.yml": con_filtro}, ["ci-gate"])
    assert "ci.yml" in error
    assert filtro in error


def test_ca_34_3_push_con_filtro_y_asesor_pasan(tmp_path: Path) -> None:
    flujos = {
        "ci.yml": flujo(on={"pull_request": None, "push": {"paths": ["src/**"]}}),
        "asesor.yml": {"on": {"pull_request": {"paths": ["x"]}}, "jobs": {"nota": {}}},
        "publicar.yml": {"on": {"push": {"tags": ["v*"]}}, "jobs": {"imagen": {}}},
    }
    assert controlar(tmp_path, flujos, ["ci-gate"]) == []


def test_ca_34_4_job_fuera_del_gate(tmp_path: Path) -> None:
    flujos = {"ci.yml": flujo(ci={"runs-on": "x"}, extra={"runs-on": "x"})}
    (error,) = controlar(tmp_path, flujos, ["ci-gate"])
    assert "ci.yml" in error
    assert "extra" in error


def test_ca_34_4_workflow_sin_gate(tmp_path: Path) -> None:
    flujos = {"ci.yml": {"on": "pull_request", "jobs": {"ci": {}}}}
    (error,) = controlar(tmp_path, flujos, [])
    assert "ci-gate" in error


def test_ca_34_4_gate_que_no_esta_en_el_ruleset(tmp_path: Path) -> None:
    (error,) = controlar(tmp_path, {"ci.yml": flujo()}, [])
    assert "ci-gate" in error
    assert "ruleset" in error
    assert controlar(tmp_path, {"ci.yml": flujo()}, [], ["ci-gate"]) == []


def test_ca_34_4_pendiente_que_ya_esta_en_el_ruleset(tmp_path: Path) -> None:
    (error,) = controlar(tmp_path, {"ci.yml": flujo()}, ["ci-gate"], ["ci-gate"])
    assert "pendiente" in error


def test_ca_34_4_check_que_nadie_produce(tmp_path: Path) -> None:
    (error,) = controlar(tmp_path, {"ci.yml": flujo()}, ["ci-gate", "ci / backend"])
    assert "ci / backend" in error


def test_ca_34_4_check_que_solo_produce_un_asesor(tmp_path: Path) -> None:
    flujos = {"ci.yml": flujo(), "asesor.yml": {"on": "pull_request", "jobs": {"nota": {}}}}
    (error,) = controlar(tmp_path, flujos, ["ci-gate", "nota"])
    assert "nota" in error


def test_ca_34_4_los_jobs_de_un_reutilizable_producen_su_check(tmp_path: Path) -> None:
    reutilizable = {"on": {"workflow_call": None}, "jobs": {"backend": {"name": "backend"}}}
    flujos = {
        "python.yml": reutilizable,
        "ci.yml": flujo(ci={"uses": "./.github/workflows/python.yml"}),
    }
    assert controlar(tmp_path, flujos, ["ci-gate", "ci / backend"]) == []


def test_ca_34_5_continue_on_error_detras_del_gate(tmp_path: Path) -> None:
    flujos = {"ci.yml": flujo(ci={"runs-on": "x", "continue-on-error": True})}
    (error,) = controlar(tmp_path, flujos, ["ci-gate"])
    assert "continue-on-error" in error
    assert "ci" in error


def test_ca_34_5_continue_on_error_dentro_del_reutilizable(tmp_path: Path) -> None:
    flujos = {
        "python.yml": {
            "on": {"workflow_call": None},
            "jobs": {"backend": {"continue-on-error": "${{ inputs.x }}"}},
        },
        "ci.yml": flujo(ci={"uses": "./.github/workflows/python.yml"}),
    }
    (error,) = controlar(tmp_path, flujos, ["ci-gate"])
    assert "ci / backend" in error


@pytest.mark.parametrize("contenido", [None, "{", "[]", "{}", '{"requeridos": []}'])
def test_ca_34_6_ruleset_ilegible_es_no_medido(tmp_path: Path, contenido: str | None) -> None:
    ruta = tmp_path / "checks.json"
    if contenido is not None:
        ruta.write_text(contenido)
    with pytest.raises(SinMedir):
        leer_checks(ruta)
    res = subprocess.run(
        [sys.executable, str(ROOT / "scripts/verificar_gates.py"), "--ruleset", str(ruta)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 3
    assert "no_medido" in res.stdout + res.stderr


# --- Este repo y los ejemplos ------------------------------------------------------------


def test_ca_34_4_este_repo_no_diverge_de_su_ruleset() -> None:
    requeridos, pendientes = leer_checks(RULESET)
    assert diferencias(WORKFLOWS, requeridos, pendientes, ASESOR) == []


def test_ca_34_4_los_ejemplos_obligatorios_traen_su_gate() -> None:
    for nombre in ("ci.yml", "pr-hygiene.yml"):
        ejemplo = yaml.safe_load((ROOT / "examples" / nombre).read_text())
        gate = ejemplo["jobs"][f"{Path(nombre).stem}-gate"]
        assert gate["if"] == "always()"
        assert set(gate["needs"]) == set(ejemplo["jobs"]) - {f"{Path(nombre).stem}-gate"}
