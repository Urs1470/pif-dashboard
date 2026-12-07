# 2026-12-07 — Cititorul de vault: acasa, familie, cod, Recent

Ce se schimba pentru Ion: Torqa poate arata o pagina de pornire a vault-ului (proiectele deschise, familiile de echipament, ce e nou), pagina unei
familii si un rand dintr-un tabel de coduri fara sa descarce tabelul (880 KB la S120), iar lista „Recent” a cititorului se tine pe server, deci
e aceeasi pe telefon si pe desktop. APK-ul instalat nu se schimba: rutele sunt noi, cele vechi raman cum erau.

## Decizii

1. **`GET /api/vault/home|family|code`** (blueprints/vault.py). Tot ce se deriva din oglinda (proiecte, familii, tabelele parsate pe familie, corpul
   notelor din `wiki/job/` pentru mentiuni, „nou in vault”) sta in memorie, cheiat pe commit-ul HEAD, ca `_arbore`; un HEAD nou il goleste.
   `/code`: cu cache cald ~8 ms (date reale, in proces). Dispozitivul trece prin acelasi filtru ca `/api/vault/tree` pe fiecare cale intoarsa.
2. **Parametrii ABB cu zero in fata.** Tabelele generate au pierdut zerourile (`1.7` pentru 01.07 in ACS880, `1.07` in ACS580), deci un cod `grup.index`
   se potriveste si pe formele cu zero in fata: `01.07` gaseste `1.7`.
3. **„Nou in vault” si istoricul oglinzii.** Oglinda de pe server se aducea cu `fetch --depth 1`, deci git-ul ei nu avea istoric. Acum cele trei
   fetch-uri din `obsidian.py` trec prin `_fetch_vault`: `--shallow-since=<acum - 45 de zile>` (`VAULT_HISTORY_DAYS`), iar daca pica (niciun comit in
   fereastra, git vechi, retea) cade pe `--depth 1`, ca inainte. O oglinda cu adancimea 1 se adanceste singura la primul fetch dupa deploy;
   clone-ul ramane `--depth 1` (nu are FETCH_HEAD, deci primul acces face fetch-ul care il adanceste). Comitul de la granita (fara parinte) se
   sare in `_schimbari`; daca nu ramane niciun comit folosibil, `changes: []` si `changes_available: false`.
4. **„Recent” in `app_settings`**, cheia `vault_recent` (JSON, cel mult 20 de intrari): fara schema noua si fara migrare. `PUT` uneste (aceeasi cale: ramane
   `at` mai nou), in tranzactie `BEGIN IMMEDIATE`; aceeasi cerere de doua ori da aceeasi stare. Cheia intra in `/api/backup` (nu e `push_*`) si se
   restaureaza cu el.
5. **Dispozitivul scrie sub `/api/vault/`, o singura data.** Tot prefixul era doar-citire; telefonul trebuie sa-si poata trimite lista Recent, deci
   `utils.DEVICE_TOKEN_WRITE_EXCEPTIONS = ('/api/vault/recent',)` (potrivire exacta, doar `PUT`; `DEVICE_TOKEN_DENIED` bate si exceptia). Orice alta
   scriere sub `/api/vault/` ramane refuzata.
6. **Numele familiei** vine din `references/data/familii.json` din oglinda (`{"<slug>": "<nume>"}`), citit o data pe HEAD; lipsa, JSON stricat sau
   valoare nevalida (nu text, gol, peste 80 de caractere) = `null`. Fisierul e in minimul de excluderi (`obsidian.FAMILII_FILE`): serverul il citeste,
   dispozitivul nu.
7. **`stale` pe tabelele generate.** `edition` taie explicatia de dupa ` — `, iar in ea sta „Tabelul nu se mai intretine” (baza e inghetata din mai 2026).
   Ca Torqa sa poata avertiza, `tables.<tabel>.stale` (`/api/vault/family`) si `rows[].stale` (`/api/vault/code`, mostenit de la tabelul randului) sunt
   true cand antetul (liniile dinaintea primului rand `|`) contine fraza, fara sa conteze diacriticele, majusculele, marcajul markdown sau ruperea pe doua
   randuri; parsat o data pe HEAD, odata cu `edition`. La 2026-12-07 pe vault-ul real: 14 tabele `true`, 2 `false` (ACS880, compilate din ledger).
