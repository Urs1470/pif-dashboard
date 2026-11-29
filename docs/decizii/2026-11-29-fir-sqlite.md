# 2026-11-29 Firul asistentului trece din `fir.jsonl` in tabela `asistent_fir` (schema v49)

Etapa 4, punctul 1 din planul Torq (`Knowledge/references/decizii/2026-11-29-torq-asistent-central.md`). Pana acum fiecare
scriere in fir (un mesaj nou, un `PUT live`, o schimbare de stare) lua blocarea de fisier, citea tot `fir.jsonl`, rescria
toate cele pana la 500 de randuri si il inlocuia atomic; fiecare citire de `GET /api/asistent` parsa fisierul intreg, iar fluxul
SSE recalcula la fiecare tact (0,5 s) o amprenta pe tot firul. Costul crestea cu lungimea firului si cu numarul de scriitori.

- **Ce face.** Tabela `asistent_fir` (`database.py` `SQL_ASISTENT_FIR`): `pos` (ordinea firului), `id` unic, `ts`, `cine`, `tip`,
  `stare`, `conversatie`, `n`, `deschisa`, `rev`, `rand` (mesajul ca JSON, fara `rev`). Indexuri pe `rev`, `ts`, `(cine, stare)`
  si pe `(conversatie, n)`. O scriere e `INSERT`/`UPDATE` pe randul atins, in `BEGIN IMMEDIATE`; plafonul de 500, stampilarea
  `rev` si maturarea fisierelor de detalii se fac in aceeasi tranzactie, la inchidere (`blueprints/asistent_fir.py` `scrie`).
  Citirile sunt pe indexuri; SSE intreaba doar `MAX(rev)` la fiecare tact si reciteste fereastra la schimbare (sau la 10 s).
- **Contractul HTTP e neschimbat**: `rev` (strict crescator, ms + contor), `fir_rev`, `?dupa=`, ETag/304, evenimentele SSE, carduri,
  live, Stop, atasamente, voce, cele 30 de mesaje pe ora, fereastra de 500 de randuri (si cele 100 din raspuns). Dovada: 186 de
  perechi cerere/raspuns identice intre `master` si codul nou (id-uri si ceas fixate), si hartile de rute identice.
- **Migrare la pornire** (`asistent.py` `importa_fir_vechi`, apelata din `app.py` dupa `init_db()`): daca `uploads/asistent/fir.jsonl`
  exista si tabela e goala, il importa intr-o tranzactie care reverifica tabela (doi workeri pornesc deodata), apoi il redenumeste
  `fir.jsonl.bak` (sau `.bak.<UTC>` daca exista deja). Liniile ilizibile merg in `fir.jsonl.corupt`, duplicatele se sar. Cu tabela
  plina lasa fisierul pe loc si logheaza. Idempotenta: a doua pornire nu mai gaseste fisierul.
- **Fara flock pentru fir.** `_blocat()` ramane pentru registru, actiuni, push, prezenta, atasamente si live; firul nu il mai
  foloseste. Sigur sub gunicorn gthread 2x16: tranzactii scurte, timeout de 5 s la blocare.
- **Calea de intoarcere**: `scripts/fir_jsonl.py export --out <fisier>` scrie tabela in formatul vechi (cu `rev` si `_h`),
  atomic, cu drepturi 600, fara sa suprascrie fara `--forta`; `status` arata numarul de mesaje si `rev` maxim.

## Masuratori

Fir sintetic de 500 de randuri (100 in raspunsul complet), gunicorn gthread 2x16 pe loopback,
aceeasi masina, cod vechi (`master`) contra cod nou; mediana / p95 in ms (`scratchpad` local, nu in repo).

| operatie | inainte | dupa |
|---|---|---|
| `GET /api/asistent` (complet, 149 KB) | 4,74 / 6,28 | 2,86 / 3,14 |
| `GET /api/asistent?dupa=<rev curent>` | 3,63 / 4,90 | 1,12 / 1,37 |
| `GET /api/asistent?dupa=<rev - 5 randuri>` | 3,59 / 5,05 | 1,22 / 1,45 |
| `GET` cu `If-None-Match` (304) | 4,24 / 5,60 | 2,39 / 2,50 |
| `GET /api/asistent/fir/noi` | 3,58 / 4,87 | 0,99 / 1,37 |
| `POST /api/asistent/fir` (asistent) | 7,04 / 9,11 | 1,37 / 1,53 |
| `PUT .../live` | 3,02 / 3,20 | 1,21 / 1,36 |
| `PUT .../fir/<id>` (mesaj `lucreaza`) | 5,93 / 6,26 | 1,09 / 1,31 |
| 8 scriitori simultani, 200 cereri (doua rulari) | 141 si 173 cereri/s; mediana 45,1 si 37,4, p95 81,6 si 81,4, max 93 si 100 | 551 si 464 cereri/s; mediana 4,1 si 4,8, p95 55,2 si 55,4, max 214 si 331 |
| CPU cu 8 fluxuri SSE inactive, ms pe flux pe minut (rezolutia ceasului: 10 ms) | 22,5 (20 s) si 22,5 (60 s) | 7,5 (20 s) si 13,7 (60 s) |

Sub scriitori concurenti, p95 scade (81 -> 55 ms), dar maximul urca (93-100 -> 214-331 ms), fiindca `BEGIN IMMEDIATE` asteapta cu retragere
in loc sa se aseze la coada pe un flock; mediana scade de zece ori si debitul creste de 2,7 ori (464 contra 173) pana la 4 ori (551 contra 141). Pentru un singur utilizator nu conteaza.

## Alegeri si limite

- **Plafonul de 500 ramane stergere fizica** (ca inainte; cad intai mesajele terminate, raman `nou`/`preluat`, intrebarile fara
  raspuns, `pastreaza` si ultimul rand). Varianta "istoric pastrat + fereastra" nu s-a ales: ar schimba ce vede restul sistemului.
- **`actiuni.jsonl` nu s-a mutat**: nu face parte din acelasi tipar (nu are `rev`, fereastra sau SSE pe el); ramane pentru faza 2.
- **`synchronous=NORMAL`** (setarea bazei, nu a firului): la caderea curentului ultimele tranzactii se pot pierde, baza nu se strica.
  Inainte, `os.replace` dupa `fsync` tinea ultima scriere.
- **db-upload inlocuieste firul** cu cel din baza incarcata (firul e in baza); `db-dump` si backup-urile bazei il contin acum.
  `/api/backup` JSON nu include tabela (nu e in `TABELE_BACKUP`), iar restore nu o atinge.
- **Citire cu eroare = 500**, nu un fir gol (ca sa nu para ca firul a disparut).
- Daca importul esueaza la pornire (se logheaza, serverul porneste) si apoi se scrie in tabela, tabela nu mai e goala si fisierul
  nu se mai importa singur: se rezolva manual (vezi mai jos).

## Migrare si rollback pe server (de facut la deploy)

1. Opreste serviciul. Copie `pif_dashboard.db*` (cu `-wal` si `-shm`) si `uploads/asistent/fir.jsonl` intr-un loc din afara `uploads/`.
2. Deploy; serviciul porneste, migreaza la v49 si importa firul. Verifica: `uploads/asistent/fir.jsonl.bak` exista,
   `python scripts/fir_jsonl.py status` arata numarul de mesaje asteptat, `GET /api/asistent` intoarce firul.
3. Rollback: opreste serviciul, `python scripts/fir_jsonl.py export --out uploads/asistent/fir.jsonl` (pastreaza mesajele scrise dupa
   deploy), revino la commitul vechi (`git revert` sau reset), porneste. Codul vechi accepta o baza cu `schema_version=49`
   (doar o ignora) si citeste firul din fisier; tabela ramane nefolosita. Verificat local: o baza creata de codul nou, deschisa de cel
   vechi, porneste si serveste firul din `fir.jsonl`.
4. Daca importul n-a mers si tabela a prins mesaje noi: opreste, restaureaza `fir.jsonl.bak` ca `fir.jsonl`, goleste tabela
   (`DELETE FROM asistent_fir`), porneste (importa din nou).

Probe: `teste/test_asistent_fir.py` (26: concurenta pe fire si procese, indexuri prin `EXPLAIN QUERY PLAN`, import, export, script),
`teste/test_migrari.py` `MigrareaV49`, `teste/test_asistent.py` (adaptat). Suita: 1401 -> 1434 de teste, `verifica --rapid` curat (22 s).

## De verificat dupa deploy (nerulat: nu s-a apelat serverul de productie)

1. Pasul 2 de mai sus, apoi un mesaj de la telefon si raspunsul asistentului: apar in fir, `rev` creste.
2. Fluxul SSE prin tunel: `event: conectat` imediat, `: ping` la 15 s, o scriere noua apare ca eveniment in cel mult ~1 s.
3. `journalctl` fara `database is locked` sau `Asistent: scrierea firului a esuat` dupa cateva ore de folosire.
4. Dimensiunea `pif_dashboard.db-wal` nu creste fara oprire (checkpoint-ul automat al SQLite).
