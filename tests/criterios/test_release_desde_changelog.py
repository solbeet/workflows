"""Release desde el changelog (C9, #35): los dos scripts de release-desde-changelog.yml.

Corren de verdad, con un repo git en un tmp, un `docker` falso y una API falsa en localhost.
"""

import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/release-desde-changelog.yml"
SHA = "0123456789abcdef0123456789abcdef01234567"
IMAGENES = [{"imagen": "app-api", "contexto": "backend"}, {"imagen": "app-web", "contexto": "frontend"}]


def flujo() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())


def script(job: str, paso: str) -> str:
    return next(p["run"] for p in flujo()["jobs"][job]["steps"] if p.get("name") == paso)


def changelog(*versiones: str) -> str:
    secciones = "".join(
        f"## [{v}] - 2026-12-0{i}\n\n### Agregado\n\n- Cambio de {v}.\n\n" for i, v in enumerate(versiones, 1)
    )
    return f"# Changelog\n\n## [Sin publicar]\n\n- Algo sin publicar.\n\n{secciones}"


# --- plan: qué versión falta publicar ----------------------------------------------------


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "backend").mkdir()
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return tmp_path


def planear(repo: Path, texto: str | None, tags: tuple[str, ...] = (), version: str = "1.2.0") -> tuple[int, dict, str]:
    if texto is not None:
        (repo / "CHANGELOG.md").write_text(texto)
    (repo / "backend/pyproject.toml").write_text(
        f'[build-system]\nversion = "9.9.9"\n\n[project]\nname = "x"\nversion = "{version}"\n'
    )
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "x", "--allow-empty"], check=True)
    for tag in tags:
        subprocess.run([*git, "tag", tag], check=True)
    salida = repo / ".git/salida"
    salida.write_text("")
    env = {
        **os.environ,
        "GITHUB_OUTPUT": str(salida),
        "CHANGELOG": "CHANGELOG.md",
        "PYPROJECT": "backend/pyproject.toml",
        "IMAGENES": json.dumps(IMAGENES),
    }
    res = subprocess.run(
        [sys.executable, "-c", script("plan", "Versión por publicar")],
        cwd=repo, env=env, capture_output=True, text=True, check=False,
    )
    datos = dict(linea.split("=", 1) for linea in salida.read_text().splitlines())
    return res.returncode, datos, res.stdout + res.stderr


def test_ca_35_1_version_sin_tag_se_publica_con_el_texto_de_su_seccion(repo: Path) -> None:
    codigo, datos, log = planear(repo, changelog("1.2.0", "1.1.0"), ("v1.1.0", "v1"))
    assert codigo == 0, log
    assert datos["publicar"] == "true"
    assert datos["version"] == "1.2.0"
    assert json.loads(datos["notas"]) == "### Agregado\n\n- Cambio de 1.2.0."


def test_ca_35_3_version_con_tag_no_publica(repo: Path) -> None:
    codigo, datos, log = planear(repo, changelog("1.2.0"), ("v1.2.0",))
    assert codigo == 0, log
    assert datos["publicar"] == "false"


def test_ca_35_3_changelog_sin_versiones_no_publica(repo: Path) -> None:
    codigo, datos, log = planear(repo, changelog())
    assert codigo == 0, log
    assert datos["publicar"] == "false"


@pytest.mark.parametrize(
    ("texto", "tags", "version", "motivo"),
    [
        (changelog("1.2.0"), ("v1.10.0",), "1.2.0", "v1.10.0"),
        (changelog("1.2.0"), ("v1.2.0", "v1.3.0"), "1.2.0", "v1.3.0"),
        (changelog("1.2.0").replace("## [1.2.0] - ", "## 1.2.0 "), (), "1.2.0", "encabezado"),
        (changelog("1.2.0").replace("2026-12-01", "2026-13-41"), (), "1.2.0", "encabezado"),
        (changelog("v1.2.0"), (), "1.2.0", "encabezado"),
        (changelog("1.1.0", "1.2.0"), (), "1.1.0", "orden"),
        (changelog("1.2.0"), (), "1.1.9", "1.1.9"),
        (None, (), "1.2.0", "CHANGELOG.md"),
    ],
)
def test_ca_35_4_lo_que_no_cierra_falla_con_el_motivo(
    repo: Path, texto: str | None, tags: tuple[str, ...], version: str, motivo: str
) -> None:
    codigo, datos, log = planear(repo, texto, tags, version)
    assert codigo != 0
    assert "::error::" in log
    assert motivo in log
    assert datos == {}


# --- publicar: versión en las imágenes y, al final, el tag -------------------------------


class Api(BaseHTTPRequestHandler):
    pedidos: list[tuple[str, str, dict]]
    tag_existe: bool

    def _responder(self, codigo: int, datos: dict) -> None:
        cuerpo = json.dumps(datos).encode()
        self.send_response(codigo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self) -> None:
        type(self).pedidos.append(("GET", self.path, {}))
        self._responder(200 if type(self).tag_existe else 404, {})

    def do_POST(self) -> None:
        datos = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).pedidos.append(("POST", self.path, datos))
        self._responder(201, {"html_url": "https://example.invalid/r"})

    def log_message(self, *_: object) -> None:
        return


@pytest.fixture
def api() -> Iterator[tuple[type[Api], str]]:
    clase = type("ApiDePrueba", (Api,), {"pedidos": [], "tag_existe": False})
    servidor = HTTPServer(("127.0.0.1", 0), clase)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    yield clase, f"http://127.0.0.1:{servidor.server_port}"
    servidor.shutdown()


def publicar(tmp: Path, url: str, falla: str = "") -> tuple[int, list[str], str]:
    registro = tmp / "docker.log"
    registro.write_text("")
    docker = tmp / "docker"
    docker.write_text(f'#!/bin/sh\necho "$*" >> {registro}\ncase "$*" in *"{falla or "nada-falla"}"*) exit 1;; esac\n')
    docker.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{tmp}:{os.environ['PATH']}",
        "GITHUB_API_URL": url,
        "GITHUB_REPOSITORY": "org/app",
        "GITHUB_SHA": SHA,
        "TOKEN": "de-prueba",
        "REGISTRO": "ghcr.io/org",
        "VERSION": "1.2.0",
        "NOTAS": json.dumps("Texto de 1.2.0"),
        "IMAGENES": json.dumps(IMAGENES),
    }
    res = subprocess.run(
        [sys.executable, "-c", script("publicar", "Versión, tag y release")],
        env=env, capture_output=True, text=True, check=False,
    )
    return res.returncode, registro.read_text().splitlines(), res.stdout + res.stderr


def test_ca_35_1_versiona_todas_las_imagenes_y_despues_crea_el_tag(tmp_path: Path, api) -> None:
    clase, url = api
    codigo, docker, log = publicar(tmp_path, url)
    assert codigo == 0, log
    assert docker == [
        f"buildx imagetools create --tag ghcr.io/org/{i}:1.2.0 ghcr.io/org/{i}:sha-0123456"
        for i in ("app-api", "app-web")
    ]
    metodo, ruta, datos = clase.pedidos[-1]
    assert (metodo, ruta) == ("POST", "/repos/org/app/releases")
    assert datos == {"tag_name": "v1.2.0", "target_commitish": SHA, "name": "v1.2.0", "body": "Texto de 1.2.0"}


def test_ca_35_2_si_una_imagen_no_se_publica_no_hay_tag(tmp_path: Path, api) -> None:
    clase, url = api
    codigo, _, _ = publicar(tmp_path, url, falla="app-web")
    assert codigo != 0
    assert [p for p in clase.pedidos if p[0] == "POST"] == []


def test_ca_35_3_un_tag_que_ya_existe_no_se_toca(tmp_path: Path, api) -> None:
    clase, url = api
    clase.tag_existe = True
    codigo, docker, log = publicar(tmp_path, url)
    assert codigo != 0
    assert "v1.2.0" in log
    assert docker == []
    assert [p for p in clase.pedidos if p[0] == "POST"] == []


# --- El workflow -------------------------------------------------------------------------


def test_ca_35_2_publicar_espera_a_todas_las_imagenes_y_al_environment() -> None:
    jobs = flujo()["jobs"]
    assert set(jobs["publicar"]["needs"]) == {"plan", "imagenes"}
    # Sin funciones de estado en el `if`: con una imagen fallida el job se saltea.
    assert jobs["publicar"].get("if") is None
    assert jobs["publicar"]["environment"] == "${{ inputs.environment }}"
    assert jobs["imagenes"]["if"] == "needs.plan.outputs.publicar == 'true'"


def test_ca_35_3_la_concurrencia_no_cancela_la_corrida_en_curso() -> None:
    assert flujo()["concurrency"]["cancel-in-progress"] is False


def test_solo_el_job_que_publica_escribe_en_el_repo() -> None:
    datos = flujo()
    assert datos["permissions"] == {"contents": "read"}
    permisos = {job: d.get("permissions") for job, d in datos["jobs"].items()}
    assert permisos == {
        "plan": None,
        "imagenes": {"contents": "read", "packages": "write"},
        "publicar": {"contents": "write", "packages": "write"},
    }


def test_ca_35_6_el_adr_dice_que_se_adopta_de_reflex_release() -> None:
    texto = (ROOT / "docs/decisiones/0013-release-desde-el-changelog.md").read_text()
    for dato in ("reflex-release", "Apache", "PyPI"):
        assert dato in texto
