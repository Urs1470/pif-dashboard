# 2026-12-14 Alertele materialelor luate în seamă: `PUT /api/materiale/alerta`, stocate în `app_settings`

Ion, 2026-12-14, pe pagina Materials din Torqa: „trebuie să pot marca ca citite și luate în seamă avertizările, ca să
pot scăpa de ele manual”. Până acum o alertă pleca doar când îi dispărea cauza din colectare (apare LM-ul, se deschid
liniile de pontaj); una despre care Ion știa deja rămânea în listă. Macheta aprobată de Ion („e bine”):
https://claude.ai/artifact/W4G28pTb4RuVZxfVdMiEgD.

- **Contractul.** `PUT /api/materiale/alerta`, corp `{"proiect_id", "tip", "ref", "vazuta": true | false}`, cu `tip`
  și `ref` cum le dă `GET /api/materiale` pe alertă. Răspuns 200 `{"ok": true, "vazuta": {"la": "<ISO UTC cu Z>"} |
  null}`. 400 cu numele câmpului, 413 peste 16 KB, 409 la `true` când alerta nu e în ce arată GET-ul acum; `false` e
  200 și fără marcaj. A doua bifă pe aceeași alertă neschimbată păstrează ora. Scrie și tokenul de dispozitiv.
- **Citirea.** `GET /api/materiale` lasă alerta în `proiecte[].alerte` și îi pune `vazuta: {la}`; Torqa o scoate din
  listă și din contoare și o arată sub listă, de unde se poate readuce. Alerta nu se șterge din răspuns, ca readucerea
  să nu aștepte o colectare.
- **Ce înseamnă „aceeași alertă”.** Cheia e `tip|ref`, perechea din care se face și id-ul taskului. Peste ea, un
  „semn” al conținutului: la `livrare_dupa_start` și `livrare_aproape_start` numărul și lista de materiale cu
  termenele (startul perioadei e deja în `ref`); la celelalte nimic, fiindcă textul lor numără zilele lucrătoare
  scurse și s-ar schimba zilnic. O alertă cu alt semn reapare. Lista din text ține primele 5 materiale și un „încă
  N”: o schimbare doar printre cele de după al cincilea, cu același număr, nu readuce alerta.
- **Întreținerea.** La `PUT /api/materiale`, după scrierea snapshot-ului, pleacă marcajul alertei care nu mai e în
  colectare, al celei cu alt semn și al proiectului ieșit (`mentine_vazute`). O problemă care revine e deci alertă
  nouă.
- **Unde stau.** `app_settings`, cheia `materiale_alerte_vazute` (`{proiect_id: {"tip|ref": {la, semn}}}`), ca
  bifele pe materiale (decizia 2026-11-25): intră în backup, fără schemă, supraviețuiesc colectării.
- **Taskul alertei nu se atinge.** Ion a văzut în machetă că taskul rămâne și n-a cerut altceva; îl bifează el.

Codul: `blueprints/materiale.py` (`cheie_alerta`, `semn_alerta`, `aplica_vazute`, `mentine_vazute`, `put_alerta`).
Testele: `teste/test_materiale_alerta_vazuta.py`.
