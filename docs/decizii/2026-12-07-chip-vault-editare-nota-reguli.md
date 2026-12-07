# 2026-12-07 — Chipul de vault pe mesaj, editarea unei note, regulile „Always allowed”

Ce se schimba pentru Ion: din cititorul de vault, „Ask Torq” poate trimite nota sau pagina de manual deschisa, ca chip pe mesajul lui; o nota se
poate corecta din Torqa si ajunge in Knowledge (commit + push); pagina System poate arata regulile „Always allowed” ale lui Claude Code si le poate
opri sau porni. Totul e aditiv: APK-ul instalat nu trimite tipul nou si nu citeste campurile noi, deci merge ca pana acum.

## Decizii

1. **`ref.tip: vault` pe mesajul lui Ion** (`/api/asistent` v1.20, `blueprints/asistent.py`). `id` = calea din vault a unei note sau a unui fisier (`wiki/...`,
   `raw/...pdf`), pana la 400 de caractere (celelalte tipuri raman la 160); `pagina` (1-100000, optional, doar la `vault`: la alt tip e camp necunoscut, 400);
   `titlu` ramane obligatoriu (textul chipului). Calea trece prin `_rezolva_vault` din cititor, cu excluderile identitatii care trimite (dispozitivul nu poate
   referi ce nu poate citi; sesiunea si masina pot). Calea invalida, exclusa sau inexistenta (si vault neconfigurat) primesc ACELASI 400, ca raspunsul sa nu
   arate ce fisiere exista (aceeasi idee ca „403 inaintea lui 404” de la citire). Se pastreaza calea normalizata (`wiki//a.md` -> `wiki/a.md`) si ref-ul
   de vault se intoarce mereu cu `pagina` (null cand lipseste); celelalte tipuri nu primesc cheia. `GET /api/asistent` il anunta in `ref_tipuri`; fara capabilitate
   noua (anuntul e `ref_tipuri`).
2. **`PUT /api/vault/note`** (`blueprints/vault.py`, git din `blueprints/obsidian.py`). `GET` primeste `rev` (sha256 hex al OCTETILOR fisierului, nu al lui
   `content`) si `editable`. `PUT {path, content, base}`: sesiune (cu CSRF) sau token de masina. **Tokenul de dispozitiv nu salveaza** (decizia din
   `38c60e2d`: un telefon pierdut nu rescrie note): regula de prefix `/api/vault/` doar-citire il opreste (401), nu exista exceptie in
   `DEVICE_TOKEN_WRITE_EXCEPTIONS`, `editable` e false pentru el, iar ruta are si o plasa a doua (403). Doar un `.md` care exista si e urmarit de git, sub
   `wiki/`, `notes/` sau `inbox/`, fara legaturi simbolice si fara componente ascunse; `references/`, `tools/`, `.claude/`, `raw/`, radacina si alte tipuri
   primesc 403 cu motivul in cuvinte; nota noua primeste 404 (nu se creeaza). Un fisier care nu e UTF-8 valid, are NUL sau peste 1 MiB nu e editabil (salvarea ar
   pierde octeti).
   - **Marcajul „generat”** (cautat in cele 815 de note din `wiki/`, `notes/`, `inbox/` la 2026-12-07; marcajul prinde 70): `fault-codes.md` si `parameters.md`
     dupa nume (16 fisiere), plus nota care (a) are in frontmatter `generated: {by: process:<script>, ...}` (`process:` = unealta deterministe, vault-standard.md,
     „Actorii”; `generated: {by: claude/...}` spune doar cine a scris o nota scrisa de mana si ramane editabil), sau (b) are in primele 40 de randuri dupa frontmatter un
     rand de citat care INCEPE cu „Generat”, „Generated” sau „Fisier GENERAT” si spune pe acelasi rand „nu edita”, „nu se editeaza”, „nu-l edita” sau „do not edit”.
     Vazut in: `wiki/job/*/fault-codes.md` si `parameters.md` (antet `AUTO-GENERATED — do not edit by hand`, 14 fisiere; ACS880: `generated: {by:
     process:claims-compile}`, 2), `wiki/job/meta/evolution-backlog.md` (`**Fișier GENERAT** ... nu-l edita de mână`), `wiki/job/projects/_index.md` (`Generat de
     tools/gen-projects-index.py. Nu edita manual.`), `wiki/job/meta/harti/*.md` (52, `Generat de tools/gen-harti-index.py ...; nu se editează de mână`). Regula
     „incepe cu Generat” lasa editabila `wiki/job/siemens-sinamics-g120/field-notes.md`, care doar trimite la `parameters.md` („generat din DB, nu se editeaza manual”).
   - **Pasii**, sub un lacat de fisier (`obsidian.blocare_vault`: `flock` pe `.git/pif-dashboard-write.lock` al oglinzii, comun celor 2 workeri gunicorn, plus un
     `threading.Lock`): fetch simplu (fara `--depth`, ca oglinda sa ramana cu istoricul ei) + `reset --hard origin/main`; verificarile pe fisierul de ACUM; continut
     identic cu cel de pe disc = 200 fara comit (asa si o retrimitere dupa un raspuns pierdut, chiar cu `base` vechi); `rev` de acum != `base` = 409
     `{error: "conflict", code, rev, content}`, nimic scris; scriere, `git add`, commit „PIF Dashboard” `torqa: edit <cale>`, `push origin HEAD:main`
     (`--literal-pathspecs`: un nume cu `*` sau `[` nu e glob). Push respins (`[rejected]`) -> `reset --hard origin/main` si o singura reincercare de la capat (cu
     `base` verificat din nou); al doilea esec, orice alta eroare git, timeout sau lacat ocupat 5 s -> `reset --hard origin/main` si 503 (`git_esuat`, `timeout`,
     `push_respins`, `ocupat`, `disc`, `fara_git`): oglinda ramane curata, clientul isi pastreaza textul. Dupa push se verifica ca HEAD n-a fost mutat de un alt proces
     (`vault-sync`): altfel push-ul ar fi „reusit” fara sa fi trimis nota. Succes 200 `{path, rev, mtime, commit}`.
   - **Buget** sub 25 s: 20 s pentru lacat + toate comenzile (fiecare primeste min(timeoutul ei, ce a ramas): fetch 8 s, push 8 s, comenzile locale 4 s; lacat 5 s)
     si inca 4 s doar pentru `reset --hard`-ul de dupa un esec. Fara output git in raspuns; in log doar prima linie, trecuta prin `_scrub_secrets`.
   - **`sync_project_frontmatter` si reimprospatarea oglinzii** (`_maybe_refresh_vault`) iau acelasi lacat: fara el, un `reset --hard` din unul poate sterge
     fisierul scris sau comitul facut al celuilalt. Frontmatter-ul asteapta 40 s si renunta (best-effort, ca inainte); reimprospatarea nu asteapta (sare
     cat o scriere tine lacatul; urmatoarea cerere o reia). `vault-sync` (POST manual) ramane fara lacat; verificarea de HEAD de mai sus il acopera.
3. **System** (`/api/sistem` v1.4, `blueprints/sistem.py`). Snapshot-ul sursei `server` poate purta `reguli` (cel mult 20: `{id` slug a-z0-9- <= 40, `titlu` <= 80,
   `zona` <= 20, `activa`, `folosita` >= 0, `de_la` AAAA-LL-ZZ|null, `ultima` ISO Z|null`}`, toate obligatorii, id unic); pe alta sursa 400, ca la `backlog`;
   `GET /api/sistem` il da la nivelul de sus (`reguli`, null fara el). `automat[]` poate purta `la` (ISO Z) si `anulare` (<= 200). `POST /api/sistem/decizie` cu
   `regula:<slug>` si optiunile fixe `opreste` / `porneste`, doar pentru un slug aflat acum in `reguli` al snapshot-ului serverului (409 altfel; 400 la slug,
   optiune sau nota gresite, nota <= 400 si fara caractere de control, ca la `backlog:`); decizia merge la sursa `server`, pe `/decizii`, `/preluat`, `/consumat`,
   `/anulare`. Spre deosebire de backlog, o regula nu dispare din `reguli` cat decizia e in asteptare, dar `activa` o arata deja aplicata (`opreste` -> false, `porneste` -> true; executorii o aplica pe loc, iar snapshot-ul se schimba abia la fold, pana la 15 min); anulata sau consumata, regula se arata ca in snapshot. Chei neschimbate, snapshot-ul stocat neatins.

## Ce ramane inchis, si de ce

- Dispozitivul nu scrie note: telefonul se pierde, serverul are cheia de scriere in Knowledge.
- Nu se creeaza note, nu se sterg, nu se redenumesc pe ruta asta; nu se scrie in `references/`, `tools/`, `.claude/`, `raw/` (instructiunile si uneltele nu se
  rescriu din telefon, iar `raw/` e arhiva de manuale).
- Tabelele generate se corecteaza in sursa lor (baza, ledger), nu in nota: o salvare ar fi pierduta la urmatoarea generare.
- Fara schema, fara migrare, fara dependenta noua.

## Dupa deploy (neverificat; nimic nu a rulat pe serverul real)

- Push-ul real cu cheia de deploy nu a fost incercat. `obsidian_vault_key` a generat cheia ca **doar citire** („Add (read-only)”, `blueprints/obsidian.py`);
  `sync_project_frontmatter` impinge din 2026-07-16 (`2026-07-02-redesign-bento.md`), deci scrierea a mers cel putin atunci, dar nu s-a verificat azi. Daca cheia e
  doar citire, `PUT /api/vault/note` da 503 `git_esuat` si nota ramane neatinsa; se vede la prima salvare, in log: `vault: salvarea unei note a esuat la pasul push`.
- Lacatul se creeaza in `.git/` al oglinzii (`~/Projects/Knowledge`): utilizatorul serviciului trebuie sa poata scrie acolo (o face deja pentru `fetch`).
- Un fetch fara `--depth` pe oglinda superficiala a fost probat doar pe depozite locale (`file://`); pe GitHub prin SSH nu.
