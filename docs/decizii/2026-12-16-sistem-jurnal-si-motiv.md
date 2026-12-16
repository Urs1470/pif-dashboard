# 2026-12-16 — „Open log” și motivul pe pagina System

Ce se schimbă pentru Ion: din pagina System, un job programat poate arăta ultimele rânduri ale ultimei lui rulări („Open log”), o verificare picată poate
purta jurnalul ei, iar în History o decizie care a ieșit rău spune de ce. Totul e aditiv: APK-ul instalat nu citește câmpurile noi și merge ca până acum.

## Ce a cerut macheta și ce există în date

| element | în date | ce s-a făcut |
|---|---|---|
| „Open log” pe un job | joburile vin din snapshot-urile `/api/sistem` (`joburi[]`): timerele de utilizator ale laptopului (sursa `server`, `tools/sistem-snapshot.py` din Knowledge, `systemctl --user`), runner-ul de pe PC-job și de pe IONPC (`tools/pc-runner.py`, ieșirea ultimei rulări în `iesiri/<id>.log` pe acea mașină). Serverul nu avea jurnal. | contractul `/api/sistem` v1.5, mai jos |
| „Open log” pe o verificare picată | `veghe.picate[{nume, detaliu}]` din registrul asistentului (`tools/asistent/veghe.py`, rulează pe laptop, scrie `veghe.json`). Verificarea n-are id și nici jurnal. | `veghe.picate[].jurnal` opțional (`/api/asistent` v1.29) |
| „overdue N d” pe itemii din Backlog | **nu există termen**: un item E-NNN din ledger are `creat`, `zona`, `etichete`, `ordine`, fără dată-țintă. Doar `itemi[]` (santinele) au `restant_zile`, calculat de sursă față de un prag al lui. | nimic, fără termen nu se inventează restanță |
| motiv pe mesajele eșuate din History | decizii: `istoric[].rezultat` + `stare` (textul `consumat`, ≤ 300). Fir: `stare_detaliu` pe mesajul lui Ion cu `stare: eroare` (≤ 300, pus de asistent la `POST /api/asistent/fir/<id>/stare`, câmpul `mesaj`), pe care Torqa îl citește deja (`stateDetail`). | `istoric[].motiv`; firul rămâne cu `stare_detaliu` |

## Contractul `/api/sistem` v1.5

1. `PUT /api/sistem/sursa/<sursa>`: un job din `joburi[]` poate avea `jurnal`, listă de texte, cel mult 60 (mai multe: 400 `joburi[N].jurnal`, snapshot-ul curent
   rămâne neatins; alt tip: 400). La scriere, fiecare linie trece prin `blueprints/jurnal_linii.py`: fără coduri ANSI și caractere de control, cel mult 240 de caractere,
   liniile goale cad, iar o linie care arată a secret (`token`, `Bearer`, `password`, `secret`, `credential`, `authorization`, `api key`, `private key`, `...KEY=`, `PIN=`,
   tokenuri GitHub / `sk-` / AWS / Slack / JWT) devine `[line hidden: looks like a secret]`. Filtrul e larg pe cale, ca să nu treacă un token: o linie cu „tokens used: 5” se ascunde și ea.
   Retrimiterea aceluiași snapshot lasă același fișier (curățarea e idempotentă).
2. `GET /api/sistem`: `masini[].joburi[]` primește `are_jurnal` (bool, mereu prezent) și nu mai dă `jurnal`. Pe `server`, `are_jurnal` e adevărat și fără jurnal trimis, cât timp `journalctl`
   există pe mașina serverului; pe celelalte surse, doar când snapshot-ul are linii.
3. `GET /api/sistem/joburi/<sursa>/<id>/jurnal` (sesiune sau orice Bearer valid, tokenul de dispozitiv inclus, ca `GET /api/sistem`):
   `200 {sursa, id, nume, origine, generat, linii}` cu `origine` `journald` | `snapshot` | `lipsa`. 404 pentru o sursă fără snapshot valid sau un job care nu e în el. Fără token: 401.
   - `journald`, doar sursa `server`: `journalctl --user -u <id>.service -n 400 -o json`, ca lista de argumente (fără shell, mediu minim, timeout 5 s, id doar `[a-z0-9][a-z0-9@_.-]{0,59}` și doar dacă e în snapshot-ul stocat);
     rămân intrările ultimei rulări (același `USER_INVOCATION_ID` sau `_SYSTEMD_INVOCATION_ID` ca ultima intrare), cel mult 60, ca `AAAA-LL-ZZ HH:MM:SS text` în UTC. Rulează ca același utilizator ca timerele
     (gunicorn și timerele sunt ale lui `ion-ursu`); verificat pe laptop doar cu comenzi de citire, același argv. `journalctl` lipsă, picat sau lent: se trece la snapshot, fără 5xx.
   - `snapshot`: liniile trimise de sursă (`generat` = al snapshot-ului). `lipsa`: `linii: []`, `generat` = momentul cererii.
   - Idempotent (doar citire).
4. `istoric[].motiv`: `string | null`. `rezultat` al unei decizii terminate cu `stare` `fail` sau `warn`, pe un singur rând; `null` la `ok`, fără `stare` (consumator vechi) și la o decizie anulată.

## Contractul `/api/asistent` v1.29

`PUT /api/asistent/registru`: `veghe.picate[]` poate avea `jurnal` (listă de texte, cel mult 60, aceleași reguli de curățare; mai multe sau alt tip: 400 `veghe.picate[N].jurnal`). `GET /api/asistent`
îl dă înapoi în `veghe.picate[]` doar când s-a trimis și a rămas ceva după curățare (forma veche, fără cheie, rămâne aceeași). Verificările n-au id, deci nu există rută: jurnalul vine în rând.
Plafonul de 1 MiB al corpului rămâne: 100 de verificări picate cu 60 de linii pline (14 KB fiecare) l-ar trece și ar da 413; în practică picate sunt câteva.

## Ce trebuie trimis de pe mașini (nefăcut aici: cod din Knowledge)

- `tools/sistem-snapshot.py`, `joburi_runner` (PC-job, IONPC): `jurnal` = ultimele 60 de linii din `<runner_state_dir>/iesiri/<id>.log`, pentru joburile cu `stare` `fail` sau `warn` (sau toate). Fără el, `origine: lipsa`.
- `tools/sistem-snapshot.py`, `joburi_server`: nu trebuie nimic, serverul citește journald la cerere.
- `tools/asistent/veghe.py`: la verificările de tip `timer`, `jurnal` = `journalctl --user -u <unitate>.service -n 60`; la `docker`, `docker logs --tail 60 <container>`; `http`, `putere`, `disc`, `netdata` n-au jurnal (Torqa arată doar `detaliu`).
- Restanța la Backlog: dacă Ion vrea „overdue”, ledger-ul are nevoie de un termen pe item (schimbare în `evolve.py`, în Knowledge); apoi `restant_zile` = `max(0, azi - termen)` în `item_backlog`. Aici nu s-a atins nimic.
