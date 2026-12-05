# Runtime de ECC (vendorizado)

Este directorio contiene una copia de una parte del runtime de
[ECC](https://github.com/affaan-m/ECC):

    scripts/   -> scripts/

Es lo que necesitan los hooks (`scripts/hooks/*.js` hace
`require('../lib/...')`) y las propias skills de ECC, que invocan scripts
suyos (`scripts/astra-review.js`, `scripts/ui-canvas.js`, ...).

Se han medido los 27 handlers de MiniMax Code y los 25 de ZCode con este
runtime: los mismos codigos de salida, los mismos bloqueos y la misma
Fact-Forcing Gate que con el checkout completo de ECC.

Se vendoriza para que la instalacion sea autocontenida y para que el
`hooks.json` instalado no dependa de donde este el checkout de ECC.

## Licencia

MIT, la misma que ECC. Ver `NOTICE.md` en la raiz del repositorio.

## Como se actualiza

    python3 tools/vendor_runtime.py --ecc <ruta ECC> --out vendor/ecc-runtime

El build lo hace automaticamente: `./tools/build.sh` refresca este directorio
cada vez que regenera el catalogo.
