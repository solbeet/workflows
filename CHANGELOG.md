# Changelog

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/). Versionado [semver](https://semver.org/lang/es/) con tag mayor móvil (ver README, "Versionado").

## [Sin publicar]

## [1.12.0] - 2026-12-28

Sin tag todavía: lo crea una persona después de mergear, siguiendo `docs/desarrollo.md`. Reúne solo #57. El tag mayor `v1` sigue en v1.11.0 hasta que se mueva.

Los repos que usan `@v1` no tienen que cambiar nada. Solo cambia el job `contrato` de `gates.yml`: ningún job cambia de nombre, ningún input desaparece y no se piden permisos nuevos.

### Corregido

- `gates.yml`, job `contrato`: un 5xx que ya estaba en la base se informaba como «nuevo con este PR» si la petición usaba un registro creado por otra (un PATCH sobre un item): en la base no existía y daba 404. Ahora se repiten en orden, sobre una base limpia, las peticiones de la corrida del PR. Además, un 5xx heredado ya no tapa a otro nuevo encontrado en la misma operación. Si la base responde 4xx no se decide con eso: se insiste con más casos en esa operación. Sin cambios en inputs ni nombres. Casos en `tests/criterios/test_contrato_repeticion.py`.

## [1.11.0] - 2026-12-25

Tag `v1.11.0` sobre 61086c2 (merge de #56), creado el 2026-12-25. El tag mayor `v1` apunta a v1.11.0. Reúne #16, #17, #18, #43, #48, #49, #54 y #55 (y los fixtures: #44 a #47).

Los repos que usan `@v1` no tienen que cambiar nada: ningún job cambia de nombre, ningún input desaparece y ningún workflow existente pide permisos nuevos.

### Agregado

- `regla-con-caso.yml`: falla si una regla con ID de `AGENTS.md` no tiene su entrada en `docs/incidentes.md` o su caso de prueba no existe. Sin secretos; no requerido. `examples/regla-con-caso.yml`.
- `release-desde-changelog.yml` (C9, #35): publica la versión más nueva del `CHANGELOG.md` cuando no tiene tag. El tag y el GitHub Release se crean después de publicar todas las imágenes. `examples/release.yml` y [ADR 0013](docs/decisiones/0013-release-desde-el-changelog.md). `imagen.yml` no cambia.
- Acción `.github/actions/ci-gate` (V25, #34): un solo check por workflow, que falla si un job falla o se cancela. `examples/ci.yml` y `examples/pr-hygiene.yml` la usan (`ci-gate`, `pr-hygiene-gate`). Los nombres de los checks que ya existen no cambian. [ADR 0012](docs/decisiones/0012-gate-por-workflow.md), con el orden para migrar un ruleset.
- `scripts/verificar_gates.py`: falla si los workflows obligatorios y el ruleset exportado (`.github/rulesets/checks-requeridos.json`) divergen.
- `selftest-gate`; lo que no bloquea pasó de `selftest.yml` a `selftest-asesor.yml` con los mismos nombres de check.

### Cambiado

- Actions de terceros: `astral-sh/setup-uv` 10.3.0 (#18), `actions/setup-node` 7.1.0 (#17), `docker/login-action` 4.8.0 en `imagen.yml` (#43) y `anthropics/claude-code-action` 1.0.248 (#16). Sin cambios en los inputs que se usan.

### Corregido

- `rojo-verde.yml` (#53): si una prueba nueva importaba código que no existe en la base, pytest cortaba y las demás pruebas nuevas quedaban como «pasa sin el cambio»: un PR correcto salía en rojo. Ahora corre cada archivo por separado, y una prueba que no corrió o se salteó en la base se informa como «no dio rojo sin el cambio». Tres casos nuevos en `tests/rojo_verde`.

## [1.10.0] - 2026-11-05

Tag `v1.10.0` sobre 9b6a488 (merge de #42), creado el 2026-11-05. El tag mayor `v1` apunta a v1.10.0. Esta sección se escribió con la 1.11.0: al publicar, la entrada quedó en «Sin publicar».

### Agregado

- `agents-md.yml` (solbeet/solbeet-metodo#32): job `verificar`, no requerido. Corre `metodo agents-md verificar` con la versión del método que declara el marcador del bloque «Cómo se programa» de `AGENTS.md`; falla si el bloque difiere de lo generado, si falta o si `CLAUDE.md` no apunta a `AGENTS.md`, y termina en `no_medido` si no llega el secreto nuevo `METODO_LECTURA_TOKEN` (lectura de `solbeet-metodo`, repo privado). Input `runner`. [ADR 0011](docs/decisiones/0011-agents-md-con-token-de-lectura.md).
- `examples/agents-md.yml` y `tests/agents_md/test_agents_md.py` (10 casos con un `uvx` falso y 8 revisiones del contrato, en `selftest / hygiene-logic`); `selftest / agents-md` de punta a punta, solo si el repo define `AGENTS_MD_SELFTEST=true`.

## [1.9.0] - 2026-11-04

Tag `v1.9.0` sobre 850a4fc (merge de #40), creado el 2026-11-04. El tag mayor `v1` apunta a v1.9.0.

### Agregado

- `gates.yml` (fase V, ítem V22, solbeet/workflows#33): job `criterios`, informativo. Corre la suite de `criterios-dir` con JUnit, lee los criterios de la necesidad que cierra el PR y exige un `test_ca_<issue>_<n>_*` del PR que haya pasado por criterio. Rojo con `sin_tests_corridos` si la suite no corrió ningún test (aunque pytest salga 0 o 5) y con `criterios_sin_evidencia` si falta uno; neutral con `no_medido` (termina en failure) sin necesidad o sin criterios legibles. Matriz RUNTIME / CODE / SIN-EVIDENCIA en el resumen y como artefacto JSON. Input nuevo `criterios-dir`. [ADR 0010](docs/decisiones/0010-matriz-por-criterio.md).
- `scripts/criterios.py` (fuente del paso, incrustado en `gates.yml` con `scripts/incrustar-criterios.py`) y `tests/criterios/` (pytest: un test por criterio de #33, tres fixtures del job de punta a punta), en `selftest / hygiene-logic`; `selftest / gates` corre el job sobre el propio PR.

### Cambia para los callers

- **`gates.yml` pide `issues: read`** (job `criterios`). Un caller que solo da `contents: read` falla al arrancar. `examples/gates.yml` ya lo da; la plantilla (`verificacion.yml`) ya lo daba. ADR 0002 §4 lo clasifica como incompatible: se publicó como v1.9.0 porque todos los callers de la org ya daban `issues: read` (la plantilla y los de app-prueba, verificados el 2026-11-05).

## [1.8.0] - 2026-10-19

Tag `v1.8.0` sobre c549e01 (merge de #29), creado el 2026-10-19. El tag mayor `v1` apunta a v1.8.0 (workflow nuevo, compatible).

### Agregado

- `mutacion.yml` (fase V, ítem V12, solbeet/workflows#11): job `mutacion`, informativo. Corre mutmut sobre los archivos de Python que el PR agrega o modifica (tope `max-minutes`, 10 por defecto) y deja un comentario único en el PR con el puntaje, los mutantes sobrevivientes y una línea de datos en JSON para medirlo en 20 PRs antes de decidir si pasa a gate. No falla por el puntaje. [ADR 0009](docs/decisiones/0009-mutacion-informativa.md).
- `claude-review.yml`: el prompt del revisor menciona el comentario `<!-- solbeet-mutacion -->` como dato a evaluar en la revisión de tests (sin cambios de inputs ni de permisos).
- `examples/mutacion.yml` y `tests/mutacion/test_mutacion.py` (5 casos con uv y mutmut de verdad y una API de GitHub simulada, en `selftest / hygiene-logic`); `selftest / mutacion` sobre el propio PR.

## [1.7.0] - 2026-10-19

Tag `v1.7.0` sobre 556059f (merge de #28), creado el 2026-10-19. Incluye #23 (input `runner`, C3), #26 (construcción nativa, C4) y #28 (digests por nombre exacto).

### Agregado

- `imagen.yml`: construcción nativa por arquitectura (fase C, ítem C4, solbeet/workflows#22). Inputs `runner-amd64` y `runner-arm64`; con runner para cada plataforma, cada una se construye en el suyo y el índice multi-arch se arma con `docker buildx imagetools create`. Sin `runner-arm64` sigue QEMU como en v1.6.0. El job que ven los callers (`imagen`), los tags y las anotaciones no cambian. Jobs nuevos: `plan` y `construir (linux-<arq>)`.
- `tests/imagen/test_imagen_plan.py` (9 casos de la decisión nativo/QEMU, en `selftest / hygiene-logic`).
- Input `runner` (string, default `ubuntu-latest`) en `python-react.yml`, `pr-hygiene.yml`, `claude-review.yml`, `gates.yml`, `guardia-tests.yml`, `rojo-verde.yml` e `imagen.yml` (fase C, ítem C3, solbeet/workflows#21). Sin pasarlo, el comportamiento es el de v1.6.0; los nombres de jobs y checks no cambian. Vacío cae a `ubuntu-latest`. Ver README, «Elegir dónde corre».
- `selftest.yml` llama a `ci-postgres` con `runner: ubuntu-24.04` para probar un valor distinto del default.

### Corregido

- `imagen.yml`: en modo nativo, los digests se bajan por nombre exacto (`digests-<imagen>-linux-amd64`, `digests-<imagen>-linux-arm64`, armados por el job `plan` desde la matriz) y no con `digests-<imagen>-*`, que también casaba con los de otra imagen cuyo nombre empiece igual (`app` y `app-web`) y metía digests ajenos en el índice. Además el paso que arma el índice verifica que se bajó un digest por plataforma. Casos nuevos en `tests/imagen/test_imagen_plan.py`.

## [1.6.0] - 2026-10-14

Sin tag publicado: se etiqueta al mergear #14 (`rojo-verde.yml`), que entra después del arreglo de la guardia (#15).

### Agregado

- `rojo-verde.yml` (fase V, ítem V3, solbeet/workflows#10): job `rojo-verde` que corre los tests nuevos del PR contra la base (tienen que fallar) y contra el PR (tienen que pasar); tabla en el resumen del job; label `tests-con-dale` para tests de caracterización.
- `examples/rojo-verde.yml` y `tests/rojo_verde/test_rojo_verde.py` (uv y pytest de verdad sobre el fixture, en `selftest / hygiene-logic`).

### Corregido

- `guardia-tests.yml`: los salteos escritos con alias ya no pasan inadvertidos. `from pytest import mark` + `@mark.skip`, `import pytest as pt` + `@pt.mark.skip`, `from pytest import mark as m` + `@m.xfail`, `pytestmark = mark.skip`, `import unittest as ut` + `@ut.skip` y `from pytest import skip as saltar` se resuelven a su nombre completo antes de compararlos (hallazgo H1 del revisor en #13). 7 casos nuevos en `tests/guardia/test_guardia.py` (37 en total).

## [1.5.0] - 2026-10-13

Sin tag publicado. Va después de 1.4.0 (PR apilado).

### Agregado

- `guardia-tests.yml` (fase V, ítem V2, solbeet/workflows#9): job `tests` que frena el PR que borra, debilita o saltea tests existentes o toca `tests/aceptacion/`, salvo label `tests-con-dale` puesto por una persona que no es el autor, después del último push. Comparación por árbol sintáctico en Python y por líneas en otros lenguajes. [ADR 0008](docs/decisiones/0008-guardia-de-tests.md).
- `examples/guardia-tests.yml` y `tests/guardia/test_guardia.py` (30 casos, en `selftest / hygiene-logic`).

## [1.4.0] - 2026-10-13

Sin tag publicado: se etiqueta al mergear (ver `docs/desarrollo.md`). Al publicarlo, `v1` se mueve (workflow nuevo, compatible).

### Agregado

- `gates.yml` (fase V, ítem V1, solbeet/workflows#8): jobs `cobertura-cambio` (diff-cover ≥ 80%), `migraciones` (pytest-alembic + squawk sobre el SQL de las migraciones nuevas), `contrato` (Schemathesis contra la app levantada en el runner) y `dependencias` (OSV-Scanner). Solo frenan lo que introduce el PR: comparan contra la rama base. [ADR 0007](docs/decisiones/0007-gates-sobre-el-diff.md).
- `examples/gates.yml` y casos de veredicto en `tests/gates/test_gates.py` (corren en `selftest / hygiene-logic`).

## [1.3.0] - 2026-10-11

### Agregado
- `imagen.yml`: anotaciones OCI (incluida `org.opencontainers.image.revision` con el sha completo) en cada manifiesto y en el índice multi-arch (`DOCKER_METADATA_ANNOTATIONS_LEVELS: manifest,index`), además del label que ya estaba. Outputs `tag` (`sha-<sha7>`) y `revision` (sha completo) para el caller. Motivo: el deploy a staging de solbeet-run (contrato v5 «Deploy por ambientes», roadmap F1.2) y los estados derivados (ADR 0002 de la fábrica) necesitan el sha completo; `sha-<sha7>` solo es ambiguo para la API de compare.

## [1.2.0] - 2026-10-08

### Cambiado
- `imagen.yml`: por defecto construye `linux/amd64,linux/arm64` (imágenes multi-arquitectura) y agrega QEMU cuando hay arm64. Motivo: los servidores de Solbeet y de los clientes pueden ser ARM o x86 (el entorno de prueba usa uno de cada uno). Para volver a una sola arquitectura, pasar `plataformas: linux/amd64`.

## [Sin publicar]

## [1.1.0] - 2026-10-08

Tag local en la rama `integracion/opcion-b` (sin push): se publica después de mergear el PR con merge commit. Al publicarlo, `v1` se mueve a esta versión (cambio compatible).

### Agregado

- `imagen.yml`: workflow reutilizable que construye y publica la imagen de un servicio en `ghcr.io/<owner>/<imagen>` (tags `X.Y.Z` desde un tag `vX.Y.Z` y `sha-<sha7>`; nunca `latest`). Acciones fijadas por SHA: `docker/setup-buildx-action` v4.4.1, `docker/login-action` v4.6.0, `docker/metadata-action` v6.2.0, `docker/build-push-action` v7.4.0. [ADR 0006](docs/decisiones/0006-imagenes-en-ghcr.md).
- `examples/imagenes.yml`: caller que publica al pushear un tag `v*.*.*`.

## [1.0.2] - 2026-10-08

Sin cambios en la lógica de los workflows. `v1` se mueve a esta versión.

### Agregado

- `LICENSE` con aviso de licencia propietaria y [ADR 0005](docs/decisiones/0005-licencia-propietaria.md).

### Cambiado

- Org de GitHub `solbeet` en lugar de `solbeet-factory` en `examples/`, el README y `docs/`. Los callers tienen que usar `solbeet/workflows/.github/workflows/<archivo>@v1`.

## [1.0.1] - 2026-10-08

Sin cambios en los workflows: solo documentación. `v1` se mueve a esta versión.

### Cambiado

- `docs/arquitectura.md`: la plantilla genera también `pr-hygiene.yml` y pasa siempre `frontend-dir`; ids de job alineados con `examples/`.
- `docs/estado.md`: verificación cruzada con la plantilla de PR de `solbeet-template` y la del plugin `solbeet` (la del plugin no pasaba `hygiene` antes de su v0.1.1).

## [1.0.0] - 2026-10-08

### Agregado

- `python-react.yml`: CI reutilizable con jobs `backend` (uv sync --frozen, ruff check, ruff format --check, pyright, pytest, Postgres opcional) y `frontend` (npm ci y scripts configurables; se saltea con `frontend-dir: ""`). Caché de uv y npm, concurrencia por PR, `contents: read`.
- `claude-review.yml`: revisor independiente con `anthropics/claude-code-action` v1.0.245. Acepta `ANTHROPIC_API_KEY` o `CLAUDE_CODE_OAUTH_TOKEN`, saltea borradores, inputs `model` y `max-turns`.
- `pr-hygiene.yml`: jobs `hygiene` (secciones requeridas del cuerpo, aviso por diff grande, `.rej`, marcadores de conflicto) y `secret-scan` (gitleaks 8.30.1 con checksum verificado sobre los commits del PR).
- `selftest.yml`: actionlint 1.7.12, casos de `pr-hygiene` (`tests/hygiene/`) y ejecución de los workflows contra `tests/fixture/`.
- `examples/` con los workflows para un repo cliente.
- `scripts/lint-workflows.sh`, documentación (`README.md`, `AGENTS.md`, `docs/`) y ADRs 0001–0004.
