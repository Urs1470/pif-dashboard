# Mermaid (vendorizat)

Diagramele din notele din cititorul Torqa. Ca `vendor/katex/`: se incarca la nevoie din server, de la `/mermaid/...`
(`blueprints/vault.py`, ruta `mermaid`; public, fara cookie, cu CORS pentru originile din `cors.py`).

- Pachet: **mermaid 12.4.1** (npm, `npm pack mermaid@12.4.1`)
- Publicat pe npm: 2026-12-01; luat: 2026-12-05
- Integritate (tarball, `npm view mermaid@12.4.1 dist.integrity`):
  `sha512-8uCLCSeow+N6CrNzAB54lbNFipC1DOPXZeOTeSlfvJaNUohg0A9eebmJNxs4Ik/OyEDqmF2thvyCzkwkmNnTtg==`
- Licenta: MIT (`LICENSE`)

Ce s-a pastrat din `dist/`: doar `mermaid.min.js` (build IIFE, 5,76 MB, ~1,66 MB comprimat; nu incarca alte fisiere si seteaza
`globalThis.mermaid`). S-au scos `*.map`, variantele `.mjs`/`chunks/` si tipurile. Fisierul nu se editeaza: se inlocuieste cu un build nou, iar
versiunea si hash-ul de mai sus se schimba odata cu el (`teste/test_vault_cititor.py`, clasa `BibliotecaVendor`).

Folosire: `<script src="/mermaid/mermaid.min.js">`, apoi `mermaid.initialize({startOnLoad: false, securityLevel: 'strict'})` si
`mermaid.render(id, text)`.
