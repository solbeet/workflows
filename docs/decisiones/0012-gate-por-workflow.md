# 0012 · Un gate por workflow obligatorio

- Estado: propuesta (la acepta quien mergea el PR)
- Fecha: 2026-12-22

## Contexto

Los rulesets exigen nombres de job sueltos (`ci / backend`, `pr-hygiene / hygiene`). Ese nombre sale del id del job que llama y del `name:` del reutilizable: cambia al renombrar un job o sumar una matriz, y nada avisa. El PR queda esperando un check que ya no existe.

Lo que dice GitHub ([checks requeridos](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks), [expresiones](https://docs.github.com/en/actions/reference/workflows-and-actions/expressions)):

- Un job salteado por `if:` cuenta como aprobado. Un job que depende de uno que falló se saltea, así que sin `always()` un gate aprobaría justo cuando algo falla.
- Un workflow salteado por `paths` deja su check pendiente para siempre.
- Para un check requerido cuenta la última corrida de cada workflow.

## Decisión

1. **El gate va en el workflow que llama**, no en los reutilizables. Cada workflow que bloquea merges termina en un job `<archivo>-gate` con `if: always()` y `needs` con todos los demás. El check se llama igual que el job (`ci-gate`), sin depender de los nombres de adentro.
2. **La lógica es la acción `.github/actions/ci-gate`**, que recibe `toJSON(needs)`. Pasa solo con `success` o `skipped`; cualquier otro resultado, conocido o no, falla y se nombra. Sin resultados falla como `no_medido`.
3. **Lo que no bloquea va en otro workflow.** Un job informativo detrás de un gate deja de ser informativo; uno afuera del `needs` pasa inadvertido. En este repo son `selftest.yml` y `selftest-asesor.yml`.
4. **`scripts/verificar_gates.py` compara workflows y ruleset** (exportado en `.github/rulesets/checks-requeridos.json`). Corre con los tests de `hygiene-logic`.
5. **La transición queda escrita.** Un gate que todavía no está en el ruleset va en `pendientes`. Si ya está en el ruleset y sigue en `pendientes`, el control falla.

## Alternativas descartadas

- **Gate dentro de `python-react.yml` y `pr-hygiene.yml`.** Con `@v1` les agrega un job a todos los clientes sin que lo pidan, y el check sigue llevando el id del job que llama (`ci / python-react-gate`).
- **`if: !cancelled()`.** Es lo que GitHub recomienda en general, pero acá una corrida cancelada saltearía el gate y un job salteado cuenta como aprobado.
- **Exportar el ruleset en cada corrida.** Leer las reglas de otro repo privado pide un token con más permisos. El costo de versionar el archivo: si alguien cambia el ruleset y no lo exporta, el control no se entera.

## Compatibilidad y orden de migración

Ningún job, input ni check existente cambia de nombre: `ci / backend` y `ci / frontend` siguen saliendo igual con `@v1`. Es una versión menor. En cada repo, en este orden:

1. Publicar la versión de `workflows` que trae la acción y mover `v1`.
2. PR en el repo que suma los jobs `ci-gate` y `pr-hygiene-gate` (están en `examples/`). El ruleset todavía exige los nombres viejos, así que se mergea como cualquier otro.
3. Mirar en un PR posterior que los dos gates salgan en verde.
4. Una persona agrega los gates al ruleset **sin quitar** los checks viejos. Los PRs abiertos antes del paso 2 quedan esperando el gate hasta que traen `main`.
5. Cuando todos los PRs abiertos tienen el gate, una persona quita los nombres viejos.
6. Exportar el ruleset de nuevo y sacar el gate de `pendientes`.

`checks-apps` es un ruleset compartido por varios repos: los pasos 4 y 5 esperan a que **todos** hayan pasado el 2. Los checks de otras Apps (`solbeet / decision`) no se tocan.

Para volver atrás: agregar los nombres viejos al ruleset y después quitar los gates. En ese orden, para no dejar un momento sin checks.

## Consecuencias

- Un job más por workflow. Tarda segundos, pero ocupa un runner: con un scale set chico espera su turno en la cola.
- Deshabilitar un workflow obligatorio desde la configuración de Actions deja su gate pendiente, y ningún test lo ve. Antes hay que sacarlo del ruleset.
