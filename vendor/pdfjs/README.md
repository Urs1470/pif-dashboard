# pdf.js (viewer vendorizat)

Cititorul de PDF din Torqa (manualele din `raw/` si documentele Office convertite) ruleaza in acest viewer, servit de
server la `/pdfjs/...` (`blueprints/vault.py`, ruta `pdfjs`). Cod static, fara date: se serveste fara autentificare.

- Versiune: **pdf.js 6.5.438**, build generic oficial (`pdfjs-6.5.438-dist.zip`)
- Sursa: https://github.com/mozilla/pdf.js/releases/tag/v6.5.438
- SHA-256 al zip-ului: `fcbe9ba21d9911843e3502adc178a7f549a524a4055f887bedc942e5490c6ba1`
- Licenta: Apache-2.0 (`LICENSE`; licentele wasm in `web/wasm/LICENSE_*`)

Ce s-a pastrat din zip (22 MB -> 8,5 MB, ~2,9 MB comprimat in git): `build/` (`pdf.mjs`, `pdf.worker.mjs`,
`pdf.sandbox.mjs`, `pdf.renderer.mjs`) si din `web/`: `viewer.html|css|mjs`, `cmaps/`, `standard_fonts/`, `wasm/`, `iccs/`,
`images/`, `locale/locale.json` plus `en-US` si `ro`. S-au scos: toate `*.map`, `debugger.*`, `compressed.tracemonkey-pldi-09.pdf`
(PDF-ul implicit al viewerului: fara `?file=` viewerul da eroare) si celelalte 112 de limbi (viewerul cade pe engleza incorporata).

Fisierele nu se editeaza: se inlocuiesc cu un build nou, iar versiunea si hash-ul de mai sus se schimba odata cu ele.

Deschidere: `/pdfjs/web/viewer.html?file=<url semnat din /api/vault/link>#page=N&search=termen&phrase=true`. `file=` trebuie
sa fie pe aceeasi origine cu viewerul (`HOSTED_VIEWER_ORIGINS`, `viewer.mjs`: "file origin does not match viewer's").
