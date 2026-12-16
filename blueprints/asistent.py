# Asistentul din pagina System a Torqa Blueprint
# Contractul `/api/asistent` v1 (decizia 2026-11-22-asistent-in-torqa.md). pif-dashboard e doar
# DEPOZITUL si POSTA: tine registrul asistentului proactiv (tools/asistent/atentie.py din Knowledge),
# actiunile lui Ion pe itemi, firul de mesaje cu asistentul si tokenurile FCM, si trimite push-ul.
# Nu ruleaza niciun LLM si nu creeaza taskuri: mesajele lui Ion le preia asistentul de pe laptop.
#
# Trei parti, trei feluri de acces:
#   - asistentul (token de MASINA, sesiune): PUT registru, GET/POST actiuni, POST fir (cine=asistent),
#     GET fir/noi, POST fir/<id>/stare, PUT fir/<id> (v1.5), PUT fir/<id>/detalii, PUT fir/<id>/live. Tokenul de DISPOZITIV primeste 403 pe ele.
#   - Torqa (sesiune sau token de dispozitiv): GET /api/asistent, POST actiune, POST fir (mesajul lui
#     Ion), POST fir/voce (transcrierea vocala, v1.8), POST atasamente + GET atasamente/<id>[/info] (v1.7, v1.13), push/token, GET fir/<id>/detalii, GET fir/<id>/live si live/flux. Serviciul nativ Android foloseste acelasi
#     token de dispozitiv.
#
# Fisiere, nu tabele (tiparul `blueprints/sistem.py`: fiecare rulare trimite starea completa, se reface
# singura; fara schema, fara migrare), CU O SINGURA EXCEPTIE: firul. Din v49 (decizia 2026-11-29-fir-sqlite.md) mesajele firului sunt in
# tabela `asistent_fir` din baza aplicatiei (`blueprints/asistent_fir.py`: un rand pe mesaj, scrieri scurte sub blocarea SQLite, plafon pe fiecare `loc`: 500 la `chat`, 300 la restul, v1.14);
# `fir.jsonl` din vechea schema se importa la pornire, cand tabela e goala, si ramane ca `fir.jsonl.bak`. Pe disc, sub `<uploads>/asistent/`:
#   registru.json    ultimul registru urcat de asistent, scris atomic
#   actiuni.jsonl    actiunile lui Ion (asteapta -> consumat), atomic, max 500 de randuri
#   fir.jsonl        (pana la v49) mesajele firului; acum doar importat o data, apoi redenumit fir.jsonl.bak
#   push.json        tokenurile FCM, atomic, drepturi 600
#   push-rezultate.json  rezultatul ultimelor 20 de trimiteri FCM (v1.9), atomic, drepturi 600
#   prezenta.json    ultima raportare a fiecarei masini (v1.1), atomic
#   asistent.lock    blocarea (fcntl) a fisierelor de mai jos si de aici (registru, actiuni, push, prezenta, atasamente, live); firul nu o mai
#                    foloseste (v49): SQLite serializeaza scrierile lui
#   detalii/<id>.md  detaliile (Markdown) unui mesaj al asistentului, un fisier per mesaj (v1.2), atomic
#   atasamente/<id>.<ext>  fisierele atasate mesajelor (v1.7: poze, PDF; v1.13: + GIF, xlsx, docx, pptx, md, csv, txt; v1.19: + wav, mp3, ogg, m4a, mp4, webm), atomic; nu se sterg (inca)
#   atasamente/<id>.json   numele pastrat, tipul, marimea, sha256 si momentul unui atasament (v1.13), atomic, scris INAINTEA fisierului de date;
#                          lipseste la atasamentele din v1.7 si la cadrele inghetate scrise in v1.12-v1.17: atunci numele e `<id>.<ext>`
#   live/<id>.json   textul partial al raspunsului la un mesaj al lui Ion, cat il scrie asistentul (v1.3), atomic;
#                    efemer: se matura la 15 minute
#
# v1.1 (decizia 2026-11-22-asistent-in-torqa.md, sectiunea v1.1): `ref`, `tinta`, `alegere` pe mesajul lui Ion;
# `intrebare`/`asteapta` cu `optiuni`, `masina` si `ref` pe mesajul asistentului; raspunsul lui Ion la o intrebare
# (pus pe intrebare in ACEEASI scriere cu mesajul lui Ion); prezenta masinilor (`prezenta.json`, `masini` in GET).
#
# v1.2 (aceeasi decizie, sectiunea v1.2): `detalii` pe mesajul asistentului (la POST sau cu `PUT .../fir/<id>/detalii`),
# `are_detalii` pe fiecare mesaj din GET si fir/noi, `GET .../fir/<id>/detalii`. Fisierul unui mesaj se scrie si se sterge
# DOAR sub aceeasi blocare ca firul, iar fiecare scriere a firului matura fisierele fara mesaj: un mesaj scos la plafon nu
# lasa fisier orfan, oricum ar fi curse PUT-ul si scrierea firului.
#
# v1.27 (propunerile regandite; Knowledge references/decizii/2026-12-13-propunerile-lui-torq.md): `propunere` poate purta `dovada {sursa <= 20, text <= 160}` (de la
# ce a pornit Torq; `null` cand lipseste), `POST .../carduri/<card_id>` primeste si `raspuns: maine` (propunerea revine in brieful zilei urmatoare; mesajul lui Ion
# poarta `card.raspuns: maine`, iar conducatorul o repune in asteptare fara tura de model), iar `POST .../carduri/<card_id>/vazut` noteaza pe card `vazut` (momentul
# in care Torqa a avut propunerea pe ecran; prima cerere castiga, fara mesaj in fir). Cardul din vedere poarta mereu `vazut` (null). `capabilitati`: `propuneri`.
# Aditiv, fara schema: un Torqa vechi ignora cheile noi si nu trimite `maine`.
# v1.28 (miscarea lui Torq, decizia 4; Knowledge references/decizii/2026-12-16-torq-miscare.md): `POST /fir` al lui Ion primeste `inlocuieste` (id-ul unui mesaj
# al lui Ion): mesajul corectat cu Edit il inlocuieste pe cel vechi. In aceeasi scriere, mesajul vechi si raspunsurile asistentului la el (`raspuns_la`) primesc
# `inlocuit_de` = id-ul nou; randurile raman in fir (conducatorul si urmele le vad), Torqa nu le mai arata. 404 fara mesaj, 409 pe un mesaj care nu e al lui
# Ion sau e deja inlocuit. Fiecare mesaj din vedere poarta `inlocuit_de` (null). `capabilitati`: `inlocuire`. Aditiv, fara schema.
# v1.29 (2026-12-16, docs/decizii/2026-12-16-sistem-jurnal-si-motiv.md): `PUT /registru`: `veghe.picate[]` poate purta `jurnal` (cel mult 60 de linii text, curatate de
# `blueprints/jurnal_linii.py`: linii cu aer de secret ascunse, taiate la 240 de caractere). Aditiv: cheia lipseste cand verificarea n-are jurnal.
# v1.30 (2026-12-16, docs/decizii/2026-12-16-actiuni-pe-linii-work.md; actiunile din Work pe randuri care nu sunt itemi de registru): `POST /fir/<id>/lucrare`
# {actiune: reincearca|maine|anuleaza, zile? (1-31, doar la maine)} pe linia asistentului `lucreaza`/`info` care poarta `task_id` (taskul cozii): pune in coada de actiuni
# (`GET /actiuni`) un rand pe `claude:<task_id>` cu actiunea `claude` (reincearca = `coada.py reia`), `amana` (maine) sau `anuleaza` (un lucru neinceput, doar pe `lucreaza`);
# 201 {uid, item_id, actiune}, aceeasi actiune inca in asteptare: 200 cu `deja: true`, alta actiune in asteptare pe acelasi task: 409. `POST /fir/<id>/urmarire`
# {text? <= 2000} pe un mesaj al asistentului: un mesaj al lui Ion (`raspuns_la` = id, text standard daca lipseste), 201 {id}; cat acel mesaj e `nou`/`preluat`
# a doua cerere da 200 {id, deja: true}. `/fir/<replyTo>/oprire` NU anuleaza un lucru din coada (mesajul lui Ion e `gata`: 409). `capabilitati`: `actiuni-linie`.
# v1.31 (2026-12-16, miscarea lui Torq, planșa 5; Knowledge references/decizii/2026-12-16-torq-miscare.md): mesajul asistentului `raspuns`/`info` poate purta
# `actiune_propusa`, eticheta uneia dintre `sugestii` (aceeasi, fara diferenta de majuscule; se stocheaza cu textul sugestiei): pastila care confirma o
# trimitere, o stergere sau o partajare propusa de Torq. Torqa o deseneaza ca actiune, cu 10 s de Undo, si abia dupa fereastra trimite eticheta ca mesaj al
# lui Ion (`raspuns_la` = mesajul), ca la orice sugestie; la Undo nu pleaca nimic. Doar marcaj de afisare: garda conducatorului nu se schimba. Cheia apare
# in vedere doar pe mesajele care o au. `capabilitati`: `actiune-propusa`. Aditiv, fara schema.
# v1.3 (live): `PUT /api/asistent/fir/<id>/live` (token de masina) pune textul cumulat al raspunsului la mesajul lui Ion
# `<id>`; Torqa il arata cat se scrie: `GET .../live` (polling, Android: CapacitorHttp nu face stream; `?dupa=<seq>` da 204
# cand nu s-a schimbat nimic) si `GET .../live/flux` (SSE, web). Un flux tine un worker sync cat dureaza, deci are plafoane
# (60 s total, 20 s pana apare fisierul) si un singur flux deschis pe server (al doilea primeste `event: ocupat` si trece pe
# polling); clientul se reconecteaza singur cu `Last-Event-ID`. Fara schema: un fisier per mesaj.
#
# v1.4 (raspunsuri rapide): mesajul asistentului de tip `raspuns` sau `info` poate purta `sugestii`, 1-3 texte scurte
# (<=40 de caractere, unice, fara caractere de control) pe care Ion le poate trimite cu o atingere. Torqa le arata ca butoane
# sub ultimul mesaj al asistentului cat Ion n-a scris dupa el; apasarea trimite textul ca mesaj obisnuit al lui Ion, cu
# `raspuns_la` = mesajul cu sugestii. Fara schema si fara ruta noua; un Torqa vechi ignora campul.
#
# v1.5 (actualizare pe loc): `PUT /api/asistent/fir/<id>` {text, titlu?} rescrie mesajul `lucreaza` al asistentului, ca o lucrare sa
# tina UN singur mesaj de progres ("lucreaza pe IONPC din 21:40, minutul 12: <pasul>") in loc de trei notificari; rezultatul ramane
# un mesaj nou. Doar tipul `lucreaza` (alt tip sau mesajul lui Ion: 409), token de masina sau sesiune (dispozitiv 403). Pune
# `actualizat` (null cat mesajul n-a fost editat; apare in `GET /api/asistent` si `fir/noi`), nu atinge `ts`, nu trimite push, scrie
# sub aceeasi blocare ca firul. Un text si un titlu identice cu cele de pe disc nu rescriu firul (200 cu `actualizat` vechi).
# Fara schema, fara migrare; Torqa citeste tot firul la fiecare reimprospatare, deci un mesaj editat se vede fara schimbare in client.
#
# v1.7 (pasi, oprire, atasamente): mesajul asistentului `raspuns|info|rezultat` poate purta `pasi` (pana la 30 de {unealta, eticheta})
# si `durata_s`; `POST/GET /api/asistent/fir/<id>/oprire` (Ion cere oprirea raspunsului, asistentul o citeste); `POST
# /api/asistent/atasamente` (poza sau PDF, verificat dupa primii octeti, <= 10 MB, 20 pe ora) si `GET .../atasamente/<id>`;
# mesajul lui Ion poarta `atasamente` (1-4 id-uri existente). `GET /api/asistent` anunta `capabilitati`. Fisiere sub
# `atasamente/<id>.<ext>` (nu se matura inca); `oprire_ceruta`, `pasi`, `atasamente` stau pe randul din fir.jsonl. Fara schema.
#
# v1.8 (voce): conversatia vocala cu Torq (agentul ElevenLabs din Torqa) intra in acelasi fir. `POST /api/asistent/fir/voce`
# {conversatie, randuri: [{n, cine: ion|torq, text}]}: fiecare rand devine un mesaj (`ion` -> mesajul lui Ion, `sursa: voce`, stare
# `gata`, deci conducatorul nu-l preia; `torq` -> `raspuns` al asistentului, `sursa: voce`, fara push). Idempotent pe
# `(conversatie, n)`, limita proprie de 300 de randuri pe ora (nu intra in cele 30 de mesaje ale lui Ion pe ora). `sursa: voce` pe
# mesajul obisnuit al lui Ion (POST /fir) = o cerere pe care Torq o da conducatorului. `conversatie` si `n` stau pe randul din fir.
# `capabilitati` primeste `voce`. Fara schema.
#
# v1.9 (citire ieftina, un flux, push in fundal): fiecare rand din fir poarta `rev` (pus la scriere; din v49 il pune `asistent_fir.Tranzactie` pe randurile pe care ruta le-a atins);
# `GET /api/asistent?dupa=<rev>` da doar randurile schimbate, are `ETag` slab si 304 la `If-None-Match`, plus `fir_rev` si `fir_delta`;
# `GET /api/asistent/evenimente` (SSE) trimite mesajele noi sau schimbate, textul live si schimbarile de registru/actiuni, reluabil cu
# `Last-Event-ID`, mai multe fluxuri deodata dar doar sub un server cu fire (gunicorn `--worker-class gthread --threads 16`); push-ul FCM
# pleaca dintr-un fir de fundal (`_pune_push_in_coada`), nu din cerere. `capabilitati`: `delta`, `evenimente`. Fara schema.
#
# v1.10 (carduri): mesajul `brief` poate purta `carduri` (1-5 de {id, titlu, text, propunere?: {actiune, descriere}}), brieful viu al paginii Torq.
# `POST /api/asistent/fir/<id>/carduri/<card_id>` {raspuns: da|nu, motiv?} = Ion raspunde la propunerea unui card: raspunsul se pune pe card si,
# in ACEEASI scriere, un mesaj al lui Ion (`card: {mesaj, id, raspuns, actiune, descriere, motiv}`, stare `nou`) intra in coada conducatorului,
# ca la raspunsul la o intrebare. Idempotent (acelasi raspuns de doua ori = 200), alt raspuns dupa primul = 409. `capabilitati`: `carduri`. Fara schema.
#
# v1.11 (resursele masinii): prezenta poate purta `resurse` {cpu, ram, swap, grele, coada, limita}: cat de ocupat e PC-ul (procesor, memorie, swap,
# sloturile de lucrari grele ale IONPC, lucrarea cozii care ruleaza, limita de utilizare Claude). Coada (`tools/coada_plasare.py`) alege din ele pe ce
# masina ruleaza o lucrare fara masina fixa: IONPC, apoi PC-ul de job, apoi serverul. Optional, ca `claude` din v1.3: un client care nu-l trimite nu
# schimba nimic (cheia lipseste din GET); `GET /api/asistent` il da pe `masini[]` doar cat masina e online (o valoare veche ar minti). `capabilitati`:
# `resurse`. Fara schema, fara migrare.
#
# v1.12 (calculatorul lui Torq si Take over; rutele sunt in `blueprints/calculator.py`): `GET /api/asistent/calculator` (ultimul cadru din browserul lui Torq si starea
# preluarii), `.../calculator/cadru` (JPEG, ETag, 304), `POST .../calculator/preluare`, `.../preluare/bilet`, `.../predare` (Ion preia browserul de pe telefon si il da inapoi; refuza
# tokenul de masina cu 403, 409 cat o tura ruleaza; 403-ul `doar_ion` a plecat pe 2026-12-06: telefonul trimite tokenul de masina, decizia
# 2026-12-06-preluare-cu-tokenul-de-masina.md). Aici: `fir/noi` da `[]` cat preluarea e `pornire|activ` (conducatorul nu primeste mesaje cat Ion tasteaza in browser);
# `eveniment` (`{fel: predare, origine, la, parola_neimpartita}` pe mesajul lui Ion de la predare) apare in mesaj
# doar cand exista (celelalte mesaje isi pastreaza forma). `capabilitati`: `calculator`. Fara schema, fara migrare. (v1.12 mai punea la sfarsitul turei un card inghetat,
# `browser {cadru, url, titlu, urma}`, pe ultimul mesaj al lui Torq, si `preluat_la` pe al lui Ion, doar pentru card; au plecat in v1.18.)
#
# v1.13 (fisiere in fir, in ambele sensuri; decizia 2026-11-22-asistent-in-torqa.md, sectiunea v1.13): `POST /api/asistent/atasamente` primeste si GIF, xlsx, docx, pptx
# (ZIP cu membrii potriviti, fara macro-uri), Markdown, CSV si text UTF-8 (tipul tot dupa octeti; numele conteaza doar la texte; HTML, SVG, executabile, ZIP necunoscut,
# UTF-8 invalid sau NUL: 415); numele se pastreaza curatat (cel mult 120 de caractere, extensia dupa tip) in `atasamente/<id>.json` {nume, tip, marime, sha256, ts};
# raspunsul 201 poarta si `nume`, `sha256`. `GET .../atasamente/<id>` da `Content-Disposition` cu numele (`inline` pentru imagini, PDF, texte; `attachment` pentru
# xlsx/docx/pptx sau cu `?descarca=1`), iar `GET .../atasamente/<id>/info` da {id, nume, tip, marime, sha256}. Mesajul asistentului (`cine: asistent`) primeste
# `atasamente` (aceleasi reguli ca la Ion); fiecare mesaj poarta `fisiere` [{id, nume, tip, marime}], calculat la citire. `capabilitati`: `fisiere`. Fara schema.
#
# v1.14 (un singur chat; `blueprints/asistent_loc.py`): fiecare mesaj din fir poarta `loc` (`chat|lucru|activitate|sistem|idei`), hotarat de server la
# fiecare scriere dupa reguli (mesajul lui Ion si `brief` -> chat, `alerta` -> sistem, un raspuns mosteneste locul mesajului la care raspunde, liniile de
# progres -> lucru, rezultatele nerecerute si `info` -> activitate); mesajul asistentului poate trimite `loc` explicit (validat: 400), mesajul lui Ion il ignora si
# ramane `chat`. `GET /api/asistent?loc=chat,lucru` filtreaza fereastra de 100; plafonul de randuri e pe fiecare loc; push-ul ramane doar la cerere (`push` in corp).
# `capabilitati`: `loc`. Coloana `asistent_fir.loc` (schema v50), completata pe randurile vechi la migrare.
#
# v1.16 (setarile lui Torq): `GET`/`PUT /api/asistent/setari` {reguli: fara|intreaba|lasa|niciodata, liniste: "HH:MM-HH:MM" | ""}, in `app_settings`; `prioritate_cu_liniste`
# citeste valoarea stocata inaintea `ASISTENT_LINISTE`. `capabilitati`: `setari`. v1.17: `lucreaza` poate purta `pasi` si `pasi_total` (1-1000), pastrate la `PUT fir/<id>`;
# `capabilitati`: `pasi-lucru`. Fara schema.
#
# v1.18 (scoatere): cardul inghetat al browserului de la sfarsitul turei (v1.12) a plecat: serverul nu mai copiaza `cadru.jpg` ca atasament, nu mai pune `browser` pe niciun mesaj si
# nu mai adauga mesajul `info` „My browser, as I left it.”. Torqa nu citea campul (linia de lucru arata pasii, browserul viu si Take over). `cadru.jpg` si `browser.json` raman
# pentru `GET calculator` si `calculator/cadru`. Fara schema, fara migrare; un `browser` ramas pe randuri vechi nu mai iese in `GET`.
#
# v1.19 (audio si video in fir; cererea lui Ion din 2026-12-06): `POST /api/asistent/atasamente` primeste si wav, mp3, ogg, m4a, mp4 si webm, tot dupa octeti
# (`_tip_media`: RIFF/WAVE, ID3 sau cadru MPEG, OggS, EBML cu DocType `webm`, `ftyp` cu marca de pe lista; QuickTime, Matroska, HEIF si AAC brut: 415), aceeasi
# limita de 10 MB si 20 pe ora. Se servesc `inline` (`audio/wav`, `audio/mpeg`, `audio/ogg`, `audio/mp4`, `video/mp4`, `video/webm`), cu Range, ca playerul sa sara.
# Fara capabilitate noua: clientul arata playerul dupa `tip` din `fisiere`, iar un server mai vechi da 415 la urcare. Fara schema, fara migrare.
#
# v1.20 (referinta de vault pe mesajul lui Ion; decizia 2026-12-07-chip-vault-editare-nota-reguli.md): `ref.tip` primeste si `vault`: `id` = calea din vault a unei note
# sau a unui fisier (`wiki/...`, `raw/...pdf`; pana la 400 de caractere, la celelalte tipuri 160), validata cu aceleasi functii ca la citire, cu excluderile identitatii care
# trimite (un dispozitiv nu poate referi ce nu poate citi); calea invalida, exclusa sau inexistenta da 400 cu ACELASI mesaj. Camp nou, doar la `vault`: `pagina` (1-100000, optional;
# la alt tip e camp necunoscut, 400). `titlu` ramane obligatoriu (<= 140): textul chipului. `GET /api/asistent` il anunta in `ref_tipuri`, `fir/noi` si GET il dau neschimbat.
# Aditiv, fara capabilitate noua (`ref_tipuri` e anuntul), fara schema; un Torqa vechi nu trimite tipul si nu-l afiseaza.
#
# v1.21 (clasele randurilor pentru Work; decizia 2026-12-09-clasa-randurilor.md, `blueprints/clase_randuri.py`): fiecare mesaj `alerta|info|rezultat` din `GET /api/asistent` primeste
# `clasa` (decizie|aprobare|mana|jurnal), `cheie` (cheia stabila a problemei sau null) si `repetari` (mesaje cu aceeasi cheie in 7 zile pana la `ts`, inclusiv el; null fara cheie), iar
# o problema de jurnal care revine a doua oara in 7 zile ridica pe cel mai nou mesaj al ei la `decizie` cu `escaladat: true`; chatul si restul mesajelor nu primesc nimic. Fiecare item din
# `registru.items[]` primeste `clasa`. Mesajul asistentului poate trimite `clasa` si/sau `cheie` explicit (validate: 400), care bat tabelul. Calculat la citire din ce poarta firul, deci
# fara schema, fara migrare; `?dupa=` da aceleasi clase ca raspunsul complet (se calculeaza pe toata fereastra de 100). Aditiv: un Torqa vechi ignora cheile noi.
#
# v1.22 (chipul News; decizia 2026-12-10-sabloane-stiri.md): `ref.tip` primeste si `stiri`: `id` = id-ul unui sablon din `sabloane_stiri` sau `cereri`
# (fara verificare in baza: un sablon sters nu invalideaza mesajele vechi), `titlu` obligatoriu (<= 140, ex. „Știrile zilei · 10 dec”). Acelasi corp ca la
# celelalte tipuri (fara `pagina`), pe mesajul lui Ion (dispozitiv sau masina) si pe cel al asistentului. `ref_tipuri` il anunta; fara schema noua.
#
# v1.23 (cititorul de articole din News; decizia 2026-12-10-reader-articole.md): `loc` primeste valoarea `stiri` (cererea de rezumat a unui articol si raspunsul lui Torq;
# un raspuns mosteneste locul parintelui, deci ramane in afara chatului; plafonul 300 ca la celelalte locuri non-chat), iar `ref.tip` primeste `stiri-articol`: `id` = id-ul
# articolului din `stiri_articole`, `titlu` (<= 140) si `citat` (optional, <= 1000: textul selectat de Ion; doar la acest tip, la altul e camp necunoscut; stocat si
# intors mereu cu cheia `citat`, null cand lipseste). Mesajul cu `loc: stiri` il scrie `POST /api/stiri/articole/<id>/rezuma` (blueprints/stiri_articole.py) prin
# aceeasi magazie a firului ca `POST /fir`; cand raspunsul `raspuns` al asistentului (cu `raspuns_la` = acel mesaj) intra in fir, textul lui (fara linia finala `SUGESTII:`)
# se copiaza in `stiri_articole.rezumat` (blueprints/stiri_rezumat.py), in aceeasi tranzactie. Aditiv; schema v52 e a articolelor, nu a firului.
#
# v1.24 (sursele raspunsului lui Torq; V-T din decizia 2026-12-11-vault-integrat, docs/decizii/2026-12-11-cautare-unica-surse-torq.md): mesajul asistentului `raspuns|info|rezultat`
# poate purta `surse`, cel mult 20 de {tip: nota|cod|manual, id (calea din vault), titlu, pagina?, linie?, familie?, cod?} din ce a folosit la raspuns, ca Torqa sa le arate ca pastile.
# Validate ca forma (cale normalizata fara `..` si componente ascunse, `nota` = `.md`, `manual` = `.pdf`, `pagina` doar la manual, `linie` doar la nota si cod, `cod` obligatoriu doar
# la cod), NU ca existenta: oglinda serverului poate fi in urma laptopului, iar un raspuns nu se pierde pentru o pastila. Duplicatele (acelasi tip, id, pagina, linie, cod) se
# strang tacut, ordinea ramane. Stocat in documentul mesajului (fara schema, fara migrare); `GET /api/asistent` si `fir/noi` il dau mereu, `[]` cand lipseste, cu toate
# cheile fiecarei surse (null cand lipsesc). `capabilitati`: `surse`. Aditiv: un Torqa vechi ignora cheia.
#
# v1.25 (urma lui Torq pe un obiect; cererea lui Ion din 2026-12-12): `GET /api/asistent/urme?tip=<tip ref>&id=<id ref>[&titlu=<exact>][&limita=1..20]` (sesiune sau orice Bearer valid,
# ca `GET /api/asistent`): intrebarile lui Ion (`cine: ion`, din orice `loc`) al caror `ref` are `tip` si `id` exact ca in cerere (si `titlu` exact, cand e dat: la `stiri` toate stirile
# editiei au acelasi `id`), cu primele randuri din raspunsul lui Torq. Citeste tot firul, nu doar cele 100 din vedere. `tip` din `ref_tipuri`; `id` 1-160 de caractere (la `vault` 1-400),
# fara caractere de control; `titlu` <= 140; `limita` 1-20 (implicit 5); orice altceva: 400 `{"error": ...}`. 200: `{tip, id, total, urme: [...]}`, `total` = toate intrebarile potrivite,
# `urme` = cele mai noi `limita`, cele mai noi intai, fiecare `{id, ts, text (<= 300), citat?, pagina?, raspuns, lucreaza}`: `citat`/`pagina` apar doar cand ref-ul le are; `raspuns` = ultimul
# mesaj `raspuns` sau `rezultat` al asistentului cu `raspuns_la` = intrebarea, `{id, ts, tip, text (primele 300, fara linia finala SUGESTII), titlu?}`, sau null; `lucreaza` = true cat nu e
# raspuns si Torq are intrebarea in lucru (stare `preluat`, sau `nou` cu o linie `lucreaza` pe ea), altfel false. Doar citire (idempotenta), fara schema, fara index nou, fara
# capabilitate de negociat dincolo de `capabilitati`: `urme`. Aditiv: un Torqa vechi nu o cheama. Limita de cereri si CORS: ale aplicatiei, ca la celelalte GET.
#
# Validarea e STRICTA: camp necunoscut, lipsa sau tip gresit da 400 cu calea campului, iar starea
# veche ramane. Trimiterea FCM nu schimba niciodata statusul raspunsului: o eroare intra in `push.erori`.
# v1.26 (ruta notificarii; Ion, 2026-12-13): `deschide` din push nu mai e aceeasi la toate mesajele (`/system?tab=asistent&msg=<id>`, de unde pagina Torq
# muta aplicatia in locul mesajului), ci locul lui direct, hotarat de `asistent_loc.ruta`: `/torq?msg=<id>` (chat), `/torq/work` (lucru), `/system?msg=<id>`
# (sistem, activitate), `/news` sau `/news?t=<sablon>` (rezultatul unui sablon de stiri). Aditiv: orice versiune a aplicatiei deschide aceste rute.

import atexit
import contextlib
import functools
import hashlib
import io
import json
import logging
import math
import os
import queue
import re
import secrets
import signal
import sqlite3
import threading
import time
import urllib.parse
import zipfile
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

try:
    import fcntl
except ImportError:                               # Windows
    fcntl = None
    import msvcrt

from flask import Blueprint, Response, g, jsonify, request, send_file, session, stream_with_context
from werkzeug.exceptions import RequestEntityTooLarge

from blueprints import asistent_fir, asistent_loc, clase_randuri, fcm, jurnal_linii, stiri_rezumat
from blueprints.sistem import EroareCorp, _corp_json as _corp_json_brut, _lista, _obiect, _text
from utils import get_app_setting, login_required, set_app_setting, UPLOAD_FOLDER

logger = logging.getLogger('pif_dashboard')

asistent_bp = Blueprint('asistent', __name__)

DIR_ASISTENT = os.path.join(UPLOAD_FOLDER, 'asistent')
F_REGISTRU = 'registru.json'
F_ACTIUNI = 'actiuni.jsonl'
F_FIR = 'fir.jsonl'
F_PUSH = 'push.json'
F_PUSH_REZULTATE = 'push-rezultate.json'
F_PREZENTA = 'prezenta.json'
F_BLOCARE = 'asistent.lock'
D_DETALII = 'detalii'
D_LIVE = 'live'
D_ATASAMENTE = 'atasamente'

MAX_CORP_REGISTRU = 1024 * 1024
MAX_CORP = 32 * 1024
MAX_DETALII = 65536                                # caractere, dupa strip (v1.2)
MAX_CORP_DETALII = 1024 * 1024                     # 65 536 de caractere pot fi 786 KB in JSON (un emoji scapat = 12 octeti)
MAX_LIVE = 65536                                   # caractere, dupa strip (v1.3)
MAX_UNEALTA = 80
LIVE_VECHI_S = 900                                 # un fisier live neatins de 15 minute se sterge la urmatorul PUT
FLUX_PAS_S = 0.25                                  # cat de des citeste fluxul fisierul
FLUX_PING_S = 15                                   # `: ping` cand nu s-a schimbat nimic atata timp
FLUX_TOTAL_S = 60                                  # plafonul unui flux: gunicorn are 2 workeri sync, fluxul tine unul
FLUX_FARA_FISIER_S = 20                            # fisierul nu apare in atatea secunde: `event: gol` si inchidere
FLUX_RETRY_MS = 2000
FLUX_EV_PAS_S = 0.5                                # v1.9: cat de des se uita fluxul de evenimente la schimbari (`max(rev)` din fir, `stat` pe registru si actiuni)
FLUX_EV_TOTAL_S = 300                              # v1.9: un flux de evenimente se inchide dupa 5 minute; browserul se reconecteaza cu Last-Event-ID
FLUX_EV_REVERIFICA_S = 10                          # v1.9: firul se reciteste si fara schimbare de `max(rev)`, la atatea secunde (plasa de siguranta)
FLUXURI_EV_MAX = 8                                 # v1.9: fluxuri de evenimente deschise pe proces; gunicorn gthread are 16 de fire, restul raman cererilor
F_FLUX_LOC = 'flux.lock'                           # sub `live/`: locul unicului flux deschis (vezi `_ia_locul_fluxului`)
MAX_ITEMI = 300
MAX_SURSE = 30
MAX_PICATE = 100
MAX_RANDURI_ACTIUNI = 500
MAX_RANDURI_FIR = asistent_fir.MAX_RANDURI_FIR       # plafonul `chat`; celelalte locuri: `asistent_loc.PLAFOANE`
LOCURI = asistent_loc.LOCURI
MAX_TOKENURI = 20
FIR_IN_VEDERE = asistent_fir.FIR_IN_VEDERE
MESAJE_PE_ORA = 30
MAX_ZILE = 31
MAX_IDLE_S = 10 ** 9                              # ~31 de ani: o garda de tip, nu o regula de produs
ONLINE_S = 180                                    # o masina e online daca a raportat in ultimele 180 s
ACTIV_IDLE_S = 900                                # activ = online, `activ: true` si ultima intrare acum cel mult 900 s
PUSH_COADA_MAX = 50                               # v1.9: mesaje de push in asteptare pe worker; peste, cel nou se refuza cu eroare in `push.erori`
PUSH_REZULTATE_MAX = 20                           # v1.9: ultimele rezultate de trimitere pastrate in `push-rezultate.json`
PUSH_ERORI_IN_VEDERE = 10                         # v1.9: erorile din ultimele rezultate, in `push.erori` din GET
DATE_PUSH_OCTETI = 4000                           # `data` din mesajul FCM are 4096 de octeti pe tot; textul se taie sub asta

SURSE_ITEM = ('torqa', 'mail', 'sistem', 'server', 'netdata', 'vault', 'backlog', 'finante', 'ci', 'claude', 'pagina', 'erori')
GRAVITATI = ('critic', 'urgent', 'azi', 'info')
STARI_ITEM = ('nou', 'vazut', 'amanat', 'gata', 'ignorat', 'la_claude')
STARI_ACTIVE = ('nou', 'vazut')
INCREDERI = ('proprie', 'straina')
ACTIUNI_ITEM = ('gata', 'amana', 'ignora', 'claude')
ACTIUNI_POST = ACTIUNI_ITEM + ('nu_util',)
# `torq`: asistentul (conducatorul) a decis singur itemul, sub regula „Always allowed” pe care Ion o poate opri (decizia din vault
# 2026-12-08-torq-decide-registrul); doar masina o poate trimite, ca o decizie a lui Ion sa nu para a lui Torq
DIN = ('pagina', 'notificare', 'torq')
VIA = ('sesiune', 'dispozitiv', 'masina')
TIPURI_ASISTENT = ('brief', 'alerta', 'raspuns', 'lucreaza', 'rezultat', 'info', 'intrebare', 'asteapta')
TIPURI_CU_OPTIUNI = asistent_fir.TIPURI_INTREBARE
TIPURI_CU_SUGESTII = ('raspuns', 'info')            # v1.4: raspunsurile rapide (conversatia), nu deciziile (`optiuni`)
MAX_SUGESTII, MAX_SUGESTIE = 3, 40
TIPURI_CU_PASI = ('raspuns', 'info', 'rezultat', 'lucreaza')    # v1.7: pasii unui raspuns (cum a ajuns asistentul la el); v1.17: si ai unei lucrari in curs
MAX_PASI_TOTAL = 1000                               # v1.17: `pasi_total` = cati pasi are lucrarea, cand ea il stie; o garda de tip, nu o regula de produs
MAX_PASI, MAX_ETICHETA_PAS, MAX_DURATA_S = 30, 120, 86400
TIPURI_CU_CARDURI = ('brief',)                       # v1.10: brieful viu
TIPURI_CU_SURSE = ('raspuns', 'info', 'rezultat')    # v1.24: mesajele care raspund cu ceva din vault
TIPURI_SURSA = ('nota', 'cod', 'manual')
EXTENSIE_SURSA = {'nota': '.md', 'manual': '.pdf'}   # `cod` e un rand dintr-un tabel generat (`fault-codes.md`/`parameters.md`): fara regula pe cale
MAX_SURSE, MAX_ID_SURSA, MAX_TITLU_SURSA, MAX_COD_SURSA = 20, 400, 140, 40
MAX_LINIE_SURSA = 10 ** 7
MAX_CARDURI, MAX_CARD_ID, MAX_CARD_TITLU, MAX_CARD_TEXT = 5, 40, 80, 400
MAX_ACTIUNE_CARD, MAX_DESCRIERE_CARD, MAX_MOTIV_CARD = 40, 200, 200
MAX_SURSA_DOVADA, MAX_TEXT_DOVADA = 20, 160             # v1.27: de la ce a pornit propunerea
RASPUNSURI_CARD = ('da', 'nu', 'maine')                 # v1.27: `maine` = propunerea revine in brieful zilei urmatoare
PREFIX_RASPUNS_CARD = {'da': 'Da: ', 'nu': 'Nu: ', 'maine': 'Mâine: '}
MAX_ATASAMENT = 10 * 1024 * 1024                    # v1.7: octeti pe fisier
MARGINA_MULTIPART = 64 * 1024                       # antetele si delimitatorii formularului, peste fisier
ATASAMENTE_PE_ORA = 20
MAX_ATASAMENTE_MESAJ = 4
TIP_XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
TIP_DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
TIP_PPTX = 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
TIP_MD, TIP_CSV, TIP_TXT = 'text/markdown; charset=utf-8', 'text/csv; charset=utf-8', 'text/plain; charset=utf-8'
TIP_WAV, TIP_MP3, TIP_OGG, TIP_M4A, TIP_MP4, TIP_WEBM = 'audio/wav', 'audio/mpeg', 'audio/ogg', 'audio/mp4', 'video/mp4', 'video/webm'
# v1.7: JPEG, PNG, WebP, PDF. v1.13: + GIF, Excel, Word, PowerPoint, Markdown, CSV, text. v1.19: + audio (wav, mp3, ogg, m4a) si video (mp4, webm).
# Cheia e tipul servit (si pus in `tip`), valoarea extensia de pe disc.
EXTENSII_ATASAMENT = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp', 'image/gif': 'gif', 'application/pdf': 'pdf',
                      TIP_XLSX: 'xlsx', TIP_DOCX: 'docx', TIP_PPTX: 'pptx', TIP_MD: 'md', TIP_CSV: 'csv', TIP_TXT: 'txt',
                      TIP_WAV: 'wav', TIP_MP3: 'mp3', TIP_OGG: 'ogg', TIP_M4A: 'm4a', TIP_MP4: 'mp4', TIP_WEBM: 'webm'}
# Ce poate spune clientul (doar filtru; decide continutul): v1.7 + GIF, cele trei MIME Office, ZIP (generic), `application/vnd.ms-excel` (Windows
# declara asa un .csv), textele si (v1.19) numele uzuale ale celor sase tipuri audio/video.
TIPURI_DECLARATE = frozenset(('image/jpeg', 'image/jpg', 'image/png', 'image/webp', 'image/gif', 'application/pdf', 'application/octet-stream', '',
                              TIP_XLSX, TIP_DOCX, TIP_PPTX, 'application/zip', 'application/x-zip-compressed', 'application/vnd.ms-excel',
                              'text/plain', 'text/markdown', 'text/x-markdown', 'text/csv',
                              'audio/wav', 'audio/x-wav', 'audio/wave', 'audio/vnd.wave', 'audio/mpeg', 'audio/mp3', 'audio/ogg', 'application/ogg',
                              'audio/mp4', 'audio/x-m4a', 'audio/m4a', 'video/mp4', 'video/webm', 'audio/webm'))
# v1.19: marcile ISO BMFF (`ftyp`, octetii 8-12) primite: audio M4A si video MP4. HEIF/AVIF (tot `ftyp`) si QuickTime (`qt  `) nu sunt pe lista.
MARCI_M4A = frozenset((b'M4A ', b'M4B '))
MARCI_MP4 = frozenset((b'isom', b'iso2', b'iso3', b'iso4', b'iso5', b'iso6', b'mp41', b'mp42', b'avc1', b'dash', b'M4V ', b'MSNV', b'mmp4'))
TIPURI_OFFICE = {'xl/workbook.xml': TIP_XLSX, 'word/document.xml': TIP_DOCX, 'ppt/presentation.xml': TIP_PPTX}   # membrul care da tipul unui ZIP Office
TIPURI_CU_DESCARCARE = frozenset((TIP_XLSX, TIP_DOCX, TIP_PPTX))   # `Content-Disposition: attachment` implicit; restul `inline`
MAX_NUME_ATASAMENT = 120                            # v1.13: caractere, cu tot cu extensie
EXTENSII_REFUZATE = frozenset(('html', 'htm', 'xhtml', 'shtml', 'svg', 'svgz', 'exe', 'dll', 'msi', 'com', 'scr', 'bat', 'cmd', 'ps1', 'vbs', 'jar', 'apk'))
# v1.13: extensiile pe care `_nume_final` le inlocuieste cu cea a tipului; orice alt sufix dupa ultimul punct (`Plan 1.5`) ramane in nume
EXTENSII_DE_INLOCUIT = frozenset(EXTENSII_ATASAMENT.values()) | EXTENSII_REFUZATE | frozenset((
    'jpeg', 'jpe', 'jfif', 'heic', 'heif', 'tif', 'tiff', 'bmp', 'xls', 'xlsm', 'xlsb', 'xltx', 'ods', 'doc', 'docm', 'dotx', 'odt', 'rtf', 'ppt',
    'pptm', 'ppsx', 'odp', 'markdown', 'text', 'log', 'tsv', 'json', 'xml', 'zip', 'wave', 'oga', 'opus', 'aac', 'm4v', 'mov', 'mkv'))
SEMNE_MARCAJ = (b'<!doctype html', b'<html', b'<head', b'<body', b'<script', b'<svg')   # un text care incepe asa e HTML/SVG, nu text (415)
CAPABILITATI = ('ref-task', 'pasi', 'oprire', 'atasamente', 'voce', 'delta', 'evenimente', 'carduri', 'resurse', 'calculator', 'fisiere', 'loc', 'setari', 'pasi-lucru', 'surse', 'urme', 'propuneri', 'inlocuire', 'actiuni-linie', 'actiune-propusa')   # v1.7-v1.31: ce stie serverul; clientul se poarta dupa lista
RANDURI_VOCE_PE_CERERE = 50                         # v1.8: transcrierea vocala
RANDURI_VOCE_PE_ORA = 300
MAX_TEXT_VOCE = 2000
MAX_N_VOCE = 10 ** 9                                # o garda de tip (n e numarul randului in conversatie), nu o regula de produs
MAX_CORP_VOCE = 2 * 1024 * 1024                     # 50 x 2000 de caractere pot fi 1,2 MB cu emoji scapate (\ud83d\ude00 = 12 octeti)
CINE_VOCE = ('ion', 'torq')
MAX_TEXT_MESAJ, MAX_TITLU_MESAJ = 2000, 140               # v1.5: limitele textului si titlului la PUT /fir/<id> (ca la POST)
MASINI = (('server', 'Server'), ('pc-job', 'PC job'), ('ionpc', 'IONPC'))   # ordinea din `masini`
IDS_MASINI = tuple(m for m, _ in MASINI)
TINTE = ('auto',) + IDS_MASINI
TIPURI_REF = ('item', 'decizie', 'verificare', 'job', 'istoric', 'task', 'proiect', 'vault', 'stiri', 'stiri-articol')   # v1.6: 'task' si 'proiect' (asistentul din orice ecran Torqa); v1.20: 'vault'; v1.22: 'stiri'; v1.23: 'stiri-articol'
MAX_ID_REF, MAX_ID_REF_VAULT = 160, 400             # v1.20: `ref.id` al tipului `vault` e o cale din vault; la celelalte tipuri e un id
MAX_URME, URME_IMPLICIT, MAX_TEXT_URMA = 20, 5, 300         # v1.25: `GET /urme`: cate intrebari intorc cel mult / implicit; cate caractere din text (al lui Ion si al lui Torq)
TIPURI_RASPUNS_URMA = ('raspuns', 'rezultat')           # v1.25: mesajele asistentului care sunt „raspunsul” la o intrebare (nu `lucreaza`, `info`, `intrebare`)
MAX_PAGINA_REF = 100000                             # v1.20: `ref.pagina` (doar la `vault`); o garda de tip, nu o regula de produs
MAX_CITAT_REF = 1000                                # v1.23: `ref.citat` (doar la `stiri-articol`): textul selectat de Ion
TIPURI_CU_CITAT = ('stiri', 'stiri-articol')        # v1.24: si o stire din editia zilei (`stiri`, `titlu` = titlul stirii) poarta textul selectat
MODURI_REF = ('discuta', 'raspuns')
BUTOANE = ('claude', 'gata', 'amana', 'ignora', 'deschide')
BUTOANE_ACTIUNE = ACTIUNI_ITEM                    # butoanele care sunt actiuni (`deschide` doar deschide)

# v1.30: actiunile din Work pe o linie din fir (nu pe un item de registru). `reincearca`/`maine` se aplica ca `claude`/`amana` pe `claude:<task_id>` (acelasi drum ca
# „Give to Claude” si „Tomorrow” pe un rezultat al cozii); `anuleaza` e nou pentru consumator (`coada.py anuleaza`).
ACTIUNI_LINIE = {'reincearca': 'claude', 'maine': 'amana', 'anuleaza': 'anuleaza'}
CAMPURI_LUCRARE = frozenset(('actiune', 'zile'))
CAMPURI_URMARIRE = frozenset(('text',))
TIPURI_LINIE_LUCRU = ('lucreaza', 'info')
_RE_TASK_COADA = re.compile(r'[A-Za-z0-9._-]{1,80}')
TEXT_URMARIRE = 'Continuă de aici: ce urmează la lucrarea asta?'
REPETARE_TERMINALA = {'gata': 'gata', 'ignorat': 'ignora'}   # stare de registru -> actiunea care o repeta fara efect nou
PRIORITATI = ('urgent', 'normal', 'silent')
SURSE_MESAJ = ('scris', 'dictat', 'voce')          # `voce` (v1.8): o cerere pe care Torq o da conducatorului
STARI_MESAJ = ('preluat', 'gata', 'eroare')
TRANZITII = {'nou': ('preluat', 'gata', 'eroare'), 'preluat': ('gata', 'eroare')}

_RE_UID = re.compile(r'[0-9a-f]{12}')
_RE_MSG = re.compile(r'm_[0-9a-f]{6,16}')
_RE_FISIER_DETALII = re.compile(r'(m_[0-9a-f]{6,16})\.md')
_RE_NUME_LIVE = re.compile(r'm_[0-9a-f]{6,16}\.json(\.[0-9a-f]{6}\.tmp)?')   # ce are voie sa stearga matura din `live/`
_RE_ATASAMENT = re.compile(r'a_[0-9a-f]{12}')
_RE_FISIER_ATASAMENT = re.compile(r'a_[0-9a-f]{12}\.(%s)' % '|'.join(EXTENSII_ATASAMENT.values()))   # doar fisierele de date: `.json` (sidecar, v1.13) nu se numara
_RE_SHA256 = re.compile(r'[0-9a-f]{64}')
_RE_CONVERSATIE = re.compile(r'[A-Za-z0-9_-]{1,80}')
_RE_CARD_ID = re.compile(r'[A-Za-z0-9_-]{1,40}')
_RE_ACTIUNE_CARD = re.compile(r'[a-z0-9][a-z0-9_-]{0,39}')
_RE_NUMAR = re.compile(r'[0-9]{1,9}')
_RE_REV = re.compile(r'[0-9]{1,15}')                 # v1.9: `rev` = milisecunde de la epoca (13 cifre azi), sub 2^53
_RE_TMP_DETALII = re.compile(r'm_[0-9a-f]{6,16}\.md\.[0-9a-f]{6}\.tmp')   # ce lasa `_scrie_atomic` cand procesul moare la mijloc
TMP_VECHI_S = 300                                  # un .tmp mai vechi de 5 minute nu mai e al nimanui
_RE_SURSA_REG = re.compile(r'[a-z0-9][a-z0-9_-]{0,39}')
_RE_APLICATIE = re.compile(r'[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+')
_RE_DATA = re.compile(r'(\d{4})-(\d{2})-(\d{2})')
_RE_MOMENT = re.compile(r'(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d{1,6})?(Z|[+-]\d{2}:\d{2})')

CAMPURI_REGISTRU = frozenset(('v', 'generat', 'items', 'surse', 'veghe'))
CAMPURI_ITEM = frozenset(('id', 'sursa', 'titlu', 'de_ce', 'gravitate', 'termen', 'prima_data', 'stare',
                          'amanat_pana', 'incredere', 'actiuni', 'link'))
CAMPURI_SURSA = frozenset(('ok', 'eroare'))
CAMPURI_VEGHE = frozenset(('generat', 'total', 'ok', 'picate', 'categorii'))
# Tipurile de verificari din veghe.py; `categorii` e optional (pagina Server arata un rand pe categorie).
CATEGORII_VEGHE = frozenset(('http', 'timer', 'docker', 'putere', 'disc', 'netdata'))
CAMPURI_CATEGORIE = frozenset(('total', 'ok'))
CAMPURI_PICAT = frozenset(('nume', 'detaliu', 'jurnal'))      # `jurnal`: optional, din v1.29 (cel mult 60 de linii)
CAMPURI_ACTIUNE = frozenset(('item_id', 'actiune', 'zile', 'din'))
CAMPURI_CONSUMAT = frozenset(('rezultat', 'mesaj'))
CAMPURI_FIR_ASISTENT = frozenset(('cine', 'tip', 'text', 'titlu', 'item_id', 'task_id', 'link', 'butoane',
                                  'raspuns_la', 'push', 'optiuni', 'masina', 'ref', 'detalii', 'sugestii', 'pasi', 'pasi_total', 'durata_s', 'carduri', 'atasamente', 'loc', 'clasa', 'cheie', 'surse', 'actiune_propusa'))
CAMPURI_FIR_ION = frozenset(('cine', 'text', 'sursa', 'raspuns_la', 'ref', 'tinta', 'alegere', 'atasamente', 'loc', 'inlocuieste'))   # `loc` de la Ion se ignora: mesajul lui e mereu `chat` (v1.14)
CAMPURI_PAS = frozenset(('unealta', 'eticheta'))
CAMPURI_SURSA_RASPUNS = frozenset(('tip', 'id', 'titlu', 'pagina', 'linie', 'familie', 'cod'))   # v1.24: o sursa a raspunsului (nu `CAMPURI_SURSA`, care e a registrului)
CAMPURI_CARD = frozenset(('id', 'titlu', 'text', 'propunere'))
CAMPURI_PROPUNERE = frozenset(('actiune', 'descriere', 'dovada'))
CAMPURI_DOVADA = frozenset(('sursa', 'text'))
CAMPURI_RASPUNS_CARD = frozenset(('raspuns', 'motiv'))
CAMPURI_VOCE = frozenset(('conversatie', 'randuri'))
CAMPURI_RAND_VOCE = frozenset(('n', 'cine', 'text'))
CAMPURI_REF = frozenset(('tip', 'id', 'titlu', 'sursa', 'masina', 'mod', 'pagina', 'citat'))   # `pagina`: doar la tipul `vault` (v1.20); `citat`: la `stiri-articol` (v1.23) si `stiri` (v1.24)
CAMPURI_OPTIUNE = frozenset(('id', 'eticheta'))
CAMPURI_PREZENTA = frozenset(('activ', 'idle_s', 'versiune', 'claude', 'resurse'))
CAMPURI_CLAUDE = frozenset(('logat', 'expira', 'verificat'))
CAMPURI_RESURSE = frozenset(('cpu', 'ram', 'swap', 'grele', 'coada', 'limita'))          # v1.11: grupurile din `resurse` (fiecare optional sau null)
MAX_MB = 16 * 1024 * 1024                         # v1.11: 16 TB in MB: o garda de tip, nu o regula de produs
CAMPURI_PUSH = frozenset(('prioritate',))
CAMPURI_DETALII = frozenset(('detalii',))
CAMPURI_SETARI = frozenset(('reguli', 'liniste'))                # v1.16: PUT /api/asistent/setari
CAMPURI_EDITARE = frozenset(('text', 'titlu', 'pasi', 'pasi_total'))   # v1.5: PUT /api/asistent/fir/<id>; v1.17: `pasi`, `pasi_total`
CAMPURI_LIVE = frozenset(('text', 'unealta', 'gata'))
CAMPURI_STARE = frozenset(('stare', 'task_id', 'mesaj'))
CAMPURI_TOKEN = frozenset(('token', 'platforma', 'aplicatie', 'versiune'))
CAMPURI_TOKEN_STERS = frozenset(('token',))


# --------------------------------------------------------------------------- corpul cererii

def _fara_surogate(v, cale):
    """Un surogat izolat (`\\ud83d`) trece de `json.loads`, dar nu se poate scrie ca UTF-8: ar da 500 la
    scriere. Se respinge aici, cu calea campului (si in chei)."""
    if isinstance(v, str):
        if any('\ud800' <= c <= '\udfff' for c in v):
            raise EroareCorp('%s: caractere Unicode invalide (surogat izolat)' % cale)
    elif isinstance(v, dict):
        for k, x in v.items():
            _fara_surogate(k, '%s.%s' % (cale, k.encode('ascii', 'backslashreplace').decode()))
            _fara_surogate(x, '%s.%s' % (cale, k) if cale else k)
    elif isinstance(v, list):
        for ix, x in enumerate(v):
            _fara_surogate(x, '%s[%d]' % (cale, ix))


def _corp_json(maxim, gol_ok=False):
    """Ca `sistem._corp_json`, plus 400 cu calea campului la surogate izolate."""
    corp, eroare = _corp_json_brut(maxim, gol_ok=gol_ok)
    if eroare:
        return corp, eroare
    try:
        _fara_surogate(corp, 'corpul')
    except EroareCorp as e:
        return None, _eroare(400, str(e))
    except RecursionError:
        return None, _eroare(400, 'Body JSON invalid sau lipsa')
    return corp, None


# --------------------------------------------------------------------------- erori si acces

def _eroare(status, mesaj, **extra):
    """Forma de eroare a depozitului: `{'error': text}`. Un rand de log pe cerere esuata, cu ruta si
    statusul (corpul cererii nu se logheaza)."""
    logger.warning('Asistent: %s %s -> %d: %s', request.method, request.path, status, mesaj)
    raspuns = jsonify({'error': mesaj})
    raspuns.status_code = status
    for k, v in extra.items():
        raspuns.headers[k] = str(v)
    return raspuns


def _este_dispozitiv():
    return 'authenticated' not in session and getattr(g, 'api_token_scope', None) == 'device'


def _doar_masina(f):
    """Rutele asistentului: tokenul de dispozitiv primeste 403 (sesiunea si tokenul de masina trec).
    Se pune SUB `login_required`, ca o cerere fara autentificare sa ramana 401."""
    @functools.wraps(f)
    def decorat(*args, **kwargs):
        if _este_dispozitiv():
            return _eroare(403, 'tokenul de dispozitiv nu are voie pe aceasta ruta')
        return f(*args, **kwargs)
    return decorat


# Ce poate ridica o scriere sau o citire: discul (fisierele) sau baza (firul, v49). Rutele raspund 500 la oricare.
_ERORI_STOCARE = (OSError, sqlite3.Error)


# --------------------------------------------------------------------------- discul

def _cale(nume):
    return os.path.join(DIR_ASISTENT, nume)


def _acum():
    return datetime.now(timezone.utc)


LINISTE_IMPLICITA = '22:00-07:30'                              # orele de liniste ale lui Ion, ora Romaniei
FUS_ION = ZoneInfo('Europe/Bucharest')


def _parseaza_liniste(v):
    """`HH:MM-HH:MM` -> (minutul de inceput, minutul de sfarsit); gol sau gresit -> None."""
    m = re.fullmatch(r'(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})', v.strip())
    if not m or int(m[2]) > 59 or int(m[4]) > 59:
        return None
    a, b = int(m[1]) * 60 + int(m[2]), int(m[3]) * 60 + int(m[4])
    return (a, b) if a != b and max(a, b) < 24 * 60 else None


# v1.16: setarile lui Torq, in `app_settings` (tabela exista; fara migrare). Valoarea stocata bate mediul; lipsa ei lasa mediul.
CHEIE_REGULI, CHEIE_LINISTE = 'asistent_reguli', 'asistent_liniste'
REGULI = ('fara', 'intreaba', 'lasa', 'niciodata')
REGULA_IMPLICITA = 'intreaba'


def _setare_stocata(cheie):
    """Valoarea din `app_settings` sau None (lipsa, sau baza nu raspunde: setarile nu strica niciodata o cerere)."""
    try:
        return get_app_setting(cheie)
    except (sqlite3.Error, OSError):
        logger.exception('Asistent: setarea %s nu se poate citi', cheie)
        return None


def _liniste_text():
    """Orele de liniste in vigoare, ca text: valoarea stocata (`''` = oprite de Ion), altfel `ASISTENT_LINISTE`, altfel 22:00-07:30."""
    stocata = _setare_stocata(CHEIE_LINISTE)
    if stocata is not None:
        return stocata.strip()
    return os.environ.get('ASISTENT_LINISTE', LINISTE_IMPLICITA).strip()


def _reguli_text():
    stocata = _setare_stocata(CHEIE_REGULI)
    return stocata if stocata in REGULI else REGULA_IMPLICITA


def _interval_liniste():
    """Orele de liniste in vigoare (`_liniste_text`) -> (minutul de inceput, minutul de sfarsit); gol sau gresit -> None."""
    return _parseaza_liniste(_liniste_text())


def prioritate_cu_liniste(prioritate, acum=None):
    """Orele de liniste (decizia Knowledge `references/decizii/2026-12-05-torq-definitiv.md`, principiul 8): in intervalul
    din setarile lui Torq (v1.16; altfel `ASISTENT_LINISTE`), ora lui Ion, o notificare `normal` pleaca `silent` (vine fara sunet, pe canalul brieful-ui);
    `urgent` si `silent` raman cum sunt. `ASISTENT_LINISTE=''` opreste regula."""
    interval = _interval_liniste() if prioritate == 'normal' else None
    if not interval:
        return prioritate
    ora = (acum or _acum()).astimezone(FUS_ION)
    m, (a, b) = ora.hour * 60 + ora.minute, interval
    in_liniste = (m >= a or m < b) if a > b else (a <= m < b)
    return 'silent' if in_liniste else prioritate


def _z(moment):
    return moment.strftime('%Y-%m-%dT%H:%M:%SZ')


def _scrie_atomic(nume, octeti, moment=None):
    """Fisier alaturat (drepturi 600), fsync, apoi `os.replace`: un cititor vede ori fisierul vechi,
    ori pe cel nou. `nume` poate avea un subdirector (`detalii/<id>.md`), creat la nevoie. `moment` (datetime):
    se pune ca data modificarii, ca `ts` din detalii sa fie momentul scrierii dupa ceasul aplicatiei."""
    cale = _cale(nume)
    os.makedirs(os.path.dirname(cale), exist_ok=True)
    tmp = '%s.%s.tmp' % (cale, secrets.token_hex(3))
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as fh:
            fh.write(octeti)
            fh.flush()
            os.fsync(fh.fileno())
        if moment is not None:
            os.utime(tmp, (int(moment.timestamp()),) * 2)
        for incercare in range(5):               # Windows: un cititor deschis da PermissionError
            try:
                os.replace(tmp, cale)
                break
            except PermissionError:
                if incercare == 4:
                    raise
                time.sleep(0.1)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _json_bytes(v):
    return json.dumps(v, ensure_ascii=False).encode('utf-8')


def _jsonl_bytes(randuri):
    return ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in randuri).encode('utf-8')


_FIR = threading.Lock()


@contextlib.contextmanager
def _blocat():
    """Un singur scriitor pe fisierele asistentului: firul curent (threading) si celelalte procese
    (gunicorn are 2 workeri) printr-un fisier de blocare. Citirea nu se blocheaza. Reteaua nu se
    atinge niciodata cu blocarea luata."""
    os.makedirs(DIR_ASISTENT, exist_ok=True)
    with _FIR:
        with open(_cale(F_BLOCARE), 'a+b') as fh:
            if fcntl is not None:
                fcntl.flock(fh, fcntl.LOCK_EX)
            else:                                 # pragma: no cover - doar Windows
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                if fcntl is not None:
                    fcntl.flock(fh, fcntl.LOCK_UN)
                else:                             # pragma: no cover
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)


def _salveaza_corupte(nume, bucati):
    """Ce nu se poate citi dintr-un fisier de date NU se pierde la rescriere: se adauga (o singura data
    fiecare bucata) in `<nume>.corupt`, cu drepturi 600, si se logheaza. OSError se ridica: fara copie, fara scriere."""
    if not bucati:
        return
    cale = _cale(nume + '.corupt')
    try:
        with open(cale, 'rb') as fh:
            deja = set(fh.read().split(b'\n'))
    except FileNotFoundError:
        deja = set()
    noi = [b for b in bucati if b not in deja]
    if noi:
        os.makedirs(DIR_ASISTENT, exist_ok=True)
        fd = os.open(cale, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, 'ab') as fh:
            for b in noi:
                fh.write(b.replace(b'\n', b' ') + b'\n')
        logger.warning('Asistent: %d bucati ilizibile din %s au fost puse in %s.corupt', len(noi), nume, nume)


class _Randuri(list):
    """Lista de randuri citita strict, cu `corupte` = cate linii ilizibile a mutat citirea in `<nume>.corupt`."""
    corupte = 0


def _citeste_jsonl(nume, cheie_text, strict=False):
    """Randurile unui .jsonl: obiecte cu `cheie_text` string. Liniile se despart DOAR la `\\n` (`splitlines`
    ar rupe un rand care contine U+2028 sau U+0085, pe care `json.dumps` nu le scapa).
    `strict=True` (citirea dinaintea unei scrieri, sub blocare): o eroare de citire (alta decat fisier lipsa)
    se ridica, ca sa nu se rescrie fisierul pornind de la nimic, iar liniile stricate merg in `<nume>.corupt`.
    `strict=False` (doar citire): eroarea se logheaza si dau []; liniile stricate se sar."""
    try:
        with open(_cale(nume), 'rb') as fh:
            brut = fh.read()
    except FileNotFoundError:
        return []
    except OSError:
        if strict:
            raise
        logger.warning('Asistent: %s nu se poate citi', nume, exc_info=True)
        return []
    randuri, rele = [], []
    for nr, linie in enumerate(brut.split(b'\n'), 1):
        if not linie.strip():
            continue
        try:
            r = json.loads(linie.decode('utf-8'))
        except (ValueError, RecursionError):                 # JSONDecodeError, UnicodeDecodeError
            r = None
        if not isinstance(r, dict) or not isinstance(r.get(cheie_text), str):
            logger.warning('Asistent: %s, linia %d are alta forma; se ignora', nume, nr)
            rele.append(linie)
            continue
        randuri.append(r)
    if strict:
        _salveaza_corupte(nume, rele)
        randuri = _Randuri(randuri)
        randuri.corupte = len(rele)
    return randuri


# --------------------------------------------------------------------------- validarea registrului

def _moment(v, cale):
    """ISO 8601 cu secunde si fus (`Z` sau +HH:MM) -> datetime cu fus. Scris de mana (ca in
    `outlook._data_ora`): `fromisoformat` difera de la o versiune de Python la alta."""
    m = _RE_MOMENT.fullmatch(v) if isinstance(v, str) else None
    if m:
        an, luna, zi, ora, minut, sec = (int(x) for x in m.groups()[:6])
        fus = m.group(7)
        try:
            tz = timezone.utc if fus == 'Z' else timezone(
                (1 if fus[0] == '+' else -1) * timedelta(hours=int(fus[1:3]), minutes=int(fus[4:6])))
            return datetime(an, luna, zi, ora, minut, sec, tzinfo=tz)
        except ValueError:
            pass
    raise EroareCorp('%s: data si ora ISO cu fus, ex. 2026-11-22T07:35:00Z' % cale)


def _moment_sau_none(v):
    try:
        return _moment(v, 'ts')
    except EroareCorp:
        return None


def _nul_moment(obj, camp, cale):
    """Moment ISO, sau None cand campul lipseste ori e null."""
    if obj.get(camp) is None:
        return None
    return _moment(obj[camp], '%s.%s' % (cale, camp))


def _nul_text(obj, camp, cale, maxim):
    if obj.get(camp) is None:
        return None
    return _text(obj, camp, cale, maxim, nevid=True)


def _enum(obj, camp, cale, valori):
    v = obj.get(camp)
    if not isinstance(v, str) or v not in valori:
        raise EroareCorp('%s.%s: una din %s' % (cale, camp, '|'.join(valori)))
    return v


def _intreg(obj, camp, cale, minim, maxim):
    v = obj.get(camp)
    if isinstance(v, bool) or not isinstance(v, int) or not minim <= v <= maxim:
        raise EroareCorp('%s.%s: intreg intre %d si %d' % (cale, camp, minim, maxim))
    return v


def _fara_control(v, cale):
    if any(ord(c) < 32 or ord(c) == 127 for c in v):
        raise EroareCorp('%s: fara caractere de control' % cale)


def _cale_vault_ref(id_, cale, dispozitiv):
    """v1.20: calea din vault a unui `ref` de tip `vault`, normalizata, sau EroareCorp. Aceleasi functii ca la citire
    (`blueprints/vault.py`: `_normalizeaza` si `_rezolva_vault`, deci realpath in oglinda, componente ascunse si, pentru dispozitiv, lista de
    excluderi): ce o identitate nu poate citi, nu poate referi. Calea invalida, exclusa sau inexistenta (si vault neconfigurat) primesc ACELASI
    mesaj, ca un dispozitiv sa nu afle ce fisiere exista (aceeasi idee ca 403 inaintea lui 404 la citire)."""
    from blueprints import vault as cititor          # import tarziu: `vault.py` importa din modulul asta
    mesaj = '%s.id: calea nu e o nota sau un fisier din vault pe care il poti referi' % cale
    try:
        _fisier, calea = cititor._rezolva_vault(cititor._vault_sau_eroare(), id_, dispozitiv)
    except cititor.Refuz as e:
        if e.code == 'vault_neconfigurat':
            logger.warning('Asistent: ref de tip vault respins, vault-ul nu e configurat')
        raise EroareCorp(mesaj) from None
    except (OSError, ValueError):                    # realpath pe o cale pe care sistemul de fisiere o refuza
        raise EroareCorp(mesaj) from None
    return calea


def _ref(v, cale, dispozitiv=False):
    """Randul despre care e mesajul (tras in chat sau „Discuss”): {tip, id, titlu, sursa?, masina?, mod?}.
    `mod` lipsa sau null = `discuta`; `raspuns` (raspunsul liber la o decizie) doar la `tip: decizie`. Se stocheaza
    cu toate cheile (sursa si masina pot fi null). `sursa`, `masina` si `mod` pot lipsi SAU fi null: serverul
    intoarce ref-ul cu null pe ele, iar clientul si asistentul il retrimit asa cum l-au primit.

    v1.20, `tip: vault`: `id` e calea din vault a unei note sau a unui fisier (pana la 400 de caractere), validata cu functiile cititorului
    (`_cale_vault_ref`; `dispozitiv`: cererea vine cu tokenul de dispozitiv, deci se aplica lista de excluderi) si pastrata normalizata;
    `pagina` (1-100000, optional, null = lipsa) e doar aici, la alt tip e camp necunoscut. Ref-ul de vault se stocheaza si se intoarce mereu cu
    cheia `pagina` (null cand lipseste); celelalte tipuri nu o au."""
    _obiect(v, cale, CAMPURI_REF)
    tip = _enum(v, 'tip', cale, TIPURI_REF)
    if 'pagina' in v and tip != 'vault':
        raise EroareCorp('%s.pagina: camp necunoscut la tipul %s' % (cale, tip))
    if 'citat' in v and tip not in TIPURI_CU_CITAT:
        raise EroareCorp('%s.citat: camp necunoscut la tipul %s' % (cale, tip))
    id_ = _text(v, 'id', cale, MAX_ID_REF_VAULT if tip == 'vault' else MAX_ID_REF, nevid=True)
    _fara_control(id_, '%s.id' % cale)
    if tip == 'vault':
        id_ = _cale_vault_ref(id_, cale, dispozitiv)
    titlu = _text(v, 'titlu', cale, 140, nevid=True)
    sursa = _text(v, 'sursa', cale, 40, nevid=True) if v.get('sursa') is not None else None
    masina = _enum(v, 'masina', cale, IDS_MASINI) if v.get('masina') is not None else None
    mod = _enum(v, 'mod', cale, MODURI_REF) if v.get('mod') is not None else 'discuta'
    if mod == 'raspuns' and tip != 'decizie':
        raise EroareCorp('%s.mod: raspuns doar la tip decizie' % cale)
    ref = {'tip': tip, 'id': id_, 'titlu': titlu, 'sursa': sursa, 'masina': masina, 'mod': mod}
    if tip == 'vault':
        ref['pagina'] = _intreg(v, 'pagina', cale, 1, MAX_PAGINA_REF) if v.get('pagina') is not None else None
    if tip in TIPURI_CU_CITAT:
        citat = _text(v, 'citat', cale, MAX_CITAT_REF, nevid=True) if v.get('citat') is not None else None
        if citat is not None:
            _fara_control(citat.replace('\n', ' ').replace('\t', ' ').replace('\r', ' '), '%s.citat' % cale)
        if tip == 'stiri-articol' or citat is not None:   # v1.24: la `stiri` cheia apare doar cu un citat, ca ref-urile vechi sa ramana la fel
            ref['citat'] = citat
    return ref


def _optiuni(corp, cale):
    """1-4 optiuni {id <=40, eticheta <=60}, cu id-uri unice (`alegere` se potriveste exact pe id)."""
    lista = _lista(corp, 'optiuni', cale, 4)
    if not lista:
        raise EroareCorp('%s.optiuni: minimum 1 optiune' % cale)
    optiuni, vazute = [], set()
    for ix, o in enumerate(lista):
        c = '%s.optiuni[%d]' % (cale, ix)
        _obiect(o, c, CAMPURI_OPTIUNE)
        id_ = _text(o, 'id', c, 40, nevid=True)
        _fara_control(id_, '%s.id' % c)
        eticheta = _text(o, 'eticheta', c, 60, nevid=True)
        _fara_control(eticheta, '%s.eticheta' % c)
        if id_ in vazute:
            raise EroareCorp('%s.id: duplicat' % c)
        vazute.add(id_)
        optiuni.append({'id': id_, 'eticheta': eticheta})
    return optiuni


def _sugestii(corp, cale):
    """v1.4: 1-3 raspunsuri rapide, text <=40 de caractere dupa strip, unice (fara diferenta de majuscule), fara caractere
    de control. Se stocheaza fara spatiile de la capete: apasarea trimite exact textul ca mesaj al lui Ion."""
    lista = _lista(corp, 'sugestii', cale, MAX_SUGESTII)
    if not lista:
        raise EroareCorp('%s.sugestii: minimum 1 sugestie' % cale)
    sugestii, vazute = [], set()
    for ix, v in enumerate(lista):
        c = '%s.sugestii[%d]' % (cale, ix)
        if not isinstance(v, str):
            raise EroareCorp('%s: trebuie sa fie text' % c)
        v = v.strip()
        if not v:
            raise EroareCorp('%s: nu poate fi gol' % c)
        if len(v) > MAX_SUGESTIE:
            raise EroareCorp('%s: maximum %d de caractere' % (c, MAX_SUGESTIE))
        _fara_control(v, c)
        if v.casefold() in vazute:
            raise EroareCorp('%s: duplicat' % c)
        vazute.add(v.casefold())
        sugestii.append(v)
    return sugestii


def _pasi(corp, cale):
    """v1.7: cel mult 30 de pasi {unealta 1-80, eticheta 1-120}, fara caractere de control, camp necunoscut = 400. Se stocheaza fara
    spatiile de la capete. Lista goala e valida (raspuns fara pasi)."""
    pasi = []
    for ix, p in enumerate(_lista(corp, 'pasi', cale, MAX_PASI)):
        c = '%s.pasi[%d]' % (cale, ix)
        _obiect(p, c, CAMPURI_PAS)
        pas = {}
        for camp, maxim in (('unealta', MAX_UNEALTA), ('eticheta', MAX_ETICHETA_PAS)):
            v = _text(p, camp, c, maxim, nevid=True).strip()
            _fara_control(v, '%s.%s' % (c, camp))
            pas[camp] = v
        pasi.append(pas)
    return pasi


def _surse(corp, cale):
    """v1.24: pana la 20 de surse {tip nota|cod|manual, id, titlu, pagina?, linie?, familie?, cod?}, in ordinea trimisa, fara dubluri (acelasi tip, id, pagina, linie
    si cod: doar prima ramane). `id` = calea din vault, normalizata cu functia cititorului (`..`, componente ascunse, cai absolute: 400); `nota` se termina in `.md`,
    `manual` in `.pdf`; existenta fisierului NU se verifica (oglinda serverului poate fi in urma laptopului). `pagina` (1-100000) doar la manual, `linie` (1-10^7) doar la
    nota si cod, `cod` (<= 40) obligatoriu la cod si numai acolo, `familie` = slug (ca la `/api/vault/family`). Se stocheaza cu toate cheile (null cand lipsesc).
    Lista goala e valida."""
    from blueprints import vault as cititor          # import tarziu: `vault.py` importa din modulul asta
    surse, vazute = [], set()
    for ix, v in enumerate(_lista(corp, 'surse', cale, MAX_SURSE)):
        c = '%s.surse[%d]' % (cale, ix)
        _obiect(v, c, CAMPURI_SURSA_RASPUNS)
        tip = _enum(v, 'tip', c, TIPURI_SURSA)
        id_ = _text(v, 'id', c, MAX_ID_SURSA, nevid=True)
        _fara_control(id_, '%s.id' % c)
        try:
            id_ = cititor._normalizeaza(id_)
        except cititor.Refuz:
            raise EroareCorp('%s.id: calea trebuie sa fie relativa la vault, fara `..` si fara componente ascunse' % c) from None
        if tip in EXTENSIE_SURSA and not id_.lower().endswith(EXTENSIE_SURSA[tip]):
            raise EroareCorp('%s.id: la tipul %s calea se termina in %s' % (c, tip, EXTENSIE_SURSA[tip]))
        titlu = _text(v, 'titlu', c, MAX_TITLU_SURSA, nevid=True).strip()
        if not titlu:
            raise EroareCorp('%s.titlu: nu poate fi gol' % c)
        _fara_control(titlu, '%s.titlu' % c)
        for camp, tipuri in (('pagina', ('manual',)), ('linie', ('nota', 'cod')), ('cod', ('cod',))):
            if v.get(camp) is not None and tip not in tipuri:
                raise EroareCorp('%s.%s: doar la %s' % (c, camp, '|'.join(tipuri)))
        pagina = _intreg(v, 'pagina', c, 1, MAX_PAGINA_REF) if v.get('pagina') is not None else None
        linie = _intreg(v, 'linie', c, 1, MAX_LINIE_SURSA) if v.get('linie') is not None else None
        cod = None
        if tip == 'cod':
            cod = _text(v, 'cod', c, MAX_COD_SURSA, nevid=True).strip()
            if not cod:
                raise EroareCorp('%s.cod: nu poate fi gol' % c)
            _fara_control(cod, '%s.cod' % c)
        familie = _text(v, 'familie', c, 61, nevid=True) if v.get('familie') is not None else None
        if familie is not None and not cititor.RE_FAMILIE.match(familie):
            raise EroareCorp('%s.familie: litere mici, cifre si cratime' % c)
        cheie = (tip, id_, pagina, linie, cod)
        if cheie in vazute:
            continue
        vazute.add(cheie)
        surse.append({'tip': tip, 'id': id_, 'titlu': titlu, 'pagina': pagina, 'linie': linie, 'familie': familie, 'cod': cod})
    return surse


def _carduri(corp, cale):
    """v1.10: 1-5 carduri {id 1-40 din A-Za-z0-9_-, titlu 1-80, text 1-400, propunere?: {actiune 1-40 din a-z0-9_-, descriere 1-200}}, id-uri
    unice, fara caractere de control, camp necunoscut = 400. `propunere` lipsa sau null = cardul doar informeaza (fara da/nu). Se stocheaza cu
    `raspuns: null` si cu toate cheile (`propunere` null cand lipseste). v1.27: `propunere.dovada?: {sursa 1-20, text 1-160}` (de la ce a pornit), stocata
    `null` cand lipseste."""
    lista = _lista(corp, 'carduri', cale, MAX_CARDURI)
    if not lista:
        raise EroareCorp('%s.carduri: minimum 1 card' % cale)
    carduri, vazute = [], set()
    for ix, c in enumerate(lista):
        cc = '%s.carduri[%d]' % (cale, ix)
        _obiect(c, cc, CAMPURI_CARD)
        id_ = _text(c, 'id', cc, MAX_CARD_ID, nevid=True)
        if not _RE_CARD_ID.fullmatch(id_):
            raise EroareCorp('%s.id: 1-%d de caractere din A-Za-z0-9_-' % (cc, MAX_CARD_ID))
        if id_ in vazute:
            raise EroareCorp('%s.id: duplicat' % cc)
        vazute.add(id_)
        titlu = _text(c, 'titlu', cc, MAX_CARD_TITLU, nevid=True).strip()
        text = _text(c, 'text', cc, MAX_CARD_TEXT, nevid=True).strip()
        for camp, v in (('titlu', titlu), ('text', text)):
            _fara_control(v.replace('\n', ' '), '%s.%s' % (cc, camp))
        propunere = None
        if c.get('propunere') is not None:
            pc = '%s.propunere' % cc
            p = _obiect(c['propunere'], pc, CAMPURI_PROPUNERE)
            actiune = _text(p, 'actiune', pc, MAX_ACTIUNE_CARD, nevid=True)
            if not _RE_ACTIUNE_CARD.fullmatch(actiune):
                raise EroareCorp('%s.actiune: 1-%d de caractere din a-z0-9_- (un fel de propunere, ex. curata-inbox)' % (pc, MAX_ACTIUNE_CARD))
            descriere = _text(p, 'descriere', pc, MAX_DESCRIERE_CARD, nevid=True).strip()
            _fara_control(descriere, '%s.descriere' % pc)
            dovada = None
            if p.get('dovada') is not None:
                dc = '%s.dovada' % pc
                d = _obiect(p['dovada'], dc, CAMPURI_DOVADA)
                dovada = {'sursa': _text(d, 'sursa', dc, MAX_SURSA_DOVADA, nevid=True).strip(), 'text': _text(d, 'text', dc, MAX_TEXT_DOVADA, nevid=True).strip()}
                if not dovada['sursa'] or not dovada['text']:
                    raise EroareCorp('%s: sursa si text nu pot fi goale' % dc)
                for k in ('sursa', 'text'):
                    _fara_control(dovada[k], '%s.%s' % (dc, k))
            propunere = {'actiune': actiune, 'descriere': descriere, 'dovada': dovada}
        carduri.append({'id': id_, 'titlu': titlu, 'text': text, 'propunere': propunere, 'raspuns': None})
    return carduri


def _atasamente(corp, cale):
    """v1.7: 1-4 id-uri `a_<12 hex>` unice, fiecare cu fisier pe disc (altfel 400, cu calea elementului)."""
    ids = _lista(corp, 'atasamente', cale, MAX_ATASAMENTE_MESAJ)
    if not ids:
        raise EroareCorp('%s.atasamente: minimum 1 atasament' % cale)
    for ix, id_ in enumerate(ids):
        c = '%s.atasamente[%d]' % (cale, ix)
        if not isinstance(id_, str) or not _RE_ATASAMENT.fullmatch(id_):
            raise EroareCorp('%s: id de atasament (a_...)' % c)
        if ids.index(id_) != ix:
            raise EroareCorp('%s: duplicat' % c)
        if _gaseste_atasament(id_) is None:
            raise EroareCorp('%s: atasament necunoscut' % c)
    return list(ids)


# Caractere care nu au ce cauta intr-un link: de control (C0, DEL, C1), separatoare de linie si de paragraf,
# marcajele de directie (bidi) cu care un nume de fisier sau un host se poate rasturna la afisare.
_LINK_INTERZISE = frozenset(chr(c) for c in (*range(0, 32), *range(127, 160), 0x061C, 0x200E, 0x200F,
                                             *range(0x2028, 0x202F), *range(0x2066, 0x206A), 0xFEFF))
_RE_PROCENT_PERICULOS = re.compile(r'%(2e|2f|5c|00)', re.IGNORECASE)


def _link(obj, camp, cale):
    """Cale relativa din vault sau `https://host/...`. None cand lipseste.
    Relativa: fara `/` sau `\\` la inceput, fara `:` (nicio schema), fara segment `..`, fara `%2e`/`%2f`/`%5c`/`%00`
    (un `%2e%2e` decodat mai tarziu de un client ar iesi din vault). https: cu host, fara user:parola@,
    fara spatii. Oricare: fara caractere de control sau de directie."""
    if obj.get(camp) is None:
        return None
    v = _text(obj, camp, cale, 500, nevid=True)
    c = '%s.%s' % (cale, camp)
    if any(ch in _LINK_INTERZISE for ch in v):
        raise EroareCorp('%s: fara caractere de control sau de directie' % c)
    if v.startswith('https://'):
        try:
            parti = urllib.parse.urlsplit(v)
            host = parti.hostname
            parti.port                                         # ridica ValueError la un port invalid
        except ValueError:
            raise EroareCorp('%s: https:// cu host valid' % c)
        if not host or '@' in parti.netloc or any(ch.isspace() or ch == '\\' for ch in v):
            raise EroareCorp('%s: https:// cu host, fara user:parola@, fara spatii' % c)
        return v
    if (v.startswith(('/', '\\')) or ':' in v or '\\' in v or '..' in v.split('/')
            or _RE_PROCENT_PERICULOS.search(v)):
        raise EroareCorp('%s: cale relativa din vault sau https://' % c)
    return v


def _item(it, cale, ids):
    _obiect(it, cale, CAMPURI_ITEM)
    id_ = _text(it, 'id', cale, 120, nevid=True)
    _fara_control(id_, '%s.id' % cale)
    if id_ in ids:
        raise EroareCorp('%s.id: duplicat in registru' % cale)
    ids.add(id_)
    _enum(it, 'sursa', cale, SURSE_ITEM)
    _text(it, 'titlu', cale, 140, nevid=True)
    _text(it, 'de_ce', cale, 200)
    _enum(it, 'gravitate', cale, GRAVITATI)
    termen = it.get('termen')
    if termen is not None:
        m = _RE_DATA.fullmatch(termen) if isinstance(termen, str) else None
        try:
            if not m:
                raise ValueError
            datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            raise EroareCorp('%s.termen: AAAA-LL-ZZ sau null' % cale)
    _nul_moment(it, 'prima_data', cale)
    stare = _enum(it, 'stare', cale, STARI_ITEM)
    pana = _nul_moment(it, 'amanat_pana', cale)
    if stare == 'amanat' and pana is None:
        raise EroareCorp('%s.amanat_pana: obligatoriu cand stare e amanat' % cale)
    _enum(it, 'incredere', cale, INCREDERI)
    actiuni = _lista(it, 'actiuni', cale, len(ACTIUNI_ITEM))
    for ix, a in enumerate(actiuni):
        if not isinstance(a, str) or a not in ACTIUNI_ITEM:
            raise EroareCorp('%s.actiuni[%d]: una din %s' % (cale, ix, '|'.join(ACTIUNI_ITEM)))
    if len(set(actiuni)) != len(actiuni):
        raise EroareCorp('%s.actiuni: valori duplicate' % cale)
    link = _link(it, 'link', cale)
    return {'id': id_, 'sursa': it['sursa'], 'titlu': it['titlu'], 'de_ce': it['de_ce'],
            'gravitate': it['gravitate'], 'termen': termen, 'prima_data': it.get('prima_data'),
            'stare': stare, 'amanat_pana': it.get('amanat_pana'), 'incredere': it['incredere'],
            'actiuni': list(actiuni), 'link': link}


def _veghe(v, cale):
    _obiect(v, cale, CAMPURI_VEGHE)
    _moment(v.get('generat'), '%s.generat' % cale)
    total = _intreg(v, 'total', cale, 0, 10000)
    ok = _intreg(v, 'ok', cale, 0, 10000)
    if ok > total:
        raise EroareCorp('%s.ok: nu poate depasi total' % cale)
    picate = []
    for ix, p in enumerate(_lista(v, 'picate', cale, MAX_PICATE)):
        c = '%s.picate[%d]' % (cale, ix)
        _obiect(p, c, CAMPURI_PICAT)
        intrare = {'nume': _text(p, 'nume', c, 120, nevid=True), 'detaliu': _text(p, 'detaliu', c, 200)}
        if 'jurnal' in p:
            linii = _lista(p, 'jurnal', c, jurnal_linii.MAX_LINII)
            if any(not isinstance(x, str) for x in linii):
                raise EroareCorp('%s.jurnal: lista de texte' % c)
            curat = jurnal_linii.curata(linii)
            if curat:
                intrare['jurnal'] = curat
        picate.append(intrare)
    rez = {'generat': v['generat'], 'total': total, 'ok': ok, 'picate': picate}
    if 'categorii' in v:
        cc = '%s.categorii' % cale
        _obiect(v['categorii'], cc, CATEGORII_VEGHE)
        categorii = {}
        for tip in sorted(v['categorii']):
            c = '%s.%s' % (cc, tip)
            _obiect(v['categorii'][tip], c, CAMPURI_CATEGORIE)
            t, k = _intreg(v['categorii'][tip], 'total', c, 0, 10000), _intreg(v['categorii'][tip], 'ok', c, 0, 10000)
            if k > t:
                raise EroareCorp('%s.ok: nu poate depasi total' % c)
            categorii[tip] = {'total': t, 'ok': k}
        rez['categorii'] = categorii
    return rez


def valideaza_registru(corp):
    """Corpul JSON -> registrul de scris (exact campurile din contract), sau EroareCorp cu calea
    campului. Nu scrie nimic."""
    _obiect(corp, 'corpul', CAMPURI_REGISTRU)
    if corp.get('v') != 1 or isinstance(corp.get('v'), bool):
        raise EroareCorp('v: trebuie sa fie 1')
    _moment(corp.get('generat'), 'generat')
    ids, items = set(), []
    for ix, it in enumerate(_lista(corp, 'items', 'corpul', MAX_ITEMI)):
        items.append(_item(it, 'items[%d]' % ix, ids))
    surse = corp.get('surse')
    if not isinstance(surse, dict):
        raise EroareCorp('surse: trebuie sa fie obiect')
    if len(surse) > MAX_SURSE:
        raise EroareCorp('surse: maximum %d de surse' % MAX_SURSE)
    surse_noi = {}
    for nume, s in surse.items():
        cale = 'surse.%s' % nume
        if not _RE_SURSA_REG.fullmatch(nume):
            raise EroareCorp('%s: nume de sursa 1-40 de caractere din a-z 0-9 _ -' % cale)
        _obiect(s, cale, CAMPURI_SURSA)
        if not isinstance(s.get('ok'), bool):
            raise EroareCorp('%s.ok: trebuie sa fie true sau false' % cale)
        surse_noi[nume] = {'ok': s['ok']}
        if 'eroare' in s:
            surse_noi[nume]['eroare'] = _text(s, 'eroare', cale, 200)
    registru = {'v': 1, 'generat': corp['generat'], 'items': items, 'surse': surse_noi, 'veghe': None}
    if corp.get('veghe') is not None:
        registru['veghe'] = _veghe(corp['veghe'], 'veghe')
    return registru


def _citeste_registru(strict=False):
    """Registrul stocat, sau None cand lipseste ori nu mai respecta contractul (se logheaza; un registru
    stricat e inlocuit la urmatorul PUT, fiindca asistentul retrimite starea completa). `strict`: o eroare
    de citire a fisierului (permisiuni, disc) se ridica in loc sa treaca drept „lipsa”."""
    try:
        with open(_cale(F_REGISTRU), 'rb') as fh:
            return valideaza_registru(json.loads(fh.read().decode('utf-8')))
    except FileNotFoundError:
        return None
    except OSError as e:
        if strict:
            raise
        logger.warning('Asistent: %s nu se poate citi (%s); se ignora', F_REGISTRU, e)
        return None
    except (ValueError, RecursionError) as e:            # EroareCorp, JSONDecodeError, UnicodeDecodeError
        logger.warning('Asistent: %s nu se poate citi (%s); se ignora', F_REGISTRU, e)
        return None


def _activ(it, acum):
    """Itemul se arata: stare nou|vazut, sau amanat cu `amanat_pana` trecut. Gata, ignorat si
    la_claude raman ascunse pana cand asistentul le schimba."""
    if it['stare'] in STARI_ACTIVE:
        return True
    return it['stare'] == 'amanat' and it['amanat_pana'] is not None and _moment(it['amanat_pana'], 'x') <= acum


# --------------------------------------------------------------------------- actiuni

def _scrie_actiuni(randuri):
    """Rescrie atomic actiuni.jsonl, taind cele mai vechi randuri CONSUMATE peste 500; cele in
    asteptare nu se taie niciodata (sunt cel mult cate un item din registru, deci cel mult 300)."""
    exces = len(randuri) - MAX_RANDURI_ACTIUNI
    pastrate = []
    for r in randuri:
        if exces > 0 and r.get('stare') == 'consumat':
            exces -= 1
            continue
        pastrate.append(r)
    _scrie_atomic(F_ACTIUNI, _jsonl_bytes(pastrate))


def _citeste_actiuni(strict=False):
    return _citeste_jsonl(F_ACTIUNI, 'uid', strict)


def _in_asteptare(r):
    return r.get('stare') == 'asteapta'


# --------------------------------------------------------------------------- fir

def _fir_scriere(taie=True):
    """O scriere pe fir (`asistent_fir.scrie`): tranzactie scurta (`BEGIN IMMEDIATE`), serializata de SQLite intre fire si procesele gunicorn,
    fara `_blocat()`. La iesire: plafonul pe fiecare `loc` (v1.14), `rev` pe randurile atinse si maturarea fisierelor de detalii, apoi `COMMIT`; la o exceptie,
    `ROLLBACK`. Un `return` din bloc inchide normal (fara nicio scriere nu se schimba nimic)."""
    return asistent_fir.scrie(int(_acum().timestamp() * 1000), None, _matura_detalii, taie=taie)


def _fir_citire(snapshot=False):
    """O conexiune de citire a firului. `snapshot`: citirile din bloc vad aceeasi stare (o tranzactie de citire, WAL), ca `fir_rev` si
    fereastra sa nu vina din doua momente."""
    return asistent_fir.citire(snapshot_=snapshot)


def _de_la_ora(acum):
    """Pragul de la care `asistent_fir.ts_recente` aduce `ts`-urile ferestrei de o ora: cu o zi in plus, fiindca prefiltrul e o comparatie de text
    (un `ts` cu alt fus ar iesi gresit); fereastra exacta o taie apelantul, dupa ce parseaza fiecare moment."""
    return _z(acum - timedelta(hours=1, days=1))


def importa_fir_vechi():
    """Pornire (o data pe proces, din `app.py`, dupa `init_db`): firul din `fir.jsonl` (de dinainte de v49) intra in tabela `asistent_fir`, DOAR
    cand tabela e goala, apoi fisierul se redenumeste in `fir.jsonl.bak` (nu se sterge). Idempotent: fara fisier nu face nimic, iar cu tabela
    plina il lasa pe loc si logheaza (ex. dupa o intoarcere la codul vechi si o noua urcare: ambele ramase, ca sa decida omul). Doi workeri care
    pornesc deodata: importul ruleaza intr-o tranzactie de scriere care re-verifica tabela, deci il face unul singur. Liniile ilizibile (JSON
    stricat, fara `id`) merg in `fir.jsonl.corupt`, ca la vechea citire stricta; ordinea si `rev` ale randurilor se pastreaza (cele fara `rev`, de
    dinaintea v1.9, il primesc la inchidere), iar `_h` (amprenta vechiului format) nu se mai pastreaza. Intoarce {importate, duplicate, ilizibile,
    copie} sau None cand n-a avut ce face."""
    cale = _cale(F_FIR)
    if not os.path.isfile(cale):
        return None
    with _fir_citire() as conn:
        deja = asistent_fir.numara(conn)
    if deja:
        logger.warning('Asistent: %s exista, dar asistent_fir are %d randuri: nu se importa (ambele raman)', F_FIR, deja)
        return None
    randuri = _citeste_jsonl(F_FIR, 'id', strict=True)
    ilizibile = randuri.corupte
    respinse, duplicate, importate = [], 0, 0
    with _fir_scriere(taie=False) as fir:
        if asistent_fir.numara(fir.conn):                      # alt worker a importat intre timp
            return None
        for r in randuri:
            try:
                scris = fir.adauga(r, ignora_duplicat=True)
            except UnicodeEncodeError:                          # un surogat izolat nu se poate scrie ca UTF-8
                respinse.append(json.dumps(r, ensure_ascii=True).encode('ascii'))
                continue
            importate += scris
            duplicate += not scris
    if respinse:
        _salveaza_corupte(F_FIR, respinse)
    bak = cale + '.bak'
    if os.path.exists(bak):
        bak = '%s.bak.%s' % (cale, _acum().strftime('%Y%m%dT%H%M%SZ'))
    os.replace(cale, bak)
    logger.info('Asistent: %d mesaje importate din %s in asistent_fir (%d duplicate, %d ilizibile); fisierul vechi: %s',
                importate, F_FIR, duplicate, ilizibile + len(respinse), os.path.basename(bak))
    return {'importate': importate, 'duplicate': duplicate, 'ilizibile': ilizibile + len(respinse), 'copie': bak}


def _butoane_in_fir(item_id):
    """Butoanele cu care mesajele asistentului din fir poarta `item_id` (reuniunea, in ordinea `BUTOANE`), sau None daca
    niciun mesaj nu-l poarta."""
    with _fir_citire() as conn:
        gasite = [r for r in asistent_fir.ale_asistentului(conn) if r.get('item_id') == item_id]
    if not gasite:
        return None
    toate = {b for r in gasite for b in (r.get('butoane') if isinstance(r.get('butoane'), list) else [])}
    return [b for b in BUTOANE if b in toate]


def _rev(r):
    """`rev` stocat pe un rand (intreg), sau 0 la un rand care n-a mai fost scris de la v1.9."""
    v = r.get('rev')
    return v if type(v) is int and v > 0 else 0


def _id_mesaj(fir):
    """Un id de mesaj liber (`m_` + 6 cifre hex), verificat in tranzactia de scriere `fir`."""
    return fir.id_nou(lambda: 'm_' + secrets.token_hex(3))


def _card(c):
    """Cardul din fisier -> forma din contract (v1.10): cheile fixe, `propunere` si `raspuns` null cand lipsesc. v1.27: `propunere.dovada` (null la un card
    de dinainte) si `vazut` (momentul in care a fost pe ecran, sau null)."""
    prop = c.get('propunere') if isinstance(c.get('propunere'), dict) else None
    if prop is not None:
        prop = dict(prop, dovada=prop.get('dovada') if isinstance(prop.get('dovada'), dict) else None)
    return {'id': c.get('id'), 'titlu': c.get('titlu'), 'text': c.get('text'), 'propunere': prop,
            'raspuns': c.get('raspuns') if isinstance(c.get('raspuns'), dict) else None,
            'vazut': c.get('vazut') if isinstance(c.get('vazut'), str) else None}


def _actiune_propusa(corp, sugestii):
    """v1.31: eticheta pastilei-actiune; trebuie sa fie una dintre `sugestii` (fara diferenta de majuscule). Intoarce textul sugestiei, ca Torqa sa le
    potriveasca exact."""
    v = corp.get('actiune_propusa')
    if not isinstance(v, str) or not v.strip():
        raise EroareCorp('corpul.actiune_propusa: text nevid')
    gasit = [x for x in sugestii if x.casefold() == v.strip().casefold()]
    if not gasit:
        raise EroareCorp('corpul.actiune_propusa: trebuie sa fie una dintre sugestii')
    return gasit[0]


def _mesaj(r, cu_detalii):
    """Randul din fisier -> forma din contract (campurile lipsa devin null). `cu_detalii`: id-urile care au fisier
    de detalii (`_ids_detalii()`, citit o data pe cerere); detaliile nu intra in fir, doar `are_detalii`."""
    return {'id': r['id'], 'ts': r.get('ts'), 'cine': r.get('cine'), 'tip': r.get('tip'),
            'titlu': r.get('titlu'), 'text': r.get('text', ''), 'sursa': r.get('sursa'),
            'item_id': r.get('item_id'), 'task_id': r.get('task_id'), 'link': r.get('link'),
            'butoane': r.get('butoane') if isinstance(r.get('butoane'), list) else [],
            'raspuns_la': r.get('raspuns_la'), 'stare': r.get('stare'),
            'stare_detaliu': r.get('stare_detaliu'), 'via': r.get('via'),
            'ref': r.get('ref') if isinstance(r.get('ref'), dict) else None,
            'tinta': r.get('tinta') or ('auto' if r.get('cine') == 'ion' else None),
            'alegere': r.get('alegere'),
            'optiuni': r.get('optiuni') if isinstance(r.get('optiuni'), list) else [],
            'sugestii': r.get('sugestii') if isinstance(r.get('sugestii'), list) else [],
            'actualizat': r.get('actualizat'),
            'pasi': r.get('pasi') if isinstance(r.get('pasi'), list) else [],
            'durata_s': r.get('durata_s') if isinstance(r.get('durata_s'), int) and not isinstance(r.get('durata_s'), bool) else None,
            'oprire_ceruta': r.get('oprire_ceruta') if isinstance(r.get('oprire_ceruta'), str) else None,
            'atasamente': r.get('atasamente') if isinstance(r.get('atasamente'), list) else [],
            # v1.13: calculat la citire (din `<id>.json` de langa fisier), nu stocat; doar id-urile care au fisier pe disc, in ordinea din `atasamente`
            'fisiere': _fisiere(r['atasamente']) if isinstance(r.get('atasamente'), list) else [],
            'conversatie': r.get('conversatie') if isinstance(r.get('conversatie'), str) else None,
            'n': r.get('n') if isinstance(r.get('n'), int) and not isinstance(r.get('n'), bool) else None,
            'masina': r.get('masina'),
            'raspuns': r.get('raspuns') if isinstance(r.get('raspuns'), dict) else None,
            'carduri': [_card(c) for c in r['carduri'] if isinstance(c, dict)] if isinstance(r.get('carduri'), list) else [],
            'card': r.get('card') if isinstance(r.get('card'), dict) else None,
            'surse': [x for x in r['surse'] if isinstance(x, dict)] if isinstance(r.get('surse'), list) else [],      # v1.24
            'are_detalii': r['id'] in cu_detalii,
            'inlocuit_de': r['inlocuit_de'] if isinstance(r.get('inlocuit_de'), str) else None,      # v1.28
            'rev': _rev(r),
            'loc': r['loc'] if r.get('loc') in LOCURI else 'chat',             # v1.14: unde se arata mesajul (orice rand are `loc` dupa migrarea v50)
            # v1.12: doar cand mesajul il are (evenimentul de predare); celelalte mesaje isi pastreaza forma. v1.18: `browser` (cardul inghetat) nu se mai serveste
            **{c: r[c] for c in ('eveniment',) if isinstance(r.get(c), dict)},
            # v1.31: doar pe mesajul care propune o trimitere, o stergere sau o partajare
            **({'actiune_propusa': r['actiune_propusa']} if isinstance(r.get('actiune_propusa'), str) else {}),
            # v1.17: doar la `lucreaza` cand lucrarea isi stie totalul; celelalte mesaje isi pastreaza forma
            **({'pasi_total': r['pasi_total']} if isinstance(r.get('pasi_total'), int) and not isinstance(r.get('pasi_total'), bool) else {})}


# --------------------------------------------------------------------------- detalii (v1.2)

def _detalii_text(corp, cale):
    """`detalii`: text Markdown, 1-65 536 de caractere DUPA strip. Surogatele singure le respinge deja `_corp_json`,
    pe tot corpul, cu calea campului. Intoarce textul fara spatiile de la capete (asa se si stocheaza)."""
    v = _text(corp, 'detalii', cale, MAX_CORP_DETALII, nevid=True).strip()
    if len(v) > MAX_DETALII:
        raise EroareCorp('%s.detalii: maximum %d de caractere (dupa strip)' % (cale, MAX_DETALII))
    return v


def _nume_detalii(id_):
    """Numele (relativ la DIR_ASISTENT) fisierului de detalii al unui mesaj. Id-ul se potriveste STRICT cu
    `m_<6-16 cifre hex>`: nu poate contine `/`, `\\`, `..` sau NUL, deci numele nu iese din `detalii/`. A doua garda,
    dupa cea din rute: o functie de disc nu se bazeaza pe faptul ca apelantul a verificat."""
    if not isinstance(id_, str) or not _RE_MSG.fullmatch(id_):
        raise ValueError('id de mesaj invalid')
    return os.path.join(D_DETALII, id_ + '.md')


def _nume_din_detalii():
    """Numele din `detalii/`; lipsa directorului = nimic. OSError se ridica."""
    try:
        return os.listdir(_cale(D_DETALII))
    except FileNotFoundError:
        return []


def _ids_detalii():
    """Id-urile mesajelor care au fisier de detalii (o singura listare de director pe cerere). Un director care
    nu se poate citi se logheaza si da multimea goala: GET-ul principal nu cade pentru o functie auxiliara."""
    try:
        nume = _nume_din_detalii()
    except OSError:
        logger.warning('Asistent: %s/ nu se poate citi', D_DETALII, exc_info=True)
        return set()
    return {m.group(1) for m in map(_RE_FISIER_DETALII.fullmatch, nume) if m}


def _citeste_detalii(id_):
    """(text, ts) sau None cand fisierul lipseste; `ts` = data modificarii (o pune `_scrie_atomic` din ceasul
    aplicatiei). OSError sau UnicodeDecodeError se ridica."""
    with contextlib.suppress(FileNotFoundError):
        with open(_cale(_nume_detalii(id_)), 'rb') as fh:
            octeti = fh.read()
            modificat = os.fstat(fh.fileno()).st_mtime
        return octeti.decode('utf-8'), _z(datetime.fromtimestamp(modificat, timezone.utc))
    return None


def _scrie_detalii(id_, text):
    _scrie_atomic(_nume_detalii(id_), text.encode('utf-8'), _acum())


def _sterge_detalii(id_):
    with contextlib.suppress(FileNotFoundError):
        os.remove(_cale(_nume_detalii(id_)))


def _sterge_tmp(nume):
    with contextlib.suppress(FileNotFoundError):
        os.remove(_cale(os.path.join(D_DETALII, nume)))


def _matura_detalii(ramase):
    """Sterge din `detalii/` (1) fisierele al caror mesaj nu e in `ramase` (multimea id-urilor din firul tocmai scris) si
    (2) `m_<hex>.md.<hex>.tmp` mai vechi de TMP_VECHI_S, ramase de la un proces mort in mijlocul unei scrieri. Acopera
    mesajul scos la plafon si orice orfan lasat de o oprire intre scrierea fisierului si cea a firului. Doar sub
    `_blocat()` (deci niciun .tmp nu e al unei scrieri in curs). Un id care apare in `fir.jsonl.corupt` NU se sterge:
    mesajul lui a fost mutat acolo ca ilizibil, iar cine il repara trebuie sa-si gaseasca detaliile. Fara efect asupra
    raspunsului: firul e deja scris, deci o eroare de disc se logheaza, iar urmatoarea scriere reia stergerea."""
    try:
        nume = _nume_din_detalii()
    except OSError:
        logger.warning('Asistent: %s/ nu se poate citi; nu se matura', D_DETALII, exc_info=True)
        return
    orfane = {m.group(1) for m in map(_RE_FISIER_DETALII.fullmatch, nume) if m} - set(ramase)
    if orfane:
        try:
            with open(_cale(F_FIR + '.corupt'), 'rb') as fh:
                corupt = fh.read()
        except FileNotFoundError:
            corupt = b''
        except OSError:
            logger.warning('Asistent: %s.corupt nu se poate citi; fisierele fara mesaj raman', F_FIR, exc_info=True)
            orfane = set()
        orfane = {i for i in orfane if i.encode('ascii') not in corupt}
    vechi = []
    for n in nume:
        if _RE_TMP_DETALII.fullmatch(n):
            with contextlib.suppress(OSError):
                if time.time() - os.stat(_cale(os.path.join(D_DETALII, n))).st_mtime > TMP_VECHI_S:
                    vechi.append(n)
    for sterge, ce in [(_sterge_detalii, i) for i in sorted(orfane)] + [(_sterge_tmp, n) for n in vechi]:
        try:
            sterge(ce)
        except OSError:
            logger.warning('Asistent: %s/%s nu s-a putut sterge', D_DETALII, ce, exc_info=True)


# --------------------------------------------------------------------------- atasamente (v1.7)

def _gaseste_atasament(id_):
    """(cale absoluta, tip) al fisierului unui atasament, sau None. Id-ul se potriveste STRICT cu `a_<12 hex>` (nu poate contine
    `/`, `\\`, `..` sau NUL), iar extensia vine dintr-o lista inchisa: numele nu iese din `atasamente/`. Cale absoluta, fiindca
    `send_file` socoteste o cale relativa fata de directorul aplicatiei, nu al procesului."""
    if not isinstance(id_, str) or not _RE_ATASAMENT.fullmatch(id_):
        return None
    for tip, ext in EXTENSII_ATASAMENT.items():
        cale = os.path.abspath(_cale(os.path.join(D_ATASAMENTE, '%s.%s' % (id_, ext))))
        if os.path.isfile(cale):
            return cale, tip
    return None


def _tip_office(octeti):
    """Tipul unui ZIP Office (xlsx, docx, pptx) dupa membrii lui, sau None. ZIP-ul trebuie sa se deschida cu `zipfile` si sa aiba
    `[Content_Types].xml` si membrul principal al tipului (`xl/workbook.xml`, `word/document.xml`, `ppt/presentation.xml`). Cu macro-uri
    (`*/vbaProject.bin` sau un tip de continut `macroEnabled`: .xlsm, .docm, .pptm) nu e tip permis. Nu se extrage nimic din arhiva: se citesc doar
    lista membrilor si `[Content_Types].xml` (cel mult 1 MB)."""
    try:
        with zipfile.ZipFile(io.BytesIO(octeti)) as z:
            membri = set(z.namelist())
            if '[Content_Types].xml' not in membri:
                return None
            tip = next((t for m, t in TIPURI_OFFICE.items() if m in membri), None)
            if tip is None or {'xl/vbaProject.bin', 'word/vbaProject.bin', 'ppt/vbaProject.bin'} & membri:
                return None
            with z.open('[Content_Types].xml') as fh:
                if b'macroEnabled' in fh.read(1024 * 1024 + 1):
                    return None
            return tip
    except Exception:                                  # ZIP stricat, trunchiat, cu compresie necunoscuta: nu e un tip permis, nu o eroare a serverului
        return None


def _tip_text(octeti, extensie):
    """Markdown, CSV sau text simplu: UTF-8 valid (BOM permis), fara NUL. Numele (`extensie`, fara punct, minuscule) conteaza doar aici:
    `md`/`markdown`, `csv`, orice altceva = text. HTML si SVG (dupa nume sau dupa inceputul continutului) si executabilele din `EXTENSII_REFUZATE`
    nu sunt text: 415, ca sa nu intre nimic care s-ar putea servi ca pagina."""
    if b'\x00' in octeti:
        return None
    try:
        octeti.decode('utf-8')
    except UnicodeDecodeError:
        return None
    inceput = octeti[:512].lstrip(b'\xef\xbb\xbf \t\r\n').lower()
    if inceput.startswith(SEMNE_MARCAJ) or (inceput.startswith(b'<?xml') and b'<svg' in inceput) or extensie in EXTENSII_REFUZATE:
        return None
    if extensie in ('md', 'markdown'):
        return TIP_MD
    return TIP_CSV if extensie == 'csv' else TIP_TXT


def _este_mp3(octeti):
    """v1.19: MP3 = antetul ID3v2 (un text care incepe cu „ID3 ” nu trece) sau un antet de cadru MPEG audio Layer III (11 biti de sincronizare,
    versiune nerezervata, strat 01, rata de biti si frecventa nerezervate). ADTS (AAC brut, strat 00) si BOM-ul UTF-16 LE (`\xff\xfe`, ar fi Layer I)
    nu trec. JPEG (`\xff\xd8`) iese inainte, la semnatura lui."""
    if octeti.startswith(b'ID3'):                    # antetul ID3v2: versiunea 2-4, marimea in 4 octeti de cate 7 biti
        return len(octeti) >= 10 and octeti[3] in (2, 3, 4) and all(b < 0x80 for b in octeti[6:10])
    if len(octeti) < 4 or octeti[0] != 0xFF or octeti[1] & 0xE0 != 0xE0:
        return False
    versiune, strat = (octeti[1] >> 3) & 3, (octeti[1] >> 1) & 3
    rata, frecventa = octeti[2] >> 4, (octeti[2] >> 2) & 3
    return versiune != 1 and strat == 1 and rata not in (0, 15) and frecventa != 3


def _tip_media(octeti, extensie):
    """v1.19: tipul audio/video dupa octeti, sau None. WAV = `RIFF....WAVE`; Ogg = `OggS` (servit `audio/ogg`); WebM = antet EBML cu
    DocType `webm` (Matroska `.mkv` nu); MP4/M4A = cutia `ftyp` cu o marca de pe lista (`MARCI_M4A` -> audio/mp4, `MARCI_MP4` -> video/mp4;
    un MP4 doar cu sunet, cu marca generica, e audio/mp4 cand numele spune `.m4a`); MP3 dupa `_este_mp3`."""
    if octeti[:4] == b'RIFF' and octeti[8:12] == b'WAVE':
        return TIP_WAV
    if octeti.startswith(b'OggS'):
        return TIP_OGG
    if octeti.startswith(b'\x1a\x45\xdf\xa3'):
        antet = octeti[:64]
        i = antet.find(b'\x42\x82')                  # elementul DocType al antetului EBML
        return TIP_WEBM if i >= 0 and antet[i + 3:i + 7] == b'webm' else None
    if octeti[4:8] == b'ftyp':
        marca = octeti[8:12]
        if marca in MARCI_M4A or (marca in MARCI_MP4 and extensie == 'm4a'):
            return TIP_M4A
        return TIP_MP4 if marca in MARCI_MP4 else None
    return TIP_MP3 if _este_mp3(octeti) else None


def _tip_dupa_octeti(octeti, extensie=''):
    """Tipul fisierului dupa octeti (nu dupa ce spune clientul), sau None. Imaginile si PDF-ul dupa semnatura, Office dupa membrii ZIP-ului,
    audio/video dupa antetul containerului (v1.19, `_tip_media`), textele dupa UTF-8 valid fara NUL; `extensie` (a numelui trimis) conteaza doar
    la texte si la M4A cu marca generica."""
    if octeti.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if octeti.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if octeti[:4] == b'RIFF' and octeti[8:12] == b'WEBP':
        return 'image/webp'
    if octeti[:6] in (b'GIF87a', b'GIF89a'):
        return 'image/gif'
    if octeti.startswith(b'%PDF-'):
        return 'application/pdf'
    if octeti.startswith(b'PK\x03\x04'):
        return _tip_office(octeti)
    media = _tip_media(octeti, extensie)
    if media is not None:
        return media
    return _tip_text(octeti, extensie)


_NUME_INTERZISE = frozenset('/\\:*?"<>|')


def _baza_nume(brut):
    """v1.13: numele dat de client, curatat: doar numele de baza (fara cale), fara caractere de control sau de directie (cele din `_LINK_INTERZISE`) si fara
    `/ \\ : * ? " < > |`, fara spatii (si puncte) la capete. Poate pastra extensia veche; `_nume_final` o inlocuieste. Gol cand nu ramane nimic."""
    if not isinstance(brut, str):
        return ''
    brut = brut.replace('\\', '/').rsplit('/', 1)[-1]
    return ''.join(c for c in brut if c not in _LINK_INTERZISE and c not in _NUME_INTERZISE).strip().rstrip('. ')


def _extensie_baza(baza):
    """Extensia (fara punct, minuscule) a unui nume curatat, sau `''` fara punct."""
    return baza.rpartition('.')[2].lower() if '.' in baza else ''


def _nume_final(baza, ext, id_):
    """v1.13: numele pastrat al atasamentului: `baza` (de la `_baza_nume`) fara extensia veche (doar una cunoscuta, `EXTENSII_DE_INLOCUIT`: in
    `Plan 1.5` sau `Oferta v1.2` partea de dupa punct e versiune, nu extensie), cu extensia tipului din octeti (`Montaj.xlsx`; `poza.png` care e
    JPEG devine `poza.jpg`), cel mult 120 de caractere cu tot cu extensie. Gol dupa curatare: `<id>.<ext>`."""
    stem, punct, veche = baza.rpartition('.')
    if punct and veche.lower() in EXTENSII_DE_INLOCUIT:
        baza = stem
    stem = baza[:MAX_NUME_ATASAMENT - len(ext) - 1].rstrip('. ')
    return '%s.%s' % (stem or id_, ext)


def _sha256_fisier(cale):
    h = hashlib.sha256()
    with open(cale, 'rb') as fh:
        for bucata in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(bucata)
    return h.hexdigest()


def _info_dupa_cale(id_, cale, tip, cu_sha):
    """{id, nume, tip, marime, sha256} al unui atasament gasit (v1.13), sau None daca fisierul a disparut. `nume` si `sha256` vin din `<id>.json`
    (scris la urcare); `marime` si `tip` din fisierul de date (el se serveste). Un atasament vechi (v1.7) sau cu `.json` ilizibil are `nume` =
    `<id>.<ext>`, iar `sha256` se calculeaza din fisier (doar cu `cu_sha`; altfel `None`). OSError la calculul sha256 se ridica."""
    ext = EXTENSII_ATASAMENT[tip]
    try:
        marime = os.path.getsize(cale)
    except OSError:
        return None
    meta = {}
    try:
        with open(_cale(os.path.join(D_ATASAMENTE, id_ + '.json')), 'rb') as fh:
            citit = json.loads(fh.read(65536).decode('utf-8'))
        if isinstance(citit, dict):
            meta = citit
    except (OSError, ValueError, RecursionError):      # lipsa (atasament vechi), ilizibil sau JSON stricat: ca fara `.json`
        pass
    nume = _nume_final(_baza_nume(meta.get('nume')), ext, id_)
    sha = meta.get('sha256')
    if not (isinstance(sha, str) and _RE_SHA256.fullmatch(sha)):
        sha = _sha256_fisier(cale) if cu_sha else None
    return {'id': id_, 'nume': nume, 'tip': tip, 'marime': marime, 'sha256': sha}


def _fisiere(ids):
    """v1.13: `fisiere` al unui mesaj: {id, nume, tip, marime} pentru fiecare id din `atasamente` care are fisier pe disc, in aceeasi ordine."""
    iesire = []
    for id_ in ids:
        gasit = _gaseste_atasament(id_)
        info = _info_dupa_cale(id_, gasit[0], gasit[1], False) if gasit is not None else None
        if info is not None:
            iesire.append({k: info[k] for k in ('id', 'nume', 'tip', 'marime')})
    return iesire


def _momente_atasamente(acum):
    """Momentele (timestamp) ale incarcarilor din ultima ora, crescator: data modificarii fisierului, pusa de `_scrie_atomic`
    din ceasul aplicatiei. OSError se ridica (sub blocare: fara numaratoare, fara scriere)."""
    limita = acum.timestamp() - 3600
    try:
        nume = os.listdir(_cale(D_ATASAMENTE))
    except FileNotFoundError:
        return []
    momente = []
    for n in nume:
        if _RE_FISIER_ATASAMENT.fullmatch(n):
            with contextlib.suppress(FileNotFoundError):
                m = os.stat(_cale(os.path.join(D_ATASAMENTE, n))).st_mtime
                if m > limita:
                    momente.append(m)
    return sorted(momente)


# --------------------------------------------------------------------------- calculatorul lui Torq (v1.12)

def _calculator():
    """Modulul `calculator`, la prima folosire: el importa `asistent` (mesajele, atasamentele), deci un import la nivel de modul aici ar fi circular."""
    from blueprints import calculator
    return calculator


# --------------------------------------------------------------------------- live (v1.3)

_apagare = threading.Event()                      # v1.9: serverul se opreste (SIGTERM): fluxurile se inchid, clientii se reconecteaza la noul proces


def _urmareste_oprirea(semnal=signal.SIGTERM):
    """Lanteste un handler peste cel al serverului pentru `semnal`: pune `_apagare` si apoi cheama handlerul de dinainte. Un flux SSE
    ar tine altfel un fir al workerului pana la `--graceful-timeout` (30 s implicit), deci fiecare restart (deploy) ar astepta atat
    cat e un flux deschis. Doar cand exista deja un handler Python (gunicorn il pune inaintea importului aplicatiei, in procesul
    workerului); fara el (teste, `flask run`) nu se schimba nimic. Doar din firul principal; altfel, sau pe o platforma fara semnalul,
    nu face nimic (fluxurile se inchid atunci la plafonul lor de timp)."""
    try:
        anterior = signal.getsignal(semnal)
        if not callable(anterior):
            return False

        def la_oprire(sig, cadru):
            _apagare.set()
            anterior(sig, cadru)
        signal.signal(semnal, la_oprire)
        return True
    except (ValueError, OSError, AttributeError):
        return False


_urmareste_oprirea()


def _somn(secunde):
    """Somnul fluxului SSE. Functie de modul, ca testele sa o inlocuiasca (impreuna cu `_monoton`) si sa nu astepte 60 s."""
    time.sleep(secunde)


def _monoton():
    return time.monotonic()


def _nume_live(id_):
    """Numele (relativ la DIR_ASISTENT) fisierului live al unui mesaj; aceeasi garda ca `_nume_detalii`: id-ul se
    potriveste STRICT cu `m_<6-16 cifre hex>`, deci numele nu iese din `live/`."""
    if not isinstance(id_, str) or not _RE_MSG.fullmatch(id_):
        raise ValueError('id de mesaj invalid')
    return os.path.join(D_LIVE, id_ + '.json')


def _citeste_live(id_):
    """Obiectul din `live/<id>.json` sau None (lipsa, sau continut care nu are forma scrisa de PUT: se logheaza si se
    comporta ca un fisier lipsa). Alta eroare de citire (OSError) se ridica."""
    try:
        with open(_cale(_nume_live(id_)), 'rb') as fh:
            brut = fh.read()
    except FileNotFoundError:
        return None
    try:
        v = json.loads(brut.decode('utf-8'))
    except (ValueError, RecursionError):
        v = None
    if not isinstance(v, dict) or type(v.get('seq')) is not int or not isinstance(v.get('gata'), bool):
        logger.warning('Asistent: %s/%s.json are alta forma; se ignora', D_LIVE, id_)
        return None
    return v


def _matura_live():
    """Sterge din `live/` fisierele (si .tmp-urile ramase de la un proces mort) neatinse de mai mult de LIVE_VECHI_S,
    dupa ceasul aplicatiei: PUT-ul rescrie fisierul, deci data modificarii e a ultimului PUT. Doar sub `_blocat()`. Fara
    efect asupra raspunsului: o eroare de disc se logheaza, iar urmatorul PUT reia stergerea."""
    limita = _acum().timestamp() - LIVE_VECHI_S
    try:
        nume = os.listdir(_cale(D_LIVE))
    except FileNotFoundError:
        return
    except OSError:
        logger.warning('Asistent: %s/ nu se poate citi; nu se matura', D_LIVE, exc_info=True)
        return
    for n in nume:
        if not _RE_NUME_LIVE.fullmatch(n):
            continue
        cale = _cale(os.path.join(D_LIVE, n))
        try:
            if os.stat(cale).st_mtime < limita:
                os.remove(cale)
        except FileNotFoundError:
            pass
        except OSError:
            logger.warning('Asistent: %s/%s nu s-a putut sterge', D_LIVE, n, exc_info=True)


def _corp_live(corp):
    """(text, unealta, gata) din corpul unui PUT live, strict. `text`: 0-65 536 de caractere DUPA strip (se stocheaza
    asa; poate fi gol). `unealta`: lipsa, null sau text de cel mult 80 de caractere fara control (gol dupa strip = null).
    `gata`: obligatoriu, bool."""
    _obiect(corp, 'corpul', CAMPURI_LIVE)
    text = _text(corp, 'text', 'corpul', MAX_CORP_DETALII).strip()
    if len(text) > MAX_LIVE:
        raise EroareCorp('corpul.text: maximum %d de caractere (dupa strip)' % MAX_LIVE)
    unealta = corp.get('unealta')
    if unealta is not None:
        if not isinstance(unealta, str):
            raise EroareCorp('corpul.unealta: trebuie sa fie text sau null')
        unealta = unealta.strip()
        if len(unealta) > MAX_UNEALTA:
            raise EroareCorp('corpul.unealta: maximum %d de caractere' % MAX_UNEALTA)
        _fara_control(unealta, 'corpul.unealta')
        unealta = unealta or None
    if 'gata' not in corp:
        raise EroareCorp('corpul.gata: lipseste')
    if not isinstance(corp['gata'], bool):
        raise EroareCorp('corpul.gata: trebuie sa fie true sau false')
    return text, unealta, corp['gata']


def _ia_locul_fluxului():
    """Fisierul de blocare al fluxului, luat EXCLUSIV si FARA asteptare, sau None cand il tine alt flux. Gunicorn are 2
    workeri sync si un flux tine unul cat dureaza: doua fluxuri deodata (doua taburi, o reconectare peste un flux inca viu)
    ar ingheta tot API-ul, inclusiv PUT-ul live al asistentului. Asa ramane mereu un worker liber; clientul care primeste
    `event: ocupat` citeste prin polling (`GET .../live?dupa=`). Blocarea e pe descriptor (flock), deci tine si intre fire."""
    os.makedirs(_cale(D_LIVE), exist_ok=True)
    fh = open(_cale(os.path.join(D_LIVE, F_FLUX_LOC)), 'a+b')
    try:
        if fcntl is not None:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:                                     # pragma: no cover - doar Windows
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        fh.close()
        return None
    return fh


def _lasa_locul_fluxului(fh):
    try:
        if fcntl is not None:
            fcntl.flock(fh, fcntl.LOCK_UN)
        else:                                     # pragma: no cover
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        pass
    finally:
        fh.close()


def _flux_live(id_, ultim):
    """Fluxul SSE, cu locul unic luat (`_ia_locul_fluxului`): fara loc, `retry` + `event: ocupat` si inchidere. Locul se
    elibereaza cand generatorul se termina sau cand serverul il inchide (clientul a plecat: prima scriere esuata)."""
    loc = _ia_locul_fluxului()
    if loc is None:
        yield 'retry: %d\n\nevent: ocupat\ndata: {}\n\n' % FLUX_RETRY_MS
        return
    try:
        yield from _flux_live_corp(id_, ultim)
    finally:
        _lasa_locul_fluxului(loc)


def _flux_live_corp(id_, ultim):
    """Generatorul SSE al unui mesaj. `ultim` = ultimul seq pe care clientul il are deja (`Last-Event-ID`, 0 la inceput):
    nu se retrimite nimic cu seq <= `ultim`. Citeste fisierul la FLUX_PAS_S; la seq nou: `id`/`event: live`/`data` (JSON
    compact pe un rand). Se termina dupa evenimentul cu `gata`, dupa FLUX_TOTAL_S, sau, daca fisierul nu apare in
    FLUX_FARA_FISIER_S, dupa `event: gol`. Timpul vine din `_monoton`/`_somn` (inlocuibile in teste)."""
    inceput = ultima = _monoton()                  # `ultima`: ultimul eveniment sau ping trimis
    aparut = logat = False
    yield 'retry: %d\n\n' % FLUX_RETRY_MS
    while not _apagare.is_set():
        try:
            live = _citeste_live(id_)
        except OSError:                            # ex. Windows: cititorul se loveste de `os.replace`; ciclul urmator
            if not logat:                          # un rand pe flux, nu unul la 250 ms
                logger.warning('Asistent: %s/%s.json nu se poate citi', D_LIVE, id_, exc_info=True)
                logat = True
            live = None
        acum = _monoton()
        if live is not None:
            aparut = True
            if live['seq'] > ultim:
                ultim, ultima = live['seq'], acum
                yield 'id: %d\nevent: live\ndata: %s\n\n' % (ultim, json.dumps(live, ensure_ascii=False, separators=(',', ':')))
            if live['gata']:
                return
        elif not aparut and acum - inceput >= FLUX_FARA_FISIER_S:
            yield 'event: gol\ndata: {}\n\n'
            return
        if acum - inceput >= FLUX_TOTAL_S:
            return
        if acum - ultima >= FLUX_PING_S:
            ultima = acum
            yield ': ping\n\n'
        _somn(FLUX_PAS_S)


# --------------------------------------------------------------------------- fluxul de evenimente (v1.9)
#
# `GET /api/asistent/evenimente` (SSE): un singur flux pentru tot asistentul, in locul pollingului. Spre deosebire de
# `.../live/flux` (un singur flux pe tot serverul, ca sa ramana mereu un worker sync liber), aici sunt permise mai multe fluxuri
# deodata, dar NUMAI sub un server cu fire (gunicorn `--worker-class gthread --threads 16`): un flux tine un fir al workerului,
# nu workerul. Sub un worker sync (`wsgi.multithread` fals) fluxul nu se deschide: `event: ocupat` cu `motiv: fara_fire`, ca
# la fluxul vechi, si clientul citeste prin polling. Plafon pe proces: FLUXURI_EV_MAX (8 din cele 16 de fire).

def _semnatura(nume):
    """(inode, marime, data modificarii in ns) a unui fisier al asistentului, sau None cand lipseste. Fiecare scriere inlocuieste
    fisierul (`os.replace`), deci inode-ul sau data se schimba; `_flux_evenimente` mai reciteste firul si la FLUX_EV_REVERIFICA_S."""
    try:
        st = os.stat(_cale(nume))
    except OSError:
        return None
    return st.st_ino, st.st_size, st.st_mtime_ns


def _eveniment(nume, date, id_=None):
    """Un bloc SSE: `id:` (doar pentru mesajele din fir: `rev`), `event:`, `data:` pe un singur rand (JSON compact: un `\\n` din text
    e scapat de `json.dumps`)."""
    return '%sevent: %s\ndata: %s\n\n' % ('id: %d\n' % id_ if id_ is not None else '', nume,
                                          json.dumps(date, ensure_ascii=False, separators=(',', ':')))


_fluxuri_ev = {'n': 0}
_bloc_fluxuri_ev = threading.Lock()


def _ia_loc_ev():
    with _bloc_fluxuri_ev:
        if _fluxuri_ev['n'] >= FLUXURI_EV_MAX:
            return False
        _fluxuri_ev['n'] += 1
        return True


def _lasa_loc_ev():
    with _bloc_fluxuri_ev:
        _fluxuri_ev['n'] = max(0, _fluxuri_ev['n'] - 1)


def _flux_evenimente(cursor, cu_fire):
    """Fluxul de evenimente, cu locul luat in interiorul generatorului (un generator care nu porneste niciodata nu poate lasa
    un loc luat). Locul se elibereaza cand generatorul se termina sau cand serverul il inchide (clientul a plecat: prima
    scriere esuata). Fara fire sau fara loc: `retry` + `event: ocupat` si inchidere."""
    if not cu_fire or not _ia_loc_ev():
        yield 'retry: %d\n\n%s' % (FLUX_RETRY_MS, _eveniment('ocupat', {'motiv': 'fara_fire' if not cu_fire else 'prea_multe'}))
        return
    try:
        yield from _flux_evenimente_corp(cursor)
    finally:
        _lasa_loc_ev()


def _flux_evenimente_corp(cursor):
    """Generatorul SSE al asistentului. `cursor` = `rev`-ul cel mai mare pe care clientul il are deja (`Last-Event-ID` sau `?dupa=`),
    sau None (fara cursor: doar ce se schimba de acum incolo). La fiecare FLUX_EV_PAS_S:
      - `event: mesaj` (cu `id: <rev>`, in ordinea rev): un mesaj din ultimele 100 al firului nou sau schimbat (mesaj nou, stare,
        Stop, editare pe loc, raspuns la intrebare, are_detalii); data = mesajul ca in `GET /api/asistent` (upsert dupa `id`);
      - `event: live` (fara `id`): textul partial al unui raspuns in lucru (`{id, text, unealta, gata, seq, la}`), cate unul la fiecare
        `seq` nou; la conectare se trimite starea curenta a celor in lucru, nu a celor deja terminate (ele sunt in fir);
      - `event: schimbat` `{ce: registru|actiuni}`: registrul sau actiunile in asteptare s-au schimbat: clientul reciteste `GET`.
    Primul bloc dupa `retry` e `event: conectat` `{fir_rev}` (sau `event: resetare` daca cursorul clientului e din viitor: baza
    restaurata; clientul reciteste tot). `: ping` la FLUX_PING_S fara nimic de spus. Se termina dupa FLUX_EV_TOTAL_S: browserul se
    reconecteaza singur cu `Last-Event-ID`. Timpul vine din `_monoton`/`_somn` (inlocuibile in teste).
    Schimbarea firului se afla dintr-o singura interogare, `max(rev)` (indexat), pe o conexiune pe care fluxul o tine deschisa cat dureaza
    (v49); fereastra se reciteste doar cand `max(rev)` s-a schimbat, sau la FLUX_EV_REVERIFICA_S (plasa de siguranta)."""
    inceput = ultima = reverificat = _monoton()
    sig_fir = sig_reg = sig_act = None                # sig_fir: cel mai mare `rev` vazut la ultima citire a firului
    primul, live_vazut, live_deschis, deschise, logat = True, {}, set(), set(), False
    conn = None
    yield 'retry: %d\n\n' % FLUX_RETRY_MS
    try:
        while True:
            acum = _monoton()
            if acum - inceput >= FLUX_EV_TOTAL_S or _apagare.is_set():
                return
            fereastra, citit = [], False
            try:
                if conn is None:
                    conn = asistent_fir.conexiune(partajabila=True)
                rev_acum = asistent_fir.max_rev(conn)
                if primul or rev_acum != sig_fir or acum - reverificat >= FLUX_EV_REVERIFICA_S:
                    reverificat, citit = acum, True
                    with asistent_fir.snapshot(conn):
                        fir_rev = asistent_fir.max_rev(conn)
                        fereastra = asistent_fir.fereastra(conn, FIR_IN_VEDERE)
                    sig_fir = fir_rev
                sr, sa = _semnatura(F_REGISTRU), _semnatura(F_ACTIUNI)
            except _ERORI_STOCARE:                       # ex. baza ocupata sau fisier in mijlocul unei inlocuiri; ciclul urmator
                if not logat:
                    logat = True
                    logger.warning('Asistent: fluxul de evenimente nu poate citi firul', exc_info=True)
                if conn is not None:                     # o conexiune care a dat eroare se refoloseste doar dupa ce se redeschide
                    with contextlib.suppress(Exception):
                        conn.close()
                    conn = None
                _somn(FLUX_EV_PAS_S)
                continue
            if primul:
                if cursor is None or cursor > fir_rev:
                    yield _eveniment('resetare' if cursor is not None else 'conectat', {'fir_rev': fir_rev})
                    cursor = fir_rev
                else:
                    yield _eveniment('conectat', {'fir_rev': fir_rev})
                ultima = acum
                sig_reg, sig_act = sr, sa
            else:
                for ce, nou, vechi in (('registru', sr, sig_reg), ('actiuni', sa, sig_act)):
                    if nou != vechi:
                        yield _eveniment('schimbat', {'ce': ce})
                        ultima = acum
                sig_reg, sig_act = sr, sa
            if citit:
                noi = sorted((r for r in fereastra if _rev(r) > cursor), key=_rev)
                if noi:
                    cu_detalii = _ids_detalii()
                    for r in noi:
                        cursor = _rev(r)
                        yield _eveniment('mesaj', _mesaj(r, cu_detalii), cursor)
                    ultima = acum
                deschise = {r['id'] for r in fereastra if r.get('cine') == 'ion' and r.get('stare') in ('nou', 'preluat')}
            for id_ in sorted(deschise | live_deschis):
                try:
                    live = _citeste_live(id_)
                except OSError:
                    continue
                if live is None:
                    continue
                vazut = live_vazut.get(id_)
                if vazut is None and live['gata']:
                    live_vazut[id_] = live['seq']        # deja terminat cand ne-am conectat: raspunsul e in fir
                    continue
                if vazut is None or live['seq'] > vazut:
                    live_vazut[id_] = live['seq']
                    (live_deschis.discard if live['gata'] else live_deschis.add)(id_)
                    yield _eveniment('live', live)
                    ultima = acum
            primul = False
            if acum - ultima >= FLUX_PING_S:
                ultima = acum
                yield ': ping\n\n'
            _somn(FLUX_EV_PAS_S)
    finally:
        if conn is not None:
            with contextlib.suppress(Exception):
                conn.close()


# --------------------------------------------------------------------------- prezenta masinilor

def _citeste_prezenta(strict=False):
    """{id_masina: {ultima, activ, idle_s, versiune[, claude][, resurse]}} din `prezenta.json`. Lipsa sau continut care nu se
    poate citi = nicio masina n-a raportat (fiecare retrimite la un minut, deci nu are rost o copie `.corupt`).
    `strict` (sub blocare): o eroare de citire a fisierului (permisiuni, disc) se ridica, ca sa nu se rescrie
    fisierul cu o singura masina."""
    try:
        with open(_cale(F_PREZENTA), 'rb') as fh:
            octeti = fh.read()
    except FileNotFoundError:
        return {}
    except OSError:
        if strict:
            raise
        logger.warning('Asistent: %s nu se poate citi', F_PREZENTA, exc_info=True)
        return {}
    try:
        masini = json.loads(octeti.decode('utf-8')).get('masini')
        if not isinstance(masini, dict):
            raise ValueError('forma neasteptata')
    except (ValueError, AttributeError, RecursionError):
        logger.warning('Asistent: %s nu se poate citi; se ignora', F_PREZENTA)
        return {}
    return {k: v for k, v in masini.items() if k in IDS_MASINI and isinstance(v, dict)}


def _claude_prezenta(corp):
    """Campul optional `claude` al prezentei: loginul Claude CLI al masinii, {logat: bool, expira?: moment | null, verificat?: moment | null}
    (`claude auth status`, citit de masina, cel mult odata la 15 minute). -> dict normalizat sau None cand campul lipseste (client vechi)."""
    if corp.get('claude') is None:
        return None
    v = _obiect(corp['claude'], 'corpul.claude', CAMPURI_CLAUDE)
    if not isinstance(v.get('logat'), bool):
        raise EroareCorp('corpul.claude.logat: trebuie sa fie true sau false')
    for camp in ('expira', 'verificat'):
        if v.get(camp) is not None:
            _moment(v[camp], 'corpul.claude.%s' % camp)
    return {'logat': v['logat'], 'expira': v.get('expira'), 'verificat': v.get('verificat')}


def _numar(obj, camp, cale, maxim, intreg=True, nul=False):
    """v1.11: numar finit intre 0 si `maxim` (intreg sau, cu `intreg=False`, si fractionar; fractiile se rotunjesc la 2 zecimale). `nul`: null permis."""
    v = obj.get(camp)
    if v is None and nul:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or (isinstance(v, float) and not math.isfinite(v)) or not 0 <= v <= maxim \
            or (intreg and not isinstance(v, int)):
        raise EroareCorp('%s.%s: %s intre 0 si %s' % (cale, camp, 'intreg' if intreg else 'numar', maxim))
    return v if intreg else round(float(v), 2)


def _bool(obj, camp, cale):
    if not isinstance(obj.get(camp), bool):
        raise EroareCorp('%s.%s: trebuie sa fie true sau false' % (cale, camp))
    return obj[camp]


def _grup(resurse, nume, campuri):
    """Grupul `nume` din `resurse`: None cand lipseste sau e null, altfel obiectul cu exact `campuri` (fara campuri in plus)."""
    if resurse.get(nume) is None:
        return None
    return _obiect(resurse[nume], 'corpul.resurse.%s' % nume, campuri)


def _resurse_prezenta(corp):
    """Campul optional `resurse` al prezentei (v1.11): {cpu?: {nuclee 1-4096, utilizare_pct 0-100, incarcare_1m?: numar >= 0 | null}, ram?: {total_mb,
    disponibil_mb <= total}, swap?: {total_mb, folosit_mb <= total}, grele?: {ocupate <= total, total, emulator: bool}, coada?: {ruleaza 0-1000},
    limita?: {atinsa: bool, pana_la?: moment | null}}. Fiecare grup lipseste sau e null cand masina nu l-a putut masura (swap pe Windows, grele in afara
    IONPC). -> dict normalizat (doar grupurile prezente) sau None cand campul lipseste (client vechi); camp necunoscut, tip gresit sau valoare in
    afara intervalului: 400 cu calea."""
    if corp.get('resurse') is None:
        return None
    r = _obiect(corp['resurse'], 'corpul.resurse', CAMPURI_RESURSE)
    out = {}
    g = _grup(r, 'cpu', frozenset(('nuclee', 'utilizare_pct', 'incarcare_1m')))
    if g is not None:
        c = 'corpul.resurse.cpu'
        nuclee = _numar(g, 'nuclee', c, 4096)
        if nuclee < 1:
            raise EroareCorp('%s.nuclee: intreg intre 1 si 4096' % c)
        out['cpu'] = {'nuclee': nuclee, 'utilizare_pct': _numar(g, 'utilizare_pct', c, 100),
                      'incarcare_1m': _numar(g, 'incarcare_1m', c, 100000, intreg=False, nul=True)}
    for nume, camp_folosit in (('ram', 'disponibil_mb'), ('swap', 'folosit_mb')):
        g = _grup(r, nume, frozenset(('total_mb', camp_folosit)))
        if g is not None:
            c = 'corpul.resurse.%s' % nume
            total, folosit = _numar(g, 'total_mb', c, MAX_MB), _numar(g, camp_folosit, c, MAX_MB)
            if folosit > total:
                raise EroareCorp('%s.%s: nu poate depasi total_mb' % (c, camp_folosit))
            out[nume] = {'total_mb': total, camp_folosit: folosit}
    g = _grup(r, 'grele', frozenset(('ocupate', 'total', 'emulator')))
    if g is not None:
        c = 'corpul.resurse.grele'
        ocupate, total = _numar(g, 'ocupate', c, 1000), _numar(g, 'total', c, 1000)
        if ocupate > total:
            raise EroareCorp('%s.ocupate: nu poate depasi total' % c)
        out['grele'] = {'ocupate': ocupate, 'total': total, 'emulator': _bool(g, 'emulator', c)}
    g = _grup(r, 'coada', frozenset(('ruleaza',)))
    if g is not None:
        out['coada'] = {'ruleaza': _numar(g, 'ruleaza', 'corpul.resurse.coada', 1000)}
    g = _grup(r, 'limita', frozenset(('atinsa', 'pana_la')))
    if g is not None:
        c = 'corpul.resurse.limita'
        atinsa = _bool(g, 'atinsa', c)
        if g.get('pana_la') is not None:
            _moment(g['pana_la'], '%s.pana_la' % c)
        out['limita'] = {'atinsa': atinsa, 'pana_la': g.get('pana_la')}
    return out


def _resurse_din_prezenta(r):
    """`resurse` stocat -> forma din GET (acelasi validator ca la scriere), sau None daca masina nu le-a raportat sau randul stocat nu are forma buna."""
    if not isinstance(r.get('resurse'), dict):
        return None
    try:
        return _resurse_prezenta({'resurse': r['resurse']}) or None
    except EroareCorp:
        return None


def _claude_din_prezenta(r):
    """`claude` stocat -> forma din GET, sau None daca masina nu l-a raportat sau randul stocat nu are forma buna."""
    c = r.get('claude')
    if not isinstance(c, dict) or not isinstance(c.get('logat'), bool):
        return None
    return {'logat': c['logat'], 'expira': c.get('expira') if isinstance(c.get('expira'), str) else None,
            'verificat': c.get('verificat') if isinstance(c.get('verificat'), str) else None}


def _masini(acum):
    """Lista `masini` din GET, mereu in ordinea server, pc-job, ionpc. online = ultima raportare in ultimele
    ONLINE_S secunde; activ = online, `activ: true` si `idle_s` <= ACTIV_IDLE_S; altfel offline. O masina care n-a
    raportat niciodata e offline cu `ultima: null`. `idle_min` (minute intregi, rotunjite in jos) doar cand e online:
    la o masina offline valoarea raportata e veche, deci null. `claude` ({logat, expira, verificat}: loginul CLI al masinii, v1.3)
    apare doar la masinile care l-au raportat; cheia lipseste altfel, deci un client vechi nu vede nicio schimbare. `resurse` (v1.11) la fel, si doar cat
    masina e online."""
    prezenta = _citeste_prezenta()
    iesire = []
    for id_, nume in MASINI:
        r = prezenta.get(id_) or {}
        moment = _moment_sau_none(r.get('ultima'))
        stare, ultima, idle_min = 'offline', None, None
        if moment is not None:
            ultima = r['ultima']
            if (acum - moment).total_seconds() <= ONLINE_S:
                idle_s = r.get('idle_s')
                idle_ok = isinstance(idle_s, int) and not isinstance(idle_s, bool) and idle_s >= 0
                stare = 'activ' if r.get('activ') is True and idle_ok and idle_s <= ACTIV_IDLE_S else 'online'
                idle_min = idle_s // 60 if idle_ok else None
        masina = {'id': id_, 'nume': nume, 'stare': stare, 'ultima': ultima, 'idle_min': idle_min}
        claude = _claude_din_prezenta(r)
        if claude is not None:
            masina['claude'] = claude
        resurse = _resurse_din_prezenta(r) if stare != 'offline' else None      # v1.11: o masina offline n-are resurse (valoarea veche ar minti)
        if resurse:
            masina['resurse'] = resurse
        iesire.append(masina)
    return iesire


# --------------------------------------------------------------------------- push

def _citeste_tokenuri(strict=False):
    """Lista de tokenuri stocata ([{token, platforma, aplicatie, versiune, inregistrat, ultima_vedere}]).
    `strict` (citirea dinaintea unei scrieri, sub blocare): eroarea de citire se ridica (nu se rescrie de la
    zero), iar continutul care nu se poate citi merge in `push.json.corupt`."""
    try:
        with open(_cale(F_PUSH), 'rb') as fh:
            octeti = fh.read()
    except FileNotFoundError:
        return []
    except OSError:
        if strict:
            raise
        logger.warning('Asistent: %s nu se poate citi; se ignora', F_PUSH)
        return []
    try:
        brut = json.loads(octeti.decode('utf-8'))
        lista = brut.get('tokeni') if isinstance(brut, dict) else None
        if not isinstance(lista, list):
            raise ValueError('forma neasteptata')
    except (ValueError, RecursionError):
        logger.warning('Asistent: %s nu se poate citi; se ignora', F_PUSH)
        if strict:
            _salveaza_corupte(F_PUSH, [octeti])
        return []
    bune = [t for t in lista if isinstance(t, dict) and isinstance(t.get('token'), str) and t['token']]
    if strict and len(bune) != len(lista):
        _salveaza_corupte(F_PUSH, [json.dumps(t, ensure_ascii=True).encode('ascii') for t in lista if t not in bune])
    return bune


def _scrie_tokenuri(tokenuri):
    _scrie_atomic(F_PUSH, _json_bytes({'tokeni': tokenuri}))


def _octeti_date(date):
    return len(json.dumps(date, ensure_ascii=False).encode('utf-8'))


def _date_push(mesaj, prioritate):
    """Mesajul FCM DOAR de date: toate valorile string. `data` are 4096 de octeti pe tot (chei si valori):
    `text` se taie la cel mai lung prefix (pe caractere, deci niciun caracter UTF-8 rupt) cu care `data`,
    serializat JSON, ramane sub DATE_PUSH_OCTETI; mesajul intreg ramane in fir."""
    text = mesaj.get('text') or ''
    date = {'v': '1', 'tip': mesaj.get('tip') or 'info', 'msg_id': mesaj['id'],
            'titlu': mesaj.get('titlu') or '', 'text': text, 'item_id': mesaj.get('item_id') or '',
            'butoane': ','.join(mesaj.get('butoane') or []), 'prioritate': prioritate,
            'deschide': asistent_loc.ruta(mesaj)}                # v1.26: direct locul mesajului (inainte: `/system?tab=asistent&msg=<id>` la toate)
    if _octeti_date(date) > DATE_PUSH_OCTETI:
        jos, sus = 0, len(text)                              # cel mai lung prefix care incape (cautare binara)
        while jos < sus:
            mijloc = (jos + sus + 1) // 2
            if _octeti_date(dict(date, text=text[:mijloc].rstrip() + '…')) <= DATE_PUSH_OCTETI:
                jos = mijloc
            else:
                sus = mijloc - 1
        date['text'] = text[:jos].rstrip() + '…'
    return date


def _trimite_push(mesaj, prioritate):
    """Trimite mesajul la toate dispozitivele (SINCRON, cu reteaua: il cheama doar firul de fundal `_lucrator_push`);
    intoarce blocul `push`. Nu ridica: orice eroare intra in `erori`."""
    rezultat = {'incercat': False, 'trimise': 0, 'erori': [], 'motiv': None}
    try:
        if not fcm.configurat():
            rezultat['motiv'] = 'fcm_neconfigurat'
            return rezultat
        tokeni = [t['token'] for t in _citeste_tokenuri()]
        if not tokeni:
            rezultat['motiv'] = 'fara_tokenuri'
            return rezultat
        rezultat['incercat'] = True
        iesire = fcm.trimite_date(tokeni, _date_push(mesaj, prioritate),
                                  'HIGH' if prioritate == 'urgent' else 'NORMAL')
        rezultat['trimise'] = iesire['trimise']
        rezultat['erori'] = iesire['erori']
        if iesire['nregistrate']:
            scoase = set(iesire['nregistrate'])
            with _blocat():
                _scrie_tokenuri([t for t in _citeste_tokenuri(True) if t['token'] not in scoase])
    except Exception:                                          # niciodata 5xx din cauza push-ului
        logger.exception('Asistent: trimiterea push a esuat neasteptat')
        rezultat['erori'].append('eroare interna la trimitere')
    if rezultat['erori']:
        logger.warning('Asistent: push %s: %d trimise, %d erori', mesaj['id'], rezultat['trimise'], len(rezultat['erori']))
    return rezultat


# v1.9: push-ul pleaca din afara cererii. `POST /fir` il pune intr-o coada marginita si raspunde pe loc; un fir de fundal
# (cate unul pe worker) il trimite cu `_trimite_push`, iar rezultatul (trimise, erori) se scrie in `push-rezultate.json`
# si se vede in `GET /api/asistent` (`push.ultimele`, `push.erori`). Inainte, cererea astepta pana la 10 s dupa FCM, cu un
# worker sync ocupat cat dura. Reincercari: ca inainte, nu exista (un singur apel la FCM per mesaj si dispozitiv); o
# eroare se inregistreaza, nu se reia. Un mesaj aflat in coada cand workerul se opreste (restart, deploy) se trimite in
# cele cel mult 8 secunde de la oprire (`atexit`), altfel se pierde: mesajul ramane in fir, doar notificarea lipseste.

_coada_push = queue.Queue(maxsize=PUSH_COADA_MAX)
_lucrator = {'fir': None}
_bloc_lucrator = threading.Lock()


def _citeste_rezultate_push():
    """Ultimele rezultate de trimitere, cele mai vechi primele: [{msg_id, ts, incercat, trimise, erori, motiv}]. Lipsa sau
    continut ilizibil = lista goala (sunt doar diagnostic, nu se pastreaza copii `.corupt`)."""
    try:
        with open(_cale(F_PUSH_REZULTATE), 'rb') as fh:
            brut = json.loads(fh.read().decode('utf-8'))
        lista = brut.get('ultimele') if isinstance(brut, dict) else None
    except FileNotFoundError:
        return []
    except (OSError, ValueError, RecursionError):
        logger.warning('Asistent: %s nu se poate citi; se ignora', F_PUSH_REZULTATE)
        return []
    iesire = []
    for r in lista if isinstance(lista, list) else ():
        if (isinstance(r, dict) and isinstance(r.get('msg_id'), str) and isinstance(r.get('erori'), list)
                and type(r.get('trimise')) is int and isinstance(r.get('incercat'), bool)):
            iesire.append({'msg_id': r['msg_id'], 'ts': r.get('ts') if isinstance(r.get('ts'), str) else None,
                           'incercat': r['incercat'], 'trimise': r['trimise'],
                           'erori': [e for e in r['erori'] if isinstance(e, str)],
                           'motiv': r.get('motiv') if isinstance(r.get('motiv'), str) else None})
    return iesire[-PUSH_REZULTATE_MAX:]


def _noteaza_push(msg_id, rezultat):
    """Scrie rezultatul unei trimiteri in `push-rezultate.json` (ultimele PUSH_REZULTATE_MAX). Nu ridica: e diagnostic."""
    intrare = {'msg_id': msg_id, 'ts': _z(_acum()), 'incercat': rezultat['incercat'], 'trimise': rezultat['trimise'],
               'erori': list(rezultat['erori']), 'motiv': rezultat['motiv']}
    try:
        with _blocat():
            lista = _citeste_rezultate_push() + [intrare]
            _scrie_atomic(F_PUSH_REZULTATE, _json_bytes({'ultimele': lista[-PUSH_REZULTATE_MAX:]}))
    except OSError:
        logger.warning('Asistent: rezultatul push al lui %s nu s-a putut scrie', msg_id, exc_info=True)


def _vedere_push():
    """Blocul `push` din `GET /api/asistent`: {configurat, ultimele, erori}. `erori` = erorile ultimelor rezultate (cel
    mult PUSH_ERORI_IN_VEDERE, cele mai noi la sfarsit), ca sa se vada fara sa se caute in `ultimele`."""
    ultimele = _citeste_rezultate_push()
    erori = [e for r in ultimele for e in r['erori']][-PUSH_ERORI_IN_VEDERE:]
    return {'configurat': fcm.configurat(), 'ultimele': ultimele, 'erori': erori}


def _lucrator_push():
    while True:
        mesaj, prioritate = _coada_push.get()
        try:
            _noteaza_push(mesaj['id'], _trimite_push(mesaj, prioritate))
        except Exception:                                      # firul nu moare niciodata din cauza unui mesaj
            logger.exception('Asistent: firul de push a prins o eroare neasteptata')
        finally:
            _coada_push.task_done()


def _asigura_lucrator():
    """Porneste firul de fundal al acestui proces daca nu ruleaza (la prima trimitere; dupa un fork firul mostenit nu exista)."""
    with _bloc_lucrator:
        fir = _lucrator['fir']
        if fir is None or not fir.is_alive():
            fir = threading.Thread(target=_lucrator_push, name='asistent-push', daemon=True)
            fir.start()
            _lucrator['fir'] = fir


def asteapta_push(timp=10.0):
    """Asteapta (cel mult `timp` secunde) sa se goleasca coada de push. True daca s-a golit. Ruleaza si la oprirea workerului."""
    limita = time.monotonic() + timp
    while _coada_push.unfinished_tasks and time.monotonic() < limita:
        time.sleep(0.01)
    return not _coada_push.unfinished_tasks


atexit.register(asteapta_push, 8.0)


def _pune_push_in_coada(mesaj, prioritate):
    """Blocul `push` din raspunsul `POST /fir`, FARA retea. Verificarile ieftine (`fcm_neconfigurat`, `fara_tokenuri`) se
    raspund pe loc, ca inainte. Altfel mesajul intra in coada si raspunsul e `{incercat: true, trimise: <tokenuri
    in coada>, erori: [], motiv: 'in_coada'}`: `trimise` numara destinatarii, nu confirmarile (un client care citea
    `trimise == 0` ca „n-a plecat nicaieri” nu mai da gres pe o trimitere in curs); rezultatul real vine in `GET`.
    Coada plina: `incercat: false`, eroarea in `erori`, aceeasi inregistrare in `push-rezultate.json`."""
    rezultat = {'incercat': False, 'trimise': 0, 'erori': [], 'motiv': None}
    try:
        if not fcm.configurat():
            rezultat['motiv'] = 'fcm_neconfigurat'
            return rezultat
        tokeni = _citeste_tokenuri()
        if not tokeni:
            rezultat['motiv'] = 'fara_tokenuri'
            return rezultat
        try:
            _coada_push.put_nowait((dict(mesaj), prioritate))
        except queue.Full:
            rezultat['erori'].append('coada de push plina')
            logger.warning('Asistent: coada de push e plina (%d); mesajul %s nu se trimite', PUSH_COADA_MAX, mesaj['id'])
            _noteaza_push(mesaj['id'], rezultat)
            return rezultat
        _asigura_lucrator()
        rezultat.update(incercat=True, trimise=len(tokeni), motiv='in_coada')
    except Exception:                                          # niciodata 5xx din cauza push-ului
        logger.exception('Asistent: punerea push-ului in coada a esuat neasteptat')
        rezultat['erori'].append('eroare interna la trimitere')
    return rezultat


# --------------------------------------------------------------------------- rute: asistent -> backend

@asistent_bp.route('/api/asistent/registru', methods=['PUT'])
@login_required
@_doar_masina
def put_registru():
    """Inlocuieste registrul. Token de masina sau sesiune; dispozitivul primeste 403. Corp invalid: 400
    cu calea campului, registrul vechi ramane. `generat` mai vechi decat cel stocat: 409. Idempotent:
    aceeasi cerere de doua ori lasa acelasi fisier. Raspuns: {ok, items}."""
    corp, eroare = _corp_json(MAX_CORP_REGISTRU)
    if eroare:
        return eroare
    try:
        registru = valideaza_registru(corp)
    except EroareCorp as e:
        return _eroare(400, str(e))
    try:
        with _blocat():
            curent = _citeste_registru(True)
            if curent is not None and _moment(registru['generat'], 'generat') < _moment(curent['generat'], 'generat'):
                return _eroare(409, 'registru mai vechi decat cel curent (%s)' % curent['generat'])
            _scrie_atomic(F_REGISTRU, _json_bytes(registru))
    except OSError:
        logger.exception('Asistent: scrierea registrului a esuat pe disc')
        return _eroare(500, 'Eroare pe disc la salvarea registrului.')
    return jsonify({'ok': True, 'items': len(registru['items'])})


@asistent_bp.route('/api/asistent/actiuni', methods=['GET'])
@login_required
@_doar_masina
def get_actiuni():
    """Actiunile lui Ion pe itemi, cele mai vechi intai. `?stare=asteapta` (implicit) sau `consumat`;
    alta valoare: 400. Raspuns: lista [{uid, ts, item_id, actiune, zile, din}]."""
    stare = request.args.get('stare', 'asteapta')
    if stare not in ('asteapta', 'consumat'):
        return _eroare(400, 'stare: asteapta sau consumat')
    randuri = [r for r in _citeste_actiuni() if r.get('stare') == stare]
    randuri.sort(key=lambda r: r.get('ts') or '')
    return jsonify([{'uid': r['uid'], 'ts': r.get('ts'), 'item_id': r.get('item_id'), 'actiune': r.get('actiune'),
                     'zile': r.get('zile'), 'din': r.get('din')} for r in randuri])


@asistent_bp.route('/api/asistent/actiuni/<uid>/consumat', methods=['POST'])
@login_required
@_doar_masina
def post_consumat(uid):
    """Asistentul marcheaza actiunea aplicata: {rezultat: ok|fail, mesaj?}. 404 uid necunoscut, 409
    deja consumata (o retrimitere nu rescrie rezultatul). Raspuns: {ok, uid}."""
    corp, eroare = _corp_json(MAX_CORP)
    if eroare:
        return eroare
    try:
        _obiect(corp, 'corpul', CAMPURI_CONSUMAT)
        rezultat = _enum(corp, 'rezultat', 'corpul', ('ok', 'fail'))
        mesaj = _text(corp, 'mesaj', 'corpul', 300, optional=True)
    except EroareCorp as e:
        return _eroare(400, str(e))
    if not _RE_UID.fullmatch(uid):
        return _eroare(404, 'actiune necunoscuta')
    try:
        with _blocat():
            randuri = _citeste_actiuni(True)
            rand = next((r for r in randuri if r['uid'] == uid), None)
            if rand is None:
                return _eroare(404, 'actiune necunoscuta')
            if rand.get('stare') == 'consumat':
                return _eroare(409, 'actiunea e deja consumata')
            rand.update(stare='consumat', consumat=_z(_acum()), rezultat=rezultat, mesaj=mesaj)
            _scrie_actiuni(randuri)
    except OSError:
        logger.exception('Asistent: scrierea actiunilor a esuat pe disc')
        return _eroare(500, 'Eroare pe disc la salvarea actiunii.')
    return jsonify({'ok': True, 'uid': uid})


@asistent_bp.route('/api/asistent/fir/noi', methods=['GET'])
@login_required
@_doar_masina
def get_fir_noi():
    """Mesajele lui Ion cu stare `nou`, cele mai vechi intai (lista). Asistentul le preia cu
    `POST /api/asistent/fir/<id>/stare`. Din v1.15 Take over nu mai opreste mesajele: Ion preia browserul, nu conducatorul (in v1.12-v1.14 raspunsul era `[]`
    cat dura preluarea). Ruta aplica inca expirarea unei preluari uitate (`calculator.aplica_expirarea`), ca pana acum."""
    _calculator().aplica_expirarea()
    cu_detalii = _ids_detalii()
    try:
        with _fir_citire() as conn:
            noi = asistent_fir.noi_ion(conn)
    except sqlite3.Error:
        logger.exception('Asistent: firul nu se poate citi')
        return _eroare(500, 'Eroare la citirea firului.')
    return jsonify([_mesaj(r, cu_detalii) for r in noi])


@asistent_bp.route('/api/asistent/fir/<id_>/oprire', methods=['GET'])
@login_required
@_doar_masina
def get_oprire(id_):
    """v1.7: asistentul intreaba daca Ion a cerut oprirea raspunsului la mesajul `<id_>`: {id, oprire_ceruta: ISO | null}. Token de masina
    sau sesiune; dispozitivul 403. 404 id invalid sau necunoscut, 409 mesajul nu e al lui Ion. Citire pura, fara blocare. Raspunsul nu
    depinde de stare: dupa `gata` sau `eroare` tot da valoarea scrisa (sau null)."""
    if not _RE_MSG.fullmatch(id_):
        return _eroare(404, 'mesaj necunoscut')
    try:
        with _fir_citire() as conn:
            rand = asistent_fir.rand_dupa_id(conn, id_)
    except sqlite3.Error:
        logger.exception('Asistent: firul nu se poate citi')
        return _eroare(500, 'Eroare la citirea firului.')
    if rand is None:
        return _eroare(404, 'mesaj necunoscut')
    if rand.get('cine') != 'ion':
        return _eroare(409, 'mesajul nu e al lui Ion: nu are oprire')
    ts = rand.get('oprire_ceruta')
    return jsonify({'id': id_, 'oprire_ceruta': ts if isinstance(ts, str) else None})


@asistent_bp.route('/api/asistent/fir/<id_>/stare', methods=['POST'])
@login_required
@_doar_masina
def post_stare(id_):
    """Asistentul schimba starea unui mesaj al lui Ion: nou->preluat, preluat->gata|eroare,
    nou->gata|eroare. Aceeasi stare a doua oara: 200 fara rescriere (o reincercare); orice alta
    tranzitie: 409. 404 mesaj necunoscut. Corp: {stare, task_id?, mesaj?}. Raspuns: {ok, id, stare}."""
    corp, eroare = _corp_json(MAX_CORP)
    if eroare:
        return eroare
    try:
        _obiect(corp, 'corpul', CAMPURI_STARE)
        stare = _enum(corp, 'stare', 'corpul', STARI_MESAJ)
        task_id = _text(corp, 'task_id', 'corpul', 80, nevid=True, optional=True)
        mesaj = _text(corp, 'mesaj', 'corpul', 300, optional=True)
    except EroareCorp as e:
        return _eroare(400, str(e))
    if not _RE_MSG.fullmatch(id_):
        return _eroare(404, 'mesaj necunoscut')
    try:
        with _fir_scriere() as fir:
            rand = fir.rand(id_)
            if rand is None:
                return _eroare(404, 'mesaj necunoscut')
            curenta = rand.get('stare')
            if curenta is None:
                return _eroare(409, 'mesajul nu e al lui Ion: nu are stare')
            if curenta != stare:
                if stare not in TRANZITII.get(curenta, ()):
                    return _eroare(409, 'tranzitie nepermisa: %s -> %s' % (curenta, stare))
                rand['stare'] = stare
                if task_id is not None:
                    rand['task_id'] = task_id
                if mesaj is not None:
                    rand['stare_detaliu'] = mesaj
                fir.salveaza(rand)
    except _ERORI_STOCARE:
        logger.exception('Asistent: scrierea firului a esuat')
        return _eroare(500, 'Eroare pe disc la salvarea firului.')
    return jsonify({'ok': True, 'id': id_, 'stare': stare})


@asistent_bp.route('/api/asistent/fir/<id_>', methods=['PUT'])
@login_required
@_doar_masina
def put_mesaj(id_):
    """v1.5: actualizeaza pe loc mesajul `lucreaza` al asistentului: {text: 1-2000 de caractere dupa strip, titlu?: <= 140 | null}.
    `titlu` lipsa = ramane, `null` = se sterge. Pune `actualizat` (ISO UTC cu Z); `ts` ramane. Token de masina sau sesiune;
    dispozitivul 403. 404 id invalid sau mesaj necunoscut (inclusiv scos din fir la plafon), 409 mesajul nu e al asistentului
    sau nu e de tip `lucreaza`, 400 corp invalid (camp necunoscut, tip gresit, gol, peste limita, surogat). Mesajul se cauta si firul
    se rescrie sub aceeasi blocare. Un text (si titlu, daca e in corp) identic cu cel de pe disc nu rescrie firul: 200 cu `actualizat`
    vechi (null la un mesaj needitat). Fara push. Raspuns: {ok, id, actualizat}."""
    corp, eroare = _corp_json(MAX_CORP)
    if eroare:
        return eroare
    try:
        _obiect(corp, 'corpul', CAMPURI_EDITARE)
        text = _text(corp, 'text', 'corpul', MAX_CORP, nevid=True).strip()
        if len(text) > MAX_TEXT_MESAJ:
            raise EroareCorp('corpul.text: maximum %d de caractere (dupa strip)' % MAX_TEXT_MESAJ)
        schimba_titlu = 'titlu' in corp
        titlu = _nul_text(corp, 'titlu', 'corpul', MAX_TITLU_MESAJ)
        titlu = titlu.strip() if titlu is not None else None
        schimba_pasi = corp.get('pasi') is not None            # v1.17: lipsa (sau null) = raman cei de pe disc; `[]` ii goleste
        pasi = _pasi(corp, 'corpul') if schimba_pasi else None
        schimba_total = 'pasi_total' in corp                   # v1.17: lipsa = ramane, `null` = se sterge
        total = _intreg(corp, 'pasi_total', 'corpul', 1, MAX_PASI_TOTAL) if corp.get('pasi_total') is not None else None
    except EroareCorp as e:
        return _eroare(400, str(e))
    if not _RE_MSG.fullmatch(id_):
        return _eroare(404, 'mesaj necunoscut')
    try:
        with _fir_scriere() as fir:
            rand = fir.rand(id_)
            if rand is None:
                return _eroare(404, 'mesaj necunoscut')
            if rand.get('cine') != 'asistent' or rand.get('tip') != 'lucreaza':
                return _eroare(409, 'doar mesajele asistentului de tip lucreaza se actualizeaza')
            if (rand.get('text') != text or (schimba_titlu and rand.get('titlu') != titlu)
                    or (schimba_pasi and rand.get('pasi') != pasi) or (schimba_total and rand.get('pasi_total') != total)):
                rand['text'] = text
                if schimba_titlu:
                    rand['titlu'] = titlu
                if schimba_pasi:
                    rand['pasi'] = pasi
                if schimba_total:
                    if total is None:
                        rand.pop('pasi_total', None)
                    else:
                        rand['pasi_total'] = total
                rand['actualizat'] = _z(_acum())
                fir.salveaza(rand)
            actualizat = rand.get('actualizat')
    except _ERORI_STOCARE:
        logger.exception('Asistent: scrierea firului a esuat')
        return _eroare(500, 'Eroare pe disc la salvarea firului.')
    return jsonify({'ok': True, 'id': id_, 'actualizat': actualizat})


@asistent_bp.route('/api/asistent/fir/<id_>/detalii', methods=['PUT'])
@login_required
@_doar_masina
def put_detalii(id_):
    """Pune sau inlocuieste detaliile unui mesaj al asistentului: {detalii: text 1-65 536 de caractere dupa strip | null}.
    `null` le sterge (200 si cand nu existau). Token de masina sau sesiune; dispozitivul 403. 404 mesaj necunoscut
    (inclusiv scos din fir la plafon), 409 mesajul e al lui Ion, 400 corp invalid. Mesajul se cauta si fisierul se scrie
    sub aceeasi blocare ca firul. Idempotent: aceeasi cerere de doua ori lasa acelasi fisier (doar `ts` avanseaza).
    Raspuns: {ok, id, are_detalii}."""
    corp, eroare = _corp_json(MAX_CORP_DETALII)
    if eroare:
        return eroare
    try:
        _obiect(corp, 'corpul', CAMPURI_DETALII)
        if 'detalii' not in corp:
            raise EroareCorp('corpul.detalii: lipseste (text sau null)')
        detalii = _detalii_text(corp, 'corpul') if corp['detalii'] is not None else None
    except EroareCorp as e:
        return _eroare(400, str(e))
    if not _RE_MSG.fullmatch(id_):
        return _eroare(404, 'mesaj necunoscut')
    try:
        with _fir_scriere() as fir:
            rand = fir.rand(id_)
            if rand is None:
                return _eroare(404, 'mesaj necunoscut')
            if rand.get('cine') != 'asistent':
                return _eroare(409, 'mesajul nu e al asistentului: nu are detalii')
            inainte = os.path.exists(_cale(_nume_detalii(id_)))
            if detalii is None:
                _sterge_detalii(id_)
            else:
                _scrie_detalii(id_, detalii)
            if inainte != (detalii is not None):
                # `are_detalii` e pe mesaj: cand se schimba, randul primeste un `rev` nou (v1.9), ca `?dupa=` sa-l
                # intoarca. `cu_detalii` nu iese in GET; doar face ca randul sa se schimbe.
                rand['cu_detalii'] = detalii is not None
                fir.salveaza(rand)
    except _ERORI_STOCARE:
        logger.exception('Asistent: scrierea detaliilor a esuat')
        return _eroare(500, 'Eroare pe disc la salvarea detaliilor.')
    return jsonify({'ok': True, 'id': id_, 'are_detalii': detalii is not None})


@asistent_bp.route('/api/asistent/fir/<id_>/live', methods=['PUT'])
@login_required
@_doar_masina
def put_live(id_):
    """Asistentul trimite textul PARTIAL al raspunsului la mesajul lui Ion `<id_>`, cat il scrie: {text, unealta?, gata}.
    `text` = tot ce s-a scris pana acum (cumulat, nu un adaos), 0-65 536 de caractere dupa strip; `unealta` = numele uneltei
    care ruleaza acum (<= 80 de caractere) sau null; `gata: true` inchide raspunsul. Scrie atomic `live/<id>.json`
    = {id, text, unealta, gata, seq, la}; `seq` creste cu 1 la fiecare PUT, sub aceeasi blocare ca firul. Token de masina
    sau sesiune; dispozitivul 403. 400 id invalid sau corp invalid (camp necunoscut, tip gresit), 404 mesajul nu e in fir
    sau nu e al lui Ion, 409 dupa `gata: true` (si la o retrimitere a PUT-ului final: clientul trateaza 409 ca „deja inchis”).
    O retrimitere inainte de `gata` e inofensiva: acelasi text cumulat, cu seq mai mare. Fiecare PUT sterge fisierele live
    neatinse de 15 minute. Raspuns: {seq, oprire_ceruta} (v1.7: Stop-ul lui Ion pe mesaj, ca asistentul sa-l afle din PUT-ul pe
    care il face oricum, fara un GET in plus la fiecare 1,5 s; null cand nu s-a cerut)."""
    if not _RE_MSG.fullmatch(id_):
        return _eroare(400, 'id de mesaj invalid')
    corp, eroare = _corp_json(MAX_CORP_DETALII)
    if eroare:
        return eroare
    try:
        text, unealta, gata = _corp_live(corp)
    except EroareCorp as e:
        return _eroare(400, str(e))
    try:
        with _blocat():
            _matura_live()
            with _fir_citire() as conn:
                rand = asistent_fir.rand_dupa_id(conn, id_)
            if rand is None or rand.get('cine') != 'ion':
                return _eroare(404, 'mesaj necunoscut sau nu e al lui Ion')
            curent = _citeste_live(id_)
            if curent is not None and curent['gata']:
                return _eroare(409, 'raspunsul live e inchis (gata)')
            seq = curent['seq'] + 1 if curent is not None else 1
            oprire = rand.get('oprire_ceruta')
            acum = _acum()
            _scrie_atomic(_nume_live(id_), _json_bytes({'id': id_, 'text': text, 'unealta': unealta, 'gata': gata,
                                                         'seq': seq, 'la': _z(acum)}), acum)
    except _ERORI_STOCARE:
        logger.exception('Asistent: scrierea live a esuat')
        return _eroare(500, 'Eroare pe disc la salvarea textului live.')
    return jsonify({'seq': seq, 'oprire_ceruta': oprire})


def _idle_s(corp):
    """`idle_s`: intreg sau numar finit >= 0 (scripturile il citesc ca float din gdbus / xprintidle); se rotunjeste
    in jos la intreg. Negativ, NaN, inf, bool, text sau peste MAX_IDLE_S: 400."""
    v = corp.get('idle_s')
    if (isinstance(v, bool) or not isinstance(v, (int, float)) or (isinstance(v, float) and not math.isfinite(v))
            or not 0 <= v <= MAX_IDLE_S):
        raise EroareCorp('corpul.idle_s: numar finit intre 0 si %d (fractiile se rotunjesc in jos)' % MAX_IDLE_S)
    return int(v)


@asistent_bp.route('/api/asistent/prezenta/<masina>', methods=['PUT'])
@login_required
@_doar_masina
def put_prezenta(masina):
    """O masina spune ca e pornita: {activ: bool, idle_s: int >= 0, versiune?: <=40, claude?: {logat: bool, expira?, verificat?}, resurse?: {...}}
    (`claude` = loginul Claude CLI al masinii, `resurse` = cat de ocupata e, v1.11; ambele optionale: un client care nu le trimite nu schimba nimic). Token de masina sau sesiune;
    dispozitivul primeste 403; masina trebuie sa fie server, pc-job sau ionpc (404). `ultima` o pune serverul.
    Idempotent: aceeasi cerere de doua ori lasa aceeasi stare (doar `ultima` avanseaza). Raspuns: {ok, masina}."""
    if masina not in IDS_MASINI:
        return _eroare(404, 'masina necunoscuta (%s)' % '|'.join(IDS_MASINI))
    corp, eroare = _corp_json(MAX_CORP)
    if eroare:
        return eroare
    try:
        _obiect(corp, 'corpul', CAMPURI_PREZENTA)
        if not isinstance(corp.get('activ'), bool):
            raise EroareCorp('corpul.activ: trebuie sa fie true sau false')
        idle_s = _idle_s(corp)
        versiune = _text(corp, 'versiune', 'corpul', 40, nevid=True) if corp.get('versiune') is not None else None
        claude = _claude_prezenta(corp)
        resurse = _resurse_prezenta(corp)
    except EroareCorp as e:
        return _eroare(400, str(e))
    rand = {'ultima': _z(_acum()), 'activ': corp['activ'], 'idle_s': idle_s, 'versiune': versiune}
    if claude is not None:
        rand['claude'] = claude
    if resurse is not None:
        rand['resurse'] = resurse
    try:
        with _blocat():
            prezenta = _citeste_prezenta(True)
            prezenta[masina] = rand
            _scrie_atomic(F_PREZENTA, _json_bytes({'masini': prezenta}))
    except OSError:
        logger.exception('Asistent: scrierea prezentei a esuat pe disc')
        return _eroare(500, 'Eroare pe disc la salvarea prezentei.')
    return jsonify({'ok': True, 'masina': masina})


# --------------------------------------------------------------------------- rute: Torqa -> backend

def _locuri_din_cerere():
    """v1.14: `?loc=` (lista separata prin virgula din `LOCURI`) -> (tuplu fara duplicate, None); fara parametru (None, None); o valoare
    necunoscuta sau un element gol (`loc=`, `loc=chat,`) -> (None, raspuns 400)."""
    brut = request.args.get('loc')
    if brut is None:
        return None, None
    locuri = [x.strip() for x in brut.split(',')]
    if any(x not in LOCURI for x in locuri):
        return None, _eroare(400, 'loc: lista separata prin virgula din %s' % '|'.join(LOCURI))
    return tuple(dict.fromkeys(locuri)), None


@asistent_bp.route('/api/asistent', methods=['GET'])
@login_required
def get_asistent():
    """Vederea pentru pagina System: registrul (doar itemii activi), veghea, ultimele 100 de mesaje,
    actiunile in asteptare, starea push-ului, `masini` (prezenta, v1.1), `ref_tipuri` (v1.6: ce tipuri de `ref` primeste serverul) si `capabilitati` (v1.7, `voce` din v1.8). Sesiune sau orice Bearer valid
    (inclusiv dispozitivul). Fara registru urcat: `registru.generat = null`, `items = []`, `veghe = null`.

    v1.9, citire ieftina. `ETag` (slab) pe tot corpul FARA `acum`, deci neschimbat cat timp nu s-a schimbat nimic;
    `If-None-Match` cu el da 304 fara corp (`Cache-Control: private, no-cache`: un browser reverifica singur). `?dupa=<rev>`
    (intreg >= 0, altfel 400): `fir` contine doar mesajele din cele 100 din vedere cu `rev` mai mare; `fir_rev` e cel mai mare
    `rev` din fir, de retinut pentru cererea urmatoare; `fir_delta` spune ce forma are `fir`. Fara `dupa`, cu `dupa=0` sau
    cu un `dupa` mai mare decat `fir_rev` (client din alt timp: baza restaurata) raspunsul e complet.

    v1.14: `?loc=chat,lucru` (lista din `chat|lucru|activitate|sistem|idei`, altfel 400) pune in `fir` doar mesajele acelor locuri: ultimele 100
    dintre ele, apoi, la delta, cele cu `rev` mai mare. `fir_rev` ramane cel al intregului fir. Fara parametru: tot firul, ca pana acum."""
    brut_dupa = request.args.get('dupa')
    if brut_dupa is not None and not _RE_REV.fullmatch(brut_dupa):
        return _eroare(400, 'dupa: intreg >= 0 (rev-ul cel mai mare vazut, din fir_rev)')
    locuri, eroare_loc = _locuri_din_cerere()
    if eroare_loc:
        return eroare_loc
    acum = _acum()
    cu_detalii = _ids_detalii()
    try:
        # `fir_rev`, fereastra si (la delta) filtrul pe `rev` dintr-o singura citire consistenta: o scriere facuta intre ele nu poate lasa
        # un `fir_rev` mai nou decat randurile intoarse (clientul ar sari peste ele la cererea urmatoare).
        with _fir_citire(snapshot=True) as conn:
            fir_rev = asistent_fir.max_rev(conn)
            dupa = int(brut_dupa) if brut_dupa is not None else 0
            delta = 1 <= dupa <= fir_rev
            fereastra = asistent_fir.fereastra(conn, FIR_IN_VEDERE, dupa if delta else None, locuri)
            # v1.21: clasele se socotesc pe fereastra INTREAGA de 100 (aceeasi pe care o citeste ruta), ca `repetari` si escaladarea sa nu depinda de `?dupa=`;
            # la delta, fereastra intreaga se mai citeste o data doar cand delta are un mesaj care primeste clasa
            context = fereastra
            if delta and any(r.get('tip') in clase_randuri.TIPURI for r in fereastra):
                context = asistent_fir.fereastra(conn, FIR_IN_VEDERE, None, locuri)
    except sqlite3.Error:
        logger.exception('Asistent: firul nu se poate citi')
        return _eroare(500, 'Eroare la citirea firului.')
    clase = clase_randuri.clasifica(context)
    registru = _citeste_registru()
    if registru is None:
        vedere_registru, veghe = {'generat': None, 'vechime_min': None, 'items': [], 'surse': {}}, None
    else:
        vechime = int(max(0.0, (acum - _moment(registru['generat'], 'generat')).total_seconds()) // 60)
        vedere_registru = {'generat': registru['generat'], 'vechime_min': vechime,
                           'items': [dict(it, clasa=clase_randuri.clasa_item(it)) for it in registru['items'] if _activ(it, acum)],
                           'surse': registru['surse']}
        veghe = registru['veghe']
    corp = {
        'v': 1, 'acum': _z(acum),
        'ref_tipuri': list(TIPURI_REF),
        # `preluare` (Take over) doar cand serverul il permite (`PIF_CALCULATOR_PRELUARE=1`, calculator.preluare_permisa)
        'capabilitati': list(CAPABILITATI) + (['preluare'] if _calculator().preluare_permisa() else []),
        'registru': vedere_registru,
        'veghe': veghe,
        'fir': [{**_mesaj(r, cu_detalii), **clase.get(r['id'], {})} for r in fereastra],
        'fir_rev': fir_rev,
        'fir_delta': delta,
        'actiuni_in_asteptare': [{'uid': r['uid'], 'item_id': r.get('item_id'), 'actiune': r.get('actiune')}
                                 for r in _citeste_actiuni() if _in_asteptare(r)],
        'push': _vedere_push(),
        'masini': _masini(acum),
    }
    return _raspuns_cu_etag(corp, ('acum',))


def _raspuns_cu_etag(corp, fara=()):
    """JSON cu `ETag` slab = amprenta corpului fara cheile din `fara` (cele care se schimba singure, ca `acum`), si
    `Cache-Control: private, no-cache`. Cu `If-None-Match` potrivit: 304 fara corp (aceleasi antete, ETag-ul inclus)."""
    amprenta = hashlib.sha1(json.dumps({k: v for k, v in corp.items() if k not in fara}, sort_keys=True,
                                       ensure_ascii=False, separators=(',', ':')).encode('utf-8')).hexdigest()[:20]
    if request.if_none_match.contains_weak(amprenta):
        raspuns = Response(status=304)
    else:
        raspuns = jsonify(corp)
    raspuns.set_etag(amprenta, weak=True)
    raspuns.headers['Cache-Control'] = 'private, no-cache'
    return raspuns


def _urma(intrebare, raspunsuri):
    """v1.25: intrebarea lui Ion (rand din fir) + mesajele asistentului care ii raspund (`raspuns_la`, in ordinea firului) -> intrarea din `GET /urme`."""
    ref = intrebare.get('ref') if isinstance(intrebare.get('ref'), dict) else {}
    raspuns = next((r for r in reversed(raspunsuri) if r.get('tip') in TIPURI_RASPUNS_URMA), None)
    stare = intrebare.get('stare')
    in_lucru = (raspuns is None and stare in ('nou', 'preluat')
                and (stare == 'preluat' or any(r.get('tip') == 'lucreaza' for r in raspunsuri)))
    urma = {'id': intrebare['id'], 'ts': intrebare.get('ts'), 'text': (intrebare.get('text') or '')[:MAX_TEXT_URMA]}
    if isinstance(ref.get('citat'), str) and ref['citat']:
        urma['citat'] = ref['citat']
    if isinstance(ref.get('pagina'), int) and not isinstance(ref.get('pagina'), bool):
        urma['pagina'] = ref['pagina']
    if raspuns is None:
        urma['raspuns'] = None
    else:
        urma['raspuns'] = {'id': raspuns['id'], 'ts': raspuns.get('ts'), 'tip': raspuns['tip'],
                           'text': stiri_rezumat.curata(raspuns.get('text') if isinstance(raspuns.get('text'), str) else '')[:MAX_TEXT_URMA]}
        if isinstance(raspuns.get('titlu'), str) and raspuns['titlu']:
            urma['raspuns']['titlu'] = raspuns['titlu']
    urma['lucreaza'] = in_lucru
    return urma


@asistent_bp.route('/api/asistent/urme', methods=['GET'])
@login_required
def get_urme():
    """v1.25: urma lui Torq pe un obiect: `?tip=<din ref_tipuri>&id=<id din ref>[&titlu=<exact>][&limita=1..20]` -> `{tip, id, total, urme: [...]}`
    (forma si regulile in antetul fisierului, v1.25). Sesiune sau orice Bearer valid, ca `GET /api/asistent`. 400: `tip` necunoscut, `id` lipsa, gol,
    prea lung (160, la `vault` 400) sau cu caractere de control, `titlu` peste 140, `limita` in afara 1-20. Doar citire; nimic nu se scrie."""
    tip = request.args.get('tip')
    if tip not in TIPURI_REF:
        return _eroare(400, 'tip: unul din %s' % '|'.join(TIPURI_REF))
    id_ = request.args.get('id')
    max_id = MAX_ID_REF_VAULT if tip == 'vault' else MAX_ID_REF
    if not id_ or len(id_) > max_id:
        return _eroare(400, 'id: 1-%d de caractere' % max_id)
    titlu = request.args.get('titlu')
    if titlu is not None and len(titlu) > MAX_TITLU_MESAJ:
        return _eroare(400, 'titlu: cel mult %d de caractere' % MAX_TITLU_MESAJ)
    brut_limita = request.args.get('limita')
    if brut_limita is None:
        limita = URME_IMPLICIT
    elif re.fullmatch(r'[0-9]{1,2}', brut_limita) and 1 <= int(brut_limita) <= MAX_URME:
        limita = int(brut_limita)
    else:
        return _eroare(400, 'limita: intreg intre 1 si %d' % MAX_URME)
    try:
        for valoare, camp in ((id_, 'id'), (titlu or '', 'titlu')):
            _fara_control(valoare, camp)
    except EroareCorp as e:
        return _eroare(400, str(e))
    try:
        with _fir_citire(snapshot=True) as conn:                # total, intrebari si raspunsuri din acelasi moment
            total, intrebari = asistent_fir.urme_ion(conn, tip, id_, titlu, limita)
            raspunsuri = asistent_fir.raspunsuri_la(conn, [r['id'] for r in intrebari])
    except sqlite3.Error:
        logger.exception('Asistent: firul nu se poate citi')
        return _eroare(500, 'Eroare la citirea firului.')
    pe_intrebare = {}
    for r in raspunsuri:
        pe_intrebare.setdefault(r.get('raspuns_la'), []).append(r)
    return _raspuns_cu_etag({'tip': tip, 'id': id_, 'total': total,
                             'urme': [_urma(q, pe_intrebare.get(q['id'], [])) for q in intrebari]})


def _vedere_setari():
    return {'reguli': _reguli_text(), 'liniste': _liniste_text() if _interval_liniste() else ''}


@asistent_bp.route('/api/asistent/setari', methods=['GET'])
@login_required
def get_setari():
    """v1.16: setarile lui Torq: {reguli: fara|intreaba|lasa|niciodata, liniste: "HH:MM-HH:MM" | ""} (`""` = orele de liniste oprite).
    Sesiune sau orice Bearer valid (inclusiv dispozitivul: Torqa de pe telefon le citeste si le scrie). Implicit: `intreaba` si `ASISTENT_LINISTE` (altfel 22:00-07:30)."""
    return jsonify(_vedere_setari())


@asistent_bp.route('/api/asistent/setari', methods=['PUT'])
@login_required
def put_setari():
    """v1.16: schimba una sau ambele setari: {reguli?, liniste?}; ce lipseste ramane. `liniste` `""` opreste orele de liniste, altfel
    `HH:MM-HH:MM` cu inceputul diferit de sfarsit (400 altfel); corp gol sau camp necunoscut: 400. Raspuns 200: starea intreaga,
    ca la GET. Idempotent."""
    corp, eroare = _corp_json(MAX_CORP)
    if eroare:
        return eroare
    try:
        _obiect(corp, 'corpul', CAMPURI_SETARI)
        if not corp:
            raise EroareCorp('corpul: cel putin un camp (%s)' % ', '.join(sorted(CAMPURI_SETARI)))
        reguli = _enum(corp, 'reguli', 'corpul', REGULI) if 'reguli' in corp else None
        liniste = None
        if 'liniste' in corp:
            liniste = _text(corp, 'liniste', 'corpul', 11).strip()
            if liniste and _parseaza_liniste(liniste) is None:
                raise EroareCorp('corpul.liniste: HH:MM-HH:MM (inceput diferit de sfarsit) sau "" pentru oprit')
    except EroareCorp as e:
        return _eroare(400, str(e))
    try:
        if reguli is not None:
            set_app_setting(CHEIE_REGULI, reguli)
        if liniste is not None:
            set_app_setting(CHEIE_LINISTE, liniste)
    except sqlite3.Error:
        logger.exception('Asistent: setarile nu se pot scrie')
        return _eroare(500, 'Eroare la salvarea setarilor.')
    return jsonify(_vedere_setari())


@asistent_bp.route('/api/asistent/fir/<id_>/detalii', methods=['GET'])
@login_required
def get_detalii(id_):
    """Detaliile unui mesaj, pentru cititorul din Torqa: {id, detalii, ts} (`ts` = momentul scrierii). Sesiune sau orice
    Bearer valid (inclusiv dispozitivul). 404 cand mesajul nu e in fir sau n-are detalii."""
    if not _RE_MSG.fullmatch(id_):
        return _eroare(404, 'mesaj necunoscut')
    try:
        with _fir_citire() as conn:
            exista = asistent_fir.exista(conn, id_)
    except sqlite3.Error:
        logger.exception('Asistent: firul nu se poate citi')
        return _eroare(500, 'Eroare la citirea firului.')
    if not exista:
        return _eroare(404, 'mesaj necunoscut')
    try:
        gasit = _citeste_detalii(id_)
    except (OSError, UnicodeDecodeError):
        logger.exception('Asistent: detaliile lui %s nu se pot citi', id_)
        return _eroare(500, 'Eroare pe disc la citirea detaliilor.')
    if gasit is None:
        return _eroare(404, 'mesajul nu are detalii')
    return jsonify({'id': id_, 'detalii': gasit[0], 'ts': gasit[1]})


@asistent_bp.route('/api/asistent/fir/<id_>/live', methods=['GET'])
@login_required
def get_live(id_):
    """Starea live a unui mesaj, pentru polling (Android): {id, text, unealta, gata, seq, la}. Sesiune sau orice Bearer
    valid (inclusiv dispozitivul). 404 cand nu exista fisier live (mesaj necunoscut, nimic trimis inca, sau maturat la
    15 minute). `?dupa=<seq>` (intreg >= 0, altfel 400): daca seq-ul curent <= dupa, 204 fara corp."""
    brut = request.args.get('dupa')
    if brut is not None and not _RE_NUMAR.fullmatch(brut):
        return _eroare(400, 'dupa: intreg >= 0')
    if not _RE_MSG.fullmatch(id_):
        return _eroare(404, 'mesaj necunoscut')
    try:
        live = _citeste_live(id_)
    except OSError:
        logger.exception('Asistent: live %s nu se poate citi', id_)
        return _eroare(500, 'Eroare pe disc la citirea textului live.')
    if live is None:                               # normal la polling, inainte de primul PUT: fara rand de log
        raspuns = jsonify({'error': 'nimic live pentru mesaj'})
        raspuns.status_code = 404
        raspuns.headers['Cache-Control'] = 'no-store'
        return raspuns
    if brut is not None and live['seq'] <= int(brut):
        raspuns = Response(status=204)
    else:
        raspuns = jsonify(live)
    raspuns.headers['Cache-Control'] = 'no-store'
    return raspuns


@asistent_bp.route('/api/asistent/fir/<id_>/live/flux', methods=['GET'])
@login_required
def get_live_flux(id_):
    """Fluxul SSE al starii live (web: sesiune cu cookie, acelasi origin; si orice Bearer valid). Intai `retry: 2000`; la
    fiecare seq nou `id: <seq>`, `event: live`, `data: <json compact>`; `: ping` la 15 s fara schimbare. Se inchide dupa
    evenimentul cu `gata`, dupa 60 s in total (un flux tine un worker sync cat dureaza), sau dupa `event: gol` daca
    fisierul nu apare in 20 s; clientul inchide el `EventSource` la `gata` si la `gol`, altfel browserul se reconecteaza.
    `Last-Event-ID` (il pune browserul la reconectare): nu se retrimite seq <= acela. Reconectare dupa un `gata` deja primit:
    204, care opreste reconectarea EventSource. 404 id invalid. Un singur flux deschis pe tot serverul: al doilea primeste
    `event: ocupat` si se inchide; clientul il inchide si trece pe polling."""
    if not _RE_MSG.fullmatch(id_):
        return _eroare(404, 'mesaj necunoscut')
    brut = request.headers.get('Last-Event-ID', '').strip()
    ultim = int(brut) if _RE_NUMAR.fullmatch(brut) else 0
    try:
        live = _citeste_live(id_)
    except OSError:
        live = None
    if live is not None and live['gata'] and live['seq'] <= ultim:
        return Response(status=204)
    raspuns = Response(stream_with_context(_flux_live(id_, ultim)), content_type='text/event-stream; charset=utf-8')
    raspuns.headers['Cache-Control'] = 'no-cache'
    raspuns.headers['X-Accel-Buffering'] = 'no'
    return raspuns


@asistent_bp.route('/api/asistent/evenimente', methods=['GET'])
@login_required
def get_evenimente():
    """v1.9: fluxul SSE al intregului asistent (mesaje din fir noi sau schimbate, text live, registru/actiuni schimbate), cu
    batai de inima si reluare. Sesiune sau orice Bearer valid (inclusiv dispozitivul). Cursorul: `Last-Event-ID` (il pune
    browserul la reconectare) sau `?dupa=<rev>` (prima conectare, ca `EventSource` nu poate pune antete; intreg >= 0, altfel 400);
    fara niciunul, doar ce se schimba de acum. Blocurile si regulile: `_flux_evenimente_corp`. Mai multe fluxuri deodata (cel mult
    FLUXURI_EV_MAX pe worker), dar doar sub un server cu fire; altfel `event: ocupat` si clientul citeste prin polling.
    Fluxul vechi `.../live/flux` ramane neschimbat."""
    brut = request.args.get('dupa')
    if brut is not None and not _RE_REV.fullmatch(brut):
        return _eroare(400, 'dupa: intreg >= 0 (rev-ul cel mai mare vazut, din fir_rev)')
    antet = request.headers.get('Last-Event-ID', '').strip()
    if _RE_REV.fullmatch(antet):
        cursor = int(antet)                            # reconectarea: ce a primit clientul pana acum
    elif brut is not None:
        cursor = int(brut)
    else:
        cursor = None
    raspuns = Response(stream_with_context(_flux_evenimente(cursor, bool(request.environ.get('wsgi.multithread')))),
                       content_type='text/event-stream; charset=utf-8')
    raspuns.headers['Cache-Control'] = 'no-cache'
    raspuns.headers['X-Accel-Buffering'] = 'no'
    return raspuns


@asistent_bp.route('/api/asistent/actiune', methods=['POST'])
@login_required
def post_actiune():
    """Ion alege o actiune pe un item (din pagina, din notificare sau din butoanele unui mesaj din fir). Itemul trebuie
    sa existe in registru SAU sa fie referit (`item_id`) de un mesaj al asistentului din fir (404 altfel): un rezultat
    Claude ramane in fir, cu butoanele lui, si dupa ce taskul Torqa s-a inchis si itemul a iesit din registru. Actiunea
    trebuie sa fie in `item.actiuni` (registru) sau in `butoane` ale mesajelor din fir (`nu_util` e mereu permis;
    altfel 400). `zile` (1-31, implicit 1) doar la `amana`. O a doua actiune pe acelasi item cat prima asteapta: 409,
    deci o cerere retrimisa nu dubleaza nimic; dupa consum, aceeasi actiune terminala pe un item deja `gata`/`ignorat`
    si referit din fir se accepta din nou (asistentul o aplica idempotent), ca un dublu-tap pe Done sa nu dea eroare.
    Raspuns 201: {uid}."""
    corp, eroare = _corp_json(MAX_CORP)
    if eroare:
        return eroare
    try:
        _obiect(corp, 'corpul', CAMPURI_ACTIUNE)
        item_id = _text(corp, 'item_id', 'corpul', 120, nevid=True)
        actiune = _enum(corp, 'actiune', 'corpul', ACTIUNI_POST)
        zile = None
        if 'zile' in corp:
            if actiune != 'amana':
                raise EroareCorp('corpul.zile: doar la actiunea amana')
            zile = _intreg(corp, 'zile', 'corpul', 1, MAX_ZILE)
        elif actiune == 'amana':
            zile = 1
        din = _enum(corp, 'din', 'corpul', DIN) if 'din' in corp else 'pagina'
        if din == 'torq' and ('authenticated' in session or _este_dispozitiv()):
            raise EroareCorp('corpul.din: torq vine doar de la masina')
    except EroareCorp as e:
        return _eroare(400, str(e))
    registru = _citeste_registru()
    item = next((it for it in registru['items'] if it['id'] == item_id), None) if registru else None
    din_fir = _butoane_in_fir(item_id)                  # None = niciun mesaj al asistentului nu-l poarta
    if item is None:
        if din_fir is None:
            return _eroare(404, 'itemul nu exista in registru si nu e referit de niciun mesaj din fir')
        permise = [b for b in BUTOANE_ACTIUNE if b in din_fir]
    else:
        permise = item['actiuni']
        repetare = din_fir is not None and REPETARE_TERMINALA.get(item['stare']) == actiune
        if not repetare and not _activ(item, _acum()):
            # Gata, ignorat, la_claude sau amanat in viitor: o a doua apasare pe butonul din notificare
            # (dupa ce asistentul a preluat prima actiune) nu trebuie sa creeze un al doilea task.
            return _eroare(409, 'itemul nu e activ (stare: %s)' % item['stare'])
    if actiune != 'nu_util' and actiune not in permise:
        return _eroare(400, 'corpul.actiune: itemul nu permite %s (permise: %s)' % (actiune, ', '.join(permise) or 'niciuna'))
    rand = {'uid': secrets.token_hex(6), 'ts': _z(_acum()), 'item_id': item_id, 'actiune': actiune,
            'zile': zile, 'din': din, 'stare': 'asteapta', 'consumat': None, 'rezultat': None, 'mesaj': None}
    try:
        with _blocat():
            randuri = _citeste_actiuni(True)
            if any(r.get('item_id') == item_id and _in_asteptare(r) for r in randuri):
                return _eroare(409, 'itemul are deja o actiune in asteptare')
            randuri.append(rand)
            _scrie_actiuni(randuri)
    except OSError:
        logger.exception('Asistent: scrierea actiunilor a esuat pe disc')
        return _eroare(500, 'Eroare pe disc la salvarea actiunii.')
    return jsonify({'uid': rand['uid']}), 201


def _prea_multe_mesaje_ion(fir, acum):
    """Limita de 30 de mesaje ale lui Ion pe ora (`MESAJE_PE_ORA`), pe tranzactia de scriere `fir`: None cand mai incape unul, altfel raspunsul 429
    cu `Retry-After`. Mesajele din transcrierea vocala (v1.8) au limita lor (`voce=False`: doar mesajele obisnuite ale lui Ion). O folosesc
    `POST /fir` si cererea de rezumat a unui articol (`blueprints/stiri_articole.py`): amandoua trezesc conducatorul."""
    recente = sorted(m for m in map(_moment_sau_none, asistent_fir.ts_recente(fir.conn, _de_la_ora(acum), voce=False))
                     if m is not None and m > acum - timedelta(hours=1))
    if len(recente) >= MESAJE_PE_ORA:
        # Se elibereaza un loc cand iese din fereastra al (len - 29)-lea cel mai vechi.
        asteapta = int((recente[len(recente) - MESAJE_PE_ORA] + timedelta(hours=1) - acum).total_seconds()) + 1
        return _eroare(429, 'prea multe mesaje (maxim %d pe ora)' % MESAJE_PE_ORA, **{'Retry-After': max(1, asteapta)})
    return None


def _rand_ion(fir, acum, text, sursa, raspuns_la, via, ref, tinta, alegere, atasamente, loc=None):
    """Randul unui mesaj nou al lui Ion (stare `nou`: il preia conducatorul), cu id liber in tranzactia `fir`; il declara apelantul cu `fir.adauga`.
    `loc` explicit (doar cererea de rezumat, `stiri`) bate regulile din `asistent_loc`, care la un mesaj al lui Ion dau mereu `chat`."""
    rand = {'id': _id_mesaj(fir), 'ts': _z(acum), 'cine': 'ion', 'tip': 'mesaj', 'titlu': None,
            'text': text, 'sursa': sursa, 'item_id': None, 'task_id': None, 'link': None,
            'butoane': [], 'raspuns_la': raspuns_la, 'stare': 'nou', 'stare_detaliu': None, 'via': via,
            'ref': ref, 'tinta': tinta, 'alegere': alegere, 'atasamente': atasamente}
    if loc is not None:
        rand['loc'] = loc
    return rand


def pune_mesaj_ion(fir, acum, text, ref, via, loc):
    """Cererea scrisa de server in numele lui Ion (rezumatul unui articol): aceeasi limita pe ora si acelasi rand ca la `POST /fir`, scris cu
    `fir.adauga` in tranzactia apelantului (`_fir_scriere()`), deci conducatorul o vede ca pe orice mesaj `nou`. Intoarce (rand, None) sau (None, 429)."""
    depasit = _prea_multe_mesaje_ion(fir, acum)
    if depasit is not None:
        return None, depasit
    rand = _rand_ion(fir, acum, text, 'scris', None, via, ref, 'auto', None, [], loc)
    fir.adauga(rand)
    return rand, None


def _fir_ion(corp, via):
    """Mesajul lui Ion (sesiune, dispozitiv sau masina cu cine=ion). `via` il pune serverul, nu clientul:
    asistentul afla de unde vine mesajul. 201 {id} / 400 / 429."""
    try:
        _obiect(corp, 'corpul', CAMPURI_FIR_ION)
        if 'cine' in corp and corp['cine'] != 'ion':
            raise EroareCorp('corpul.cine: trebuie sa fie ion')
        text = _text(corp, 'text', 'corpul', 2000, nevid=True)
        _fara_control(text.replace('\n', ' ').replace('\t', ' ').replace('\r', ' '), 'corpul.text')
        sursa = _enum(corp, 'sursa', 'corpul', SURSE_MESAJ) if 'sursa' in corp else 'scris'
        raspuns_la = _text(corp, 'raspuns_la', 'corpul', 20, nevid=True, optional=True)
        if raspuns_la is not None and not _RE_MSG.fullmatch(raspuns_la):
            raise EroareCorp('corpul.raspuns_la: id de mesaj (m_...)')
        ref = _ref(corp['ref'], 'corpul.ref', via == 'dispozitiv') if corp.get('ref') is not None else None
        tinta = _enum(corp, 'tinta', 'corpul', TINTE) if corp.get('tinta') is not None else 'auto'
        alegere = _text(corp, 'alegere', 'corpul', 40, nevid=True) if corp.get('alegere') is not None else None
        if alegere is not None and raspuns_la is None:
            raise EroareCorp('corpul.alegere: doar impreuna cu raspuns_la')
        atasamente = _atasamente(corp, 'corpul') if corp.get('atasamente') is not None else []
        inlocuieste = _text(corp, 'inlocuieste', 'corpul', 20, nevid=True) if corp.get('inlocuieste') is not None else None
        if inlocuieste is not None and not _RE_MSG.fullmatch(inlocuieste):
            raise EroareCorp('corpul.inlocuieste: id de mesaj (m_...)')
    except EroareCorp as e:
        return _eroare(400, str(e))
    acum = _acum()
    try:
        with _fir_scriere() as fir:
            vechi = None
            if inlocuieste is not None:
                # v1.28: mesajul corectat cu Edit; cel vechi si raspunsurile lui se marcheaza in aceeasi scriere cu cel nou
                vechi = fir.rand(inlocuieste)
                if vechi is None:
                    return _eroare(404, 'mesajul din inlocuieste nu exista')
                if vechi.get('cine') != 'ion':
                    return _eroare(409, 'mesajul din inlocuieste nu e al lui Ion')
                if vechi.get('inlocuit_de'):
                    return _eroare(409, 'mesajul din inlocuieste e deja inlocuit')
            intrebare = None
            if alegere is not None:
                # Raspunsul la o intrebare: intrebarea si mesajul lui Ion se scriu impreuna, in aceeasi tranzactie
                # (un singur COMMIT); nu exista o stare in care una e scrisa fara cealalta.
                intrebare = fir.rand(raspuns_la)
                if intrebare is None:
                    return _eroare(404, 'intrebarea din raspuns_la nu exista')
                if intrebare.get('cine') != 'asistent' or intrebare.get('tip') not in TIPURI_CU_OPTIUNI:
                    return _eroare(409, 'mesajul din raspuns_la nu e o intrebare (intrebare sau asteapta)')
                if intrebare.get('raspuns'):
                    return _eroare(409, 'intrebarea a primit deja raspuns')
                ids = [o.get('id') for o in intrebare.get('optiuni') or [] if isinstance(o, dict)]
                if alegere not in ids:
                    return _eroare(400, 'corpul.alegere: una din %s' % '|'.join(map(str, ids)))
            depasit = _prea_multe_mesaje_ion(fir, acum)
            if depasit is not None:
                return depasit
            rand = _rand_ion(fir, acum, text, sursa, raspuns_la, via, ref, tinta, alegere, atasamente)
            if intrebare is not None:
                intrebare['raspuns'] = {'optiune': alegere, 'ts': rand['ts']}
                fir.salveaza(intrebare)                       # intai intrebarea, apoi mesajul: `rev` creste in ordinea firului
                fir.pastreaza.add(intrebare['id'])            # Torqa trebuie sa-i vada butonul ales: nu cade la plafon in scrierea asta
            if vechi is not None:
                for r in [vechi] + asistent_fir.raspunsuri_la(fir.conn, [vechi['id']]):
                    r['inlocuit_de'] = rand['id']
                    fir.salveaza(r)
            fir.adauga(rand)
    except _ERORI_STOCARE:
        logger.exception('Asistent: scrierea firului a esuat')
        return _eroare(500, 'Eroare pe disc la salvarea mesajului.')
    return jsonify({'id': rand['id']}), 201


def _fir_asistent(corp):
    """Mesajul asistentului, cu push optional. 201 {id, push} / 400."""
    try:
        _obiect(corp, 'corpul', CAMPURI_FIR_ASISTENT)
        tip = _enum(corp, 'tip', 'corpul', TIPURI_ASISTENT)
        text = _text(corp, 'text', 'corpul', 2000, nevid=True)
        titlu = _nul_text(corp, 'titlu', 'corpul', 140)
        item_id = _nul_text(corp, 'item_id', 'corpul', 120)
        task_id = _nul_text(corp, 'task_id', 'corpul', 80)
        link = _link(corp, 'link', 'corpul')
        butoane = []
        if corp.get('butoane') is not None:
            butoane = list(_lista(corp, 'butoane', 'corpul', len(BUTOANE)))
            for ix, b in enumerate(butoane):
                if not isinstance(b, str) or b not in BUTOANE:
                    raise EroareCorp('corpul.butoane[%d]: una din %s' % (ix, '|'.join(BUTOANE)))
            if len(set(butoane)) != len(butoane):
                raise EroareCorp('corpul.butoane: valori duplicate')
        raspuns_la = _nul_text(corp, 'raspuns_la', 'corpul', 20)
        if raspuns_la is not None and not _RE_MSG.fullmatch(raspuns_la):
            raise EroareCorp('corpul.raspuns_la: id de mesaj (m_...)')
        optiuni = []
        if tip in TIPURI_CU_OPTIUNI:
            if corp.get('optiuni') is None:
                raise EroareCorp('corpul.optiuni: obligatoriu la %s' % '|'.join(TIPURI_CU_OPTIUNI))
            optiuni = _optiuni(corp, 'corpul')
        elif corp.get('optiuni') is not None:
            raise EroareCorp('corpul.optiuni: doar la %s' % '|'.join(TIPURI_CU_OPTIUNI))
        sugestii = []
        if corp.get('sugestii') is not None:
            if tip not in TIPURI_CU_SUGESTII:
                raise EroareCorp('corpul.sugestii: doar la %s' % '|'.join(TIPURI_CU_SUGESTII))
            sugestii = _sugestii(corp, 'corpul')
        actiune_propusa = _actiune_propusa(corp, sugestii) if corp.get('actiune_propusa') is not None else None
        pasi, durata_s, pasi_total = [], None, None
        if corp.get('pasi') is not None or corp.get('durata_s') is not None or corp.get('pasi_total') is not None:
            for camp in ('pasi', 'durata_s'):
                if corp.get(camp) is not None and tip not in TIPURI_CU_PASI:
                    raise EroareCorp('corpul.%s: doar la %s' % (camp, '|'.join(TIPURI_CU_PASI)))
            if corp.get('durata_s') is not None and tip == 'lucreaza':
                raise EroareCorp('corpul.durata_s: doar la %s' % '|'.join(t for t in TIPURI_CU_PASI if t != 'lucreaza'))
            if corp.get('pasi_total') is not None and tip != 'lucreaza':
                raise EroareCorp('corpul.pasi_total: doar la lucreaza')
            if corp.get('pasi') is not None:
                pasi = _pasi(corp, 'corpul')
            if corp.get('durata_s') is not None:
                durata_s = _intreg(corp, 'durata_s', 'corpul', 0, MAX_DURATA_S)
            if corp.get('pasi_total') is not None:
                pasi_total = _intreg(corp, 'pasi_total', 'corpul', 1, MAX_PASI_TOTAL)
        carduri = []
        if corp.get('carduri') is not None:
            if tip not in TIPURI_CU_CARDURI:
                raise EroareCorp('corpul.carduri: doar la %s' % '|'.join(TIPURI_CU_CARDURI))
            carduri = _carduri(corp, 'corpul')
        surse = []
        if corp.get('surse') is not None:
            if tip not in TIPURI_CU_SURSE:
                raise EroareCorp('corpul.surse: doar la %s' % '|'.join(TIPURI_CU_SURSE))
            surse = _surse(corp, 'corpul')
        masina = _enum(corp, 'masina', 'corpul', IDS_MASINI) if corp.get('masina') is not None else None
        ref = _ref(corp['ref'], 'corpul.ref') if corp.get('ref') is not None else None
        atasamente = _atasamente(corp, 'corpul') if corp.get('atasamente') is not None else []     # v1.13: aceleasi reguli si erori ca la mesajul lui Ion
        detalii = _detalii_text(corp, 'corpul') if corp.get('detalii') is not None else None
        loc = _enum(corp, 'loc', 'corpul', LOCURI) if corp.get('loc') is not None else None     # v1.14: explicit bate regulile
        clasa = cheie = None                                   # v1.21: explicite bat tabelul din `clase_randuri` (doar la tipurile care primesc clasa)
        for camp in ('clasa', 'cheie'):
            if corp.get(camp) is not None and tip not in clase_randuri.TIPURI:
                raise EroareCorp('corpul.%s: doar la %s' % (camp, '|'.join(clase_randuri.TIPURI)))
        if corp.get('clasa') is not None:
            clasa = _enum(corp, 'clasa', 'corpul', clase_randuri.CLASE)
        if corp.get('cheie') is not None:
            cheie = _text(corp, 'cheie', 'corpul', clase_randuri.MAX_CHEIE, nevid=True)
            _fara_control(cheie, 'corpul.cheie')
        prioritate = None
        if corp.get('push') is not None:
            push = _obiect(corp['push'], 'corpul.push', CAMPURI_PUSH)
            prioritate = _enum(push, 'prioritate', 'corpul.push', PRIORITATI) if 'prioritate' in push else 'normal'
    except EroareCorp as e:
        return _eroare(400, str(e))
    id_nou = None
    try:
        with _fir_scriere() as fir:
            id_nou = _id_mesaj(fir)
            rand = {'id': id_nou, 'ts': _z(_acum()), 'cine': 'asistent', 'tip': tip, 'titlu': titlu,
                    'text': text, 'sursa': None, 'item_id': item_id, 'task_id': task_id, 'link': link,
                    'butoane': butoane, 'raspuns_la': raspuns_la, 'stare': None, 'stare_detaliu': None, 'via': None,
                    'optiuni': optiuni, 'masina': masina, 'ref': ref, 'raspuns': None, 'sugestii': sugestii,
                    'pasi': pasi, 'durata_s': durata_s}
            if pasi_total is not None:                             # ca `carduri`: mesajele fara `pasi_total` isi pastreaza randul de pe disc
                rand['pasi_total'] = pasi_total
            if loc is not None:                                    # fara `loc` in corp il hotaraste `fir.adauga`, dupa reguli
                rand['loc'] = loc
            for camp, valoare in (('clasa', clasa), ('cheie', cheie)):
                if valoare is not None:                            # ca `loc`: doar cand corpul le are; `GET` calculeaza restul din tabel
                    rand[camp] = valoare
            if carduri:
                rand['carduri'] = carduri
            if actiune_propusa is not None:                        # v1.31: ca `carduri`, doar pe mesajele care o au
                rand['actiune_propusa'] = actiune_propusa
            if surse:                                              # ca `carduri`: mesajele fara surse isi pastreaza randul de pe disc
                rand['surse'] = surse
            if atasamente:                                         # ca `carduri`: mesajele fara atasamente isi pastreaza randul de pe disc
                rand['atasamente'] = atasamente
            fir.adauga(rand)
            if raspuns_la is not None and tip == stiri_rezumat.TIP_RASPUNS:
                stiri_rezumat.copiaza(fir.conn, raspuns_la, text, rand['ts'])      # v1.23: raspunsul la o cerere de rezumat din News intra si in `stiri_articole.rezumat`
            if detalii is not None:
                # Fisierul se scrie cat tranzactia tine blocarea de scriere, inainte de COMMIT; daca scrierea fisierului sau COMMIT-ul pica,
                # fisierul se scoate mai jos si cererea da 500 fara urme (asistentul reincearca); un fir fara fisier ar fi un mesaj fara
                # detaliile cerute.
                _scrie_detalii(id_nou, detalii)
    except _ERORI_STOCARE:
        if detalii is not None and id_nou is not None:
            with contextlib.suppress(OSError):
                _sterge_detalii(id_nou)
        logger.exception('Asistent: scrierea firului a esuat')
        return _eroare(500, 'Eroare pe disc la salvarea mesajului.')
    if prioritate is None:                                     # fara `push`: nu se trimite nimic
        push = {'incercat': False, 'trimise': 0, 'erori': [], 'motiv': None}
    else:
        push = _pune_push_in_coada(rand, prioritate_cu_liniste(prioritate))   # fara retea in cerere: trimite firul de fundal (v1.9)
    return jsonify({'id': rand['id'], 'push': push}), 201


def _corp_json_masina():
    """Corpul unui POST /fir cu token de masina: pana la 1 MiB (mesajul asistentului poarta `detalii`), dar un mesaj care nu e
    al asistentului (`cine` altceva decat `asistent`) are tot plafonul de 32 KB al mesajului lui Ion: 413 ca pe calea
    dispozitivului. `cine` se afla dupa parsare, deci corpul se citeste o singura data, cu plafon, si se masoara in octeti."""
    mare = 'corp prea mare (maxim %d KB)'
    if request.content_length is not None and request.content_length > MAX_CORP_DETALII:
        return None, _eroare(413, mare % (MAX_CORP_DETALII // 1024))
    brut = request.stream.read(MAX_CORP_DETALII + 1)
    if len(brut) > MAX_CORP_DETALII:
        return None, _eroare(413, mare % (MAX_CORP_DETALII // 1024))
    try:
        corp = json.loads(brut.decode('utf-8'))
        _fara_surogate(corp, 'corpul')
    except EroareCorp as e:
        return None, _eroare(400, str(e))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None, _eroare(400, 'Body JSON invalid sau lipsa')
    if len(brut) > MAX_CORP and not (isinstance(corp, dict) and corp.get('cine') == 'asistent'):
        return None, _eroare(413, mare % (MAX_CORP // 1024))
    return corp, None


@asistent_bp.route('/api/asistent/fir', methods=['POST'])
@login_required
def post_fir():
    """Un mesaj in fir. Cu sesiune sau token de dispozitiv e mesajul lui Ion (`cine` e forțat `ion`;
    `cine=asistent` da 403): {text, sursa?, raspuns_la?} -> 201 {id}, stare `nou`, 30 pe ora (429); `sursa` scris|dictat|voce (v1.8: voce = o cerere
    data de Torq conducatorului, tot `nou`; transcrierea vocala are ruta ei, `fir/voce`).
    Cu token de masina: `asistent` -> {tip, text, ...push?} -> 201 {id, push}; `ion` sau `cine` lipsa (Torqa cu
    tokenul de masina) -> ca mai sus. Retrimiterea aceluiasi mesaj il dubleaza (contractul n-are cheie de idempotenta)."""
    ca_ion = 'authenticated' in session or _este_dispozitiv()
    corp, eroare = _corp_json(MAX_CORP) if ca_ion else _corp_json_masina()
    if eroare:
        return eroare
    if not isinstance(corp, dict):
        return _eroare(400, 'corpul: trebuie sa fie obiect')
    cine = corp.get('cine')
    if ca_ion:
        if cine == 'asistent':
            return _eroare(403, 'doar tokenul de masina scrie ca asistent')
        return _fir_ion(corp, 'sesiune' if 'authenticated' in session else 'dispozitiv')
    # Torqa poate purta tokenul de masina (setarea PIF a lui Ion) si nu trimite `cine`: fara camp e mesajul lui Ion.
    # Asistentul trimite mereu `cine=asistent`, deci lipsa lui nu poate deveni un mesaj al asistentului.
    if cine is None:
        cine = 'ion'
    if cine not in ('asistent', 'ion'):
        return _eroare(400, 'corpul.cine: asistent sau ion')
    return _fir_asistent(corp) if cine == 'asistent' else _fir_ion(corp, 'masina')


@asistent_bp.route('/api/asistent/fir/<id_>/carduri/<card_id>', methods=['POST'])
@login_required
def post_card(id_, card_id):
    """v1.10: Ion raspunde la propunerea unui card din brief: {raspuns: da|nu|maine (v1.27), motiv?: <=200 (doar la nu)}. Sesiune, token de dispozitiv sau de
    masina. Pe card se pune `raspuns {valoare, ts, motiv}`, iar in aceeasi scriere intra un mesaj al lui Ion (`stare: nou`, `raspuns_la` = brief,
    `card {mesaj, id, raspuns, actiune, descriere, motiv}`), pe care il preia conducatorul ca pe orice mesaj (nu intra in cele 30 pe ora).
    404: mesajul sau cardul nu exista; 409: cardul n-are propunere sau a primit deja alt raspuns. Acelasi raspuns a doua oara: 200 cu
    `repetat: true`, fara scriere (dublu-tap). Raspuns 201 {id, raspuns} (id = mesajul lui Ion) sau 200 {id, raspuns, repetat}."""
    corp, eroare = _corp_json(MAX_CORP)
    if eroare:
        return eroare
    try:
        _obiect(corp, 'corpul', CAMPURI_RASPUNS_CARD)
        valoare = _enum(corp, 'raspuns', 'corpul', RASPUNSURI_CARD)
        motiv = _nul_text(corp, 'motiv', 'corpul', MAX_MOTIV_CARD)
        if motiv is not None:
            motiv = motiv.strip() or None
        if motiv is not None:
            if valoare != 'nu':
                raise EroareCorp('corpul.motiv: doar la raspunsul nu')
            _fara_control(motiv.replace('\n', ' '), 'corpul.motiv')
    except EroareCorp as e:
        return _eroare(400, str(e))
    if not _RE_MSG.fullmatch(id_) or not _RE_CARD_ID.fullmatch(card_id):
        return _eroare(404, 'cardul nu exista')
    via = 'sesiune' if 'authenticated' in session else ('dispozitiv' if _este_dispozitiv() else 'masina')
    acum = _acum()
    try:
        with _fir_scriere() as fir:
            brief = fir.rand(id_)
            carduri = brief.get('carduri') if brief is not None and brief.get('cine') == 'asistent' else None
            card = next((c for c in carduri if isinstance(c, dict) and c.get('id') == card_id), None) if isinstance(carduri, list) else None
            if card is None:
                return _eroare(404, 'cardul nu exista')
            prop = card.get('propunere')
            if not isinstance(prop, dict):
                return _eroare(409, 'cardul nu are propunere (nu se raspunde da, nu sau maine)')
            deja = card.get('raspuns')
            if isinstance(deja, dict):
                if deja.get('valoare') == valoare:
                    return jsonify({'id': deja.get('mesaj'), 'raspuns': {k: deja.get(k) for k in ('valoare', 'ts', 'motiv')}, 'repetat': True})
                return _eroare(409, 'cardul a primit deja raspunsul %s' % deja.get('valoare'))
            text = PREFIX_RASPUNS_CARD[valoare] + prop['descriere']
            if motiv:
                text += ' (%s)' % motiv
            ion = {'id': _id_mesaj(fir), 'ts': _z(acum), 'cine': 'ion', 'tip': 'mesaj', 'titlu': None,
                   'text': text[:2000], 'sursa': 'scris', 'item_id': None, 'task_id': None, 'link': None,
                   'butoane': [], 'raspuns_la': id_, 'stare': 'nou', 'stare_detaliu': None, 'via': via,
                   'ref': None, 'tinta': 'auto', 'alegere': None, 'atasamente': [],
                   'card': {'mesaj': id_, 'id': card_id, 'raspuns': valoare, 'actiune': prop['actiune'],
                            'descriere': prop['descriere'], 'motiv': motiv}}
            card['raspuns'] = {'valoare': valoare, 'ts': ion['ts'], 'motiv': motiv, 'mesaj': ion['id']}
            fir.salveaza(brief)                               # intai brieful, apoi mesajul lui Ion: `rev` creste in ordinea firului
            fir.pastreaza.add(id_)                            # brieful cu cardul tocmai raspuns nu cade la plafon in scrierea asta
            fir.adauga(ion)
    except _ERORI_STOCARE:
        logger.exception('Asistent: scrierea firului a esuat')
        return _eroare(500, 'Eroare pe disc la salvarea raspunsului.')
    return jsonify({'id': ion['id'], 'raspuns': {k: card['raspuns'][k] for k in ('valoare', 'ts', 'motiv')}}), 201


@asistent_bp.route('/api/asistent/fir/<id_>/carduri/<card_id>/vazut', methods=['POST'])
@login_required
def post_card_vazut(id_, card_id):
    """v1.27: Torqa spune ca propunerea cardului a fost pe ecran. Sesiune sau orice Bearer valid; corpul nu conta. Pe card se pune `vazut` (momentul primei
    cereri) si atat: fara mesaj in fir, fara push. Idempotent: a doua cerere pastreaza primul moment. 404: mesajul sau cardul nu exista; 409: cardul n-are
    propunere. Raspuns 200 {id, card, vazut}. Asistentul citeste `vazut` din vedere: de acolo curg cele 48 de ore pana la „ignorata”."""
    if not _RE_MSG.fullmatch(id_) or not _RE_CARD_ID.fullmatch(card_id):
        return _eroare(404, 'cardul nu exista')
    try:
        with _fir_scriere() as fir:
            brief = fir.rand(id_)
            carduri = brief.get('carduri') if brief is not None and brief.get('cine') == 'asistent' else None
            card = next((c for c in carduri if isinstance(c, dict) and c.get('id') == card_id), None) if isinstance(carduri, list) else None
            if card is None:
                return _eroare(404, 'cardul nu exista')
            if not isinstance(card.get('propunere'), dict):
                return _eroare(409, 'cardul nu are propunere')
            if not isinstance(card.get('vazut'), str):
                card['vazut'] = _z(_acum())
                fir.salveaza(brief)
            ts = card['vazut']
    except _ERORI_STOCARE:
        logger.exception('Asistent: scrierea firului a esuat')
        return _eroare(500, 'Eroare pe disc la salvarea momentului.')
    return jsonify({'id': id_, 'card': card_id, 'vazut': ts})


@asistent_bp.route('/api/asistent/fir/<id_>/oprire', methods=['POST'])
@login_required
def post_oprire(id_):
    """v1.7: Ion cere oprirea raspunsului la mesajul lui `<id_>` (butonul Stop). Sesiune sau orice Bearer valid (inclusiv dispozitivul);
    corpul nu conta. Mesajul trebuie sa fie `nou` sau `preluat`: pune `oprire_ceruta` pe randul din fir si da 202 {id, oprire_ceruta}.
    Idempotent: a doua cerere pastreaza primul moment si da acelasi raspuns. 404 id invalid sau necunoscut, 409 mesajul nu e al lui Ion
    sau e deja `gata`/`eroare`. Asistentul citeste cererea cu `GET .../oprire`; serverul nu opreste nimic singur."""
    if not _RE_MSG.fullmatch(id_):
        return _eroare(404, 'mesaj necunoscut')
    try:
        with _fir_scriere() as fir:
            rand = fir.rand(id_)
            if rand is None:
                return _eroare(404, 'mesaj necunoscut')
            if rand.get('cine') != 'ion':
                return _eroare(409, 'mesajul nu e al lui Ion: nu are ce opri')
            if rand.get('stare') not in ('nou', 'preluat'):
                return _eroare(409, 'raspunsul e deja terminat (stare: %s)' % rand.get('stare'))
            if not isinstance(rand.get('oprire_ceruta'), str):
                rand['oprire_ceruta'] = _z(_acum())
                fir.salveaza(rand)
            ts = rand['oprire_ceruta']
    except _ERORI_STOCARE:
        logger.exception('Asistent: scrierea firului a esuat')
        return _eroare(500, 'Eroare pe disc la salvarea cererii de oprire.')
    return jsonify({'id': id_, 'oprire_ceruta': ts}), 202


def _via():
    return 'sesiune' if 'authenticated' in session else ('dispozitiv' if _este_dispozitiv() else 'masina')


@asistent_bp.route('/api/asistent/fir/<id_>/lucrare', methods=['POST'])
@login_required
def post_lucrare(id_):
    """v1.30: Ion alege o actiune pe o linie `lucreaza`/`info` a asistentului care poarta `task_id` (randurile „Stopped” si „Queued” din Work): corp
    {actiune: reincearca|maine|anuleaza, zile?: 1-31 (doar la maine, implicit 1)}. Sesiune sau orice Bearer valid (inclusiv dispozitivul). Serverul nu atinge coada:
    pune in coada de actiuni (`GET /actiuni`) un rand pe itemul `claude:<task_id>`, pe care asistentul il aplica: `reincearca` = `claude` (`coada.py reia`: acelasi task,
    aceeasi masina, incercarile la zero), `maine` = `amana` (memento „Revin” peste `zile` zile), `anuleaza` = `anuleaza` (`coada.py anuleaza`, doar un lucru neinceput;
    doar pe `lucreaza`). 201 {uid, item_id, actiune}. Idempotent: aceeasi actiune pe acelasi task cat inca asteapta: 200 cu `deja: true` si acelasi uid; alta actiune
    in asteptare pe task: 409. 404: id invalid sau necunoscut; 409: mesajul nu e al asistentului, nu e `lucreaza`/`info`, n-are `task_id`, sau `anuleaza` pe `info`."""
    corp, eroare = _corp_json(MAX_CORP)
    if eroare:
        return eroare
    try:
        _obiect(corp, 'corpul', CAMPURI_LUCRARE)
        actiune = _enum(corp, 'actiune', 'corpul', tuple(ACTIUNI_LINIE))
        zile = None
        if 'zile' in corp:
            if actiune != 'maine':
                raise EroareCorp('corpul.zile: doar la actiunea maine')
            zile = _intreg(corp, 'zile', 'corpul', 1, MAX_ZILE)
        elif actiune == 'maine':
            zile = 1
    except EroareCorp as e:
        return _eroare(400, str(e))
    if not _RE_MSG.fullmatch(id_):
        return _eroare(404, 'mesaj necunoscut')
    try:
        with _fir_citire() as conn:
            rand = asistent_fir.rand_dupa_id(conn, id_)
    except sqlite3.Error:
        logger.exception('Asistent: firul nu se poate citi')
        return _eroare(500, 'Eroare la citirea firului.')
    if rand is None:
        return _eroare(404, 'mesaj necunoscut')
    if rand.get('cine') != 'asistent' or rand.get('tip') not in TIPURI_LINIE_LUCRU:
        return _eroare(409, 'mesajul nu e o linie de lucru a asistentului (lucreaza sau info)')
    task_id = rand.get('task_id')
    if not isinstance(task_id, str) or not _RE_TASK_COADA.fullmatch(task_id):
        return _eroare(409, 'linia nu poarta un task din coada (task_id)')
    if actiune == 'anuleaza' and rand.get('tip') != 'lucreaza':
        return _eroare(409, 'doar un lucru din coada (lucreaza) se anuleaza')
    item_id = 'claude:%s' % task_id
    nou = {'uid': secrets.token_hex(6), 'ts': _z(_acum()), 'item_id': item_id, 'actiune': ACTIUNI_LINIE[actiune], 'zile': zile,
           'din': 'pagina', 'stare': 'asteapta', 'consumat': None, 'rezultat': None, 'mesaj': None, 'linie': id_}
    try:
        with _blocat():
            randuri = _citeste_actiuni(True)
            deschisa = next((r for r in randuri if r.get('item_id') == item_id and _in_asteptare(r)), None)
            if deschisa is not None:
                if deschisa.get('actiune') == nou['actiune'] and deschisa.get('zile') == zile:
                    return jsonify({'uid': deschisa['uid'], 'item_id': item_id, 'actiune': actiune, 'deja': True})
                return _eroare(409, 'taskul are deja o actiune in asteptare (%s)' % deschisa.get('actiune'))
            randuri.append(nou)
            _scrie_actiuni(randuri)
    except OSError:
        logger.exception('Asistent: scrierea actiunilor a esuat pe disc')
        return _eroare(500, 'Eroare pe disc la salvarea actiunii.')
    return jsonify({'uid': nou['uid'], 'item_id': item_id, 'actiune': actiune}), 201


@asistent_bp.route('/api/asistent/fir/<id_>/urmarire', methods=['POST'])
@login_required
def post_urmarire(id_):
    """v1.30: „Follow up” pe un rezultat al asistentului (randul „Ready for review” din Work): un mesaj al lui Ion cu `raspuns_la` = `<id_>`, pe care il preia conducatorul
    ca pe orice mesaj. Corp {text?: 1-2000, fara caractere de control; lipsa = textul standard}. Sesiune sau orice Bearer valid. 201 {id}. Idempotent cat mesajul de
    urmarire e `nou`/`preluat`: a doua cerere da 200 {id, deja: true}, fara mesaj nou (dupa ce a fost preluat si terminat, o noua urmarire face alt mesaj). Intra in cele
    30 de mesaje pe ora (429). 404: id invalid sau necunoscut; 409: mesajul nu e al asistentului."""
    corp, eroare = _corp_json(MAX_CORP, gol_ok=True)
    if eroare:
        return eroare
    try:
        _obiect(corp, 'corpul', CAMPURI_URMARIRE)
        text = _text(corp, 'text', 'corpul', 2000, nevid=True) if 'text' in corp else TEXT_URMARIRE
        _fara_control(text.replace('\n', ' ').replace('\t', ' ').replace('\r', ' '), 'corpul.text')
    except EroareCorp as e:
        return _eroare(400, str(e))
    if not _RE_MSG.fullmatch(id_):
        return _eroare(404, 'mesaj necunoscut')
    acum = _acum()
    try:
        with _fir_scriere() as fir:
            tinta = fir.rand(id_)
            if tinta is None:
                return _eroare(404, 'mesaj necunoscut')
            if tinta.get('cine') != 'asistent':
                return _eroare(409, 'mesajul nu e al asistentului')
            anterior = tinta.get('urmarire') if isinstance(tinta.get('urmarire'), dict) else None
            vechi = fir.rand(anterior['mesaj']) if anterior and isinstance(anterior.get('mesaj'), str) else None
            if vechi is not None and vechi.get('stare') in ('nou', 'preluat'):
                return jsonify({'id': vechi['id'], 'deja': True})
            depasit = _prea_multe_mesaje_ion(fir, acum)
            if depasit is not None:
                return depasit
            ion = _rand_ion(fir, acum, text, 'scris', id_, _via(), None, 'auto', None, [])
            tinta['urmarire'] = {'mesaj': ion['id'], 'ts': ion['ts']}
            fir.salveaza(tinta)                              # intai mesajul tinta, apoi al lui Ion: `rev` creste in ordinea firului
            fir.pastreaza.add(id_)
            fir.adauga(ion)
    except _ERORI_STOCARE:
        logger.exception('Asistent: scrierea firului a esuat')
        return _eroare(500, 'Eroare pe disc la salvarea urmaririi.')
    return jsonify({'id': ion['id']}), 201


def _randuri_voce(corp):
    """v1.8: `conversatie` (1-80 din A-Za-z0-9_-) si 1-50 de randuri {n >= 0, cine ion|torq, text 1-2000}; intoarce (conversatie, randuri
    sortate dupa `n`). Textul nu poate fi gol si nu are caractere de control (`\\n`, `\\t`, `\\r` trec, ca la mesajul lui Ion). Un `n` repetat in
    aceeasi cerere e 400: doua texte pe aceeasi cheie nu se pot rezolva fara sa se piarda unul."""
    _obiect(corp, 'corpul', CAMPURI_VOCE)
    conversatie = _text(corp, 'conversatie', 'corpul', 80, nevid=True)
    if not _RE_CONVERSATIE.fullmatch(conversatie):
        raise EroareCorp('corpul.conversatie: 1-80 de caractere din A-Za-z0-9_-')
    randuri, vazute = [], set()
    for ix, r in enumerate(_lista(corp, 'randuri', 'corpul', RANDURI_VOCE_PE_CERERE)):
        c = 'corpul.randuri[%d]' % ix
        _obiect(r, c, CAMPURI_RAND_VOCE)
        n = _intreg(r, 'n', c, 0, MAX_N_VOCE)
        cine = _enum(r, 'cine', c, CINE_VOCE)
        text = _text(r, 'text', c, MAX_TEXT_VOCE, nevid=True)
        _fara_control(text.replace('\n', ' ').replace('\t', ' ').replace('\r', ' '), c + '.text')
        if n in vazute:
            raise EroareCorp('%s.n: duplicat in cerere' % c)
        vazute.add(n)
        randuri.append({'n': n, 'cine': cine, 'text': text})
    if not randuri:
        raise EroareCorp('corpul.randuri: minimum 1 rand')
    randuri.sort(key=lambda r: r['n'])
    return conversatie, randuri


@asistent_bp.route('/api/asistent/fir/voce', methods=['POST'])
@login_required
def post_voce():
    """v1.8: transcrierea conversatiei vocale cu Torq intra in fir. Sesiune (cu CSRF) sau orice Bearer valid (dispozitiv, masina), ca mesajul
    lui Ion. Corp {conversatie, randuri: [{n, cine: ion|torq, text}]}, 1-50 de randuri. `ion` -> mesajul lui Ion cu `sursa: voce`, stare `gata`
    (Torq a raspuns deja: conducatorul nu-l preia, `fir/noi` il ignora), `via` din token; `torq` -> `raspuns` al asistentului cu `sursa: voce`,
    fara push. Randurile se scriu in ordinea lui `n`. Idempotent pe `(conversatie, n)`: un rand deja in fir se sare (clientul retrimite dupa
    o eroare de retea). Limita proprie: 300 de randuri NOI pe ora (429 cu Retry-After, cererea intreaga se refuza, nu se scrie nimic); nu se
    amesteca cu cele 30 de mesaje ale lui Ion pe ora. 201 {adaugate, sarite, ids} (`ids` = mesajele nou scrise, in ordinea lui `n`)."""
    corp, eroare = _corp_json(MAX_CORP_VOCE)
    if eroare:
        return eroare
    try:
        conversatie, noi = _randuri_voce(corp)
    except EroareCorp as e:
        return _eroare(400, str(e))
    via = 'sesiune' if 'authenticated' in session else 'dispozitiv' if _este_dispozitiv() else 'masina'
    acum = _acum()
    ids = []
    try:
        with _fir_scriere() as fir:
            existente = asistent_fir.conversatii_existente(fir.conn, [(conversatie, r['n']) for r in noi])
            de_scris = [r for r in noi if (conversatie, r['n']) not in existente]
            if de_scris:
                recente = sorted(m for m in map(_moment_sau_none, asistent_fir.ts_recente(fir.conn, _de_la_ora(acum), voce=True))
                                 if m is not None and m > acum - timedelta(hours=1))
                if len(recente) + len(de_scris) > RANDURI_VOCE_PE_ORA:
                    # Se elibereaza destule locuri cand iese din fereastra al (len + k - 300)-lea cel mai vechi.
                    exces = len(recente) + len(de_scris) - RANDURI_VOCE_PE_ORA
                    asteapta = int((recente[exces - 1] + timedelta(hours=1) - acum).total_seconds()) + 1
                    return _eroare(429, 'prea multe randuri vocale (maxim %d pe ora)' % RANDURI_VOCE_PE_ORA, **{'Retry-After': max(1, asteapta)})
                for r in de_scris:
                    comun = {'id': _id_mesaj(fir), 'ts': _z(acum), 'titlu': None, 'text': r['text'], 'sursa': 'voce',
                             'item_id': None, 'task_id': None, 'link': None, 'butoane': [], 'raspuns_la': None,
                             'stare_detaliu': None, 'ref': None, 'conversatie': conversatie, 'n': r['n']}
                    if r['cine'] == 'ion':
                        comun.update(cine='ion', tip='mesaj', stare='gata', via=via, tinta='auto', alegere=None, atasamente=[])
                    else:
                        comun.update(cine='asistent', tip='raspuns', stare=None, via=None, optiuni=[], masina=None, raspuns=None,
                                     sugestii=[], pasi=[], durata_s=None)
                    fir.adauga(comun)
                    ids.append(comun['id'])
    except _ERORI_STOCARE:
        logger.exception('Asistent: scrierea firului a esuat')
        return _eroare(500, 'Eroare pe disc la salvarea transcrierii.')
    return jsonify({'adaugate': len(ids), 'sarite': len(noi) - len(ids), 'ids': ids}), 201


@asistent_bp.route('/api/asistent/atasamente', methods=['POST'])
@login_required
def post_atasament():
    """v1.7, extins in v1.13: urca un fisier pe care Ion (sau asistentul) il ataseaza unui mesaj. Sesiune sau orice Bearer valid. Multipart, campul `fisier`
    si, optional, `nume` (altfel numele fisierului din multipart). Tipul se hotaraste dupa octeti: JPEG, PNG, WebP, GIF, PDF, xlsx, docx, pptx (ZIP cu
    membrii potriviti, fara macro-uri), din v1.19 wav, mp3, ogg, m4a, mp4 si webm (antetul containerului, `_tip_media`), iar textele (Markdown, CSV, text) doar cu UTF-8 valid fara NUL, dupa nume `.md`/`.csv`, altfel text; tipul
    declarat de client e doar filtru (`TIPURI_DECLARATE`). Octeti necunoscuti, SVG/HTML/executabile, ZIP care nu e Office, UTF-8 invalid sau NUL: 415.
    Numele se pastreaza curatat (`_baza_nume`, `_nume_final`: fara cale, fara `/ \\ : * ? " < > |`, cel mult 120 de caractere, extensia dupa tip) in
    `atasamente/<id>.json` {nume, tip, marime, sha256, ts}, scris INAINTEA fisierului de date (un cititor care gaseste fisierul gaseste si numele).
    Pana la 10 MB (413; plafonul de 32 KB al corpurilor JSON nu se aplica aici), 20 de incarcari pe ora (429 cu Retry-After; se numara fisierele de date
    scrise, nu `.json`-urile si nu cererile respinse). 400: lipseste campul sau fisierul e gol. Fisierul se scrie atomic ca `atasamente/a_<12 hex>.<ext>`
    (600), numaratoarea si scrierea sub blocarea asistentului; daca scrierea fisierului pica, `.json`-ul se scoate. Fiecare cerere face un fisier nou: o
    retrimitere dubleaza (clientul retine id-ul din raspuns). Raspuns 201: {id, tip, marime, nume, sha256}."""
    mare = 'fisier prea mare (maxim %d MB)' % (MAX_ATASAMENT // 1024 // 1024)
    limita = MAX_ATASAMENT + MARGINA_MULTIPART
    if request.content_length is not None and request.content_length > limita:
        return _eroare(413, mare)
    request.max_content_length = limita                        # si fara Content-Length (chunked): werkzeug se opreste la limita
    try:
        f = request.files.get('fisier')
        nume_cerut = request.form.get('nume')
    except RequestEntityTooLarge:
        return _eroare(413, mare)
    if f is None:
        return _eroare(400, 'corpul: lipseste fisierul (camp multipart `fisier`)')
    declarat = (f.mimetype or '').lower()
    if declarat not in TIPURI_DECLARATE:
        return _eroare(415, 'tip nepermis (permise: %s)' % ', '.join(EXTENSII_ATASAMENT.values()))
    octeti = f.stream.read(MAX_ATASAMENT + 1)
    if len(octeti) > MAX_ATASAMENT:
        return _eroare(413, mare)
    if not octeti:
        return _eroare(400, 'fisierul e gol')
    baza = _baza_nume(nume_cerut if isinstance(nume_cerut, str) and nume_cerut.strip() else f.filename)
    tip = _tip_dupa_octeti(octeti, _extensie_baza(baza))
    if tip is None:
        return _eroare(415, 'continutul nu e JPEG, PNG, WebP, GIF, PDF, xlsx, docx, pptx, wav, mp3, ogg, m4a, mp4, webm, Markdown, CSV sau text UTF-8')
    ext = EXTENSII_ATASAMENT[tip]
    sha = hashlib.sha256(octeti).hexdigest()
    acum = _acum()
    try:
        with _blocat():
            momente = _momente_atasamente(acum)
            if len(momente) >= ATASAMENTE_PE_ORA:
                asteapta = int(momente[len(momente) - ATASAMENTE_PE_ORA] + 3600 - acum.timestamp()) + 1
                return _eroare(429, 'prea multe atasamente (maxim %d pe ora)' % ATASAMENTE_PE_ORA, **{'Retry-After': max(1, asteapta)})
            while True:
                id_ = 'a_' + secrets.token_hex(6)
                if _gaseste_atasament(id_) is None:
                    break
            nume = _nume_final(baza, ext, id_)
            meta = os.path.join(D_ATASAMENTE, id_ + '.json')
            _scrie_atomic(meta, _json_bytes({'nume': nume, 'tip': tip, 'marime': len(octeti), 'sha256': sha, 'ts': _z(acum)}), acum)
            try:
                _scrie_atomic(os.path.join(D_ATASAMENTE, '%s.%s' % (id_, ext)), octeti, acum)
            except BaseException:
                with contextlib.suppress(OSError):
                    os.remove(_cale(meta))
                raise
    except OSError:
        logger.exception('Asistent: scrierea atasamentului a esuat pe disc')
        return _eroare(500, 'Eroare pe disc la salvarea atasamentului.')
    return jsonify({'id': id_, 'tip': tip, 'marime': len(octeti), 'nume': nume, 'sha256': sha}), 201


@asistent_bp.route('/api/asistent/atasamente/<id_>', methods=['GET'])
@login_required
def get_atasament(id_):
    """v1.7: fisierul unui atasament, cu tipul stabilit la urcare (din octeti). Sesiune sau orice Bearer valid (dispozitiv, masina).
    `Cache-Control: private, max-age=86400`, `nosniff`; suporta If-None-Match si Range. 404 id care nu e `a_<12 hex>` sau necunoscut (nicio cale din id
    nu ajunge pe disc inainte de potrivirea stricta). v1.13: `Content-Disposition` cu numele pastrat, `inline; filename*=UTF-8''<nume>` pentru imagini, PDF si
    texte si (v1.19) audio/video, `attachment; ...` pentru xlsx/docx/pptx; `?descarca=1` forteaza `attachment` pentru orice tip. Octetii sunt cei urcati,
    nemodificati; Range lasa playerul audio/video sa sara in fisier."""
    gasit = _gaseste_atasament(id_)
    info = _info_dupa_cale(id_, gasit[0], gasit[1], False) if gasit is not None else None
    if info is None:
        return _eroare(404, 'atasament necunoscut')
    cale, tip = gasit
    raspuns = send_file(cale, mimetype=tip.split(';')[0], conditional=True, etag=True, max_age=86400)
    raspuns.headers['Content-Type'] = tip                     # textele: werkzeug adauga singur `; charset=utf-8`, deci tipul se pune explicit, exact cum e in `tip`
    raspuns.headers['Cache-Control'] = 'private, max-age=86400'
    raspuns.headers['X-Content-Type-Options'] = 'nosniff'
    mod = 'attachment' if request.args.get('descarca') == '1' or tip in TIPURI_CU_DESCARCARE else 'inline'
    raspuns.headers['Content-Disposition'] = "%s; filename*=UTF-8''%s" % (mod, urllib.parse.quote(info['nume'], safe=''))
    return raspuns


@asistent_bp.route('/api/asistent/atasamente/<id_>/info', methods=['GET'])
@login_required
def get_atasament_info(id_):
    """v1.13: {id, nume, tip, marime, sha256} al unui atasament, fara fisier. Sesiune sau orice Bearer valid; 404 ca la GET. `sha256` vine din `<id>.json`;
    la un atasament vechi (fara `.json`) se calculeaza din fisier, la cerere."""
    gasit = _gaseste_atasament(id_)
    if gasit is None:
        return _eroare(404, 'atasament necunoscut')
    try:
        info = _info_dupa_cale(id_, gasit[0], gasit[1], True)
    except OSError:
        logger.exception('Asistent: citirea atasamentului a esuat pe disc')
        return _eroare(500, 'Eroare pe disc la citirea atasamentului.')
    if info is None:
        return _eroare(404, 'atasament necunoscut')
    raspuns = jsonify(info)
    raspuns.headers['Cache-Control'] = 'private, no-cache'
    return raspuns


# --------------------------------------------------------------------------- rute: tokenurile push

def _citeste_corp_token(campuri):
    corp, eroare = _corp_json(MAX_CORP)
    if eroare:
        return None, eroare
    try:
        _obiect(corp, 'corpul', campuri)
        token = _text(corp, 'token', 'corpul', 4096, nevid=True)
        if any(c.isspace() or ord(c) < 32 or ord(c) > 126 for c in token):
            raise EroareCorp('corpul.token: fara spatii sau caractere in afara ASCII')
        return (corp, token), None
    except EroareCorp as e:
        return None, _eroare(400, str(e))


@asistent_bp.route('/api/asistent/push/token', methods=['POST'])
@login_required
def post_token():
    """Inregistreaza (sau reimprospateaza) tokenul FCM al dispozitivului: upsert pe `token`, cu
    `ultima_vedere`. Idempotent. Pastreaza cele mai recent vazute 20. Raspuns 200: {ok}."""
    rezultat, eroare = _citeste_corp_token(CAMPURI_TOKEN)
    if eroare:
        return eroare
    corp, token = rezultat
    try:
        platforma = _enum(corp, 'platforma', 'corpul', ('android',))
        aplicatie = _text(corp, 'aplicatie', 'corpul', 100, nevid=True)
        if not _RE_APLICATIE.fullmatch(aplicatie):
            raise EroareCorp('corpul.aplicatie: nume de pachet, ex. org.iupif.torqa')
        versiune = _text(corp, 'versiune', 'corpul', 40, nevid=True, optional=True)
    except EroareCorp as e:
        return _eroare(400, str(e))
    acum = _z(_acum())
    try:
        with _blocat():
            tokenuri = _citeste_tokenuri(True)
            existent = next((t for t in tokenuri if t['token'] == token), None)
            if existent is None:
                existent = {'token': token, 'inregistrat': acum}
                tokenuri.append(existent)
            existent.update(platforma=platforma, aplicatie=aplicatie, versiune=versiune, ultima_vedere=acum)
            if len(tokenuri) > MAX_TOKENURI:
                tokenuri.sort(key=lambda t: t.get('ultima_vedere') or '', reverse=True)
                tokenuri = tokenuri[:MAX_TOKENURI]
            _scrie_tokenuri(tokenuri)
    except OSError:
        logger.exception('Asistent: scrierea tokenurilor a esuat pe disc')
        return _eroare(500, 'Eroare pe disc la salvarea tokenului.')
    return jsonify({'ok': True})


@asistent_bp.route('/api/asistent/push/token', methods=['DELETE'])
@login_required
def sterge_token():
    """Scoate tokenul FCM (Torqa il cheama la iesire). Idempotent: un token necunoscut da tot 200.
    Raspuns: {ok, scos}."""
    rezultat, eroare = _citeste_corp_token(CAMPURI_TOKEN_STERS)
    if eroare:
        return eroare
    _, token = rezultat
    try:
        with _blocat():
            tokenuri = _citeste_tokenuri(True)
            ramase = [t for t in tokenuri if t['token'] != token]
            scos = len(ramase) != len(tokenuri)
            if scos:
                _scrie_tokenuri(ramase)
    except OSError:
        logger.exception('Asistent: scrierea tokenurilor a esuat pe disc')
        return _eroare(500, 'Eroare pe disc la salvarea tokenului.')
    return jsonify({'ok': True, 'scos': scos})
