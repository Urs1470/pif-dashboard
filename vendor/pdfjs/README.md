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

Fisierele pdf.js nu se editeaza: se inlocuiesc cu un build nou, iar versiunea si hash-ul de mai sus se schimba odata cu ele. Adaosuri Torqa
(nu vin din zip): `web/torqa-bridge.js` si `web/torqa-bridge.css` (puntea postMessage catre aplicatie, vezi
`docs/decizii/2026-12-05-cititor-vault.md` punctul 8) si cele doua linii care le incarca in `web/viewer.html`
(`<link ... torqa-bridge.css>` dupa `viewer.css`, `<script ... torqa-bridge.js>` dupa `viewer.mjs`). La un build nou de pdf.js se pastreaza
cele doua fisiere si se readauga cele doua linii; `teste/test_vault_cititor.py` (clasa `Pdfjs`) pica daca lipsesc. Scriptul foloseste
`PDFViewerApplication.eventBus`, `findController._pageMatches` / `_dirtyMatch` / `_pageContents` (fragmentele din `find-pages`) / `selected` (pagina potrivirii din `find-result`) / `state.entireWord`, evenimentul `findfromurlhash` (cautarea din `#search=`, repetata ca intreg cuvant pentru coduri), `passwordPrompt.open` si `FindState` (0..3), iar pentru zoomul neted si derularea fara blocaje (2026-12-13) `PDFViewerApplication.updateZoom` / `touchPinchCallback` / `touchPinchEndCallback` (inlocuite pe obiect), `pdfViewer.updateScale` / `viewer` / `container` / `getPageView(i).div`, evenimentul `pagerender` si `pageView._accessibilityManager` (prototipul lui, `enable`): se reverifica la fiecare versiune.

Deschidere: `/pdfjs/web/viewer.html?file=<url semnat din /api/vault/link>[&bridge=1&po=<originea aplicatiei>]#page=N&search=termen&phrase=true`. `file=` trebuie
sa fie pe aceeasi origine cu viewerul (`HOSTED_VIEWER_ORIGINS`, `viewer.mjs`: "file origin does not match viewer's").
