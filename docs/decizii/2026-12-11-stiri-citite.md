# 2026-12-11 — Stirile citite din „Editia de azi” (schema v53, `/api/stiri/rezultate/<id>/citite`)

Ce a decis Ion (2026-12-11): pagina News din Torqa devine „Editia de azi” (varianta E): rezultatul zilnic al sablonului `stirile-zilei` se arata stire cu stire, o stire citita se
strange, iar editia se incheie cu „That's all for today”. Starea „citit” sta **pe server**, ca telefonul si PC-ul sa fie de acord. Rezultatul e un mesaj `rezultat` din firul asistentului
(`GET /api/stiri/rezultate`), cu textul in Markdown (`## <sectiune>`, apoi itemi care incep cu un titlu **aldin**); serverul nu il parseaza.

## Ce s-a decis

1. **Tabela `stiri_citite`** (v53): `(rezultat, cheie)` cheie primara, `la` = momentul citirii (ISO UTC cu `Z`); `WITHOUT ROWID`. `rezultat` = id-ul mesajului din fir (`m_<hex>`). `cheie` o face Torqa
   (`<slug-sectiune>/<12 hex din sha1 al titlului normalizat>`); serverul o valideaza (1-80 de caractere din `[a-z0-9/-]`) si o tine opaca.
2. **Fara cheie straina spre `asistent_fir`.** Un backup restaurat poate purta stiri citite ale unor mesaje pe care plafonul firului le-a taiat dupa backup; o cheie straina ar anula tot restore-ul.
   In loc de ea, triggerul `trg_stiri_citite_mesaj_sters` (`AFTER DELETE ON asistent_fir`) sterge randurile unui mesaj cand firul il taie: o singura regula pentru orice cale de stergere
   (plafon, test, interventie de mana). Randurile orfane aduse de un restore sunt inofensive: ruta da 404 pentru un rezultat care nu mai e in fir.
3. **Migrarea v52 -> v53** (`database.migrate_v52_to_v53`, `asigura_stiri_citite`): aditiva si idempotenta (`CREATE TABLE/TRIGGER IF NOT EXISTS`), nu atinge nicio alta tabela si nu sadeste niciun rand;
   ruleaza si la `init_db` si in self-heal la fiecare pornire (un db-upload de dinainte de v53 lasa tabela lipsa, un `DROP TABLE asistent_fir` ia triggerul). Rollback: un server mai vechi ignora tabela si triggerul
   (triggerul se poate scoate cu `DROP TRIGGER trg_stiri_citite_mesaj_sters`). Dovada: `teste/test_migrari.py`, clasa `MigrareaV53`.
4. **Rute** (toate cu `login_required`; tokenul de dispozitiv le poate folosi pe toate): `GET /api/stiri/rezultate/<id>/citite` (`{rezultat, citite: [cheie]}`, in ordinea citirii),
   `PUT|PATCH .../citite` `{cheie, citita?}` (o stire), `POST .../citite/lot` `{chei: [1-100], citita?}` (butonul „marcheaza sectiunea citita”). Cititele sunt o ruta separata, nu un camp in lista de
   rezultate: lista ramane cum e (doar text, pana la 500 de rezultate), iar Torqa cere cheile doar pentru editia deschisa. Rezultat necunoscut (sau mesaj care nu e `rezultat`): 404.
5. **Idempotenta**: aceeasi stire pusa citita a doua oara nu schimba nimic (momentul ramane cel dintai); a scoate o stire necitita e tot 200; lotul repetat da `marcate: 0`. Lotul e o tranzactie:
   o cheie gresita anuleaza tot lotul (400).
6. **Backup** (`blueprints/admin.py`, `TABELE_BACKUP`): intra `stiri_articole`, `stiri_evidentieri` si `stiri_citite` (cele doua dintai nu erau, desi ele tin articolele salvate si evidentierile lui Ion; auditul din
   2026-12-11 a gasit lipsa). Ordine: `stiri_articole` inaintea lui `stiri_evidentieri` (cheia straina). Un backup facut inainte de v53 nu le are, iar restore-ul din el le goleste, cu avertisment in `absent_tables`
   si copia bazei de dinainte in `safety_copy` (acelasi comportament ca pentru orice tabela lipsa dintr-un backup mai vechi). `continut` al articolelor (pana la 20000 de caractere) face backup-ul mai mare.
