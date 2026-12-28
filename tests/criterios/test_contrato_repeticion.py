"""Prueba cómo el job ``contrato`` de gates.yml decide si un 5xx del PR ya estaba en la base.

Corre los pedazos del job tal como están en el YAML, contra una app con datos en memoria que
hace de base (un item solo existe si antes se creó, y los tokens y versiones los emite ella):

1. el Python marcado ``# repeticion-en-la-base``, que repite las peticiones del PR;
2. el bucle que insiste con más casos en lo que quedó sin decidir, con un ``uv`` falso que
   hace de Schemathesis: prueba la operación en la app y anota los 5xx que encuentra;
3. el paso del veredicto.

El caso que lo motivó (solbeet/workflows#58): un PATCH con ``\\u0000`` daba 500 en el PR y
también en la base, pero en la base el item no existía, daba 404 y se culpaba al PR.
"""

from __future__ import annotations

import base64
import json
import os
import pathlib
import re
import subprocess
import sys
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml

GATES = pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/gates.yml"
PATCH, POST, GET = "PATCH /items/{id}", "POST /items", "GET /items/{id}"
NULO = {"name": "a\u0000b"}
HEREDADO, NUEVO = "ya fallaba en la base", "es nuevo con este PR"

UV_FALSO = """#!{python}
import json, os, sys, urllib.error, urllib.request
args = sys.argv[1:]
op, archivo = args[args.index("--include-name") + 1], args[args.index("--baseline") + 1]
metodo, ruta, cuerpo = json.loads(os.environ["SONDA"])
assert op.split()[0] == metodo, op
req = urllib.request.Request(os.environ["APP"] + ruta, data=json.dumps(cuerpo).encode(), method=metodo)
try:
    status = urllib.request.urlopen(req).status
except urllib.error.HTTPError as e:
    status = e.code
if status >= 500:
    datos = json.load(open(archivo))
    datos["entries"].append(
        {{"operation": op, "check": "not_a_server_error", "failure": "ServerError", "signature": str(status)}}
    )
    json.dump(datos, open(archivo, "w"))
"""


@dataclass
class Pedido:
    """Una petición de la corrida del PR y lo que respondió el PR."""

    op: str
    ruta: str
    cuerpo: dict[str, str]
    status: int


@dataclass
class Resultado:
    """Lo que decidió el job."""

    codigo: int
    salida: str
    insistio_en: list[str]


class Base(BaseHTTPRequestHandler):
    """La app de la base. ``server.rompe_nulo`` dice si guardar ``\\u0000`` da 500."""

    def responder(self, status: int) -> None:
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def cuerpo(self) -> dict[str, str]:
        return json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")

    def existe(self) -> bool:
        return int(self.path.rsplit("/", 1)[1]) <= self.server.items

    def do_POST(self) -> None:
        self.cuerpo()
        self.server.items += 1
        self.responder(201)

    def do_PATCH(self) -> None:
        datos = self.cuerpo()
        if datos.get("token", "base") != "base":  # el token lo emitió la app del PR
            self.responder(401)
        elif not self.existe():
            self.responder(404)
        elif datos.get("version", "base") != "base":  # la versión del registro es otra
            self.responder(409)
        elif datos.get("codigo", "base") != "base" or datos.get("name") == "":
            self.responder(422)
        else:
            self.responder(500 if "\u0000" in datos.get("name", "") and self.server.rompe_nulo else 200)

    def do_GET(self) -> None:
        self.responder(200 if self.existe() else 404)

    def log_message(self, *_: object) -> None:
        """Sin log."""


def ndjson(pedidos: list[Pedido]) -> str:
    """Reporte NDJSON de Schemathesis 4.28: un escenario por operación, escrito al terminar.

    Los escenarios salen en orden inverso para que el orden lo tenga que dar ``timestamp``.
    """
    escenarios: dict[str, dict[str, dict[str, object]]] = {}
    for i, p in enumerate(pedidos):
        rec = escenarios.setdefault(p.op, {"interactions": {}, "checks": {}})
        req = {
            "method": p.op.split()[0],
            "uri": f"http://127.0.0.1:8000{p.ruta}",
            "headers": {"Content-Type": ["application/json"]},
            "body": {"$base64": base64.b64encode(json.dumps(p.cuerpo).encode()).decode()},
        }
        rec["interactions"][f"c{i}"] = {
            "request": req,
            "response": {"status_code": p.status},
            "timestamp": 100.0 + i,
        }
        falla = {
            "name": "not_a_server_error",
            "status": "failure",
            "failure_info": {"failure": {"operation": p.op}},
        }
        rec["checks"][f"c{i}"] = [falla if p.status >= 500 else {"name": "not_a_server_error", "status": "success"}]
    lineas = [{"ScenarioFinished": {"recorder": {"label": op, **rec}}} for op, rec in escenarios.items()]
    return "\n".join(json.dumps(x) for x in reversed(lineas))


def baseline(ops: set[str]) -> str:
    """Archivo de baseline con un 500 por operación."""
    comun = {"check": "not_a_server_error", "failure": "ServerError", "signature": "500"}
    return json.dumps({"entries": [{"operation": op, **comun} for op in sorted(ops)]})


@pytest.fixture
def base() -> Iterator[ThreadingHTTPServer]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Base)
    server.items, server.rompe_nulo = 0, True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def contrato(
    tmp: pathlib.Path, base: ThreadingHTTPServer, pedidos: list[Pedido], sonda: dict[str, str] | None = None
) -> Resultado:
    """Corre los tres pedazos del job. ``sonda``: el cuerpo que prueba la búsqueda con más casos."""
    pasos = {p["name"]: p["run"] for p in yaml.safe_load(GATES.read_text())["jobs"]["contrato"]["steps"] if "run" in p}
    run = pasos["Schemathesis sobre la base y sobre el PR"]
    repetir = next(c for c in re.findall(r"<<'PY'\n(.*?)\nPY\n", run, re.S) if "# repeticion-en-la-base" in c)
    insistir = re.search(r'while IFS= read -r op; do.*?done < "\$RUNNER_TEMP/pendientes.txt"', run, re.S)
    assert insistir

    app = f"127.0.0.1:{base.server_port}"
    pr, de_base, confirmados = (tmp / f"contrato-{x}.json" for x in ("pr", "base", "confirmados"))
    pendientes = tmp / "pendientes.txt"
    pr.write_text(baseline({p.op for p in pedidos if p.status >= 500}))
    de_base.write_text(baseline(set()))
    (tmp / "pr.ndjson").write_text(ndjson(pedidos))
    args = [pr, de_base, tmp / "pr.ndjson", app, confirmados, pendientes]
    subprocess.run([sys.executable, "-c", repetir, *map(str, args)], check=True, capture_output=True)

    uv = tmp / "bin/uv"
    uv.parent.mkdir()
    uv.write_text(UV_FALSO.format(python=sys.executable))
    uv.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{uv.parent}:{os.environ['PATH']}",
        "RUNNER_TEMP": str(tmp),
        "VERSION_SCHEMATHESIS": "x",
        "CHECKS": "x",
        "MAX_EXAMPLES": "1",
        "APP": f"http://{app}",
        "SONDA": json.dumps(["PATCH", "/items/1", NULO if sonda is None else sonda]),
        "BASELINE_PR": str(pr),
        "BASELINE_BASE": str(de_base),
        "CONFIRMADOS": str(confirmados),
        "GITHUB_STEP_SUMMARY": str(tmp / "summary"),
    }
    vuelta = subprocess.run(
        ["bash", "-e", "-c", insistir.group(0)], env=env, capture_output=True, text=True, check=True
    )
    assert "Traceback" not in vuelta.stderr, vuelta.stderr
    fin = subprocess.run(
        [sys.executable, "-c", pasos["Veredicto del contrato"]], env=env, capture_output=True, text=True, check=False
    )
    assert "Traceback" not in fin.stderr, fin.stderr
    return Resultado(fin.returncode, fin.stdout, re.findall(r"Confirmación sobre la base: (.+)", vuelta.stdout))


CREAR = [Pedido(POST, "/items", {"name": "x"}, 201)]


# --- Criterio 1: un 500 heredado sobre un registro creado por otra petición no frena ------


def test_ca_58_1_500_heredado_sobre_un_item_creado_por_otra_peticion(tmp_path, base):
    """Dado un 500 que la base también da, sobre un registro creado por otra petición, cuando
    corre ``contrato``, entonces lo informa como heredado y no frena."""
    r = contrato(tmp_path, base, [*CREAR * 17, Pedido(PATCH, "/items/17", NULO, 500)])
    assert r.codigo == 0, r.salida
    assert HEREDADO in r.salida
    assert r.insistio_en == []


# --- Criterio 2: un 500 que la base no da frena -------------------------------------------


def test_ca_58_2_500_que_la_base_no_da_frena(tmp_path, base):
    """Dado un 500 que la base no da, cuando corre ``contrato``, entonces frena."""
    base.rompe_nulo = False
    r = contrato(tmp_path, base, [*CREAR * 17, Pedido(PATCH, "/items/17", NULO, 500)])
    assert r.codigo != 0
    assert NUEVO in r.salida
    assert r.insistio_en == []


def test_ca_58_2_500_heredado_no_tapa_a_otro_nuevo_en_la_misma_operacion(tmp_path, base):
    """Dado un 500 que la base no da, cuando corre ``contrato``, entonces frena, aunque otro
    500 de la misma operación sea heredado."""
    pedidos = [*CREAR, Pedido(PATCH, "/items/1", NULO, 500), Pedido(PATCH, "/items/1", {"name": "bien"}, 500)]
    r = contrato(tmp_path, base, pedidos)
    assert r.codigo != 0
    assert NUEVO in r.salida


def test_ca_58_2_la_base_rechaza_a_proposito_y_el_pr_da_500_frena_despues_de_insistir(tmp_path, base):
    """Dado un 500 que la base no da, porque valida y responde 422 a propósito, cuando corre
    ``contrato``, entonces insiste con más casos y, como la base no falla, frena."""
    vacio = {"name": ""}
    r = contrato(tmp_path, base, [*CREAR, Pedido(PATCH, "/items/1", vacio, 500)], sonda=vacio)
    assert r.insistio_en == [PATCH]
    assert r.codigo != 0
    assert NUEVO in r.salida


# --- Criterio 3: una respuesta de la base que depende de los datos no decide ---------------


def test_ca_58_3_404_en_la_base_no_decide_y_busca_con_mas_casos(tmp_path, base):
    """Dado que la base responde 404 a la petición repetida, cuando corre ``contrato``, entonces
    no decide con eso y busca con más casos en esa operación."""
    r = contrato(tmp_path, base, [*CREAR, Pedido(PATCH, "/items/9", NULO, 500)])
    assert r.insistio_en == [PATCH]
    assert r.codigo == 0, r.salida
    assert HEREDADO in r.salida


@pytest.mark.parametrize(
    "dato",
    [{"token": "del-pr"}, {"version": "del-pr"}, {"codigo": "del-pr"}],
    ids=["401-token-de-otra-app", "409-otra-version", "422-codigo-que-no-existe"],
)
def test_ca_58_3_otro_4xx_por_falta_de_estado_tampoco_decide(tmp_path, base, dato):
    """Dado que la base responde 401, 409 o 422 a la petición repetida porque no tiene los datos
    del PR, cuando corre ``contrato``, entonces no culpa al PR: busca con más casos y encuentra
    el 500 heredado."""
    r = contrato(tmp_path, base, [*CREAR, Pedido(PATCH, "/items/1", {**NULO, **dato}, 500)])
    assert r.codigo == 0, r.salida
    assert r.insistio_en == [PATCH]
    assert HEREDADO in r.salida
