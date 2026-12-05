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
   arate ce exista, pe TOATE rutele cititorului si pe `/api/obsidian/note`. Sesiunea si tokenul de masina nu se filtreaza.
2. **Fisiere binare prin URL semnat.** `/api/vault/link` da `/vault-file/<cale>?e=&s=`, 2 ore; HMAC pe o cheie derivata din `SECRET_KEY` cu
   eticheta proprie; semnatura acopera scope-ul emitentului (un link emis unui dispozitiv poarta excluderile), sursa, varianta si calea.
   `/vault-file/` e in afara `/api/` (pdf.js face multe cereri Range; limita de 60/min ar fi taiat o carte). Realpath-ul trebuie sa fie in oglinda
   SAU in `realpath(oglinda/raw)` (`raw/` e o legatura spre Insync).
3. **O singura ruta de fisier, cu `?src=`** (`vault` | `asistent`), nu doua: autentificarea, semnatura, antetele si conversia sunt aceleasi.
   Atasamentele au accesul de azi (sesiune sau orice Bearer valid, deci si dispozitivul); nu se largeste nimic.
4. **Office -> PDF** cu LibreOffice headless la prima cerere (`?f=pdf`), cache pe sha256 in `uploads/vault-cache/`, un singur `soffice` odata
   (lock pe fir si `flock` intre workeri), profil separat, `systemd-run --user --scope -p MemoryMax=600M -p MemorySwapMax=0 timeout 60 soffice ...`
   cu `XDG_RUNTIME_DIR` pus in mediul procesului; fara `systemd-run` ruleaza direct sub `timeout`. Fara `soffice`: 501, originalul ramane.
5. **Viewerul pdf.js 6.5.438 vendorizat** in `vendor/pdfjs/` (nu in `static/`: `/static/pdfjs/` ramane 404, cum cere `test_retragere`), servit la
   `/pdfjs/` cu CSP propriu si `frame-ancestors 'self' https://localhost capacitor://localhost` (aplicatia Android ruleaza pe `https://localhost`).
6. **`/api/vault/term` cere `family`:** `kb.py find` iese cu 2 fara `--family`/`--pdf`.

## Dupa deploy (neverificat pe serverul real)

- `references/vault-exclude.txt` trebuie adaugat in vault inainte ca telefonul sa citeasca ceva in plus; pana atunci dispozitivul vede tot minus minimul.
- Primul `/api/vault/search` construieste indexul `tools/.cache/vault-index.sqlite` in oglinda si poate depasi 25 s pe T450: rulat o data
  `python3 tools/vaultq.py --build` in `~/Projects/Knowledge`.
- Torqa pe Android: viewerul e un iframe cross-origin (`https://localhost` -> `pif.iupif.org`).
