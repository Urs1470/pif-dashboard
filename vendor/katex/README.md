# KaTeX (vendorizat)

Formulele din notele si manualele din cititorul Torqa. Torqa nu poate lua dependinte noi in radacina, deci le incarca la nevoie din
server, de la `/katex/...` (`blueprints/vault.py`, ruta `katex`; public, fara cookie, cu `Access-Control-Allow-Origin` pentru originile
din `cors.py`, ca fonturile sa se incarce din aplicatia Android).

- Pachet: **katex 0.19.1** (npm, `npm pack katex@0.19.1`)
- Publicat pe npm: 2026-10-23; luat: 2026-12-05
- Integritate (tarball, `npm view katex@0.19.1 dist.integrity`):
  `sha512-jG8uKntjSEcm2EpQOh0XturpPuuC9r3Sq5HLHdsFdWZT27E672SF19QEi+of0/YeOy15lDgRhKvr5614uRrEfA==`
- Licenta: MIT (`LICENSE`)

Ce s-a pastrat din `dist/`: `katex.min.js`, `katex.min.css`, `contrib/auto-render.min.js`, `fonts/*.woff2` (20 de fisiere). Fonturile `.woff` si
`.ttf` lipsesc: `katex.min.css` le trece doar ca alternative dupa `.woff2`, pe care il citesc toate WebView-urile de azi; `katex.min.css`
nu s-a modificat. Fisierele nu se editeaza: se inlocuiesc cu un build nou, iar versiunea si hash-ul de mai sus se schimba odata cu ele
(`teste/test_vault_cititor.py`, clasa `BibliotecaVendor`, verifica ca versiunea din acest fisier e cea din `katex.min.js`).

Folosire: `<link rel="stylesheet" href="/katex/katex.min.css">`, `katex.min.js`, apoi `contrib/auto-render.min.js`
(`renderMathInElement(element, {delimiters: [...]})`).
