# 2026-12-10 — Sabloane de stiri pe server (schema v51, `/api/stiri/*`)

Ce a cerut Ion (2026-12-10, redesignul paginii News din Torqa, Figma „Torqa (Copy)”, pagina „News · sabloane si Torq · propunere 2026-12-10”): sabloane de stiri pe care le
editeaza el din Torqa (ce vrea sa afle, de unde, in ce sectiuni, pe ce fereastra de timp, cand), in locul briefului zilnic unic; Reddit citit prin browserul comun al
serverului, cu contul lui; iar cererile pe care i le da lui Torq in chat si care cer strans din surse („ce s-a scris despre X”) sa se intoarca tot in News, la „Requests”.
Fara compozitor mereu vizibil in pagina News (Ion: „chatul ala care sta tot timpul nu-mi place”); chatul ramane cel din antet, cu un chip „News”.
Planul, inclusiv ca sabloanele stau pe server, l-a aprobat Ion; asta inseamna o tabela NOUA si schema v51 (singura schimbare de schema din lucrare).

## Ce s-a decis

1. **Tabela `sabloane_stiri`** (numele `sabloane` e al sabloanelor de lucrare, v44): un rand pe sablon sau cerere. Coloane: `id` (ales de client, `[a-z0-9_-]{1,40}`), `tip`
   (`sablon`|`cerere`), `nume` (1-80), `cerinta` (text liber, pana la 4000), `surse` (JSON, pana la 40 de `{tip: rss|reddit|site, valoare}`), `sectiuni` (JSON, pana la 12 de
   `{titlu, max}`), `fereastra_ore` (1-720; Torqa ofera 24, 168, 720), `program` (JSON: `manual`, `zilnic` cu `ora`, `saptamanal` cu `ora` si `zi` 1-7; ora Europe/Chisinau),
   `sistem`, `ordine`, `context` (de unde a fost ceruta o cerere), `cerut_la`, `rulare` (starea ultimei rulari) si `creat`/`modificat` (ISO UTC). JSON-urile sunt TEXT validat de
   ruta, ca la `sabloane`; baza nu le verifica.
2. **Migrarea v50 -> v51 e aditiva si idempotenta**: `CREATE TABLE IF NOT EXISTS` si `INSERT OR IGNORE`, fara sa atinga vreo alta tabela (`database.migrate_v50_to_v51`,
   `asigura_sabloane_stiri`). Aceeasi functie ruleaza la `init_db`, in self-heal la FIECARE pornire (un db-upload de dinainte de v51 sau un restore lasa tabela fara sablonul
   sistem) si dupa un restore. Un rand existent (cu cerinta sau programul schimbate de Ion) nu se atinge. Rollback: tabela noua nu e citita de nimic mai vechi, deci un
   server mai vechi o ignora; o baza v51 pe cod v50 functioneaza.
3. **Sablonul sistem `stirile-zilei`** (sadit: tip `sablon`, nume „Știrile zilei”, `sistem` 1, fereastra 24 h, program zilnic 06:00, cerinta goala, ordine 0) e brieful de pana
   acum. Nu se sterge (409), tipul nu i se schimba (400), iar `PUT` ii ignora `surse` si `sectiuni`: ele vin din nota `Sistem_Stiri.md` din vault. Cerinta, fereastra, programul,
   numele si ordinea se pot edita; la ele, rulantul adauga cerinta ca cerinta suplimentara a lui Ion.
4. **Rutele** (`blueprints/stiri.py`, toate cu `login_required`; tokenul de dispozitiv al Torqa le poate folosi pe toate in afara de `PUT .../rulare`):
   `GET|POST /api/stiri/sabloane`, `PUT|DELETE /api/stiri/sabloane/<id>`, `POST /api/stiri/sabloane/<id>/ruleaza`, `PUT /api/stiri/sabloane/<id>/rulare` (doar masina; dispozitivul
   primeste 403, ca rutele de scriere ale asistentului), `GET /api/stiri/rezultate`. Contractul pe rute si coduri: `SCHEMA_REFERENCE.md`, sectiunea „Sabloane de stiri”.
5. **„Ruleaza acum”** nu porneste nimic pe server: scrie `cerut_la` = acum si `rulare` = `asteapta`. Rulantul din Knowledge (`tools/stiri_zilnic.py programate`, la 5 minute,
   si `stiri_cerere` al lui Torq) vede cererea, o preia (`PUT .../rulare` cu `lucreaza`), posteaza rezultatul in firul asistentului si scrie `gata` (cu `mesaj_id`) sau `esuat`
   (cu `eroare`). Serverul nu ruleaza niciun LLM. O rulare `lucreaza` de sub 45 de minute refuza un nou `ruleaza` (409); una mai veche se socoteste abandonata.
6. **Rezultatele nu au tabela proprie**: sunt mesajele `rezultat` ale asistentului din `asistent_fir`, cu `ref` `{tip: stiri, id: <sablon>, titlu}`. `GET /api/stiri/rezultate`
   le filtreaza si adauga, pentru istoricul de dinainte de v51 (fara `ref`), mesajele al caror titlu incepe cu „Știrile zilei, ” (sablonul `stirile-zilei`); cele cu titlul „(probă)”
   nu intra. Detaliile (Markdown) raman la `GET /api/asistent/fir/<id>/detalii`; ruta da doar `has_detalii`.
7. **`ref.tip: stiri` in firul asistentului** (`/api/asistent` v1.22): chipul „News” din chat. `id` = id-ul sablonului sau `cereri`, `titlu` obligatoriu (<= 140); acelasi corp ca la
   celelalte tipuri, pe mesajul lui Ion (dispozitiv sau masina) si pe cel al asistentului. `ref_tipuri` il anunta; un Torqa vechi nu trimite tipul.
8. **Backup**: `sabloane_stiri` intra in `TABELE_BACKUP` (ordine: dupa `stari_proiect`, nu are chei straine) si in `VALID_TABLES`. Dupa un restore `stirile-zilei` se pune la loc
   (un backup de dinainte de v51 nu-l are); la avertismentul „tabela lipseste din backup” sablonul sistem nu se numara ca rand pierdut.

## Compatibilitate cu APK-ul instalat

Aditiva: rute noi, un tip nou de `ref`, o tabela noua. Niciun camp, ruta sau status existent nu se schimba; APK-ul instalat nu apeleaza rutele noi. Singurele teste existente
schimbate sunt cele care enumera `ref_tipuri` (acum cu `stiri` la coada).

## Repetari si erori

- `POST` cu acelasi id a doua oara: 409 cu id-ul in corp, nicio schimbare (Torqa creeaza offline si retrimite; clientul trece pe `PUT`). Cursa dintre doua POST-uri cu acelasi id: tot 409.
- `PUT` cu aceleasi valori: nicio scriere (nici `modificat`). `DELETE` repetat: 404. `ruleaza` repetat cat sablonul asteapta: doar muta `cerut_la`.
- Validare: 400 cu `{"error": text}` si nimic scris; campuri necunoscute refuzate (cele doar de citire se ignora, ca Torqa sa poata retrimite obiectul intreg).
  Baza blocata peste cele 5 s ale sqlite: 503. Fiecare cerere esuata lasa un rand in log (ruta, status, motiv), fara corpul cererii.

## Abateri de la contractul de lucru (partajat cu rulantul si cu Torqa)

- `rulare.mesaj_id`: contractul spunea „int or null”, dar id-urile mesajelor din fir sunt `m_<hex>` (`POST /api/asistent/fir` intoarce un text). Serverul accepta textul `m_<6-16 cifre hex>`,
  un intreg >= 0 sau null.
- `rulare` pe `PUT .../rulare` contine exact cheile trimise plus `la` (cele netrimise lipsesc, nu sunt null); la `POST .../ruleaza` e `{stare: asteapta, la}`. Un sablon nerulat are `rulare` = `{}`.

## Neacoperit

- Serverul nu impiedica doua masini sa puna `lucreaza` in acelasi timp: rulantul citeste starea si sare peste un sablon tinut de alta masina sub 45 de minute (cursa ramasa: doua
  citiri in aceeasi secunda). O garda atomica pe server ar adauga un 409 in plus pe `PUT .../rulare`; nu s-a facut fara sa fie in contract.
