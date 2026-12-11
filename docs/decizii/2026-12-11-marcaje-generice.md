# 2026-12-11 — Marcaje generice (schema v54, `/api/marcaje/<tip>`)

**Cine a ales si de ce.** Coordonatorul sesiunii a ales tabela generica pe 2026-12-11, fiindca Ion n-a raspuns la intrebare si lucrarea astepta. Ion o poate anula: pana cand Torqa foloseste ruta
(`vault-pin`), costul intoarcerii e zero (un server mai vechi ignora tabela); dupa aceea, ce e marcat trece intr-o tabela proprie printr-o migrare de copiere.

**Problema.** Fixarile din cititorul de vault (Torqa) sunt azi pe dispozitiv: telefonul si PC-ul arata fixari diferite. Vrem aceleasi fixari pe amandoua, deci pe server. Mai vin si alte „marcaje” de acelasi fel
(`stire-later`: o stire pusa deoparte), iar fiecare ar cere altfel o tabela si trei rute.

## Ce s-a decis

1. **O tabela, `marcaje`** (v54): `(tip, cheie)` cheie primara, `la` (ISO UTC cu milisecunde si `Z`), `date` (JSON text, NULL permis); `WITHOUT ROWID`, ca `stiri_citite`. `tip` = `[a-z0-9-]{1,40}` (`vault-pin`, mai tarziu `stire-later`);
   `cheie` = 1-300 de caractere fara caractere de control, tinuta opaca (cai de vault cu `/`, `.`, `_`, majuscule, diacritice; nu se normalizeaza). `date` = obiect JSON de cel mult 2048 de octeti.
   Fara chei straine: cheia unei fixari e o cale, nu un rand dintr-o alta tabela (o nota stearsa din vault lasa un rand inofensiv, pe care Torqa il poate scoate).
2. **Ce NU se muta.** `stiri_citite`, articolele salvate (`stiri_articole.salvat`) si evidentierile raman unde sunt: au chei, triggere si rute proprii, iar Torqa deja le foloseste.
3. **Ordinea.** Fixarile sunt ordonate: `la` e ordinea (cea mai noua prima). A pune din nou un marcaj deja pus nu-i schimba `la`, deci nu sare in capul listei. `date: {"ordine": n}` e rezervat pentru o ordine manuala
   de mai tarziu (n = numar; validat deja, ca un client sa nu poata scrie altceva); **reordonarea nu s-a construit**: ruta de reordonare, sortarea dupa `ordine` si orice alt camp din `date` vin cand Ion o cere.
4. **Rute** (`blueprints/marcaje.py`, toate cu `login_required`; tokenul de dispozitiv le poate folosi pe toate, ca pe `citite`): `GET /api/marcaje/<tip>` (`{tip, marcaje: [{cheie, la, date}]}`, cele mai noi intai),
   `PUT|PATCH /api/marcaje/<tip>` `{cheie, activ?, date?}` (`{tip, cheie, activ, la}`), `POST /api/marcaje/<tip>/lot` `{chei: [1-100], activ?}` (`{tip, marcate}`). `activ` implicit `true`, ca `citita` la v53.
5. **Idempotenta.** Marcaj pus a doua oara: acelasi raspuns, acelasi `la`; scos de doua ori: 200; `date` trimis se rescrie, lipsa il pastreaza, `null` il sterge; lotul repetat da `marcate: 0`; lotul e o tranzactie
   (o cheie gresita anuleaza tot, 400).
6. **Erori.** 400 cu `{error, code}`, `code` in `tip_invalid`, `cheie_invalid`, `date_invalid`, `corp_invalid`; 503 `baza_ocupata` la o baza blocata. Forma `{error}` a restului API-ului ramane, cu un `code` in plus (aditiv).
7. **Migrarea v53 -> v54** (`database.migrate_v53_to_v54`, `asigura_marcaje`): aditiva si idempotenta (`CREATE TABLE IF NOT EXISTS`), nu atinge nicio alta tabela si nu sadeste niciun rand; ruleaza si la `init_db` si in
   self-heal la fiecare pornire (un db-upload de dinainte de v54 lasa tabela lipsa). Rollback: un server mai vechi ignora tabela (`DROP TABLE marcaje` doar daca se vrea curat). Dovada: `teste/test_migrari.py`, clasa `MigrareaV54`.
8. **Backup** (`blueprints/admin.py`, `TABELE_BACKUP`; `utils.VALID_TABLES`): `marcaje` intra. Un backup facut inainte de v54 nu o are, iar restore-ul din el o goleste, cu avertisment in `absent_tables`/`warnings` si copia bazei de
   dinainte in `safety_copy` (acelasi comportament ca la v53). Dovada: `teste/test_backup_restore.py`.

## Compatibilitate

Aditiva: rute noi, o tabela noua; APK-ul instalat nu le cunoaste si nu e atins. Nicio ruta, camp sau semnificatie de status existenta nu se schimba.

## Alternativa respinsa

O tabela pe tip (`vault_pins`, apoi `stiri_later`, ...): fiecare tip nou ar fi cerut migrare, rute, teste si intrare in backup. Cu o tabela generica, un tip nou e doar un `tip` nou in cererile Torqa (fara migrare), iar
validarea ramane in un singur loc. Pretul: serverul nu poate impune forma lui `cheie` pe tip (o impune clientul) si nu exista chei straine.
