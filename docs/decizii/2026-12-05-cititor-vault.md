# 2026-12-05 — Cititorul de vault din Torqa (server)

Ce se schimba pentru Ion: Torqa poate deschide din telefon notele vault-ului, manualele PDF din `raw/` (la pagina cautata, cu termenul
evidentiat), imaginile, documentele Office (ca PDF) si documentele din firul asistentului. Tokenul de dispozitiv citeste acum tot vault-ul
MAI PUTIN lista de excluderi; pana azi citea doar notele din dosarele de proiect.

## Decizii

1. **Lista de excluderi, in vault.** `references/vault-exclude.txt` (o cale pe rand, `/` la final = folder, `#` comentariu), citita din oglinda,
   cu cache pe mtime si marime (`obsidian._reguli_excludere`). Repo-ul public nu publica numele cailor sensibile. Minimul din cod se aplica
   MEREU, si cu lista prezenta: `tools/`, `.claude/`, `.git/`, lista insasi, orice componenta ascunsa. Lista doar adauga (un fisier gol sau
   trunchiat nu deschide nimic); lipsa ei = doar minimul; un fisier care exista dar nu se citeste = totul exclus; la un `git reset --hard`
   (lipsa de o clipa) se tine lista veche 60 s. Se aplica pe calea REALA (legaturi simbolice, `..`) si inainte de `isfile`, ca 403 si 404 sa nu
   arate ce exista (si pe cautare/termen, pe calea reala a fiecarui rezultat), pe TOATE rutele cititorului si pe `/api/obsidian/note`. Sesiunea si tokenul de masina nu se filtreaza.
   Format: `#` e comentariu doar la inceputul randului (`raw/clienti/Plan #3/` ramane intreg), BOM-ul se ignora, fara globuri: o regula cu
   `*`, `?` sau `[` exclude folderul literal de dinaintea lor (`raw/clienti/*` -> `raw/clienti`; `wiki/*/x.md` -> tot `wiki`) si scrie un
   avertisment in log; fara folder literal (`*.pdf`) se ignora, tot cu avertisment.
2. **Fisiere binare prin URL semnat.** `/api/vault/link` da `/vault-file/<cale>?e=&s=`, 2 ore; HMAC pe o cheie derivata din `SECRET_KEY` cu
   eticheta proprie; semnatura acopera scope-ul emitentului (un link emis unui dispozitiv poarta excluderile), sursa, varianta si calea.
   `/vault-file/` e in afara `/api/` (pdf.js face multe cereri Range; limita de 60/min ar fi taiat o carte). Realpath-ul trebuie sa fie in oglinda
   SAU in `realpath(oglinda/raw)` (`raw/` e o legatura spre Insync).
3. **O singura ruta de fisier, cu `?src=`** (`vault` | `asistent`), nu doua: autentificarea, semnatura, antetele si conversia sunt aceleasi.
   Atasamentele au accesul de azi (sesiune sau orice Bearer valid, deci si dispozitivul); nu se largeste nimic.
4. **Office -> PDF** cu LibreOffice headless la prima cerere (`?f=pdf`), cache pe sha256 in `uploads/vault-cache/`, un singur `soffice` odata
   (lock pe fir si `flock` intre workeri), profil separat, `systemd-run --user --scope -p MemoryMax=600M -p MemorySwapMax=0 timeout 60 soffice ...`
   cu `XDG_RUNTIME_DIR` pus in mediul procesului; un continut care esueaza (sha256 + extensie) primeste un marcaj `.fail` de 5 minute si
   raspunde 502 pe loc, fara soffice si fara lock; sha256 al destinatiei se calculeaza pe COPIA din directorul de lucru; fara `systemd-run` ruleaza direct sub `timeout`. Fara `soffice`: 501, originalul ramane.
5. **Viewerul pdf.js 6.5.438 vendorizat** in `vendor/pdfjs/` (nu in `static/`: `/static/pdfjs/` ramane 404, cum cere `test_retragere`), servit la
   `/pdfjs/` cu CSP propriu si `frame-ancestors 'self' https://localhost capacitor://localhost` (aplicatia Android ruleaza pe `https://localhost`).
6. **`/api/vault/term` cere `family`:** `kb.py find` iese cu 2 fara `--family`/`--pdf`.

7. **Ecranele de folder (adaos, acelasi zi).** `GET /api/vault/tree` primeste `files` (pdf, imagini, Office urmarite de git; `notes` neschimbat) si
   `GET /api/vault/raw?dir=` listeaza `raw/` din `references/data/raw-manifest.jsonl` (nu din `os.walk` peste 18 GB): doar extensiile permise si doar
   fisierele care exista pe disc (reverificate cel mult o data pe minut), cache pe (mtime, marime) al manifestului; dispozitivul nu vede ce e
   exclus pe calea reala (o legatura din `raw/` spre `raw/clienti/` dispare), iar un `dir` exclus da 403 inainte de 404. Masurat pe 3.000 de
   intrari, token de dispozitiv, prima cerere: 78 ms (SSD, test). Ambele raspunsuri au ETag/304.

8. **Puntea postMessage a viewerului (adaos).** Pe Android aplicatia ruleaza pe `https://localhost`, iar viewerul e iframe pe `pif.iupif.org`:
   parintele nu poate atinge `window`-ul iframe-ului, deci cautarea, pagina si atingerea trec prin mesaje. `vendor/pdfjs/web/torqa-bridge.js`
   (modul, dupa `viewer.mjs`) si `torqa-bridge.css` le adauga; singura editare in fisierele pdf.js e cele doua linii din `viewer.html`.
   Protocolul (v1) e in Torqa, `docs/torqa/vault-pdf-bridge.md`. Fara `?bridge=1` viewerul ramane cel obisnuit si nu trimite nimic. `po` (originea
   parintelui) trebuie sa fie o origine pura din `cors.py` `ORIGINI` (`https://localhost`, `capacitor://localhost`) sau chiar originea viewerului
   (Torqa web); altfel scriptul nu face nimic. Iese un singur `postMessage`, cu tinta `po` (sau `event.origin` al comenzii, aceeasi origine);
   intra doar de la `window.parent` cu `event.origin === po`. Nu pleaca text din document, doar numere si `query`-ul trimis de aplicatie;
   mesajul de eroare e fix, ca un URL semnat sa nu iasa din viewer. Doua puncte in care sursa pdf.js 6.5.438 difera de documentul Torqa: valorile
   `FindState` sunt 0 gasit, 1 negasit, 2 trecut prin capat, 3 in curs (documentul le da cu 2 si 3 inversate; scriptul urmeaza sursa), iar
   `pending` se raporteaza cat timp cautarea nu a vazut toate paginile, nu doar pana la primul rezultat. Originile de dezvoltare
   (`http://localhost:*`, `http://127.0.0.1:*`) din documentul Torqa nu sunt in lista: Torqa dev ruleaza cu mock-ul din harness.

9. **KaTeX si Mermaid vendorizate (adaos).** Torqa nu poate lua dependinte noi in radacina (`CLAUDE.md:66` din Torqa), deci cititorul le incarca din
   server, ca pe pdf.js: `vendor/katex/` (katex 0.19.1: `katex.min.js|css`, `contrib/auto-render.min.js`, doar `fonts/*.woff2`; css-ul trece `.woff` si `.ttf`
   doar ca alternative) si `vendor/mermaid/mermaid.min.js` (mermaid 12.4.1, build IIFE, 5,76 MB, ~1,66 MB comprimat). Versiune, data si sha512-ul
   tarball-ului sunt in README-ul fiecaruia (verificate cu `npm view <pkg>@<ver> dist.integrity` si cu hash-ul tarball-ului descarcat). Rutele
   `/katex/<cale>` si `/mermaid/<cale>` trec prin acelasi `_static_vendor` ca `/pdfjs/` (safe_join, realpath, tipuri, nosniff, ETag, fara cookie
   si fara sesiune scrisa), cu `Cache-Control: public, max-age=604800` si, in plus, `Access-Control-Allow-Origin` doar pentru originile din `cors.py`
   (`Vary: Origin` pe toate raspunsurile, 404 inclus): un font dintr-un stylesheet de pe alta origine (aplicatia pe `https://localhost`, serverul
   pe `pif.iupif.org`) se incarca in mod CORS. Probat in Chromium (css + js + fonturi de pe alta origine, formule randate, diagrama randata).

10. **Toate fisierele (2026-12-06; inlocuieste regula extensiilor din 2 si 7).** Ion vrea in cititor tot ce vedea in Obsidian. `files` din arbore e
    orice fisier urmarit de git in afara de `.md` (orice extensie, si fara; fara componente ascunse). `raw/` se listeaza DIN DISC
    (`_parcurge_raw`: fisiere obisnuite sub `realpath(oglinda/raw)`, fara componente ascunse, folderele-legatura nu se urmaresc, o legatura spre
    fisier doar daca realpath-ul ei sta in oglinda sau in `raw/`, ca la `_rezolva_vault`), cel mult o data pe minut; manifestul doar adauga `pages`,
    `doc`, `rev` (null daca lipsesc), deci un manifest lipsa nu mai da 503 si nu mai exista gratia de 60 s. ETag-ul lui `raw/` poarta si
    marimea fiecarui fisier. `/api/vault/link` si `/vault-file/` nu mai dau 415: tipul vine din `EXT_PERMISE` (ca pana acum), din `EXT_TEXT`
    (`text/plain; charset=utf-8`, inline; si html, js, xml se vad ca text) sau e `application/octet-stream` cu `attachment`; tot ce nu e imagine/PDF
    sau Office primeste `Content-Security-Policy: sandbox`. Consecinta de stiut: tokenul de dispozitiv citeste acum orice fisier din oglinda care
    nu e pe lista de excluderi (si `.json`, `.py`, `.ps1` din `references/`); ce nu trebuie sa vada telefonul se pune in `references/vault-exclude.txt`.
    Masurat: 8.020 de fisiere intr-un arbore pe tmpfs se parcurg in 16 ms (pe Insync, neverificat); arborele cu 1.455 de fisiere non-`.md` din
    vault-ul de lucru, 60 ms la prima cerere.

## Schimbari ulterioare

- 2026-12-06: `GET /api/obsidian/note` a plecat. Era aliasul lui `/api/vault/note` din vremea in care vault-ul se edita in Obsidian
  (retras); aceeasi functie (`_nota_raspuns`), iar singurul client, Torqa, citeste acum prin `/api/vault/note` (care cere si `path`
  valid si reimprospateaza oglinda). Acum da 404 `{"error": "Endpoint inexistent"}`; testele de dispozitiv (excluderi, 403 inainte de 404,
  doar citire) au trecut pe `/api/vault/note`. Neschimbat: `/api/obsidian/vault-key`, `vault-sync` si `/api/proiecte/<id>/wiki`.
- 2026-12-06: Office ramane PDF convertit pe server, nu randat pe telefon (Ion: „lasa asa cum e”). Cantarite: LibreOffice WebAssembly
  (ZetaOffice, beta, 32 MB binar + 15 MB date, cere SharedArrayBuffer, nedovedit in WebView-ul Capacitor), docx-preview (fara paginare,
  fara campuri, doar fonturile incorporate: antetul PV-urilor ar cadea pe Roboto) si SheetJS CE (fara formatare conditionala). Un export
  pe care LibreOffice 24.2 il pica se reia o data prin ODF (`RUTA_ODF`, commitul „Retry a failed Office export through its ODF format”).
- 2026-12-13: un xlsx/xlsm pe care il pica si ruta ODF se mai incearca o data, fara formatarea conditionata (`EXT_FARA_FC`,
  `_copie_fara_fc`): Montaj_GSM3_26_230.xlsx, in forma din 2026-12-08 (4 foi), moare (134) si prin .ods; fara formatarea
  conditionata iese in 4 pagini. LibreOffice 26.2.5 si 26.8.3 mor la fel pe el (E-541 in Knowledge), deci versiunea nu e calea.
  Pretul: culorile conditionate (verdele bifelor) lipsesc din PDF; valorile raman.

## Dupa deploy (neverificat pe serverul real)

- `references/vault-exclude.txt` trebuie adaugat in vault inainte ca telefonul sa citeasca ceva in plus; pana atunci dispozitivul vede tot minus minimul.
- Primul `/api/vault/search` construieste indexul `tools/.cache/vault-index.sqlite` in oglinda si poate depasi 25 s pe T450: rulat o data
  `python3 tools/vaultq.py --build` in `~/Projects/Knowledge`.
- Torqa pe Android: viewerul e un iframe cross-origin (`https://localhost` -> `pif.iupif.org`); puntea (punctul 8) s-a probat in Chromium cu
  originile separate (`https://localhost` -> `https://pdf.test`), nu intr-un WebView Android.
