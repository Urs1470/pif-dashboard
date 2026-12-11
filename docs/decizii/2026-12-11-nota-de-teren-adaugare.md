# 2026-12-11 — Nota de teren din telefon: `POST /api/vault/nota-teren`

**Ce se schimba pentru Ion.** „Field note” din Torqa poate salva de pe telefon. Pana acum nu putea: tokenul de dispozitiv nu scrie note (`PUT /api/vault/note` da 401, iar
`editable` e false), deci telefonul arata „This device can read the vault but not write to it.” (reprodus pe geamanul vivo). Un telefon pierdut tot nu rescrie note: dispozitivul
primeste o singura scriere noua sub `/api/vault/`, una care doar adauga o linie in `notes.md` al unui proiect.

**Decizia (a lui Ion, 2026-12-11).** Se pastreaza „un telefon pierdut nu rescrie note” (decizia din `2026-12-07-chip-vault-editare-nota-reguli.md`, pct. 2) si se adauga exact o
scriere: adaugarea. Alternativa respinsa: sa poata `PUT /api/vault/note` si dispozitivul. Ar fi dat telefonului dreptul sa rescrie orice nota din `wiki/`, `notes/`, `inbox/`.

## Contractul

`POST /api/vault/nota-teren`, corp `{path, text, day, time}` (exact aceste chei).

- `path`: exact `wiki/job/projects/<client>/<slug>/notes.md`, validat cu functiile cititorului (`_normalizeaza`, realpath in oglinda, `motiv_needitabila`); trebuie sa existe si sa fie
  urmarit de git (notele noi nu se creeaza: 404). Alta cale, `.`/`..`: 400 `cale_invalida`; componenta ascunsa: 403; legatura simbolica sau nota generata: 403 `nu_se_salveaza`;
  dispozitivul pe o cale din lista de excluderi: 403 `exclus` (inaintea lui 404, ca la citire).
- `text`: 1-4000 de caractere dupa taiere (taierea si `\s` ca in JavaScript), fara NUL; sfarsiturile de linie devin un spatiu. `day`: `DD.MM.YYYY`, ziua locala a dispozitivului, o data din
  calendar. `time`: `HH:MM`.
- Inserarea e `pifVaultFieldNoteInsert` din Torqa, portata in `blueprints/vault_nota_teren.py`: `**HH:MM** text` sub antetul zilei (`## [DD.MM.YYYY]`, `## DD.MM.YYYY`,
  `## YYYY-MM-DD ...`), dupa ce e deja sub el si inainte de primul sub-antet, ziua urmatoare sau un titlu nou; antete in garduri de cod ignorate; ziua fara antet primeste unul la sfarsit;
  sfarsitul de linie al notei se pastreaza. Dovada de egalitate (inserarea; `exista` e peste ea): cazurile din spec-ul Torqa sunt repetate in `teste/test_vault_nota_teren.py`, iar 4000 de cazuri generate (note cu CRLF,
  garduri, antete in toate formele, spatii Unicode) au dat zero diferente fata de functia TS rulata in node (proba nu e in repo).
- Serverul citeste fisierul **sub acelasi lacat ca `PUT /api/vault/note`**, insereaza si salveaza pe aceeasi cale (`_salveaza_nota`: fetch, reset, scriere, `add`, commit ca „PIF Dashboard”,
  push, verificarea HEAD), cu mesajul **„Field note in <slug>”**. Fara `base`: o adaugare nu poate da 409, iar dupa un push respins se reia peste fisierul reimprospatat.
- Raspunsuri: **201 `{path, rev}`** (`+ exista: true` la o retrimitere, vezi mai jos); 400 `{error, code}` (corp, camp, cale; coduri: `corp_invalid`, `camp_necunoscut`, `camp_invalid`, `nul`, `text_invalid`, `text_gol`, `text_lung`,
  `zi_invalida`, `ora_invalida`, `cale_invalida`); 403 `exclus` / `nu_se_salveaza` / `cale_refuzata`; 404 `nu_exista`; 413 (corp peste 64 KiB, sau nota ar trece de 1 MiB); **429
  `prea_multe`** peste 60 pe ora pe identitate, cu `Retry-After: 3600`; 503 la git, lacat sau disc, cu oglinda curata si nimic scris (ca la PUT).
- Identitati: sesiune (cu CSRF), token de masina si token de dispozitiv, prin mecanismul existent: `utils.DEVICE_TOKEN_WRITE_EXCEPTIONS` e acum un dict cale -> singura metoda de scriere
  permisa (`/api/vault/recent`: PUT, `/api/vault/nota-teren`: POST). Orice alt verb sau cale sub `/api/vault/` ramane refuzat dispozitivului.
- Semnalul pentru client: `GET /api/vault/note` primeste `nota_teren` (bool), doar pe `wiki/job/projects/<client>/<slug>/notes.md`; true cand ruta ar primi calea. Alt sistem de
  capabilitati nu s-a inventat; un 404 pe POST ajunge ca Torqa sa cada inapoi.
- Fara text in log: log-ul are metoda, ruta, statusul si codul (`_eroare`), iar la 503 prima linie a erorii git (care nu poarta textul). Un test cauta un marcaj in toate inregistrarile
  de log ale unei cereri reusite, ale uneia respinse si ale unei esuate la push.

## Limita de 60 pe ora

Se numara doar cererile care au trecut de validare si de verificarea caii (cele gresite nu consuma cosul). Un cos pe identitate (`sesiune`, `masina`, `dispozitiv`), fara IP. Se tine in
`ratelimit.LimitaIncercari` (SQLite, comun celor 2 workeri si peste redeploy), intr-un **fisier propriu**, `<PIF_DB_PATH>.ratelimit.nota-teren`: limita de login sterge din fisierul ei
intrarile mai vechi de 5 minute, deci ar fi golit fereastra de o ora. Nu e schema de aplicatie, nu are migrare, iar `*.db.*` din `.gitignore` il acopera. Fisierul nu merge: se logheaza
eroarea si se foloseste memoria workerului (cel mult 2 x 60 pe ora). Limita generala de 60 de cereri pe minut ramane.

## Compatibilitate

Aditiva: o ruta noua, o cheie noua pe un raspuns; APK-ul si Torqa instalate nu o cunosc si merg ca pana acum. Singura schimbare de cod existent: `DEVICE_TOKEN_WRITE_EXCEPTIONS` din tuple in
dict (acelasi comportament pentru `/api/vault/recent`; testul din `test_vault_scriere.py` il citeste in forma noua), `_nota_raspuns(..., extra=None)` si `_salveaza_nota(..., anexeaza=None,
mesaj=None)` (doar cai in plus; `PUT /api/vault/note` ruleaza aceleasi instructiuni).

## Idempotenta si riscuri

- **Retrimiterea nu dubleaza linia (adaugat tot pe 2026-12-11, la cererea coordonatorului).** Clientul retrimite mereu dupa un raspuns pierdut, deci serverul cauta linia exacta
  `**HH:MM** text` (textul adus pe un rand) in sectiunea zilei, de la primul antet al zilei pana la primul antet de nivel 1-3, in afara gardurilor de cod. Daca e acolo: **201
  `{path, rev, exista: true}`**, cu `rev`-ul fisierului de acum, fara commit si fara push (verificarea se face sub lacat, dupa fetch, deci prinde si cazul in care linia a ajuns in
  remote, iar oglinda n-o stia). Cheia `exista` apare doar atunci. Acelasi text la alt minut sau in alta zi se adauga. **Diferenta fata de `pifVaultFieldNoteInsert` din Torqa:** functia
  TS adauga mereu; serverul o precede cu `exista` (`blueprints/vault_nota_teren.py`), deci ruta si functia TS nu mai dau acelasi rezultat cand linia exista deja. Pretul: doua note
  identice scrise intentionat in acelasi minut ajung ca una singura.
- Un telefon pierdut poate adauga pana la 60 de linii pe ora in `notes.md` ale proiectelor care nu-s excluse. Nu poate sterge sau rescrie nimic; ce a adaugat se vede in git si se
  intoarce cu un `git revert`.
- Lungimea textului se numara in caractere (puncte de cod), nu in unitati UTF-16 ca in JS: un emoji conta 2 in Torqa si 1 aici, deci serverul nu refuza ce clientul accepta.

## Rollback

Ruta se scoate cu o intoarcere a commitului; `DEVICE_TOKEN_WRITE_EXCEPTIONS` revine la `/api/vault/recent`. Nu exista date de migrat: liniile scrise stau in `notes.md`, in git.
