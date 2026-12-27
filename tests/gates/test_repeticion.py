"""Prueba cómo el job contrato decide si un 5xx del PR ya estaba en la base.

Corre el bloque de Python que gates.yml tiene incrustado (marcado con
``# repeticion-en-la-base``) contra un servidor HTTP con datos en memoria, y
después el veredicto. El servidor hace de app de la base: un item solo existe si
antes se creó, igual que con Postgres.

El caso que lo motivó: un PATCH con ``\\u0000`` en el nombre daba 500 en el PR y
también en la base, pero en la base el item no existía, daba 404 y el control lo
marcaba como «nuevo con este PR».

Uso (desde la raíz del repo):

    uv run --no-project --with pyyaml==6.0.2 python tests/gates/test_repeticion.py

Sale con código 0 si todos los casos dan el resultado esperado y 1 si no.
"""

from __future__ import annotations

import base64
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import yaml

WORKFLOW = pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/gates.yml"
PATCH, POST, GET = "PATCH /items/{id}", "POST /items", "GET /items/{id}"
NULO = {"name": "a\u0000b"}


def servidor(rompe_nulo: bool) -> ThreadingHTTPServer:
    """App de la base: ``rompe_nulo`` dice si guardar ``\\u0000`` en un item da 500."""
    items: dict[int, str] = {}

    class App(BaseHTTPRequestHandler):
        def responder(self, status: int) -> None:
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def cuerpo(self) -> dict[str, str]:
            return json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")

        def do_POST(self) -> None:
            self.cuerpo()
            items[len(items) + 1] = "x"
            self.responder(201)

        def do_PATCH(self) -> None:
            nombre = self.cuerpo().get("name", "")
            if int(self.path.rsplit("/", 1)[1]) not in items:
                self.responder(404)
            elif nombre == "roto-solo-en-el-pr":
                self.responder(200)
            else:
                self.responder(500 if "\u0000" in nombre and rompe_nulo else 200)

        def do_GET(self) -> None:
            self.responder(200 if int(self.path.rsplit("/", 1)[1]) in items else 404)

        def log_message(self, *_: object) -> None:
            """Sin log."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), App)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def pedido(op: str, ruta: str, cuerpo: dict[str, str] | None, status: int) -> tuple[str, str, dict[str, str] | None, int]:
    """Una petición que hizo Schemathesis contra el PR y lo que respondió."""
    return op, ruta, cuerpo, status


def ndjson(pedidos: list[tuple[str, str, dict[str, str] | None, int]]) -> str:
    """Reporte NDJSON de Schemathesis 4.28: un escenario por operación, escrito al terminar.

    Los escenarios salen en orden inverso para que el orden lo tenga que dar ``timestamp``.
    """
    escenarios: dict[str, dict[str, dict[str, object]]] = {}
    for i, (op, ruta, cuerpo, status) in enumerate(pedidos):
        rec = escenarios.setdefault(op, {"interactions": {}, "checks": {}})
        req: dict[str, object] = {"method": op.split()[0], "uri": f"http://127.0.0.1:8000{ruta}", "headers": {}}
        if cuerpo is not None:
            req["headers"] = {"Content-Type": ["application/json"]}
            req["body"] = {"$base64": base64.b64encode(json.dumps(cuerpo).encode()).decode()}
        rec["interactions"][f"c{i}"] = {"request": req, "response": {"status_code": status}, "timestamp": 100.0 + i}
        falla = {"name": "not_a_server_error", "status": "failure", "failure_info": {"failure": {"operation": op}}}
        rec["checks"][f"c{i}"] = [falla if status >= 500 else {"name": "not_a_server_error", "status": "success"}]
    lineas = [{"ScenarioFinished": {"recorder": {"label": op, **rec}}} for op, rec in escenarios.items()]
    return "\n".join(json.dumps(x) for x in reversed(lineas))


def baseline(ops: set[str]) -> str:
    """Archivo de baseline con un 500 por operación."""
    return json.dumps(
        {"entries": [{"operation": o, "check": "not_a_server_error", "failure": "ServerError", "signature": "500"} for o in sorted(ops)]}
    )


CREAR = [pedido(POST, "/items", {"name": "x"}, 201)]
CASOS = [
    # nombre, la base también rompe con \u0000, peticiones al PR, ¿pasa?, qué dice, ¿insiste con más casos?
    ("el mismo 500 sobre un item que hay que crear antes es heredado", True, [*CREAR * 17, pedido(PATCH, "/items/17", NULO, 500)], True, "ya fallaba en la base", False),
    ("un 500 que la base no da es nuevo", False, [*CREAR * 17, pedido(PATCH, "/items/17", NULO, 500)], False, "es nuevo con este PR", False),
    (
        "un 500 heredado no tapa a otro nuevo en la misma operación",
        True,
        [*CREAR, pedido(PATCH, "/items/1", NULO, 500), pedido(PATCH, "/items/1", {"name": "roto-solo-en-el-pr"}, 500)],
        False,
        "es nuevo con este PR",
        False,
    ),
    ("si la base da 404 no se decide: se insiste con más casos", True, [pedido(GET, "/items/9", None, 500)], False, "es nuevo con este PR", True),
]


def bloque(run: str) -> str:
    """El Python incrustado que repite las peticiones."""
    for codigo in re.findall(r"<<'PY'\n(.*?)\nPY\n", run, re.S):
        if codigo.startswith("# repeticion-en-la-base"):
            return codigo
    raise SystemExit("FALLA gates.yml no tiene el bloque repeticion-en-la-base")


def main() -> int:
    """Corre todos los casos e imprime OK/FALLA por cada uno."""
    pasos = {s["name"]: s for s in yaml.safe_load(WORKFLOW.read_text())["jobs"]["contrato"]["steps"]}
    repetir = bloque(pasos["Schemathesis sobre la base y sobre el PR"]["run"])
    fallas = 0
    for nombre, rompe, pedidos, pasa, dice, insiste in CASOS:
        server = servidor(rompe)
        with tempfile.TemporaryDirectory() as d:
            tmp = pathlib.Path(d)
            (tmp / "pr.json").write_text(baseline({p[0] for p in pedidos if p[3] >= 500}))
            (tmp / "base.json").write_text(baseline(set()))
            (tmp / "pr.ndjson").write_text(ndjson(pedidos))
            args = [str(tmp / x) for x in ("pr.json", "base.json", "pr.ndjson")]
            r = subprocess.run(
                [sys.executable, "-c", repetir, *args, f"127.0.0.1:{server.server_port}", str(tmp / "conf.json"), str(tmp / "pendientes.txt")],
                capture_output=True, text=True, check=False,
            )
            env = {
                **os.environ, "BASELINE_PR": args[0], "BASELINE_BASE": args[1],
                "CONFIRMADOS": str(tmp / "conf.json"), "GITHUB_STEP_SUMMARY": str(tmp / "summary"),
            }
            v = subprocess.run([sys.executable, "-c", pasos["Veredicto del contrato"]["run"]], env=env, capture_output=True, text=True, check=False)
            pendientes = (tmp / "pendientes.txt").read_text().split("\n") if (tmp / "pendientes.txt").exists() else []
        server.shutdown()
        ok = r.returncode == 0 and (v.returncode == 0) == pasa and dice in v.stdout and any(pendientes) == insiste
        fallas += not ok
        print(f"{'OK   ' if ok else 'FALLA'} {nombre}")
        if not ok:
            print(r.stdout, r.stderr, v.stdout, v.stderr, f"pendientes={pendientes}")
    print(f"\n{fallas} caso(s) con resultado inesperado." if fallas else "\nTodos los casos OK.")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
