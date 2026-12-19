# Decizii — index

Arhiva raționamentelor. Fiecare fișier păstrează textul **integral**, așa cum a fost scris
atunci: nu se rescrie, nu se rezumă — valoarea lui e că spune *de ce*, nu *ce*.

Un `grep` pe fișierul ăsta trebuie să fie de-ajuns ca să știi dacă merită deschis un fișier.
Cârligul spune **ce s-a decis**. Ordinea: cea mai nouă sus.

Unde aceeași decizie a fost scrisă de două ori (o dată în `CLAUDE.md`, o dată în
`docs/memory/MEMORY.md`), ambele texte stau în **același** fișier, sub `## Din CLAUDE.md` și
`## Din MEMORY.md`. Nu s-a ales între ele: sunt două unghiuri, scrise în momente diferite.

**Ce e aici e istorie, nu contract.** Regula în vigoare se citește din cod și din invarianții
din `CLAUDE.md`; un fișier de aici poate descrie o stare depășită (multe chiar o fac — vezi
toată epoca Gantt din iulie, ștearsă pe 2026-08-15).

## 2026-12-19

- [2026-12-19 Lacătul publicării Torqa: `POST /api/app/upload-lacat`](2026-12-19-lacatul-publicarii.md) — un lacăt cu termen (15 min) pe canal, pe care kitul Torqa îl ia înainte de urcare, ca două mașini să nu publice același lot (2876 s-a urcat de două ori la 31 s); 409 cu deținătorul și `expira_in`; fișier `uploads/app/torqa-lacat.json`, fără migrare; rutele de urcare nu îl cer

## 2026-12-16

- [2026-12-16 Retry, Tomorrow, Cancel și Follow up pe rândurile din Work](2026-12-16-actiuni-pe-linii-work.md) — `/api/asistent` v1.30: `POST /fir/<id>/lucrare` {reincearca|maine|anuleaza, zile?} pune în coada de acțiuni un rând pe `claude:<task_id>` (`claude`, `amana`, `anuleaza`), idempotent (`deja`), 409 la altă acțiune în așteptare; `POST /fir/<id>/urmarire` {text?} = mesaj al lui Ion cu `raspuns_la`, idempotent cât e `nou`/`preluat`; `/oprire` nu anulează un lucru din coadă (mesajul e `gata`); `anuleaza` cere o ramură nouă în `_aplica_actiune` din Knowledge.
- [2026-12-16 „Open log” și motivul pe pagina System](2026-12-16-sistem-jurnal-si-motiv.md) — `/api/sistem` v1.5: `joburi[].jurnal` (≤ 60 de linii, linii cu aer de secret ascunse la scriere) + `masini[].joburi[].are_jurnal` + `GET /api/sistem/joburi/<sursa>/<id>/jurnal` (`origine` journald|snapshot|lipsa; pe `server` journald la cerere, doar ultima rulare), `istoric[].motiv` (= `rezultat` la `fail`/`warn`), `/api/asistent` v1.29 `veghe.picate[].jurnal`; Backlog n-are termen, deci niciun `restant_zile` acolo.

## 2026-12-13

- [2026-12-14 Alertele materialelor luate în seamă: `PUT /api/materiale/alerta`](2026-12-14-alerte-vazute.md) — Ion bifează în Torqa o alertă ca văzută (`vazuta: true|false`); marcajul stă în `app_settings`, cheia `materiale_alerte_vazute`, pe cheia `tip|ref` plus un semn al conținutului (lista de materiale la alertele de livrare), deci o alertă schimbată reapare; `GET /api/materiale` pune `vazuta: {la}` pe alertă, colectarea scoate marcajele alertelor dispărute; taskul alertei rămâne. Codul: `blueprints/materiale.py`.
- [2026-12-13 Sursele editiei zilei se editeaza din Torqa](2026-12-13-sursele-editiei.md) — `stirile-zilei` primeste `surse` prin PUT (cel mult 150; lista goala = nota din vault); fiecare sursa poate avea `nume`, `grup`, `oprita`, fara migrare; `PUT .../rulare` cu `surse` strange starea fiecarei surse in `rulare.surse` (`ultima_ok` peste rulari); `POST /api/stiri/surse/verifica` deschide adresa inainte (feed, pagina cu feed, nu raspunde, reddit), cu garda de retea privata.

## 2026-12-11

- [2026-12-11 Nota de teren din telefon: `POST /api/vault/nota-teren`](2026-12-11-nota-de-teren-adaugare.md) — dispozitivul primeste a doua scriere sub `/api/vault/`, una care doar ADAUGA `**HH:MM** text` sub antetul zilei in `wiki/job/projects/<client>/<slug>/notes.md` (port al lui `pifVaultFieldNoteInsert`, commit „Field note in <slug>”, fara `base` si fara 409, 201 `{path, rev}`, 60/ora pe identitate in fisier propriu); `PUT /api/vault/note` ramane 401 pentru el; `GET /api/vault/note` da `nota_teren` pe `notes.md`; retrimiterea aceleiasi linii exacte (zi, minut, text) da 201 cu `exista: true`, fara commit.
- [2026-12-11 O singura cautare in vault si sursele raspunsului lui Torq](2026-12-11-cautare-unica-surse-torq.md) — `GET /api/vault/find` (note + coduri + manuale din lista `raw/` si manifest, ordonate dupa proiect, `/search` neschimbata) si `surse` pe mesajul asistentului (v1.24, aditiv, validat ca forma, fara schema); pinurile pe server nu sunt aici.
- [2026-12-11 Marcaje generice (schema v54)](2026-12-11-marcaje-generice.md) — tabela `marcaje` ((tip, cheie) + `la` + `date` JSON optional), rutele `/api/marcaje/<tip>` (GET, PUT|PATCH, POST `/lot`); primul tip `vault-pin` (fixarile din vault, la fel pe telefon si PC), apoi `stire-later`; aleasa de coordonator, fiindca Ion n-a raspuns si lucrarea astepta; Ion o poate anula; `stiri_citite`, articolele salvate si evidentierile raman unde sunt; aditiva.
- [2026-12-11 Stirile citite din „Editia de azi”](2026-12-11-stiri-citite.md) — schema v53: tabela `stiri_citite` ((rezultat, cheie) + momentul citirii, curatata de un trigger cand firul taie mesajul), rutele `/api/stiri/rezultate/<id>/citite` (GET, PUT|PATCH, POST `/lot`), starea pe server ca telefonul si PC-ul sa fie de acord; `stiri_articole`, `stiri_evidentieri` si `stiri_citite` intra in `TABELE_BACKUP`; aditiva.

## 2026-12-10

- [2026-12-10 Cititorul de articole din News](2026-12-10-reader-articole.md) — schema v52: tabelele `stiri_articole` (itemii adunati de rulant pentru un sablon, cu citit, Read later, rezumat) si `stiri_evidentieri` (pasaje marcate cu nota), rutele `/api/stiri/articole*` (preluare doar masina, lista cu cursor, PATCH citit/salvat, evidentieri, `rezuma`), `loc: stiri` si `ref.tip: stiri-articol` in firul asistentului; Ion a ales motorul A (sabloanele sunt feed-uri, articolele pe server); aditiva.
- [2026-12-10 Sabloane de stiri pe server](2026-12-10-sabloane-stiri.md) — schema v51: tabela `sabloane_stiri` (sabloanele paginii News din Torqa si cererile lui Torq, cu `stirile-zilei` sadit), rutele `/api/stiri/sabloane*` (CRUD, `ruleaza`, `PUT .../rulare` doar masina) si `GET /api/stiri/rezultate`, `ref.tip: stiri` in firul asistentului; aditiva, APK-ul instalat nu o foloseste.

## 2026-12-09

- [2026-12-09 Clasa fiecarui rand din fir](2026-12-09-clasa-randurilor.md) — `GET /api/asistent` v1.21: `clasa` (decizie|aprobare|mana|jurnal), `cheie`, `repetari` pe fiecare alerta|info|rezultat si `clasa` pe `registru.items[]`, calculate de server (`blueprints/clase_randuri.py`, tabel intr-un singur loc, fara schema); o problema de jurnal care revine a doua oara in 7 zile ridica cel mai nou mesaj la `decizie` cu `escaladat: true`; `clasa`/`cheie` explicite pe `POST /fir` (400 la valoare gresita); `?dupa=` da aceleasi clase ca raspunsul complet.

## 2026-12-07

- [2026-12-07 Chipul de vault pe mesaj, editarea unei note, regulile „Always allowed”](2026-12-07-chip-vault-editare-nota-reguli.md) — `ref.tip: vault` + `pagina` pe mesajul lui Ion (`/api/asistent` v1.20, calea validata cu functiile cititorului si cu excluderile celui care trimite, un singur 400 pentru invalid/exclus/inexistent); `PUT /api/vault/note` {path, content, base} (sesiune sau masina, NU dispozitivul: 401; doar `.md` existente din wiki/notes/inbox, fara tabele generate si note care se declara generate; fetch + reset, 409 cu continutul curent la `base` vechi, commit „PIF Dashboard” + push, o reincercare la push respins, 503 cu oglinda curata la orice eroare git, buget 20 s + 4 s) cu `rev` si `editable` pe GET; lacat de fisier comun pentru salvare, `sync_project_frontmatter` si reimprospatarea oglinzii; `reguli`, `la`, `anulare` si decizia `regula:<slug>` (`opreste`/`porneste`) in `/api/sistem` v1.4.
- [2026-12-07 Cititorul de vault: acasa, familie, cod, Recent](2026-12-07-vault-acasa-familie-cod-recent.md) — `GET /api/vault/home|family|code` (proiecte, familii, tabelele generate parsate o data pe HEAD, „nou in vault” din git) si `GET`/`PUT /api/vault/recent` in `app_settings` (cheia `vault_recent`, fara schema noua); dispozitivul are o singura scriere sub `/api/vault/` (`DEVICE_TOKEN_WRITE_EXCEPTIONS`); oglinda de pe server e superficiala (`--depth 1`), deci „nou in vault” da `changes_available: false` acolo.

## 2026-12-06

- [2026-12-06 Take over primește și tokenul de mașină (403 `doar_ion` scos)](2026-12-06-preluare-cu-tokenul-de-masina.md) — `POST /api/asistent/calculator/preluare`, `/preluare/bilet` și `/predare` nu mai refuză tokenul de mașină (`full`) cu 403 `doar_ion`: telefonul lui Ion (Torqa) îl trimite și Take over nu pornea; decoratorul `_doar_ion` a plecat, rutele cer doar autentificare (fără ea 401), `predare` cu `gata` scrie `via: masina`; regula 2 a contractului P6 nu se mai impune pe server, la alegerea lui Ion (m_03d085); nicio unealtă a conducătorului nu cheamă rutele; întoarcerea are sens doar cu Torqa pe tokenul de dispozitiv.

## 2026-12-05

- [2026-12-05 Cititorul de vault din Torqa (server)](2026-12-05-cititor-vault.md) — `/api/vault/*` (arbore, nota, cautare, termen, link semnat), `/vault-file/` (Range 206, URL semnat 2 ore, Office -> PDF cu LibreOffice, atasamentele asistentului prin `?src=asistent`), `/pdfjs/` (pdf.js 6.5.438 in `vendor/pdfjs/`); tokenul de dispozitiv citeste tot vault-ul minus `references/vault-exclude.txt` (+ minimul din cod), pe cale reala si inainte de `isfile`; CSP-ul Torqa web primeste `frame-src` si `font-src`. **2026-12-06:** cititorul arata toate fisierele (arborele: orice fisier urmarit, nu doar pdf/imagini/Office; `raw/` din disc, manifestul doar metadate; `/vault-file/` fara 415: text inline, restul `attachment`, `CSP: sandbox` pe tot ce nu e imagine/PDF/Office).

## 2026-11-29

- [2026-11-29 Firul asistentului in SQLite: tabela `asistent_fir` (schema v49)](2026-11-29-fir-sqlite.md) — firul iese din `uploads/asistent/fir.jsonl` (rescris integral la fiecare scriere, sub flock) intr-o tabela cu `INSERT`/`UPDATE` pe rand, indexuri pe `rev`, `ts`, `(cine, stare)`, `(conversatie, n)`; plafonul de 500, stampilarea `rev` si maturarea detaliilor in aceeasi tranzactie; SSE intreaba doar `MAX(rev)`; contractul HTTP neschimbat (186 de perechi cerere/raspuns identice cu `master`); import unic la pornire (`fir.jsonl` -> `.bak`), intoarcere cu `scripts/fir_jsonl.py export`. POST /fir 7,0 -> 1,4 ms, `GET ?dupa=` 3,6 -> 1,1 ms, 8 scriitori 141-173 -> 464-551 cereri/s (maximul mai lung, 100 -> 331 ms). `actiuni.jsonl` ramane fisier (faza 2). Pasii de migrare, rollback si lista de verificat dupa deploy.
- [2026-11-29 CORS ingust pentru fluxul de evenimente](2026-11-29-cors-evenimente.md) — aplicatia Android citeste `GET /api/asistent/evenimente` cu `fetch`-ul WebView-ului, de pe originea `https://localhost`: `cors.py` raspunde CORS doar pe calea asta, doar pentru `https://localhost` si `capacitor://localhost` (potrivire exacta, `Vary: Origin`, fara `Allow-Credentials`, `ETag` expus), preflight 204 fara autentificare si inaintea limitei de cereri, antetele si pe 401/429; restul API-ului neschimbat (citirea ieftina trece prin CapacitorHttp, fara CORS). Lista de verificat dupa deploy prin tunel.

## 2026-11-28

- [2026-11-28 Erorile Torqa pe server: `/api/torqa/erori` v1](2026-11-28-erori-torqa.md) — erorile necapturate din Torqa (web, Android) se raporteaza deduplicate pe amprenta (calculata pe client) si stau intr-un fisier `uploads/torqa-erori/erori.json` (fara tabela, fara migrare, cel mult 500); `POST` (si cu tokenul de dispozitiv, doar scriere) numara, `GET` si `POST /<fp>/stare` doar cu tokenul de masina (`utils.DEVICE_TOKEN_WRITE_ONLY`); stari `nou` -> `in_reparat` (cu `job`, `job_la`) -> `inchis`; fara continut al lui Ion: mesaj <= 300, corp <= 4 KiB, camp in plus = 400; limite pe token (30 raportari/ora, 10 amprente noi/zi, peste = 429); o amprenta `inchis` care reapare intr-o versiune noua revine `nou`. Jobul din Knowledge pune cel mult 2 lucrari pe zi.

## 2026-11-26

- [2026-11-26 O alertă de livrare nu mai pomenește un material bifat](2026-11-26-materiale-bifa-alerte-la-get.md) — `GET /api/materiale` aliniază `livrare_dupa_start` / `livrare_aproape_start` cu bifele de acum (`materiale.realinia_alerte_start`, aceeași funcție ca la PUT, pe perioada din `rezumat.perioada`): articolul bifat iese din text și din `n`, alerta dispare când toate sunt bifate și revine când bifa se scoate, fără colectare nouă; doar cu `sursa.alerte = "server"`; GET nu scrie nimic și nu șterge taskuri.
- [2026-11-26 Statusurile impuse in baza: schema v48](2026-11-26-statusuri-impuse-in-baza.md) — sase triggere (`BEFORE INSERT` / `UPDATE OF status` pe `proiecte`, `tasks`, `global_tasks`) refuza orice status din afara `labels.PROJECT_STATUSES` (`pregatire`, `finalizat`) si `TASK_STATUSES` (`to_do`, `done`), inclusiv NULL; randurile vechi se strang la migrare si la fiecare pornire (`database.impune_statusurile`, proiectele ne-finalizate isi pierd `data_finalizare`); rutele de task traduc cheile vechi si dau 400 la necunoscut, restore-ul strange statusul din backup-urile vechi. Inchide E-015.

## 2026-11-25

- [2026-11-25 Bifa manuală pe materiale: `PUT /api/materiale/bifa`](2026-11-25-materiale-bifa.md) — Ion bifează în Torqa un articol `la_destinatie` sau `livrat` (sau `null` = scoate bifa) peste starea colectorului; bifa stă în `app_settings`, cheia `materiale_bife` (intră în backup, fără schemă), nu în snapshot, deci supraviețuiește colectărilor; `GET /api/materiale` pune `bifa` pe rând și, când bifa e peste colector, `stare`, `stare_colector`, `intarziat` false și ajustează `rezumat` (`pe_stare`, `intarziate`, `urmatoarea`); alertele de livrare calculate pe server la PUT nu mai includ articolele bifate; scrie și tokenul de dispozitiv (409 fără snapshot sau articol necunoscut). Codul: `blueprints/materiale.py`, `blueprints/materiale_alerte.py`.

## 2026-11-22

- [2026-11-22 Lista ascunsa `sistem`: taskurile sistemului nu ajung in Torqa](2026-11-22-lista-sistem.md) — coada lui Claude, rezultatele ei si amanarile „Revin: rezultatul lui Claude” stau in `global_tasks.sfera = 'sistem'`, o constanta (`database.LISTA_SISTEM`), nu un rand din `liste` si nu o migrare (schema ramane v47); `/api/sync/snapshot` le scoate cu subtaskurile lor, `/api/liste` si calendarul nu le arata, `?sfera=sistem` si `?sfera=toate` le dau scripturilor, lista nu se creeaza/modifica/sterge/ordoneaza, iar un task de sistem nu mai iese din ea (`PUT` cu alta sfera = 409, cu orice token). Codul: `blueprints/tasks.py`, `blueprints/sync.py`, `blueprints/liste.py`.
- [2026-11-22 Backlog-ul evolve în System: `/api/sistem` v1.3](2026-11-22-backlog-in-system.md) — snapshot-ul sursei `server` poate avea blocul `backlog` (itemii E-NNN deschiși, cel mult 300, `total` real), `GET /api/sistem` îl dă la nivelul de sus (`null` fără el) fără itemii cu închidere în așteptare; un item se închide prin `POST /api/sistem/decizie` cu id `backlog:E-NNN` și optiunile fixe `inchide-implementat|inchide-respins|inchide-duplicat` (nota în `text`, ≤400); corpul PUT urcă la 2 MiB; `ref` din fir: titlu ≤140, sursa ≤40. Codul: `blueprints/sistem.py`.
- [2026-11-22 Asistentul în Torqa: `/api/asistent` v1](2026-11-22-asistent-in-torqa.md) — registrul asistentului proactiv, acțiunile lui Ion pe itemi, firul de chat și tokenurile FCM stau în fișiere sub `uploads/asistent/` (fără tabelă, fără migrare); zece rute (șase ale asistentului, cu 403 pentru tokenul de dispozitiv; patru ale Torqa), mesajele lui Ion devin `nou` → `preluat` → `gata|eroare` (30 pe oră), push FCM HTTP v1 doar cu biblioteca standard (JWT RS256 semnat cu `pow`, fără dependență nouă), cu plafon de 10 s și erori în `push.erori`, nu 5xx; `FCM_SERVICE_ACCOUNT_FILE` lipsă = `motiv: fcm_neconfigurat`. Codul: `blueprints/asistent.py`, `blueprints/fcm.py`. **v1.1 (aditiv, aceeași zi):** `ref`/`tinta`/`alegere` pe mesajul lui Ion, `intrebare`/`asteapta` cu `optiuni`, răspunsul la întrebare scris atomic cu mesajul lui Ion (409 la al doilea), `PUT /api/asistent/prezenta/<masina>` și `masini` în `GET` (online 180 s, activ idle ≤ 900 s). **v1.2 (aditiv, aceeași zi):** `detalii` (Markdown, 1–65 536 de caractere după strip) la mesajul asistentului, `PUT/GET /api/asistent/fir/<id>/detalii` (PUT doar mașină/sesiune, `null` șterge, 404/409), `are_detalii` pe fiecare mesaj din `GET` și `fir/noi`; un fișier `uploads/asistent/detalii/<id>.md` per mesaj, atomic, scris și șters sub blocarea firului, deci mesajul scos la plafonul de 500 își pierde fișierul fără orfani (în afara backup-ului, ca restul). **v1.4 (aditiv, 2026-11-26):** `sugestii` (1–3 texte ≤40) pe mesajul asistentului `raspuns`/`info`, `[]` în rest; Torqa le arată ca butoane, apăsarea e un mesaj obișnuit al lui Ion cu `raspuns_la`. **v1.5 (aditiv, 2026-11-26):** `PUT /api/asistent/fir/<id>` `{text, titlu?}` rescrie pe loc mesajul `lucreaza` al asistentului (un mesaj de progres pe lucrare, nu trei notificări; rezultatul rămâne mesaj nou), doar mașină/sesiune, 404 / 409 (alt tip sau mesajul lui Ion), pune `actualizat` (null cât n-a fost editat, pe fiecare mesaj din `GET` și `fir/noi`), fără push, text identic nu rescrie firul. **v1.6 (aditiv, 2026-11-29):** `ref.tip` primește `task` și `proiect` (asistentul din orice ecran Torqa, cu taskul sau proiectul deschis ca referință; `mod: raspuns` rămâne doar la `decizie`), iar `GET /api/asistent` are `ref_tipuri` ca clientul să știe ce tipuri primește serverul (lipsă = doar tipurile din v1.1). **v1.7 (aditiv, 2026-11-29):** `pasi` (≤30 de `{unealta, eticheta}`) și `durata_s` pe răspunsurile `raspuns|info|rezultat`; `POST/GET /api/asistent/fir/<id>/oprire` (Stop: 202 idempotent pe mesajul lui Ion `nou|preluat`, 409 pe `gata|eroare`, `oprire_ceruta` în `GET` și `fir/noi`); `POST /api/asistent/atasamente` (JPEG, PNG, WebP, PDF după primii octeți, ≤10 MB, 20 pe oră) și `GET .../atasamente/<id>`, `atasamente` (1–4 id-uri) pe mesajul lui Ion, fișiere sub `uploads/asistent/atasamente/` care **nu se șterg încă**; `capabilitati` în `GET`. **v1.8 (aditiv, 2026-11-29):** conversația vocală cu Torq intră în același fir: `POST /api/asistent/fir/voce` `{conversatie, randuri:[{n, cine: ion|torq, text}]}` (1–50 de rânduri; `ion` → mesaj `gata` cu `sursa: voce`, pe care conducătorul nu-l preia, `torq` → `raspuns` al asistentului fără push), idempotent pe `(conversatie, n)`, 300 de rânduri pe oră (429), separat de cele 30 ale lui Ion; `sursa: voce` pe mesajul obișnuit al lui Ion (o cerere dată conducătorului); `conversatie` și `n` în `GET`; `voce` în `capabilitati`. **v1.9 (aditiv, 2026-11-29; etapa 1 din planul Torq):** `rev` pe fiecare mesaj + `?dupa=<rev>` (doar rândurile schimbate) și `ETag`/304 pe `GET /api/asistent`; `GET /api/asistent/evenimente` (SSE: mesaje noi sau schimbate, text live, registru/acțiuni schimbate; `Last-Event-ID`, mai multe fluxuri, doar sub gunicorn gthread, se închide la SIGTERM; `live/flux` rămâne); push FCM trimis dintr-un fir de fundal (coadă de 50; `push.motiv: in_coada`, rezultatul în `GET push.ultimele/erori`); limita de cereri pe identitate (mașină 600/min, dispozitiv, sesiune, anonim pe IP); `capabilitati` `delta`, `evenimente`. **v1.12 (aditiv, 2026-11-30; calculatorul lui Torq):** `blueprints/calculator.py`: `GET /api/asistent/calculator` (ultimul cadru din browserul lui Torq și starea preluării) și `.../cadru` (JPEG, ETag, 304), `POST .../preluare`, `.../preluare/bilet`, `.../predare` („Take over” / „Give back” din Torqa: bilet unic de 60 s cu doar sha256 pe disc, pornește și oprește `browser-preluare.service`, 403 pe tokenul de mașină, 409 `torq_lucreaza` cât rulează o tură, expirare la 15 minute cu o singură întrebare a lui Torq); `fir/noi` e `[]` cât Ion are browserul; cardul înghețat (`browser`) la sfârșitul turei (scos în v1.18); `eveniment` pe mesajul de predare (`parola_neimpartita` doar cu `PIF_CALCULATOR_RELEU_VERIFICAT=1`); serverul nu primește niciodată cadre de preluare; `capabilitati` `calculator`. Fără schemă. **v1.13 (aditiv, 2026-12-01; fișiere în fir în ambele sensuri):** `POST /api/asistent/atasamente` primește și GIF, xlsx, docx, pptx (ZIP cu membrii potriviți, fără macro-uri), Markdown, CSV și text UTF-8 (tot după octeți; HTML, SVG, executabile, ZIP necunoscut, UTF-8 invalid sau NUL: 415), păstrează numele curățat (≤120 de caractere, extensia după tip) în `atasamente/<id>.json` cu `sha256`, iar 201 poartă `nume` și `sha256`; `GET …/atasamente/<id>` dă `Content-Disposition` cu numele (`inline` pentru imagini, PDF, texte; `attachment` pentru xlsx/docx/pptx și cu `?descarca=1`), `GET …/atasamente/<id>/info` dă `{id, nume, tip, marime, sha256}`; mesajul asistentului (`cine: asistent`) primește `atasamente`, iar fiecare mesaj poartă `fisiere` `[{id, nume, tip, marime}]`; `capabilitati` `fisiere`. Fără schemă. **v1.14 (aditiv, 2026-12-05; „Da, chat unic”):** fiecare mesaj din fir poartă `loc` (`chat|lucru|activitate|sistem|idei`), hotărât de server la scriere după 9 reguli (Ion și `brief` → chat, `alerta` → sistem, răspunsul moștenește locul mesajului la care răspunde, liniile de progres → lucru, rezultatele necerute și `info` → activitate), sau trimis explicit de asistent (400 la valoare greșită; Ion e mereu chat); `GET /api/asistent?loc=chat,lucru` filtrează fereastra de 100; plafon pe loc (chat 500, restul 300); push neschimbat (doar cu `push` în corp); `capabilitati` `loc`; schema v50 (`asistent_fir.loc`, completat pe rândurile vechi la migrare). **v1.15 (2026-12-05; un singur browser, comun cu Ion):** pif-dashboard nu mai pornește și nu mai oprește nicio unitate (nu mai cheamă systemctl); Take over nu mai are `409 torq_lucreaza`, iar `fir/noi` nu mai e gol cât ține preluarea; `POST …/preluare` și `…/preluare/bilet` spun `releu_gata` (releul ascultă pe loopback; la `preluare`, 503 `releu_indisponibil` dacă nu); linia „m-am logat” din fir se scrie doar dacă `releu.json` arată cel puțin un cadru livrat telefonului. Fără schemă. **v1.16 (aditiv, 2026-12-05):** `GET`/`PUT /api/asistent/setari` `{reguli, liniste}` în `app_settings`, orele de liniște stocate bat `ASISTENT_LINISTE`; `capabilitati` `setari`. **v1.17 (aditiv, 2026-12-05):** `pasi` și `pasi_total` pe mesajul `lucreaza`, păstrate la editarea pe loc; `capabilitati` `pasi-lucru`. **v1.18 (scoatere, 2026-12-06):** cardul înghețat al browserului (v1.12) a plecat: sfârșitul turei nu mai copiază cadrul și nu mai pune `browser` pe mesaje; `cadru.jpg` și `browser.json` rămân pentru browserul viu. **v1.19 (aditiv, 2026-12-06):** atașamentele primesc și audio (wav, mp3, ogg, m4a) și video (mp4, webm), tot după octeți (`_tip_media`; QuickTime, Matroska, HEIF, AAC brut: 415), servite `inline` cu Range; 10 MB, 20 pe oră, ca înainte; Torqa le arată cu player. Fără capabilitate nouă, fără schemă.

## 2026-11-18

- [2026-11-18 Planul echipei din Gantt (SRP), doar citit](2026-11-18-gantt-srp.md) — serverul citește Gantt-ul „Project Plan” fără login (planId + secret în `uploads/echipa/sursa.json`, prin `PUT /api/echipa/sursa`, interzis tokenului de dispozitiv) și ține un snapshot normalizat la cel mult 15 minute, fără tabelă și în afara backup-ului; `GET /api/echipa` și cheia aditivă `echipa` din `/api/calendar` dau activitățile (capăt inclusiv) și avertizările `perioada_diferita`, `lipseste_in_dashboard`, `lipseste_in_srp`; secretul nu iese în răspuns, log sau erori. Amendament (brief 3, schema v47): citirea și scrierea cu Gantt-ul se fac o dată pe zi, L–V la 08:00, din jobul `POST /api/echipa/sincronizeaza` (sincronizare în trei căi față de o bază ținută în `implementari`: `srp_activitate_id`, `srp_sincron_start`, `srp_sincron_end`; scrie doar etapele lui Ion, cu protecție și conflict); citirile nu mai fac rețea; `echipa` primește `sincronizare` și `de_trimis`; `POST /api/echipa/trimite` rămâne imediat.

## 2026-11-17

- 2026-11-17 Contractul `/api/sistem` v1.2 (aditiv, etapa 4 a centralizării) — snapshot-ul unei surse poate avea `joburi` (`id`, `nume`, `stare`, `ultima`, `urmatoarea`, `detaliu`; cel mult 50), iar `GET /api/sistem` le dă pe fiecare mașină (`masini[].joburi`, `[]` fără ele); le trimit runner-ul de pe PC-uri și timerele de utilizator de pe laptop (Knowledge `tools/sistem-snapshot.py`), ca Torqa să arate ce rulează unde. Codul: `blueprints/sistem.py`.
- [2026-11-17 Mail Tasks judecă pe server](2026-11-17-mail-tasks-pe-server.md) — PC-ul urcă exportul Outlook la `PUT /api/mail/lot`; `mail-tasks.py server` (timer la 5 min pe laptop) rulează filtrul, Claude și taskurile, cu registrul pe server, și închide lotul cu `POST .../gata` (`ultima_rulare` doar la cod 0); lotul se șterge după rulare sau după 7 zile, dispozitivul n-are acces la `/api/mail/`.
- [2026-11-17 Alertele materialelor se calculează pe server](2026-11-17-materiale-alerte-pe-server.md) — la `PUT /api/materiale` cu `sursa.alerte = "server"`, `blueprints/materiale_alerte.py` calculează alertele, marcajele `fata_de_start` și rezumatul și creează taskurile direct în bază, cu id-urile colectorului (SHA-1, deci fără dubluri); fără flag, alertele trimise rămân ca înainte. Colectorul trimite `contract_data`, `linii_contract` și `sursa.utilizator`; pe PC rămân doar interogările.

## 2026-11-06

- [2026-11-06 Centralizatorul de materiale: snapshot-fișier la `/api/materiale`](2026-11-06-materiale.md) — colectorul de pe PC-ul de job (BC prin SQL-ul E100, E100, Outlook) urcă zilnic `PUT /api/materiale`; două fișiere în `uploads/materiale/` (curent și ultima zi anterioară, rotite doar la zi nouă, fără tabelă, în afara backup-ului), 409 la un snapshot mai vechi; câmpurile în plus se păstrează; `GET` dă marcajele (nou, mutat, cantitate, stare, dispărute), `termen_neregulat` pentru 1900-01-01 și 2030-12-31, `vechi` după o zi lucrătoare și numele proiectului din bază; dispozitivul doar citește. Pagina e în Torqa, cu brief separat.

## 2026-10-26

- [2026-10-26 Liste proprii (v46)](2026-10-26-liste.md) — tabela `liste` (Muncă și Personal fixe, plus cele create din Torqa); `global_tasks.sfera` se validează după tabelă, `/api/liste` e deschis tokenului de dispozitiv, `liste` intră în snapshot și backup; migrarea e aditivă, iar restore-ul pune la loc listele fixe.
- [2026-10-26 `proiecte.nr_oferta` (v45)](2026-10-26-nr-oferta.md) — oferta după care s-a dat comanda stă în coloana ei, separat de PO; completată o singură dată din primul `OF_..` din `nr_comanda`, care rămâne neschimbat.

## 2026-10-24

- [2026-10-24 Torqa web: fișierele care se reverifică sunt `private, no-cache`, iar versiunea nouă o aduce service worker-ul](2026-10-24-torqa-web-private-no-cache.md) — la reîncărcare, service worker-ul Angular servește build-ul vechi și îl aduce pe cel nou abia pentru a doua reîncărcare (de aici Ctrl+Shift+F5); Cloudflare înlocuia `no-cache` cu `max-age=14400` pe `.js`/`.css`/`.ico` nehash-uite, așa că acestea primesc `private, no-cache`. Fără rută de versiune nouă: service worker-ul are deja `ngsw.json`.

## 2026-10-19

- [2026-10-19 Calendarul Outlook al lui Ion ajunge în Torqa printr-un snapshot-fișier](2026-10-19-calendarul-outlook.md) — un script de pe PC-ul de job citește Outlook prin COM (fără Graph, fără consimțământ de admin) și urcă la 15 min `PUT /api/outlook/calendar`; snapshot-ul stă în `uploads/outlook/calendar.json` (atomic, fără tabelă, fără migrare, în afara backup-ului), iar `GET /api/calendar` primește cheia aditivă `outlook` (`null` fără snapshot sau cu fișier corupt). Tokenul de dispozitiv nu scrie.

## 2026-10-15

- [2026-10-15 Etapa 3 din Torqa: taskuri ancorate de perioadă, șabloane, starea proiectului, recurență de la finalizare (v44)](2026-10-15-etapa3-ancore-sabloane-stari.md) — `tasks.implementare_id` + `decalaj_zile`: perioada mutată își mută taskurile nefăcute (zile calendaristice, `updated_at` nou), un termen schimbat de mână desface ancora, copia recurentă nu o moștenește; tabela `sabloane` (JSON validat) și jurnalul `stari_proiect` (`stare_curenta` în `/api/proiecte`); `recurenta_baza` `scadenta`|`finalizare`; `recurenta` din afara `''|zilnic|saptamanal|lunar` dă 400. Backup: `implementari` înaintea lui `tasks`.

## 2026-10-10

- [2026-10-10 Limita de PIN comună, `.map` cu login, CSRF doar pentru Bearer valid, `PIF_UPLOAD_FOLDER`](2026-10-10-limita-de-pin-comuna-map-csrf-upload.md) — limita de 5 încercări / 5 min stă într-un fișier SQLite separat lângă bază (`<PIF_DB_PATH>.ratelimit`, `ratelimit.py`), comun celor 2 workeri și păstrat peste redeploy, fără schemă; `*.map` din `/torqa/` dau 401 fără sesiune; `csrf.py` sare doar pentru un Bearer valid; `PIF_UPLOAD_FOLDER` (implicit `uploads/`). Închide E-289 și E-004.

## 2026-10-03

- [2026-10-03 Curățenie după retragere: dispozitivul și vault-ul, rute anonime, IP-ul clientului, CSP, restore](2026-10-03-curatenie-dupa-retragere.md) — tokenul de dispozitiv citește din vault doar notele din `vault_folder` de proiect (altfel 403) și nu scrie nicio notă (regula pe metodă, `device_token_denied`); scoase cele două previzualizări de import fără login, cu `scripts/parse_params/`, și rutele fără apelant (`/api/clienti*`, `/api/agenda/*`, `/api/search`, `/api/export/pdf`); `CF-Connecting-IP` se crede doar de la un proxy de încredere (`PIF_TRUSTED_PROXIES`, implicit loopback); `canal` obligatoriu la urcarea APK-ului; CSP implicit fără surse externe și fără `unsafe-inline` (nonce, pagini fără nimic inline); restore-ul ia coloanele din schemă (pierdea `data_finalizare`, `vault_folder`, `notify_on_complete`, `ora`, `data_start`, `progres`, `is_milestone`), formatul backup-ului neschimbat. Rămas deschis: dispozitivul își poate scrie singur `vault_folder`.
- [2026-10-03 Retragerea interfeței vechi: serverul rămâne doar backend-ul Torqa](2026-10-03-retragerea-interfetei-vechi.md) — SPA-ul Svelte cu `static/dist/`, calculatorul `/calc` (cu `/api/me`, `/docs`, PDF.js), planul de departament și notificările push pleacă; `/` duce la `/torqa/`, iar `/service-worker.js` servește un worker fără `fetch` care șterge cache-urile vechi (nu `ngsw:`), se dezînregistrează și reîncarcă ferestrele din afara `/torqa/`. Baza nu se atinge (`push_*` rămân, backup-ul le exclude); verificatoarele rămân patru, fără browser; restaurare din eticheta `inainte-de-retragere`.

## 2026-10-01

- [2026-10-01 Torqa web pe același server și canal propriu pentru APK-ul Torqa](2026-10-01-torqa-web-si-canalul-apk.md) — build-ul web Angular se **urcă** (`POST /api/torqa/web/upload`, zip, doar tokenul de mașină, refuzat dispozitivului), nu stă în git: `uploads/torqa-web/<versiune>/` + pointer `current` rescris cu `os.replace`, live + 2 anterioare. La `/torqa/` documentul cere sesiune (redirect la `/login?next=/torqa/`), fișierele nu și nu ating sesiunea (altfel `Vary: Cookie` le scoate din cache). CSP propriu, găsit cu Chromium pe build-ul real. Service worker-ul dashboardului nu mai atinge `/torqa/*`, `X-Torqa` și cache-urile `ngsw:` (cel vechi le ștergea la fiecare deploy). `canal=pif|torqa` pe rutele APK (gol sau necunoscut = 400); `next` validat la login; `<base href>` verificat la urcare.
- [2026-10-01 Torqa: imaginea completă și tokenul de dispozitiv](2026-10-01-torqa-imagine-si-token-dispozitiv.md) — `GET /api/sync/snapshot` dă tot (proiecte, taskuri și cele făcute cu `viu`, subtaskuri, globale din ambele sfere) într-o cerere; ce lipsește s-a șters (ștergerile sunt definitive, fără schemă nouă). Bifarea unui recurent naște apariția pe server, Torqa trimite doar „done”. `PIF_DEVICE_TOKEN` pentru Torqa, refuzat pe restore, backup, admin, deploy, upload APK și cheia vault-ului.

## 2026-09-28

- [2026-09-28 Verificatoarele: un banc, trei trepte, teste unitare](2026-09-28-verificatoarele-un-banc-si-trei-trepte.md) — `scripts/banc.py` (server, baza, context, deget, raport, iesire 0/1/2) sub toate auditurile cu browser; `scripts/verifica.py --rapid|--poarta|--complet` e singura lista, poarta o importa; `test_suite` pe server propriu; `teste/` (unittest) + JS; asteptari pe conditie (inclusiv arcurile JS, `window.__arcuri`); `smoke_ui --esantion` in poarta. Testele noi au gasit un index pierdut de migrarea v19 si o gaura in garda de URL din markdown.
- [2026-09-28 Sugestii de proiect; proiectul închis trimite ce adaugi după](2026-09-28-sugestii-proiect-si-proiectul-inchis.md) — foaia de adăugare propune proiecte din orice cuvânt de ≥3 litere (nume, cod, client, locație), din TOATE proiectele; cuvântul prezent în >3 proiecte tace. Pe Astăzi / picker / Calendar, un proiect finalizat trimite doar taskurile adăugate după închidere și de la 2026-09-28 (`TASK_PROIECT_VIU`) — cele vechi, inclusiv „De trimis PV", rămân neatinse.

## 2026-08-26

- [2026-08-26 Planificatorul scos, ziua întreagă în Calendar](2026-08-26-planificatorul-scos-ziua-intreaga.md) — `/plan` și `/api/plan` au plecat; panoul zilei capătă lista taskurilor scadente (o listă, nu o vedere). Ordinea contează: întâi panoul, apoi ștergerea — altfel „Liber." rămânea scris peste zile cu treabă. Invalidările de cache s-au MUTAT pe `/api/calendar`, nu s-au șters.

## 2026-08-24

- [2026-08-24 Scara de mișcare Apple](2026-08-24-scara-de-miscare-apple.md) — 5 trepte (90/150/300/700/900ms), model WWDC 2023–2025; modal 700/500ms cu scale(.9) și blur(7px); pagini 900ms cu translateX+scale; taskuri 1100ms sosire / 800ms plecare; `--dur-slow` (0.28→0.9) auditat peste toți consumatorii

## 2026-08-23

- [2026-08-23 Bară laterală în loc de dock, pe desktop](2026-08-23-bara-laterala-in-loc-de-dock.md) — peste 768px navigația e o coloană fixă de 220px care împinge conținutul, iar antetul dispare (marca/tema/rețeaua urcă în ea); pe telefon dockul rămâne neatins. `--dock-h` e scris de componenta montată, `--header-height` devine 0 pe desktop, deci cele 15 socoteli de geometrie se repară singure. Plus `scripts/audit_contrast.py`: contrastul nu mai e verificat de nimeni.

## 2026-08-22

- [2026-08-22 Pornirea rece se filmează](2026-08-22-pornirea-rece-se-filmeaza.md) — `screenrecord` pe telefon, lansat prin atingere reală; `-vf fps=N` inventează cadre (extrage cu `-vsync 0`); splashul e o FEREASTRĂ a sistemului până la ieșire, deci voalul propriu trebuie ridicat `bringToFront`; un `<vector>` gol face Android să pună pictograma aplicației.

## 2026-08-21

- [2026-08-21 Verifică instrumentul înainte de subiect](2026-08-21-verifica-instrumentul-inainte-de-subiect.md) — trei din patru „defecte" de pe mobil erau ale sondei; `:active` nu se vede prin atingere sintetică, orice regulă CSS are `cssRules` truthy, iar un control care răspunde sub 25 ms nu are nevoie de semn de apăsare.
- [2026-08-21 Mișcarea din Taskuri: reparație de fond, după cercetare](2026-08-21-miscarea-din-taskuri-reparatie-de-fond.md) — trei cauze reale: CSS-ul anima 220 ms după o redimensionare pe care `SystemBars` (Capacitor) o face deja într-un cadru; rândul care pleacă anima layout (acum iese din flux); `audit_design` dădea aviz fals (extins la `animation` și `lib/**/*.js`).
- [2026-08-21 O actualizare gata de aplicat nu mai poate fi pierdută](2026-08-21-actualizarea-nu-se-mai-pierde.md) — `oferaDacaAsteapta(reg)` re-oferă toastul la pornire, la revenire și din 15 în 15 minute cât timp există un worker în `waiting` (răsuflare de 3 minute); aplicarea rămâne decizia utilizatorului.
- [2026-08-21 Foaia de creare redevine o foaie normală de jos](2026-08-21-foaia-de-creare-e-o-foaie-normala.md) — creare și „Proiect nou" = foi de jos ca detaliile taskului (DUR_SLOW 280, `--ease`); focusul vine după ce foaia s-a așezat, deci tastatura urcă a doua; forma „pagină" (`DUR_PAGINA`, `--scrim-plin`) ștearsă.
- [2026-08-21 Deschidere vâscoasă, butoane proeminente, aterizare cu inel, swipe curat](2026-08-21-modal-vascos-fab-aterizare.md) — val de reglaje pe mobil; deschiderea vâscoasă a modalului de creare a fost înlocuită în aceeași zi de „Foaia de creare redevine o foaie normală".
- [2026-08-21 Foile cu tastatura: o singură sosire](2026-08-21-foile-cu-tastatura-o-singura-sosire.md) — tastatura se PREVEDE (înălțimea știută, pusă pe `<html>` înainte de randare), o singură sursă `--kb` (editorul nu mai fixează bare), clicul de la ridicarea degetului nu e al foii, foaia taskului cu schelet în ≤120 ms, taskul din proiect în foaie/panou. Audit nou: `audit_tastatura.py`.

## 2026-08-17

- [2026-08-17 Handoff „Rafinare mobil": ce s-a luat, ce s-a respins](2026-08-17-handoff-rafinare-mobil-triaj.md) — auditul de 31 de interacțiuni descria PROTOTIPUL: 10 din 17 „rupturi" erau deja reparate în cod. Luat: `--ease-iesire` (ieșirea accelerează, nu frânează) + trecerea lină de temă. Respins: pragul fix de 118px și două curbe în plus. Apăsarea lungă, respinsă întâi, a fost livrată în paralel de altă sesiune — cu obiecția rezolvată, nu ignorată.

## 2026-08-15

- [2026-08-15 Sfera se comută cu degetul, pe toată pagina](2026-08-15-sfera-gest-toata-pagina.md) — gestul de sferă urcă de pe bara de 46px pe `.page`; excepția: un gest pornit pe un rând rămâne al rândului.
- [2026-08-15 Banda de pregătire a plecat din Planificator](2026-08-15-banda-pregatire-plecat.md) — obiectul derivat „pregătire" scos de pe pistă; faza `pregatire` a unei perioade reale rămâne.
- [2026-08-15 Taburile din pagina de proiect](2026-08-15-taburi-proiect-deschidere.md) — a cincea eroare de măsurare din aceeași familie: Svelte 5 rulează tranzițiile prin Web Animations, deci `animationstart` nu le vede.
- [2026-08-15 Perioada e o șină la baza rândului](2026-08-15-perioada-sina-baza-randului.md) — perioada devine șină de 4px la baza rândului cu pastilă la cap; taskul rămâne reper de o zi. 0 text tăiat pe toate cele cinci orizonturi.
- [2026-08-15 Comutarea sferei nu e o schimbare de pagina](2026-08-15-comutarea-sferei-nu-e-navigare.md) — sfera trăiește în interogare, deci comutarea naviga; acum schimbă starea fără să reîncarce pagina.
- [2026-08-15 Șapte variante de mișcare, alese de Ion din simulări](2026-08-15-sapte-variante-de-miscare.md) — separarea Material 3 `spatial` (are voie să depășească) vs `effects` (niciodată): tokenurile `--dur-arc` / `--ease-arc`.
- [2026-08-15 Contorul de pași se întoarce pe rând](2026-08-15-contor-pasi-pe-rand.md) — ridică interdicția E1: inel + fracție lângă titlu, în toate cele patru liste; fără culoare, fără mono.
- [2026-08-15 Ganttul din pagina de proiect a plecat, cu tot cu server](2026-08-15-gantt-proiect-sters.md) — tabul „Gantt" devine „Perioade"; rutele rămase fără cititor au fost șterse odată cu el.
- [2026-08-15 „Avem un răspuns" nu e „avem rânduri"](2026-08-15-raspuns-gol-vs-fara-raspuns.md) — garda `loading && items.length === 0` confunda „încă n-am primit nimic" cu „răspunsul e gol".
- [2026-08-15 Memoria supraviețuiește repornirii (local-first)](2026-08-15-memoria-supravietuieste-repornirii.md) — cache persistat, ca pagina să se deschidă cu date vechi în loc de schelet.

## 2026-08-14

- [2026-08-14 Ce se animă pe telefon, inventariat din `getAnimations()`](2026-08-14-inventar-animatii-telefon.md) — `transition: background` e o capcană în 21 de locuri: prescurtarea animează și `background-image`, și `background-position`.
- [2026-08-14 „Apare scheletul?" era întrebarea greșită](2026-08-14-rama-fara-continut.md) — ce se vedea nu era schelet, era rama paginii noi fără conținut.
- [2026-08-14 Pornirea pe telefon și scheletele rămase](2026-08-14-pornirea-pe-telefon-schelete.md) — localhost minte: auditul pe `127.0.0.1` nu reproduce ce vede telefonul.
- [2026-08-14 Schimbarea de tab: trei animații au devenit una](2026-08-14-schimbarea-de-tab.md) — la fiecare apăsare se jucau trei animații de intrare peste aceiași pixeli; și datele nu mai mor cu componenta.
- [2026-08-14 „APK-ul e semnat" nu înseamnă „cu cheia bună"](2026-08-14-apk-semnat-cu-cheia-buna.md) — autoritatea e amprenta pinuită din `scripts/build-apk.ps1`, nu `apksigner verify`.
- [2026-08-14 Handoff „interacțiuni, modale și mișcare" (T1–T17)](2026-08-14-handoff-interactiuni-modale.md) — `stiva.varf++` chemat dintr-un `$effect` = buclă (citire + scriere a aceleiași stări reactive).

## 2026-08-10

- [2026-08-10 Integrarea Google Calendar a plecat de tot (v40)](2026-08-10-google-calendar-sters-v40.md) — blueprint, rute, cele patru situri de sincronizare și cheile din DB; rămâne doar feedul `.ics`.

## 2026-08-08

- [2026-08-08 Redesign complet: oțel, Gabarito, o singură axă de culoare](2026-08-08-redesign-otel-gabarito.md) — accentul amber pleacă, culoarea devine stare; ~25 de nume vechi de token rămân ALIASURI; Gabarito + DM Mono; elevația se citește din umbră.
- [2026-08-08 Planificator: înălțimea vine din împachetare](2026-08-08-planificator-inaltime-impachetare.md) — `packRows` măsoară bara PLUS titlul care iese din ea; antetul e grosier peste fin (săptămâni peste zile).
- [2026-08-08 Un singur editor pentru toate câmpurile lungi](2026-08-08-editor-unic-campuri-lungi.md) — `EditorLung.svelte`: închiderea COMITE, cu „Anulează" în toast; nu există buton care aruncă.
- [2026-08-08 Fereastra de notificări: patru reglaje](2026-08-08-fereastra-notificari.md) — reglajele sunt ale REGULII, nu ale canalului, deci se arată și pe web; comutatorul „scadente" chiar comută ceva.
- [2026-08-08 Perioada se întinde, iar vecinul se dă la o parte](2026-08-08-perioada-se-intinde-vecinul-se-muta.md) — același `loc|client` = alipire, altfel vecinul e împins cu o zi lucrătoare, propagat; pe telefon gestul e oprit.
- [2026-08-08 Android: fără rețea, barele sistemului, plecarea pe teren](2026-08-08-android-fara-retea-bare-plecare.md) — `errorPath` local, bare transparente, și alarma de plecare pe canal propriu, fără butoane.

## 2026-08-07

- [2026-08-07 Acasă își spune ziua; docul nu mai pierde trei rute](2026-08-07-acasa-ziua-si-docul.md) — salutul stătea în bara ascunsă sub 768px, deci pe telefon nu scria nicăieri ce zi e.
- [2026-08-07 Tipografia: șase trepte și o regulă de familii](2026-08-07-tipografie-sase-trepte.md) — 8 trepte, 4 greutăți, 7 trackinguri reduse la o scară; regula „dacă textul se poate traduce, nu e mono". (Scara a fost rescrisă pe 2026-08-08.)
- [2026-08-07 O excepție care nu se potrivește e mai rea decât una lipsă](2026-08-07-exceptie-de-audit-care-nu-se-potriveste.md) — `ACCEPTATE` din `audit_mobil.py` se potrivește pe SUBȘIR; cheia rămăsese pe vechiul selector.
- [2026-08-07 Un gest = un verb; gestul duce la ALEGEREA zilei](2026-08-07-gest-un-verb-alegerea-zilei.md) — stânga execută un verb în loc să deschidă un panou de acțiuni; verbul e un date picker, nu „mâine".
- [2026-08-07 Subtaskul: atingerea bifează, glisarea șterge, undo peste tot](2026-08-07-subtask-atingere-glisare-undo.md) — cea mai mare țintă făcea lucrul cel mai rar (redenumirea); acum redenumirea e pe apăsare lungă.
- [2026-08-07 Grila de proiecte: culoarea rămâne doar pe ce variază](2026-08-07-grila-proiecte-culoarea.md) — tipul PIF/Service avea două culori pentru același fapt în aceeași pagină; acum nu mai are fill.
- [2026-08-07 Modalul se deschide cu datele în mână](2026-08-07-modal-cu-datele-in-mana.md) — caseta se dimensiona pe lista goală și sărea 146px; plafon de 250ms + schelet; `scale` trece pe `--ease`.
- [2026-08-07 Taskurile de proiect se grupează după termen](2026-08-07-taskuri-proiect-grupate-pe-termen.md) — era singura listă care nu grupa, deci un restant putea sta al patrulea.
- [2026-08-07 Tura 13: mișcarea nu se reinventează, se pune unde lipsea](2026-08-07-tura13-miscare-unde-lipsea.md) — patru locuri neprinse: deschiderea paginii, schimbarea lunii, panoul zilei, benzile din planificator.
- [2026-08-07 Perioadele se trag cu mâna (pointer events, nu HTML5 DnD)](2026-08-07-perioade-trase-cu-mana.md) — HTML5 DnD nu declanșează la deget, nu poate exprima redimensionarea; ziua APUCATĂ e cea care ajunge sub cursor. (Răsturnat parțial pe 2026-08-08: la deget gestul e oprit.)
- [2026-08-07 Cheia VAPID: RAW, nu PEM](2026-08-07-cheia-vapid-raw.md) — `py_vapid.from_string` cere fix 32 de octeți, deci orice PEM crapă înainte de orice trimitere.
- [2026-08-07 Severitatea pleacă de pe muchie](2026-08-07-severitatea-pleaca-de-pe-muchie.md) — muchia colorată de 3px purta cinci înțelesuri și distingea două; severitatea trece pe inelul bifei + textul termenului.
- [2026-08-07 Mișcarea: o curbă, un ceas, o adâncime](2026-08-07-miscarea-o-curba-un-ceas.md) — tranzițiile Svelte nu foloseau `--ease` (erau liniare); bifarea aștepta un `setTimeout` în loc de `transitionend`.
- [2026-08-07 Panoul taskului se deschide cu datele în mână](2026-08-07-panoul-taskului-cu-datele-in-mana.md) — `slide` măsoară o singură dată, la primul cadru, deci măsura starea „Se încarcă…".
- [2026-08-07 „S-a făcut" e despre PERIOADĂ, nu despre proiect (v39)](2026-08-07-s-a-facut-e-despre-perioada-v39.md) — butonul din panoul zilei închidea proiectul; acum scrie `implementari.confirmata`.
- [2026-08-07 Notificări push: o notificare PER TASK](2026-08-07-push-o-notificare-per-task.md) — task personal, deschis, fără termen, mai vechi de 2 zile → o notificare cu „Făcut"/„Azi" pe ea.
- [2026-08-07 Poarta de verificare dădea un verdict FALS](2026-08-07-poarta-verdict-fals.md) — `shutil.which` vede doar PATH-ul moștenit, deci `npm` „nu exista"; trei cauze în lanț.
- [2026-08-07 Unde stau Node și Playwright pe mașina asta](2026-08-07-unde-stau-node-si-playwright.md) — node e portabil, în `~\Tools\`, doar în PATH-ul de utilizator din registru.
- [2026-08-07 `test_suite.py` crăpa pe Windows înainte de orice test](2026-08-07-test-suite-encoding-windows.md) — `Path.read_text()` fără `encoding` cade pe cp1252 la prima ghilimea românească.

## 2026-08-04

- [2026-08-04 Sfera nu e filtru: comutator segmentat, nu chip-uri](2026-08-04-sfera-nu-e-filtru.md) — sfera schimbă ÎN CE LUME ești; filtrul alege ce subset vezi din ea.
- [2026-08-04 Butonul Google nu mai e chip](2026-08-04-buton-google-iconita-fantoma.md) — o acțiune de setări era desenată ca un filtru: aceeași haină pentru lucruri diferite.
- [2026-08-04 Credențialele Google se pot lipi din UI](2026-08-04-credentiale-google-din-ui.md) — secretele nu circulă prin chat și sesiunile remote n-au SSH; `PUT /api/google/credentials`. (Plecat cu v40.)
- [2026-08-04 Google Calendar API: push instant pentru taskuri personale](2026-08-04-google-calendar-api.md) — OAuth server-side + sincronizare la creare/editare/ștergere. (Plecat cu v40.)
- [2026-08-04 Taskuri personale: `global_tasks.sfera` (v38), nu tabelă nouă](2026-08-04-sfera-taskuri-personale-v38.md) — o tabelă separată ar fi dublat recurența, subtaskurile și CRUD-ul; fiecare interogare trebuie să filtreze.

## 2026-07-31

- [2026-07-31 HERMES.md șters + runda de design ca sistem](2026-07-31-hermes-sters.md) — briefingul agentului Hermes iese; partea de design devine secțiune în CLAUDE.md.
- [2026-07-31 Mișcarea la standardul gestului: `sosire` + `--ease-spring`](2026-07-31-sosire-si-ease-spring.md) — inventar de mișcare; două lipsuri, ambele la sosirea rândurilor.
- [2026-07-31 Aprofundarea consolidării: stările, nu doar suprafața](2026-07-31-consolidare-starile.md) — metoda: taie serverul (500) sub fiecare pagină și fotografiază ce rămâne.
- [2026-07-31 Consolidare UI/UX: unde s-a abătut codul de la propriile reguli](2026-07-31-consolidare-abateri-de-la-reguli.md) — șapte abateri măsurate contra `tokens.css`, niciuna cu vreo eroare aruncată.
- [2026-07-31 Dock-ul pe telefon: ținte de 56px și ascundere la derulare](2026-07-31-dock-telefon-56px.md) — modelul barei de adresă din browser.
- [2026-07-31 Dock-ul ține CINCI lucruri pe telefon](2026-07-31-dock-cinci-lucruri-pe-telefon.md) — și o rută scoasă din navigație trebuie să rămână cu un drum.
- [2026-07-31 Glisarea spre dreapta își spune intenția din primul milimetru](2026-07-31-glisarea-isi-spune-intentia.md) — problema nu era culoarea, era MOMENTUL în care apare semnalul.

## 2026-07-30

- [2026-07-30 Culoarea unui proiect era o proprietate a PAGINII](2026-07-30-culoarea-e-a-proiectului.md) — aceeași lucrare avea o culoare în Calendar și alta în Planificator; paleta se re-rezolvă, nu se ajustează pe bucăți.
- [2026-07-30 Rândul bifat pleacă vizibil](2026-07-30-randul-bifat-pleaca-vizibil.md) — animația e cinci linii; drumul până la ea a scos două capcane Svelte care o suprimau în tăcere.
- [2026-07-30 Trecere de meșteșug pe rândul de task](2026-07-30-mestesug-rand-de-task.md) — o singură axă de culoare, și cod care nu se putea randa.
- [2026-07-30 Marginea din stânga a rândului de task, și invariantul „azi"](2026-07-30-marginea-din-stanga-si-azi.md) — pe 375px titlul începea la x=96, un sfert din ecran, pe fiecare rând.
- [2026-07-30 Lista de taskuri e o listă DE FĂCUT](2026-07-30-lista-de-facut.md) — gruparea la CITIRE pe termen (Restante → … → Fără termen), termen scris relativ, adăugare + planificare într-un singur gest.
- [2026-07-30 A doua trecere pe telefon: măsurată, nu privită](2026-07-30-a-doua-trecere-pe-telefon.md) — patru reguli scrise pentru telefon care nu se aplicau nici pe telefon; naște `audit_mobil.py`.
- [2026-07-30 Rândul de task pe telefon: o linie + glisare](2026-07-30-rand-task-pe-telefon.md) — `lib/glisare.js` ca acțiune Svelte refolosită de toate listele; Planificatorul își recapătă timpul.
- [2026-07-30 Aplicația pe telefon: „fără compromisuri"](2026-07-30-aplicatia-pe-telefon.md) — audit automat pe fiecare rută la 375×812 și 360×740; headerul „sticky" nu se lipise niciodată.
- [2026-07-30 Trei câmpuri scoase din formularul de proiect (v36)](2026-07-30-trei-campuri-scoase-v36.md) — `nr_contract`, `pm`, `data_incepere`; ultima dubla prima perioadă, deci banda se calculează din perioade.
- [2026-07-30 O perioadă de mai multe zile e UN element](2026-07-30-perioada-un-singur-element.md) — nu N bucăți: benzi peste celule cu `grid-column: span`, nume scris o dată pe felie de săptămână.
- [2026-07-30 Un proiect închis se oprește în ziua ÎNCHIDERII](2026-07-30-proiect-inchis-ziua-inchiderii-v35.md) — reperul e `data_finalizare` (v35), nu ziua în care te uiți; tăierea e doar la citire.

## 2026-07-27

- [2026-07-27 Calendarul, în locul celor trei liste](2026-07-27-calendarul-in-locul-listelor.md) — o întrebare spațială („unde sunt marți") primea trei liste de text; și cum arată o zi: o bară per lucrare, bandă stabilă, antet de înălțime fixă.
- [2026-07-27 Două perioade, zero deadline-uri (v30)](2026-07-27-perioade-nu-deadline-v30.md) — deadline-ul pleacă (2 proiecte din 18 îl aveau); în loc, `implementari.faza` și `urmatoarea`.
- [2026-07-27 Restrângere de scop (v28)](2026-07-27-restrangere-de-scop-v28.md) — dashboard-ul nu mai dublează wiki-ul: `parametri_master`, `fault_codes`, `echipamente`, `atasamente` șterse.
- [2026-07-27 Date calendaristice (v29)](2026-07-27-date-calendaristice-v29.md) — nu stocăm niciodată o dată pe care nu o putem citi; `norm_date()` la granița scrierilor, `probleme[]` la citire.
- [2026-07-27 Proprietatea suprafețelor de planificare](2026-07-27-proprietatea-suprafetelor.md) — Calendar = perioadele, Planificator = taskurile, ProjectDetail = ambele; vocabularul perioadă vs termen.
- [2026-07-27 Două statusuri de proiect (v31)](2026-07-27-doua-statusuri-proiect-v31.md) — `in_asteptare`, `blocat`, `anulat` erau în cod și pe zero rânduri; rămân `pregatire` și `finalizat`.
- [2026-07-27 Cod scos pentru că nu putea fi folosit (v32)](2026-07-27-cod-scos-v32.md) — `tasks.faza` era o funcție pe jumătate (nicio formă n-o putea seta); `GET /api/dashboard/home` rămăsese fără cititor.
- [2026-07-27 Un task are O SINGURĂ dată (v33)](2026-07-27-un-task-o-singura-data-v33.md) — `data_planificata` pleacă; a pune un task pe azi = a-i da termenul de azi.
- [2026-07-27 Taskul e făcut sau nu (v34)](2026-07-27-task-facut-sau-nefacut-v34.md) — statusul era deja mort, prioritatea era saturată (54% „urgent"); severitatea se citește din termen.
- [2026-07-27 Planul de departament (`/departament`)](2026-07-27-planul-de-departament.md) — plan extern încorporat, nu importat; cheia de acces stă în `app_settings`, niciodată în git.

## 2026-07-15

- [2026-07-15 Taskuri = repere cu etichetă](2026-07-15-taskuri-repere-cu-eticheta.md) — taskurile lui Ion sunt aproape toate de o zi, deci pe luni întregi barele deveneau dungi de 3px.
- [2026-07-15 Gantt per-proiect refăcut ca listă read-only + timeline](2026-07-15-gantt-proiect-lista-readonly.md) — taskurile se gestionează în tabul Taskuri, fără procentaje. (Ganttul a plecat de tot pe 2026-08-15.)
- [2026-07-15 Gantt per-proiect simplificat (calm by default)](2026-07-15-gantt-proiect-calm-by-default.md) — toggle „Avansat" ascunde uneltele PM. (Ganttul a plecat de tot pe 2026-08-15.)

## 2026-07-03

> Epoca Gantt + prima construcție a Planificatorului și a dock-ului. Aproape tot ce descriu
> fișierele de mai jos a fost desfăcut între timp (Ganttul de proiect a plecat pe 2026-08-15,
> autohide-ul dockului pe 2026-07-31, exporturile odată cu Ganttul). Se păstrează pentru
> raționament, nu ca descriere a aplicației de azi.

- [2026-07-03 Perioade de implementare pe Planificator + fix Gantt empty-state](2026-07-03-perioade-pe-planificator.md) — o perioadă pe un proiect fără taskuri nu se vedea deloc.
- [2026-07-03 Perioade de implementare per proiect (Site / Sediu EGB)](2026-07-03-perioade-implementare-per-proiect.md) — naște tabela `implementari` (schema v26), separată de taskuri.
- [2026-07-03 Gantt de proiect: cele 4 îmbunătățiri + faze](2026-07-03-gantt-imbunatatiri-si-faze.md) — logo + semnătură în PDF, drag/resize, grupare pe faze (WBS).
- [2026-07-03 Excel Gantt real, nu tabel + grilă](2026-07-03-excel-gantt-real.md) — coloane pe ZI, bandă de lună merged deasupra.
- [2026-07-03 Gantt fazele 3 și 4: dependențe cu săgeți + export](2026-07-03-gantt-faza3-si-faza4.md) — săgeți SVG peste corpul graficului, creare prin link-mode.
- [2026-07-03 Gantt faza 2: view-ul (tab în ProjectDetail)](2026-07-03-gantt-faza2-view.md) — layout two-pane GanttProject-style.
- [2026-07-03 Gantt faza 1: schema + backend](2026-07-03-gantt-faza1-schema.md) — fundația (schema v24): start/sfârșit, progres, dependențe, milestones.
- [2026-07-03 FIX export PDF Planificator: pagină albă + portrait](2026-07-03-fix-export-pdf-planificator.md) — A4 portrait ≈ 794px cade sub breakpointul care ascunde graficul.
- [2026-07-03 Planificator: export PDF + rail „Backlog" + drag-to-schedule](2026-07-03-planificator-export-pdf-backlog.md) — export = print-to-PDF client, nu reportlab.
- [2026-07-03 Planificator: orizonturi lungi + coloane adaptive](2026-07-03-planificator-orizonturi-lungi.md) — 7/14/30/90/180 zile; sub 31z pe zi, sub 92z pe săptămână, altfel pe lună.
- [2026-07-03 Planificator faza 2: drag & drop pe swimlane](2026-07-03-planificator-faza2-drag-drop.md) — corpul barei mută spanul, marginile mută o muchie.
- [2026-07-03 Feature nou „Planificator" (swimlane operațional 14 zile)](2026-07-03-planificator-feature-nou.md) — ales de Ion dintre 3 schițe de Gantt; ruta `/plan`.
- [2026-07-03 Dock FIX pe mobil (fără autohide)](2026-07-03-dock-fix-mobil.md) — pe touch dockul e mereu vizibil; se ascunde doar cât e deschisă tastatura.
- [2026-07-03 Verificare mobil + fixuri](2026-07-03-verificare-mobil.md) — trecere Playwright la 390px pe toate paginile.
- [2026-07-03 Două bug-uri în agenda „Astăzi"](2026-07-03-bug-uri-agenda-astazi.md) — amânarea seta doar data de plan, lăsând termenul în trecut → task veșnic restant.
- [2026-07-03 P5 consistență design](2026-07-03-p5-consistenta-design.md) — glifele Unicode înlocuite cu Lucide/SVG.
- [2026-07-03 P6 calitate/UX](2026-07-03-p6-calitate-ux.md) — ErrorState + retry pe listele care înghițeau erorile și arătau fals „gol".
- [2026-07-03 Șters backend Checklist PIF + Template-uri + Hermes AI](2026-07-03-sters-checklist-template-hermes.md) — backend complet fără niciun UI în SPA.
- [2026-07-03 Faza 2 quick-wins, batch 2](2026-07-03-quickwins-batch2.md) — B3/B4/B5/B6: manual + coduri de eroare pe cardul echipamentului.
- [2026-07-03 Dock autohide v4: pur pe cursor](2026-07-03-dock-autohide-v4.md) — ascuns implicit, apare doar cât cursorul e jos; toată logica de scroll a plecat.
- [2026-07-03 Dock autohide: fix `:focus-within`](2026-07-03-dock-autohide-fix-focus-within.md) — linkul rămâne focusat după click, deci dockul nu se mai ascundea niciodată.
- [2026-07-03 Faza 2 quick-wins, batch 1](2026-07-03-quickwins-batch1.md) — codurile de parametri din echipament devin clickabile.
- [2026-07-03 Glosar Rich/Extra: diacritizare completă](2026-07-03-glosar-diacritizare.md) — agenți read-and-rewrite, unul per fișier, în locul unei pase scriptate.
- [2026-07-03 Dock autohide v3 (reveal la cursor jos)](2026-07-03-dock-autohide-v3.md) — pragul de viteză era prea strict, deci nu se ascundea niciodată.
- [2026-07-03 Diacritice subsistem Calculator (partea 2)](2026-07-03-diacritice-calculator.md) — inclusiv cele trei overlay-uri de glosar.
- [2026-07-03 Diacritice complete + DatePicker portal](2026-07-03-diacritice-complete-datepicker.md) — regula: NU se ating valorile, cheile de status, `familie`/`producator`, cheile localStorage.

## 2026-07-02

- [2026-07-02 Redesign complet „Bento"](2026-07-02-redesign-bento.md) — temă dark warm + amber, Inter/Space Grotesk/JetBrains Mono, Dock plutitor în locul Sidebar + BottomNav. (Înlocuit integral pe 2026-08-08 de redesignul „oțel".)
