#!/usr/bin/env python3
"""Check `regla-con-caso`: cada regla con ID tiene un caso que la prueba.

Lo corre `regla-con-caso.yml` sobre la raíz del repo que llama, con una copia incrustada
(`scripts/incrustar-criterios.py`). Solo biblioteca estándar: no instala nada. El formato
de los dos archivos está en el README, sección `regla-con-caso.yml`.

Falla (sale 1) y nombra la entrada si:

- una regla `[R-<repo>-NNN]` de `AGENTS.md` no tiene entrada en `docs/incidentes.md`;
- un ID está repetido en cualquiera de los dos archivos;
- una entrada vigente no tiene caso, el caso es un documento o apunta a algo que no existe;
- una entrada vigente no tiene su regla en `AGENTS.md`.

Las reglas sin ID (anteriores) no se miran. Un repo sin reglas con ID pasa.

Uso: `python3 regla_con_caso.py [RAÍZ]`
"""

import re
import sys
from collections import Counter
from pathlib import Path

ID = r"R-[A-Za-z0-9._-]+-\d{3,}"
REGLA = re.compile(rf"^[-*+] [*_]*\[({ID})\]", re.MULTILINE)
ENTRADA = re.compile(rf"^## ({ID})[ \t]*$", re.MULTILINE)
CAMPO = re.compile(r"^- \*\*(\w+):\*\*[ \t]*(.*?)[ \t]*$", re.MULTILINE)


def _leer(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8") if ruta.is_file() else ""


def entradas(texto: str) -> list[tuple[str, dict[str, str]]]:
    """`(id, campos)` de cada entrada, con los nombres de campo en minúsculas."""
    partes = ENTRADA.split(texto)
    return [
        (id_, {k.lower(): v for k, v in CAMPO.findall(cuerpo.split("\n## ", 1)[0])})
        for id_, cuerpo in zip(partes[1::2], partes[2::2], strict=True)
    ]


def error_del_caso(raiz: Path, caso: str) -> str | None:
    """Por qué el caso (`ruta` o `ruta::nombre`) no sirve, o None."""
    caso = caso.strip("`")
    if not caso or caso == "pendiente":
        return "no tiene un caso que la ejercite"
    ruta, _, nombre = caso.partition("::")
    if ruta.lower().endswith((".md", ".txt")):
        return f"el caso no es una prueba: {ruta}"
    archivo = (raiz / ruta).resolve()
    if not archivo.is_relative_to(raiz.resolve()) or not archivo.is_file():
        return f"el caso apunta a un archivo que no existe: {ruta}"
    if nombre and not re.search(rf"(?<![\w-]){re.escape(nombre)}(?![\w-])", _leer(archivo)):
        return f"el caso {nombre} no está en {ruta}"
    return None


def problemas(raiz: Path) -> list[str]:
    """Los errores del repo, uno por línea y con la entrada adelante."""
    reglas = REGLA.findall(_leer(raiz / "AGENTS.md"))
    registro = entradas(_leer(raiz / "docs" / "incidentes.md"))
    ids = [id_ for id_, _ in registro]
    errores = [
        f"{id_}: ID repetido en {archivo}"
        for archivo, lista in (("AGENTS.md", reglas), ("docs/incidentes.md", ids))
        for id_, veces in Counter(lista).items()
        if veces > 1
    ]
    errores += [
        f"{id_}: no tiene entrada en docs/incidentes.md"
        for id_ in dict.fromkeys(reglas)
        if id_ not in ids
    ]
    for id_, campos in registro:
        if campos.get("estado", "vigente").startswith("retirada"):
            if id_ in reglas:
                errores.append(f"{id_}: figura retirada y sigue en AGENTS.md")
            continue
        if id_ not in reglas:
            errores.append(f"{id_}: está vigente en docs/incidentes.md y no está en AGENTS.md")
        if motivo := error_del_caso(raiz, campos.get("caso", "")):
            errores.append(f"{id_}: {motivo}")
    return errores


def main(argv: list[str]) -> int:
    """Devuelve 0 si todo tiene su caso y 1 si no."""
    errores = problemas(Path(argv[0] if argv else "."))
    for e in errores:
        print(f"regla-con-caso: {e}")
    if not errores:
        print("regla-con-caso: verde")
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
