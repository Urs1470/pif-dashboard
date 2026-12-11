# 2026-12-11 — O singura cautare in vault (`GET /api/vault/find`) si sursele raspunsului lui Torq (`surse`, asistent v1.24)

Ce a aprobat Ion (2026-12-11, Knowledge `references/decizii/2026-12-11-vault-integrat.md`, randul „V-S si V-T, o cautare, Torq cu surse”): cautarea aplicatiei acopera taskuri, proiecte, note, coduri si
manuale, iar raspunsul lui Torq arata sursele ca pastile. Din ce cere decizia de la server, aici sunt trei lucruri: manualele in cautare, ordonarea dupa proiectul curent si lista de surse trimisa
cu raspunsul. **Pinurile pe server NU sunt aici** (asteapta alegerea lui Ion pentru o tabela generica de marcaje, schema v54); nu s-a adaugat nicio tabela, nicio migrare.

## Cum vede serverul vault-ul si manualele

Oglinda git a vault-ului (`obsidian_vault_path`) are `raw/` ca legatura spre arhiva de manuale (Insync), deci serverul **vede** PDF-urile pe disc (`_parcurge_raw`) si citeste
`references/data/raw-manifest.jsonl` (cale, `pages`, `doc`, `rev`, `date`, `supersedes`). Nu extrage nimic din PDF-uri si nu tine un index nou: titlul vine din numele fisierului, familia din dosarul
`raw/<familie>/` (numele afisat din `references/data/familii.json`), editia, documentul si paginile din manifest. Textul din manuale ramane la `GET /api/vault/term` (kb.py, pe o familie).

## `GET /api/vault/find` (aditiv; `/api/vault/search` ramane neschimbata)

De ce o ruta noua: `/search` intoarce doar note si e folosita de Torqa de azi; un rezultat de alt fel in lista ei ar ajunge in cititorul de note ca un fisier gresit. `find` are o forma proprie, cu `kind`.

Cerere: `GET /api/vault/find?q=F30001&project=<README sau dosar sau dashboard_id>&kinds=note,code,manual&n=8` (`q` obligatoriu; restul optional; auth ca la celelalte rute vault, 401 fara token).

```json
{
  "query": "F30001",
  "project": {"path": "wiki/job/projects/agfd/2026-service/README.md", "title": "Service ventilator", "families": ["abb-acs880"]},
  "counts": {"note": 1, "code": 1, "manual": 1},
  "results": [
    {"kind": "code", "path": "wiki/job/abb-acs880/fault-codes.md", "line": 145, "family": "abb-acs880", "family_title": "ACS880",
     "doc": "fault-codes", "table": "faults", "code": "F30001", "name": "Overcurrent", "entries": 1,
     "edition": "3AUA0000085967 Rev Y, firmware 3.4x+", "stale": false, "in_project": true},
    {"kind": "note", "path": "wiki/job/abb-acs880/commissioning.md", "line": 88, "title": "ACS880 — Commissioning",
     "snippet": "F30001 = overcurrent, verifica ...", "zone": "job", "family": "abb-acs880", "in_project": true},
    {"kind": "manual", "path": "raw/abb-acs880/fw-sw-manuals/ABB_ACS880_Firmware_3AUA0000085967_RevY.pdf", "title": "ABB ACS880 Firmware",
     "family": "abb-acs880", "family_title": "ACS880", "doc": "3AUA0000085967", "edition": "Y", "date": "2025-06", "pages": 1021,
     "current": true, "in_project": true}
  ]
}
```

1. **Ordinea.** `in_project` intai, apoi `code`, `note`, `manual`; in fiecare fel, ordinea motorului (note si coduri: bm25 din `vaultq`) sau a scorului (manuale). `n` (1-25, implicit 8) e plafonul PE FEL, ca un fel
   cu multe potriviri sa nu inece celelalte; `counts` spune cate s-au intors din fiecare.
2. **Proiectul** (`project`): calea README-ului, calea dosarului lui, sau `dashboard_id` (cum il tine `/api/vault/home`). Un proiect necunoscut, sau exclus pentru token de dispozitiv, da `project: null` si
   cautarea merge fara context (nu 404: o cautare nu cade pentru ca proiectul n-are dosar in vault). Forma gresita da 400 `project_invalid`. In proiect = nota din dosarul proiectului sau din
   `wiki/job/<familie>/` a unei familii din frontmatter-ul lui (`familii:`); codul si manualul unei familii a lui. Cu proiect si un singur cuvant de 2-40 de caractere, tabelele familiilor proiectului se
   cauta si direct (exact, apoi prefix, ca `/api/vault/code`), fiindca motorul poate sa nu aduca randul codului intre primele 100.
3. **Codurile** vin din aceleasi rezultate `vaultq` (tabelele generate sunt indexate cate un rand): un rand din `fault-codes.md`/`parameters.md` devine `code`, cu numele, editia si `stale` din tabelul parsat (cache pe
   HEAD). Un cod cu mai multe randuri in acelasi tabel iese o data, cu `entries` (regula „2 entries”); `line` = primul rand. Daca linia din indexul `vaultq` nu mai e in tabel (indexul e in urma oglinzii),
   codul se ia din titlu si `name` e `""`.
4. **Manualele**: PDF-uri din `raw/<familie>/`, fara dosarele care nu sunt de echipament (`clienti`, `mail-archive`, `mail-attachments`, `meta`, `ofertare`, `personal`, `pif-dashboard`, `projects`, `team`; constanta
   `NEMANUALE`). Fiecare cuvant din `q` (fara diacritice, AND) trebuie sa apara in numele fisierului cu subdosare, numarul documentului sau familie (slug si nume afisat); cuvintele intregi si cele din nume/document
   conteaza mai mult; editia inlocuita de una mai noua (`supersedes` din manifest) vine dupa cea curenta (`current: false`). Fara manifest sau cu manifest stricat, manualele raman, cu `doc`, `edition`, `date`,
   `pages` null.
5. **Acces.** Tokenul de dispozitiv nu vede ce e pe lista de excluderi: nici nota, nici tabelul, nici manualul (pe calea reala), nici proiectul. Erori: 400 `lipseste_q` | `q_invalid` | `parametru_invalid` (n) | `kinds_invalid` |
   `project_invalid` | `vault_neconfigurat`; 502 `cautare_esuata`; 503 `ocupat`; 504 `timeout`. Cautarea e doar citire: o cerere repetata da acelasi raspuns, nu are efecte.
6. **Cost.** Pe vault-ul real (36 de familii, 34 de proiecte): prima cerere dupa pornire sau dupa un commit nou ~2,5 s (indexul `vaultq`, arborele git, tabelele), apoi 33-47 ms. Limita de cereri a rutelor `/api/*`
   (60 pe minut) ramane cea de azi; Torqa trimite o singura cerere pe cautare, nu una pe fel.

Respins: manualele in lista lui `/api/vault/search` (strica clientul care o citeste); un index propriu de manuale in baza (schema noua, fara nevoie: lista de pe disc e deja in cache pe 60 s);
extragerea de text din PDF-uri pe server (kb.py are deja `/api/vault/term`, pe o familie).

## `surse` pe mesajul asistentului (`/api/asistent` v1.24)

Raspunsul lui Torq e un mesaj `raspuns` (sau `info`/`rezultat`) pe care laptopul il trimite cu `POST /api/asistent/fir` (token de masina). Acelasi corp primeste acum `surse`; mesajul se pastreaza ca
document JSON in `asistent_fir.rand`, deci nu e nevoie de coloana noua si nici de migrare.

```json
POST /api/asistent/fir        (token de masina)
{"cine": "asistent", "tip": "raspuns", "text": "F30001 e supracurent ...", "raspuns_la": "m_a1b2c3",
 "surse": [
   {"tip": "cod",    "id": "wiki/job/abb-acs880/fault-codes.md", "titlu": "F30001 · Overcurrent", "cod": "F30001", "linie": 145, "familie": "abb-acs880"},
   {"tip": "nota",   "id": "wiki/job/abb-acs880/commissioning.md", "titlu": "ACS880 — Commissioning", "linie": 88},
   {"tip": "manual", "id": "raw/abb-acs880/fw-sw-manuals/ABB_ACS880_Firmware.pdf", "titlu": "ACS880 Firmware", "pagina": 311, "familie": "abb-acs880"}]}
```

`GET /api/asistent` (si `?dupa=`, `?loc=`) da fiecare mesaj cu `"surse": [...]`, lista in ordinea trimisa; **mereu prezent**, `[]` cand mesajul n-are, fiecare sursa cu toate cheile (`pagina`, `linie`, `familie`, `cod` null cand lipsesc):

```json
"surse": [{"tip": "manual", "id": "raw/abb-acs880/fw-sw-manuals/ABB_ACS880_Firmware.pdf", "titlu": "ACS880 Firmware",
           "pagina": 311, "linie": null, "familie": "abb-acs880", "cod": null}]
```

1. `tip` = `nota` | `cod` | `manual`. `id` = calea din vault (aceeasi cheie ca `ref.id` la `ref.tip: vault`, deci pastila se deschide cu acelasi cod ca un chip de vault). `titlu` 1-140 (textul pastilei). `pagina` (1-100000) doar la
   `manual`; `linie` (1-10^7) doar la `nota` si `cod`; `cod` (<= 40) obligatoriu la `cod` si numai acolo; `familie` = slug. Campuri necunoscute: 400 cu calea (`corpul.surse[0].extra`), ca peste tot in contract.
2. Cel mult 20 de surse; mesajele `raspuns`, `info`, `rezultat` (alt tip: 400). Mesajul lui Ion nu poarta `surse` (400).
3. **Validarea e a formei, nu a existentei.** Calea se normalizeaza cu functia cititorului (`..`, cai absolute si componente ascunse: 400; `nota` se termina in `.md`, `manual` in `.pdf`), dar fisierul nu trebuie sa fie in
   oglinda serverului: oglinda poate fi in urma laptopului, iar un raspuns nu se pierde pentru o pastila (clientul primeste 404 la deschidere, ca la orice link spre o nota stearsa).
4. **Idempotenta.** Duplicatele din acelasi corp (acelasi `tip`, `id`, `pagina`, `linie`, `cod`) se strang tacut, prima ramane, ordinea nu se schimba. Retrimiterea aceluiasi mesaj il dubleaza, ca pana acum
   (contractul firului n-are cheie de idempotenta, vezi `post_fir`).
5. **Compatibilitate.** Un Torqa vechi ignora cheia. `capabilitati` din `GET /api/asistent` primeste `surse`: clientul nou o poate cauta inainte sa arate pastile. Nu exista schema noua, deci nici rollback de date: un server
   mai vechi ar respinge `surse` cu 400 (camp necunoscut), iar sursele deja scrise ar ramane in document, nevazute.
6. **Nu s-a facut.** `surse` nu trece prin `PUT /api/asistent/fir/<id>/live` (textul care curge): pastilele apar cu mesajul final. Daca Ion le vrea in timp ce Torq scrie, campul se poate adauga la `live` ca optional, fara
   sa schimbe restul. Serverul nu filtreaza sursele la citire dupa lista de excluderi a dispozitivului: titlul si calea unei pastile sunt in textul raspunsului pe care Ion il primeste oricum; deschiderea fisierului
   exclus ramane 403 la `/api/vault/note`.

## Dovada

`teste/test_vault_cautare.py` (25 de teste: forma, proiect, manuale, excluderi, erori) si `teste/test_asistent.py`, clasa `SurseV124` (14 teste); poarta `python scripts/verifica.py --rapid`.
