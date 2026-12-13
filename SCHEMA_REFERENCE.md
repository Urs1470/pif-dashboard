# Contract de integrare — PIF Dashboard

Pentru cine scrie ceva ce vorbeste cu API-ul din afara aplicatiei (Cowork, skill-uri
din vault, scripturi).

**Schema NU se mai scrie aici.** Sursa unica e `docs/memory/DB_MAP.md`, generat de
`scripts/gen_memory.py` prin PRAGMA pe o baza construita pe loc — deci nu poate ramane
in urma. Rutele: `docs/memory/API_MAP.md`, generat din decoratori. Ambele se
regenereaza la fiecare commit care atinge cod Python (`.githooks/pre-commit`).

Fisierul asta pastreaza doar ce nu se poate genera: regulile de scriere.

## Autentificare

| cine | cum |
|---|---|
| masina (Cowork, `pif-sync.py`, scripturi) | `Authorization: Bearer $PIF_API_TOKEN` — scutit de CSRF |
| dispozitiv (Torqa, telefon si desktop) | `Authorization: Bearer $PIF_DEVICE_TOKEN` — scutit de CSRF; refuzat (401) pe restore, backup, admin, deploy, upload de APK si cheia vault-ului (`DEVICE_TOKEN_DENIED` in `utils.py`). Vault: citeste tot ce nu e pe lista de excluderi din oglinda (`references/vault-exclude.txt`, plus minimul din cod: `tools/`, `.claude/`, `.git/`, fisierele ascunse; `403` pe ce e exclus, inainte de `404`), doar GET (`DEVICE_TOKEN_READ_ONLY`, `DEVICE_TOKEN_READ_ONLY_PREFIX` in `utils.py`), in afara de `PUT /api/vault/recent` si `POST /api/vault/nota-teren` (`DEVICE_TOKEN_WRITE_EXCEPTIONS`) |
| browser | cookie de sesiune + `X-CSRF-Token` (valoarea cookie-ului `csrf_token`) |

Rate limit: 60 cereri/minut per IP pe `/api/*`; la login, 5 incercari / 5 minute per IP. IP-ul e adresa
socketului, iar `CF-Connecting-IP` (cloudflared) se crede doar de la un proxy de incredere (`PIF_TRUSTED_PROXIES`,
implicit loopback).

**Sincronizarea Torqa:** `GET /api/sync/snapshot` da intr-o cerere proiectele, taskurile (si
cele facute, cu `viu` dupa regula din Astazi; cu `implementare_id`, `decalaj_zile` si `recurenta_baza`),
subtaskurile (si ale taskurilor globale) si taskurile globale din ambele sfere (cu `recurenta_baza`). Ce lipseste din imagine s-a sters pe server (stergerile
sunt definitive). Scrierile trec prin rutele obisnuite; bifarea unui task recurent naste
aparitia urmatoare pe server. Crearea de task, task global, subtask, proiect si perioada
(`implementari`) primeste `id` de la client; un `id` existent da **409** cu `{id}` (nu
dubleaza), un proiect sau un task parinte inexistent da 404.
`PUT /api/subtasks/<id>` primeste, pe langa `titlu` si `done`, `ordine` (intreg >= 0, altfel 400): locul
subtaskului sub parinte, pe care Torqa il trimite dupa o mutare, ca ordinea sa treaca pe celelalte dispozitive.

## Reguli de scriere

1. **Actualizarea e `PUT`, niciodata `PATCH`.** Nu exista handler PATCH.
2. **Toate scrierile JSON trec prin `get_json_or_400()`**, care normalizeaza datele
   (`utils.norm_date`): accepta ISO si formatele romanesti (`23.02.2026`, `5/3/2026`),
   respinge cu 400 orice altceva. O data pe care baza n-o poate citi nu intra.
3. **`observatii` e HTML**, nu markdown si nu text simplu (o scrie editorul din UI).
4. **Statusuri.** Proiect: `pregatire` | `finalizat`. Task: `to_do` | `done`. Cheile
   vechi (`in_lucru`, `blocat`, …) sunt mapate DOAR la citire, ca un rand nemigrat sa
   nu apara brut; nu le scrie. `POST`/`PUT /api/proiecte` primesc doar statusurile de
   proiect (cheile vechi se strang in `pregatire`), orice altceva e 400 (de la 2026-10-09).
5. **`data_finalizare` exista daca si numai daca statusul e `finalizat`.** Serverul o
   pune singur la inchidere si o STERGE la redeschidere — nu o trimite pe cont propriu
   decat cand corectezi ziua unei lucrari inchise mai tarziu.
6. **`implementari.faza` (`pregatire`|`implementare`) e independenta de `locatie`**
   (`site`|`sediu`). Sunt doua fapte, nu unul cu doua nume.
7. **`implementari.confirmata` e raspunsul „s-a facut" pentru PERIOADA.** Nu atinge
   statusul proiectului cand confirmi o deplasare.
8. **`sfera`** (`munca`|`personal`) pe `global_tasks` e opt-in la citire: implicit,
   listele intorc doar `munca`. O valoare necunoscuta da 400, nu se corecteaza tacit.
9. **Task ancorat de o perioada** (v44): `tasks.implementare_id` + `decalaj_zile` (zile calendaristice
   fata de `implementari.data_start`). Taskul are tot O SINGURA data, `data_scadenta`; ancora doar o
   recalculeaza. Cu `implementare_id` nevid si `decalaj_zile` intreg (la `POST /api/proiecte/<id>/tasks`
   sau `PUT /api/tasks/<id>`), serverul calculeaza termenul si ignora o data trimisa in paralel; perioada
   trebuie sa existe si sa fie a aceluiasi proiect, cu data de start (altfel 400). `implementare_id`
   null sau `''` desprinde taskul si lasa termenul. Un `PUT` care schimba `data_scadenta` fara cheia
   `implementare_id` desface ancora (acelasi termen retrimis nu o desface). Cand `PUT
   /api/implementari/<id>` schimba `data_start` (si noul start e o data valida), taskurile ancorate
   NEFACUTE primesc `data_start` + `decalaj_zile`, fara ajustare de weekend, cu `updated_at` nou;
   cele `done` nu se muta. Stergerea perioadei goleste ancorele. Copia unui task recurent nu mosteneste
   ancora.
10. **`recurenta`** e `''`, `zilnic`, `saptamanal` sau `lunar` (altfel 400, pe taskuri de proiect si
    globale). **`recurenta_baza`** (`scadenta`|`finalizare`, implicit `scadenta`; altfel 400): cu
    `finalizare`, aparitia urmatoare se numara de la ziua serverului la bifare, nu de la termenul vechi
    (Torqa trimite doar `status: done`). Weekendul se muta luni in ambele cazuri; copia pastreaza baza.
11. **Starea proiectului** (v44): jurnal de randuri in `stari_proiect`, doar adaugare si stergere (fara
    `PUT`). `POST /api/proiecte/<id>/stari` cu `stare` (`in_grafic`|`risc`|`blocat`|`asteptare`; „finalizat"
    e statusul proiectului, invariantul 2, nu o stare; altfel 400), `facut`, `blocaje`, `urmator`,
    `data` (lipsa sau goala = azi; o data invalida da 400), `implementare_id` optional (perioada
    proiectului, altfel 400); proiect inexistent da 404. `GET /api/proiecte/<id>/stari` (cele mai noi
    primele), `DELETE /api/stari/<id>`. `GET /api/proiecte` si `/api/proiecte/<id>` intorc si
    `stare_curenta` / `stare_data` (ultima stare; `null` fara).
12. **Sabloane de lucrare** (v44): `GET/POST /api/sabloane`, `PUT/DELETE /api/sabloane/<id>`, cu `id`
    dat de client (409 daca exista) sau generat. `nume` nevid; `continut` e un obiect
    `{"sare_weekend": bool (optional, implicit false), "taskuri": [{"titlu": text nevid,
    "descriere": text (optional), "decalaj_zile": intreg, "subtaskuri": [text] (optional, implicit [])}]}`,
    altfel 400 cu mesajul campului; cheile optionale se verifica doar cand sunt prezente. Serverul le
    scrie mereu pe `sare_weekend` si `subtaskuri` (completate cu implicitul) si il intoarce ca obiect; taskurile se creeaza prin rutele de task cu ancora.

## Import de debrief — scos

`POST /api/import/debrief` a plecat pe 2026-10-03, cu tabela `clienti` pe care o umplea (v43): nu-l
mai chema nimic din iulie. Debrief-ul scrie prin rutele de proiect si task. Ce urmeaza descrie
contractul de dinainte, pentru istoric.

Scrie `client{}`, `proiect{}` si `tasks[]`.

- `meta.debrief_id` face importul idempotent (reimportul aceluiasi debrief intoarce
  proiectul existent, nu-l dubleaza).
- **`tasks[]`** intra ca taskuri de proiect, in ordinea din payload, la coada celor
  existente — un re-import nu sterge ce ai bifat intre timp. Un task fara `titlu` se
  sare. Numarul lor apare in `sumar.taskuri_create`.
  *(Pana pe 2026-08-15 cheia era acceptata si nu o scria nimic: taskurile se pierdeau
  in tacere, fara eroare si fara nimic in sumar.)*
- **`data_finalizare` se pune singura** cand statusul e `finalizat` (azi, daca n-o
  trimiti) si ramane goala altfel — invariantul de la punctul 5. Aceeasi regula la
  taskuri, dupa `status: 'done'`.
- **`vault_folder`** se scrie daca il trimiti: e legatura cu
  `wiki/job/projects/<client>/<slug>/`, fara care tabul Wiki al proiectului e gol.
- `jurnal[]` se **plieaza in** `observatii` (PIF) / `service_after` (Service) —
  tabela de jurnal a plecat in v22.
- `echipamente[]` e **ignorat** din v28, dar numarat in `sumar.echipamente_ignorate`
  — asta e comportamentul corect: vizibil, nu inghitit.
- `ore[]` ignorat din v22 (orele se ponteaza in e100).
- **Nu exista** `checklist_items[]`, `params_json`, `ore_total_secunde`.

## Export — `GET /api/proiecte/<id>/snapshot`

Intoarce `meta`, `proiect{}` (clientul e textul `proiect.client`) si `tasks[]` (cu `subtasks[]`).
`client{}` si `calcule[]` au plecat in v43, cu tabelele lor.
**Nu** intoarce echipamente, checklist, jurnal, ore sau perioade — pentru perioade
cere `GET /api/proiecte/<id>/implementari`.

## Backup si restore — `GET /api/backup`, `POST /api/restore`

Doar tokenul de masina sau sesiunea cu PIN (dispozitivul e refuzat). Backup-ul e un JSON cu cate o
lista per tabela (`proiecte`, `implementari`, `tasks`, `task_subtasks`, `global_tasks`, `sabloane`,
`stari_proiect`, `sabloane_stiri`, `stiri_articole`, `stiri_evidentieri`, `stiri_citite`, `marcaje`, `app_settings`; `implementari` vine inaintea lui `tasks`, care o refera;
`stiri_articole` inaintea lui `stiri_evidentieri`; ultimele trei din v53 si `marcaje` din v54: un backup mai vechi nu le are, iar restore-ul din el le goleste, cu avertisment in `absent_tables` si copia bazei in `safety_copy`), fiecare rand cu TOATE coloanele tabelei,
si `schema_version` (numarul schemei care a produs fisierul; fisierele facute inainte de el nu-l au);
cheile `push_*` din `app_settings` nu pleaca niciodata de pe masina.

Restore sterge tabelele si le reinsereaza dintr-o singura tranzactie (un fisier stricat anuleaza
totul). **Coloanele vin din schema, nu dintr-o lista din cod:** ce are si tabela, si randul din fisier
se scrie ca atare (inclusiv `NULL` si `''`). Backup-urile facute inainte de azi raman restaurabile,
fara `schema_version`: o coloana care lipseste din rand (backup mai vechi decat coloana) ia valoarea
implicita a tabelei, o coloana pe care tabela nu o mai are se ignora, `data_planificata` (inainte de
v33) devine termen acolo unde termenul lipseste, iar tabelele disparute (`jurnal`, `checklist_pif`, ...)
nu se citesc. Starea `push_*` a masinii se pastreaza, iar un rand `push_*` din fisier nu intra.

**Un backup mai vechi decat schema goleste tabelele pe care nu le are.** Restore-ul sterge toate
tabelele din lista de mai sus; una care lipseste din fisier (ex. `sabloane` si `stari_proiect` intr-un
backup de dinainte de v44) ramane goala, fara nicio incercare de a o amesteca cu ce era. Raspunsul o
spune: `backup_schema_version` (`null` la un fisier fara `schema_version`), `schema_version` (a serverului),
`absent_tables` (`{tabela: randuri sterse}`, doar tabelele care lipsesc din fisier; o tabela
cu `[]` in fisier nu lipseste) si `warnings` (un text per tabela care a pierdut randuri). **Copia de siguranta:**
inainte sa stearga ceva, restore-ul scrie baza curenta in `backups/pif_dashboard_pre_restore_<data>.db` (langa
fisierul bazei; numele e in `safety_copy`) si pastreaza ultimele 5; daca copia nu se poate face, restore-ul
se opreste cu 500 si nu atinge nimic. O copie se aduce inapoi cu `/admin/db-upload`.

Pana pe 2026-10-03 restore-ul pierdea in tacere `proiecte.data_finalizare` / `vault_folder` /
`notify_on_complete`, `global_tasks.ora` si `tasks.data_start` / `progres` / `is_milestone`;
`teste/test_backup_restore.py` compara acum toate coloanele tuturor tabelelor dupa un dus-intors.

## Sincronizarea cu vault-ul

`Knowledge/tools/pif-sync.py`: `list · status [slug] · create <slug> · push [slug] ·
pull <slug> · push-obs <slug> <fisier.md> · link [slug]`.

Cheia de legatura e `dashboard_id` din frontmatter-ul lui
`wiki/job/projects/<client>/<slug>/README.md`; `SYNC_KEYS = ('status',)` — se
sincronizeaza doar statusul. In sens invers, serverul scrie frontmatter in vault si
comite (`blueprints/obsidian.py`).

## Cititorul de vault (`blueprints/vault.py`, din 2026-12-05)

Rutele sunt GET (afara de `PUT /api/vault/recent`, `PUT /api/vault/note` si `POST /api/vault/nota-teren`) si citesc oglinda git a vault-ului de pe server (`obsidian_vault_path`), inclusiv `raw/` (legatura spre
arhiva de manuale). Eroare: `{"error": text, "code": cod}`. Scope: **sesiune** si **masina** vad tot; **dispozitiv** nu vede
caile din lista de excluderi, pe nicio ruta, iar scrierile (alt verb decat GET/HEAD/OPTIONS) i se refuza, in afara de `PUT /api/vault/recent` si `POST /api/vault/nota-teren`.

| ruta | auth | raspuns |
|---|---|---|
| `GET /api/vault/tree` | sesiune, masina, dispozitiv | `{commit, count, notes:[{path,title,size,mtime}], file_count, files:[{path,name,ext,size,mtime}]}`; `notes` = `.md` urmarite de git, `files` = orice alt fisier urmarit de git, cu orice extensie sau fara (`ext` = ''), fara componente ascunse (aceleasi excluderi); `ETag` (304) |
| `GET /api/vault/raw?dir=` | idem | `{dir, count, folders:[{name,count}], files:[{path,name,ext,size,pages,doc,rev}]}`; lista vine DIN DISC (orice fisier obisnuit de sub `realpath(oglinda/raw)`, orice extensie, fara componente ascunse, folderele-legatura nu se urmaresc; parcurgere cel mult o data pe minut), `size` e de pe disc, iar `pages`/`doc`/`rev` din `references/data/raw-manifest.jsonl` sunt `null` unde manifestul nu are fisierul sau lipseste (lista nu depinde de el); `dir` relativ la `raw/`, gol = radacina; `files` = direct din `dir`, `folders` = subfoldere cu numarul recursiv, `count` = recursiv; `path` = `raw/...`; `ETag` (304; se schimba cu fisierele de pe disc si cu manifestul) |
| `GET /api/vault/home` | idem | `{commit, projects:[{path,title,client,slug,status,families:[...],dashboard_id}], families:[{family,title,notes,projects,manuals,has_faults,has_parameters}], changes:[{path,title,kind,at}], changes_available}`; `projects` = TOATE dosarele `wiki/job/projects/<client>/<slug>/README.md` (client si slug din cale; status, familii, dashboard_id din frontmatter, `null` unde lipsesc); `families` = subdosarele lui `wiki/job/` fara cele 10 teme (`TEME_JOB`), `title` = numele din `references/data/familii.json` (`{"<slug>": "<nume>"}`, text nevid <= 80 de caractere), altfel `null` (fisierul e doar al serverului: dispozitivul il primeste 403 ca fisier); `changes` = cel mult 20 de note `.md` din `wiki/` si `notes/` adaugate/modificate in 30 de zile dupa git-ul oglinzii (`kind`: `added`\|`modified`, `at` ISO UTC), `changes_available: false` si `changes: []` daca oglinda n-are istoric (oglinda se aduce cu `--shallow-since` 45 de zile, `VAULT_HISTORY_DAYS`) |
| `GET /api/vault/family?family=` | idem | `{family, title, notes:[{path,title,role,mtime}], projects:[ca la home], manuals:[{path,name,ext,size,pages,doc,rev}], tables:{faults:{path,edition,stale,rows}\|null, parameters:{...}\|null}}`; `stale` = true cand antetul tabelului spune „nu se mai intretine” (fara diacritice, majuscule, marcaj markdown), altfel false; `role` = calea fata de dosarul familiei fara `.md` (`commissioning`, `cases/<nume>`); `manuals` = tot ce e sub `raw/<familie>/`; `family` lipsa/invalid 400, dosar exclus pentru dispozitiv 403, necunoscuta 404 |
| `GET /api/vault/find?q=&project=&kinds=&n=` | idem | `{query, project, counts:{note,code,manual}, results:[...]}`; o singura cautare (V-S). `q` obligatoriu (<= 200); `n` 1-25 (implicit 8) = cel mult atatea rezultate PE FEL; `kinds` = `note,code,manual` (implicit toate; alt fel sau gol: 400 `kinds_invalid`); `project` = calea README-ului unui proiect (sau a dosarului lui) ori `dashboard_id` (altfel 400 `project_invalid`); un proiect necunoscut, sau exclus pentru dispozitiv, da `project: null` si cautarea merge fara context. Fiecare rezultat are `kind` si `in_project` (nota din dosarul proiectului sau din `wiki/job/<familie>/` a unei familii a lui; codul si manualul unei familii a lui). Ordinea: `in_project` intai, apoi `code`, `note`, `manual`; in fel, ordinea motorului (note, coduri) sau a scorului (manuale; editia curenta inaintea celei inlocuite). `note`: `{path, line, title, snippet, zone, family}` (`family` null in afara unei familii); `code`: `{path, line, family, family_title, doc: 'fault-codes'\|'parameters', table: 'faults'\|'parameters', code, name, entries, edition, stale}` (un cod cu mai multe randuri in acelasi tabel iese o data, `entries` = cate randuri; `line` = primul); `manual`: `{path, title, family, family_title, doc, edition, date, pages, current}` (PDF din `raw/<familie>/`, fara `clienti`, `mail-*`, `ofertare`, `personal`, `projects`, `team`, `meta`, `pif-dashboard`; `title` din numele fisierului, `doc`/`edition`/`pages` din manifest, null cand lipsesc; `date` = data editiei din manifest; `current` false = o editie mai noua o inlocuieste). Cuvintele din `q` trebuie sa apara toate in numele fisierului, numarul documentului sau familia; fara diacritice. Cu `project` si un singur cuvant de 2-40 de caractere, tabelele familiilor proiectului se cauta direct (exact, apoi prefix). Erori: 400 `lipseste_q` \| `q_invalid` \| `parametru_invalid` \| `kinds_invalid` \| `project_invalid` \| `vault_neconfigurat`, 502 `cautare_esuata`, 503 `ocupat`, 504 `timeout`. Pe cald ~40 ms pe vault-ul real; prima cerere dupa o pornire sau un commit nou ~2,5 s (indexul vaultq, arborele, tabelele) |
| `GET /api/vault/code?family=&q=` | idem | `{family, q, rows:[{table:'faults'\|'parameters', path, line, code, columns, cells, edition, stale}] (`stale` = al tabelului randului), mentions:[{path,line,snippet}]}`; `q` 2-40 de caractere (fara spatii la potrivire, fara majuscule); `rows`: prima celula = codul, intai exact apoi prefix, cel mult 20, `line` = linia din fisier (1-based); `mentions`: cod intreg in `wiki/job/**/*.md`, cel mult 10, `snippet` <= 200 de caractere; parsat o data pe HEAD |
| `GET /api/vault/codes?family=&doc=&cat=&offset=&limit=` | idem | `{family, doc, path, edition, stale, total, cats:[{id,label,count}], cat, offset, limit, rows:[{table:'faults'\|'parameters', path, line, code, name, columns, cells}]}`; indexul unui tabel generat, pe pagini, pentru ecranul de pornire al unei familii (fara sa scrii un cod); doar citire, acelasi cache pe HEAD ca `/code`. `family` ca la `/code`; `doc` = `fault-codes` (implicit) \| `parameters`; `offset` >= 0 (implicit 0); `limit` 1-100 (implicit 50); `cat` = un `id` din `cats` (lipsa = tot documentul); un parametru prezent dar gol sau in afara lui e 400 `doc_invalid` \| `offset_invalid` \| `limit_invalid` \| `cat_invalid`. `cats` = sectiunile H2 cu randuri, in ordinea fisierului (`label` = titlul fara numarul din paranteza, `id` = slug stabil: `I/O` -> `i-o`, `Safety messages` -> `safety-messages`; titluri cu acelasi slug primesc `-2`), `[]` sub doua sectiuni; `total` = randurile documentului, sau ale lui `cat`; `offset` peste `total` = `rows: []`. `rows` = in ordinea fisierului, necomprimate (un cod cu doua randuri apare de doua ori, alaturat); un rand are DOAR `table`, `path`, `line` (1-based, ca la `/code`), `code` (prima celula), `name` (a doua) si `columns`/`cells` aliniate (aceeasi forma ca la `/code`), fara coloanele lungi Cauza, Remediu, Aux / detalii; celule taiate la 120 de caractere cu `…` (numele la 200); 50 de randuri = 10-21 KB pe tabelele de azi. `edition`/`stale` = ale tabelului. Erori: 400 `lipseste_family` \| `family_invalid`, 403 `exclus` (familia, dispozitiv), 404 `nu_exista` (familie necunoscuta), 404 `fara_tabel` (familia n-are documentul, sau e pe lista de excluderi a dispozitivului: nu se deosebeste de lipsa) |
| `GET /api/vault/recent`, `PUT /api/vault/recent` | idem (dispozitivul poate si scrie, doar aici) | `{items:[{path,title,page,pages,at}]}`, cele mai noi intai, cel mult 20; `PUT {items:[...]}` uneste cu lista tinuta (aceeasi `path`: ramane `at` mai nou) si intoarce lista rezultata; `path` normalizat (400 la `..`, cale absoluta, componenta ascunsa), `title` <= 200, `page`/`pages` intregi pozitivi sau null, `at` ISO 8601 (nu in viitor, 1 zi de toleranta); 400 `item_invalid` pentru intreg lotul, 413 peste 200 KB, 503 `ocupat`; `GET` nu da dispozitivului caile excluse; tinut in `app_settings` (`vault_recent`) |
| `GET /api/vault/note?path=` | idem | `{path,title,content,mtime,rev,editable}` (+ `nota_teren`, bool, DOAR pe `wiki/job/projects/<client>/<slug>/notes.md`: true cand `POST /api/vault/nota-teren` ar primi calea, false daca nota se declara generata sau calea e o legatura simbolica; lipseste pe orice alta nota, deci Torqa il citeste ca semnal ca ruta exista); `rev` = sha256 (hex) al OCTETILOR fisierului (`content` are sfarsiturile de linie aduse la LF), `editable` = identitatea asta poate salva calea asta (false pentru dispozitiv); `/api/obsidian/note` (alias) a plecat pe 2026-12-06 |
| `PUT /api/vault/note` | **sesiune (CSRF) sau masina; dispozitivul 401, fara exceptie** | corp `{path, content, base}` (chei necunoscute 400); `base` = `rev`-ul citit. Doar un `.md` care EXISTA sub `wiki/`, `notes/` sau `inbox/` (altfel 403 cu motivul; `fault-codes.md`, `parameters.md` si notele care se declara generate: 403; nota noua: 404). `content` UTF-8 <= 1 MiB, fara NUL, CRLF -> LF, cu newline final (400/413). Sub un lacat de fisier: fetch + `reset --hard origin/main`; `rev` de acum != `base` -> 409 `{error:"conflict",code,rev,content}`, nimic scris; scrie, `git add`, commit „PIF Dashboard” `torqa: edit <cale>`, `push origin HEAD:main`. Push respins -> reset si o singura reincercare de la capat; al doilea esec, eroare git, timeout (bugetul: 20 s + 4 s curatare) sau lacat ocupat -> reset si 503 (`git_esuat`, `timeout`, `push_respins`, `ocupat`, `disc`, `fara_git`), oglinda curata. Succes 200 `{path,rev,mtime,commit}`; continut identic cu cel de pe disc (si o retrimitere dupa un raspuns pierdut) = 200 fara comit nou |
| `POST /api/vault/nota-teren` | **sesiune (CSRF), masina SAU dispozitiv** (singura scriere in note a dispozitivului; `PUT /api/vault/note` ramane 401 pentru el) | corp `{path, text, day, time}`, exact aceste chei (altele: 400 `camp_necunoscut`; lipsa sau alt tip: 400 `camp_invalid`; NUL: 400 `nul`; surogat izolat: 400 `text_invalid`; peste 64 KiB: 413). `path` = exact `wiki/job/projects/<client>/<slug>/notes.md` (altfel 400 `cale_invalida`; `.`/`..` printre componente: 400; componenta ascunsa: 403 `cale_refuzata`), nota trebuie sa EXISTE si sa fie urmarita de git (404 `nu_exista`, nu se creeaza), sa nu fie legatura simbolica sau nota generata (403 `nu_se_salveaza`); dispozitivul pe o cale din lista de excluderi: 403 `exclus`, inaintea lui 404. `text` 1-4000 de caractere dupa taiere (`text_gol`, `text_lung`), CRLF -> un spatiu, pe un singur rand; `day` = `DD.MM.YYYY` (ziua locala a dispozitivului, o data din calendar; `zi_invalida`); `time` = `HH:MM` (`ora_invalida`). Serverul citeste fisierul sub acelasi lacat ca `PUT /api/vault/note`, scrie `**HH:MM** text` sub antetul zilei (`## [DD.MM.YYYY]`, `## DD.MM.YYYY`, `## YYYY-MM-DD ...`; fara antet, il adauga la sfarsit; la fel ca `pifVaultFieldNoteInsert` din Torqa, `blueprints/vault_nota_teren.py`) si salveaza cu commit „Field note in <slug>” + push. **201 `{path, rev}`**; fara `base`, deci fara 409 (un alt scriitor care a impins intre timp are textul pastrat). **Idempotenta pe linia exacta**: daca `**HH:MM** text` e deja sub antetul zilei (retrimitere dupa un raspuns pierdut), raspunsul e 201 `{path, rev, exista: true}` cu `rev`-ul de acum si fara commit; alt minut, alta zi sau alt text se adauga. 429 `prea_multe` peste 60 pe ora pe identitate (sesiune, masina, dispozitiv; numara cererile valide; `Retry-After: 3600`; fisier SQLite `<baza>.ratelimit.nota-teren`, comun workerilor); 503 (`git_esuat`, `timeout`, `ocupat`, `disc`, `push_respins`, `fara_git`) cu oglinda curata. Textul nu intra in log |
| `GET /api/vault/backlinks?path=` | idem | `{path, links:[{path,title}]}`: notele `.md` din arbore care leaga spre `path` prin `[x](cale.md)` (relativ la nota care leaga sau de la radacina, cu sau fara `#ancora`/`?...`, ca `resolvePifVaultHref` din Torqa) sau `[[nota]]` / `[[nota\|text]]` / `![[nota]]` (cale, apoi nume, apoi titlu, ca `findPifVaultNote`); unice, dupa cale, cel mult 50 (fara indicator de taiere), fara nota insasi, fara legaturi din cod sau externe; `title` ca in `/api/vault/tree`. `path` lipsa, iesit din vault, cu caractere de control sau care nu e `.md`: 400 (`lipseste_path`, `cale_invalida`, `nu_e_nota`); dispozitivul: 403 `exclus` pe o tinta exclusa (inainte de 404) si nicio sursa exclusa in lista; nota nu exista 404 `nu_exista`. Doar GET; indexul se reface la HEAD nou (se recitesc doar notele cu alta data/marime) |
| `GET /api/vault/search?q&kind&n` | idem | `{query,count,results:[{path,line,title,snippet,zone}]}`; `kind`: job, personal, notes, references, inbox; n 1-25 (8) |
| `GET /api/vault/term?q&family&n` | idem | `{query,family,count,results:[{kind,pdf,page,snippet,verified,...}]}`; `family` obligatorie (cere `kb.py find`), `pdf` = `raw/...` |
| `GET /api/vault/link?path=` sau `?src=asistent&id=a_...` | idem | `{url,original_url,expires,name,ext,src,converted,conversion_available}`; URL semnat 2 ore |
| `GET /vault-file/<cale>?e&s[&src][&f]` | semnatura valida SAU sesiune SAU Bearer | fisierul, cu Range (206); `Cache-Control: private, max-age=3600`; fara limita de cereri (in afara `/api/`) |
| `GET /pdfjs/<cale>` | publica (cod static, `vendor/pdfjs/`) | viewerul pdf.js 6.5.438; `?file=` pe aceeasi origine, `#page=N&search=termen&phrase=true`; `&bridge=1&po=<origine>` porneste puntea postMessage catre aplicatie (`po` doar din `cors.py` `ORIGINI` sau originea viewerului; protocol in Torqa `docs/torqa/vault-pdf-bridge.md`) |
| `GET /katex/<cale>`, `GET /mermaid/<cale>` | publice (cod static, `vendor/katex/`, `vendor/mermaid/`) | KaTeX 0.19.1 (`katex.min.js|css`, `contrib/auto-render.min.js`, `fonts/*.woff2`) si Mermaid 12.4.1 (`mermaid.min.js`, seteaza `globalThis.mermaid`); `Access-Control-Allow-Origin` doar pentru `https://localhost` si `capacitor://localhost`, `Cache-Control: public, max-age=604800`, fara cookie |

`/vault-file/`: orice extensie, sau fara. pdf, png, jpg, jpeg, gif, webp, svg (cu `CSP: sandbox`) si Office (doc, docx, odt, rtf, xls, xlsx, xlsm,
ods, csv, ppt, pptx, odp; originalul vine `attachment`) ca pana acum; txt, log, json, jsonl, ndjson, py, ps1, psm1, sh, bash, js, mjs, cjs, ts, cs, csproj, sln, xml,
yaml, yml, toml, ini, cfg, conf, config, properties, bat, cmd, sql, css, html, htm, diff, patch, service, timer, opml, bas, vb, m, tex, srt si md
iese `text/plain; charset=utf-8`, inline (un `.html` se vede ca text); orice altceva (exe, zip, dwg, fara extensie) iese `application/octet-stream`,
`attachment`. Orice raspuns in afara de imagini/PDF si Office poarta `Content-Security-Policy: sandbox`; `nosniff` peste tot. `link` pentru ele: `converted: false`,
`url == original_url`, `conversion_available: false`. `?f=pdf` da PDF-ul convertit al unui Office (LibreOffice headless, cache pe sha256 in
`uploads/vault-cache/`, 501 fara `soffice`; o foaie de calcul iese o pagina cat tabelul, `SinglePageSheets`, iar una mai
inalta de 4 ori decat lata se reface pe pagini obisnuite; un document pe care exportul direct il pica se reia o data prin formatul lui
ODF, `RUTA_ODF`: xlsx → ods → PDF; un xlsx/xlsm pe care il pica si ruta ODF se exporta, ultima data, fara formatarea conditionata). `?src=asistent` = un atasament din firul asistentului (acces ca la
`GET /api/asistent/atasamente/<id>`: si dispozitivul). Semnatura (HMAC pe o cheie derivata din `SECRET_KEY`) acopera scope-ul celui care a
cerut linkul, sursa, varianta, expirarea si calea. Decizia: `docs/decizii/2026-12-05-cititor-vault.md`.

## Sabloane de stiri — `/api/stiri/*` (v51, din 2026-12-10)

Pagina News din Torqa: sabloane editabile (ce vrea Ion sa afle, sursele, sectiunile, fereastra, programul) si cererile punctuale ale lui Torq. Tabela `sabloane_stiri`
(`sabloane` e al sabloanelor de lucrare); o scrie Torqa, o citeste si o actualizeaza rulantul din Knowledge (`tools/stiri_zilnic.py`). Toate rutele au `login_required`;
tokenul de dispozitiv le poate folosi pe toate in afara de `PUT .../rulare`. Eroarea e `{"error": text}`.

| ruta | raspuns |
|---|---|
| `GET /api/stiri/sabloane` | 200 `{"sabloane": [obiect]}`, `sablon` inaintea lui `cerere`, apoi `ordine`, `creat` |
| `POST /api/stiri/sabloane` `{id?, tip?, nume, cerinta?, surse?, sectiuni?, fereastra_ore?, program?, ordine?, context?}` | 201 obiectul; 409 `{"error": "Exista deja", "id"}` la acelasi id (clientul trece pe PUT); 400 |
| `PUT /api/stiri/sabloane/<id>` (merge partial: nume, cerinta, surse, sectiuni, fereastra_ore, program, ordine, tip) | 200 obiectul; 404; 400. Pe `stirile-zilei` (sistem) tipul nu se schimba, `surse` si `sectiuni` se ignora |
| `DELETE /api/stiri/sabloane/<id>` | 204; 404; 409 pe sablonul sistem. Din v52 sterge si articolele sablonului, in afara de cele salvate sau cu evidentieri |
| `POST /api/stiri/sabloane/<id>/ruleaza` | 200: `cerut_la` = acum, `rulare` = `{stare: asteapta, la}`; 409 `Ruleaza deja` cat `rulare.stare` e `lucreaza` de sub 45 de minute; 404 |
| `PUT /api/stiri/sabloane/<id>/rulare` `{stare, masina?, mesaj_id?, eroare?}` | doar masina/sesiune (dispozitiv 403); 200 obiectul, `rulare` = corpul + `la`; `stare` in `asteapta\|lucreaza\|gata\|esuat`; `mesaj_id` e id-ul mesajului din fir (`m_<hex>`) sau un intreg sau null |
| `GET /api/stiri/rezultate?sablon=&zile=` | 200 `{"rezultate": [{id, at, titlu, text, has_detalii, sablon, loc}]}`: mesajele `rezultat` ale asistentului cu `ref` `{tip: stiri, id}` si cele vechi fara `ref` cu titlul „Știrile zilei, …”; fara „(probă)”; cele mai noi intai; `zile` 1-60 (14), `sablon` optional |

Obiectul: coloanele tabelei, cu `surse`, `sectiuni`, `program`, `context`, `rulare` ca obiecte si `sistem` boolean. `surse`: pana la 40 de `{tip: rss|reddit|site, valoare}`
(reddit: numele fara `r/`, `[A-Za-z0-9_]{2,21}`; rss si site: URL http(s) de pana la 300 de caractere); `sectiuni`: pana la 12 de `{titlu 1-80, max 1-20}`; `fereastra_ore` 1-720;
`program`: `{tip: manual}`, `{tip: zilnic, ora: HH:MM}` sau `{tip: saptamanal, ora, zi 1-7}` (1 = luni, ora Europe/Chisinau). Campurile necunoscute dau 400; cele doar de citire
(`id`, `sistem`, `context`, `cerut_la`, `rulare`, `creat`, `modificat`) se pot retrimite si se ignora la PUT. Chipul din chat: `ref.tip = stiri` pe `POST /api/asistent/fir`.
Decizia: `docs/decizii/2026-12-10-sabloane-stiri.md`.

## Articolele din News — `/api/stiri/articole*` (v52, din 2026-12-10)

Cititorul din Torqa: un sablon de stiri (`tip: sablon`) e un feed, iar rulantul din Knowledge (`tools/stiri_zilnic.py`) isi pune itemii adunati aici ca ARTICOLE;
citit, „Read later”, evidentierile cu nota si rezumatul lui Torq stau pe server. Doua tabele (coloanele: `docs/memory/DB_MAP.md`):
`stiri_articole` (un rand pe articol; `id` = `a_` + 16 cifre hex din sha1(`sablon` + `\n` + `url`), UNIQUE(`sablon`, `url`), fara cheie straina spre sablon, ca
articolele salvate sa ramana dupa stergerea lui) si `stiri_evidentieri` (un rand pe pasaj marcat, `id` = `e_` + 12 hex, sterse odata cu articolul). Toate rutele au
`login_required`; tokenul de dispozitiv le poate folosi pe toate in afara de `POST /api/stiri/articole`. Eroarea e `{"error": text}`. Retentie: la fiecare
`POST /api/stiri/articole` pleaca articolele cu `adus` mai vechi de 30 de zile, nesalvate si fara evidentieri. Din v53 tabelele intra in backup (`TABELE_BACKUP`).

| ruta | raspuns |
|---|---|
| `POST /api/stiri/articole` `{sablon, articole: [{url, titlu, sursa, tip_sursa, grup?, extras?, continut?, autor?, publicat?, scor?, comentarii?}]}` | DOAR masina/sesiune (dispozitiv 403); 200 `{adaugate, actualizate, ignorate}`; pana la 300 de articole (400 peste); upsert dupa (`sablon`, `url`): unul nou intra cu `adus` = acum, unul existent isi primeste `titlu`, `extras`, `scor`, `comentarii` si `continut` doar daca cel nou e mai lung (citit, salvat, rezumat si evidentierile nu se ating); articolul nevalid se sare si se numara la `ignorate`; textele prea lungi se taie (titlu 300, extras 400, continut 20000, autor/sursa/grup 80), URL-ul de peste 600 de caractere sau fara http(s) nu e valid; `publicat` ISO cu fus, pastrat in UTC cu `Z`; 404 sablon necunoscut; 400 corp gresit |
| `GET /api/stiri/articole?sablon=&vedere=&inainte=&limita=` | 200 `{articole: [{id, sablon, grup, sursa, tip_sursa, url, titlu, extras, autor, publicat, adus, scor, comentarii, citit, salvat, are_rezumat, evidentieri}], urmator, numar: {necitite, salvate, evidentiate, pe_sablon}}`; `vedere` = `necitite` (implicit) \| `toate` \| `salvate` \| `evidentiate`; ordinea `COALESCE(publicat, adus)` descrescator, apoi `id` descrescator; `inainte` = cursorul opac din `urmator` (`null` la ultima pagina); `limita` 1-100 (50); `numar` e pe tot depozitul, nu pe pagina (`pe_sablon` are si sabloanele cu 0 necitite); `evidentieri` = cate; 400 la parametru gresit |
| `GET /api/stiri/articole/<id>` | 200 randul din lista plus `continut`, `rezumat`, `rezumat_la`, `rezumat_cerut` (cerut, inca nescris) si `evidentieri: [{id, text, inainte, dupa, nota, creat, modificat}]` (cele vechi intai); 404 |
| `PATCH /api/stiri/articole/<id>` `{citit?, salvat?}` (booleeni; `PUT` la fel) | 200 randul din lista; pune momentul (acum) sau il scoate; aceeasi valoare a doua oara nu schimba nimic (momentul ramane cel dintai); 400 corp gol, camp necunoscut sau ne-boolean; 404 |
| `POST /api/stiri/articole/citite` `{sablon?, pana_la}` | 200 `{marcate: n}`: necititele cu `COALESCE(publicat, adus) <= pana_la` (ISO 8601), ale sablonului dat sau ale tuturor; repetat da `marcate: 0`; 400 |
| `POST /api/stiri/articole/<id>/evidentieri` `{text, inainte?, dupa?, nota?}` | 201 `{id, text, inainte, dupa, nota, creat, modificat}`; `text` 1-2000 (exact, cu spatii), `inainte`/`dupa` taiate la 40 de caractere spre pasaj, `nota` pana la 2000; aceeasi selectie (acelasi text si context) a doua oara: 200 cu evidentierea existenta, fara a doua; 404 articol; 400 |
| `PATCH /api/stiri/evidentieri/<id>` `{nota: text \| null}` (`PUT` la fel) | 200 evidentierea; o nota goala = fara nota; 404; 400 |
| `DELETE /api/stiri/evidentieri/<id>` | 204; a doua oara 404 |
| `POST /api/stiri/articole/<id>/rezuma` (`?din_nou=1`) | 202 `{mesaj_id}`: scrie in firul asistentului, prin aceeasi magazie ca `POST /api/asistent/fir` (aceeasi limita de 30 pe ora, 429), un mesaj al lui Ion cu `loc: stiri`, text „Rezumă articolul: <titlu>” si `ref` `{tip: stiri-articol, id, titlu}`; cat cererea asteapta (sub 3 minute) acelasi `mesaj_id`, fara mesaj nou; 409 daca exista rezumat (`?din_nou=1` il goleste si cere altul); 404. Raspunsul `raspuns` al asistentului la acel mesaj (fara linia finala `SUGESTII:`) intra singur in `rezumat`; Torqa citeste `GET .../<id>` din 3 in 3 secunde |

Firul asistentului: `loc` primeste valoarea `stiri` (un raspuns mosteneste locul parintelui, deci rezumatul nu apare in chat) si `ref.tip` primeste `stiri-articol` (`id` =
id-ul articolului, `titlu` <= 140, `citat` optional <= 1000 de caractere: textul selectat de Ion, stocat si intors mereu, `null` cand lipseste). Din v1.24 `citat` merge si la `stiri` (o stire din editia zilei, `titlu` = titlul stirii); acolo cheia apare doar cand e trimisa.
„Ask Torq” dintr-un articol e un mesaj obisnuit (`loc: chat`) cu acelasi `ref`. Decizia: `docs/decizii/2026-12-10-reader-articole.md`.

## Stirile citite din „Editia de azi” — `/api/stiri/rezultate/<id>/citite` (v53, din 2026-12-11)

Pagina News arata rezultatul zilnic stire cu stire; ce a citit Ion sta pe server (telefonul si PC-ul arata acelasi lucru). Tabela `stiri_citite` (`rezultat`, `cheie`, `la`;
cheie primara (`rezultat`, `cheie`)): `rezultat` = `id` din `GET /api/stiri/rezultate` (mesajul `rezultat` din fir, `m_<hex>`), `cheie` = o face Torqa (`<sectiune>/<12 hex din sha1 al
titlului>`), serverul o tine opaca: 1-80 de caractere din `[a-z0-9/-]`. Randurile pleaca odata cu mesajul din fir (trigger). Toate rutele au `login_required`; tokenul de dispozitiv le poate
folosi pe toate. Eroarea e `{"error": text}`; corp cu camp necunoscut sau de alt tip: 400; rezultat necunoscut (sau mesaj care nu e `rezultat`): 404 (corpul gresit bate 404).

| ruta | raspuns |
|---|---|
| `GET /api/stiri/rezultate/<id>/citite` | 200 `{rezultat, citite: [cheie]}`, in ordinea citirii; 404 |
| `PUT /api/stiri/rezultate/<id>/citite` `{cheie, citita?}` (`PATCH` la fel; `citita` implicit `true`) | 200 `{rezultat, cheie, citita}`; pune sau scoate „citita”; aceeasi valoare a doua oara nu schimba nimic (momentul ramane cel dintai), a scoate o stire necitita e tot 200; 400; 404 |
| `POST /api/stiri/rezultate/<id>/citite/lot` `{chei: [cheie], citita?}` | 200 `{rezultat, marcate}`: `marcate` = cate stiri si-au schimbat starea (repetat: 0); 1-100 de chei (400 in rest), cele care se repeta se numara o data; o cheie gresita anuleaza tot lotul (400); 404 |

Decizia: `docs/decizii/2026-12-11-stiri-citite.md`.

## Marcajele — `/api/marcaje/<tip>` (v54, din 2026-12-11)

O tabela generica pentru „lucruri pe care Ion le-a marcat” si vrea la fel pe telefon si pe PC. Primul tip: `vault-pin` (notele fixate in cititorul de vault din Torqa); urmatorul: `stire-later`.
Tabela `marcaje` (`tip`, `cheie`, `la`, `date`; cheie primara (`tip`, `cheie`)). `tip`: `[a-z0-9-]{1,40}`. `cheie`: 1-300 de caractere, fara caractere de control; serverul o tine opaca (cai de vault cu `/`, `.`, `_`, majuscule
si diacritice; nu o normalizeaza, deci NFC si NFD sunt chei diferite). `date`: obiect JSON (sau `null`), cel mult 2048 de octeti serializat; `{"ordine": n}` (n = numar) e rezervat pentru o ordine manuala de mai tarziu, azi nu se
foloseste. `la`: ISO UTC cu milisecunde (`2026-12-11T09:00:00.123Z`); ordinea listei e `la` descrescator (cele mai noi intai), la egalitate dupa `cheie`. Stirile citite, articolele salvate si evidentierile NU sunt aici (raman la ele).
Toate rutele au `login_required`; tokenul de dispozitiv le poate folosi pe toate (si citire, si scriere), ca la `citite`.

Eroarea e `{"error": text, "code": cod}`: 400 cu `tip_invalid`, `cheie_invalid`, `date_invalid` sau `corp_invalid` (corp care nu e obiect JSON, camp necunoscut, `activ` care nu e bool, `chei` care nu e lista de 1-100);
503 `baza_ocupata` cand baza e blocata (clientul reincearca). Tipul gresit se spune inaintea corpului. Fiecare cerere esuata lasa un rand in log (ruta, status, cod; niciodata corpul).

| ruta | raspuns |
|---|---|
| `GET /api/marcaje/<tip>` | 200 `{tip, marcaje: [{cheie, la, date}]}`, cele mai noi intai; un tip fara marcaje da lista goala; `date` = obiectul trimis la PUT sau `null` |
| `PUT /api/marcaje/<tip>` `{cheie, activ?, date?}` (`PATCH` la fel; `activ` implicit `true`) | 200 `{tip, cheie, activ, la}`: pune sau scoate un marcaj; `la` = momentul marcajului (`null` cand `activ` e `false`) |
| `POST /api/marcaje/<tip>/lot` `{chei: [cheie], activ?}` | 200 `{tip, marcate}`: `marcate` = cate marcaje si-au schimbat starea (repetat: 0); 1-100 de chei (400 in rest), cele care se repeta se numara o data; o cheie gresita anuleaza tot lotul; fara `date` |

Repetarea unei cereri: a pune un marcaj deja pus nu schimba `la` (momentul dintai, marcajul nu sare in capul listei) si da acelasi raspuns; `date` trimis a doua oara se rescrie, `date` lipsa lasa valoarea de dinainte, `date: null` o sterge,
`date` cu `activ: false` se ignora; a scoate un marcaj care nu exista e tot 200; lotul repetat da `marcate: 0`. Un marcaj scos si pus din nou are `la` nou.

Decizia: `docs/decizii/2026-12-11-marcaje-generice.md`.

## Ce nu mai exista

Ca sa nu reapara in cod scris de un agent care a citit un document vechi: `deadline`,
`prioritate`, `pm`, `nr_contract`, `data_incepere`, `notify_on_deadline`, timer/ore,
tabelele `jurnal`, `checklist_pif`, `echipamente`, `atasamente`, `parametri_master`,
`fault_codes`, `project_templates`, ruta `GET /api/dashboard/home`, Gantt-ul de
proiect si `gantt.pdf`, tabul Calcule, `static/app.js`, `static/core.js`,
integrarea Google Calendar.

Retrase pe 2026-10-03, odata cu interfata veche (dau 404; baza nu s-a atins): `/calc`, `/docs/*`,
`/api/me`, `/api/push/*` (notificarile web), `/api/settings/plan-departament`, fisierele SPA-ului
(`/assets/*`, `/manifest.json`, `/favicon.svg`, `/icon-*.png`). `/` duce la `/torqa/`. Starea de
dinainte: eticheta git `inainte-de-retragere`.

Scoase in aceeasi zi, la curatenia de dupa retragere, fiindca nu le mai chema nimic (si 404 acum):
`/api/clienti*` (lista de clienti; tabela `clienti` ramane, o scrie importul de debrief si o citeste
snapshotul), `/api/agenda/today|candidates|reorder` (Torqa isi face Today din `viu` din
`/api/sync/snapshot`), `/api/search`, `/api/export/pdf` si cele doua previzualizari de import
`/api/import-abb-multi/preview` si `/api/import-archive/preview` (erau FARA LOGIN). Raman `/api/stats`,
`/api/obsidian/vault-key|vault-sync` si sanatatea.

Scoase tot pe 2026-10-03, la alegerea lui Ion din inventarul functiilor: `/api/import/debrief`,
`PUT /api/obsidian/note` (notele se editeaza in Obsidian), `/api/deploy` (deploy-ul merge prin
`/webhook/deploy`) si `/api/health` (redirect spre `/api/healthz`); din baza, in v43, Ganttul
(`task_dependencies`, `tasks.data_start/progres/is_milestone`), `ordine_agenda`, `calcule`, `clienti`
si `proiecte.notify_on_complete`.
