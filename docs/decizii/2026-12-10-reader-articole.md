# 2026-12-10 — Cititorul de articole din News (schema v52, `/api/stiri/articole*`)

Ce a decis Ion (2026-12-10): News din Torqa devine un cititor de articole in stilul Inoreader, pe motorul A, „al nostru, peste ce exista”. Un sablon de stiri
(`sabloane_stiri`, tip `sablon`, v51) este un FEED; rulantul din Knowledge (`tools/stiri_zilnic.py`) isi pune itemii adunati pe server ca ARTICOLE, iar starea de
citire, „Read later”, evidentierile cu nota si rezumatul lui Torq pentru fiecare articol stau tot pe server, ca sa fie aceleasi pe telefon si pe desktop. Cererile
(`tip: cerere`) raman cum erau. Designul (Figma, aprobat): I1 desktop, I2-a lista pe telefon, I2-b foaia cu feed-uri, articolul pe telefon S1-c. Schimbarea de schema
(doua tabele noi) e aprobata odata cu alegerea motorului; contractul pe care il implementeaza serverul, rulantul si Torqa a fost scris o data si impartit.

## Ce s-a decis

1. **Tabela `stiri_articole`**: un rand pe articol. `id` = `a_` + primele 16 cifre hex din sha1(`sablon` + `\n` + `url`), deci acelasi URL din acelasi sablon da mereu acelasi id;
   UNIQUE(`sablon`, `url`). Coloane: `sablon` (fara cheie straina: articolele salvate sau evidentiate raman dupa stergerea sablonului), `grup` (sectiunea din sursa, sau `r/<sub>`),
   `sursa`, `tip_sursa` (`rss`|`reddit`|`site`), `url` (http(s), <= 600), `titlu` (<= 300), `extras` (<= 400), `continut` (text simplu, paragrafe separate prin linie goala,
   <= 20000), `autor`, `publicat`, `adus` (prima data cand l-a vazut serverul), `scor`, `comentarii` (doar Reddit), `citit`, `salvat` (momente ISO UTC cu `Z`, null = nu),
   `rezumat` (<= 2000), `rezumat_la`, `rezumat_mesaj` (id-ul mesajului din fir care a cerut rezumatul). Indexuri: (`sablon`, `citit`), `COALESCE(publicat, adus) DESC, id DESC`,
   (`salvat`) si (`rezumat_mesaj`).
2. **Tabela `stiri_evidentieri`**: un rand pe pasaj marcat. `id` = `e_` + 12 hex; `articol` cu cheie straina `ON DELETE CASCADE`; `text` exact (1-2000), `inainte`/`dupa`
   (pana la 40 de caractere de context, ca pasajul sa se regaseasca), `nota` (<= 2000, null = doar marcaj), `creat`, `modificat`.
3. **Migrarea v51 -> v52 e aditiva si idempotenta** (`database.migrate_v51_to_v52`, `asigura_stiri_articole`): `CREATE TABLE/INDEX IF NOT EXISTS`, fara sa atinga vreo alta tabela
   si fara sa sadeasca vreun rand. Aceeasi functie ruleaza la `init_db` si in self-heal la FIECARE pornire (un db-upload de dinainte de v52 lasa structurile lipsa). Rollback: un
   server mai vechi ignora tabelele; o baza v52 pe cod v51 functioneaza. Dovada: `teste/test_migrari.py`, clasa `MigrareaV52` (urcare de la v51 cu datele celorlalte tabele
   neatinse, a doua rulare fara nicio schimbare, self-heal cu versiunea 52 si tabelele lipsa, schema identica dupa a doua pornire).
4. **Retentie**: la fiecare `POST /api/stiri/articole` pleaca articolele cu `adus` mai vechi de 30 de zile care nu sunt salvate si n-au evidentieri (citit nu le tine). Stergerea unui
   sablon (`DELETE /api/stiri/sabloane/<id>`) sterge, in aceeasi tranzactie, articolele lui, in afara de cele salvate sau evidentiate.
5. **Backup**: tabelele noi NU intra in `TABELE_BACKUP` (nu s-a atins `blueprints/admin.py`, ruta de backup/restore fiind pe lista de oprire). Un restore nu le goleste si nu le
   umple; un db-upload le inlocuieste odata cu baza. Pierderea lor costa starea de citire, Read later si evidentierile; articolele se readuc de rulant. De decis separat daca intra in backup.
6. **Preluarea de la masina**: `POST /api/stiri/articole` e DOAR a masinii/sesiunii (tokenul de dispozitiv primeste 403, ca la `PUT .../rulare`). Upsert dupa (`sablon`, `url`):
   unul nou intra cu `adus` = acum; unul existent isi primeste `titlu`, `extras`, `scor`, `comentarii`, iar `continut` doar daca cel nou e mai lung; citit, salvat, rezumat si
   evidentierile nu se ating niciodata. Pana la 300 de articole pe cerere. Un articol nevalid se sare si se numara la `ignorate` (nu strica cererea); textele peste limita se taie,
   ca o postare lunga sa nu piarda articolul.
7. **Rezumatul lui Torq**: `POST /api/stiri/articole/<id>/rezuma` scrie in firul asistentului, prin aceeasi magazie ca `POST /api/asistent/fir` (aceeasi limita de 30 de mesaje pe ora),
   un mesaj al lui Ion cu `loc: stiri`, text „Rezumă articolul: <titlu>” si `ref` `{tip: stiri-articol, id, titlu}`, si pune id-ul lui in `rezumat_mesaj`, in aceeasi tranzactie. Conducatorul il
   preia ca pe orice mesaj `nou`. Cand raspunsul `raspuns` al asistentului (cu `raspuns_la` = acel mesaj) intra in fir, serverul copiaza textul lui, fara linia finala `SUGESTII:`, in `rezumat` si
   pune `rezumat_la`, tot in tranzactia scrierii raspunsului (`blueprints/stiri_rezumat.py`). Primul raspuns castiga. Un rezumat existent da 409; `?din_nou=1` il goleste si cere altul.
   Cat o cerere asteapta (sub 3 minute) un nou apel intoarce acelasi `mesaj_id`.
8. **Firul asistentului** (`/api/asistent` v1.23): `LOCURI` primeste `stiri` (plafon 300, ca celelalte locuri non-chat; un raspuns mosteneste locul parintelui, deci rezumatul ramane in afara
   chatului) si `TIPURI_REF` primeste `stiri-articol` (`id` = id-ul articolului, `titlu`, `citat` optional <= 1000, doar la acest tip). „Ask Torq” dintr-un articol e un mesaj obisnuit,
   `loc: chat`, cu acelasi `ref`.

## API (toate cu `login_required`; tokenul de dispozitiv al Torqa le poate folosi pe toate in afara de `POST /api/stiri/articole`)

- `POST /api/stiri/articole` — masina/sesiune; `{sablon, articole: [...]}` -> `{adaugate, actualizate, ignorate}`; 404 sablon necunoscut.
- `GET /api/stiri/articole?sablon=&vedere=necitite|toate|salvate|evidentiate&inainte=&limita=1..100` -> `{articole, urmator, numar: {necitite, salvate, evidentiate, pe_sablon}}`;
  cursor opac (base64 al perechii cheie de ordine + id), `numar` pe tot depozitul.
- `GET /api/stiri/articole/<id>` — articolul cu `continut`, `rezumat`, `rezumat_la`, `rezumat_cerut`, `evidentieri`.
- `PATCH /api/stiri/articole/<id>` `{citit?, salvat?}`; `POST /api/stiri/articole/citite` `{sablon?, pana_la}` -> `{marcate}`.
- `POST /api/stiri/articole/<id>/evidentieri` (201), `PATCH /api/stiri/evidentieri/<id>` `{nota}`, `DELETE /api/stiri/evidentieri/<id>` (204).
- `POST /api/stiri/articole/<id>/rezuma` (`?din_nou=1`) -> 202 `{mesaj_id}`.
- Contractul pe campuri si coduri: `SCHEMA_REFERENCE.md`, sectiunea „Articolele din News”.

## Compatibilitate cu APK-ul instalat

Aditiva: rute noi, doua tabele noi, o valoare noua de `loc` si un tip nou de `ref`. Niciun camp, ruta sau status existent nu se schimba. Un Torqa vechi nu apeleaza rutele noi;
singurul efect posibil e ca un mesaj cu `loc: stiri` (cererea de rezumat) sa apara in `GET /api/asistent` fara `?loc=`, ca orice mesaj al unui loc pe care clientul nu-l cunoaste.
Testele existente schimbate sunt cele care enumera `ref_tipuri` (acum cu `stiri-articol` la coada) si `LOCURI`/`PLAFOANE` (acum cu `stiri`).

## Repetari si erori

- `POST /api/stiri/articole` repetat: doar `actualizate`, nimic nu se dubleaza si nu se atinge starea lui Ion. `PATCH` cu aceeasi valoare: momentul ramane cel dintai. `citite` repetat: `marcate: 0`.
- Evidentiere cu acelasi text si acelasi context: se intoarce cea existenta (200). `DELETE` evidentiere a doua oara: 404. `rezuma` cat cererea asteapta: acelasi `mesaj_id`.
- Validare: 400 cu `{"error": text}` si nimic scris; campuri necunoscute refuzate; baza blocata peste cele 5 s ale sqlite: 503. Fiecare cerere esuata lasa un rand in log (ruta,
  status, motiv), fara corpul cererii.

## Masurat

20000 de articole in baza (script de unica folosinta, 2026-12-10): prima pagina din lista necititelor 0,06 ms, pe un sablon 0,87 ms (cu sortare pe necititele lui), cele patru numere din `numar` 0,42 ms.
`EXPLAIN QUERY PLAN` pe pagina cu cursor: `idx_stiri_articole_data`, fara sortare temporara (`test_planul_interogarii_foloseste_indexurile`).

## Neacoperit

- Backup-ul nu include tabelele noi (punctul 5). Cele doua parti din Knowledge (rulantul si conducatorul) si Torqa sunt lucrari separate pe acelasi contract.
