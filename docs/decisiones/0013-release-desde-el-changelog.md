# 0013 · Release desde el changelog

- Estado: propuesta (la acepta quien mergea el PR)
- Fecha: 2026-12-22

## Contexto

Publicar una versión son dos pasos a mano: mergear el PR de release y empujar el tag, que recién ahí dispara la construcción de las imágenes. Si nadie empuja el tag, la versión queda escrita y sin publicar. Si la construcción falla, el tag ya existe y apunta a una versión sin imagen.

## Decisión

`release-desde-changelog.yml`: el changelog dice qué versión tiene que existir y el tag dice que ya se publicó. En cada push a la rama principal, si la versión más nueva no tiene tag, se publica.

1. **El tag va último.** Las imágenes se publican como `sha-<sha7>`. Con todas arriba, un solo job les agrega la versión y crea el tag y el release en un único pedido a la API.
2. **`imagen.yml` no cambia.** Poner la versión es agregarle un tag al índice ya publicado: el digest es el mismo.
3. **La lógica va en el reutilizable**, no en un subcomando de `changelog.py`. Los repos ya tienen copias de ese script; sumarles esto haría que cada arreglo se repita en cada una. `changelog.py` sigue armando el PR de release.
4. **Falla antes de construir** si la versión no coincide con `pyproject.toml`, si hay un tag mayor o si un encabezado está mal formado.
5. **La aprobación es opcional** (input `environment`). La firma por defecto va en la entrada (el PR), no en la salida.

## `reflex-release` o lo nuestro

[`reflex-release`](https://github.com/reflex-dev/reflex/blob/main/packages/reflex-release/README.md) (Apache 2.0) resuelve lo mismo para paquetes de Python.

| De `reflex-release` | Decisión |
|---|---|
| El changelog es la fuente de verdad y el tag marca lo publicado | Se adopta la idea |
| Primero se publica y después se crea el tag | Se adopta la idea |
| La aprobación va en el job que tiene la credencial | Se adopta, opcional |
| Publicación en PyPI con OIDC | No aplica: publicamos imágenes en GHCR |
| Fragmentos con towncrier y versión desde el tag | No: ya hay `changelog.d/` y la versión se escribe en el PR de release |
| No corre sin revisores en el environment | No: la firma va en la entrada |

No se copió código, así que no hay atribución de licencia que agregar.

## Consecuencias

- El tag lo crea el `GITHUB_TOKEN`, y [esos eventos no disparan otros workflows](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow). Un repo que adopta esto quita `on: push: tags` de `imagenes.yml`; si quedara, un tag hecho a mano volvería a publicar.
- Los [revisores de un environment](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments) en repos privados piden un plan Enterprise. Con otro plan, en un repo privado `environment` no frena nada.
- Si falla al ponerle la versión a la segunda imagen, la primera ya la tiene y no hay tag. El reintento la pisa. Quien consuma imágenes tiene que mirar el tag de git o el release, no el registro.
- Con dos pushes en cola detrás de una corrida, GitHub [descarta el del medio](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency). Si ese traía una versión propia, queda sin publicar: solo se publica la más nueva.
- El label `org.opencontainers.image.version` de la imagen no lleva la versión, porque se construye antes de tenerla. La revisión sí está.
- **Al adoptarlo**, si la versión más nueva del changelog no tiene tag, se publica en ese mismo push. Antes hay que verificar que lo tenga.
