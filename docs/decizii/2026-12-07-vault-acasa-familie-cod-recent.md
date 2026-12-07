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
3. **„Nou in vault” si oglinda superficiala.** Serverul aduce oglinda cu `fetch --depth 1` (`obsidian_vault_sync`, `_maybe_refresh_vault`): git-ul ei
   n-are istoric, iar comitul de la granita „adauga” tot vault-ul. Acolo `changes` iese `[]` si `changes_available: false`; pe o clona intreaga sau mai
   adanca, comitul de la granita se sare. Ca lista sa mearga pe server, oglinda trebuie adusa cu istoric (de ex. `fetch --shallow-since=40.days`):
   schimbare de operare, nefacuta aici.
4. **„Recent” in `app_settings`**, cheia `vault_recent` (JSON, cel mult 20 de intrari): fara schema noua si fara migrare. `PUT` uneste (aceeasi cale: ramane
   `at` mai nou), in tranzactie `BEGIN IMMEDIATE`; aceeasi cerere de doua ori da aceeasi stare. Cheia intra in `/api/backup` (nu e `push_*`) si se
   restaureaza cu el.
5. **Dispozitivul scrie sub `/api/vault/`, o singura data.** Tot prefixul era doar-citire; telefonul trebuie sa-si poata trimite lista Recent, deci
   `utils.DEVICE_TOKEN_WRITE_EXCEPTIONS = ('/api/vault/recent',)` (potrivire exacta, doar `PUT`; `DEVICE_TOKEN_DENIED` bate si exceptia). Orice alta
   scriere sub `/api/vault/` ramane refuzata.
